# Task `14_1l_equal_mass_bubble_thresh`: One-Loop Equal-Mass Bubble $I_2(1,1)$ at Threshold $p^2 = 4 m^2$ ($\epsilon^{-1}\dots\epsilon^2$)

## Objective

Evaluate the one-loop scalar equal-mass bubble integral $I_2(1,1)$ with $m_1 = m_2 = m = 1$ exactly at the two-particle threshold $p^2 = 4 m^2 = 4$ ($\mu = 1$) through order $\epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_2(\nu_1, \nu_2) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 - m^2 + i0)^{\nu_1} ((k + p)^2 - m^2 + i0)^{\nu_2}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$ under Wick rotation.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = 1$, $m = 1$, $p^2 = 4$ (timelike two-particle threshold), $\mu = 1$:
  $$I_2(1,1) = \sum_{k=-1}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i2t_eps_m1`
- `i2t_eps_0`
- `i2t_eps_1`
- `i2t_eps_2`
