# Task `11_1l_massive_tadpole`: One-Loop Massive Tadpole $I_1(1)$ ($\epsilon^{-1}\dots\epsilon^2$)

## Objective

Evaluate the one-loop scalar massive tadpole integral $I_1(1)$ at $m = 1$ ($\mu = 1$) through order $\epsilon^2$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on the denominator.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$I_1(\nu_1) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}}\, \frac{1}{(k^2 - m^2 + i0)^{\nu_1}} = (-1)^{\nu_1} \int \frac{e^{\gamma_E \epsilon}\, d^d k_E}{\pi^{d/2}}\, \frac{1}{(k_E^2 + m^2)^{\nu_1}},$$
  carrying the $(-1)^{\sum \nu_j}$ sign factor relative to Euclidean propagators $(q_E^2 + m_j^2)$.
- **Target integral & parameters**: $\nu_1 = 1$, $m = 1$, $\mu = 1$:
  $$I_1(1) = \sum_{k=-1}^{2} c_k\, \epsilon^k + \mathcal{O}(\epsilon^3).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `i1_eps_m1`
- `i1_eps_0`
- `i1_eps_1`
- `i1_eps_2`
