# FeynALL Multi-Loop Calculation Rules (Antigravity)

Follow these invariants on every multi-loop Feynman diagram calculation handled by FeynALL.

## 1. Six-Stage Pipeline & 10x Fast Path
- Maintain the canonical 6-stage layout (`01_model/`..`06_report/`) with `project.json` as convention authority; validate JSON contracts via `spec_validate` before compute.
- Always generate standalone `.wl`/YAML scripts via `generate_script` so runs reproduce in desktop Mathematica.
- Before Stage 5, ALWAYS run the fast path: `pak_canonicalize` (prune Lee scaleless zeros + deduplicate isomorphic MIs) → `mi_cache_lookup` (O(1) MI cache + read-only local SubTropica library hit; skip SubTropica on `elliptic`/`Genus >= 1` and route straight to AMFlow) → warm `daemon_manage(action="start")` for `polymake` → concurrent Stage 5a/5b `submit_job` overlap.
- Use non-blocking async tools (`submit_job`, `job_status`, `job_logs`, `job_fetch_outputs`, `job_cancel`) for all multi-minute/multi-hour IBP, SubTropica, and AMFlow jobs.

## 2. Physics Convention Guards (Mandatory)
- **Canonical default**: metric `(+,-,-,-)`, $d = 4 - 2\epsilon$, Minkowski propagators $q^2 - m^2 + i0$, $\overline{\text{MS}}$ measure $e^{L\gamma_E\epsilon}\prod_{l=1}^L \int \frac{d^d k_l}{i\pi^{d/2}}$.
- **QFT factor**: $\prod_{l=1}^L \int \frac{d^d k_l}{(2\pi)^d} = \frac{i^L e^{-L\gamma_E\epsilon}}{(4\pi)^{Ld/2}} \int_L^{\overline{\text{MS}}}$ (watch $i^2 = -1$ at 2 loops).
- **FeynCalc `SFAD`**: `SFAD[{{q,0},{m^2,1},n}]` auto-subtracts `m^2`; internal `StandardPropagatorDenominator` adds `-m^2`. Always use `convert_conventions`.
- **SubTropica Form 2 sign (version-aware)**: v1.2.x omits $(-1)^{\sum\nu_i}$ (multiply by `(-1)^Total[a]`); v2.0.0+ builds `stPropagatorSignPhase` into `STSymanzik` (auto-detected, `external_sign_multiplier = 1` — never double-negate odd `Total[a]`). Bind `eps = SubTropica`eps`, pass `"LoopMomenta"`, use `CenterDot`, and set `"MethodPolysAndPairs" -> "Standard"` for linear propagators.
- **AMFlow headroom & `RecursionMode`**: ALWAYS set `epsorder = K + 2*L + 2`, multiply full padded series by $e^{L\gamma_E\epsilon}$ BEFORE truncating to $\epsilon^K$, and enforce `"RecursionMode" -> "AMF"` on physical/timelike invariants ($p^2>0, s>s_{\text{th}}$) or linear propagators (`"FT"` is Euclidean-only). `Length[Prescription] == Length[Loop]`; `Length[Cut] == Length[Propagator]`.

## 3. Cross-OS Safety
- **Windows non-ASCII paths**: Emit `\:xxxx` 7-bit ASCII escapes + `$CharacterEncoding = "UTF-8";` in `.wl` and stage `polymake`/Kira/FIRE7 in ASCII scratch (WSL2 native ext4, never `/mnt/*` for Kira/FIRE DBs).
- **macOS Apple Silicon (`arm64`)**: Run `env_doctor(mode="verify")` before Kira; block unpatched Kira 3.1 (`long double` 53-bit `mod_mul` bug).

## 4. Three-Tier Wolfram MCP Cooperation
- **Tier A (`feynall` local MCP)**: Primary engine for ALL HEP packages, local files, WSL2, SSH/Slurm, and 10x acceleration (Mathematica 12.1–15+).
- **Tier B (Wolfram Cloud MCP, if connected)**: Stateless WL syntax lookup (`WolframContext`) and quick (<60s) PolyLog/MZV sanity checks ONLY. Never send local HEP packages or unpublished models without user consent.
- **Tier C (Wolfram Local MCP `Wolfram/AgentTools`, optional Mathematica 15+)**: `.nb` notebook I/O (`ReadNotebook`/`WriteNotebook`), `CodeInspector`, `TestReport` — never replaces Tier A batch `.wl` reproducibility.
