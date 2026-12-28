(* ============================================================================
   FeynALL Benchmark 04: SubTropica 2-Loop Eikonal / Soft Anomalous Dimension
   Reference: Gardi & Zhu (arXiv:2509.18017 Eq. D.11), SubTropica (arXiv:2604.20954
              Sec. 4.2, PaperChecks.wl Lstlisting 22), 组会1228.pdf Slides 21-22
   Demonstrates linear/eikonal propagators, negative numerator exponent (-1),
   custom Normalization -> -(4 Exp[EulerGamma])^(2 eps), Gauge -> {x5 -> 1},
   and MethodPolysAndPairs -> "Standard".
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Needs["SubTropica`"];
eps = SubTropica`eps;

Module[{tStart, tInt, basisProp, basisExp, basisKin, raw, cleaned, outFile, outAssoc},
  tStart = AbsoluteTime[];

  basisProp = {
    CenterDot[k[1], k[1]],
    CenterDot[k[2], k[2]],
    CenterDot[k[1] + k[2], k[1] + k[2]],
    CenterDot[v[1], k[1]] - 1,
    CenterDot[v[2], k[2]] - 1,
    -CenterDot[beta, k[1] + k[2]],
    CenterDot[v[2], k[1]],
    CenterDot[beta, k[2]],
    CenterDot[v[1], k[2]]
  };
  basisExp = {1, 1, 1, 1, 1, 1, -1, 0, 0};
  basisKin = {
    CenterDot[v[1], v[1]] -> 1,
    CenterDot[v[2], v[2]] -> 1,
    CenterDot[v[1], beta] -> -y,
    CenterDot[v[2], beta] -> -1,
    CenterDot[beta, beta] -> 0,
    CenterDot[v[1], v[2]] -> -(1/2)*(1/a12 + a12)
  };

  {tInt, raw} = AbsoluteTiming[
    STIntegrate[
      basisProp,
      "Exponents" -> basisExp,
      "Substitutions" -> basisKin,
      "LoopMomenta" -> {k[1], k[2]},
      "Normalization" -> -(4*Exp[EulerGamma])^(2*eps),
      "Order" -> -1,
      "MethodPolysAndPairs" -> "Standard",
      "Gauge" -> {x5 -> 1}
    ]
  ];

  cleaned = Collect[PowerExpand[Normal[raw //. {SubTropica`mzv -> Zeta, Global`mzv -> Zeta}]], eps^___, Simplify];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_subtropica.json"}];
  outAssoc = <|
    "benchmark_id" -> "04_linear_propagator_hqet",
    "target" -> "hqet_soft_ad_2L_eikonal",
    "engine" -> If[TrueQ[SubTropica`$HyperFLINTAvailable], "HyperFLINT", "HyperIntica"],
    "expression_wl" -> ToString[cleaned, InputForm],
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"integrate_sec" -> N[tInt]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 04][SubTropica] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
