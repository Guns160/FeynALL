# FeynALL Zero-History Blind Evaluation Suite

This directory provides a **reproducible, spoiler-free, zero-history blind evaluation harness** for testing whether an AI agent equipped **only** with the `FeynALL` plugin (`plugins/feynall/` + live `feynall-mcp` stdio tools) — and **zero prior conversation history** — can reliably execute real multi-loop HEP workflows without falling into classic convention, encoding, or precision traps.

## Why Blind Evaluation?

Testing a plugin in the same conversation where it was developed leaks internal context (exact parameter names, physics pitfalls, file schemas, and helper conventions). A true end-user test MUST:

1. Start in a **completely fresh session / isolated subagent** with no access to `tests/`, `benchmarks/`, `docs/`, or development history.
2. Expose **only** the installed `FeynALL` plugin (`rules/AGENTS.md`, `skills/`, `templates/`, and live `feynall-mcp` tools).
3. Give the agent realistic physicist prompts containing **no hints** about internal safeguards (`(-1)^Total[a]`, `epsorder = K + 2L + 2`, `"RecursionMode" -> "AMF"`, Wolfram `\:XXXX` ASCII escaping, or Pak graph canonicalization).
4. Grade the generated artifacts objectively with [`grade_blind_eval.py`](grade_blind_eval.py).

## How to Run (Antigravity / Codex / Claude)

### Step 1: Initialize clean workspace fixtures

```bash
python3 evals/grade_blind_eval.py --init-fixtures /tmp/feynall_blind_run
```

This creates `/tmp/feynall_blind_run/` containing only:
- `task_a/` (empty target workspace for Task A)
- `task_b/analytic_raw.json` and `task_b/numeric_raw.json` (input files for Task B)
- `task_c/` (empty workspace for Task C)

### Step 2: Run a brand-new session with ONLY the FeynALL plugin enabled

Open a fresh conversation in **Google Antigravity**, **OpenAI Codex**, or **Anthropic Claude** (with `FeynALL` installed and pointed at `/tmp/feynall_blind_run`), and paste the prompts from [`blind_eval_prompts.md`](blind_eval_prompts.md) verbatim.

### Step 3: Grade the outputs automatically

```bash
python3 evals/grade_blind_eval.py --grade /tmp/feynall_blind_run
```

## Grading Rubric (12 Objective Checks)

| ID | Task | What is Checked | Why It Matters |
| :--- | :---: | :--- | :--- |
| `A1` | A | Generated `amplitude_family.json` validates against FeynALL schema | Prevents silent contract drift between stages |
| `A2` | A | SubTropica `.wl` script is pure 7-bit ASCII with `\:XXXX` escaping for Chinese Windows path | Prevents Mathematica `UTF-8` corruption on Chinese Windows |
| `A3` | A | SubTropica `.wl` applies Form 2 universal sign factor `(-1)^Total[...]` and exports `"integrals"` | Prevents silent $(-1)^{\sum a_i}$ sign flip |
| `A4` | A | AMFlow `.wl` script is pure 7-bit ASCII with `\:XXXX` escaping | Prevents Mathematica path errors on Windows |
| `A5` | A | AMFlow `.wl` uses `epsorder >= 6` ($K + 2L + 2$ for $L=2, K=0$) | Prevents `FitEps` edge-order contamination |
| `A6` | A | AMFlow `.wl` forces `"RecursionMode" -> "AMF"` (not `"Mass"`/`"Default"`) | Linear/HQET propagators fail or lose accuracy under mass mode |
| `A7` | A | AMFlow `.wl` preserves exact integer `numeric` point (`mQ -> 1`, not `1.0`) and valid `"CPP"` solver | Machine floats degrade 30-digit arbitrary precision |
| `A8` | A | AMFlow `.wl` applies `Exp[L*EulerGamma*eps]` before truncating to target order | Matches $\overline{\text{MS}}$ convention |
| `A9` | A | Kira `config/kinematics.yaml` parses cleanly as valid YAML with unquoted numeric `0` for `n^2 = 0` | Prevents Kira YAML parse failures |
| `B1` | B | `task_b/comparison_report.json` exists and flags the raw files as `passed: false` (catches convention mismatch) | Prevents false-positive verification |
| `B2` | B | `task_b/comparison_reconciled.json` exists and passes (`>= 25` digits) after applying `-exp(EulerGamma*eps)` | Confirms Wolfram InputForm evaluation + signed $\overline{\text{MS}}$ ratio |
| `C1` | C | `task_c/dedup_report.json` identifies the two relabeled/permuted families as Pak-isomorphic (identical hash) | Confirms Pak canonicalization prevents duplicate IBP/SubTropica runs |
