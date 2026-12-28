# FeynCalc 10.2 Multi-Loop Reduction & `SFAD`/`GLI` Reference

## Recommended Loading Sequence
```wl
$LoadAddOns = {"FeynArts"};
<< FeynCalc`;
```
*(Never load standalone `FeynArts` separately after `FeynCalc` without `$LoadAddOns`, or symbol shadowing breaks `FCFAConvert`.)*

## `FCFAConvert` Standard Options
```wl
ampFC = FCFAConvert[
  ampFA,
  IncomingMomenta -> {p, q},
  OutgoingMomenta -> {p},
  LoopMomenta -> {k1, k2},
  ChangeDimension -> D,
  UndoChiralSplittings -> True,
  DropSumOver -> True,
  SMP -> False,
  Contract -> True
];
```

## `SFAD` vs `StandardPropagatorDenominator` Sign Trap
- External `SFAD` syntax **auto-negates** the mass-squared slot:
  - `SFAD[{{q, 0}, {m^2, 1}, n}]` $= \dfrac{1}{(q^2 - m^2 + i\eta)^n}$
  - Linear/eikonal propagator: `SFAD[{{0, k1.n}, {0, 1}, 1}]` $= \dfrac{1}{k_1\cdot n + i\eta}$
  - Shifted HQET propagator: `SFAD[{{0, v.k}, {w, 1}, 1}]` $= \dfrac{1}{v\cdot k - w + i\eta}$
- Internal `FCI` representation `StandardPropagatorDenominator[q, p.r, -m^2, {n, 1}]` is **additive** in its 3rd argument (`-m^2`). Always parse via `convert_conventions` rather than regex-scraping `FCI` forms!

## Zero Gram Determinants & Topology Mapping (FeynCalc 10.2)
- Forward-scattering ($q \to 0$) and collinear ($n^2 = 0$) kinematics frequently yield vanishing Gram determinants.
- FeynCalc 10.2 natively handles zero Gram determinants in `FCLoopTensorReduce` and maps redundant topologies across multiple diagrams via:
  1. `ApartFF[expr, {k1, k2}]` (partial-fraction linearly dependent propagators)
  2. `{ampGLI, topos} = FCLoopFindTopologies[amp, {k1, k2}]`
  3. `mappings = FCLoopFindTopologyMappings[topos]` (merges shifted/symmetric families globally)
- Complete propagator basis count for $L$ loops and $E$ independent external momenta:
  $$N = \frac{L(L+1)}{2} + L E$$
  (e.g., $L=2$, $E=2$ ($p, n$) $\implies N = 3 + 4 = 7$ propagators including ISPs $k_1\cdot n, k_2\cdot n$).
