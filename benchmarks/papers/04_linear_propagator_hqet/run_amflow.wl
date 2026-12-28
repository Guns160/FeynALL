(* ============================================================================
   FeynALL Benchmark 04: AMFlow Linear Propagator Reproduction (arXiv:2201.11636)
   Reproduces Sec. III Eq. (11) & Eq. (26):
     I_(1,1) = int d^D l / (i Pi^(D/2)) 1 / ((l^2 + i0)(l.n + 1 + i0)), n^2 = -1
   Enforces:
     - RecursionMode -> "AMF" (linear propagator MUST use AMF, never FT!)
     - epsorder = targetMaxOrd + 2*L + 2 = 2 + 2 + 2 = 6 (headroom = 2)
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{tStart, tSetup, tSolve, tPost, amflowDir, sol, rawVal, truncSer,
        targetMaxOrd = 2, prec = 20, epsOrder = 6, outFile, coeffs, outAssoc},
  tStart = AbsoluteTime[];
  amflowDir = Environment["AMFLOW_PATH"];
  If[amflowDir === $Failed || !DirectoryQ[amflowDir], amflowDir = "."];

  {tSetup, Null} = AbsoluteTiming[
    Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
    SetAMFOptions["D0" -> 4];
    Quiet[SetAMFOptions["RecursionMode" -> "AMF"]];

    AMFlowInfo["Family"] = gaugelink1l;
    AMFlowInfo["Loop"] = {l1};
    AMFlowInfo["Leg"] = {n};
    AMFlowInfo["Conservation"] = {};
    AMFlowInfo["Replacement"] = {n^2 -> -1};
    AMFlowInfo["Propagator"] = {l1^2, l1*n + 1};
    AMFlowInfo["Numeric"] = {};
    AMFlowInfo["NThread"] = 4;
  ];

  {tSolve, sol} = AbsoluteTiming[
    SolveIntegrals[{j[gaugelink1l, 1, 1]}, prec, epsOrder]
  ];

  {tPost, coeffs} = AbsoluteTiming[
    rawVal = Normal[j[gaugelink1l, 1, 1] /. sol];
    truncSer = Series[rawVal, {Global`eps, 0, targetMaxOrd}];
    Association @ Table[
      Module[{c = N[SeriesCoefficient[truncSer, {Global`eps, 0, k}], prec + 5]},
        ToString[k] -> <|"re" -> ToString[Re[c], InputForm], "im" -> ToString[Im[c], InputForm]|>
      ],
      {k, -1, targetMaxOrd}
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_amflow.json"}];
  outAssoc = <|
    "benchmark_id" -> "04_linear_propagator_hqet",
    "precision_digits" -> prec,
    "amflow_epsorder_used" -> epsOrder,
    "recursion_mode" -> "AMF",
    "msbar_factor_applied" -> False,
    "eps_coefficients" -> coeffs,
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"setup_sec" -> N[tSetup], "solve_sec" -> N[tSolve], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 04][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
