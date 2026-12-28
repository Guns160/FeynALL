(* ::Package:: *)
(* ============================================================================
   FeynALL Smart Incremental Wolfram Language Package Installer
   Checks BOTH $UserBaseDirectory and legacy Mathematica/Wolfram directories
   (handling Wolfram 14.1+ path split) and ONLY installs missing packages.

   Usage:
     wolframscript -file scripts/install_wl_packages.wl
     wolframscript -file scripts/install_wl_packages.wl dry-run
     wolframscript -file scripts/install_wl_packages.wl -- --dry-run
     FEYNALL_WL_DRY_RUN=1 wolframscript -file scripts/install_wl_packages.wl
   ============================================================================ *)

$CharacterEncoding = "UTF-8";

(* Note: wolframscript -file script.wl --dry-run can intercept leading `--` flags
   before populating $ScriptCommandLine. Inspect BOTH $ScriptCommandLine and
   $CommandLine as well as FEYNALL_WL_DRY_RUN / FEYNALL_WL_FORCE env vars. *)
scriptArgs = If[ListQ[$ScriptCommandLine] && Length[$ScriptCommandLine] >= 1,
  Rest[$ScriptCommandLine], {}];
cmdArgs = If[ListQ[$CommandLine], $CommandLine, {}];
allArgs = DeleteDuplicates @ Join[scriptArgs, cmdArgs];

envFlagTrueQ[varName_String] := Module[{v = Environment[varName]},
  StringQ[v] && MemberQ[{"1", "true", "yes", "on"}, ToLowerCase[StringTrim[v]]]
];

dryRunQ = MemberQ[allArgs, "--dry-run" | "-dry-run" | "dry-run" | "--dryrun" | "dryrun"] ||
          envFlagTrueQ["FEYNALL_WL_DRY_RUN"];
forceQ  = MemberQ[allArgs, "--force" | "-force" | "force"] ||
          envFlagTrueQ["FEYNALL_WL_FORCE"];

homeDir = $HomeDirectory;
enginesDir = FileNameJoin[{homeDir, ".feynall", "engines"}];
targetAppsDir = FileNameJoin[{$UserBaseDirectory, "Applications"}];
failedPkgs = {};

(* Inspect both modern Wolfram and legacy Mathematica Applications folders *)
candidateAppDirs[] := DeleteDuplicates @ Select[
  {
    FileNameJoin[{$UserBaseDirectory, "Applications"}],
    FileNameJoin[{$BaseDirectory, "Applications"}],
    FileNameJoin[{homeDir, "Library", "Wolfram", "Applications"}],
    FileNameJoin[{homeDir, "Library", "Mathematica", "Applications"}],
    FileNameJoin[{homeDir, ".Wolfram", "Applications"}],
    FileNameJoin[{homeDir, ".Mathematica", "Applications"}],
    If[$OperatingSystem === "Windows",
      FileNameJoin[{Environment["APPDATA"], "Wolfram", "Applications"}], Nothing],
    If[$OperatingSystem === "Windows",
      FileNameJoin[{Environment["APPDATA"], "Mathematica", "Applications"}], Nothing]
  },
  StringQ[#] && DirectoryQ[#] &
];

appInstalledQ[pkgName_String] := Module[{dirs = candidateAppDirs[], found},
  found = SelectFirst[
    dirs,
    DirectoryQ[FileNameJoin[{#, pkgName}]] || FileExistsQ[FileNameJoin[{#, pkgName <> ".m"}]] &,
    Missing["NotFound"]
  ];
  If[!MissingQ[found], found, Missing["NotFound"]]
];

pacletInstalledQ[name_String] := Module[{p = Quiet[PacletFind[name]]},
  If[ListQ[p] && Length[p] > 0, First[p]["Location"], Missing["NotFound"]]
];

(* Git-clone fallback when Mathematica's Import[] cannot reach GitHub due to proxy/TLS/503 *)
gitInstallFallback[repoUrl_String, pkgName_String, subDir_String : ""] := Module[
  {tmpDir, cloneProc, srcDir, dstDir, mirrorDir},
  tmpDir = FileNameJoin[{$TemporaryDirectory, "feynall_wl_" <> pkgName <> "_" <> ToString[RandomInteger[{100000, 999999}]]}];
  Print["  [FALLBK ] Mathematica Import failed; trying git clone (", repoUrl, ") which respects shell proxy settings..."];
  cloneProc = Quiet[RunProcess[{"git", "clone", "--depth", "1", repoUrl, tmpDir}]];
  If[!AssociationQ[cloneProc] || cloneProc["ExitCode"] =!= 0,
    Print["  [ERROR  ] git clone fallback failed for ", pkgName, ": ",
          If[AssociationQ[cloneProc], StringTrim[cloneProc["StandardError"]], "git not available"]];
    Quiet[DeleteDirectory[tmpDir, DeleteContents -> True]];
    Return[False];
  ];
  srcDir = If[subDir === "", tmpDir, FileNameJoin[{tmpDir, subDir}]];
  If[!DirectoryQ[srcDir],
    Print["  [ERROR  ] Expected subdirectory ", srcDir, " not found in cloned repository."];
    Quiet[DeleteDirectory[tmpDir, DeleteContents -> True]];
    Return[False];
  ];
  Quiet[CreateDirectory[targetAppsDir, CreateIntermediateDirectories -> True]];
  dstDir = FileNameJoin[{targetAppsDir, pkgName}];
  If[DirectoryQ[dstDir], Quiet[DeleteDirectory[dstDir, DeleteContents -> True]]];
  If[CopyDirectory[srcDir, dstDir] === $Failed,
    Print["  [ERROR  ] Failed to copy ", srcDir, " -> ", dstDir];
    Quiet[DeleteDirectory[tmpDir, DeleteContents -> True]];
    Return[False];
  ];
  (* Remove .git metadata from Applications copy *)
  If[DirectoryQ[FileNameJoin[{dstDir, ".git"}]],
    Quiet[DeleteDirectory[FileNameJoin[{dstDir, ".git"}], DeleteContents -> True]]
  ];
  (* On macOS, mirror into ~/Library/Wolfram/Applications if it also exists (Wolfram 14.1+ split) *)
  If[$OperatingSystem === "MacOSX",
    mirrorDir = FileNameJoin[{homeDir, "Library", "Wolfram", "Applications"}];
    If[DirectoryQ[mirrorDir] && mirrorDir =!= targetAppsDir,
      With[{mDst = FileNameJoin[{mirrorDir, pkgName}]},
        If[DirectoryQ[mDst], Quiet[DeleteDirectory[mDst, DeleteContents -> True]]];
        Quiet[CopyDirectory[dstDir, mDst]];
      ]
    ]
  ];
  Quiet[DeleteDirectory[tmpDir, DeleteContents -> True]];
  Print["  [OK     ] ", pkgName, " installed via git fallback -> ", dstDir];
  True
];

Print["========================================================================"];
Print[" FeynALL Incremental Mathematica Package Check (dryRun=", dryRunQ, ", force=", forceQ, ")"];
Print[" Wolfram Version: ", $Version];
Print[" $UserBaseDirectory: ", $UserBaseDirectory];
Print["========================================================================"];

(* 1. FeynCalc (+ FeynArts) *)
fcLoc = appInstalledQ["FeynCalc"];
If[!MissingQ[fcLoc] && !forceQ,
  Print["  [FOUND  ] FeynCalc       (", fcLoc, ")"],
  Print["  [MISSING] FeynCalc+FeynArts -> ", If[dryRunQ, "would install via official FeynCalc installer (with git fallback)", "installing..."]];
  If[!dryRunQ,
    Module[{impRes, ok = False},
      impRes = Check[Import["https://raw.githubusercontent.com/FeynCalc/feyncalc/master/install.m"], $Failed];
      If[impRes =!= $Failed,
        Check[
          InstallFeynCalc[InstallFeynCalcDevelopmentVersion -> False, AutoOverwriteFeynCalcDirectory -> True, InstallFeynArts -> True],
          $Failed
        ];
        ok = !MissingQ[appInstalledQ["FeynCalc"]];
      ];
      If[!ok,
        ok = gitInstallFallback["https://github.com/FeynCalc/feyncalc.git", "FeynCalc", "FeynCalc"];
      ];
      If[!ok,
        AppendTo[failedPkgs, "FeynCalc"];
        Print["  [FAIL   ] FeynCalc could not be installed automatically. Manual install: git clone --depth 1 https://github.com/FeynCalc/feyncalc.git and copy FeynCalc/ into ", targetAppsDir];
      ];
    ]
  ];
];

(* 2. FeynHelpers *)
fhLoc = appInstalledQ["FeynHelpers"];
If[!MissingQ[fhLoc] && !forceQ,
  Print["  [FOUND  ] FeynHelpers    (", fhLoc, ")"],
  Print["  [MISSING] FeynHelpers    -> ", If[dryRunQ, "would install via official FeynHelpers installer (with git fallback)", "installing..."]];
  If[!dryRunQ,
    Module[{impRes, ok = False},
      impRes = Check[Import["https://raw.githubusercontent.com/FeynCalc/feynhelpers/master/install.m"], $Failed];
      If[impRes =!= $Failed,
        Check[
          InstallFeynHelpers[AutoOverwriteFeynHelpersDirectory -> True],
          $Failed
        ];
        ok = !MissingQ[appInstalledQ["FeynHelpers"]];
      ];
      If[!ok,
        ok = gitInstallFallback["https://github.com/FeynCalc/feynhelpers.git", "FeynHelpers", ""];
      ];
      If[!ok,
        AppendTo[failedPkgs, "FeynHelpers"];
        Print["  [FAIL   ] FeynHelpers could not be installed automatically. Manual install: git clone --depth 1 https://github.com/FeynCalc/feynhelpers.git into ", FileNameJoin[{targetAppsDir, "FeynHelpers"}]];
      ];
    ]
  ];
];

(* 3. FeynRules (informational / check) *)
frLoc = appInstalledQ["FeynRules"];
If[!MissingQ[frLoc],
  Print["  [FOUND  ] FeynRules      (", frLoc, ")"],
  Print["  [INFO   ] FeynRules      not found in Applications (download from https://feynrules.irmp.ucl.ac.be and unpack into ",
        FileNameJoin[{$UserBaseDirectory, "Applications", "FeynRules"}], ")"];
];

(* 4. SubTropica (prefer local feynall-fast fork if already cloned) *)
stFork = FileNameJoin[{enginesDir, "subtropica", "feynall-fast"}];
stPac = pacletInstalledQ["SubTropica"];
Which[
  FileExistsQ[FileNameJoin[{stFork, "SubTropica.wl"}]],
  Print["  [FOUND  ] SubTropica     (feynall-fast fork: ", stFork, ")"];
  If[!dryRunQ, Quiet[PacletDirectoryLoad[stFork]]],

  !MissingQ[stPac] && !forceQ,
  Print["  [FOUND  ] SubTropica     (paclet: ", stPac, ")"],

  True,
  Print["  [MISSING] SubTropica     -> ", If[dryRunQ, "would PacletInstall[https://subtropi.ca/SubTropica.paclet]", "installing paclet..."]];
  If[!dryRunQ,
    Module[{res},
      res = Check[PacletInstall["https://subtropi.ca/SubTropica.paclet"], $Failed];
      If[res === $Failed && MissingQ[pacletInstalledQ["SubTropica"]],
        AppendTo[failedPkgs, "SubTropica"];
        Print["  [FAIL   ] SubTropica paclet install failed. Run scripts/setup_deps.sh to clone Guns160/SubTropica locally."];
      ];
    ]
  ];
];

(* 5. AMFlow (prefer local feynall-fast fork if already cloned) *)
amfFork = FileNameJoin[{enginesDir, "amflow", "feynall-fast"}];
amfLoc = appInstalledQ["AMFlow"];
Which[
  FileExistsQ[FileNameJoin[{amfFork, "AMFlow.m"}]],
  Print["  [FOUND  ] AMFlow 2.0     (feynall-fast fork: ", amfFork, ")"],

  !MissingQ[amfLoc],
  Print["  [FOUND  ] AMFlow         (", amfLoc, ")"],

  True,
  Print["  [INFO   ] AMFlow         not found yet -> run scripts/setup_deps.sh (or setup_deps.ps1) to clone & compile Guns160/AMFlow"];
];

Print["========================================================================"];
If[Length[failedPkgs] > 0,
  Print[" Finished with ", Length[failedPkgs], " failed package(s): ", StringRiffle[failedPkgs, ", "]];
  Print["========================================================================"];
  Exit[1],
  Print[" Done checking Wolfram Language packages."];
  Print["========================================================================"];
];
