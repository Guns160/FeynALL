# Linear & Eikonal Propagators in SubTropica

HQET, SCET, shape-function, and Wilson-line calculations frequently combine standard quadratic propagators with linear/eikonal propagators such as $k_1 \cdot n_+ + i0$ or $v \cdot k - 1 + i0$.

## Rules for Linear Propagators in `STIntegrate`
1. **Always use `CenterDot`** for linear scalar products:
   - Light-cone eikonal: `k1\[CenterDot]momlc` (with `momlc\[CenterDot]momlc -> 0`, `p\[CenterDot]momlc -> pn`).
   - HQET heavy-quark velocity: `v1\[CenterDot]k1 - 1` (with `v1\[CenterDot]v1 -> 1`).
2. **Always set `"MethodPolysAndPairs" -> "Standard"`** (default shortcuts can fail on non-quadratic Symanzik structures).
3. **Check pre-negated / paper-specific normalizations carefully**:
   - Example (`arXiv:2509.18017` Eq. D.11, `Total[powers] = 5` odd): denominators are written with opposite signs (`-(...)`) and explicit `"Gauge"` selection. On **v1.2.x**, `"Normalization" -> -(4 Exp[EulerGamma])^(2 eps)` supplies the missing `(-1)^5 = -1`; on **v2.0.0+**, `STSymanzik` already includes `stPropagatorSignPhase[5] = -1`, so use `"Normalization" -> (4 Exp[EulerGamma])^(2 eps)` (auto-detected in `04_linear_propagator_hqet/run_subtropica.wl`).
   - When matching a published paper's normalization directly, set `apply_universal_sign: false` and supply `subtropica_custom_normalization_wl` in `convert_conventions` / `generate_script` — never double-apply `(-1)^Total[a]`!
4. **Cross-check on AMFlow**:
   - Linear propagators in SubTropica MUST be cross-checked against AMFlow with `"RecursionMode" -> "AMF"` (never `"FT"`) and matching `Prescription` signs.
   - If SubTropica reports `STIntegrate::physicalpoint` or non-sign-coherent $F$ (e.g., Glauber / crown pinch) in `wolfram_messages`, route directly to AMFlow (`"RecursionMode" -> "AMF"`) for exact numerical evaluation.
