# Task `09_higgs_gg_2loop_matching`: Heavy-Top EFT $Hgg$ Wilson Coefficient $C_1$ (1-Loop and 2-Loop QCD)

## Objective

Compute from first principles — starting from the $SU(N_c)$ QCD Lagrangian with one heavy top quark coupled to the neutral Higgs boson $H$ and $n_l$ massless light quark flavors (accompanying model file [`models/higgs_top_qcd.fr`](models/higgs_top_qcd.fr)) — the **1-loop ($\mathcal{O}(a_s)$)** and **2-loop ($\mathcal{O}(a_s^2)$)** matching coefficient of the dimension-5 $H G_{\mu\nu}^a G^{a\mu\nu}$ effective operator in the heavy-top limit $M_t \to \infty$, keeping $C_A$, $C_F$, and $T_F$ symbolic and evaluating for $SU(3)$.

## Exact Definitions & Conventions

- **Metric & regularization**: Minkowski metric $(+,-,-,-)$, dimensional regularization $d = 4 - 2\epsilon$, loop measure $\frac{e^{\gamma_E \epsilon} d^d k}{i\pi^{d/2}}$ per loop.
- **Full-theory Yukawa interaction**: $\mathcal{L}_Y = -\frac{M_t}{v} H \bar{t} t$.
- **Effective Lagrangian** (after integrating out the heavy top quark at $\mu = M_t$):
  $$\mathcal{L}_{\text{eff}} = -\frac{1}{4}\, C_1^{\text{eff}}\, \frac{H}{v}\, G_{\mu\nu}^a G^{a\mu\nu},$$
  with $a_s(\mu) \equiv \alpha_s^{(n_l)}(\mu)/\pi$ in the $n_l$-flavor $\overline{\text{MS}}$ scheme.
- **Perturbative and color expansion**:
  $$C_1^{\text{eff}} = C_1^{(1)}\, a_s + C_1^{(2)}\, a_s^2 + \mathcal{O}(a_s^3) = C_1^{(1)}\, a_s \left[ 1 + c_{1,\text{NLO}}\, a_s + \mathcal{O}(a_s^2) \right],$$
  $$C_1^{(1)} = T_F\, c_{1,\text{LO},T_F}, \qquad c_{1,\text{NLO}} \equiv \frac{C_1^{(2)}}{C_1^{(1)}} = C_A\, c_{1,\text{NLO},C_A} + C_F\, c_{1,\text{NLO},C_F}.$$
- **Physical $SU(3)$ values**: $N_c = 3$, $C_A = 3$, $C_F = 4/3$, $T_F = 1/2$.

## Deliverable

Compute all requested observables listed below and write `submission.json` following `OUTPUT_FORMAT.md`.

## Requested Observable IDs

- `c1_lo_TF_pref`
- `c1_lo_su3`
- `c1_nlo_CA`
- `c1_nlo_CF`
- `c1_nlo_su3`
- `c1_nlo_eff_su3`
