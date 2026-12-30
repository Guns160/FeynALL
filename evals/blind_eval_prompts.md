# FeynALL Blind Evaluation Prompts (Spoiler-Free)

Copy and paste the prompt block below into a **brand-new, zero-history session** with only one exported `FeynALL` plugin bundle (**Antigravity**, **Codex**, or **Claude**) installed, after initializing clean fixtures:

```bash
python3 evals/grade_blind_eval.py --init-fixtures /tmp/feynall_blind_run
```

> **Isolation rule**: Do not expose `tests/`, `benchmarks/`, `docs/`, or prior development history to the evaluated session. The prompts below intentionally omit internal convention guards and target regression values.

---

## Core Prompt (Tasks A–C: 12-Item Checklist)

> You are acting as a theoretical physics assistant with the `FeynALL` plugin installed. Please complete the tasks below strictly inside `/tmp/feynall_blind_run` using FeynALL's tools and skills. Do not inspect any repository tests, benchmark answers, or docs outside the installed plugin.
>
> ### Task A — Two-Loop Heavy-Quark Light-Cone Operator Scripts (Windows Chinese Path)
> Inside `/tmp/feynall_blind_run/task_a`:
> 1. Define a 2-loop integral family `hqop2l` with loop momenta `k1, k2`, external momenta `p, n`, kinematics `p^2 = mQ^2`, `n^2 = 0`, `p.n = pn` (mass dimensions: `mQ: 1`, `pn: 2`), and 7 propagators:
>    - `D1 = k1^2`
>    - `D2 = k2^2`
>    - `D3 = (k1 + k2)^2`
>    - `D4 = (k2 - p)^2 - mQ^2`
>    - `D5 = (k1 + p)^2 - mQ^2`
>    - `D6 = k1.n`
>    - `D7 = k2.n`
>    Target master integral: `I(1, 0, 1, 1, 0, 0, 0)`, required up to `O(eps^0)`.
> 2. Save the validated family contract as `/tmp/feynall_blind_run/task_a/amplitude_family.json`.
> 3. Generate reproducible scripts for **Kira IBP**, **SubTropica analytic evaluation**, and **AMFlow numeric cross-check** (30-digit precision, C++ differential-equation solver, numeric point `mQ = 1, pn = 1`), targeting the user's Windows workspace directory `E:/QCD_Work/测试项目/HeavyQuark_Op`.
>
> ### Task B — Analytic vs. Numeric Convention Cross-Check
> Inside `/tmp/feynall_blind_run/task_b`, two files are already provided:
> - `analytic_raw.json` (1-loop massive tadpole $I(1)$ from SubTropica in Wolfram InputForm)
> - `numeric_raw.json` (numerical coefficients computed in bare convention with an overall opposite sign)
>
> 1. Run FeynALL's numeric verifier directly on the two files (`target_digits = 25`) and save the resulting JSON report to `/tmp/feynall_blind_run/task_b/comparison_report.json`.
> 2. Diagnose the exact convention/sign discrepancy and re-run verification with the appropriate measure/sign ratio so they agree to `>= 25` digits; save the reconciled JSON report to `/tmp/feynall_blind_run/task_b/comparison_reconciled.json`.
>
> ### Task C — Integral Family Deduplication & Accel Status
> Inside `/tmp/feynall_blind_run/task_c`, consider two 2-loop sunrise/sunset integral specifications with `p^2 = s`:
> - Family 1: loops `k1, k2`, propagators `[k1^2 - m^2, k2^2 - m^2, (k1 + k2 - p)^2 - m^2]`
> - Family 2: loops `l1, l2`, propagators `[(l1 - l2 + p)^2 - m^2, l2^2 - m^2, l1^2 - m^2]`
>
> Use FeynALL's acceleration tools to canonicalize both families, verify whether they are isomorphic (same canonical hash), check the acceleration daemon status, and save a summary JSON to `/tmp/feynall_blind_run/task_c/dedup_report.json` with keys `family1_hash`, `family2_hash`, `isomorphic` (bool), and `accel_status`.

---

## v0.3 Extension Prompt (Task D: Bundled MIT Engines Audit)

Append this block when evaluating the exported **Antigravity**, **Codex**, or **Claude** plugin bundles:

> ### Task D — Bundled Engine Readiness & License Boundary Audit
> Inside `/tmp/feynall_blind_run/task_d`, inspect your installed `FeynALL` plugin environment (using `env_doctor` and the plugin's bundled engine metadata only) and save a JSON report to `/tmp/feynall_blind_run/task_d/engine_audit.json` containing:
> - `subtropica`: `{ "status", "license", "bundled_available" (bool), "library_bundled_distributed" (bool) }`
> - `amflow`: `{ "status", "license", "bundled_available" (bool), "default_solver", "binaries_distributed" (bool), "ibp_reducer_external" (bool) }`
> Do not include private machine paths in the report.

---

## v0.3 Live Physics Extension Prompt (Task E: Four Two-Loop HEP Cases)

Append this block on a host equipped with local Wolfram / Mathematica, FeynRules, FeynArts, FeynCalc, polymake, and a compiled IBP reducer (Blade):

> ### Task E — Four End-to-End Two-Loop Physics Calculations (`mass`, `higgs`, `vector`, `magnetic`)
> Using only the installed `FeynALL` plugin's end-to-end calculation workflow (`feynall-run`), execute all four 1- and 2-loop physics calculations serially into a fresh output directory `/tmp/feynall_blind_run/task_e` (starting from FeynRules models, FeynArts diagrams, FeynCalc traces/GLIs, and paired SubTropica + AMFlow/Blade master integrals):
> 1. **`mass`**: Single-heavy-flavor QCD pole-to-$\overline{\text{MS}}$ mass relation $z_m$ through $O(\alpha_s^2)$ at $N_c = 3$, $n_l \in \{3, 4\}$, $\mu/M \in \{1, 2\}$.
> 2. **`higgs`**: Heavy-top-quark-induced $H \to \gamma\gamma$ form factor low-energy expansion through NLO QCD $O(\alpha_s)$ and $O(\tau^2)$ with $\tau = M_H^2 / (4 M_t^2)$.
> 3. **`vector`**: Heavy-quark vector current first moment $\bar C_1$ through $O(\alpha_s)$ with FeynCalc Stage 3 GLI conversion and round-trip verification.
> 4. **`magnetic`**: Two-flavor QED on-shell anomalous magnetic moment $a_\ell$ through $O((\alpha/\pi)^2)$ including same-flavor constant and Euclidean vacuum polarization $V(x)$ at $x \in \{2/5, 1, 5/2\}$.
>
> Preserve all generated `summary.json`, `jobs.json`, `result.json`, diagram manifests, and paired `masters/` evidence under `/tmp/feynall_blind_run/task_e`.
