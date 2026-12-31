# Upstream Contributions & Single-Source Fork Strategy

FeynALL maintains two MIT-licensed integration forks — [`Guns160/SubTropica`](https://github.com/Guns160/SubTropica) and [`Guns160/AMFlow`](https://github.com/Guns160/AMFlow) — preserving full upstream Git history and original copyright notices.

Every Wolfram Language runtime file bundled under `plugins/feynall/engines/` is generated strictly from a pinned annotated tag on each fork's `feynall` branch by [`scripts/sync_engines.py`](../scripts/sync_engines.py), and verified on every CI run via `python3 scripts/sync_engines.py --check`.

---

## 1. Single-Source Integration Branches & Pinned Tags

| Engine | Upstream Commit | Integration Branch | Pinned Tag | Fork Commit | Bundled Diff Policy |
|---|---|---|---|---|---|
| **SubTropica 2.0.0** | `SubTropica/SubTropica@v2.0.0` (`994cee4`) | `Guns160/SubTropica@feynall` | `feynall-v2.0.0-r2` | `ae787d9` | `HyperIntica.wl`, `mzv.wl`, `PolynomialQuotientFF.wl`, `Kernel/init.m` byte-identical to upstream (0 diff lines); minimal zero-whitespace-noise portability patch in `SubTropica.wl` |
| **AMFlow 2.0** | `multiloop-pku/amflow@master` (`e3f29c9`) | `Guns160/AMFlow@feynall` | `feynall-v2.0-r2` | `dbc251e` | `FiniteFlow+LiteRed/sup.m` byte-identical to upstream; 1-line path sanitization in `DESolver.m`; minimal path-neutral `ibp_interface/*` adapters + Blade 2-master-kernel subkernel fix + `DESolver -> "MMA"` default & `DirectCPPBatch` congruence-class/summation fix (`AMFlow.m`, `io.cpp`, `mpsolver.cpp`) |

### Default Bundled Channel vs. Acceleration Channel Evaluation (Issue #11)

- **Bundled plugin default (`plugins/feynall/engines/`)**: stays **source-only MIT** (`SubTropica 2.0.0` + `AMFlow 2.0` defaulting to pure Wolfram `"DESolver" -> "MMA"`), because exported tri-platform plugin ZIPs (`antigravity`, `codex`, `claude`) strictly forbid platform-specific compiled binaries (`desolver`, `link`, `hyperflint`, `.so`/`.dylib`/`.dll`/`.exe`) and CC BY-NC-SA 4.0 data (`library-bundled/`).
- **Local acceleration channel (`feynall-fast`, branch `feynall`)**: installs from the exact same single-source `feynall` integration branch on `Guns160/SubTropica` and `Guns160/AMFlow` via `scripts/setup_deps.sh`, compiling native `HyperFLINT` (`hyperflint-cli` + `libhyperflint_librarylink`) and `AMFlow 2.0` C++ `desolver`. Once locally built, `subtropica_eval.wl.j2` and `amflow_solve.wl.j2` automatically discover and enable the native acceleration binaries with zero user config edits.

---

## 2. Prepared Upstream Pull Request Branches

To keep upstream contributions surgical, reviewable, and free of FeynALL-specific packaging changes, dedicated PR branches sit directly on top of each upstream default branch:

### (a) AMFlow: Two `diffeq_solver` Bug Fixes

- **Upstream**: [`multiloop-pku/amflow`](https://gitlab.com/multiloop-pku/amflow) (`master` @ `e3f29c9`)
- **Clean PR branch**: [`Guns160/AMFlow@upstream-pr/fix-desolver-poles-all-and-method2`](https://github.com/Guns160/AMFlow/compare/main...upstream-pr/fix-desolver-poles-all-and-method2) (commit `4bc5414`, **2 files, +3 / -2 lines**)
- **Fixes included**:
  1. **`diffeq_solver/src/diffeq.cpp` (`Segments::run`)**: Transform `poles_all` into `[0, 1]` segment coordinates alongside `poles_phy` (`for (auto& pole : poles_all) pole = a * pole + b;`), fixing missed pole-radius adaptation and unnecessary precision inflation along analytic continuation paths.
  2. **`diffeq_solver/src/mpsolver.cpp` (`MPSolver::amflow`)**: Change `else if (method == 1)` to `else if (method == 1 || method == 2)` before calling `regular_run(seg_run, bc);`, fixing the bug where `method == 2` computed `seg_run` via `Method::Zero` and then silently skipped `regular_run`.
- **Verification**: Builds cleanly with `g++`/`clang++` (`OPENMP=yes`), verified against upstream `DESolver.m` across 9 live benchmark systems to 55–179 decimal digits.

### (b) SubTropica / HyperFLINT: LibraryLink Teardown, OpenMP Thread Safety & CMake Portability

- **Upstream**: [`SubTropica/SubTropica`](https://github.com/SubTropica/SubTropica) (`main` / `v2.0.0` @ `994cee4`)
- **Clean PR branch**: [`Guns160/SubTropica@upstream-pr/fix-hyperflint-librarylink-and-cmake`](https://github.com/SubTropica/SubTropica/compare/main...Guns160:SubTropica:upstream-pr/fix-hyperflint-librarylink-and-cmake) (commits `c75beec` + `6c2851c`, **8 files**)
- **Fixes included**:
  1. **`HyperFLINT/bridge/librarylink/hf_library.cpp`**: Call `hyperflint::lr_search::reset_lr_memos()` strictly before `flint_cleanup_master()` in every LibraryLink entry point (`hf_find_lr_orders`, `hf_factor_table`, `hf_find_lr_orders_scan`, `hf_hyperflint_sym`, `hf_clear_state`) and `WolframLibrary_uninitialize` so no FLINT objects outlive `flint_cleanup_master()` or `dlclose`.
  2. **`HyperFLINT/src/integrator/integration_step.cpp:1557`**: Guard `#pragma omp for schedule(dynamic, 1)` in `check_divergences_pass` with `#ifdef HF_OMP_FULL_SCHEDULES` (falling back to `schedule(static, 1)` in `hyperflint_nomp_sd`), eliminating the leaked `___kmpc_dispatch_deinit` undefined symbol that broke Wolfram's bundled `libiomp5.dylib` on Apple Silicon macOS.
  3. **`HyperFLINT/src/core/poly.cpp`**: Replace unsynchronized `static int cached = -1` in `mul_narrow_enabled()` and double-checked non-atomic `DumpMulState::initialized` with C++11 thread-safe static initialization under OpenMP.
  4. **`HyperFLINT/CMakeLists.txt` & `HyperFLINT/scripts/build_static_flint.sh`**:
     - Auto-detect Homebrew `libomp` on macOS (`arm64` & `x86_64`), static `libflint.a`/`libgmp.a`/`libmpfr.a` locations, and add missing `-Wl,-U,_mi_*` weak symbols when `HF_MIMALLOC=OFF`.
     - Derive `_HF_STATIC_FLINT_INCLUDE_DIRS` from `HF_FLINT_STATIC_ARCHIVE` and prepend it ahead of system `FLINT_INCLUDE_DIRS` to prevent FLINT 3.0/3.4 header/archive ABI mismatches.
     - Exclude `c_abi.cpp` from `hyperflint_nomp_sd` (`HF_SOURCES_LIBRARYLINK`), guard `mimalloc` hooks cleanly under `#ifdef HF_USE_MIMALLOC`, pass `-Wl,--no-as-needed` for Linux LibraryLink CTest, and pass `-fexceptions` in `build_static_flint.sh`.
  5. **`HyperFLINT/scripts/build_librarylink_dylib.sh`**: Fix the command-substitution subshell bug (`$(... rc=1 ...)`) in `gate_macos` and `gate_linux` that silently exited `0` when an ABI/OpenMP symbol gate failed, and enforce `__kmpc_dispatch_deinit == 0` on both macOS and Linux.
- **Verification**: Passes all 74 core C++ / LR-search / `dlopen` LibraryLink CTests, Mach-O/ELF ABI gates (`fmpz=0`, `___kmpc_dispatch_deinit=0`, `___kmpc_fork_call=1`), and multi-facet in-process LibraryLink stress & reload cycles on Linux x86_64 and Apple Silicon (`macos-26` arm64) GitHub Actions runners.
