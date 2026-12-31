# FeynALL Six-Stage Canonical JSON Contracts

All contracts live in the user workspace and are validated via `spec_validate(schema_type=..., path=...)`.

## Workspace Layout
```text
<workspace>/
├── project.json                        # Stage 0: sole convention authority
├── process_pipeline.json               # Optional declarative ProcessPipelineSpec (Stage 1-6)
├── .feynall.json                       # Optional project-local profile/routing overrides
├── 01_model/model_spec.json            # Stage 1: FeynRules -> FeynArts model
├── 02_diagrams/diagrams_manifest.json  # Stage 2: FeynArts topologies & selected amplitudes
├── 03_amplitude/amplitude_family.json  # Stage 3: FeynCalc algebra + auto-derived GLI families & ISPs
├── 04_ibp/ibp_reduction.json           # Stage 4: Master integrals + reduction rules
├── 05_analytic/master_integrals_analytic.json  # Stage 5a: SubTropica analytic series
├── 05_numeric/master_integrals_numeric.json    # Stage 5b: AMFlow high-precision numeric series (+ kin_point)
├── 05_numeric/pysecdec_aux/master_integrals_pysecdec.json  # Optional: pySecDec check of AMFlow-only masters
├── 06_report/
│   ├── verification_report.json        # Stage 6: 5-layer audit & digit match
│   ├── process_result.json             # Stage 6: universal ProcessResultSpec summary
│   ├── pysecdec_aux_report.json        # Optional: auxiliary AMFlow-vs-pySecDec verdicts (never PASS by itself)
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
- `process_pipeline.json` (`schema_type="process_pipeline"`): declarative end-to-end Stage 1–6 specification (`process_id`, `model_name`, `loop_orders`, `process: {incoming, outgoing}`, `stage3` projection/kinematics/auto-ISP flags, `masters_policy` IBP/precision/dual-backend rules, and optional `assembly` checks) — zero hardcoded propagators or per-process WL required.
- `amplitude_family.json`: verifies $N = L(L+1)/2 + L E_{\text{indep}}$ complete propagator basis, full-rank scalar-product matrix, `propagator_types` (`quadratic` vs `linear`), `feynman_prescriptions` (length `L`), `cut_vector` (length `N`), and `mass_dimensions` (required by Kira). When generated via `generate_script(stage="feyncalc_auto", ...)`, also records `auto_discovered: true`, `isp_completions`, `topology_mappings` (Pak deduplication), and exact `gli_round_trip: true`.
- `ibp_reduction.json`: verifies `reduction_complete: true`, `unreduced_integrals: []`, and explicit rational `coeff_wl` per master integral.
- `master_integrals_analytic.json` & `master_integrals_numeric.json`: record exact `conventions` applied (`apply_universal_sign`, `amflow_epsorder`, `recursion_mode`, `apply_msbar_factor`) alongside per-order $\epsilon$ coefficients under top-level `"integrals": [{"id": "M1", ...}]`.
- `process_result.json` (`schema_type="process_result"`): records `process_id`, `pipeline_mode`, `families_discovered`, `master_integrals_verified` (SubTropica + AMFlow provenance & digit matches), `assembled_observables`, `checks`, and `jobs`.

## Minimal Copy-Paste Examples (Validated by `spec_validate`)

### `03_amplitude/amplitude_family.json`
```json
{
  "schema_version": "1.0",
  "diagram_label": "D1",
  "stripped_prefactor_wl": "1",
  "families": [
    {
      "family_id": "fam1",
      "loops": ["k1", "k2"],
      "external_momenta": ["p", "n"],
      "kinematics_wl": ["p^2 -> mQ^2", "n^2 -> 0", "p*n -> pn"],
      "mass_dimensions": {"mQ": 1, "pn": 2},
      "propagators_wl": ["k1^2", "k2^2", "(k1+k2)^2", "(k2-p)^2 - mQ^2", "(k1+p)^2 - mQ^2", "k1*n", "k2*n"],
      "propagator_types": ["quadratic", "quadratic", "quadratic", "quadratic", "quadratic", "linear", "linear"],
      "feynman_prescriptions": [1, 1],
      "cut_vector": [0, 0, 0, 0, 0, 0, 0],
      "amplitude_terms": [{"indices": [1, 0, 1, 1, 0, 0, 0], "coeff_wl": "1"}]
    }
  ]
}
```

### `05_analytic/master_integrals_analytic.json` & `05_numeric/master_integrals_numeric.json`
```json
// Analytic (accepts Python ** or Wolfram ^ / Pi / Zeta[n] / Log[x])
{
  "schema_version": "1.0",
  "family_id": "fam1",
  "integrals": [
    {
      "id": "M1",
      "indices": [1, 0, 1, 1, 0, 0, 0],
      "eps_coefficients_symbolic": {"-2": "1/2", "-1": "5/4", "0": "11/8 + 5*Pi^2/12"}
    }
  ]
}

// Numeric (AMFlow output; pass measure_ratio="exp(2*EulerGamma*eps)" if raw bare)
{
  "schema_version": "1.0",
  "family_id": "fam1",
  "kin_point": {"mQ": 1, "pn": 1},
  "integrals": [
    {
      "id": "M1",
      "indices": [1, 0, 1, 1, 0, 0, 0],
      "eps_coefficients": {
        "-2": {"re": "0.5", "im": "0"},
        "-1": {"re": "1.25", "im": "0"},
        "0": {"re": "5.48733516712056609493545340858", "im": "0"}
      }
    }
  ]
}
```

### `05_numeric/pysecdec_aux/master_integrals_pysecdec.json` (optional, AMFlow-only masters)
```json
{
  "schema_version": "1.0",
  "stage": "pysecdec_aux",
  "role": "auxiliary_crosscheck",
  "family_id": "fam1",
  "kin_point": {"s": "4"},
  "contour_deformation": true,
  "msbar_factor_applied": true,
  "amflow_numeric_sha256": "<sha256 of the AMFlow file the run was planned against>",
  "integrals": [
    {
      "id": "M3", "indices": [1, 1, 1], "reason": "elliptic", "status": "ok",
      "eps_coefficients": {"0": {"re": "0.61", "im": "3.14", "re_err": "1e-6", "im_err": "1e-6"}}
    }
  ]
}
```
