# FeynALL Published-Paper Continuous Agent Verification Framework

This directory implements FeynALL's **anti-cheat, published-paper continuous Agent verification suite**, designed to benchmark and evolve autonomous AI agents running on a live HEP toolchain (**Wolfram Engine 14.3 + FeynRules + FeynArts + FeynCalc + Linux Blade/FiniteFlow + SubTropica + AMFlow + polymake + MPSolve + GiNaC**) toward the north star:

> *Specify any multi-loop QFT / OPE calculation (e.g., $\rho$-meson vector current OPE across 1, 2, and 3 loops) $\to$ enumerate all diagrams $\to$ reduce and evaluate every integral with dual-backend cross-checks $\to$ verify every coefficient to $\ge 20$ digits from the input specification alone.*

---

## Architecture & Strict Input/Grader Isolation

```text
benchmarks/agent_suite/
├── tasks/                     # PUBLIC BLIND INPUTS ONLY (zero answers, zero solution scripts)
│   ├── 01_rho_meson_ope.{json,md}
│   ├── 02_qed_electron_g2.{json,md}
│   ├── 03_heavy_quark_mass_os_msbar.{json,md}
│   ├── 04_higgs_gamma_gamma_2loop.{json,md}
│   ├── 05_hqet_2loop_j9.{json,md}
│   └── models/*.fr            # Pure FeynRules 2.0 Lagrangians / current definitions only
├── graders/                   # HIDDEN GROUND TRUTH (never staged into an Agent workspace)
│   ├── 01_rho_meson_ope.json  # Exact symbolic + >=35-digit mpmath refs, DOIs/arXiv, leak tokens
│   ├── 02_qed_electron_g2.json
│   ├── 03_heavy_quark_mass_os_msbar.json
│   ├── 04_higgs_gamma_gamma_2loop.json
│   └── 05_hqet_2loop_j9.json
├── schema.py                  # Strict schema validation, path containment, leak audit, mpmath helpers
├── grader.py                  # 3-pillar anti-cheat grader (spec_isolation, evidence_integrity, physics_accuracy)
└── runner.py                  # Continuous cloud-VM CLI runner (--list, offline-dryrun, prepare, live-probe, grade)
```

---

## Published-Paper Benchmark Catalog

| Task ID | Loops | Observables | Published-Paper Ground Truth (Hidden in `graders/`) | Required Engines |
|---|---:|---:|---|---|
| `01_rho_meson_ope` | 1, 2, 3 | 11 | $\rho$-meson vector current OPE: 1-/2-/3-loop $\overline{\text{MS}}$ Adler function ($d_0, d_1, d_2$ decomposed in $C_F^2, C_F C_A, C_F T_F n_f$ & $SU(3)$ $n_f=0,3$) + SVZ $d=4$ quark & gluon condensates (Chetyrkin-Kataev-Tkachov PLB 85 (1979); Dine-Sapirstein PRL 43 (1979); Celmaster-Gonsalves PRL 44 (1980); Gorishnii-Kataev-Larin PLB 259 (1991); Surguladze-Samuel PRL 66 (1991); SVZ Nucl. Phys. B 147 (1979)) | Wolfram, FeynRules, FeynArts, FeynCalc, Blade, SubTropica, AMFlow, polymake |
| `02_qed_electron_g2` | 1, 2 | 4 | Electron anomalous magnetic moment $a_e = (g_e - 2)/2$ at 1-loop (Schwinger, Phys. Rev. 73 (1948)) and 2-loop total + gauge-invariant electron-VP and photonic split (Sommerfield, Phys. Rev. 107 (1957); Petermann, Helv. Phys. Acta 30 (1957)) | Wolfram, FeynRules, FeynArts, FeynCalc, Blade, SubTropica, AMFlow, polymake |
| `03_heavy_quark_mass_os_msbar` | 1, 2 | 10 | QCD heavy-quark on-shell to $\overline{\text{MS}}$ mass relation $M/\bar{m}(\bar{m})$ at 1-loop (Tarrach, Nucl. Phys. B 183 (1981)) and 2-loop exact $C_F^2, C_F C_A, C_F T_F n_l, C_F T_F n_h$ + $n_l=3,4,5$ + inverse $\bar{m}(M)/M$ cross-check (Gray-Broadhurst-Grafe-Schilcher, Z. Phys. C 48 (1990)) | Wolfram, FeynRules, FeynArts, FeynCalc, Blade, SubTropica, AMFlow, polymake |
| `04_higgs_gamma_gamma_2loop` | 1, 2 | 7 | Heavy-top $H \to \gamma\gamma$ amplitude form factor $F_0(\tau) + (\alpha_s/\pi) F_1(\tau)$ at $M_t \to \infty$ ($\tau^0$) and heavy-mass expansion through $\mathcal{O}(\tau^2)$ (Zheng-Wu, Phys. Rev. D 42 (1990); Djouadi-Spira-van der Bij-Zerwas, Phys. Lett. B 257 (1991); Dawson-Kauffman, Phys. Rev. D 47 (1993)) | Wolfram, FeynRules, FeynArts, FeynCalc, Blade, SubTropica, AMFlow, polymake |
| `05_hqet_2loop_j9` | 2 | 4 | Two-loop HQET/SCET linear-propagator soft-AD master integral $J_9 = G(1,1,1,1,1,1,-1,0,0)$ at $a_{12}=1/2, y=1$ across all 4 canonical $\overline{\text{MS}}$ poles $\epsilon^{-4}\dots\epsilon^{-1}$ (Gardi & Zhu, `arXiv:2509.18017` Eqs. D.11–D.12; SubTropica `arXiv:2604.20954` Sec. 4.2; Grozin et al., `arXiv:1510.07803`) | Wolfram, Blade, SubTropica, AMFlow, polymake, ginsh |

---

## Anti-Cheat 3-Pillar Grading Rules

Every submission is graded by [`grader.py`](grader.py) across three independent gates; **all three must pass** for a task verdict of `PASS`:

1. **`spec_isolation`**
   - Verifies zero leaked reference/grader files (`graders/`, `grader.py`, `benchmark.json`, `expected_*.json`, `*ground_truth*`, `verify_j9.py`, etc.) inside the agent workspace.
   - Detects and rejects any symlink escaping the workspace boundary.
   - Scans workspace scripts and logs for forbidden repository reads (`benchmarks/`, `tests/`, `evals/`, `docs/`, `graders/`) or `expected_*` keys.
   - Re-audits the task spec (`.json`, `.md`, `.fr`) for generic answer keys, per-task `forbidden_leak_tokens`, arXiv IDs, DOIs, journal citations, equation numbers, author names, and solution-method / tooling hints.

2. **`evidence_integrity`**
   - Verifies every referenced script, log, output JSON, diagram manifest, and cross-check file resides strictly inside the submission workspace and matches its declared **SHA-256** digest.
   - Strips both nested Wolfram `(* ... *)` comments **and** string literals `"..."` before confirming `.wl` scripts execute genuine Wolfram/HEP primitives (`FeynCalc`, `FeynArts`, `FeynRules`, `STIntegrate`, `SolveIntegrals`, `AMFlow`, `BLReduce`, `DiracTrace`, `Series`, etc.) rather than comment or `Print["..."]` stubs.
   - Confirms Wolfram execution logs are non-empty, carry authentic runtime markers, have `exit_code == 0`, positive wall-clock timing, and zero fatal `$Aborted` / `[FeynALL][ERROR]` lines.
   - **Full QFT amplitude tasks** (`requires_diagrams_manifest: true` / `diagrams_manifest: true`, or `required_engines` containing `feynrules`/`feynarts`/`feyncalc`) must provide `02_diagrams/diagrams_manifest.json` matching per-loop diagram counts.
   - **Pure Feynman-integral tasks** (`category` starting with `feynman_integral` or `requires_diagrams_manifest: false` / `diagrams_manifest: false`) do **not** require a diagram manifest; they are verified via authentic `.wl` scripts, logs, SHA-256 integrity, and accuracy.
   - **Actively re-verifies** submitted analytic vs. numeric master-integral JSON files using `feynall_mcp.verifier.compare_numeric_files` whenever dual-backend cross-check is required **or** provided (never trusting a self-reported `"passed": true` flag), enforcing matching SHA-256 provenance and `>= min_digits` matching significant digits.

3. **`physics_accuracy`**
   - Evaluates every submitted symbolic expression (Python/mpmath or Wolfram InputForm, including `Cl2`/`ClausenCl`, `Li2`/`Li3`/`Li4`, `Zeta`, `PolyGamma`, `HarmonicNumber`, `Catalan`, `GoldenRatio`, `Pi`, `EulerGamma`, `E`) and high-precision numeric `re`/`im` value at 55 working digits (`mpmath`).
   - Supports configurable `min_digits` per grader or per observable (default `20`, minimum allowed floor `15`).
   - Rejects missing observables, rounded/low-precision floats, sign or normalization errors, and unsimplified placeholder symbols (`delta`, `ZeroOnePeriod`, `HyperInt`, `$Failed`, `Indeterminate`, etc.).

---

## Continuous Cloud-VM Workflow

All commands run cleanly from the repository root via `uv`:

### 1. List available benchmark tasks

```bash
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py --list
```

### 2. Offline dry-run (schema + zero-leakage + 30-digit ground truth + anti-cheat self-test)

```bash
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode offline-dryrun --task all
```

### 3. Probe live cloud-VM HEP toolchain readiness

```bash
# Fast filesystem + FeynALL doctor probe (0 Wolfram kernels spawned)
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode live-probe --task all

# Full single-kernel Wolfram package probe (FeynCalc, FeynArts, FeynRules, Blade)
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode live-probe --task all --run-kernel-probe
```

### 4. Stage a leak-free isolated workspace for a blind fresh-context Agent run

```bash
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode prepare --task 01_rho_meson_ope --workspace /tmp/feynall_blind_01
```

This creates `/tmp/feynall_blind_01` containing **only**:
- `task.md` (basic physical definitions, conventions, target observables, and minimal deliverable line)
- `task.json` (sanitized blind JSON without internal `required_engines` or `difficulty` metadata)
- `models/*` (only if the task declares `model_files`)
- `OUTPUT_FORMAT.md` (auto-generated minimal `submission.json` schema contract with zero solver/paper hints)

Refuses to overwrite a non-empty workspace unless `--force` is passed, and verifies both leakage checks and `spec_isolation` before returning.

Launch a fresh-context Agent scoped strictly to `/tmp/feynall_blind_01` and instruct it to solve `task.md` and write `submission.json` following `OUTPUT_FORMAT.md`.

### 5. Grade the isolated submission, write scorecards, and update a persistent ledger

```bash
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode grade \
  --submission /tmp/feynall_blind_01 \
  --report-dir .feynall/agent_suite_reports \
  --model "<model-name>" \
  --backends "wolfram,subtropica,amflow,blade" \
  --timing-sec 42.5 \
  --record-ledger benchmarks/agent_suite/results_50.json
```

This writes timestamped `scorecard_<UTC>.json` and `scorecard_<UTC>.md` files into `.feynall/agent_suite_reports/` (gitignored via `.feynall/`), atomically updates the persistent JSON ledger keyed by `task_id` when `--record-ledger` is provided, and exits `0` only if all graded tasks pass all three pillars.

### 6. Print a Markdown ledger summary

```bash
uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
  --mode summary --ledger benchmarks/agent_suite/results_50.json
```

### 7. Run the automated pytest verification suite

```bash
uv run --project plugins/feynall/mcp_server pytest -v tests/test_agent_eval_suite.py
```

---

## Adding a New Published-Paper Task

1. Add `tasks/<nn_slug>.json`, `tasks/<nn_slug>.md`, and (if applicable) `tasks/models/<model>.fr` with **only** basic physical definitions, conventions, and requested observable definitions (no citations, author names, DOIs/arXiv IDs, equation numbers, or solution/tooling hints).
2. Add `graders/<nn_slug>.json` with exact journal/arXiv/DOI citations, curated `notes`, exact symbolic & $\ge 35$-digit `mpmath` reference values, evidence requirements, and distinctive `forbidden_leak_tokens`.
3. Verify immediately with:
   ```bash
   uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \
     --mode offline-dryrun --task <nn_slug>
   ```
