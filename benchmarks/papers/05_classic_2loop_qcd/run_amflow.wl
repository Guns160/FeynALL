(* ============================================================================
   FeynALL Benchmark 05: AMFlow 30-Digit Numerical Cross-Check (GHM A4 & A6)
   Reference: Gehrmann, Huber, Maitre, Phys. Lett. B 622 (2005) 295 (hep-ph/0507061)
   Euclidean point q^2 = (p1 + p2)^2 = -1, canonical MS-bar measure (Exp[2*eps*EulerGamma])
   Enforces epsorder = targetMaxOrd + 2*L + 2 = 1 + 4 + 2 = 7 (headroom = 2).
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{tStart, tSetup, tSolve, tPost, amflowDir, sol, targetMaxOrd = 1, prec = 30,
        epsOrder = 7, targets, outFile, resMap, outAssoc},
  tStart = AbsoluteTime[];
  amflowDir = Environment["AMFLOW_PATH"];
  If[amflowDir === $Failed || !DirectoryQ[amflowDir], amflowDir = "."];

  {tSetup, Null} = AbsoluteTiming[
    Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
    SetAMFOptions["D0" -> 4];
    Quiet[SetAMFOptions["RecursionMode" -> "AMF"]];

    AMFlowInfo["Family"] = ff2l_np;
    AMFlowInfo["Loop"] = {k1, k2};
    AMFlowInfo["Leg"] = {p1, p2, q};
    AMFlowInfo["Conservation"] = {q -> -p1 - p2};
    AMFlowInfo["Replacement"] = {p1^2 -> 0, p2^2 -> 0, (p1 + p2)^2 -> qsq};
    AMFlowInfo["Propagator"] = {
      k1^2,
      k2^2,
      (k1 - p1 - p2)^2,
      (k1 - k2)^2,
      (k1 - k2 - p2)^2,
      (k2 - p1)^2,
      (k1 - p1)^2
    };
    AMFlowInfo["Numeric"] = {qsq -> -1};
    AMFlowInfo["NThread"] = 4;
  ];

  targets = {
    j[ff2l_np, 1, 1, 1, 0, 1, 0, 0],
    j[ff2l_np, 1, 1, 1, 1, 1, 1, 0]
  };

  {tSolve, sol} = AbsoluteTiming[
    SolveIntegrals[targets, prec, epsOrder]
  ];

  {tPost, resMap} = AbsoluteTiming[
    Association @ MapThread[
      Function[{label, tInt},
        Module[{rawVal, msbarSer},
          rawVal = Normal[tInt /. sol];
          msbarSer = Series[Normal[Series[rawVal * Exp[2*Global`eps*EulerGamma], {Global`eps, 0, targetMaxOrd + 2}]], {Global`eps, 0, targetMaxOrd}];
          label -> Association @ Table[
            Module[{c = N[SeriesCoefficient[msbarSer, {Global`eps, 0, k}], prec + 5]},
              ToString[k] -> <|"re" -> ToString[Re[c], InputForm], "im" -> ToString[Im[c], InputForm]|>
            ],
            {k, -4, targetMaxOrd}
          ]
        ]
      ],
      {{"ghm_2L_A4_formfactor", "ghm_2L_A6_crossed_triangle"}, targets}
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_amflow.json"}];
  outAssoc = <|
    "benchmark_id" -> "05_classic_2loop_qcd",
    "precision_digits" -> prec,
    "amflow_epsorder_used" -> epsOrder,
    "recursion_mode" -> "AMF",
    "msbar_factor_applied" -> True,
    "results" -> resMap,
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"setup_sec" -> N[tSetup], "solve_sec" -> N[tSolve], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 05][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
