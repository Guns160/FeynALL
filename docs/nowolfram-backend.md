# Optional Wolfram-free numerical calculations

Use `generate_script(stage="amflow_cpp")` with a prepared integral family. The generated Python driver calls [AMFlow.cpp](https://github.com/chang18/amflow-cpp) and writes `05_numeric/master_integrals_numeric.json`. It needs Python 3.10 or newer and `mpmath` on the worker. The symbolic FeynRules, FeynArts and FeynCalc stages still require a Wolfram installation.

## Install and verify

From the repository root, preview the changes and then install the optional C++ driver.

```bash
bash scripts/setup_deps.sh --profile minimal --with-nowolfram --dry-run
bash scripts/setup_deps.sh --profile minimal --with-nowolfram
```

The flag is opt-in, including for `--profile full`. The build uses Git, CMake, a C++17 compiler, pkg-config, FLINT 3 or newer, GMP, MPFR and nlohmann-json. Check `pkg-config --modversion flint` if CMake finds an old system FLINT. Set `FEYNALL_AMFLOW_CPP_REPO` to use an internal mirror. Source checkouts and compiled dependencies stay outside the plugin.

The `solve_integrals` driver uses Kira for IBP. Install Kira on the worker. Kira 3.1 requires Fermat during initialization, including in the FireFly build. Use an existing Fermat installation in accordance with its license or consult `scripts/setup_deps.sh --profile minimal --with-extras --dry-run`. Configure binaries through the worker environment or profile.

| Executable | Profile key | Environment variable |
|---|---|---|
| `amflow_cli` | `tools.amflow_cli` | `FEYNALL_AMFLOW_CLI` |
| `kira` | `tools.kira` | `FEYNALL_KIRA_EXECUTABLE` |
| `fer64` | `tools.fermat` | `FERMATPATH` |
| Optional `fflowcli` | `tools.blade_cli` | `FEYNALL_BLADE_CLI` |

Use full executable paths. `amflow_cli` normally lives at `~/.feynall/engines/amflow-cpp/bin/amflow_cli`. The doctor checks the configured engine root, the plugin data directory, the standard home directory and the executable search path. It also looks for `fflowcli` in the platform-specific Blade installation, including `~/.feynall/engines/blade/apple-silicon/blade/bin`.

For a manual or offline Fermat installation, unpack a trusted distribution for the worker's platform and keep its initialization files beside `fer64`. Set `FERMATPATH` to the executable. For example, with the Linux 6.5 distribution under `$HOME/opt/ferl6`, check that `$HOME/opt/ferl6/BACKWARD/chdat` exists and run

```bash
export FERMATPATH="$HOME/opt/ferl6/fer64"
printf '&(J=x);\n(x^2-1)/(x-1);\n&q;\n' | "$FERMATPATH"
```

The result should include `x + 1`. Fermat 6.5 follows only one symlink when locating `BACKWARD`. If it reports missing `chdat` or `Qerrs`, check the directory layout and try the executable directly. The generated driver resolves the final Fermat path on the worker after its trust checks. For staged jobs, install the complete distribution on the worker and use an absolute path. Staging a relative executable alone leaves its data files behind.

`env_doctor(mode="quick")` inspects paths and permissions. `env_doctor(mode="verify")` asks `amflow_cli` to solve a constant differential equation and `fflowcli` to read the first FiniteFlow prime. Each result describes just that executable. The `amflow_cpp` driver uses Kira independently of the optional FiniteFlow command-line tools. To check a Wolfram Blade installation, use `env_doctor(mode="verify", verify_blade=True)` on a trusted build.

## One-loop example

Save this family to `03_amplitude/bubble.json` inside the calculation workspace.

```json
{
  "family_id": "bubble",
  "loops": ["l"],
  "external_momenta": ["p"],
  "kinematics_wl": ["CenterDot[p,p] -> s"],
  "mass_dimensions": {"s": 2},
  "propagators_wl": ["l^2", "(l - p)^2"],
  "feynman_prescriptions": [1],
  "cut_vector": [0, 0]
}
```

Call the `generate_script` tool with the following arguments, adjusting the workspace path.

```json
{
  "stage": "amflow_cpp",
  "workspace_dir": "/path/to/workspace",
  "spec_path": "03_amplitude/bubble.json",
  "options": {
    "numeric_point": {"s": "-1"},
    "integrals": [{"id": "M1", "indices": [1, 1]}],
    "precision_digits": 25,
    "target_max_eps_order": 2,
    "threads": 1
  }
}
```

For `submit_job`, use the stage `amflow_cpp` and pass the returned `entry_script_path` as `entry_script_or_config`. You can also run the driver manually on the configured worker.

```bash
python3 05_numeric/run_amflow_cpp_bubble.py --check
python3 05_numeric/run_amflow_cpp_bubble.py
```

The first invocation writes the request and locates the executable. The second performs the reduction and numerical solve. With the default measure, this example gives 1 and 2 for the coefficients of `eps^-1` and `eps^0`.

### Running staged jobs

The generated driver contains the request and resolves tools on the worker. Install the executables on that worker or configure relative executables next to the driver. The runner stages the driver and any selected relative executables. Each solve gets a new subdirectory under `work_dir` so native cleanup stays within that run. Use an explicit path or one relative to the script directory.

Call `job_fetch_outputs` after a successful job and read the files for that job ID. A failed job can leave an earlier result in the original workspace. Remote jobs keep results in their own working directory. To keep another copy at an absolute worker path, set `target_workspace_root` to the worker's workspace and set `output_json_path` within it. Keep the input, script, request and output paths distinct.

## Conventions and limits

- Supply one uncut, quadratic family per request, with standard positive Feynman prescriptions. Use Wolfram AMFlow or SubTropica for supported linear, eikonal or HQET cases. Complex kinematics, cuts and mixed prescriptions are rejected here.
- Provide all real kinematic parameters. Prefer strings such as `"1/3"` or `"0.125"`. Decimals are converted to exact rational strings before reduction. Leave `eps` unassigned in `numeric_point`. Setting it would request a value at a single point instead of a Laurent series.
- `family.cut` has one entry per propagator. `family.prescription` has one entry per loop, as enforced by `FamilyConfig::build` in AMFlow.cpp [006a275](https://github.com/chang18/amflow-cpp/commit/006a27557d52d21afdca753b24b696a625f9bf0f).
- For loop order `L`, the native `eps_order` is `target_max_eps_order + 2*L`. FeynALL validates the family, index vectors and contiguous Laurent coefficients, then applies `exp(L * EulerGamma * eps)` before truncation. Set `apply_msbar_factor=false` to keep the bare measure.
- The tested native JSON driver prints up to 30 significant digits for Arb components. FeynALL propagates reported radii to `eps_absolute_uncertainty` and accounts for them in `compare_numeric`. Requested precision is a goal. Check the returned `precision_digits` and compare against independent analytic coefficients before relying on additional digits.
- `compare_pysecdec_aux` provides an optional independent numerical check. For each component the AMFlow interval must fit inside the pySecDec tolerance band. Partial overlap is inconclusive. Only a matching analytic and numeric comparison with current evidence can receive `DUAL_BACKEND_VERIFIED`.

## Testing the native calculation

With `amflow_cli`, Kira 3.1 and Fermat on the worker's `PATH` or configured through the environment variables above, run this from the repository root in the MCP development environment.

```bash
FEYNALL_LIVE_KIRA_FERMAT=1 python -m pytest -q tests/test_live_kira_fermat.py
```

Each test submits a fresh local job, verifies the fetched files and checks Kira's log and reduction table. The tests compare five normalized Laurent series through `eps^2` at 25 digits and fail if a dependency is missing.

- For the massless one-loop bubble at `s = -1`, the integrals with indices `[2, 1]` and `[3, 1]` reduce to `(1 - 2*eps)` and `-eps*(1 - 2*eps)` times the master `[1, 1]`.
- For the massless two-loop sunrise at the same point, the ratio of `[2, 1, 1, 0, 0]` to `[1, 1, 1, 0, 0]` is `(3*d^2 - 17*d + 24)/(d - 4)`. The extra pole in the ratio produces a double pole in the raised integral.

To test just the C++ adapter with analytic IBP tables, set `FEYNALL_TEST_AMFLOW_CLI` to the absolute path of the CLI and run `python -m pytest -q tests/test_nowolfram_backend.py -k live_amflow_cpp`.

See [third-party notices](../THIRD_PARTY_NOTICES.md) for external engine licenses and [Liu and Ma, Comput. Phys. Commun. 283 (2023) 108565](https://arxiv.org/abs/2201.11669) for AMFlow.
