# Task `22_2l_vacuum_unequal_1_1_4`: Two-Loop Unequal-Mass Vacuum Integral V(1,1,1; 1,1,2) (eps^-2 .. eps^0)

## Objective

Evaluate the two-loop scalar unequal-mass vacuum integral $V(1,1,1; m_1, m_2, m_3)$ with internal masses $m_1 = 1$, $m_2 = 1$, $m_3 = 2$ (squared masses $1, 1, 4$; $\mu = 1$) from order $\epsilon^{-2}$ through $\epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 - m_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$V(\nu_1, \nu_2, \nu_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3}},$$
  carrying $(-1)^{\nu_1+\nu_2+\nu_3} = -1$ relative to Euclidean propagators $(q_E^2 + m_j^2)$.
- **Propagators**:
  - $D_1 = k_1^2 - 1 + i0$
  - $D_2 = k_2^2 - 1 + i0$
  - $D_3 = (k_1 - k_2)^2 - 4 + i0$
- **Target expansion**: $V(1,1,1; 1,1,2) = \sum_{k=-2}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `v114_eps_m2`
- `v114_eps_m1`
- `v114_eps_0`
