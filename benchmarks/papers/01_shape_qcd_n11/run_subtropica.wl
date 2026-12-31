(* ============================================================================
   FeynALL Benchmark 01: SubTropica Analytic Evaluation of Diagram N11 Master M
   Reference: 组会1228.pdf Slide 20; Davydychev-Kalmykov hep-th/0012189
   Master integral: M = I(1, 0, 1, 1, 0, 0, 0) at p^2 = mb^2, n^2 = 0, p.n = pn
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Needs["SubTropica`"];
eps = SubTropica`eps;

Module[{tStart, tInt, tPost, sq, prop, kin, a, raw, hasBuiltinPropSign, extMult, mi, miNorm, C11, B11, outAssoc, outFile},
  tStart = AbsoluteTime[];

  a = {1, 0, 1, 1, 0, 0, 0};
  sq[x_] := CenterDot[x, x];
  prop = {
    sq[k1],
    sq[k2],
    sq[k1 + k2],
    sq[k2 - p] - mb^2,
    sq[k1 + p] - mb^2,
    CenterDot[k1, momlc],
    CenterDot[k2, momlc]
  };
  kin = {
    sq[p] -> mb^2,
    sq[momlc] -> 0,
    CenterDot[p, momlc] -> pn,
    CenterDot[momlc, p] -> pn
  };

  {tInt, raw} = AbsoluteTiming[
    STIntegrate[
      prop,
      "Exponents" -> a,
      "Substitutions" -> kin,
      "LoopMomenta" -> {k1, k2},
      "Order" -> 1,
      "MethodPolysAndPairs" -> "Standard"
    ]
  ];

  (* Universal Form-2 sign: v1.2.x omits (-1)^Total[a], while v2.0.0+ applies
     stPropagatorSignPhase[Total[combinedExponents]] directly in STSymanzik. *)
  hasBuiltinPropSign = (Names["SubTropica`Private`stPropagatorSignPhase"] =!= {});
  extMult = If[hasBuiltinPropSign, 1, (-1)^Total[a]];
  {tPost, {mi, miNorm, B11}} = AbsoluteTiming[
    Module[{m, mn, c11, b11},
      m = extMult * raw /. {
        SubTropica`mzv[2] -> Pi^2/6, Global`mzv[2] -> Pi^2/6,
        SubTropica`mzv -> Zeta, Global`mzv -> Zeta
      };
      mn = FullSimplify[Series[Normal[m] * mb^(4*eps - 2), {eps, 0, 1}], mb > 0];
      c11 = 2*(1 - eps^2)*(1 - 2*eps) / ((1 - 4*eps)*mb^2);
      b11 = FullSimplify[Series[c11 * Normal[m] * mb^(4*eps), {eps, 0, 0}], mb > 0];
      {m, mn, b11}
    ]
  ];

  Print["[Benchmark 01][SubTropica] M / (mb^2)^(1-2*eps) = ", Normal[miNorm]];
  Print["[Benchmark 01][SubTropica] B11 / (mb^2)^(-2*eps) = ", Normal[B11]];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_subtropica.json"}];
  outAssoc = <|
    "benchmark_id" -> "01_shape_qcd_n11",
    "engine" -> If[TrueQ[SubTropica`$HyperFLINTAvailable], "HyperFLINT", "HyperIntica"],
    "sign_factor_applied" -> (-1)^Total[a],
    "external_sign_multiplier" -> extMult,
    "subtropica_builtin_propagator_sign" -> hasBuiltinPropSign,
    "M_normalized_wl" -> ToString[Normal[miNorm], InputForm],
    "B11_normalized_wl" -> ToString[Normal[B11], InputForm],
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"integrate_sec" -> N[tInt], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
];
