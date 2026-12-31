(* Benchmark 04. The solver has no access to reference values: comparison is
   performed by test_hqet_live.py after fetching the staged job outputs. *)
$CharacterEncoding = "UTF-8";
$HistoryLength = 0;
Global`gaugeLinkStarted = AbsoluteTime[];
work = DirectoryName[ExpandFileName[$InputFileName]];
outFile = FileNameJoin[{work, "out_subtropica.json"}];
wlString[x_] := ToString[x, InputForm];
decimal[x_] := If[TrueQ[x == 0], "0", ToString[NumberForm[N[x, 58], 52,
    ExponentFunction -> (Null &)], OutputForm]];

(* Liu & Ma, Eq. (11). Fix the quadratic Schwinger parameter to 1.
   Completing the square gives l'^2 + t - n^2 t^2/4 + i0. With n^2=-1,
   -F lies below the negative axis. The two propagator signs multiply to +1;
   the measure is bare, NOT MSbar. Evaluate the integral before expanding. *)
gaugeLink[] := Module[{t, s, e, pos, phase, moment, exact, sample, quad, err, coefs},
  pos = t - (-1) t^2/4;
  phase = Exp[I Pi e];
  (* t=4s/(1-s) maps the positive real line to the Euler beta integral. *)
  moment = TimeConstrained[Integrate[pos^(-e), {t, 0, Infinity},
    Assumptions -> 1/2 < e < 1], 12, $TimedOut];
  If[moment === $TimedOut || !FreeQ[moment, _Integrate | _ConditionalExpression],
    moment = 4^(1-e) Integrate[s^(-e) (1-s)^(2 e-2), {s, 0, 1}, Assumptions -> 1/2 < e < 1]];
  If[!FreeQ[moment, _Integrate | _ConditionalExpression | $Failed], Return[$Failed]];
  exact = Gamma[e] phase moment;
  (* A separate quadrature inside the convergence strip; t=4(s/(1-s))^4
     removes both endpoint singularities without continuing the integrand. *)
  sample = 3/4;
  quad = NIntegrate[Evaluate[(pos^(-sample) /. t -> 4 (s/(1-s))^4) 16 s^3/(1-s)^5],
    {s, 0, 1}, WorkingPrecision -> 58, PrecisionGoal -> 38, AccuracyGoal -> 38];
  err = Abs[quad - N[moment /. e -> sample, 55]];
  If[!TrueQ[err < 10^-34], Return[$Failed]];
  coefs = Series[exact, {e, 0, 2}];
  If[Head[coefs] =!= SeriesData || {coefs[[4]], coefs[[5]], coefs[[6]]} =!= {-1, 3, 1}, Return[$Failed]];
  coefs = Table[SeriesCoefficient[coefs, j], {j, -1, 2}];
  If[!VectorQ[N[coefs, 60], NumberQ], Return[$Failed]];
  <|"benchmark_id" -> "04_linear_propagator_hqet", "target" -> "amflow_1L_gauge_link",
    "engine" -> "Wolfram Integrate", "msbar_factor_applied" -> False,
    "moment_wl" -> wlString[moment /. e -> Global`eps],
    "expression_wl" -> wlString[exact /. e -> Global`eps],
    "quadrature_eps" -> "3/4", "quadrature_abs_error" -> N[err, MachinePrecision],
    "eps_coefficients" -> Association@Table[With[{v = N[coefs[[j+2]], 60]},
      ToString[j] -> <|"re" -> decimal[Re[v]], "im" -> decimal[Im[v]]|>], {j, -1, 2}]|>
];

{oneTime, one} = AbsoluteTiming[TimeConstrained[gaugeLink[], 50, $TimedOut]];
If[!AssociationQ[one], Print["Gauge-link integration/check failed: ", one]; Exit[1]];
If[Export[outFile, one, "RawJSON"] === $Failed, Exit[1]];
Print["Gauge-link: ", one["eps_coefficients"]];

(* Gardi & Zhu, Eq. D.11. Use only the bundled engine. Avoid the interactive
   greeting, all-tool scan, user config and eager pool; polymake is probed
   on demand. No STSetupKernel, parallel evaluation or cached integrals. *)
plugin = Environment["FEYNALL_PLUGIN_ROOT"];
If[!StringQ[plugin] || plugin === "", plugin = FileNameJoin[{DirectoryName[work, 3], "plugins", "feynall"}]];
init = FileNameJoin[{plugin, "engines", "subtropica", "Kernel", "init.m"}];
If[!FileExistsQ[init] || Block[{Global`$STSubkernelMode = True}, Get[init]] === $Failed ||
    DownValues[SubTropica`STExpandIntegral] === {}, Print["Bundled SubTropica unavailable"]; Exit[2]];
Global`eps = SubTropica`eps;

(* G(w;1) 的实积分路径上不得有内部极点，两个端点均须收敛。 *)
realPeriodWordQ[w_] := MatchQ[w, {(_Integer | _Rational)..}] && First[w] =!= 1 &&
  Last[w] =!= 0 && AllTrue[w, # <= 0 || # >= 1 &];

(* 只约化固定实点上有明确恒等式的项。先用 shuffle、经典多重对数、
   交替 MZV 与二重对数的 Landen/反射恒等式化简轮廓系数；剩余的 delta 不可直接设零。 *)
reduceEndpoint[expr_] := Module[{res},
  (* HyperIntica 的 ZeroOnePeriod 通用分支可能原样返回 TryReduceZeroOnePeriod[w]。
     对收敛的实路径，按定义恢复精确的 G(w;1)，保留字母顺序和系数。 *)
  res = expr /. HyperIntica`TryReduceZeroOnePeriod[w_List?realPeriodWordQ] :> HyperIntica`Hlog[1, w];
  res = res /. {
    (h_Symbol[1, {-1, 2}] /; SymbolName[h] === "Hlog") :> -Log[2]^2 - h[1, {2, -1}],
    (h_Symbol[1, {0, a_?NumericQ}] /; SymbolName[h] === "Hlog" &&
      (IntegerQ[a] || Head[a] === Rational) && (a < 0 || a > 1)) :> -PolyLog[2, 1/a],
    (h_Symbol[1, {0, 0, a_?NumericQ}] /; SymbolName[h] === "Hlog" &&
      (IntegerQ[a] || Head[a] === Rational) && (a < 0 || a > 1)) :> -PolyLog[3, 1/a],
    (h_Symbol[1, w_List] /; SymbolName[h] === "Hlog" && Length[w] >= 1 &&
      First[w] =!= 1 && Last[w] =!= 0 && SubsetQ[{-1, 0, 1}, Union[w]]) :>
      (HyperIntica`ZeroOnePeriod[w] /. (m_Symbol[n_Integer] /; SymbolName[m] === "mzv" && n > 1) :> Zeta[n]),
    (h_Symbol[n_Integer] /; SymbolName[h] === "mzv" && n > 1) :> Zeta[n],
    PolyGamma[2, 1] -> -2 Zeta[3]
  } /. {
    PolyLog[2, -1/3] -> -PolyLog[2, 1/4] - Log[4/3]^2/2,
    PolyLog[2, 3/4] -> Pi^2/6 - Log[1/4] Log[3/4] - PolyLog[2, 1/4],
    PolyLog[2, 1/2] -> Pi^2/12 - Log[2]^2/2,
    PolyLog[3, 1/2] -> (7/8) Zeta[3] - (Pi^2/12) Log[2] + Log[2]^3/6
  };
  Expand[res //. {
    Log[r_Rational /; r > 0] :> Log[Numerator[r]] - Log[Denominator[r]],
    Log[n_Integer /; n > 1 && !PrimeQ[n]] :> Total[#[[2]] Log[#[[1]]] & /@ FactorInteger[n]]
  }]
];

(* 严格拒收任何未消去的 delta、未求值周期函数、非实路径/发散 Hlog 或残余符号。 *)
validFixedPointValuesQ[values_, e_] := Module[{forbidden},
  forbidden = {
    "delta", "HyperInt", "NOLR", "TryReduceZeroOnePeriod", "STIntegrate",
    "ZeroOnePeriod", "ZeroOnePeriodReduced", "ZeroInfPeriod",
    "ZeroInfPeriodEval", "ZeroInfPeriodAsMpl", "ZeroInfPeriodRescale",
    "Mpl", "mzv"
  };
  FreeQ[values, $Failed | $Aborted | $TimedOut | Indeterminate | _DirectedInfinity |
      _Missing | _Failure | _Integrate | _NIntegrate | _SeriesCoefficient | _SeriesData | _String |
      _ConditionalExpression | _Inactive | Null | e | a12 | y] &&
    FreeQ[values, h_Symbol /; MemberQ[forbidden, SymbolName[h]]] &&
    FreeQ[
      values /. (h_Symbol[1, w_List] /; SymbolName[h] === "Hlog" && realPeriodWordQ[w]) -> 0,
      h_Symbol /; SymbolName[h] === "Hlog"
    ]
];

(* 仅在独立核验入口中数值化。只发送本固定点上实路径的有理字母，
   不将求解器返回的表达式文本送入 shell，也不执行 ginsh 的输出。 *)
fixedPointNumbers[values_, e_] := Module[
    {words, input, inputPath, exe, proc, rows, parseDec, parsed, nums, numeric, series, ms, fmt},
  words = DeleteDuplicates@Cases[values,
    h_Symbol[1, w_List] /; SymbolName[h] === "Hlog" && realPeriodWordQ[w], Infinity];
  nums = {};
  If[words =!= {},
    exe = None;
    Do[
      If[StringQ[cand] && cand =!= "",
        With[{resolved = SubTropica`stResolvePath[cand]},
          If[StringQ[resolved] && FileType[resolved] === File, exe = resolved; Break[]]]],
      {cand, DeleteDuplicates[{SubTropica`$GinshCommand, "ginsh"}]}];
    If[!StringQ[exe] || FileType[exe] =!= File, Return[$Failed]];
    input = "Digits=60:\n" <> StringJoin[("evalf(G(" <> wlString[#[[2]]] <> ",1));\n") & /@ words] <> "exit;\n";
    (* 使用文件模式，避免交互提示符或输入回显进入十进制解析器。 *)
    inputPath = FileNameJoin[{work, CreateUUID["j9-"] <> ".ginsh"}];
    proc = WithCleanup[
      If[Export[inputPath, input, "Text", CharacterEncoding -> "ASCII"] === $Failed,
        $Failed,
        Quiet[Check[TimeConstrained[RunProcess[{exe, inputPath}], 25, $TimedOut], $Failed]]],
      If[FileExistsQ[inputPath], Quiet[DeleteFile[inputPath]]]
    ];
    If[!AssociationQ[proc] || proc["ExitCode"] =!= 0 || StringTrim[proc["StandardError"]] =!= "", Return[$Failed]];
    rows = StringTrim /@ StringSplit[proc["StandardOutput"], "\n"];
    If[Length[rows] =!= Length[words] || !AllTrue[rows,
        StringMatchQ[#, RegularExpression["(?:-?0(?:[.]0+)?|-?[0-9]+[.][0-9]{35,}(?:[Ee][+-]?[0-9]{1,3})?)(?:[+-](?:0(?:[.]0+)?|[0-9]+[.][0-9]{35,}(?:[Ee][+-]?[0-9]{1,3})?)[*]I)?"]] &], Return[$Failed]];
    parseDec[str_] := If[StringMatchQ[str, RegularExpression["[+-]?0(?:[.]0+)?"]], 0, Module[{parts, mant, exp, frac},
      parts = StringSplit[ToLowerCase[str], "e"];
      mant = First[parts]; exp = If[Length[parts] === 2, Last[parts], "0"];
      frac = StringLength[Last[StringSplit[mant, "."]]];
      If[StringStartsQ[mant, "-"], -1, 1] FromDigits[StringDelete[mant, "-" | "+" | "."]] *
        10^(If[StringStartsQ[exp, "-"], -1, 1] FromDigits[StringDelete[exp, "-" | "+"]] - frac)
    ]];
    (* GiNaC 对 |a|<1 的实路径 MPL 做 Holder 变换时会带 ~1e-76*I 舍入残差；
       严格校验虚部 < 1e-45，否则作为分支截线错误拒收。 *)
    parsed = Map[Function[row, Module[{m, reVal, imVal},
      m = StringCases[row, RegularExpression["^(-?(?:0(?:[.]0+)?|[0-9]+[.][0-9]{35,}(?:[Ee][+-]?[0-9]{1,3})?))(?:([+-](?:0(?:[.]0+)?|[0-9]+[.][0-9]{35,}(?:[Ee][+-]?[0-9]{1,3})?))[*]I)?$"] -> {"$1", "$2"}];
      If[Length[m] =!= 1, Return[$Failed, Module]];
      reVal = parseDec[m[[1, 1]]];
      imVal = If[m[[1, 2]] === "", 0, parseDec[m[[1, 2]]]];
      If[!TrueQ[Abs[imVal] < 10^-45], Return[$Failed, Module]];
      reVal
    ]], rows];
    If[!FreeQ[parsed, $Failed], Return[$Failed]];
    nums = parsed];
  numeric = values /. Thread[words -> nums];
  If[!VectorQ[N[numeric, 45], NumberQ], Return[$Failed]];
  (* 自定义负号已处理 Form 2 的符号。去掉额外的 4^(2 eps)，
     与 AMFlow 的 MSbar 输出比较；必须先混合各阶，再截到单极点。 *)
  series = Series[(numeric . e^Range[-4, -1]) / 4^(2 e), {e, 0, -1}];
  ms = N[Table[SeriesCoefficient[series, {e, 0, j}], {j, -4, -1}], 42];
  If[!VectorQ[ms, NumberQ] || !AllTrue[ms, TrueQ[Accuracy[#] >= 30] &], Return[$Failed]];
  fmt[x_] := If[TrueQ[x == 0], "0", ToString[NumberForm[x, 32, ExponentFunction -> (Null &)], OutputForm]];
  AssociationThread[ToString /@ Range[-4, -1], (<|"re" -> fmt[Re[#]], "im" -> fmt[Im[#]]|> & /@ ms)]
];

fixedPointPoles[props_, kin_, powers_, gauge_, norm_, e_, leading_] := Module[
    {raw, values, output, numbers, point = {a12 -> 1/2, y -> 1}, prevDir, scratchDir},
  prevDir = Directory[];
  scratchDir = Quiet[Check[CreateDirectory[], $Failed]];
  If[!StringQ[scratchDir], Return[$Failed]];
  raw = WithCleanup[
    SetDirectory[scratchDir];
    TimeConstrained[CheckAbort[SubTropica`STIntegrate[props,
      "LoopMomenta" -> {k[1], k[2]}, "Substitutions" -> (kin /. point),
      "Exponents" -> powers, "Gauge" -> {gauge}, "Normalization" -> norm,
      "Dimension" -> 4 - 2 e, "ContourDeltaResolution" -> None,
      "MethodPolysAndPairs" -> "Standard", "KernelsAvailable" -> 1,
      "Integrator" -> "HyperIntica", "LROrderBackend" -> "HyperIntica", "Order" -> -1], $Failed], 110, $TimedOut],
    Quiet[SetDirectory[prevDir]];
    If[DirectoryQ[scratchDir], Quiet[DeleteDirectory[scratchDir, DeleteContents -> True]]]
  ];
  If[Head[raw] =!= SeriesData || raw[[1]] =!= e || raw[[2]] =!= 0 ||
      raw[[4]] =!= -4 || raw[[5]] < 0 || raw[[6]] =!= 1, Return[$Failed]];
  values = Table[reduceEndpoint[SeriesCoefficient[raw, j]], {j, -4, -1}];
  If[!validFixedPointValuesQ[values, e] ||
      !TrueQ[FullSimplify[First[values] - (leading /. point)] === 0], Return[$Failed]];
  output = <|"a12" -> "1/2", "y" -> "1", "indices" -> powers, "master" -> "J9",
    "independently_verified_orders" -> {-4},
    "eps_coefficients_symbolic" -> AssociationThread[ToString /@ Range[-4, -1], wlString /@ values]|>;
  If[FileType[FileNameJoin[{work, "request_j9_numeric"}]] === File,
    numbers = fixedPointNumbers[values, e];
    If[!AssociationQ[numbers], Print["J9 numerical evaluation failed"]; Return[$Failed]];
    output["msbar_coefficients"] = numbers];
  output
];

companion[] := Module[{props, kin, powers, sym, gauge, vars, measure, pref, faces, records,
    orders, lowest, leading, result, hasBuiltinPropSign, norm, e = SubTropica`eps, x, residue, check, poles},
  props = {CenterDot[k[1], k[1]], CenterDot[k[2], k[2]],
    CenterDot[k[1]+k[2], k[1]+k[2]], CenterDot[v[1], k[1]]-1,
    CenterDot[v[2], k[2]]-1, -CenterDot[beta, k[1]+k[2]],
    CenterDot[v[2], k[1]], CenterDot[beta, k[2]], CenterDot[v[1], k[2]]};
  kin = {CenterDot[v[1], v[1]] -> 1, CenterDot[v[2], v[2]] -> 1,
    CenterDot[v[1], beta] -> -y, CenterDot[v[2], beta] -> -1,
    CenterDot[beta, beta] -> 0, CenterDot[v[1], v[2]] -> -(1/a12 + a12)/2};
  powers = {1, 1, 1, 1, 1, 1, -1, 0, 0};
  (* Total[powers] = 5 (odd): v1.2.x omitted (-1)^5 and needed the leading minus in norm,
     while v2.0.0+ STSymanzik already includes stPropagatorSignPhase[5] = -1. *)
  hasBuiltinPropSign = (Names["SubTropica`Private`stPropagatorSignPhase"] =!= {});
  norm = If[hasBuiltinPropSign, 1, -1] * (4 Exp[EulerGamma])^(2 e);
  sym = SubTropica`STSymanzik[props, "Exponents" -> powers, "Substitutions" -> kin,
    "LoopMomenta" -> {k[1], k[2]}, "Dimension" -> 4 - 2 e, "Output" -> "Integrand"];
  If[!MatchQ[sym, {_, _, {__Symbol}, _List}] || Length[sym[[3]]] != 6 ||
    !FreeQ[sym, CenterDot | $Failed | $Aborted], Print["Invalid Symanzik tuple: ", sym]; Return[$Failed]];
  (* STExpandIntegral consumes dx/x, exactly the STSymanzik convention.
     Gauge-fix the actual fifth symbol, not a potentially shadowed Global`x5. *)
  gauge = sym[[3, 5]] -> 1;
  vars = Delete[sym[[3]], 5];
  measure = sym[[2]] /. gauge;
  pref = norm sym[[1]];
  Print["Gauge-fixed dx/x integrand: ", InputForm[measure]];
  faces = SubTropica`STExpandIntegral[measure, vars, sym[[4]]];
  If[!MatchQ[faces, {{_, {{ {__}, {___Symbol}}..}}..}] ||
      !FreeQ[faces, $Failed | $Aborted | Indeterminate | _DirectedInfinity], Return[$Failed]];
  (* Output faces have flat dx and must be summed WITHIN each subtraction
     before integration. Keep the full object for independent inspection. *)
  Put[{pref, faces}, FileNameJoin[{work, "hqet_subtractions.wl"}]];
  records = Flatten[Table[{pref group[[1]] Total[face[[1]]], face[[2]]},
    {group, faces}, {face, group[[2]]}], 1];
  orders = Flatten[Table[
    With[{pg = Series[pref group[[1]], {e, 0, 10}]},
      With[{pOrd = If[Head[pg] === SeriesData, pg[[4]]/pg[[6]], 0]},
        Table[
          With[{ser = pg Total[Series[#, {e, 0, -1 - pOrd}] & /@ face[[1]]]},
            If[Head[ser] === SeriesData, ser[[4]]/ser[[6]], 0]],
          {face, group[[2]]}]]],
    {group, faces}], 1];
  lowest = Min[orders];
  If[!IntegerQ[lowest] || lowest >= 0, Return[$Failed]];
  leading = Pick[records, orders, lowest];
  leading = {Factor[SeriesCoefficient[#[[1]], {e, 0, lowest}]], #[[2]]} & /@ leading;
  Print["Leading faces: ", InputForm[leading]];
  result = <|"target" -> "hqet_soft_ad_2L_eikonal", "status" -> "subtracted",
    "engine" -> "SubTropica STSymanzik + STExpandIntegral", "gauge" -> wlString[gauge],
    "normalization_wl" -> wlString[norm], "target_order" -> -1, "target_verified" -> False,
    "face_count" -> Length[records], "face_dimensions" -> (Length[Last[#]] & /@ records),
    "lowest_face_order" -> lowest, "leading_integrands_wl" -> wlString[leading]|>;
  (* In this gauge the quadruple pole has just one one-dimensional face.
     Check the symbolic residue by direct quadrature for two positive y. *)
  If[lowest =!= -4 || !MatchQ[leading, {{_, {_Symbol}}}] ||
      Sort[result["face_dimensions"]] =!= {1,2,2,2,2,3,3,3,3,3,3,4,4,4,4,5}, Return[$Failed]];
  x = leading[[1, 2, 1]];
  residue = Integrate[Evaluate[leading[[1, 1]]], Evaluate[{x, 0, Infinity}],
    Assumptions -> y > 0 && a12 > 0];
  If[!FreeQ[residue, _Integrate | _ConditionalExpression | _DirectedInfinity | Indeterminate |
       $Failed | $Aborted] || !FreeQ[residue, Alternatives @@ vars], Return[$Failed]];
  check = Table[With[{point = {a12 -> 1/2, y -> yy}},
    Abs[NIntegrate[Evaluate[leading[[1, 1]] /. point], Evaluate[{x, 0, Infinity}],
      WorkingPrecision -> 50, AccuracyGoal -> 30, PrecisionGoal -> 30] - N[residue /. point, 45]]],
    {yy, {1, 3/2}}];
  If[!TrueQ[Max[check] < 10^-25], Return[$Failed]];
  result["leading_coefficient_wl"] = wlString[residue];
  result["leading_at_y1"] = decimal[residue /. {a12 -> 1/2, y -> 1}];
  result["leading_quadrature_max_error"] = N[Max[check], MachinePrecision];
  poles = fixedPointPoles[props, kin, powers, gauge, norm, e, residue];
  result["fixed_point_status"] = If[AssociationQ[poles], "computed_unverified", "failed"];
  If[AssociationQ[poles], result["fixed_point"] = poles];
  result
];

{twoTime, two} = AbsoluteTiming[TimeConstrained[CheckAbort[companion[], $Aborted], 180, $TimedOut]];
If[!AssociationQ[two], two = <|"status" -> "failed", "reason" -> wlString[two], "target_verified" -> False|>];
report = Join[one, <|"companion_hqet_2loop" -> two, "timing_sec" -> N[AbsoluteTime[] - Global`gaugeLinkStarted],
  "phase_timings" -> <|"gauge_link_sec" -> oneTime, "companion_sec" -> twoTime|>|>];
(* Serialize before opening the output: on an invalid companion keep the
   already computed one-loop result intact and fail the job. *)
json = ExportString[report, "RawJSON"];
If[!StringQ[json] || Export[outFile, json, "Text"] === $Failed || two["status"] =!= "subtracted" ||
   two["fixed_point_status"] =!= "computed_unverified", Exit[2]];
Print["HQET: ", two];
