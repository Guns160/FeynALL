# Automatic Backend Routing & Escalation Matrix

## IBP Backend Selection (Stage 4)
| Condition | Preferred Backend | Fallback |
|---|---|---|
| Standard 1–3 loop quadratic families on Linux / WSL2 / patched macOS | **Kira 3 (FireFly)** | FIRE7 (+LiteRed) or Blade |
| Families with linear/eikonal propagators in numerators or custom cuts | **FIRE7** or **Blade** (Kira disables symmetry on general propagators in numerators) | Kira 3 without symmetry |
| macOS Apple Silicon (`arm64`) with unpatched Kira (`UNSAFE_ARITHMETIC`) | **FIRE7 (Docker)** or **Blade** or **remote Linux SSH/Slurm** | Block local Kira! |
| Tightly coupled multi-scale 2–3 loop with many parameters | **Blade** (block-triangular FiniteFlow) or **Kira 3** on Slurm | FIRE7 MPI |

## Master Integral Evaluation Routing (Stage 5)
| Integral Class | Analytic Engine (5a) | Numeric Cross-Check (5b) |
|---|---|---|
| Linearly reducible (standard or linear/eikonal propagators) | **SubTropica** (`HyperFLINT` on macOS/Linux, `HyperIntica` + WSL2 `polymake` on Windows) | **AMFlow 2.0** (`"RecursionMode" -> "AMF"` on physical/linear; `"FT"` only on Euclidean!) |
| Square-root alphabet in SubTropica | Escalate SubTropica: `"MethodPolysAndPairs" -> "Standard"` → `"Rationalize" -> True` → explicit `"Gauge"` | **AMFlow 2.0** (primary numeric truth) |
| Elliptic / `NOLR` / Glauber non-sign-coherent $F$ | Report `NOLR` cleanly — do **not** force corrupted analytic branches | **AMFlow 2.0** (`"RecursionMode" -> "AMF"`); optional low-precision pySecDec auxiliary check (`pysecdec_aux`) |
| Any master where AMFlow is the **only** evaluation (`nolr`, `elliptic`, `physicalpoint`, `subtropica_failed`, `early_route_to_amflow`) | — | Optional: `generate_script(stage="pysecdec_aux", options={"amflow_only": {...}})` → `compare_pysecdec_aux`. Disabled for every other master; quadratic propagators only (see `amflow-numeric/references/pysecdec-aux.md`) |
| Multi-scale heavy 2-loop (>5 min ODE) | SubTropica if linearly reducible | Route **AMFlow 2.0** C++ `diffeq_solver` to `lab-slurm` or `lab-ssh` profile |

## Compute Target Routing by OS
- **Windows laptop + Linux cluster**: Stages 1–3 & SubTropica (`polymake-wsl.cmd`) on `local`; heavy IBP & AMFlow on `lab-slurm` (or `wsl2-ubuntu` ext4 for medium jobs).
- **macOS Apple Silicon**: Stages 1–3 & SubTropica (`HyperFLINT` native!) on `local`; heavy IBP/AMFlow on `lab-slurm` or verified local/Docker backends.
- **Linux workstation / cluster**: Run all stages natively (`local` or `slurm`).
