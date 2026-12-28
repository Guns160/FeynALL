# FeynALL Six-Stage Canonical JSON Contracts

All contracts live in the user workspace and are validated via `spec_validate(schema_type=..., path=...)`.

## Workspace Layout
```text
<workspace>/
├── project.json                        # Stage 0: sole convention authority
├── .feynall.json                       # Optional project-local profile/routing overrides
├── 01_model/model_spec.json            # Stage 1: FeynRules -> FeynArts model
├── 02_diagrams/diagrams_manifest.json  # Stage 2: FeynArts topologies & selected amplitudes
├── 03_amplitude/amplitude_family.json  # Stage 3: FeynCalc algebra + GLI propagator basis
├── 04_ibp/ibp_reduction.json           # Stage 4: Master integrals + reduction rules
├── 05_analytic/master_integrals_analytic.json  # Stage 5a: SubTropica analytic series
├── 05_numeric/master_integrals_numeric.json    # Stage 5b: AMFlow high-precision numeric series
├── 06_report/
│   ├── verification_report.json        # Stage 6: 5-layer audit & digit match
│   ├── result.tex / result.md
│   └── reproduce_in_mathematica.wl     # Standalone Mathematica GUI reproduction script
└── .feynall/jobs.db                    # Persistent local async job ledger
```

## Canonical Default Conventions (`project.json`)
- **Metric**: `(+,-,-,-)`
- **Dimension**: `d = 4 - 2*eps`
- **Propagator sign**: `q^2 - m^2 + I*0`
- **Target $\overline{\text{MS}}$ loop measure**:
  $$\int_L^{\overline{\text{MS}}} \equiv e^{L\gamma_E\epsilon} \prod_{l=1}^L \int \frac{d^d k_l}{i\pi^{d/2}}$$
- **Relation to QFT Feynman-rule measure**:
  $$\prod_{l=1}^L \int \frac{d^d k_l}{(2\pi)^d} = \frac{i^L e^{-L\gamma_E\epsilon}}{(4\pi)^{Ld/2}} \int_L^{\overline{\text{MS}}}$$
  *(Record $i^L$ explicitly — at $L=2$, $i^2 = -1$!)*

## Key Contract Fields Checked by `spec_validate`
- `amplitude_family.json`: verifies $N = L(L+1)/2 + L E$ complete propagator basis, full-rank scalar-product matrix, `propagator_types` (`quadratic` vs `linear`), `feynman_prescriptions` (length `L`), `cut_vector` (length `N`), and `mass_dimensions` (required by Kira).
- `ibp_reduction.json`: verifies `reduction_complete: true`, `unreduced_integrals: []`, and explicit rational `coeff_wl` per master integral.
- `master_integrals_analytic.json` & `master_integrals_numeric.json`: record exact `conventions` applied (`apply_universal_sign`, `amflow_epsorder`, `recursion_mode`, `apply_msbar_factor`) alongside per-order $\epsilon$ coefficients.
