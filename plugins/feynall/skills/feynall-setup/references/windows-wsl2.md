# Windows 10/11 & WSL2 Runtime Reference

## Wolfram Binary Discovery & 14.1+ Path Split
- Prefer `wolframscript.exe -file <script.wl>` (fallback: `math.exe -noprompt -run 'Get[...]'`).
- **Never** launch `MathKernel.exe` or `WolframKernel.exe` on stdio (Windows GUI subsystem hangs pipes).
- Exit code `69` from `wolframscript.exe -code 1+1` indicates an unactivated Wolfram Engine; skip that binary and prefer a licensed Mathematica/Wolfram install.
- **Wolfram 14.1+ directory rename**: Check both `%APPDATA%\Wolfram\{Applications,Paclets}` and `%APPDATA%\Mathematica\{Applications,Paclets}`. If FeynCalc/FeynRules/SubTropica live only in the legacy `Mathematica` directory under Wolfram 14.1+, notify the user to migrate or append `$Path`.

## Non-ASCII / Chinese Path Safety
- Inside every generated `.wl` script, FeynALL writes `$CharacterEncoding = "UTF-8";` on line 1, normalizes slashes to `/`, and encodes non-ASCII characters via Wolfram `\:xxxx` 4-hex escapes (e.g., `程序` -> `\:7a0b\:5e8f`) so files remain 100% 7-bit ASCII regardless of Windows CP936/GBK locale.
- External C++/Perl binaries (`polymake`, `kira`, `FIRE7`, `fer64`) NEVER run inside non-ASCII directories; FeynALL stages inputs in an ASCII scratch directory (`%LOCALAPPDATA%/feynall/runs/<job_id>/` or WSL2 `~/.feynall/runs/<job_id>/`).

## WSL2 Transparent Bridge (Two ABI Tiers)
1. **Tier W1 — CLI / File-Boundary Bridge** (`polymake`, `kira` + `fer64`, `FIRE7`, standalone AMFlow `desolver`):
   - `env_doctor(mode="verify", install_wsl_shims=true)` writes an ASCII wrapper `%LOCALAPPDATA%\feynall\shims\polymake-wsl.cmd`.
   - Configure SubTropica once inside Windows Mathematica:
     `ConfigureSubTropica[PolymakePath -> "C:/Users/<user>/AppData/Local/feynall/shims/polymake-wsl.cmd"]`
   - **Critical ext4 rule**: Kira (`results/kira.db` SQLite) and FIRE7 databases MUST run in WSL2 native **ext4** (`~/.feynall/runs/<job_id>/`), NEVER under `/mnt/c/` or `/mnt/e/` (9P DrvFS causes 5–20× slowdown and POSIX locking failures).
2. **Tier W2 — In-Process Native Library Boundary** (`HyperFLINT`, `Blade`/`FiniteFlow`, `AMFlow 2.0` WSTP `link`):
   - Windows `WolframKernel.exe` cannot load Linux ELF `.so` libraries. Route Tier W2 jobs to:
     - Linux Wolfram Engine/Mathematica inside WSL2, OR
     - Official `FIRE7` Docker image (`asmirnov80/fire:7.2.0`), OR
     - A configured remote Linux SSH/Slurm compute profile.
