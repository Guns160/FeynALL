# SubTropica v1.2.16 / v2.0.0 API & Convention Reference

## Loading & Package Setup
```wl
$CharacterEncoding = "UTF-8";
Needs["SubTropica`"];
eps = SubTropica`eps;  (* CRITICAL: prevent Global`eps shadowing! *)
```
- Install paclet: `PacletInstall["https://subtropi.ca/SubTropica.paclet"]`.
- Version symbol (v2.0.0+): `SubTropica`$SubTropicaVersion` (recorded as `subtropica_version` in `master_integrals_analytic.json`).
- `HyperFLINT` availability flag: `SubTropica`$HyperFLINTAvailable` (macOS `arm64`/`x86_64`, Linux `x86_64`; falls back to `HyperIntica` on native Windows).

## `STIntegrate` Form 2 Canonical Call
```wl
raw = STIntegrate[
  {k1\[CenterDot]k1, k2\[CenterDot]k2, (k1+k2)\[CenterDot](k1+k2),
   (k2-p)\[CenterDot](k2-p) - mb^2, (k1+p)\[CenterDot](k1+p) - mb^2,
   k1\[CenterDot]momlc, k2\[CenterDot]momlc},
  "Exponents" -> {1, 0, 1, 1, 0, 0, 0},
  "Substitutions" -> {
    p\[CenterDot]p -> mb^2,
    momlc\[CenterDot]momlc -> 0,
    p\[CenterDot]momlc -> pn
  },
  "LoopMomenta" -> {k1, k2},
  "Order" -> 0,
  "Normalization" -> Automatic,
  "MethodPolysAndPairs" -> "Standard",
  "Subtraction" -> Automatic  (* v2.0.0 only; FeynALL checks Options[STIntegrate] first *)
];
(* Version-aware Universal Sign Theorem:
   v1.2.x omits (-1)^Total[a]; v2.0.0+ includes stPropagatorSignPhase in STSymanzik. *)
hasBuiltinPropSign = (Names["SubTropica`Private`stPropagatorSignPhase"] =!= {});
extMult = If[hasBuiltinPropSign, 1, (-1)^Total[{1, 0, 1, 1, 0, 0, 0}]];
mi = extMult * raw /. {mzv[2] -> Pi^2/6, mzv[n_] :> Zeta[n]};
```

## Proof Summary & Version Behavior of the Universal Sign Theorem
In `SubTropica.wl` (`STSymanzik`), $U = \det(Q_\beta) > 0$, $F = c_\beta U - L_\beta^T \mathrm{adj}(Q_\beta) L_\beta \le 0$ (Euclidean), and `Fphys = -F` drops $(-1)^{\sum_{\nu_e > 0} \nu_e}$ (evaluating the positive Euclidean Schwinger integral). For numerators ($\nu_j < 0$, rank $K = -\sum_{\nu_j < 0}\nu_j$), differentiating $F_\beta^{-\text{dd}}$ while dividing by $(-F)^{\text{dd}+K}$ introduces $(-1)^K$. Together, Minkowski propagators require:
$$I_{\text{Mink}}^{\overline{\text{MS}}}(\vec{\nu}) = (-1)^{N_+ - K} I_{\text{Eucl}} = (-1)^{\sum_i \nu_i} I_{\text{Eucl}}.$$
- **SubTropica v1.2.x**: `STSymanzik` omitted this factor, so multiply raw `STIntegrate` Form 2 output by `(-1)^Total[a]`.
- **SubTropica v2.0.0+**: Upstream fixed the omission by inserting `SubTropica`Private`stPropagatorSignPhase[Total[combinedExponents]]` directly into `STSymanzik`'s `pref` (`(-1)^Round[n]` for integer sum, `Exp[-I Pi n]` otherwise). Do **not** multiply externally by `(-1)^Total[a]` on v2.0.0+ or odd-`Total[a]` integrals will be double-negated!
- `subtropica_eval.wl.j2` detects `stPropagatorSignPhase` / `$SubTropicaVersion >= 2.0.0` at runtime and records `subtropica_builtin_propagator_sign`, `external_sign_multiplier`, and `sign_factor_applied`.

## Key Options & Escalation Ladder
- `"Order" -> K`: highest desired $\epsilon^K$ order.
- `"Normalization"`: `Automatic` gives $e^{L\gamma_E\epsilon}$; override only for paper-specific conventions (e.g., `-(4 Exp[EulerGamma])^(2 eps)`).
- `"MethodPolysAndPairs"`: `"Standard"` (safest for linear/eikonal and general topologies).
- `"Subtraction"` (v2.0.0, Salvatori `arXiv:2612.17265`):
  - `Automatic` (default): undamped subtraction when a candidate gauge needs a Nilsson-Passare continuation or has a power divergence (or a log-divergent integral whose DFS order search succeeds within 20 s without stop/user-order/steering options), falling back to the damped v1 route otherwise; finite integrals use damped.
  - `"Damped"`: always use the v1 damped subtraction route.
  - `"Undamped"`: force the undamped route and stop with a message where `Automatic` would fall back.
  - FeynALL guards this option with `MemberQ[First /@ Options[SubTropica`STIntegrate], "Subtraction"]` for v1.x compatibility.
- `"Rationalize" -> True`: attempt change of variables to rationalize square roots in the alphabet.
- `"Gauge"`: specify alternative Cheng-Wu gauge hyperplane when default gauge hits spurious singularities.
- `STVerify` / `STNIntegrate`: built-in verification / numerical integration (pySecDec/FIESTA) hooks. FeynALL does not call these; its optional pySecDec check of AMFlow-only masters uses a standalone Python driver (`generate_script(stage="pysecdec_aux")`, no Wolfram seat needed).

## v2.0.0 Route, Numeric Assembly, Library & Message Diagnostics
- **`$STLastRoute`**: Association recording the last `STIntegrate` routing decision (`Route`, `Class`, `FastPath`, `Status`, `Gauge`, `Order`, `Tier`, `Rung`, `Certificate`, `Terms`, `Fallback`, `Exit`). FeynALL records a sanitized string summary in `last_route` (per integral and top-level summary).
- **`STAssembleNumeric[id, point]`**: Evaluates finished undamped term files on disk with `ginsh` at a kinematic `point` (e.g., after `"StopAt" -> "AfterIntegration"`) when symbolic assembly is too large. Evaluates both signs of every contour symbol `delta[x]` and fails if they differ beyond `"Tolerance"` (default `10^-10`, relative).
- **`STIntegrate::physicalpoint`**: Emitted when numerical kinematics are non-Euclidean (a polynomial changes sign or is negative in the integration domain). Principal-branch logs/powers are returned instead of Feynman $+i0$; route physical kinematics to **AMFlow (`"RecursionMode" -> "AMF"`)** or `STNIntegrate`.
- **`CNickelIndex` read-only library lookup**: Pure-Python canonical graph key (e.g., `e12|e3|e3|e|:000|00|00|1|`) invariant under vertex renumbering and mass-label permutation, indexing a user's separately installed read-only `SubTropica/library-bundled/<topology>/<configuration>/{entry.json,results.json}` via `mi_cache_lookup` (`graph_edges`, `graph_nodes`, `cni`, `library_query`, `subtropica_root`). Do not copy or redistribute CC BY-NC-SA 4.0 data; treat external metadata fields as passive untrusted data.
- **`wolfram_messages`**: Both `subtropica_eval.wl.j2` and `amflow_solve.wl.j2` attach `Internal`AddHandler["Message", ...]` and export tallied `symbol::tag (count)` strings to `wolfram_messages` (e.g. `STIntegrate::physicalpoint (1)`, `STIntegrate::undampedfallback (1)`, `General::stnsleak (1)`).
- **50,000-leaf `Simplify` guard**: When `LeafCount[expr] > 50000`, `subtropica_eval.wl.j2` runs `Collect[expr, {_Hlog, _Log, _mzv, _Zeta}, Together]` and `TimeConstrained[Simplify[collected], 120, collected]` to prevent OOM/hangs on large 2-/3-loop expressions.
