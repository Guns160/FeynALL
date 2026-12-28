# Linear & Eikonal Propagators in SubTropica

HQET, SCET, shape-function, and Wilson-line calculations frequently combine standard quadratic propagators with linear/eikonal propagators such as $k_1 \cdot n_+ + i0$ or $v \cdot k - 1 + i0$.

## Rules for Linear Propagators in `STIntegrate`
1. **Always use `CenterDot`** for linear scalar products:
   - Light-cone eikonal: `k1\[CenterDot]momlc` (with `momlc\[CenterDot]momlc -> 0`, `p\[CenterDot]momlc -> pn`).
   - HQET heavy-quark velocity: `v1\[CenterDot]k1 - 1` (with `v1\[CenterDot]v1 -> 1`).
2. **Always set `"MethodPolysAndPairs" -> "Standard"`** (default shortcuts can fail on non-quadratic Symanzik structures).
3. **Check pre-negated / paper-specific normalizations carefully**:
   - Example (`arXiv:2509.18017` Eq. D.11): denominators are written with opposite signs (`-(...)`) and a custom overall factor `"Normalization" -> -(4 Exp[EulerGamma])^(2 eps)` plus explicit `"Gauge"` selection.
   - When matching a published paper's normalization directly, set `apply_universal_sign: false` and supply `subtropica_custom_normalization_wl` in `convert_conventions` / `generate_script` — never double-apply `(-1)^Total[a]`!
4. **Cross-check on AMFlow**:
   - Linear propagators in SubTropica MUST be cross-checked against AMFlow with `"RecursionMode" -> "AMF"` (never `"FT"`) and matching `Prescription` signs.
   - If SubTropica reports non-sign-coherent $F$ (e.g., Glauber / crown pinch), route directly to AMFlow (`"AMF"` mode) for exact numerical evaluation.
