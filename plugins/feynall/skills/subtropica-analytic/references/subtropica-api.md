# SubTropica v1.2.16 API & Convention Reference

## Loading & Package Setup
```wl
$CharacterEncoding = "UTF-8";
Needs["SubTropica`"];
eps = SubTropica`eps;  (* CRITICAL: prevent Global`eps shadowing! *)
```
- Install paclet: `PacletInstall["https://subtropi.ca/SubTropica.paclet"]`.
- `HyperFLINT` availability flag: `SubTropica`$HyperFLINTAvailable` (macOS `arm64`/`x86_64`, Linux `x86_64`; falls back to `HyperIntica` on native Windows).

## `STIntegrate` Form 2 Canonical Call
```wl
raw = STIntegrate[
  {k1\[CenterDot]k1, k2\[CenterDot]k2, (k1+k2)\[CenterDot](k1+k2),
   (k2-p)\[CenterDot](k2-p) - mb^2, (k1+p)\[CenterDot](k1+p) - mb^2,
   k1\[CenterDot]momlc, k2\[CenterDot]momlc},
  "Exponents" -> {1, 0, 1, 1, 0, 0, 0},
  "Substitutions" -> {
    p\[CenterDot]p -> mb^2,
    momlc\[CenterDot]momlc -> 0,
    p\[CenterDot]momlc -> pn
  },
  "LoopMomenta" -> {k1, k2},
  "Order" -> 0,
  "Normalization" -> Automatic,
  "MethodPolysAndPairs" -> "Standard"
];
(* Apply Universal Sign Theorem for canonical Minkowski MSbar integral *)
mi = (-1)^Total[{1, 0, 1, 1, 0, 0, 0}] * raw /. {mzv[2] -> Pi^2/6, mzv[n_] :> Zeta[n]};
```

## Proof Summary of the Universal Sign Theorem
In `SubTropica.wl` (`STSymanzik`), $U = \det(Q_\beta) > 0$, $F = c_\beta U - L_\beta^T \mathrm{adj}(Q_\beta) L_\beta \le 0$ (Euclidean), and `Fphys = -F` drops $(-1)^{\sum_{\nu_e > 0} \nu_e}$ (evaluating the positive Euclidean Schwinger integral). For numerators ($\nu_j < 0$, rank $K = -\sum_{\nu_j < 0}\nu_j$), differentiating $F_\beta^{-\text{dd}}$ while dividing by $(-F)^{\text{dd}+K}$ introduces $(-1)^K$. Together:
$$I_{\text{Mink}}^{\overline{\text{MS}}}(\vec{\nu}) = (-1)^{N_+ - K} I_{\text{SubTropica, Form 2}} = (-1)^{\sum_i \nu_i} I_{\text{SubTropica, Form 2}}.$$

## Key Options & Escalation Ladder
- `"Order" -> K`: highest desired $\epsilon^K$ order.
- `"Normalization"`: `Automatic` gives $e^{L\gamma_E\epsilon}$; override only for paper-specific conventions (e.g., `-(4 Exp[EulerGamma])^(2 eps)`).
- `"MethodPolysAndPairs"`: `"Standard"` (safest for linear/eikonal and general topologies).
- `"Rationalize" -> True`: attempt change of variables to rationalize square roots in the alphabet.
- `"Gauge"`: specify alternative Cheng-Wu gauge hyperplane when default gauge hits spurious singularities.
- `STVerify` / `STNIntegrate`: built-in verification / numerical integration (pySecDec/FIESTA) hooks.
