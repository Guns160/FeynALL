(* ============================================================================
   FeynALL Benchmark 02: SubTropica Official Paper Benchmarks (arXiv:2604.20954)
   Reproduces PaperChecks.wl Lstlisting 19 (2-loop triangle-box) & Lstlisting 9
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Needs["SubTropica`"];
eps = SubTropica`eps;

Module[{tStart, tTB, tTad, diagTB, ansTB, ansTad, zVal = 1/3, zbVal = 1/7, outFile, outAssoc},
  tStart = AbsoluteTime[];

  (* 1. Lstlisting 19: Two-loop massless triangle-box with rationalizing (zz, zzb) *)
  diagTB = {
    {{{1, 4}, 0}, {{1, 5}, 0}, {{2, 5}, 0}, {{2, 3}, 0}, {{3, 4}, 0}, {{4, 5}, 0}},
    {{1, Subscript[M, 1]}, {2, Subscript[M, 2]}, {3, Subscript[M, 3]}}
  };
  {tTB, ansTB} = AbsoluteTiming[
    STIntegrate[
      diagTB,
      "SetProblemID" -> "FeynALL_TriangleBox",
      "Substitutions" -> {MM1 -> (1 - zz)*(1 - zzb), MM2 -> zz*zzb, MM3 -> 1},
      "Order" -> 0
    ]
  ];

  (* 2. Lstlisting 9: Squared massive tadpole with rank-2 tensor numerators *)
  {tTad, ansTad} = AbsoluteTiming[
    STIntegrate[
      {SubTropica`l[1] \[CenterDot] SubTropica`l[1] - mm,
       SubTropica`q[1] \[CenterDot] SubTropica`l[1],
       SubTropica`q[2] \[CenterDot] SubTropica`l[1]},
      "Exponents" -> {2, -1, -1},
      "LoopMomenta" -> {SubTropica`l[1]},
      "Order" -> 2
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_subtropica.json"}];
  outAssoc = <|
    "benchmark_id" -> "02_subtropica_paper",
    "engine" -> If[TrueQ[SubTropica`$HyperFLINTAvailable], "HyperFLINT", "HyperIntica"],
    "triangle_box_wl" -> ToString[Normal[ansTB], InputForm],
    "tensor_tadpole_wl" -> ToString[Simplify[Normal[ansTad], mm > 0], InputForm],
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"triangle_box_sec" -> N[tTB], "tensor_tadpole_sec" -> N[tTad]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 02][SubTropica] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
