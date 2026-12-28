# FeynALL Blind Evaluation Prompts (Spoiler-Free)

Copy and paste the prompt block below into a **brand-new, zero-history session** with only the `FeynALL` plugin installed, after running:

```bash
python3 evals/grade_blind_eval.py --init-fixtures /tmp/feynall_blind_run
```

---

## Combined Blind Evaluation Prompt

> You are acting as a theoretical physics assistant with the `FeynALL` plugin installed. Please complete the three tasks below strictly inside `/tmp/feynall_blind_run` using FeynALL's tools and skills. Do not inspect any repository tests or docs outside the installed plugin.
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
