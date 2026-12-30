# Task `03_heavy_quark_mass_os_msbar`: QCD Heavy-Quark On-Shell to $\overline{\text{MS}}$ Mass Relation (1-Loop and 2-Loop)

## Objective

Compute from first principles the 1-loop and 2-loop relation between the heavy-quark on-shell (pole) mass $M$ and the $\overline{\text{MS}}$ running mass $\bar{m}(\mu)$ in $SU(N_c)$ QCD with $n_h = 1$ heavy quark flavor and $n_l$ massless quark flavors, using the accompanying model file [`models/qcd_heavy_quark.fr`](models/qcd_heavy_quark.fr).

## Exact Definitions & Conventions

- **Process**: 1PI heavy-quark self-energy $Q(p) \to Q(p)$ evaluated on the mass shell $p^2 = M^2$ in dimensional regularization $d = 4 - 2\epsilon$, Minkowski metric $(+,-,-,-)$.
- **Coupling convention**: $a_s(\mu) \equiv \alpha_s^{(n_l + n_h)}(\mu) / \pi$ in the full $(n_l + 1)$-flavor $\overline{\text{MS}}$ scheme with both $n_l$ massless and $n_h = 1$ heavy quark flavors active in the running coupling.
- **Primary mass ratio** at renormalization scale $\mu = \bar{m}(\bar{m})$:
  $$\frac{M}{\bar{m}(\bar{m})} = 1 + c_1\, a_s(\bar{m}) + c_2\, a_s(\bar{m})^2 + \mathcal{O}(a_s^3),$$
  with exact color-structure decomposition:
  $$c_1 = C_F\, c_{1, C_F}, \qquad c_2 = C_F^2\, c_{2, C_F^2} + C_F C_A\, c_{2, C_F C_A} + C_F T_F n_l\, c_{2, C_F T_F n_l} + C_F T_F n_h\, c_{2, C_F T_F n_h}.$$
- **Inverse mass ratio** at scale $\mu = M$ ($L = \ln(\mu^2/M^2) = 0$):
  $$\frac{\bar{m}(\mu)}{M} = z_m(\mu) = 1 + z_1(L)\, a_s(\mu) + z_2(L)\, a_s(\mu)^2 + \mathcal{O}(a_s^3).$$
- **Color factors for $SU(3)$**: $N_c = 3$, $C_F = 4/3$, $C_A = 3$, $T_F = 1/2$, $n_h = 1$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `c1_CF`
- `c1_su3`
- `c2_CF2`
- `c2_CFCA`
- `c2_CFTF_nl`
- `c2_CFTF_nh`
- `c2_su3_nl3`
- `c2_su3_nl4`
- `c2_su3_nl5`
- `zm_muM_c2_su3_nl4`
