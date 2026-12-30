# Task `25_2l_onshell_master_f11111`: Two-Loop On-Shell Five-Propagator Integral F(1,1,1,1,1) at p^2 = m^2 = 1 (eps^-1 .. eps^1)

## Objective

Evaluate the two-loop scalar five-propagator on-shell self-energy integral $F(1,1,1,1,1)$ with two massive lines ($m = 1$) and three massless lines at $p^2 = m^2 = 1$ ($\mu = 1$) from order $\epsilon^{-1}$ through $\epsilon^1$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 - m_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$F(\nu_1, \nu_2, \nu_3, \nu_4, \nu_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d l}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3} D_4^{\nu_4} D_5^{\nu_5}},$$
  carrying $(-1)^{\sum \nu_j} = -1$ relative to Euclidean propagators $(q_E^2 + m_j^2 - i0)$.
- **Propagators**:
  - $D_1 = k^2 - 1 + i0$
  - $D_2 = l^2 - 1 + i0$
  - $D_3 = (k - p)^2 + i0$
  - $D_4 = (l - p)^2 + i0$
  - $D_5 = (k - l)^2 + i0$
- **External kinematics**: $p^2 = 1$ (on-shell).
- **Target expansion**: $F(1,1,1,1,1) = \sum_{k=-1}^{1} c_k\, \epsilon^k + \mathcal{O}(\epsilon^2)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `f11111_eps_m1`
- `f11111_eps_0`
- `f11111_eps_1`
