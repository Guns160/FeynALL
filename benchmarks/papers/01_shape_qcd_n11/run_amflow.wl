(* ============================================================================
   FeynALL Benchmark 01: AMFlow 2.0/1.x 30-Digit Numerical Cross-Check (Diagram N11)
   Enforces:
     - RecursionMode -> "AMF" (p^2 = mb^2 = +1 > 0 is timelike!)
     - epsorder = targetMaxOrd + 2*L + 2 = 1 + 4 + 2 = 7 (headroom = 2)
     - Multiply padded series by Exp[2*eps*EulerGamma] BEFORE truncating to eps^1
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{tStart, tSetup, tSolve, tPost, amflowDir, sol, rawVal, msbarSer,
        targetMaxOrd = 1, prec = 30, epsOrder = 7, outFile, coeffs, outAssoc},
  tStart = AbsoluteTime[];
  amflowDir = Environment["AMFLOW_PATH"];
  If[amflowDir === $Failed || !DirectoryQ[amflowDir], amflowDir = "."];

  {tSetup, Null} = AbsoluteTiming[
    Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
    SetAMFOptions["D0" -> 4];
    Quiet[SetAMFOptions["RecursionMode" -> "AMF"]];

    AMFlowInfo["Family"] = n11fam;
    AMFlowInfo["Loop"] = {k1, k2};
    AMFlowInfo["Leg"] = {p, momlc};
    AMFlowInfo["Conservation"] = {};
    AMFlowInfo["Replacement"] = {p^2 -> mb^2, momlc^2 -> 0, p*momlc -> pn};
    AMFlowInfo["Propagator"] = {
      k1^2,
      k2^2,
      (k1 + k2)^2,
      (k2 - p)^2 - mb^2,
      (k1 + p)^2 - mb^2,
      k1*momlc,
      k2*momlc
    };
    AMFlowInfo["Numeric"] = {mb -> 1, pn -> 1};
    AMFlowInfo["NThread"] = 4;
  ];

  {tSolve, sol} = AbsoluteTiming[
    SolveIntegrals[{j[n11fam, 1, 0, 1, 1, 0, 0, 0]}, prec, epsOrder]
  ];

  {tPost, coeffs} = AbsoluteTiming[
    rawVal = Normal[j[n11fam, 1, 0, 1, 1, 0, 0, 0] /. sol];
    msbarSer = Series[Normal[Series[rawVal * Exp[2*Global`eps*EulerGamma], {Global`eps, 0, targetMaxOrd + 2}]], {Global`eps, 0, targetMaxOrd}];
    Association @ Table[
      Module[{c = N[SeriesCoefficient[msbarSer, {Global`eps, 0, k}], prec + 5]},
        ToString[k] -> <|"re" -> ToString[Re[c], InputForm], "im" -> ToString[Im[c], InputForm]|>
      ],
      {k, -2, targetMaxOrd}
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_amflow.json"}];
  outAssoc = <|
    "benchmark_id" -> "01_shape_qcd_n11",
    "precision_digits" -> prec,
    "amflow_epsorder_used" -> epsOrder,
    "recursion_mode" -> "AMF",
    "msbar_factor_applied" -> True,
    "eps_coefficients" -> coeffs,
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"setup_sec" -> N[tSetup], "solve_sec" -> N[tSolve], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 01][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
