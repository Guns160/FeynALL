# Changelog

All notable changes to **FeynALL** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- FeynALL now [checks managed HyperFLINT installations](docs/installation.md#repairing-an-external-subtropica-installation) in the background after a plugin update on Linux and macOS. It verifies native calculations, rebuilds a broken or known legacy installation from pinned sources, and keeps the previous checkout for recovery. Set `FEYNALL_AUTO_HYPERFLINT=0` to opt out.

### Changed

- The local stdio server uses the official `mcp-types` models. The full SDK is available as a development or embedding extra. Plugin hosts sync the private environment to the runtime lock and remove unused packages on upgrade.
- Release archives omit development dependencies. New managed repairs fetch only the required SubTropica and SPQR sources and discard intermediate build files.
- Direct CNickelIndex lookups use a single read-only snapshot for schema checks, results and metadata. Looking up keys before indexing a library no longer creates an empty database.
- Quick checks and script generation resolve shared directories once per request. Each input and output path is still checked for symlink changes.

## [0.8.1] - 2027-01-01

### Changed

- Quick environment discovery defers Wolfram user directory and macOS quarantine checks to `env_doctor(mode="verify")`. The full check reports quarantine on a rejected HyperFLINT library without changing its attributes.
- Local jobs sample only process IDs, parent IDs, process groups and memory usage during routine monitoring. Separate identity checks still verify the process name and start time.

### Fixed

- The AMFlow.cpp driver and local Kira jobs resolve chained Fermat symlinks on the worker so Fermat 6.5 can find its `BACKWARD` data. [Native regression tests](docs/nowolfram-backend.md#testing-the-native-calculation) check Kira reductions and Laurent coefficients through `eps^2` for a one-loop bubble and a two-loop sunrise.
- Kira YAML generation now preserves `CenterDot[p, q]` kinematic rules, including squares and vanishing scalar products.
- HyperFLINT verification detects host-specific `dist` libraries and Git LFS pointers, runs a native one-loop check and reports FiniteFlow/SPQR separately. The [managed repair command](docs/installation.md#repairing-an-external-subtropica-installation) rebuilds the pinned SubTropica fork and restores the previous installation if verification fails.

## [0.8.0] - 2027-01-01

This release combines [#23](https://github.com/Guns160/FeynALL/pull/23) and [#24](https://github.com/Guns160/FeynALL/pull/24).

### Added

- `generate_script(stage="physics_invariants")` checks Ward contractions and gauge-parameter cancellation symbolically and at two rational gauge values. The report includes a four-dimensional gamma-five trace count. The `sanitize_fr_for_blind_audit` helper removes comments and identifying metadata from a copy of a FeynRules model.
- `export_report` distinguishes verified agreement, disagreement, stale or incomplete evidence, auxiliary consistency, and single-backend results. `check_precision_deepening` and `check_candidate_precision_deepening` compare coefficients at two working precisions.
- [Optional native AMFlow.cpp support](docs/nowolfram-backend.md) for quadratic, uncut integrals with real parameters. Install the driver with `--with-nowolfram`. The generated standalone Python script parses Arb intervals, propagates their uncertainties through the measure conversion, and writes the canonical numeric file.
- `env_doctor(mode="verify", verify_blade=True)` runs a trusted Blade build on two exact one-loop bubble identities and checks the master basis. Verify mode also checks detected `amflow_cli` and `fflowcli` binaries. Quick mode checks paths and permissions without launching them.
- Local jobs can wait for an available Wolfram license seat. Set `license_retry_max` or `FEYNALL_LICENSE_RETRY_MAX` from 0 to 10. Retries default to zero and share the original job timeout.

### Changed

- Run `compare_numeric` again for reports created with earlier versions. If the workspace includes a pySecDec report, also run `compare_pysecdec_aux`. Both comparisons now bind the decision and order diagnostics to the inputs. Changes to the invariant script, specification or source expressions invalidate its report.
- Verification checks the physical dimension, evaluation point, integral identity, measure and declared expansion range. It rejects duplicate orders, missing components, conflicting analytic expressions and comparisons of a file with itself. The optional pySecDec check includes the AMFlow uncertainty interval for each order.
- Algebraic Ward checks preserve independent scalar products and expand momentum substitutions bilinearly. Use `sp[p,q]` for a mixed product and rational linear combinations for replacements.
- All 19 MCP tools declare their side effects and ability to communicate with remote systems. Script generation validates mathematical input, integral vectors, diagram selections and comments. `FEYNALL_STRICT_TRUSTED_PATHS=1` adds checks for local and native driver executables in workspace and temporary folders.

### Fixed

- [#22](https://github.com/Guns160/FeynALL/issues/22) — The doctor and generated jobs share the Apple Silicon and Linux Blade search paths. Verify mode recognizes year-stamped LiteRed2 sources and identifies Blade's private FiniteFlow files. When Kira lacks Fermat, the report explains how to set `FERMATPATH` or select Blade.
- AMFlow and Blade use the same internal Wolfram symbol for family names such as `bub1l_m0`. Filenames and JSON retain the supplied identifier.
- The native driver resolves executables on the worker and gives each solve its own scratch directory. Staged jobs return their own output without importing previous runs. The driver rejects fixed `eps` assignments and preserves scalar product grouping in powers and denominators.
- Bundled AMFlow 2.0 (`feynall-v2.0-r3`) and its IBP adapters launch nested Wolfram workers with `-noinit`. Failed workers expose their stderr tail and log path. The doctor flags older external workers that still load user initialization code.
- `accel_profile(action="status")` and the doctor agree on external installations even when plugin data lives outside `~/.feynall`. Verify mode checks the active SubTropica checkout's HyperFLINT library version. The installer refreshes stale CMake version stamps and supports `--rebuild-hyperflint` for a clean LibraryLink rebuild.

## [0.7.0] - 2026-12-31

### Added
- **Optional FORM 5, Fermat, GiNaC, LoopTools and Package-X support.** The full profile enables extras by default. Use `--with-extras` or `--no-extras` to override it. PowerShell applies the same choice in WSL2 and native Wolfram. Missing optional packages do not block required dependencies. LoopTools builds in a fresh directory and can add MathLink on a later run.
- With `--with-wl`, setup preserves standalone FeynHelpers installations and copies them into FeynCalc's AddOns directory. Enabling extras also requests full Package-X and the LoopTools MathLink executable for FeynHelpers. Quick Wolfram evaluations and local jobs honor the same tool paths. Set `load_feynhelpers=true` for FeynCalc or `integrator="HyperFORM"` for SubTropica to opt in.

### Performance
- `env_doctor(mode="quick")` builds the augmented search path once per report. FORM, ginsh and LoopTools run bounded checks only in verify mode. Package-X and MathLink use the existing Wolfram package probe.
- Reuse the Gram matrix, active propagators and Pak sector calculations within a batch. Lee's scaleless test uses exact integer elimination. Existing integral and sector cache keys are preserved.
- Defer MCP transport initialization for local scripts, reuse compiled Jinja templates, batch SQLite lookups and read only the log suffix needed for progress updates. Local jobs wait for a supervisor exit notification on supported Linux kernels and use adaptive polling elsewhere.
- Support direct kernel execution via `FEYNALL_WOLFRAMSCRIPT=/path/to/WolframKernel` on Linux and macOS. Measure job startup and execution with `benchmarks/benchmark_runtime.py --live-amflow`.
- Add `--parallel-masters` to `pipeline.py` and `run.py` for installations with two available Wolfram kernels. Compare local plugin timings and stable outputs with `benchmarks/benchmark_runtime.py`.

### Security
- **pySecDec driver: `parse_expr` code-execution escape closed**: `wl_to_sympy` and the generated `pysecdec_aux.py.j2` driver now validate every expression with an AST whitelist (identifiers without leading underscore, int/float literals, `+ - * / **`, unary `+/-`, `sqrt(x)`) before sympy's `eval`-based `parse_expr`; attribute chains such as `().__class__.__base__` are rejected. The generated header comment now strips every line-breaking control character (`\r`, `\x0b`, `\x0c`, `\x85`, `\u2028`, `\u2029`), not only `\n`.

### Fixed
- The two-loop HQET J9 benchmark now evaluates convergent zero-to-one periods as exact hyperlogarithms. The endpoint checks still reject divergent words, interior poles and unresolved contour terms. At `a12 = 1/2` and `y = 1`, SubTropica with GiNaC and AMFlow with Blade agree on all four MSbar pole coefficients through the required 20 digits.
- **pySecDec auxiliary comparison**: a pole that pySecDec finds below AMFlow's highest written order but that is absent from the AMFlow file is now compared against AMFlow = 0 (previously skipped, so a missing pole could be reported `consistent`); the truncation cap uses the highest order pySecDec actually returned (a missing top order is no longer compared as `0 ± 0`); float `numeric_point` values are converted exactly (`1e-15` was rounded to `0`); `sigma_tolerance` must be finite and in `[1, 10]`; a pySecDec result without `amflow_numeric_sha256` is `stale`.
- `export_report` keeps `PENDING/CHECK` if a pySecDec report has outdated input hashes, an invalid tolerance or a missing or incompatible comparison version. Re-run `compare_pysecdec_aux` to refresh reports created by v0.6.0. The MCP tool and both Python comparison functions enforce the same tolerance bounds.
- Stage 4 filters on Pak's `scaleless_zero` flag. The Blade generator checks every `scaleless_zero_integrals` entry against the current family using the Lee criterion. Assembly stops if an amplitude term has neither a reduction nor a proof that it vanishes.
- Stage 3 and Pak now distinguish conservation constraints on listed external momenta from aliases such as `pH -> p1 + p2` in `higgs.json` and `p2 -> p1 + q` in `magnetic.json`. Pak resolves aliases in both kinematics and propagators without changing the external basis.

### Documentation
- Corrected the `[0.6.0]` entry below (actual workflow/test/schema/template names; the four classic 2-loop cases are exercised through `run.py` legacy regression entries, not the generic `pipeline.py`, because `mass`/`higgs`/`vector`/`magnetic` specs carry no FeynRules source), removed links to unpublished upstream PR branches from `docs/upstream-prs.md`, and fixed the compare links at the bottom of this file.

## [0.6.0] - 2026-12-31

### Added
- **Optional pySecDec Auxiliary Cross-Check for AMFlow-Only Masters (PR #18)**:
  - Added `generate_script(stage="pysecdec_aux")` and the `compare_pysecdec_aux` MCP tool (19 tools total). A strict opt-in gate (`pysecdec_aux.py`) selects only masters explicitly declared AMFlow-only (`nolr`, `elliptic`, `physicalpoint`, `subtropica_failed`, `early_route_to_amflow`) that have AMFlow coefficients and no analytic result; all other masters remain disabled and write no files.
  - Added standalone Python driver `templates/pysecdec_aux.py.j2` (matching FeynALL/AMFlow conventions, supporting scale-1 families, restricted `parse_expr`, macOS Homebrew `gmake` / GNU Make >= 4 auto-detection, and `DistevalLibrary` worker cleanup), component-wise Re/Im tolerance comparison with truncation-order cap and SHA-256 provenance checks, `export_report` `auxiliary_status` (`inconsistent` blocks `PASS`, never certifies `PASS`), `setup_deps.sh --with-pysecdec` (external GPL-3.0 venv), optional `env_doctor` `tools.pysecdec`, and `tests/test_pysecdec_aux.py`.
- **Schema-Driven Generic Stage 3–6 Pipeline (Issue #10)**:
  - Extended `schemas.py`, `templates.py`, `server.py`, and `pipeline-contracts.md` with pipeline contracts (`ProcessPipelineSpec`, `ProcessStage3Spec`, `ProcessMasterPolicy`, `ProcessResultSpec`), the new generic template `feyncalc_auto_family.wl.j2` (auto-extracts propagators, `SFAD`/`GLI` families, and independent scalar products directly from `FCFAConvert` with round-trip verification and Alexey Pak deduplication — zero hardcoded propagators) and an extended `blade_run.wl.j2` (optional reduced-amplitude output in `ibp_reduction.json`).
  - Added the universal JSON-spec orchestrator [`plugins/feynall/skills/feynall-run/scripts/pipeline.py`](plugins/feynall/skills/feynall-run/scripts/pipeline.py) and five process specs (`phi4_selfenergy.json`, `mass.json`, `higgs.json`, `vector.json`, `magnetic.json`), verified live end-to-end on the brand-new 2-loop $\phi^4$ zero-momentum self-energy $\Sigma(p=0)$ (2 auto-discovered families, Blade IBP, SubTropica `v2.0.0` `HyperFLINT` $\parallel$ AMFlow `2.0` C++ `desolver` matching to 26.14–50.0 digits, exact UV poles + Davydychev–Tausk Clausen $\mathrm{Cl}_2(\pi/3)$ finite part to >25 digits, 14/14 checks PASS). The four classic 2-loop cases (`mass`, `higgs`, `vector`, `magnetic`) remain covered by the `run.py` legacy regression entries; their specs have no FeynRules source and cannot run through `pipeline.py` yet. `tests/test_generic_pipeline.py` contains offline template/schema checks only.
- **Single-Source Bundled Engine Sync & CI Drift Guard (Issue #11)**:
  - Consolidated `Guns160/SubTropica` (`feynall`, tag `feynall-v2.0.0-r2`) and `Guns160/AMFlow` (`feynall`, tag `feynall-v2.0-r2`) onto minimal-diff single-source integration branches (`HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m`, and `FiniteFlow+LiteRed/sup.m` byte-identical to upstream).
  - Added [`scripts/sync_engines.py`](scripts/sync_engines.py) (`--sync`, `--check`, `--verify-git`) to deterministically sync MIT source files and SHA-256 manifests (`PATCH_VERSION.json`) from pinned fork tags and check manifest/file consistency in CI (`.github/workflows/validate-manifests.yml`, `--check`) and `tests/test_engine_sync.py`.
- **Real `macos-26` Apple Silicon Hardware CI Workflow (`.github/workflows/macos-arm64-verify.yml`)**:
  - Verifies `HyperFLINT v2.0.0` LibraryLink + Mach-O symbol gates + 74/74 CTests + multi-facet in-process reload harness (Issue #7) and full `scripts/setup_deps.sh --profile full --yes` + `mpsolve` + AMFlow C++ `desolver` + `polymake 4.15` + `pytest` on real `macos-26` arm64 hardware (Issues #1 & #12).

### Changed
- **Automatic Default Discovery of Locally Built Native Engines (`upstream_forks.py`, `pipeline.py`, `masters.py`)**:
  - `resolve_engine_paths()` now auto-discovers locally installed `~/.feynall/engines/{subtropica,amflow}/feynall-fast` (or `$FEYNALL_ENGINES_ROOT`) with zero extra configuration, automatically activating `HyperFLINT` and AMFlow `2.0` C++ `desolver` whenever compiled locally while falling back transparently to the bundled source-only MIT runtimes (`plugins/feynall/engines/`) otherwise.
- **Apple Silicon `HyperFLINT v2.0.0+` Default Enablement (`subtropica_eval.wl.j2`)**:
  - Enabled `HyperFLINT` by default on `MacOSX-ARM64` for `SubTropica v2.0.0+` following the real `macos-26` LibraryLink fix and verification (Issue #7), retaining automatic `HyperIntica` LR isolation only for legacy `v1.2.x` checkouts.
  - Added `"FindRoots" -> Automatic`, `HyperIntica`GetAlgebraicBackSubRules[]`, and `Hlog[1, {0, a_}] :> -PolyLog[2, 1/a]` conversion in `subtropica_eval.wl.j2` for algebraic-root 2-loop integrals (such as equal-mass vacuum sunset).
- **Documentation & Attribution Updates**:
  - Updated blind-reproduction model identifiers in [`README.md`](README.md) to `gemini-helium`, aligned fork branch references to `feynall`, and updated macOS 26 arm64 & generic pipeline documentation.

### Fixed
- **Apple Silicon `HyperFLINT v2.0.0` LibraryLink OpenMP Symbol Leak & Gate Script Bug (Issue #7, `Guns160/SubTropica@feynall-v2.0.0-r2`)**:
  - Guarded `#pragma omp for schedule(dynamic, 1)` in `HyperFLINT/src/integrator/integration_step.cpp` (`check_divergences_pass`) with `#ifdef HF_OMP_FULL_SCHEDULES` so `libhyperflint_librarylink.dylib` never leaks `___kmpc_dispatch_deinit` (absent from Wolfram's `libiomp5.dylib`), and fixed the subshell exit-code bug in `build_librarylink_dylib.sh`. Verified 74/74 CTests + 3/3 Mach-O gates + multi-facet in-process LibraryLink stress harness on real `macos-26` arm64 CI.
- **AMFlow 2.0 `DirectCPPBatch` Multi-Region Boundary & Negative-Shift Bug (`Guns160/AMFlow@feynall-v2.0-r2`)**:
  - Fixed `AMFSystemSolutionDirectCPP` in `AMFlow.m` to compute exact symbolic maximum exponents per mod-$\mathbb{Z}$ congruence class across all masters and active boundary regions (preventing negative-order out-of-bounds writes into `bb[k + order * olen]` in C++ `desolver`), match shifts per-master, and sum duplicate-order coefficients across boundary regions (matching `DESolver.m` `ConvertBCS`/`UnionBCS`), plus defensive summation in `diffeq_solver/src/io.cpp` (`parse_bexp`) and bounds checking in `diffeq_solver/src/mpsolver.cpp`.
- **macOS 26/27 & Apple Clang 21 Native Dependency Builders (Issues #1 & #12)**:
  - Hardened `scripts/setup_deps.sh` (`build_mpsolve_macos`) for Apple Clang 21 C23 (`-std=gnu11`) and libc++ 21 `<cmath>` (`include/mps/types.h` `#if !defined(__cplusplus)` guard + `-std=c++14`), plus fault-tolerant Homebrew installation with component status summary.
  - Fixed `scripts/build_polymake_macos.sh` for GitHub `V4.15.tar.gz` extraction (`--strip-components=1`), auto-selecting macOS `/usr/bin/perl` (5.34) over Homebrew Perl 5.44 (with standalone `cpanmin.us` fallback), and removing `--without-polydb` which triggered polymake 4.15 ninja `RECONFIGURE` errors.
- **Supervisor Hardening Test Flake (`tests/test_supervisor_hardening.py`)**:
  - Replaced low mocked PIDs (`1000..1003`) with non-colliding high PIDs (`99900900..99901004`) to prevent accidental collisions with live container PIDs on CI runners.

---

## [0.5.0] - 2026-12-31

### Added
- **Bundled Source-Only MIT SubTropica `2.0.0` (`patch_version: 4`)**: Upgraded `plugins/feynall/engines/subtropica/` from `1.2.16` to upstream **SubTropica 2.0.0** (exact 9 MIT source/metadata files; zero binaries, zero CC BY-NC-SA `library-bundled/` data), adding Salvatori's undamped tropical subtraction scheme (`arXiv:2612.17265`, `"Subtraction" -> Automatic | "Damped" | "Undamped"`), `$STLastRoute` routing diagnostics, and `STAssembleNumeric`.
- **Hardened `feynall-mcp` Local Supervisor (`procs.py`, `runners/local.py`, `jobs.py`, `doctor.py`)**: Added C-locale `ps` descendant-tree tracking (`ppid+pgid`), Linux `VmRSS+VmSwap` / macOS `ri_phys_footprint` memory enforcement, pre-flight and mid-run disk space guards, `python3 -I` isolated supervisor launch, config SHA-256 verification, safe-PATH filtering, fixed-path `wolframscript` discovery, and structured `failure_reason` (`timeout`, `memory`, `disk`, `no_license_seat`, `failed`, `cancelled`) + `memory_mb` reporting (`tests/test_supervisor_hardening.py`).
- **Zero-Kernel Pure-Python `CNickelIndex` & Dual v2/v1 Read-Only Library Index (`accel/cnickel.py`)**: Added zero-kernel canonical Nickel index computation (verified 1107/1107 against local SubTropica libraries) and eval-free read-only library lookup wired into `mi_cache_lookup` with strict untrusted-data boundaries (symlink refusal, 4 MB/64 MB file caps, ANSI/control/bidi stripping, `UNTRUSTED_DATA_NOTICE`; zero CC BY-NC-SA data distributed) (`tests/test_cnickel_library.py`).
- **50/50 Independent Blind Published-Paper Reproductions**: Completed all **50/50** zero-leak blind multi-loop reproductions (`gemini-flash-worker-agy`, adding 1- and 2-loop QCD $\beta$-function, quark mass anomalous dimension $\gamma_m$, and heavy-top $Hgg$ EFT matching $C_1$) summarized in [`README.md`](README.md).
- **Controlled 4-Arm Ablation Study & Solo Pure Compute-Kernel Microbenchmark**: Added concise summary tables in [`README.md`](README.md) comparing `A0` (bare LLM+Wolfram, 90% phys, 10% silent errors), `A1` (single-backend without verifier, 90% phys, 10% silent errors), `A2` (full FeynALL bundled `1.0×`, 100% phys, 0% silent errors), and `A3` (full FeynALL accelerated `feynall-fast`, 100% phys, 0% silent errors, **2.29×** E2E speedup), alongside solo pure compute-kernel speedups (**10.31×** aggregate across 4 AMFlow 2.0 DE systems up to **25.58×**, and **2.64×–8.13×** on 2L/3L SubTropica multiscale topologies with **17×–37.8×** gauge/LR-search acceleration, all verified to **55.0 exact digits**).
- **Claude Code Sparse Marketplace Install**: Documented `claude plugin marketplace add Guns160/FeynALL --sparse .claude-plugin plugins/feynall` in [`README.md`](README.md) and [`docs/installation.md`](docs/installation.md), and added Salvatori (`arXiv:2612.17265`) across [`CITATIONS.bib`](CITATIONS.bib), [`CITATION.cff`](CITATION.cff), and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

### Changed
- **Version-Aware SubTropica `2.0.0` Form-2 Sign Contract**: Updated `subtropica_eval.wl.j2`, `conventions.py`, `benchmarks/papers/{01,04}`, skills, and rules to auto-detect `SubTropica`Private`stPropagatorSignPhase` at runtime (`external_sign_multiplier = 1` on `v2.0.0+`, `(-1)^Total[a]` on `v1.2.x`), preventing double sign negation while preserving `sign_factor_applied` contract compatibility.
- **Template Diagnostics & Guardrails**: Added `Internal`AddHandler["Message", ...]` structured `wolfram_messages` capture to both `subtropica_eval.wl.j2` and `amflow_solve.wl.j2`, and a 50,000-leaf `safeSimplify` guard (`Collect` + `Together` + `TimeConstrained[..., 120]`) in `subtropica_eval.wl.j2`.

### Fixed
- **Nightly Live HEP Workflow Parse Failure (PR #15)**: Moved invalid `${{ runner.temp }}` out of `jobs.live-hep.env` in `.github/workflows/live-hep-nightly.yml` into `GITHUB_ENV` + step-level `with.path`, gated scheduled runs on `vars.FEYNALL_ENABLE_NIGHTLY_LIVE_HEP == 'true'`, and added a workflow regression guard in `tests/test_setup_scripts.py`.
- **Agent Eval Grader Diagram Caps (`06`, `07`, `09`)**: Widened underestimated authentic 1PI FeynArts diagram count upper bounds for `06_qcd_beta_1loop_2loop` (loop-2 `60 -> 120`), `07_qcd_quark_mass_anom_dim` (loop-1 `8 -> 15`), and `09_higgs_gg_2loop_matching` (loop-2 `30 -> 40`).

---

## [0.4.0] - 2026-12-30

### Added
- **Linux Blade & AMFlow 2.0 Native Build Helper**: Added [`scripts/build_amflow_blade_linux.sh`](scripts/build_amflow_blade_linux.sh) and Linux Blade auto-discovery under `~/.feynall/engines/blade/linux`.
- **Single-Source Laurent Consistency Audit (`L5b`)**: Added the general `L5b` verification rule in `plugins/feynall/skills/loop-verify-report/SKILL.md` requiring all Laurent orders to be generated from one unified script and spot-checked at small finite $\epsilon$ values.
- **Zero-Leak Blind Evaluation & Ablation Harness (`benchmarks/agent_suite/`)**: Added the reusable 50-task zero-leak blind reproduction harness and 4-arm ablation runner (`tests/test_agent_eval_suite.py`, `tests/test_ablation_runner.py`).
- **Independent Blind Published-Paper Reproduction Summary**: Added the 47-entry verified published-paper reproduction table (run with `gemini-flash-worker-agy`) in [`README.md`](README.md).
- **Nightly Live HEP CI & 20-Check Evaluation Spec (Issue #9)**: Added `.github/workflows/live-hep-nightly.yml` and updated `evals/` (`evals/README.md`, `evals/blind_eval_prompts.md`, `evals/grade_blind_eval.py`, `evals/v0.3_eval_record.md`) to cover bundled engines and live cases.
- **Citation & Release Metadata**: Added GitHub [`CITATION.cff`](CITATION.cff) (CFF v1.2.0), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md), and [`CHANGELOG.md`](CHANGELOG.md) covering `v0.1.0` through `v0.4.0`.

### Changed
- **Project License (`MIT`)**:
  - Confirmed the standard OSI **MIT License** (`SPDX-License-Identifier: MIT`) for FeynALL's original work across [`LICENSE`](LICENSE), `plugins/feynall/LICENSE`, all three plugin manifests (`plugins/feynall/plugin.json`, `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`), `plugins/feynall/mcp_server/pyproject.toml`, `plugins/feynall/README.md`, and [`CITATION.cff`](CITATION.cff) (`license: MIT`), keeping FeynALL compatible with Antigravity, Codex, and Claude plugins.
  - Preserved original verbatim **MIT** licenses for the bundled source-only upstream engines (`plugins/feynall/engines/subtropica/` and `plugins/feynall/engines/amflow/`).
- **Flagship Scientific README, Attribution & License Boundary (Issue #8)**:
  - Restructured [`README.md`](README.md) into a flagship scientific software README featuring end-to-end architecture, 3-tier Wolfram MCP design, OS and AI client support matrix, 5-minute quickstart, published-paper and live-case verification matrix, documentation index, and dedicated **Upstream Forks, Acknowledgments & Academic Citations** section.
  - Replaced the outdated `"does not vendor upstream source code"` claim with the exact source-only MIT bundle inventory in `plugins/feynall/engines/` (`SubTropica 1.2.16` patch v3 + `AMFlow 2.0` pure-WL `"MMA"` & path-neutral `ibp_interface/*`) and explicit non-distributed exclusions.
  - Unified **AMFlow**'s license to **MIT** across `README.md` and [`CITATIONS.bib`](CITATIONS.bib) (AMFlow 1.0, Linear, and 2.0), updated AMFlow 2.0 authors (`Huang, Liu, Ma`), and added matching BibTeX entries for Kira 3, FIRE 7, FiniteFlow, Fermat, polymake, MPSolve, FLINT, and GiNaC.
  - Updated [`docs/roadmap-3x-speedup.md`](docs/roadmap-3x-speedup.md) to clarify prominently that the 10×–170× measured speedups apply only to the optional `feynall-fast` fork channel (`feat/feynall-10x-accel` + native `HyperFLINT` / C++ `desolver`), whereas the default bundled engines are the `1.0×` upstream+patch baseline, and documented the Apple Silicon (`MacOSX-ARM64`) HyperFLINT LR search isolation (Issue #7).

### Fixed
- **Free Wolfram Engine License Guard (`NThread=1`)**: Added an automatic `If[IntegerQ[$MaxLicenseProcesses] && $MaxLicenseProcesses <= 2, 1, ...]` guard on `AMFlowInfo["NThread"]` in `plugins/feynall/templates/amflow_solve.wl.j2` (with unit tests in `tests/test_live_wl_templates.py`).
- **Blade Two-Master-Kernel Fix**: Updated `plugins/feynall/engines/amflow/ibp_interface/Blade/interface.m` to handle 2-master-kernel setups cleanly on Linux.
- **Live Wolfram 14.3 Physics Validation (Issues #4, #5, #6)**: Fixed live script paths across `mass`, `higgs`, `vector`, and `magnetic`; regenerated the 20-digit `faOS` comparison report under `benchmarks/live_cases/masters/faOS/` (Issue #5); and resolved live 2-loop HQET `J9` verification in `benchmarks/papers/04_linear_propagator_hqet/` (Issue #6).
- **Non-Aborting `brew` Fallback (Issue #12)**: Hardened `scripts/setup_deps.sh` so Homebrew formula failures do not abort the rest of the setup flow.

---

## [0.3.0] - 2026-12-29

### Added
- **Bundled Source-Only MIT Engines (`plugins/feynall/engines/`)** (PR #3):
  - Bundled patched **SubTropica 1.2.16** (`patch_version: 3`, MIT: `SubTropica.wl`, `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m`) with functional `polymake` unit-square verification, validated 4-field geometry parsing, and native-header checks for optional `HyperFLINT` binaries; strictly excludes CC BY-NC-SA 4.0 `library-bundled/` data.
  - Bundled **AMFlow 2.0** (MIT: `AMFlow.m` defaulting to pure Wolfram Language `"DESolver" -> "MMA"`, `diffeq_solver/DESolver.m`, and path-neutral `ibp_interface/{Blade,FIRE+LiteRed,FiniteFlow+LiteRed,Kira}/*` adapters); strictly excludes platform-specific `desolver`/`link` binaries and external reducer sources.
- **Four Paired Live Physics Validation Cases**: Added `benchmarks/live_cases/{mass,higgs,vector,magnetic}` with `verify.py` and paired SubTropica + AMFlow/Blade master scripts (`plugins/feynall/skills/feynall-run/scripts/{masters.py,masters.wl}`).
- **Apple Silicon Blade Builder**: Shipped `scripts/build_amflow_blade_macos.sh` to fetch pinned Blade and FiniteFlow sources and build locally under `~/.feynall/engines/blade/apple-silicon`.
- **HQET D.12 `J9` Cross-Check & Live Tests**: Added fixed-point 4-pole comparison driver `benchmarks/papers/04_linear_propagator_hqet/verify_j9.py` and new test suites (`test_amflow_adapter.py`, `test_hqet_live.py`, `test_calculation_chain.py`, `test_engine_bench_fixes.py`, `test_live_wl_templates.py`, `test_runtime_doctor_fixes.py`, `test_verifier_polygamma.py`, `test_review_regressions.py`).

### Changed
- **Calculation Integrity Hardening (PR #2)**: Separated mock and production caches, isolated workspace profiles, preserved integral identities, tightened Kira probe verification, rejected incomplete numeric comparisons, tracked report inputs, and repaired Wolfram execution and amplitude assembly paths.
- **Apple Silicon HyperFLINT LR Isolation**: Disabled crashing in-process `HyperFLINT` 1.2.16 LR order search on `MacOSX-ARM64`, defaulting LR search to `HyperIntica` with separate `lr_order_backend` recording while keeping library transport configurable.
- **Strict Export Inventory Enforcement**: Updated `scripts/export_plugin.py` to copy only whitelisted source-only engine inventories and fail verification if native binaries (`desolver`, `link`, `.so`/`.dylib`/`.dll`/`.exe`), `library-bundled/`, or machine-specific private paths appear.

### Fixed
- **Wolfram 14.3 Live Execution & IBP Reducer Gates**:
  - Enforced pre-`SolveIntegrals` file dependency gates in `amflow_solve.wl.j2` for all four IBP reducers (`Blade`, `FiniteFlow+LiteRed`, `FIRE+LiteRed`, `Kira`/`FERMATPATH`) unless `SkipReduction -> True`, eliminating silent false zeros.
  - Added `Unprotect[System\`Commutator, System\`MatrixSymbol]` and `FR$Parallel = False` default in `feynrules_export.wl.j2` for Wolfram 14.x compatibility.
  - Skipped Qt `Paint` PDF export on headless Unix sessions without a FrontEnd and wrapped GUI export in `TimeConstrained` in `feynarts_gen.wl.j2`.
  - Allowed valid scaleless `0` and UV-finite `SeriesData`, simplified `PolyGamma` constants, guarded `mzv[n > 1]`, added tri-state `use_hyperflint` and OS-aware Blade fallback paths, and fixed `blade_run.wl.j2` threads/cuts/ASCII escaping.
  - Expanded sandboxed high-precision `mpmath` evaluation in `verifier.py` and `pak_canon.py` (`PolyGamma`, `HarmonicNumber`, `Catalan`, `Glaisher`, `LogGamma`, multi-argument `Gamma`/`Beta`/`Zeta`/`PolyLog`/`ArcTan`/`Log`).
  - Added process-group isolation and cleanup on timeout/cancel in `jobs.py` and `runners/local.py` (preventing orphan `WolframKernel` leaks while preserving partial stdout), POSIX `wolframscript` SIGSEGV fallback to direct kernel execution, bundled engine detection in `doctor.py`, and `stnsLedger` namespace registration in `SubTropica.wl`.

---

## [0.2.2] - 2026-12-28

### Added
- **macOS 26/27 Patched `polymake 4.15` Builder (`scripts/build_polymake_macos.sh`)** (Refs #1): Automated native source compilation via Homebrew `gcc` or `llvm@19` with `support/configure.pl` flag patching and GCC 14+ `lrs` compatibility flags to avoid Apple Clang 21 / libc++ 21 build failures.

### Fixed
- **macOS 26/27 / Apple Clang 21 Installer & Doctor Hardening (Refs #1)**:
  - Updated `scripts/setup_deps.sh` to handle missing Homebrew `polymake`/`mpsolve` formulae gracefully, build `mpsolve`, `HyperFLINT`, and AMFlow `desolver` on Darwin with Homebrew `libomp`/`mimalloc`/static FLINT paths, and avoid aborting the full install when `polymake` is unavailable.
  - Fixed `scripts/install_wl_packages.wl` `--dry-run` CLI handling and added `git clone` fallback when Mathematica `Import` fails on GitHub raw URLs.
  - Updated `doctor.py`, `feynall-setup` (`macos-arm64.md`), `docs/installation.md`, and `tests/test_setup_scripts.py`.

---

## [0.2.1] - 2026-12-28

### Added
- **Zero-Docker Smart Incremental Installers**: Added `scripts/setup_deps.sh` (macOS/Linux/WSL2), `scripts/setup_deps.ps1` (Windows 10/11 PowerShell), and `scripts/install_wl_packages.wl` with `--dry-run` auto-detection of already-installed tools.
- **Zero-History Blind Evaluation Harness (`evals/`)**: Added `evals/README.md`, `evals/blind_eval_prompts.md`, and `evals/grade_blind_eval.py` (12 objective checks) plus `tests/test_blind_regressions.py` and `tests/test_setup_scripts.py`.

### Fixed
- **7 Blind-Evaluation Regressions**: Fixed Wolfram `InputForm` parsing and normalization in `verifier.py`, convention conversion details in `conventions.py`, template generation guards in `templates.py` (`amflow_solve.wl.j2`, `subtropica_eval.wl.j2`, `kira_kinematics.yaml.j2`), MCP server wiring in `server.py`, and pipeline contract documentation.

---

## [0.2.0] - 2026-12-28

### Added
- **Phase 2 Acceleration Layer (`plugins/feynall/mcp_server/src/feynall_mcp/accel/`)**:
  - Alexey Pak canonicalizer and Lee scaleless-zero pruner (`pak_canon.py`).
  - Two-tier O(1) SQLite cache (`mi_cache.sqlite` + read-only runtime index over a user's local `SubTropica/library-bundled/`).
  - Persistent warm `polymake` daemon (`polymake_daemon.py`) with `tropical_cache.sqlite`, Unix-socket / Windows↔WSL2 loopback RPC, and drop-in `$PolymakeCommand` shim.
  - Parallel multi-MI orchestrator (`parallel_orchestrator.py`) and side-by-side `upstream`/`feynall-fast` fork switcher (`upstream_forks.py`), expanding the MCP server to 18 tools / 5 resources with full unit coverage in `tests/test_accel.py`.
- **Tri-Platform Release Packaging**: Updated `scripts/export_plugin.py`, `.github/workflows/release-zip.yml`, and `tests/test_manifests.py` to build and verify isolated ZIP bundles for **Antigravity**, **Codex**, and **Claude**.

### Fixed
- Matched whitespace and payload handling in the `perl_mock` cold `polymake` benchmark for CI (`6ea3784`).

---

## [0.1.0] - 2026-12-28

*(Initial repository commit `07adfb6`, prior to the first tagged release `v0.2.0`.)*

### Added
- Initial multi-loop Feynman diagram automation plugin (`plugins/feynall/`) supporting Google Antigravity, OpenAI Codex, Claude Code, and Claude Desktop Cowork.
- Eight portable skills (`feynall-setup`, `feynall-run`, `feynrules-model`, `feynarts-feyncalc`, `ibp-reduction`, `subtropica-analytic`, `amflow-numeric`, `loop-verify-report`) with progressive-disclosure references.
- Local stdio MCP server (`feynall-mcp`) with local, WSL2, SSH, and Slurm runners, deterministic convention translation, high-precision `mpmath` verifier, 13 Wolfram/Kira/Slurm Jinja2 templates, 5 published-paper benchmarks, and manifest/conventions/protocol/runtime test suites.

[Unreleased]: https://github.com/Guns160/FeynALL/compare/v0.8.1...HEAD
[0.8.1]: https://github.com/Guns160/FeynALL/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Guns160/FeynALL/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Guns160/FeynALL/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Guns160/FeynALL/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Guns160/FeynALL/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Guns160/FeynALL/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Guns160/FeynALL/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/Guns160/FeynALL/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/Guns160/FeynALL/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Guns160/FeynALL/compare/07adfb6...v0.2.0
[0.1.0]: https://github.com/Guns160/FeynALL/commit/07adfb6
