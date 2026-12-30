# Task `16_1l_massless_triangle_1offshell`: One-Loop Massless Triangle ($p_1^2 = p_2^2 = 0, p_3^2 = -1$)

## Objective

Evaluate the one-loop scalar massless one-off-shell triangle integral $I_3(1,1,1)$ with $p_1^2 = p_2^2 = 0$ and $p_3^2 = (p_1 + p_2)^2 = -1$ ($\mu = 1$) across orders $\epsilon^{-2}\dots\epsilon^1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_3(\nu_1, \nu_2, \nu_3) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 + i0)^{\nu_1} ((k + p_1)^2 + i0)^{\nu_2} ((k - p_2)^2 + i0)^{\nu_3}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$ under Wick rotation.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = \nu_3 = 1$, $p_1^2 = p_2^2 = 0$, $p_3^2 = (p_1 + p_2)^2 = -1$, $\mu = 1$:
  $$I_3(1,1,1) = \sum_{k=-2}^{1} c_k\, \epsilon^k + \mathcal{O}(\epsilon^2).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i3_eps_m2`
- `i3_eps_m1`
- `i3_eps_0`
- `i3_eps_1`
