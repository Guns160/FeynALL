# Optional pySecDec Auxiliary Cross-Check (AMFlow-only masters)

pySecDec (sector decomposition + QMC, `arXiv:1703.09692`, `arXiv:2108.10807`, `arXiv:2305.19768`) is **not** part of the
main FeynALL pipeline. It runs for one job only: an independent, low-precision sanity check of master integrals for
which **AMFlow is the only evaluation** (no trustworthy SubTropica result exists). Everything else is disabled by construction.

## When it is enabled
`generate_script(stage="pysecdec_aux", options={"amflow_only": {...}})` selects a master only if **all** hold:
1. It is declared in `amflow_only` as `{integral_id: reason}` with a reason from
   `nolr` | `elliptic` | `physicalpoint` | `subtropica_failed` | `early_route_to_amflow`.
2. `05_numeric/master_integrals_numeric.json` (AMFlow) has `eps_coefficients` and integer `indices` for it.
3. No analytic result for the same family + indices exists in `05_analytic/master_integrals_analytic.json` —
   except for `physicalpoint` (the analytic result is not valid at this physical point).
4. The family has only quadratic propagators, `+i0` prescriptions on every loop, and no cuts.
   Linear/eikonal (HQET) propagators are refused: pySecDec returned NaN error estimates for them in testing.

If nothing qualifies, the tool returns `applicable: false` and **writes no file**.

## Workflow
1. Install once (Linux / macOS / WSL2): `bash scripts/setup_deps.sh --with-pysecdec` → `~/.feynall/venvs/pysecdec`
   (override with `FEYNALL_PYSECDEC_PYTHON` or profile `tools.pysecdec_python`). Needs GNU make ≥ 4 and a C++ compiler.
   `env_doctor` reports it as optional `tools.pysecdec`.
2. `generate_script(stage="pysecdec_aux", workspace_dir=..., spec_path=..., options={"amflow_only": {"M3": "elliptic"}})`.
   The kinematic point defaults to the AMFlow file's `kin_point` (pass `numeric_point` only if it is missing; a mismatch is an error).
   Optional: `epsrel` (1e-4), `timeout_sec` (1800), `threads` (4), `contour_deformation` (`"auto"` = on outside the Euclidean region).
3. `submit_job(stage="pysecdec_aux", entry_script_or_config=...)` — runners use the pySecDec interpreter, not the MCP venv.
   Output: `05_numeric/pysecdec_aux/master_integrals_pysecdec.json`. The script refuses to run if the AMFlow file changed since generation.
4. `compare_pysecdec_aux(workspace_dir=...)` → `06_report/pysecdec_aux_report.json`.
   The optional `sigma_tolerance` defaults to 5. The MCP tool and both Python comparison functions accept finite numbers from 1 through 10.

## Conventions
Identical to FeynALL canonical / AMFlow: propagators `q^2 - m^2 + i0`, measure `d^d k / (i π^{d/2})` per loop, times
`exp(L γ_E ε)` exactly when the AMFlow file has `msbar_factor_applied: true` (passed as pySecDec `additional_prefactor`).
Verified on the massless bubble (Euclidean and `p² = 4` with `iπ`).

## Verdicts (per ε order, using pySecDec's own error estimate σ)
| Verdict | Rule |
|---|---|
| `consistent` | Component-wise `|Re_AMFlow − Re_pySecDec| ≤ 5σ_Re` and `|Im_AMFlow − Im_pySecDec| ≤ 5σ_Im` (+ tiny numeric floor) |
| `inconclusive` | agrees, but σ > 10 % of the order's magnitude (or of the master scale on a vanishing order) |
| `inconsistent` | disagreement beyond tolerance → **blocks PASS** in `export_report` |
| `failed` | pySecDec failed / NaN or non-finite estimate |
| `stale` | missing or mismatched input provenance, incompatible comparison version or invalid stored tolerance → **blocks PASS** |

The comparison stops at the lower of the two highest returned orders. Within that range, an order present in only one result is compared against zero in the other. This catches extra poles on either side.

Re-run `compare_pysecdec_aux` for old reports without a current `provenance.comparison_version`, even if both input hashes still match. If the pySecDec result lacks `amflow_numeric_sha256` or the AMFlow input changed, regenerate the pySecDec result first.

On macOS, Homebrew `gmake` (GNU Make ≥ 4) is auto-detected. The auxiliary check can catch AMFlow setup or convention mistakes but never certifies digits or upgrades the status to PASS.
`export_report` adds a Markdown section and returns `auxiliary_status`.

## Licensing
pySecDec is GPL-3.0 and is installed as an external optional tool; FeynALL does not vendor or link it.
