# Optional Wolfram-Free Stage 4–5 Backend (`amflow-cpp` / Kira / Blade CLI)

FeynALL's primary symbolic stack (Stages 1–3, SubTropica, and Wolfram AMFlow 2.0) uses Mathematica / Wolfram Engine, while Stages 4–6 also support an **optional, strictly opt-in Wolfram-free workflow** for quadratic multi-loop Feynman integrals with real numerical kinematics.

Zero external C++ source code or binaries are vendored inside `plugins/feynall/`. Every Wolfram-free engine is installed externally on opt-in into `~/.feynall/engines/` (or supplied via environment variables / profile `tools`).

---

## Workflow Overview (Stages 4–6 Without Mathematica)

| Stage | Wolfram-Free Tooling | Output Artifact |
|---|---|---|
| **Stage 4 (IBP Reduction)** | **Kira** (C++ standalone, with Fermat `fer64` or FireFly) or optional no-Wolfram **Blade** (`fflowcli`, external MIT `BootLoops-ai/blade`) | `04_ibp/ibp_reduction.json` |
| **Stage 5 (High-Precision Numeric Masters)** | **`amflow_cli`** (external MIT `chang18/amflow-cpp` v1.1+, `mode: "solve_integrals"`) via standalone Python driver `amflow_cpp_run.py.j2` | `05_numeric/master_integrals_numeric.json` |
| **Stage 5-aux (Optional Cross-Check)** | **`pySecDec`** (external GPL-3.0 Python/C++ venv via `--with-pysecdec`) | `05_numeric/pysecdec_aux/master_integrals_pysecdec.json` |
| **Stage 6 (Verification & Reporting)** | FeynALL built-in arbitrary-precision `mpmath` verifier (`compare_numeric`, `compare_pysecdec_aux`, `export_report`) | `06_report/verification_report.json` |

Because `amflow_cpp_run.py.j2` emits FeynALL's **exact canonical** `05_numeric/master_integrals_numeric.json` schema (`stage: "amflow_numeric"`, `backend: "amflow_cpp"`, `wolfram_free: true`, with arbitrary-precision `mpmath` MS-bar conversion `exp(L * EulerGamma * eps)`), downstream `compare_numeric`, `compare_pysecdec_aux`, and `export_report` work out of the box with zero Mathematica.

The generated Python driver imports only the Python standard library and `mpmath` (no `feynall_mcp` dependency at runtime), so it runs directly on local machines, WSL2, remote Linux SSH hosts, and Slurm HPC clusters.

---

## Scope: What Is vs. Is Not Supported

### Supported
- **Quadratic propagators** (`l^2 - m^2`, `(l - p)^2 - m^2`, `CenterDot[l - p, l - p] - m^2`, etc.).
- **Multi-loop, multi-scale families** with momentum conservation rules (`conservation`) and scalar-product replacements (`kinematics_wl`).
- **Real rational or decimal numeric kinematics** (Euclidean and physical/timelike real phase-space points, e.g. `"5"`, `"-1"`, `"1/3"`, `"0.25"`).
- **Arbitrary-precision Laurent series in `eps`** (`d = d0 - 2*eps`), enforcing `eps_order = target_max_eps_order + 2 * L` and applying `exp(L * EulerGamma * eps)` in `mpmath` before truncating to `target_max_eps_order`.
- **Preflight check mode**: `python3 <driver>.py --check` validates the generated `request.json` contract and checks `amflow_cli` availability without launching a solve.

### Explicitly Not Supported (Rejected Up Front)
- **Stages 1–3 symbolic amplitude generation**: `FeynRules`, `FeynArts`, and `FeynCalc` still require Mathematica / Wolfram Engine (unless an external `amplitude_family.json` or `ibp_reduction.json` is supplied directly).
- **Linear / eikonal / HQET propagators**: detected via `detect_linear_propagators` (and `propagator_types`) and rejected with `NoWolframUnsupportedError` (`amflow-cpp` targets quadratic propagators only; use Wolfram AMFlow or SubTropica for linear/HQET integrals).
- **Cut / phase-space propagators**: any non-zero entry in `cut_vector` is rejected up front.
- **Non-`+1` Feynman prescriptions**: any `feynman_prescriptions` entry other than `+1` is rejected. Standard per-loop `[1, ..., 1]` prescriptions (length `L` in FeynALL) are expanded to per-propagator `[1, ..., 1]` (length `len(propagators)`) as required by `amflow_cli`.
- **Complex numeric kinematics**: complex numbers (`1+2j`, `{"re": ..., "im": ...}`, `"5 + I"`) or expressions containing the imaginary unit `I` are rejected up front (`amflow-cpp` requires real numeric parameters; use Wolfram AMFlow for complex kinematics).

---

## Opt-In Installation

`--with-nowolfram` is **strictly opt-in** and is **not** included in `--profile minimal`, `analytic`, or `full`.

```bash
# Preview what is installed vs missing (makes no changes)
bash scripts/setup_deps.sh --profile minimal --with-nowolfram --dry-run

# Clone and build MIT chang18/amflow-cpp (-DAMFLOW_BUILD_DRIVER=ON) into ~/.feynall/engines/amflow-cpp
bash scripts/setup_deps.sh --profile minimal --with-nowolfram
```

### Runtime Prerequisites
`amflow_cli` invokes **Kira** (and recommends **Fermat** `fer64`) as its internal IBP blackbox during differential-equation construction:
- Install Kira 2.x/3.x on `PATH`, or configure `FEYNALL_KIRA_EXECUTABLE` / profile `tools.kira`.
- Install Fermat `fer64` via `bash scripts/setup_deps.sh --profile minimal --with-extras`, or set `FERMATPATH` / profile `tools.fermat`.
- Override the git repository URL for `amflow-cpp` with `FEYNALL_AMFLOW_CPP_REPO` if using an internal mirror or fork (e.g. `BootLoops-ai/amflow-cpp`).

---

## Binary Discovery & Environment Variables

### `amflow_cli` (`resolve_amflow_cpp_cli`)
1. Profile `tools.amflow_cli`
2. Environment variable `FEYNALL_AMFLOW_CLI`
3. `~/.feynall/engines/amflow-cpp/bin/amflow_cli` (honors `FEYNALL_ENGINES_DIR` / `FEYNALL_DATA_DIR`)
4. `~/.feynall/bin/amflow_cli`
5. `~/.local/bin/amflow_cli`
6. `amflow_cli` on `PATH`

### Optional Blade CLI `fflowcli` (`resolve_blade_cli`)
1. Profile `tools.blade_cli` or `tools.fflowcli`
2. Environment variable `FEYNALL_BLADE_CLI`
3. `~/.feynall/engines/blade-cli/bin/fflowcli` (honors `FEYNALL_ENGINES_DIR` / `FEYNALL_DATA_DIR`)
4. `~/.feynall/bin/fflowcli`
5. `~/.local/bin/fflowcli`
6. `fflowcli` on `PATH`

### Remote SSH / Slurm / WSL2 Dispatch
For `stage == "amflow_cpp"` with a `.py` driver script, the SSH, Slurm, and WSL2 runners invoke `python3 <script>` (or `profile.tools.python` if configured) and forward `FEYNALL_AMFLOW_CLI`, `FEYNALL_KIRA_EXECUTABLE`, and `FERMATPATH` when declared in `profile.tools`.

---

## `amflow_cli` JSON Contract Summary

FeynALL's `build_amflow_cpp_request` emits the `chang18/amflow-cpp` v1.1+ `solve_integrals` schema:
- `family.conservation`: JSON object mapping dependent momentum to linear combination (`{"p4": "-p1 - p2 - p3"}`).
- `family.replacement`: JSON object mapping kinematic invariants (`{"p1^2": "0", "(p1 + p2)^2": "s"}`).
- `family.cut`: all-zero list of length `len(propagators)`.
- `family.prescription`: all-`+1` list of length `len(propagators)` (expanded from FeynALL's per-loop `feynman_prescriptions`).
- `eps_order`: `target_max_eps_order + 2 * L` (matching the deepest `L`-loop pole `eps^(-2*L)` through `eps^(target_max_eps_order)`).
- `amf_options.blackbox`: `numeric_values` (real scalar strings), `n_thread`, and optional `kira_executable` / `fermat_executable`.

`convert_amflow_cpp_output` validates `mode == "solve_integrals"`, family/index identity, and epsilon-order coverage, multiplies the bare Laurent series by `exp(L * EulerGamma * eps)` in arbitrary-precision `mpmath` when `apply_msbar_factor=True`, and writes `05_numeric/master_integrals_numeric.json`.

---

## Attribution & License Isolation

- **`chang18/amflow-cpp`** (MIT License) — external C++ implementation of the AMFlow auxiliary mass flow algorithm (`amflow_cli`), installed only via `--with-nowolfram` and never vendored in FeynALL.
- **`BootLoops-ai/amflow-cpp`** and **`BootLoops-ai/blade`** (MIT License) — optional external C++/CLI engines, never vendored in FeynALL.
- **Original AMFlow method**: X. Liu and Y.-Q. Ma, *AMFlow: A Mathematica package for Feynman integrals computation via auxiliary mass flow*, Comput. Phys. Commun. **283** (2023) 108565, [arXiv:2201.11669](https://arxiv.org/abs/2201.11669).
