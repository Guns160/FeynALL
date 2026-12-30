# Task `15_1l_unequal_mass_bubble`: One-Loop Unequal-Mass Bubble ($m_1 = 1, m_2 = 2, p^2 = -1$)

## Objective

Evaluate the one-loop scalar unequal-mass bubble integral $I_2(1,1)$ with $m_1 = 1$, $m_2 = 2$ at Euclidean external momentum squared $p^2 = -1$ ($\mu = 1$) across orders $\epsilon^{-1}, \epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_2(\nu_1, \nu_2) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 - m_1^2 + i0)^{\nu_1} ((k + p)^2 - m_2^2 + i0)^{\nu_2}} = (-1)^{\nu_1+\nu_2} \int \frac{e^{\gamma_E \epsilon}\, d^d k_E}{\pi^{d/2}}\, \frac{1}{(k_E^2 + m_1^2)^{\nu_1} ((k_E + p_E)^2 + m_2^2)^{\nu_2}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = 1$, $m_1 = 1$, $m_2 = 2$, $p^2 = -1$ ($p_E^2 = 1$), $\mu = 1$:
  $$I_2(1,1) = \sum_{k=-1}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i2u_eps_m1`
- `i2u_eps_0`
