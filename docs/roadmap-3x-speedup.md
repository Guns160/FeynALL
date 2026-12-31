# FeynALL Phase 2: Optional `feynall-fast` Acceleration Channel (10×–170× Measured vs. `1.0×` Default Bundled Baseline)

> [!IMPORTANT]
> **Channel & Baseline Scope**
> - **Locally installed `feynall-fast` engines (auto-activated by default when built)**: When installed under `~/.feynall/engines/{subtropica,amflow}/feynall-fast` (for example via `scripts/setup_deps.sh --profile full`), FeynALL automatically discovers and uses the native compiled `HyperFLINT` + AMFlow 2.0 C++ `desolver` engines built from the single-source fork branch ([`Guns160/SubTropica@feynall`](https://github.com/Guns160/SubTropica/tree/feynall) and [`Guns160/AMFlow@feynall`](https://github.com/Guns160/AMFlow/tree/feynall)), combined with FeynALL's built-in MCP acceleration layer (Section 1).
> - **Source-only bundled fallback engines (`1.0×` baseline)**: When native binaries are not installed locally, FeynALL falls back automatically to the source-only MIT runtimes bundled in `plugins/feynall/engines/` (**SubTropica 2.0.0**, `patch_version: 4`, 9 MIT source/metadata files synced from `Guns160/SubTropica@feynall` via `scripts/sync_engines.py`, + **AMFlow 2.0** synced from `Guns160/AMFlow@feynall` defaulting to pure Wolfram Language `"DESolver" -> "MMA"`). The repository and exported plugin ZIPs never ship prebuilt native binaries (`HyperFLINT`, `desolver`, `link`) or CC BY-NC-SA `library-bundled/` data (enforced by `scripts/export_plugin.py --verify`; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)).
> - **Apple Silicon (`MacOSX-ARM64`) HyperFLINT `v2.0.0+` LibraryLink (Issue #7 resolved)**: On `MacOSX-ARM64`, `SubTropica v2.0.0` (`feynall-v2.0.0-r2`) fixes the missing OpenMP dynamic-schedule symbol (`___kmpc_dispatch_deinit`) in `libhyperflint_librarylink.dylib` and passes 74/74 HyperFLINT CTests + Mach-O symbol gates + multi-facet LibraryLink reload stress tests on real `macos-26` arm64 CI. FeynALL enables `HyperFLINT v2.0.0+` by default on Apple Silicon whenever installed, retaining `HyperIntica` LR isolation only for legacy `v1.2.x` checkouts.

Phase 2 combines **three orthogonal, license-clean acceleration layers** — one built into `FeynALL` and two native forks on the single-source `feynall` branch — to achieve **10×–170×+ measured wall-clock speedups** on Linux x86_64 while enforcing **exact symbolic / 45–179 digit numerical invariance** against untouched upstream binaries (`1.0×` baseline):

1. **FeynALL Algorithmic Acceleration Layer & Hardened Supervisor** (`Guns160/FeynALL`, `MIT` — `plugins/feynall/mcp_server/src/feynall_mcp/`, included in FeynALL by default):
   - Exact Symanzik $(U, F)$ & **Alexey Pak canonicalizer** + **Lee scaleless-zero pruner** (`pak_canon.py`) for cross-diagram master-integral deduplication.
   - Two-tier **O(1) SQLite cache** (`~/.feynall/mi_cache.sqlite` + pure-Python read-only **`CNickelIndex`** local library index in `accel/cnickel.py` over the user's separately installed `SubTropica/library-bundled/` or `ui/library.json`, with instant `elliptic`/`Genus >= 1` early routing to AMFlow, zero Wolfram kernels, symlink refusal, 4 MB/64 MB file caps, ANSI/control/bidi stripping, and `UNTRUSTED_DATA_NOTICE` untrusted-data boundary — zero CC BY-NC-SA data copied into `FeynALL`).
   - **Persistent warm `polymake` daemon** (`polymake_daemon.py`) with persistent disk `tropical_cache.sqlite`, Unix socket (Linux/macOS/WSL2) & loopback TCP+token (Windows↔WSL2), `batch_eval` RPC, and drop-in `$PolymakeCommand` shim.
   - **Hardened `feynall-mcp` job supervisor** (`procs.py`, `runners/local.py`): `VmRSS+VmSwap` (Linux) / `ri_phys_footprint` (macOS) memory limits, disk pre-flight and runtime free-space check (`min_free_disk_gb`, default `0.5` GB), `no_license_seat` failure classification, `python3 -I` isolated supervisor execution with SHA-256 config verification, and safe `PATH` filtering (`filter_safe_path_env`).
   - **Parallel multi-MI orchestrator** + speculative Stage 5a/5b overlap + baseline-vs-fast telemetry (`parallel_orchestrator.py`) and side-by-side fork switcher (`upstream_forks.py`).
2. **`feynall-fast` `SubTropica` Fork** ([`Guns160/SubTropica`](https://github.com/Guns160/SubTropica/tree/feynall), branch `feynall`, MIT code + untouched CC BY-NC-SA 4.0 data; requires local `HyperFLINT` build):
   - **S1 (`HyperFLINT` `lr_search.cpp`, `poly.cpp`)**: OpenMP-parallel layer-$k$ DP, 128-bit structural FLINT hashing replacing `to_string()` keys + 16-shard `LrMemo`, persistent cross-face `PolyCtx` reuse, exact dead-layer / monomial resultant skips, and deg-1 Horner / deg-2×2 Bézout resultant fast paths. *(Verified on Linux x86_64 and macOS 26 arm64 for `v2.0.0+`; legacy `v1.2.x` remains isolated on Apple Silicon.)*
   - **S2 (`bridge/cli/main.cpp`, `SubTropica.wl`)**: Persistent streaming `hyperflint serve-ndjson` worker mode + zero-regex `json_min.hpp` JSON parsing.
   - **S3 (`handlers.cpp`, `SubTropica.wl`)**: Safe-auto `HF_LAZY_SUM` on multi-addend R-class faces with automatic fused fallback.
   - **S4 (`SubTropica.wl`)**: Projective Newton polytope affine-isomorphism across all $E$ gauges (`stTryProjectiveGaugeReuse`), warm `polymake` daemon hook, native Windows `/bin/bash` fix in `STTropicalDataPrecompute`, and adaptive polling replacing `Pause[0.2]`.
   - **S6 (`HyperIntica.wl`)**: Rational `Expand[Together[f]] === 0` fast guards + memoized `PositiveRealQ`.
   - **Ubuntu 24.04 / FLINT 3.0.1 & macOS 26 arm64 build portability**: Out-of-the-box `CMakeLists.txt` + FLINT 3.0.1 fallback + Wolfram `libiomp5.dylib` static-schedule compatibility.
3. **`feynall-fast` `AMFlow 2.0` Fork** ([`Guns160/AMFlow`](https://github.com/Guns160/AMFlow/tree/feynall), branch `feynall`, MIT preserving full upstream Git history & copyright; requires local C++ `desolver` build):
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

### 2. `feynall-fast`: `SubTropica` + Native `HyperFLINT` C++17 (`Guns160/SubTropica@feynall`, `benchmarks_feynall/bench_ab.py`)

Measured on 4-core Linux x86_64; all **74/74 HyperFLINT v2.0.0 CTests PASS** on both Linux x86_64 and real `macOS 26 arm64` CI. *(Source-only bundled fallback remains active whenever native binaries are not installed locally.)*

| Workload | Baseline (`1.0×`) | Optimized (`feynall-fast`) | Speedup | Exact / Accuracy Gate |
|---|---:|---:|---:|---|
| `S1a_lr_round6_pole_face` (5-var multi-loop pole face LR) | `0.6638 s` | `0.0552 s` | **`12.02×`** | Exact `best_order` & `score=2202.25` |
| `S1b_lr_10face_diagram_sweep` (10-face diagram sweep) | `10.6471 s` | `0.9879 s` | **`10.78×`** | 10/10 exact `best_order` & `score` |
| `S2a_60x_1var_counterterm_batch` (`serve-ndjson`) | `0.9802 s` | `0.0551 s` | **`17.80×`** | 60/60 exact ≥ 45-digit match |
| `S3_lazy_sum_smirnov_5var_rclass` (5-var Smirnov R-class) | `26.3699 s` | `5.8307 s` | **`4.52×`** | Exact ≥ 45-digit match (39 RegKeys) |
| `S4_polymake_6gauge_projective_warm` (6-gauge 2L triangle-box) | `11.0421 s` | `1.8982 s` (cold-1+proj) / `0.0642 s` (warm+proj) | **`5.82×` / `172.08×`** | 6/6 gauges exact integers (17 facets, 36 vertices) |

### 3. `feynall-fast`: `AMFlow 2.0` Native C++ `diffeq_solver` (`Guns160/AMFlow@feynall`, `benchmarks_feynall/bench_desolver_ab.py`)

Measured on 4-core Linux x86_64 against upstream AMFlow 2.0 C++ `desolver`; all **9/9 workloads PASS** with full target precision (**72.0 – 179.3 exact decimal digits**, also cross-verified against `WorkingPre=260` ground truth). *(When `desolver` is not installed locally, the bundled AMFlow runtime defaults to pure-WL `"DESolver" -> "MMA"`.)*

| Workload | Baseline (`1.0×`) | Optimized (`feynall-fast`) | Speedup | Min Matching Digits |
|---|---:|---:|---:|---:|
| `check_amflow_5x5` (`WP=72, XO=100`) | `399.37 ms` | `41.50 ms` | **`9.62×`** | `72.0` |
| `amflow_5x5_12eps_1t` (`12 eps, 1t, WP=120, XO=200`) | `5,630.63 ms` | `732.77 ms` | **`7.68×`** (1-thread) | `119.8` |
| `amflow_5x5_12eps_4t` (`12 eps, 4t, WP=120, XO=200`) | `1,955.67 ms` (4p) | `257.22 ms` | **`7.60×`** vs 4p (**`21.89×`** vs 1t) | `119.8` |
| `ex_12x12_sing_match` (`12×12 2L, WP=180, XO=360`) | `973.08 ms` | `256.08 ms` | **`3.80×`** | `177.9` |
| `ex_12x12_match_run` (`12×12 2L, WP=180, XO=360`) | `2,826.67 ms` | `668.52 ms` | **`4.23×`** | `177.3` |
| `ex_12x12_8eps_transport_4t` (`8 eps × 12×12, WP=180, XO=360`) | `23,756.11 ms` | `2,395.29 ms` | **`9.92×`** | `177.2` |

---

## Automatic Local Native Engine Discovery vs. Bundled / `upstream` (`1.0×`)

- **Automatic default when built locally (`feynall-fast`)**: Installing via `scripts/setup_deps.sh --profile full` (or `accel_profile`) places compiled native engines under `~/.feynall/engines/{subtropica,amflow}/feynall-fast`. `feynall-mcp` auto-discovers those checkouts by default (with zero extra config) and activates `HyperFLINT` + AMFlow 2.0 C++ `desolver` automatically.
- **Bundled source-only fallback (`1.0×`)**: When no local native build is present, FeynALL falls back transparently to the source-only MIT runtimes bundled in `plugins/feynall/engines/` (**SubTropica 2.0.0** + **AMFlow 2.0** pure-WL `"DESolver" -> "MMA"`).
- **Explicit channel control**:
```text
accel_profile(action="install_fork", subtropica_channel="feynall-fast", amflow_channel="feynall-fast")
daemon_manage(action="start", daemon="polymake", workers=2)
```
To revert to untouched `upstream` (`1.0×`) for any A/B check:
```text
accel_profile(action="switch_fork", mode="baseline", subtropica_channel="upstream", amflow_channel="upstream")
```
