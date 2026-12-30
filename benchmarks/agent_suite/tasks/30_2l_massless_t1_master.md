# Task `30_2l_massless_t1_master`: Two-Loop Massless Kite Master Integral T1(1,1,1,1,1) at p^2 = -1 (eps^0 .. eps^2)

## Objective

Evaluate the two-loop scalar massless five-propagator kite integral $T_1(1,1,1,1,1)$ at the Euclidean kinematic point $p^2 = -1$ ($\mu = 1$) from order $\epsilon^0$ through $\epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$T_1(\nu_1, \nu_2, \nu_3, \nu_4, \nu_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d l}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3} D_4^{\nu_4} D_5^{\nu_5}},$$
  carrying $(-1)^{\sum \nu_j} = -1$ relative to Euclidean propagators $q_E^2$.
- **Propagators**:
  - $D_1 = k^2 + i0$
  - $D_2 = l^2 + i0$
  - $D_3 = (k - p)^2 + i0$
  - $D_4 = (l - p)^2 + i0$
  - $D_5 = (k - l)^2 + i0$
- **External kinematics**: $p^2 = -1$.
- **Target expansion**: $T_1(1,1,1,1,1) = \sum_{k=0}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `t1_eps_0`
- `t1_eps_1`
- `t1_eps_2`
