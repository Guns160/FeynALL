# macOS (Apple Silicon arm64 & Intel x86_64) Runtime Reference

## Wolfram & Homebrew Discovery
- Check `/Applications/Wolfram.app/Contents/MacOS/wolframscript` (14.1–15+) before `/Applications/Mathematica.app/Contents/MacOS/wolframscript` (≤14.0), and check `~/Library/Wolfram` vs `~/Library/Mathematica` for installed packages.
- Desktop apps (Claude Desktop, Cowork, ChatGPT/Codex Desktop) spawn stdio servers with minimal `/usr/bin:/bin` `PATH`. FeynALL automatically prepends `/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin` on `arm64` and `/usr/local/bin` on `x86_64`.

## SubTropica + `HyperFLINT` on macOS
- Install `polymake` via Homebrew (`brew install polymake` -> `/opt/homebrew/bin/polymake` on Apple Silicon).
- `HyperFLINT` ships native `arm64` and `x86_64` static builds (3–10× speedup over `HyperIntica`). Verify with `SubTropica`$HyperFLINTAvailable`.
- If macOS Gatekeeper quarantines downloaded `HyperFLINT` dylibs, clear the extended attribute:
  ```bash
  xattr -dr com.apple.quarantine ~/Library/Wolfram/Paclets/Repository/HyperFLINT*
  ```

## CRITICAL Apple Silicon (`arm64`) Kira Arithmetic Guard
- Unpatched **Kira 3.1** `mod_mul` assumes ≥64-bit `long double`, whereas macOS `arm64` `long double` is 53-bit IEEE double. Unpatched binaries exit `0` while returning **silently corrupted rational coefficients** or false zeros!
- `env_doctor(mode="verify")` automatically runs an 8-identity exact rational probe on `arm64`.
- If `status == "UNSAFE_ARITHMETIC"`:
  1. Do **not** trust local `arm64` Kira outputs.
  2. Rebuild Kira with the upstream MR !61 fix, OR route IBP to `FIRE7` (Docker `asmirnov80/fire:7.2.0`), `Blade` (compiled against `MacOSX-ARM64` WSTP), or a remote Linux `x86_64` SSH/Slurm profile.

## Fermat Architecture Check
- Modern Fermat v7.9b provides native `arm64` (`Ferm7a`) and Intel (`Ferm7i`). Legacy `ferm6` (`x86_64`) requires Rosetta 2. Note that `FIRE7` defaults to open-source FLINT and no longer requires Fermat.
