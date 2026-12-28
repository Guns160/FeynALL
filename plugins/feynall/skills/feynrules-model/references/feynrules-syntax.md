# FeynRules 2.3.x Authoring & Export Reference

## Key Export Commands
```wl
$FeynRulesPath = SetDirectory["..."];
<< FeynRules`;
LoadModel["MyModel.fr"];
CheckHermiticity[LTotal]
WriteFeynArtsOutput[LTotal, Output -> "MyModel"]
```

## Path & Windows Safety
- Always normalize `$FeynRulesPath` and `Output` paths to forward slashes (`/`), and never mix `\` and `/` inside `$FeynRulesPath`.
- For Windows workspaces containing non-ASCII characters (e.g., `E:/SFQCDtoHQET/程序/...`), `generate_script` automatically emits `\:xxxx` ASCII escapes and `$CharacterEncoding = "UTF-8";`.

## Common Pitfalls Caught in Stage 1
- **Index contraction mismatches**: Every `Colour` (`3` vs `3bar`), `Gluon` (`8`), and `Spin` index must contract cleanly; `CheckHermiticity` catches missing `HC[...]` or swapped `Index[Colour, ...]` slots immediately.
- **Convention alignment**: Record the exact sign of the covariant derivative $D_\mu = \partial_\mu - i g_s T^a A_\mu^a$ (or $+ i g_s$) and `gs` coupling symbol in `01_model/model_spec.json` so Stage 3 color and coupling stripping stays unambiguous.
- **FeynArts generic model**: Standard QCD/EFT models use `GenericModel -> "Lorentz"` (keep `GenericModel` explicit in `model_spec.json`).
