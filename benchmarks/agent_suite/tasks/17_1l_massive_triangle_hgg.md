# Task `17_1l_massive_triangle_hgg`: One-Loop Equal-Mass Triangle ($m = 1, p_1^2 = p_2^2 = 0, p_3^2 = -1$)

## Objective

Evaluate the UV- and IR-finite one-loop scalar equal-mass triangle integral $I_3(1,1,1)$ with $m_1 = m_2 = m_3 = m = 1$, $p_1^2 = p_2^2 = 0$, and $p_3^2 = (p_1 + p_2)^2 = -1$ ($\mu = 1$) at orders $\epsilon^0$ and $\epsilon^1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_3(\nu_1, \nu_2, \nu_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 - m^2 + i0)^{\nu_1} ((k + p_1)^2 - m^2 + i0)^{\nu_2} ((k - p_2)^2 - m^2 + i0)^{\nu_3}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$ under Wick rotation.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = \nu_3 = 1$, $m = 1$, $p_1^2 = p_2^2 = 0$, $p_3^2 = (p_1 + p_2)^2 = -1$, $\mu = 1$:
  $$I_3(1,1,1) = c_0 + c_1\, \epsilon + \mathcal{O}(\epsilon^2).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i3m_eps_0`
- `i3m_eps_1`
