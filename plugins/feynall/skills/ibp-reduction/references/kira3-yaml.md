# Kira 2.x / 3.x YAML Configuration Reference

## Required Files (`04_ibp/config/`)
1. `integralfamilies.yaml`:
   - Standard quadratic propagator: `["k2 - p", "mb^2"]` represents $(k_2 - p)^2 - m_b^2$.
   - General / linear propagator: `["k1*n", 0]` or Reduze bilinear `{ bilinear: [["k1", "n"], 0] }`.
   - Set `top_level_sectors` from the target integral bitmasks (e.g., `[b1110100]` or `[127]`).
2. `kinematics.yaml`:
   - `incoming_momenta`, `outgoing_momenta`, `momentum_conservation`.
   - `kinematic_invariants`: **must** include exact mass dimensions (`[mb, 1]`, `[pn, 2]`, `[s, 2]`, etc. — in FeynHelpers 2.0 `KiraCreateConfigFiles`, verify `KiraMassDimension` vs `KiraMassDimensions`).
   - `scalarproduct_rules`: `[[p, p], "mb^2"]`, `[[n, n], 0]`, `[[p, n], "pn"]`.
   - `symbol_to_replace_by_one`: set one dimensionful scale (e.g. `mb`) to `1` during reduction and restore by dimensional analysis to speed up FireFly reconstruction dramatically.
3. `jobs.yaml`:
   - Set `r` (`r_max` ≥ max sum of positive propagator indices in targets + 1) and `s` (`s_max` ≥ max sum of negative numerator indices + 1).
   - Prefer `run_firefly: true` (finite-field reconstruction over FLINT/FireFly) for multi-scale families; use `run_triangular: true` + `run_back_substitution: true` for single-scale families when Fermat (`fer64`) is configured.

## Common Failure Modes
- **Unpatched Kira 3.1 on macOS `arm64`**: `mod_mul` truncates `long double` to 53 bits and silently returns wrong rational numbers. Always gate on `env_doctor(mode="verify")`!
- **WSL2 `/mnt/*` SQLite errors**: `results/kira.db` fails POSIX locking or slows 10× on 9P DrvFS. Always stage inside WSL2 ext4 (`~/.feynall/runs/`).
- **Incomplete reduction**: Target appears on RHS of output rules → increase `r_max` or `s_max` by 1 and re-run.
- **General/linear propagators**: Kira disables symmetry relations when general propagators appear in numerators; switch to FIRE7 or Blade if symmetry reduction is critical.
