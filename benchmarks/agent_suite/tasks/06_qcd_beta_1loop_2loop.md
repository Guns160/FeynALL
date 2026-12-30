# Task `06_qcd_beta_1loop_2loop`: QCD Beta Function at 1-Loop and 2-Loop in $\overline{\text{MS}}$

## Objective

Compute from first principles — starting from the massless $SU(N_c)$ QCD Lagrangian with $n_f$ Dirac quark flavors (accompanying model file [`models/qcd_massless_nf.fr`](models/qcd_massless_nf.fr)) — the exact **1-loop ($\beta_0$)** and **2-loop ($\beta_1$)** coefficients of the QCD $\beta$-function in the $\overline{\text{MS}}$ scheme, decomposed into group-theory color structures and evaluated for $SU(3)$ at $n_f = 0, 3, 5$.

## Exact Definitions & Conventions

- **Metric & regularization**: Minkowski metric $(+,-,-,-)$, dimensional regularization $d = 4 - 2\epsilon$, loop measure $\frac{e^{\gamma_E \epsilon} d^d k}{i\pi^{d/2}}$ per loop.
- **Coupling & $\beta$-function**: With $a_s(\mu) \equiv \alpha_s(\mu)/\pi = g_s(\mu)^2/(4\pi^2)$ in the $\overline{\text{MS}}$ scheme:
  $$\mu^2 \frac{d a_s(\mu)}{d \mu^2} = -\beta_0\, a_s(\mu)^2 - \beta_1\, a_s(\mu)^3 + \mathcal{O}(a_s^4).$$
- **Color factor decomposition**:
  $$\beta_0 = C_A\, \beta_{0,C_A} + T_F n_f\, \beta_{0,T_F n_f},$$
  $$\beta_1 = C_A^2\, \beta_{1,C_A^2} + C_A T_F n_f\, \beta_{1,C_A T_F n_f} + C_F T_F n_f\, \beta_{1,C_F T_F n_f}.$$
- **Physical $SU(3)$ values**: $N_c = 3$, $C_A = 3$, $C_F = 4/3$, $T_F = 1/2$, evaluated at $n_f = 0$, $n_f = 3$, and $n_f = 5$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `beta0_CA`
- `beta0_TFnf`
- `beta1_CA2`
- `beta1_CATFnf`
- `beta1_CFTFnf`
- `beta0_su3_nf0`
- `beta0_su3_nf3`
- `beta0_su3_nf5`
- `beta1_su3_nf0`
- `beta1_su3_nf3`
- `beta1_su3_nf5`
