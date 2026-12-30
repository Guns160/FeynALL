# Task `01_rho_meson_ope`: $\rho$-Meson Vector Current OPE (1-, 2-, and 3-Loop Perturbative QCD + Dimension-4 Condensates)

## Objective

Compute from first principles — starting strictly from the QCD Lagrangian and the isovector $\rho$-meson vector current specified below (with the accompanying model file [`models/qcd_rho_vector.fr`](models/qcd_rho_vector.fr)) — both:

1. The **1-loop ($\mathcal{O}(a_s^0)$), 2-loop ($\mathcal{O}(a_s^1)$), and 3-loop ($\mathcal{O}(a_s^2)$)** perturbative QCD contributions to the vector current two-point correlator and its normalized Euclidean Adler function in the $\overline{\text{MS}}$ scheme.
2. The **leading-order ($\mathcal{O}(a_s^0)$) dimension-4 OPE Wilson coefficients** for the quark condensate $m_q \langle \bar{q} q \rangle$ and the gluon condensate $\left\langle \frac{\alpha_s}{\pi} G_{\mu\nu}^a G^{a\mu\nu} \right\rangle$.

## Exact Definitions & Conventions

- **Current**: Unit-normalized isovector $\rho$-meson vector current:
  $$J_\mu^{(\rho)}(x) = \frac{1}{\sqrt{2}}\left(\bar{u}(x)\gamma_\mu u(x) - \bar{d}(x)\gamma_\mu d(x)\right)$$
  (equivalently $\bar{u}(x)\gamma_\mu d(x)$ in the $SU(2)$ isospin limit $m_u = m_d = m_q$ and $\langle \bar{u} u \rangle = \langle \bar{d} d \rangle = \langle \bar{q} q \rangle$).
- **Two-point correlator**: Metric $(+,-,-,-)$, dimensional regularization $d = 4 - 2\epsilon$, Euclidean momentum $Q^2 = -q^2 > 0$:
  $$\Pi_{\mu\nu}(q) = i \int d^4 x\, e^{i q\cdot x}\,\langle 0 | T \{ J_\mu^{(\rho)}(x) J_\nu^{(\rho)}(0) \} | 0 \rangle = (q_\mu q_\nu - q^2 g_{\mu\nu})\,\Pi_V(Q^2).$$
- **Normalized Euclidean Adler function**:
  $$D_V(Q^2) \equiv -12\pi^2 Q^2 \frac{d \Pi_V^{\text{pert}}(Q^2)}{d Q^2} = N_c \left[ d_0 + d_1\, a_s(Q^2) + d_2\, a_s(Q^2)^2 + \mathcal{O}(a_s^3) \right],$$
  where $a_s(\mu) \equiv \alpha_s(\mu)/\pi$ in the $\overline{\text{MS}}$ scheme, evaluated at $\mu^2 = Q^2$.
- **Color factors**: Keep $C_F$, $C_A$, $T_F$, $n_f$ symbolic in the decomposition
  $$d_1 = C_F\, d_{1,C_F}, \qquad d_2 = C_F^2\, d_{2,C_F^2} + C_F C_A\, d_{2,C_F C_A} + C_F T_F n_f\, d_{2,C_F T_F n_f},$$
  and also evaluate for physical $SU(3)$ QCD ($N_c = 3$, $C_F = 4/3$, $C_A = 3$, $T_F = 1/2$).
- **Dimension-4 Operator Product Expansion of $\Pi_V(Q^2)$** at large Euclidean $Q^2$ (working to $\mathcal{O}(m_q)$ in the chiral expansion, $\mathcal{O}(a_s^0)$ for the Wilson coefficients):
  $$\Pi_V(Q^2) = \Pi_V^{\text{pert}}(Q^2) + \frac{C_{d4, q\bar{q}}}{Q^4}\, m_q \langle \bar{q} q \rangle + \frac{C_{d4, GG}}{Q^4} \left\langle \frac{\alpha_s}{\pi} G_{\mu\nu}^a G^{a\mu\nu} \right\rangle + \mathcal{O}(Q^{-6}).$$

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `pert_1loop_d0`
- `pert_2loop_d1_CF`
- `pert_2loop_d1_su3`
- `pert_3loop_d2_CF2`
- `pert_3loop_d2_CFCA`
- `pert_3loop_d2_CFTFnf`
- `pert_3loop_d2_su3_nf0`
- `pert_3loop_d2_su3_nf_slope`
- `pert_3loop_d2_su3_nf3`
- `ope_d4_quark_condensate`
- `ope_d4_gluon_condensate`
