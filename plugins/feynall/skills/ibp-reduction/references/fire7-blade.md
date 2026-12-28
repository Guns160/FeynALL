# FIRE6/7 (+ LiteRed) & Blade Reference

## FIRE7 (v7.2.0 + Bundled LiteRed 1.8.3)
- **Open-source default**: FIRE7 defaults to **FLINT** (no proprietary Fermat binary required) and supports `FIRE7p` (prime/finite-field), `FIRE7mp`, and `FIRE7_MPI`.
- **Propagator convention**: Uses Minkowski `q^2 - m^2` directly in `Propagators = {k1^2, (k2-p)^2 - mb^2, k1*n, ...}` (`*` for scalar products). Linear/eikonal propagators (`k1*n`, `v*k - w`) work natively.
- **Cross-OS deployment**:
  - Linux / WSL2 ext4: native C++ build or Apptainer/Docker.
  - macOS (`arm64` / `x86_64`): official Docker image `asmirnov80/fire:7.2.0` is strongly recommended over native Homebrew LLVM builds.
  - Windows native: Mathematica `.start` preparation runs natively, but the C++ reducer MUST run in WSL2 ext4, Docker, or remote Linux.

## Blade (arXiv:2405.14621) + FiniteFlow
- **Strengths**: Block-triangular linear systems powered by FiniteFlow; excels on multi-scale 2–3 loop families, complex masses, and linear propagators, and shares AMFlow's exact `q^2 - m^2` + $\frac{d^d l}{i\pi^{d/2}}$ convention natively!
- **Platform boundary**: Blade loads `fflowmlink` (`libfflow`) in-process via MathLink/WSTP:
  - Linux `x86_64` & macOS (`MacOSX-ARM64` / `MacOSX-x86-64` WSTP): full native support.
  - Windows: cannot load Linux ELF `.so` into Windows `WolframKernel.exe` — run inside WSL2 Linux Wolfram Engine or on a remote Linux SSH/Slurm host.
- **Key API**: `BLFamilyDefine[familyId, loops, propagators, legs, conservation, replacements]` followed by `BLReduce[targets]` with `BLNthreads` set to match the compute profile.
