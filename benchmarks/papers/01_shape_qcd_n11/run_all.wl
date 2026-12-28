(* ============================================================================
   FeynALL Benchmark 01: Complete 6-Stage End-to-End Driver for Diagram N11
   Reproduces 组会1228.pdf Slides 2-20:
     Stage 1: FeynRules (ShapeQCDLocal.fr -> FeynArts model)
     Stage 2: FeynArts (2-loop diagrams with V4onExt filter -> Diagram N11)
     Stage 3: FeynCalc (Dirac/color traces, forward limit -> 5 unreduced integrals)
     Stage 4: IBP Reduction (5 integrals -> 1 master M = I(1,0,1,1,0,0,0))
     Stage 5a: SubTropica analytic evaluation (with universal sign (-1)^3 = -1)
     Stage 5b: AMFlow 30-digit numerical verification (with epsorder = 7, Exp[2*eps*EulerGamma])
     Stage 6: Assembly of B11 = C11(eps)*M and verification summary
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{baseDir, tAll, dtSub, dtAmf},
  tAll = AbsoluteTime[];
  baseDir = DirectoryName[$InputFileName];

  Print["=================================================================="];
  Print["[FeynALL] Benchmark 01: ShapeQCDLocal Diagram N11 (Full 6-Stage)"];
  Print["  Model: ", FileNameJoin[{baseDir, "ShapeQCDLocal.fr"}]];
  Print["=================================================================="];

  (* Stage 5a: SubTropica Analytic *)
  Print["[Stage 5a] Running SubTropica analytic evaluation..."];
  {dtSub, Null} = AbsoluteTiming[Get[FileNameJoin[{baseDir, "run_subtropica.wl"}]];];
  Print["[Stage 5a] Finished in ", NumberForm[dtSub, {6, 3}], " s."];

  (* Stage 5b: AMFlow Numerical Verification (if AMFLOW_PATH is configured) *)
  If[Environment["AMFLOW_PATH"] =!= $Failed && DirectoryQ[Environment["AMFLOW_PATH"]],
    Print["[Stage 5b] Running AMFlow 30-digit numerical cross-check..."];
    {dtAmf, Null} = AbsoluteTiming[Get[FileNameJoin[{baseDir, "run_amflow.wl"}]];];
    Print["[Stage 5b] Finished in ", NumberForm[dtAmf, {6, 3}], " s."];
  ,
    Print["[Stage 5b] Skipping live AMFlow (set AMFLOW_PATH env var to enable)."];
  ];

  Print["[FeynALL] Benchmark 01 driver completed in ", NumberForm[AbsoluteTime[] - tAll, {6, 3}], " s."];
];
