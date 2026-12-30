# Task `45_3l_vacuum_tetra_3mass`: Three-Loop Vacuum Basketball Integral (3 Massive, 1 Massless)

## Objective

Evaluate the three-loop scalar vacuum integral $B_4^{(3)}(1,1,1,1)$ with three propagators of unit mass ($m=1$) and one massless propagator across the Laurent orders $\epsilon^{-3}, \epsilon^{-2}, \epsilon^{-1}, \epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal Feynman $+i0$ prescriptions on all propagators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$B_4^{(3)}(a_1, a_2, a_3, a_4) = \int \left(\prod_{j=1}^3 \frac{e^{\gamma_E \epsilon}\, d^d k_j}{i \pi^{d/2}}\right) \frac{1}{D_1^{a_1} D_2^{a_2} D_3^{a_3} D_4^{a_4}}.$$
- **Propagators** ($m = 1$):
  $$D_1 = k_1^2 - 1 + i0, \quad D_2 = k_2^2 - 1 + i0, \quad D_3 = k_3^2 - 1 + i0, \quad D_4 = (k_1 + k_2 + k_3)^2 + i0.$$
- **Target integral**:
  $$B_4^{(3)}(1,1,1,1) = \sum_{n=-3}^{0} c_n\, \epsilon^n + \mathcal{O}(\epsilon).$$

## Deliverable

Compute all requested observables listed below in the canonical $\overline{\text{MS}}$ loop measure defined above and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `b4_3m_eps_m3`
- `b4_3m_eps_m2`
- `b4_3m_eps_m1`
- `b4_3m_eps_0`
