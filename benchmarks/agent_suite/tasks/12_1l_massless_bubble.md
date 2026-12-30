# Task `12_1l_massless_bubble`: One-Loop Massless Bubble $I_2(1,1)$ at $p^2 = -1$ ($\epsilon^{-1}\dots\epsilon^2$)

## Objective

Evaluate the one-loop scalar massless bubble integral $I_2(1,1)$ at Euclidean external momentum squared $p^2 = -1$ ($\mu = 1$) through order $\epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_2(\nu_1, \nu_2) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 + i0)^{\nu_1} ((k + p)^2 + i0)^{\nu_2}} = (-1)^{\nu_1+\nu_2} \int \frac{e^{\gamma_E \epsilon}\, d^d k_E}{\pi^{d/2}}\, \frac{1}{(k_E^2)^{\nu_1} ((k_E + p_E)^2)^{\nu_2}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = 1$, $p^2 = -1$ ($p_E^2 = 1$), $\mu = 1$:
  $$I_2(1,1) = \sum_{k=-1}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i2_eps_m1`
- `i2_eps_0`
- `i2_eps_1`
- `i2_eps_2`
