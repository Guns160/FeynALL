# Task `07_qcd_quark_mass_anom_dim`: QCD Quark Mass Anomalous Dimension at 1-Loop and 2-Loop in $\overline{\text{MS}}$

## Objective

Compute from first principles — starting from the $SU(N_c)$ QCD Lagrangian with one massive quark and $n_f - 1$ massless quark flavors (accompanying model file [`models/qcd_massive_nf.fr`](models/qcd_massive_nf.fr)) — the exact **1-loop ($\gamma_0$)** and **2-loop ($\gamma_1$)** coefficients of the quark mass anomalous dimension in the $\overline{\text{MS}}$ scheme, decomposed into group-theory color structures and evaluated for $SU(3)$ at $n_f = 0, 3, 4, 5$.

## Exact Definitions & Conventions

- **Metric & regularization**: Minkowski metric $(+,-,-,-)$, dimensional regularization $d = 4 - 2\epsilon$, loop measure $\frac{e^{\gamma_E \epsilon} d^d k}{i\pi^{d/2}}$ per loop.
- **Coupling & mass anomalous dimension**: With $a_s(\mu) \equiv \alpha_s(\mu)/\pi$ and $\overline{\text{MS}}$ running mass $\bar{m}(\mu)$:
  $$\mu^2 \frac{d \bar{m}(\mu)}{d \mu^2} = -\bar{m}(\mu) \left[ \gamma_0\, a_s(\mu) + \gamma_1\, a_s(\mu)^2 + \mathcal{O}(a_s^3) \right].$$
- **Color factor decomposition** ($n_f$ denotes the total number of active quark flavors entering closed fermion loops):
  $$\gamma_0 = C_F\, \gamma_{0,C_F},$$
  $$\gamma_1 = C_F^2\, \gamma_{1,C_F^2} + C_F C_A\, \gamma_{1,C_F C_A} + C_F T_F n_f\, \gamma_{1,C_F T_F n_f}.$$
- **Physical $SU(3)$ values**: $N_c = 3$, $C_A = 3$, $C_F = 4/3$, $T_F = 1/2$, evaluated at $n_f = 0, 3, 4, 5$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `gamma0_CF`
- `gamma0_su3`
- `gamma1_CF2`
- `gamma1_CFCA`
- `gamma1_CFTFnf`
- `gamma1_su3_nf0`
- `gamma1_su3_nf3`
- `gamma1_su3_nf4`
- `gamma1_su3_nf5`
