(* ============================================================================
   FeynALL Benchmark 02: AMFlow 30-Digit Numerical Cross-Check of 2L Triangle-Box
   Euclidean point: p1^2 = -4/7, p2^2 = -1/21, (p1+p2)^2 = -1 (z=1/3, zb=1/7)
   Expected: eps^0 = 37.1772053054109122834529228561188424 (UV/IR finite)
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{tStart, tSetup, tSolve, tPost, amflowDir, sol, rawVal, msbarSer,
        targetMaxOrd = 0, prec = 30, epsOrder = 6, outFile, coeffs, outAssoc},
  tStart = AbsoluteTime[];
  amflowDir = Environment["AMFLOW_PATH"];
  If[amflowDir === $Failed || !DirectoryQ[amflowDir], amflowDir = "."];

  {tSetup, Null} = AbsoluteTiming[
    Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
    SetAMFOptions["D0" -> 4];
    Quiet[SetAMFOptions["RecursionMode" -> "AMF"]];

    AMFlowInfo["Family"] = tribox2l;
    AMFlowInfo["Loop"] = {k1, k2};
    AMFlowInfo["Leg"] = {p1, p2, p3};
    AMFlowInfo["Conservation"] = {p3 -> -p1 - p2};
    AMFlowInfo["Replacement"] = {
      p1^2 -> -MM1,
      p2^2 -> -MM2,
      (p1 + p2)^2 -> -MM3
    };
    AMFlowInfo["Propagator"] = {
      k1^2,
      (k1 - p1)^2,
      (k2 - p2)^2,
      k2^2,
      (k2 - p1 - p2)^2,
      (k1 + k2 - p1 - p2)^2,
      (k1 - p2)^2
    };
    AMFlowInfo["Numeric"] = {MM1 -> 4/7, MM2 -> 1/21, MM3 -> 1};
    AMFlowInfo["NThread"] = 4;
  ];

  {tSolve, sol} = AbsoluteTiming[
    SolveIntegrals[{j[tribox2l, 1, 1, 1, 1, 1, 1, 0]}, prec, epsOrder]
  ];

  {tPost, coeffs} = AbsoluteTiming[
    rawVal = Normal[j[tribox2l, 1, 1, 1, 1, 1, 1, 0] /. sol];
    msbarSer = Series[Normal[Series[rawVal * Exp[2*Global`eps*EulerGamma], {Global`eps, 0, targetMaxOrd + 2}]], {Global`eps, 0, targetMaxOrd}];
    Association @ Table[
      Module[{c = N[SeriesCoefficient[msbarSer, {Global`eps, 0, k}], prec + 5]},
        ToString[k] -> <|"re" -> ToString[Re[c], InputForm], "im" -> ToString[Im[c], InputForm]|>
      ],
      {k, -4, targetMaxOrd}
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_amflow.json"}];
  outAssoc = <|
    "benchmark_id" -> "02_subtropica_paper",
    "precision_digits" -> prec,
    "amflow_epsorder_used" -> epsOrder,
    "eps_coefficients" -> coeffs,
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"setup_sec" -> N[tSetup], "solve_sec" -> N[tSolve], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 02][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
