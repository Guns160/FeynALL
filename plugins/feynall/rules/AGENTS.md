# FeynALL Multi-Loop Calculation Rules (Antigravity)

Follow these invariants on every multi-loop Feynman diagram calculation handled by FeynALL.

## 1. Six-Stage Pipeline & Reproducibility
- Maintain the canonical 6-stage layout (`01_model/`, `02_diagrams/`, `03_amplitude/`, `04_ibp/`, `05_analytic/`, `05_numeric/`, `06_report/`) with `project.json` as the sole convention authority.
- Validate every stage JSON contract via `spec_validate` before launching downstream compute.
- Always generate standalone, human-readable `.wl` / YAML scripts via `generate_script` (never ad-hoc hidden state) so every calculation reproduces identically in desktop Mathematica.
- For multi-minute/multi-hour IBP, SubTropica, or AMFlow jobs, ALWAYS use the non-blocking async tools (`submit_job`, `job_status`, `job_logs`, `job_fetch_outputs`, `job_cancel`); never block a synchronous call for long runs.

## 2. Physics Convention Guards (Mandatory)
- **Canonical default**: metric `(+,-,-,-)`, $d = 4 - 2\epsilon$, Minkowski propagators $q^2 - m^2 + i0$, $\overline{\text{MS}}$ loop measure $e^{L\gamma_E\epsilon}\prod_{l=1}^L \int \frac{d^d k_l}{i\pi^{d/2}}$.
- **QFT-to-target factor**: $\prod_{l=1}^L \int \frac{d^d k_l}{(2\pi)^d} = \frac{i^L e^{-L\gamma_E\epsilon}}{(4\pi)^{Ld/2}} \left[e^{L\gamma_E\epsilon}\prod_{l=1}^L\int\frac{d^d k_l}{i\pi^{d/2}}\right]$ (watch $i^2 = -1$ at two loops).
- **FeynCalc `SFAD` mass sign**: `SFAD[{{q, 0}, {m^2, 1}, n}]` auto-subtracts `m^2`; internal `StandardPropagatorDenominator` adds `-m^2`. Always use `convert_conventions` instead of hand-translating.
- **SubTropica Form 2 universal sign theorem**: Raw `STIntegrate` Form 2 (`"Normalization" -> Automatic`) omits $(-1)^{\sum_i \nu_i}$. Multiply by `(-1)^Total[a]` unless denominators were pre-negated or a paper-specific `"Normalization"` already absorbs the sign. Always bind `eps = SubTropica`eps`, pass `"LoopMomenta"` explicitly, use `CenterDot`, and set `"MethodPolysAndPairs" -> "Standard"` for linear/eikonal propagators.
- **AMFlow `epsorder` headroom & `RecursionMode` guard**:
  - To match coefficients up to $\epsilon^K$ at $L$ loops, ALWAYS pass `epsorder = K + 2*L + 2` (2-order edge headroom), multiply the full padded series by $e^{L\gamma_E\epsilon}$, and truncate to $\epsilon^K$ only afterward.
  - ALWAYS enforce `"RecursionMode" -> "AMF"` whenever any kinematic invariant is timelike/physical ($p^2 > 0$, $s > s_{\text{th}}$) or linear propagators are present; `"FT"` is strictly Euclidean-only.
  - `Length[AMFlowInfo["Prescription"]] == Length[Loop]`; `Length[AMFlowInfo["Cut"]] == Length[Propagator]`.

## 3. Cross-OS Safety
- **Windows non-ASCII paths**: Encode non-ASCII strings inside `.wl` with `\:xxxx` 7-bit ASCII escapes + `$CharacterEncoding = "UTF-8";` and stage `polymake`/Kira/FIRE7 inside ASCII scratch directories (WSL2 native ext4, never `/mnt/*` for Kira/FIRE databases).
- **macOS Apple Silicon (`arm64`)**: Run `env_doctor(mode="verify")` before Kira reductions; block unpatched Kira 3.1 `mod_mul` (`long double` 53-bit truncation bug).

## 4. Three-Tier Wolfram MCP Cooperation
- **Tier A (`feynall` local MCP)**: Primary engine for ALL HEP packages (`FeynRules`, `FeynArts`, `FeynCalc`, `Kira`, `FIRE`, `Blade`, `SubTropica`, `AMFlow`), local files, WSL2, and SSH/Slurm jobs (Mathematica 12.1–15+).
- **Tier B (Wolfram Cloud MCP, if connected)**: Use ONLY for stateless WL syntax/doc lookup (`WolframContext`), quick (<60s) PolyLog/MZV numerical evaluation, or algebraic sanity checks. NEVER call Tier B for local files, third-party HEP packages, or unpublished/private Lagrangians without user consent.
- **Tier C (Wolfram Local MCP `Wolfram/AgentTools`, optional Mathematica 15+)**: Use for `.nb` notebook I/O (`ReadNotebook`/`WriteNotebook`), `CodeInspector`, `TestReport`, and interactive debugging — never as a substitute for Tier A reproducible batch `.wl` scripts.
