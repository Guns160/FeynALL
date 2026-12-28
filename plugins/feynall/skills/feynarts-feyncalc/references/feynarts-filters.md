# FeynArts Topology Filtering & Headless Rendering Reference

## Standard & Custom Topology Exclusions
```wl
(* Exclude 4-point vertices attached directly to external propagators *)
$ExcludeTopologies[V4onExt] = FreeQ[Cases[#, Propagator[External][__]], Vertex[4]] &;

tops = CreateTopologies[
  2, 2 -> 1,
  ExcludeTopologies -> {Tadpoles, WFCorrections, V4onExt}
];
```
- Built-in filters: `Tadpoles`, `SelfEnergies`, `WFCorrections`, `Internal`, `Triangles`, `AllBoxes`.
- Always record the exact filter list in `02_diagrams/diagrams_manifest.json` so diagram numbering (`amp[[11]]`) is 100% reproducible.

## Headless `Paint` Without Mathematica Front End
On Linux servers, WSL2, or headless `wolframscript` runs, pass `DisplayFunction -> Identity` and `Export` explicitly:
```wl
img = Paint[
  diags,
  ColumnsXRows -> {3, 3},
  Numbering -> Simple,
  SheetHeader -> None,
  DisplayFunction -> Identity
];
Export["diagrams_all.pdf", img];
```

## `CreateFeynAmp` PreFactor Hygiene
- Pass `Truncated -> False, PreFactor -> 1` so FeynArts does not silently inject an undocumented $(2\pi)^{-d}$ factor that collides with Stage 3's explicit `qft_to_target_measure_wl`.
- Keep FeynArts' symmetry factors and closed fermion-loop $(-1)$ signs intact and verify them in `diagrams_manifest.json`.
