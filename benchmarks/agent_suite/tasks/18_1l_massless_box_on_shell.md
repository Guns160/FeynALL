# Task `18_1l_massless_box_on_shell`: One-Loop Massless On-Shell Box ($s = -1, t = -2$)

## Objective

Evaluate the one-loop scalar massless four-point box integral $I_4(1,1,1,1)$ with all four external legs on-shell ($p_1^2 = p_2^2 = p_3^2 = p_4^2 = 0$, $p_1 + p_2 + p_3 + p_4 = 0$) at Euclidean Mandelstam invariants $s = (p_1 + p_2)^2 = -1$ and $t = (p_2 + p_3)^2 = -2$ ($\mu = 1$) across orders $\epsilon^{-2}, \epsilon^{-1}, \epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescriptions on all denominators.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_4(\nu_1,\nu_2,\nu_3,\nu_4) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2+i0)^{\nu_1}((k+p_1)^2+i0)^{\nu_2}((k+p_1+p_2)^2+i0)^{\nu_3}((k+p_1+p_2+p_3)^2+i0)^{\nu_4}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$ under Wick rotation.
- **Target integral & kinematics**: $\nu_1 = \nu_2 = \nu_3 = \nu_4 = 1$, $p_i^2 = 0$, $s = -1$, $t = -2$, $\mu = 1$:
  $$I_4(1,1,1,1) = \sum_{k=-2}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i4_eps_m2`
- `i4_eps_m1`
- `i4_eps_0`
