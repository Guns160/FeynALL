# FeynALL Phase 2: Optional `feynall-fast` Acceleration Channel (10×–170× Measured vs. `1.0×` Default Bundled Baseline)

> [!IMPORTANT]
> **Channel & Baseline Scope**
> - **Optional `feynall-fast` channel (`10×–170×` measured)**: The native SubTropica/`HyperFLINT` and AMFlow C++ `desolver` acceleration numbers in Sections 2–3 below apply **only** when you explicitly install and switch to the optional `feynall-fast` fork channel ([`Guns160/SubTropica@feat/feynall-10x-accel`](https://github.com/Guns160/SubTropica/tree/feat/feynall-10x-accel) + locally compiled native `HyperFLINT`, and [`Guns160/AMFlow@feat/feynall-10x-accel`](https://github.com/Guns160/AMFlow/tree/feat/feynall-10x-accel) + locally compiled native C++ `desolver`), combined with FeynALL's built-in MCP acceleration layer (Section 1).
> - **Default bundled engines (`1.0×` baseline)**: The source-only MIT runtimes bundled in `plugins/feynall/engines/` (**SubTropica 2.0.0**, `patch_version: 4`, 9 MIT source/metadata files, `arXiv:2604.20954` + `arXiv:2612.17265`, + `AMFlow 2.0` defaulting to pure Wolfram Language `"DESolver" -> "MMA"`) are the **`1.0×` upstream + FeynALL safety/portability patch baseline**. SubTropica 2.0.0 brings `"Subtraction" -> Automatic | "Damped" | "Undamped"`, `$STLastRoute`, `STAssembleNumeric`, and its built-in `stPropagatorSignPhase` Form-2 sign fix (FeynALL auto-detects `v1.2.x` vs `v2.0.0+` and guards `Simplify` above 50k leaves). They do **not** ship the `feat/feynall-10x-accel` fork code or prebuilt native binaries (`HyperFLINT`, `desolver`, `link` — excluded by `scripts/export_plugin.py --verify`; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)).
> - **Apple Silicon (`MacOSX-ARM64`) HyperFLINT LR search isolation (Issue #7)**: On `MacOSX-ARM64`, historical in-process `HyperFLINT` `1.2.16` linear-reducibility (`find_lr_orders`) search caused Wolfram kernel crashes. The bundled SubTropica `2.0.0` runtime (`plugins/feynall/engines/subtropica/PATCH_VERSION.json`, `hyperflint_lr`) retains the `MacOSX-ARM64` `1.2.16` `stIsolateHFLRQ` isolation helper for backward safety while using upstream `2.0.0` subtraction/CG/HyperFLINT routing; additionally, FeynALL's `subtropica_eval.wl.j2` template defaults `MacOSX-ARM64` LR order search to `HyperIntica` when `use_hyperflint` is unset (recorded in `lr_order_backend`), keeping CLI fallback gated by policy. This isolation is a stability guard and does **not** fix the underlying native C++ library crash (tracked in GitHub Issue #7); consequently, the Linux x86_64 HyperFLINT LR speedups in Section 2 (`S1a`, `S1b`) do not apply to the default Apple Silicon LR search path.

Phase 2 combines **three orthogonal, license-clean acceleration layers** — one built into `FeynALL` and two opt-in native forks on the `feynall-fast` channel — to achieve **10×–170×+ measured wall-clock speedups** on Linux x86_64 while enforcing **exact symbolic / 45–179 digit numerical invariance** against untouched upstream binaries (`1.0×` baseline):

1. **FeynALL Algorithmic Acceleration Layer & Hardened Supervisor** (`Guns160/FeynALL`, `MIT` — `plugins/feynall/mcp_server/src/feynall_mcp/`, included in FeynALL by default):
   - Exact Symanzik $(U, F)$ & **Alexey Pak canonicalizer** + **Lee scaleless-zero pruner** (`pak_canon.py`) for cross-diagram master-integral deduplication.
   - Two-tier **O(1) SQLite cache** (`~/.feynall/mi_cache.sqlite` + pure-Python read-only **`CNickelIndex`** local library index in `accel/cnickel.py` over the user's separately installed `SubTropica/library-bundled/` or `ui/library.json`, with instant `elliptic`/`Genus >= 1` early routing to AMFlow, zero Wolfram kernels, symlink refusal, 4 MB/64 MB file caps, ANSI/control/bidi stripping, and `UNTRUSTED_DATA_NOTICE` untrusted-data boundary — zero CC BY-NC-SA data copied into `FeynALL`).
   - **Persistent warm `polymake` daemon** (`polymake_daemon.py`) with persistent disk `tropical_cache.sqlite`, Unix socket (Linux/macOS/WSL2) & loopback TCP+token (Windows↔WSL2), `batch_eval` RPC, and drop-in `$PolymakeCommand` shim.
   - **Hardened `feynall-mcp` job supervisor** (`procs.py`, `runners/local.py`): `VmRSS+VmSwap` (Linux) / `ri_phys_footprint` (macOS) memory limits, disk pre-flight and runtime free-space check (`min_free_disk_gb`, default `0.5` GB), `no_license_seat` failure classification, `python3 -I` isolated supervisor execution with SHA-256 config verification, and safe `PATH` filtering (`filter_safe_path_env`).
   - **Parallel multi-MI orchestrator** + speculative Stage 5a/5b overlap + baseline-vs-fast telemetry (`parallel_orchestrator.py`) and side-by-side fork switcher (`upstream_forks.py`).
2. **Optional `feynall-fast` `SubTropica` Fork** ([`Guns160/SubTropica`](https://github.com/Guns160/SubTropica/tree/feat/feynall-10x-accel), branch `feat/feynall-10x-accel`, MIT code + untouched CC BY-NC-SA 4.0 data; requires local `HyperFLINT` build):
   - **S1 (`HyperFLINT` `lr_search.cpp`, `poly.cpp`)**: OpenMP-parallel layer-$k$ DP, 128-bit structural FLINT hashing replacing `to_string()` keys + 16-shard `LrMemo`, persistent cross-face `PolyCtx` reuse, exact dead-layer / monomial resultant skips, and deg-1 Horner / deg-2×2 Bézout resultant fast paths. *(On Apple Silicon, in-process LR search remains isolated pending Issue #7.)*
   - **S2 (`bridge/cli/main.cpp`, `SubTropica.wl`)**: Persistent streaming `hyperflint serve-ndjson` worker mode + zero-regex `json_min.hpp` JSON parsing.
   - **S3 (`handlers.cpp`, `SubTropica.wl`)**: Safe-auto `HF_LAZY_SUM` on multi-addend R-class faces with automatic fused fallback.
   - **S4 (`SubTropica.wl`)**: Projective Newton polytope affine-isomorphism across all $E$ gauges (`stTryProjectiveGaugeReuse`), warm `polymake` daemon hook, native Windows `/bin/bash` fix in `STTropicalDataPrecompute`, and adaptive polling replacing `Pause[0.2]`.
   - **S6 (`HyperIntica.wl`)**: Rational `Expand[Together[f]] === 0` fast guards + memoized `PositiveRealQ`.
   - **Ubuntu 24.04 / FLINT 3.0.1 build portability**: Out-of-the-box `CMakeLists.txt` + FLINT 3.0.1 fallback.
3. **Optional `feynall-fast` `AMFlow 2.0` Fork** ([`Guns160/AMFlow`](https://github.com/Guns160/AMFlow/tree/feat/feynall-10x-accel), branch `feat/feynall-10x-accel`, MIT preserving full upstream Git history & copyright; requires local C++ `desolver` build):
   - **C1 (`sparse.hpp/cpp`)**: Contiguous flat-vector `Eq` + $O(1)$ leading-variable bucketing + linear merge scratch + 1-cycle exponent-screened `fast_lt_chop` / `fast_abs_gt`.
   - **C2 (`mpsolver.cpp`, `series.hpp/cpp`, `utils.hpp`)**: Zero-alloc raw `mpc_t` FMA kernels with bit-exact real/imaginary fast paths, precomputed `inv_dx0`/`inv_p0`, nonzero adjacency skipping, shared-`bd` batched `map_rational_expansion`, and OpenMP column-major `regular_matching`.
   - **C3 (`Makefile`, `apps.cpp`, `diffeq.cpp`, `polyrat.hpp`, `io.hpp/cpp`)**: Default `OPENMP=yes`, optional `-lmimalloc`, square-free GCD pole splitting + exact deg 1/2 & Vieta-certified deg 3 analytic root solvers (eliminating external `mpsolve` forks), dense vector `Parser`, zero-entry `cancel` short-circuit, zero-copy `mpfr_asprintf`.
   - **C4/C5 (`mpsolver.cpp`, `series.cpp`, `polylt.cpp`)**: $O(1)$ 1×1 Fuchsian `find_pow_log`, single-inversion 450-digit `try_pow_log`, hoisted `log`/`mypow` invariants, single-pass `rlen==1 && logk==0` singular matching, OpenMP behavior loop, certified adaptive `regular_run`, plus 2 upstream bug fixes (`Segments::run` `poles_all` transform & `amflow` `method == 2`).
   - **M1–M3 (`AMFlow.m`, `ibp_interface/Kira/interface.m`)**: `DirectCPPBatch` OpenMP YAML bypass, cross-point `TransportIntegrals` DE continuation, SHA-256 `HashSystemCache`, parallel boundary regions, adaptive `RunProcessWithLog` polling, certified `AdaptiveEpsSamples` holdout guard.

---

## Live Measured A/B Benchmark Results (4-Core Linux x86_64, `feynall-fast` Native Builds)

Every benchmark below compares the **untouched upstream binary (`1.0×`)** against our accelerated build on the exact same Linux x86_64 machine and inputs. Section 1 applies to FeynALL's built-in MCP acceleration layer; Sections 2–3 apply **only** to the optional `feynall-fast` fork channel with locally compiled native `HyperFLINT` and C++ `desolver` binaries (not the default source-only bundled engines in `plugins/feynall/engines/`).

### 1. FeynALL Acceleration Layer (`Guns160/FeynALL`, `tests/test_accel.py`)

| Workload | Baseline (`1.0×`) | FeynALL Accelerated | Speedup | Verification Gate |
|---|---:|---:|---:|---|
| SubTropica `library-bundled` lookup (1,107 entries / 381 results) | `119.07 ms` ($O(N)$ JSON) | `0.386 ms` (O(1) SQLite) | **`308.4×`** | Exact match + `elliptic` early route |
| Live `polymake 4.11` (4 multi-var scripts, cache miss) | `7,940.1 ms` | `278.8 ms` (2 warm workers) | **`28.48×`** | `byte_identical = True` |
| Live `polymake 4.11` (4 multi-var scripts, SQLite cache hit) | `7,940.1 ms` | `69.93 ms` | **`113.54×`** | `byte_identical = True` |

### 2. Optional `feynall-fast`: `SubTropica` + Native `HyperFLINT` C++17 (`Guns160/SubTropica@feat/feynall-10x-accel`, `benchmarks_feynall/bench_ab.py`)

Measured on 4-core Linux x86_64; all **15/15 upstream HyperFLINT CTests PASS**. *(Not active in the default source-only bundle; on macOS ARM64, in-process HyperFLINT LR search is isolated to `HyperIntica` per Issue #7.)*

| Workload | Baseline (`1.0×`) | Optimized (`feynall-fast`) | Speedup | Exact / Accuracy Gate |
|---|---:|---:|---:|---|
| `S1a_lr_round6_pole_face` (5-var multi-loop pole face LR) | `0.6638 s` | `0.0552 s` | **`12.02×`** | Exact `best_order` & `score=2202.25` |
| `S1b_lr_10face_diagram_sweep` (10-face diagram sweep) | `10.6471 s` | `0.9879 s` | **`10.78×`** | 10/10 exact `best_order` & `score` |
| `S2a_60x_1var_counterterm_batch` (`serve-ndjson`) | `0.9802 s` | `0.0551 s` | **`17.80×`** | 60/60 exact ≥ 45-digit match |
| `S3_lazy_sum_smirnov_5var_rclass` (5-var Smirnov R-class) | `26.3699 s` | `5.8307 s` | **`4.52×`** | Exact ≥ 45-digit match (39 RegKeys) |
| `S4_polymake_6gauge_projective_warm` (6-gauge 2L triangle-box) | `11.0421 s` | `1.8982 s` (cold-1+proj) / `0.0642 s` (warm+proj) | **`5.82×` / `172.08×`** | 6/6 gauges exact integers (17 facets, 36 vertices) |

### 3. Optional `feynall-fast`: `AMFlow 2.0` Native C++ `diffeq_solver` (`Guns160/AMFlow@feat/feynall-10x-accel`, `benchmarks_feynall/bench_desolver_ab.py`)

Measured on 4-core Linux x86_64 against upstream AMFlow 2.0 C++ `desolver`; all **9/9 workloads PASS** with full target precision (**72.0 – 179.3 exact decimal digits**, also cross-verified against `WorkingPre=260` ground truth). *(The default bundled AMFlow runtime in `plugins/feynall/engines/amflow/` is source-only and defaults to `"DESolver" -> "MMA"`.)*

| Workload | Baseline (`1.0×`) | Optimized (`feynall-fast`) | Speedup | Min Matching Digits |
|---|---:|---:|---:|---:|
| `check_amflow_5x5` (`WP=72, XO=100`) | `399.37 ms` | `41.50 ms` | **`9.62×`** | `72.0` |
| `amflow_5x5_12eps_1t` (`12 eps, 1t, WP=120, XO=200`) | `5,630.63 ms` | `732.77 ms` | **`7.68×`** (1-thread) | `119.8` |
| `amflow_5x5_12eps_4t` (`12 eps, 4t, WP=120, XO=200`) | `1,955.67 ms` (4p) | `257.22 ms` | **`7.60×`** vs 4p (**`21.89×`** vs 1t) | `119.8` |
| `ex_12x12_sing_match` (`12×12 2L, WP=180, XO=360`) | `973.08 ms` | `256.08 ms` | **`3.80×`** | `177.9` |
| `ex_12x12_match_run` (`12×12 2L, WP=180, XO=360`) | `2,826.67 ms` | `668.52 ms` | **`4.23×`** | `177.3` |
| `ex_12x12_8eps_transport_4t` (`8 eps × 12×12, WP=180, XO=360`) | `23,756.11 ms` | `2,395.29 ms` | **`9.92×`** | `177.2` |

---

## Switching Between Default Bundled / `upstream` (`1.0×`) and Optional `feynall-fast` (`10×+`)

- **Default out-of-the-box channel (`1.0×` baseline)**: Uses the source-only MIT runtimes bundled in `plugins/feynall/engines/` (**SubTropica 2.0.0**, `patch_version: 4`, 9 MIT source/metadata files + **AMFlow 2.0** with pure-WL `"DESolver" -> "MMA"`).
- **Optional `feynall-fast` channel (`10×+`)**: Use the `accel_profile` MCP tool (or `feynall-setup` / `scripts/setup_deps.sh --profile full`) to install, compile native `HyperFLINT` and C++ `desolver`, and switch to the accelerated forks:
```text
accel_profile(action="install_fork", subtropica_channel="feynall-fast", amflow_channel="feynall-fast")
daemon_manage(action="start", daemon="polymake", workers=2)
```
To revert to untouched `upstream` (`1.0×`) for any A/B check:
```text
accel_profile(action="switch_fork", mode="baseline", subtropica_channel="upstream", amflow_channel="upstream")
```
