# macOS (Apple Silicon arm64 & Intel x86_64) Runtime Reference

## Wolfram & User-Local / Homebrew Discovery
- Check `/Applications/Wolfram.app/Contents/MacOS/wolframscript` (14.1–15+) before `/Applications/Mathematica.app/Contents/MacOS/wolframscript` (≤14.0), and check `~/Library/Wolfram` vs `~/Library/Mathematica` for installed packages.
- Desktop apps (Antigravity, Claude Desktop Cowork, ChatGPT/Codex Desktop) spawn stdio servers with minimal `/usr/bin:/bin` `PATH`. FeynALL automatically prepends `~/.feynall/bin`, `~/.local/bin`, `/opt/homebrew/bin`, `/opt/homebrew/sbin`, and `/usr/local/bin` so source-built `polymake`, `mpsolve`, `hyperflint`, and `desolver` are always discovered.

## macOS 26 / 27 (Apple Clang 21 / libc++ 21) Compatibility Notes
- **`polymake` & `mpsolve` are not in Homebrew core**:
  - `mpsolve` is built automatically from source (`robol/MPSolve 3.2.1`) into `~/.local/bin/mpsolve` by `./scripts/setup_deps.sh --profile full` (using `GMP_CFLAGS`/`GMP_LDFLAGS` against Homebrew GMP/MPFR/MPC).
  - The third-party `apaffenholz/homebrew-polymake` tap is disabled on macOS ≥ 26 (Tahoe / macOS 27), and upstream `polymake 4.15` does not compile under Apple Clang 21 / libc++ 21 (`operations.h:1527`, `PuiseuxFraction.h:239`, `perl/wrappers.h:1380`).
  - Use our dedicated patched source builder (uses Homebrew `gcc` or `llvm@19`, patches `support/configure.pl` `-iwithsysroot`/`-arch` Perl flags, and passes `-Wno-error=incompatible-pointer-types` for bundled `lrs`):
    ```bash
    ./scripts/build_polymake_macos.sh --dry-run
    ./scripts/build_polymake_macos.sh --yes
    ```
  - Alternatively, use `polymake` from OSCAR / SageMath, or route SubTropica to a remote Linux SSH/Slurm profile.
- **SubTropica + `HyperFLINT`**:
  - `./scripts/setup_deps.sh` installs Homebrew `libomp` and `mimalloc`, builds static `libflint.a` (via `HyperFLINT/scripts/build_static_flint.sh`) when Mathematica headers are present, and compiles both `hyperflint-cli` and `hyperflint_librarylink` into `HyperFLINT/build-release/` (auto-discovered by `SubTropica.wl`).
  - A `failed to load` message for `dist/macos-arm64` can indicate a Git LFS pointer, a wrong architecture or a missing dependency. Keep Gatekeeper enabled. On the first launch after an update, the MCP server checks recognized `feynall-fast` installations and repairs them in the background. Check `tools.subtropica.hyperflint_maintenance` in verify mode and let any active repair finish.
  - If prerequisites are missing, use a native terminal and install them with `brew install cmake pkgconf gmp mpfr flint libomp`. For an immediate manual retry, check the target from the plugin export or FeynALL repository and stop jobs using the checkout first.
    ```bash
    python3 scripts/repair_hyperflint.py --with-spqr --dry-run
    python3 scripts/repair_hyperflint.py --with-spqr
    ```
  - Omit `--with-spqr` if Blade's paired FiniteFlow is unavailable. This leaves partial fractions optional. Load `Kernel/init.m` from the selected checkout in a fresh kernel so its companion packages are on `$Path`. Verify the native library and partial fractions separately with `env_doctor(mode="verify")`.
- **AMFlow 2.0 `desolver`**:
  - Built with Apple Clang + Homebrew `libomp` (`-Xpreprocessor -fopenmp`) so it links cleanly against Homebrew's `libc++`-built `yaml-cpp` (avoiding Homebrew GCC `libstdc++` ABI mismatches).

## CRITICAL Apple Silicon (`arm64`) Kira Arithmetic Guard
- Unpatched **Kira 3.1** `mod_mul` assumes ≥64-bit `long double`, whereas macOS `arm64` `long double` is 53-bit IEEE double. Unpatched binaries exit `0` while returning **silently corrupted rational coefficients** or false zeros!
- `env_doctor(mode="verify")` automatically runs an 8-identity exact rational probe on `arm64`.
- If `status == "UNSAFE_ARITHMETIC"`:
  1. Do **not** trust local `arm64` Kira outputs.
  2. Rebuild Kira with the upstream MR !61 fix, OR route IBP to `FIRE7`, `Blade` (compiled against `MacOSX-ARM64` WSTP), or a remote Linux `x86_64` SSH/Slurm profile.

## Fermat Architecture Check
- Modern Fermat v7.9b provides native `arm64` (`Ferm7a`) and Intel (`Ferm7i`). Legacy `ferm6` (`x86_64`) requires Rosetta 2. Note that `FIRE7` defaults to open-source FLINT and no longer requires Fermat.
