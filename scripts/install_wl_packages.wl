(* ::Package:: *)
(* ============================================================================
   FeynALL Smart Incremental Wolfram Language Package Installer
   Checks BOTH $UserBaseDirectory and legacy Mathematica/Wolfram directories
   (handling Wolfram 14.1+ path split) and ONLY installs missing packages.

   Usage:
     wolframscript -file scripts/install_wl_packages.wl
     wolframscript -file scripts/install_wl_packages.wl --dry-run
   ============================================================================ *)

$CharacterEncoding = "UTF-8";

args = Rest[$ScriptCommandLine];
dryRunQ = MemberQ[args, "--dry-run"];
forceQ = MemberQ[args, "--force"];

homeDir = $HomeDirectory;
enginesDir = FileNameJoin[{homeDir, ".feynall", "engines"}];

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

Print["========================================================================"];
Print[" FeynALL Incremental Mathematica Package Check (dryRun=", dryRunQ, ")"];
Print[" Wolfram Version: ", $Version];
Print[" $UserBaseDirectory: ", $UserBaseDirectory];
Print["========================================================================"];

(* 1. FeynCalc (+ FeynArts) *)
fcLoc = appInstalledQ["FeynCalc"];
If[!MissingQ[fcLoc] && !forceQ,
  Print["  [FOUND  ] FeynCalc       (", fcLoc, ")"],
  Print["  [MISSING] FeynCalc+FeynArts -> ", If[dryRunQ, "would install via official FeynCalc installer", "installing..."]];
  If[!dryRunQ,
    Import["https://raw.githubusercontent.com/FeynCalc/feyncalc/master/install.m"];
    InstallFeynCalc[InstallFeynCalcDevelopmentVersion -> False, AutoOverwriteFeynCalcDirectory -> True, InstallFeynArts -> True];
  ];
];

(* 2. FeynHelpers *)
fhLoc = appInstalledQ["FeynHelpers"];
If[!MissingQ[fhLoc] && !forceQ,
  Print["  [FOUND  ] FeynHelpers    (", fhLoc, ")"],
  Print["  [MISSING] FeynHelpers    -> ", If[dryRunQ, "would install via official FeynHelpers installer", "installing..."]];
  If[!dryRunQ,
    Import["https://raw.githubusercontent.com/FeynCalc/feynhelpers/master/install.m"];
    InstallFeynHelpers[AutoOverwriteFeynHelpersDirectory -> True];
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
  If[!dryRunQ, PacletInstall["https://subtropi.ca/SubTropica.paclet"]];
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
Print[" Done checking Wolfram Language packages."];
Print["========================================================================"];
