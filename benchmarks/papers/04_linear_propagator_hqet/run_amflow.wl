(* ============================================================================
   FeynALL Benchmark 04: AMFlow Linear Propagator Reproduction (arXiv:2201.11636)
   Reproduces Sec. III Eq. (11) & Eq. (26):
     I_(1,1) = int d^D l / (i Pi^(D/2)) 1 / ((l^2 + i0)(l.n + 1 + i0)), n^2 = -1
   Enforces:
     - RecursionMode -> "AMF" (linear propagator MUST use AMF, never FT!)
     - epsorder = targetMaxOrd + 2*L + 2 = 2 + 2 + 2 = 6 (headroom = 2)
   ============================================================================ *)
$CharacterEncoding = "UTF-8";

(* 在解析后面的求解表达式之前先加载包，避免绑定到 Global` 同名符号。 *)
work = DirectoryName[ExpandFileName[$InputFileName]];
plugin = Environment["FEYNALL_PLUGIN_ROOT"];
If[!StringQ[plugin] || plugin === "", plugin = FileNameJoin[{DirectoryName[work, 3], "plugins", "feynall"}]];
amflowDir = Environment["AMFLOW_PATH"];
If[!StringQ[amflowDir] || amflowDir === "", amflowDir = FileNameJoin[{plugin, "engines", "amflow"}]];
bladeDir = Environment["FEYNALL_BLADE_DIR"];
If[!StringQ[bladeDir] || bladeDir === "",
  With[{bladeRoot = FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade"}]},
    bladeDir = SelectFirst[
      Join[
        Which[
          $SystemID === "MacOSX-ARM64",
            {FileNameJoin[{bladeRoot, "apple-silicon", "blade"}], FileNameJoin[{bladeRoot, "apple-silicon"}]},
          StringStartsQ[$SystemID, "Linux"],
            {FileNameJoin[{bladeRoot, "linux", "blade"}], FileNameJoin[{bladeRoot, "linux"}]},
          True, {}
        ],
        {bladeRoot}
      ],
      Function[dir, AllTrue[{"Blade.wl", "install.m"}, FileType[FileNameJoin[{dir, #}]] === File &]],
      ""
    ]
  ]
];
If[!StringQ[bladeDir] || bladeDir === "" ||
   !AllTrue[{"Blade.wl", "install.m"}, FileType[FileNameJoin[{bladeDir, #}]] === File &],
  Print["[Benchmark 04] Missing Blade installation"]; Exit[1]];
If[CheckAbort[Get[FileNameJoin[{amflowDir, "AMFlow.m"}]], $Failed] === $Failed, Exit[1]];
Blade`$BladePath = ExpandFileName[bladeDir];
If[CheckAbort[SetReductionOptions["IBPReducer" -> "Blade"], $Failed] === $Failed ||
   AMFlow`Private`$IBPReducer =!= "Blade", Exit[1]];

Module[{tStart, tSetup, tSolve, tPost, sol, rawVal, truncSer,
        targetMaxOrd = 2, prec = 20, epsOrder = 6, outFile, coeffs, outAssoc, fmt},
  tStart = AbsoluteTime[];
  tSetup = First@AbsoluteTiming[
    SetAMFOptions["D0" -> 4, "RecursionMode" -> "AMF", "DESolver" -> "MMA", "UseCache" -> False];

    AMFlowInfo["Family"] = gaugelink1l;
    AMFlowInfo["Loop"] = {l1};
    AMFlowInfo["Leg"] = {n};
    AMFlowInfo["Conservation"] = {};
    AMFlowInfo["Replacement"] = {n^2 -> -1};
    AMFlowInfo["Propagator"] = {l1^2, l1*n + 1};
    AMFlowInfo["Numeric"] = {};
    AMFlowInfo["Prescription"] = {1};
    AMFlowInfo["Cut"] = {0,0};
    AMFlowInfo["NThread"] = 1;
  ];

  {tSolve, sol} = AbsoluteTiming[
    CheckAbort[SolveIntegrals[{j[gaugelink1l, 1, 1]}, prec, epsOrder], $Failed]
  ];
  If[!MatchQ[sol, {__Rule}] || !DuplicateFreeQ[Keys[sol]] || !MemberQ[Keys[sol], j[gaugelink1l, 1, 1]], Exit[1]];
  fmt[x_] := ToString[NumberForm[x, {Infinity, prec}, ExponentFunction -> (Null &)], OutputForm];
  {tPost, coeffs} = AbsoluteTiming[
    rawVal = j[gaugelink1l, 1, 1] /. sol;
    If[!FreeQ[rawVal, _j | $Failed | $Aborted | Indeterminate | _DirectedInfinity] ||
      If[Head[rawVal] === SeriesData, rawVal[[1]] =!= Global`eps || rawVal[[6]] =!= 1 || rawVal[[5]] <= targetMaxOrd,
        !TrueQ[Exponent[rawVal, Global`eps] >= targetMaxOrd]], Exit[1]];
    truncSer = Series[Normal[rawVal], {Global`eps, 0, targetMaxOrd}];
    If[!TrueQ[Abs[SeriesCoefficient[truncSer, {Global`eps, 0, -2}]] < 10^-16] ||
       !TrueQ[Abs[SeriesCoefficient[truncSer, {Global`eps, 0, -1}]] > 10^-16], Exit[1]];
    Association @ Table[
      Module[{c = N[SeriesCoefficient[truncSer, {Global`eps, 0, k}], prec + 5]},
        If[!NumberQ[c], Exit[1]];
        ToString[k] -> <|"re" -> fmt[Re[c]], "im" -> fmt[Im[c]]|>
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
  If[Export[outFile, Join[outAssoc, <|"ibp_reducer" -> AMFlow`Private`$IBPReducer|>], "RawJSON"] === $Failed, Exit[1]];
  Print["[Benchmark 04][AMFlow] Done in ", NumberForm[outAssoc["timing_sec"], {6, 3}], " s."];
];
