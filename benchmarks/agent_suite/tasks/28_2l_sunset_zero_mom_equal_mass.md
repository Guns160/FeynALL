# Task `28_2l_sunset_zero_mom_equal_mass`: Two-Loop Equal-Mass Zero-Momentum Sunset Integral I(2,1,1) at m = 1 (eps^-2 .. eps^0)

## Objective

Evaluate the two-loop scalar equal-mass zero-momentum sunset integral $I(2,1,1)$ (with one doubled propagator) at $m = 1$ ($\mu = 1$) from order $\epsilon^{-2}$ through $\epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 - m_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I(\nu_1, \nu_2, \nu_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3}},$$
  carrying $(-1)^{\nu_1+\nu_2+\nu_3} = +1$ relative to Euclidean propagators $(q_E^2 + m_j^2)$.
- **Propagators**:
  - $D_1 = k_1^2 - 1 + i0$ (exponent $\nu_1 = 2$)
  - $D_2 = k_2^2 - 1 + i0$ (exponent $\nu_2 = 1$)
  - $D_3 = (k_1 - k_2)^2 - 1 + i0$ (exponent $\nu_3 = 1$)
- **Target expansion**: $I(2,1,1) = \sum_{k=-2}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `v211_eps_m2`
- `v211_eps_m1`
- `v211_eps_0`
