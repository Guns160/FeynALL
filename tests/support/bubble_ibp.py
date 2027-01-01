"""Analytic one-loop IBP tables at p^2=-1. Invoked only by the native CLI test.

For D1 = l^2 - eta, D2 = (l-p)^2, contraction of the total derivative
with l-p gives (eta+1) I21 = (d-3) I11 - I20. The single-mass tadpole
obeys 2 eta I20 = (d-2) I10. The massless tadpole is scaleless.
"""
from pathlib import Path
import re

config = Path("config/integralfamilies.yaml").read_text()
family = re.search(r'name: "([^"]+)"', config)[1]
if family == "bubble":
    masters = ["bubble[1,1]"]
    if "eta" in config:
        masters.insert(0, "bubble[1,0]")
elif family == "bubble_b0_r0_f0":
    masters = [family + "[1,0]"]
else:
    raise ValueError(f"Unexpected family {family}")
relations = {
    "bubble[2,0]": "bubble[1,0]*((d-2)/(2*eta))",
    "bubble[2,1]": "bubble[1,1]*((d-3)/(eta+1)) + bubble[1,0]*((2-d)/(2*eta*(eta+1)))",
}
target = Path("target")
rules = []
if target.is_file():
    for row in target.read_text().splitlines():
        integral = row.replace(" ", "")
        if integral and integral not in masters:
            rules.append(integral + " -> " + relations[integral])
folder = Path("results") / family
folder.mkdir(parents=True, exist_ok=True)
(folder / "masters").write_text("\n".join(masters) + "\n")
(folder / "kira_target.m").write_text("{" + ",\n".join(rules) + "}\n")
