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
gitInstallFallback[repoUrl_String, pkgName_String, subDir_String : "", destination_: Automatic] := Module[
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
  dstDir = If[destination === Automatic, FileNameJoin[{targetAppsDir, pkgName}], destination];
  Quiet[CreateDirectory[DirectoryName[dstDir], CreateIntermediateDirectories -> True]];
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
  If[$OperatingSystem === "MacOSX" && destination === Automatic,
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

(* 2. FeynCalc loads $LoadAddOns from its own AddOns directory. Older git
   fallbacks put FeynHelpers directly in Applications. Preserve that copy. *)
fcLoc = appInstalledQ["FeynCalc"];
fhTarget = FileNameJoin[{If[MissingQ[fcLoc], targetAppsDir, fcLoc], "FeynCalc", "AddOns", "FeynHelpers"}];
fhInstalledQ[dir_String] := FileExistsQ[FileNameJoin[{dir, "FeynHelpers.m"}]];
fhLegacy = SelectFirst[FileNameJoin[{#, "FeynHelpers"}] & /@ candidateAppDirs[],
  fhInstalledQ, Missing["NotFound"]];
Which[
  fhInstalledQ[fhTarget] && !forceQ,
  Print["  [FOUND  ] FeynHelpers    (", fhTarget, ")"],

  dryRunQ,
  Print["  [MISSING] FeynHelpers    -> would install into ", fhTarget],

  MissingQ[fcLoc],
  Print["  [SKIP   ] FeynHelpers needs FeynCalc first."],

  DirectoryQ[fhTarget] && !forceQ,
  Print["  [WARN   ] Missing FeynHelpers.m. Preserving incomplete directory: ", fhTarget],

  StringQ[fhLegacy] && !forceQ,
  Quiet[CreateDirectory[DirectoryName[fhTarget], CreateIntermediateDirectories -> True]];
  If[CopyDirectory[fhLegacy, fhTarget] =!= $Failed,
    Print["  [OK     ] Copied standalone FeynHelpers into ", fhTarget]],

  True,
  Module[{impRes},
    impRes = Check[Import["https://raw.githubusercontent.com/FeynCalc/feynhelpers/master/install.m"], $Failed];
    If[impRes =!= $Failed,
      Check[InstallFeynHelpers[InstallFeynHelpersTo -> fhTarget, AutoOverwriteFeynHelpersDirectory -> True], $Failed]
    ];
    If[!fhInstalledQ[fhTarget],
      gitInstallFallback["https://github.com/FeynCalc/feynhelpers.git", "FeynHelpers", "", fhTarget]
    ]
  ]
];
fhRoot = If[fhInstalledQ[fhTarget], fhTarget, Missing["NotFound"]];
If[!dryRunQ && MissingQ[fhRoot],
  AppendTo[failedPkgs, "FeynHelpers"];
  Print["  [FAIL   ] Install FeynHelpers into ", fhTarget]];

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

(* 6. Optional extras: Package-X (OneLoop.m via FeynHelpers, full X 2.1.1) and
      the LoopTools MathLink executable for FeynHelpers.  Never fatal: failures
      here are reported as warnings and do not add to failedPkgs.  Full X is
      only downloaded when FEYNALL_WL_EXTRAS=1 (setup_deps.sh --with-extras). *)
extrasQ = envFlagTrueQ["FEYNALL_WL_EXTRAS"];
oneLoopM = If[MissingQ[fhRoot], Missing["NotFound"],
  FileNameJoin[{fhRoot, "ExternalTools", "OneLoopFromPackageX", "OneLoop.m"}]];
If[StringQ[oneLoopM] && FileExistsQ[oneLoopM],
  Print["  [FOUND  ] Package-X core (OneLoop.m bundled with FeynHelpers: ", oneLoopM, ")"],
  Print["  [INFO   ] Package-X core OneLoop.m not found (ships with FeynHelpers >= 2)"]
];

pxLoc = appInstalledQ["X"];
Which[
  !MissingQ[pxLoc] && !forceQ,
  Print["  [FOUND  ] Package-X      (", FileNameJoin[{pxLoc, "X"}], ")"],

  !extrasQ,
  Print["  [INFO   ] Package-X      full X 2.1.1 not installed (optional; enable with setup_deps.sh --with-extras --with-wl)"],

  dryRunQ,
  Print["  [MISSING] Package-X      -> would install X 2.1.1 (McMule mirror) into ", FileNameJoin[{targetAppsDir, "X"}]],

  True,
  Print["  [MISSING] Package-X      -> installing X 2.1.1 (McMule mirror)..."];
  Module[{url = "https://mule-tools.gitlab.io/package-x/downloads/X-2.1.1-patched-2.zip",
          tmp, zip, ok = False, proc},
    tmp = FileNameJoin[{$TemporaryDirectory, "feynall_px_" <> ToString[RandomInteger[{100000, 999999}]]}];
    Quiet[CreateDirectory[tmp, CreateIntermediateDirectories -> True]];
    zip = FileNameJoin[{tmp, "X.zip"}];
    If[Quiet[Check[URLDownload[url, zip], $Failed]] === $Failed || !FileExistsQ[zip],
      proc = Quiet[RunProcess[{"curl", "-fsSL", "-o", zip, url}]]
    ];
    If[FileExistsQ[zip] && Quiet[Check[ExtractArchive[zip, tmp], $Failed]] =!= $Failed &&
       DirectoryQ[FileNameJoin[{tmp, "X"}]],
      Quiet[CreateDirectory[targetAppsDir, CreateIntermediateDirectories -> True]];
      If[DirectoryQ[FileNameJoin[{targetAppsDir, "X"}]],
        Quiet[DeleteDirectory[FileNameJoin[{targetAppsDir, "X"}], DeleteContents -> True]]];
      ok = CopyDirectory[FileNameJoin[{tmp, "X"}], FileNameJoin[{targetAppsDir, "X"}]] =!= $Failed;
    ];
    Quiet[DeleteDirectory[tmp, DeleteContents -> True]];
    If[ok,
      Print["  [OK     ] Package-X      installed -> ", FileNameJoin[{targetAppsDir, "X"}]],
      Print["  [WARN   ] Package-X      download/extract failed (optional; PaXEvaluate still works via FeynHelpers OneLoop.m)"]
    ];
  ]
];

ltExe = SelectFirst[
  {Environment["FEYNALL_LOOPTOOLS_MLINK"],
   FileNameJoin[{homeDir, ".feynall", "bin", "LoopTools"}],
   FileNameJoin[{homeDir, ".feynall", "opt", "looptools", "bin", "LoopTools"}]},
  StringQ[#] && # =!= "" && FileType[#] === File &, Missing["NotFound"]];
ltTarget = If[MissingQ[fhRoot], Missing["NotFound"],
  FileNameJoin[{fhRoot, "ExternalTools", "LoopTools", "LoopTools"}]];
Which[
  StringQ[ltTarget] && FileExistsQ[ltTarget],
  Print["  [FOUND  ] LoopTools MathLink (", ltTarget, ")"],

  !extrasQ,
  Print["  [SKIP   ] LoopTools MathLink (optional extras disabled)"],

  MissingQ[ltExe],
  Print["  [INFO   ] LoopTools MathLink exe not built (optional; setup_deps.sh --with-extras builds it when mcc is available)"],

  MissingQ[ltTarget],
  Print["  [INFO   ] LoopTools MathLink exe at ", ltExe, " (FeynHelpers not found; use LToolsLoadLibrary[LToolsPath -> ...])"],

  dryRunQ,
  Print["  [MISSING] LoopTools link -> would copy ", ltExe, " -> ", ltTarget],

  True,
  Quiet[CreateDirectory[DirectoryName[ltTarget], CreateIntermediateDirectories -> True]];
  If[CopyFile[ltExe, ltTarget, OverwriteTarget -> True] =!= $Failed,
    Quiet[RunProcess[{"chmod", "+x", ltTarget}]];
    Print["  [OK     ] LoopTools MathLink -> ", ltTarget],
    Print["  [WARN   ] Could not copy LoopTools MathLink exe to ", ltTarget, " (use LToolsPath option instead)"]
  ]
];

Print["========================================================================"];
If[Length[failedPkgs] > 0,
  Print[" Finished with ", Length[failedPkgs], " failed package(s): ", StringRiffle[failedPkgs, ", "]];
  Print["========================================================================"];
  Exit[1],
  Print[" Done checking Wolfram Language packages."];
  Print["========================================================================"];
];
