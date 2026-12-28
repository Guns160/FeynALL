(* ============================================================================
   FeynALL Benchmark 05: SubTropica Analytic Evaluation of 2-Loop QCD Form Factors
   Reference: Gehrmann, Huber, Maitre, Phys. Lett. B 622 (2005) 295 (hep-ph/0507061)
   Computes A4 [1,1,1,0,1,0,0] and crossed non-planar triangle A6 [1,1,1,1,1,1,0]
   at Euclidean q^2 = (p1 + p2)^2 = -1 in canonical MS-bar normalization.
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Needs["SubTropica`"];
eps = SubTropica`eps;

Module[{tStart, tA4, tA6, sq, prop, kin, rawA4, rawA6, resA4, resA6, outFile, outAssoc},
  tStart = AbsoluteTime[];

  sq[x_] := CenterDot[x, x];
  prop = {
    sq[k1],
    sq[k2],
    sq[k1 - p1 - p2],
    sq[k1 - k2],
    sq[k1 - k2 - p2],
    sq[k2 - p1],
    sq[k1 - p1]
  };
  kin = {
    sq[p1] -> 0,
    sq[p2] -> 0,
    CenterDot[p1, p2] -> -1/2,
    CenterDot[p2, p1] -> -1/2
  };

  (* A4: Total[{1,1,1,0,1,0,0}] = 4 => (-1)^4 = +1 *)
  {tA4, rawA4} = AbsoluteTiming[
    STIntegrate[
      prop,
      "Exponents" -> {1, 1, 1, 0, 1, 0, 0},
      "Substitutions" -> kin,
      "LoopMomenta" -> {k1, k2},
      "Order" -> 1,
      "MethodPolysAndPairs" -> "Standard"
    ]
  ];
  resA4 = FullSimplify[Normal[(-1)^4 * rawA4 /. {SubTropica`mzv[2] -> Pi^2/6, SubTropica`mzv -> Zeta}]];

  (* A6: Total[{1,1,1,1,1,1,0}] = 6 => (-1)^6 = +1 *)
  {tA6, rawA6} = AbsoluteTiming[
    STIntegrate[
      prop,
      "Exponents" -> {1, 1, 1, 1, 1, 1, 0},
      "Substitutions" -> kin,
      "LoopMomenta" -> {k1, k2},
      "Order" -> 1,
      "MethodPolysAndPairs" -> "Standard"
    ]
  ];
  resA6 = FullSimplify[Normal[(-1)^6 * rawA6 /. {SubTropica`mzv[2] -> Pi^2/6, SubTropica`mzv -> Zeta}]];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_subtropica.json"}];
  outAssoc = <|
    "benchmark_id" -> "05_classic_2loop_qcd",
    "engine" -> If[TrueQ[SubTropica`$HyperFLINTAvailable], "HyperFLINT", "HyperIntica"],
    "A4_wl" -> ToString[resA4, InputForm],
    "A6_wl" -> ToString[resA6, InputForm],
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"A4_sec" -> N[tA4], "A6_sec" -> N[tA6]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 05][SubTropica] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
