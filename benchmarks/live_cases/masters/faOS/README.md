# `faOS` Dual-Backend 20-Digit Verification Report (Issue #5)

Archived live verification of the two-loop on-shell master family `faOS` (`p^2 = 1`, propagators `[k^2, l^2, (k+p)^2-1, (l+p)^2-1, (k+l+p)^2-1]`, targets `M1 = [1, 1, 0, 0, 1]` and `M2 = [0, 0, 1, 1, 1]`, orders `eps^-2 .. eps^2`, common MSbar measure `exp(2*EulerGamma*eps)/(I*Pi^(d/2))^2`, `D0 = 4`).

## Environment & Provenance

- **Branch**: `fix/v0.3-live-validation`
- **OS / Platform**: `Linux 6.18.65 x86_64` (`Linux-x86-64`, Ubuntu 24.04)
- **Wolfram Engine**: `14.3.0 for Linux x86 (64-bit) (July 31, 2025)` (`$MaxLicenseProcesses = 2`, `$MaxLicenseSubprocesses = 8`, `$ProcessorCount = 4`)
- **SubTropica bundle**: `plugins/feynall/engines/subtropica` (`1.2.16`, `patch_version = 3`, `HyperIntica`, `normalization_wl = "Automatic"`, `apply_universal_sign = true`)
- **AMFlow + Blade**: `plugins/feynall/engines/amflow` (`AMFlow 2.0`, `RecursionMode = "AMF"`, `DESolver = "MMA"`, `IBPReducer = "Blade"`, native Linux FiniteFlow + Blade, `precision_digits = 25`, `amflow_epsorder_used = 8`, `threads = 1`)
- **Jobs**:
  - `subtropica_20261229_173412_960283`: `SUCCEEDED`, `72.11s` wall (`51.98s` Wolfram `timing_sec`), `checksums_ok = true`
  - `amflow_20261229_173524_e55cae`: `SUCCEEDED`, `1097.63s` wall (`1091.55s` Wolfram `timing_sec`, exceeded `run.py`'s hardcoded `600s` cap under `LaunchKernels[1]` subkernel isolation on Free Wolfram Engine 14.3), `checksums_ok = true`
- **Note**: `06_report/verification_report.json` has `provenance.{analytic,numeric}_source` sanitized to relative `masters/faOS/...` paths (no host paths); all file SHA-256 digests in `evidence.json`, `verification_report.json`, and `SHA256SUMS.txt` match verbatim.

## Order-by-Order Comparison (`target_digits = 20`, `evaluated_dps = 50`)

- **Overall**: `passed = true`, `min_matching_digits = 26.29`

### `M1 = [1, 1, 0, 0, 1]` (`min_matching_digits = 26.36`, `max_rel_err = 4.40739e-27`)

| Order | SubTropica Symbolic | Analytic (`re`) | AMFlow + Blade (`re`) | Rel Err | Matching Digits | Pass |
|---:|---|---:|---:|---:|---:|:---:|
| `eps^-2` | `1/2` | `0.5` | `0.5` | `0.0` | `50.0` | PASS |
| `eps^-1` | `5/4` | `1.25` | `1.25` | `0.0` | `50.0` | PASS |
| `eps^0` | `11/8 + (5*Pi^2)/12` | `5.487335167120566091181037916615063` | `5.4873351671205660911810379` | `3.02789e-27` | `26.52` | PASS |
| `eps^1` | `(-165 + 50*Pi^2 + 176*Zeta[3])/48` | `11.250879896053260941084968050412974` | `11.2508798960532609410849681` | `4.40739e-27` | `26.36` | PASS |
| `eps^2` | `(-14235 + 550*Pi^2 + 202*Pi^4 + 4400*Zeta[3])/480` | `33.664519132020530037247427424376449` | `33.6645191320205300372474274` | `7.24099e-28` | `27.14` | PASS |

### `M2 = [0, 0, 1, 1, 1]` (`min_matching_digits = 26.29`, `max_rel_err = 5.07692e-27`)

| Order | SubTropica Symbolic | Analytic (`re`) | AMFlow + Blade (`re`) | Rel Err | Matching Digits | Pass |
|---:|---|---:|---:|---:|---:|:---:|
| `eps^-2` | `3/2` | `1.5` | `1.5` | `0.0` | `50.0` | PASS |
| `eps^-1` | `17/4` | `4.25` | `4.25` | `0.0` | `50.0` | PASS |
| `eps^0` | `(59 + 2*Pi^2)/8` | `9.8424011002723396547086227499690378` | `9.8424011002723396547086227` | `5.07692e-27` | `26.29` | PASS |
| `eps^1` | `65/16 + (49*Pi^2)/24 - Zeta[3]` | `23.010885415731179561387347629902359` | `23.0108854157311795613873476` | `1.29949e-27` | `26.89` | PASS |
| `eps^2` | `-1117/32 + (7*Pi^4)/240 + Pi^2*(475/48 - 8*Log[2]) + (151*Zeta[3])/6` | `41.125866392931372908726070722767034` | `41.1258663929313729087260707` | `5.53594e-28` | `27.26` | PASS |

All imaginary components are exactly `0` on both backends.

## Re-verify Archived Report

```bash
python3 -c 'import sys; from pathlib import Path; sys.path.insert(0, "benchmarks/live_cases"); import verify; print(verify.verify_masters(Path("benchmarks/live_cases"), "faOS")["min_digits"])'
```

See `SHA256SUMS.txt` for all archived file digests.
