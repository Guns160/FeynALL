(* ============================================================================
   FeynALL Benchmark 03: SubTropica Cross-Check of 1-Loop Bubble (Eq. 7-8)
   Evaluates massless 1-loop bubble in Euclidean region p^2 = -sE < 0, then
   analytically continues sE -> -1 - I*0+ to match AMFlow Eq. (8) at p^2 = +1.
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Needs["SubTropica`"];
eps = SubTropica`eps;

Module[{tStart, tInt, raw, bareEucl, bareTimelike, outFile, outAssoc},
  tStart = AbsoluteTime[];

  (* Bare normalization -> 1 matches AMFlow bare measure; (-1)^2 = +1 *)
  {tInt, raw} = AbsoluteTiming[
    STIntegrate[
      {CenterDot[l1, l1], CenterDot[l1 + p1, l1 + p1]},
      "Exponents" -> {1, 1},
      "LoopMomenta" -> {l1},
      "Substitutions" -> {CenterDot[p1, p1] -> -sE},
      "Normalization" -> 1,
      "Order" -> 1,
      "MethodPolysAndPairs" -> "Standard"
    ]
  ];

  bareEucl = (-1)^2 * raw /. {SubTropica`mzv[2] -> Pi^2/6, SubTropica`mzv -> Zeta};
  (* Analytic continuation sE = -p^2 - I*0+ -> Exp[-I*Pi] at p^2 = +1 *)
  bareTimelike = Series[Normal[bareEucl] /. Log[sE] -> -I*Pi, {eps, 0, 1}];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_subtropica.json"}];
  outAssoc = <|
    "benchmark_id" -> "03_amflow_doublebox",
    "target" -> "amflow_1L_bubble_timelike",
    "bare_euclidean_wl" -> ToString[Normal[bareEucl], InputForm],
    "bare_timelike_wl" -> ToString[Normal[bareTimelike], InputForm],
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"integrate_sec" -> N[tInt]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 03][SubTropica] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
