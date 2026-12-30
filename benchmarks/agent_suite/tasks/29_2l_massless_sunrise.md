# Task `29_2l_massless_sunrise`: Two-Loop Massless Sunrise Integral S(1,1,1; 0,0,0) at p^2 = -1 (eps^-1 .. eps^2)

## Objective

Evaluate the two-loop scalar massless sunrise integral $S(1,1,1; 0,0,0)$ at the Euclidean kinematic point $p^2 = -1$ ($\mu = 1$) from order $\epsilon^{-1}$ through $\epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$S(\nu_1, \nu_2, \nu_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k_1}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d k_2}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3}},$$
  carrying $(-1)^{\nu_1+\nu_2+\nu_3} = -1$ relative to Euclidean propagators $q_E^2$.
- **Propagators**:
  - $D_1 = k_1^2 + i0$
  - $D_2 = k_2^2 + i0$
  - $D_3 = (k_1 + k_2 - p)^2 + i0$
- **External kinematics**: $p^2 = -1$.
- **Target expansion**: $S(1,1,1; 0,0,0) = \sum_{k=-1}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `s000_eps_m1`
- `s000_eps_0`
- `s000_eps_1`
- `s000_eps_2`
