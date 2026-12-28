(* ============================================================================
   FeynALL Benchmark 03: AMFlow Official CPC 2023 Paper Reproduction
   Reference: Liu & Ma, Comput. Phys. Commun. 283 (2023) 108565 (arXiv:2201.11669)
   Evaluates j[tt, 1,1,1,1,1,1,1,-2,-1] at physical s = 30, t = -10/3, m^2 = 1
   Uses bare AMFlow measure (no Exp[2*eps*EulerGamma]) to match Eq. (52) verbatim.
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

Module[{tStart, tSetup, tSolve, tPost, amflowDir, sol, rawVal, truncSer,
        targetMaxOrd = 0, prec = 20, epsOrder = 6, outFile, coeffs, outAssoc},
  tStart = AbsoluteTime[];
  amflowDir = Environment["AMFLOW_PATH"];
  If[amflowDir === $Failed || !DirectoryQ[amflowDir], amflowDir = "."];

  {tSetup, Null} = AbsoluteTiming[
    Get[FileNameJoin[{amflowDir, "AMFlow.m"}]];
    SetAMFOptions["D0" -> 4];
    (* Physical kinematics s = 30 > 4*msq: MUST use "AMF", never "FT" *)
    Quiet[SetAMFOptions["RecursionMode" -> "AMF"]];

    AMFlowInfo["Family"] = tt;
    AMFlowInfo["Loop"] = {l1, l2};
    AMFlowInfo["Leg"] = {p1, p2, p3, p4};
    AMFlowInfo["Conservation"] = {p4 -> -p1 - p2 - p3};
    AMFlowInfo["Replacement"] = {
      p1^2 -> 0, p2^2 -> 0, p3^2 -> msq, p4^2 -> msq,
      (p1 + p2)^2 -> s, (p1 + p3)^2 -> t
    };
    AMFlowInfo["Propagator"] = {
      l1^2,
      (l1 + p1)^2,
      (l1 + p1 + p2)^2,
      l2^2,
      (l2 + p3)^2 - msq,
      (l2 + p3 + p4)^2,
      (l1 + l2)^2,
      (l1 + p3)^2,
      (l2 + p1)^2
    };
    AMFlowInfo["Numeric"] = {s -> 30, t -> -10/3, msq -> 1};
    AMFlowInfo["NThread"] = 4;
  ];

  (* epsOrder = targetMaxOrd + 2*L + headroom = 0 + 4 + 2 = 6 *)
  {tSolve, sol} = AbsoluteTiming[
    SolveIntegrals[{j[tt, 1, 1, 1, 1, 1, 1, 1, -2, -1]}, prec, epsOrder]
  ];

  {tPost, coeffs} = AbsoluteTiming[
    rawVal = Normal[j[tt, 1, 1, 1, 1, 1, 1, 1, -2, -1] /. sol];
    truncSer = Series[rawVal, {Global`eps, 0, targetMaxOrd}];
    Association @ Table[
      Module[{c = N[SeriesCoefficient[truncSer, {Global`eps, 0, k}], prec + 5]},
        ToString[k] -> <|"re" -> ToString[Re[c], InputForm], "im" -> ToString[Im[c], InputForm]|>
      ],
      {k, -4, targetMaxOrd}
    ]
  ];

  outFile = FileNameJoin[{DirectoryName[$InputFileName], "out_amflow.json"}];
  outAssoc = <|
    "benchmark_id" -> "03_amflow_doublebox",
    "precision_digits" -> prec,
    "amflow_epsorder_used" -> epsOrder,
    "recursion_mode" -> "AMF",
    "msbar_factor_applied" -> False,
    "eps_coefficients" -> coeffs,
    "timing_sec" -> N[AbsoluteTime[] - tStart],
    "phase_timings" -> <|"setup_sec" -> N[tSetup], "solve_sec" -> N[tSolve], "postprocess_sec" -> N[tPost]|>
  |>;
  Export[outFile, outAssoc, "JSON"];
  Print["[Benchmark 03][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
