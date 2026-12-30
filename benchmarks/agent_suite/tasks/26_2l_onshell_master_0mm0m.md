# Task `26_2l_onshell_master_0mm0m`: Two-Loop On-Shell Five-Propagator Master Integral M(0,m,m,0,m) at p^2 = m^2 = 1 (eps^-1 .. eps^0)

## Objective

Evaluate the two-loop scalar five-propagator on-shell self-energy master integral $M(0,m,m,0,m)$ with three massive lines ($m = 1$) and two massless lines at $p^2 = m^2 = 1$ ($\mu = 1$) from order $\epsilon^{-1}$ through $\epsilon^0$.

## Exact Integral Definition & Conventions

- **Dimension & metric**: $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$, causal $+i0$ prescription on every denominator $D_j = q_j^2 - m_j^2 + i0$.
- **Canonical $\overline{\text{MS}}$ loop measure**:
  $$M(\nu_1, \nu_2, \nu_3, \nu_4, \nu_5) = \int \frac{e^{\gamma_E \epsilon}\, d^d k}{i \pi^{d/2}} \frac{e^{\gamma_E \epsilon}\, d^d l}{i \pi^{d/2}}\, \frac{1}{D_1^{\nu_1} D_2^{\nu_2} D_3^{\nu_3} D_4^{\nu_4} D_5^{\nu_5}},$$
  carrying $(-1)^{\sum \nu_j} = -1$ relative to Euclidean propagators $(q_E^2 + m_j^2 - i0)$.
- **Propagators**:
  - $D_1 = k^2 + i0$
  - $D_2 = (k + p)^2 - 1 + i0$
  - $D_3 = l^2 - 1 + i0$
  - $D_4 = (l - p)^2 + i0$
  - $D_5 = (k - l)^2 - 1 + i0$
- **External kinematics**: $p^2 = 1$ (on-shell).
- **Target expansion**: $M(0,m,m,0,m) = \sum_{k=-1}^{0} c_k\, \epsilon^k + \mathcal{O}(\epsilon^1)$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `m0mm0m_eps_m1`
- `m0mm0m_eps_0`
