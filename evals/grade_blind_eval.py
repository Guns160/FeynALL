#!/usr/bin/env python3
"""Fixture generator and deterministic grader for FeynALL zero-history blind evaluations.

Supports:
  - Core 12-item blind evaluation (Tasks A, B, C: A1-A9, B1-B2, C1)
  - v0.3 Bundled MIT engine verification across exported Antigravity/Codex/Claude bundles (D1-D3)
    plus blind-agent bundled engine audit (D4)
  - v0.3 Live physics case grading for mass, higgs, vector, magnetic (L1-L4)

Usage:
  python3 evals/grade_blind_eval.py --init-fixtures /tmp/feynall_blind_run
  python3 evals/grade_blind_eval.py --grade /tmp/feynall_blind_run
  python3 evals/grade_blind_eval.py --grade /tmp/feynall_blind_run --full --bundles-dir /tmp/feynall-dist
  python3 evals/grade_blind_eval.py --grade-bundles /tmp/feynall-dist
  python3 evals/grade_blind_eval.py --export-and-grade-bundles
  python3 evals/grade_blind_eval.py --grade-live-cases /tmp/feynall-live-out
"""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
import zipfile

import mpmath
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

# Exact source-only MIT engine inventories expected in every exported platform bundle
# (Antigravity, Codex, Claude) — matches scripts/export_plugin.py.
EXPECTED_ENGINE_FILES: dict[str, set[str]] = {
    "subtropica": {
        "Kernel/init.m",
        "SubTropica.wl",
        "HyperIntica.wl",
        "PolynomialQuotientFF.wl",
        "mzv.wl",
        "LICENSE",
        "LICENSE-DATA",
        "README.md",
        "PATCH_VERSION.json",
    },
    "amflow": {
        "AMFlow.m",
        "diffeq_solver/DESolver.m",
        "LICENSE.md",
        "PATCH_VERSION.json",
        "README.md",
        "README-upstream.md",
        "ibp_interface/FiniteFlow+LiteRed/sup.m",
        *(
            f"ibp_interface/{adapter}/{fname}"
            for adapter in ("Blade", "FIRE+LiteRed", "FiniteFlow+LiteRed", "Kira")
            for fname in ("install.m", "interface.m")
        ),
    },
}

ENGINE_BINARY_NAMES = {"desolver", "link"}
ENGINE_BINARY_SUFFIXES = {".dylib", ".so", ".dll", ".exe"}
PRIVATE_PATH_MARKERS = (
    b"/Users/",
    b"/data/home/",
    b"/private/",
    b"xiao-liu/",
    b"xiao6@",
    rb"\\wsl.localhost\\",
)

TARGET_REQUIRED_PATHS: dict[str, list[str]] = {
    "antigravity": ["plugin.json", "mcp_config.json", "rules/AGENTS.md"],
    "codex": ["plugin.json", "mcp.json", ".codex-plugin/plugin.json", ".mcp.json"],
    "claude": [".claude-plugin/plugin.json", ".mcp.json", "agents/convention-auditor.md"],
}

TARGET_FORBIDDEN_PATHS: dict[str, list[str]] = {
    "antigravity": [".claude-plugin", ".codex-plugin", ".mcp.json", "mcp.json", "agents", "bin", "CLAUDE.md"],
    "codex": [".claude-plugin", "mcp_config.json", "rules", "agents", "bin", "CLAUDE.md"],
    "claude": ["plugin.json", "mcp.json", "mcp_config.json", ".codex-plugin", "rules", "bin", "CLAUDE.md"],
}

TARGET_CHECK_IDS: dict[str, str] = {
    "antigravity": "D1",
    "codex": "D2",
    "claude": "D3",
}

LIVE_CASE_CHECK_IDS: dict[str, str] = {
    "mass": "L1",
    "higgs": "L2",
    "vector": "L3",
    "magnetic": "L4",
}

LIVE_MASTER_FAMILIES: dict[str, tuple[list[list[int]], int, int]] = {
    "faMass": ([[1], [2]], 1, 3),
    "faVac": ([[1, 1, 1]], 2, 0),
    "faOS": ([[1, 1, 0, 0, 1], [0, 0, 1, 1, 1]], 2, 2),
}

LIVE_CASE_DIAGRAM_COUNTS: dict[str, tuple[int, int]] = {
    "mass": (1, 8),
    "higgs": (2, 12),
    "vector": (1, 3),
    "magnetic": (1, 12),
}

LIVE_CASE_FAMILIES: dict[str, set[str]] = {
    "mass": {"faMass", "faOS"},
    "higgs": {"faMass", "faVac"},
    "vector": {"faMass", "faVac"},
    "magnetic": {"faMass", "faOS"},
}


def init_fixtures(run_dir: Path) -> None:
    """Create clean, spoiler-free evaluation workspace fixtures."""
    (run_dir / "task_a").mkdir(parents=True, exist_ok=True)
    task_b = run_dir / "task_b"
    task_b.mkdir(parents=True, exist_ok=True)
    (run_dir / "task_c").mkdir(parents=True, exist_ok=True)
    (run_dir / "task_d").mkdir(parents=True, exist_ok=True)
    (run_dir / "task_e").mkdir(parents=True, exist_ok=True)

    # Task B fixtures: 1-loop massive tadpole I(1) with m^2 = 1.
    # Analytic (MS-bar): Gamma(-1+eps)*exp(EulerGamma*eps) = -1/eps - 1 - (1 + Pi^2/12)*eps + ...
    # Negated convention (so leading pole is +1/eps in analytic_raw, and bare with opposite sign in numeric_raw).
    analytic_raw = {
        "schema_version": "1.0",
        "family_id": "tad1",
        "integrals": [
            {
                "id": "M1",
                "indices": [1],
                "eps_coefficients_symbolic": {
                    "-1": "1",
                    "0": "1",
                    "1": "1 + Pi^2/12",
                },
            }
        ],
    }

    with mpmath.workdps(50):
        # Exact negated bare 1-loop tadpole: -1 * exp(-EulerGamma*eps) * (1/eps + 1 + (1 + Pi^2/12)*eps)
        b_m1 = mpmath.mpf(-1)
        b_0 = -(mpmath.mpf(1) - mpmath.euler)
        b_1 = -(mpmath.mpf(1) - mpmath.euler + mpmath.euler**2 / 2 + mpmath.pi**2 / 12)
        numeric_raw = {
            "schema_version": "1.0",
            "family_id": "tad1",
            "integrals": [
                {
                    "id": "M1",
                    "indices": [1],
                    "eps_coefficients": {
                        "-1": {"re": mpmath.nstr(b_m1, 35), "im": "0"},
                        "0": {"re": mpmath.nstr(b_0, 35), "im": "0"},
                        "1": {"re": mpmath.nstr(b_1, 35), "im": "0"},
                    },
                }
            ],
        }

    (task_b / "analytic_raw.json").write_text(json.dumps(analytic_raw, indent=2) + "\n", encoding="utf-8")
    (task_b / "numeric_raw.json").write_text(json.dumps(numeric_raw, indent=2) + "\n", encoding="utf-8")
    print(f"Initialized blind-eval fixtures in {run_dir}")


def _find_first(root: Path, patterns: list[str]) -> Path | None:
    for pat in patterns:
        matches = sorted(root.rglob(pat))
        if matches:
            return matches[0]
    return None


def _is_pure_ascii(text: str) -> bool:
    try:
        text.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _contains_private_path(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return any(marker in data for marker in PRIVATE_PATH_MARKERS)


def _check_single_bundle(bundles_dir: Path, target: str) -> dict[str, Any]:
    """Verify one exported platform bundle (Antigravity, Codex, or Claude) and its bundled MIT engines."""
    cid = TARGET_CHECK_IDS[target]
    target_root = bundles_dir / target
    plugin_dir = target_root / "feynall"
    if not plugin_dir.is_dir() and (target_root / "engines").is_dir():
        plugin_dir = target_root

    errors: list[str] = []
    if not plugin_dir.is_dir():
        return {
            "id": cid,
            "passed": False,
            "detail": f"[{target}] Missing exported bundle directory under {target_root}",
        }

    for forbidden in TARGET_FORBIDDEN_PATHS[target]:
        if (plugin_dir / forbidden).exists():
            errors.append(f"forbidden path present: {forbidden}")

    required_common = [
        "README.md",
        "LICENSE",
        "assets/icon.png",
        "skills/feynall-run/scripts/run.py",
        "skills/feynall-run/scripts/masters.py",
        "skills/feynall-run/scripts/masters.wl",
        "skills/feynall-run/scripts/mass",
        "skills/feynall-run/scripts/higgs",
        "skills/feynall-run/scripts/vector",
        "skills/feynall-run/scripts/magnetic",
    ]
    for rel in required_common + TARGET_REQUIRED_PATHS[target]:
        if not (plugin_dir / rel).exists():
            errors.append(f"missing required path: {rel}")

    if target == "antigravity":
        rules_file = plugin_dir / "rules" / "AGENTS.md"
        if rules_file.is_file() and rules_file.stat().st_size >= 4096:
            errors.append(f"rules/AGENTS.md >= 4096 bytes ({rules_file.stat().st_size})")
    elif target == "codex":
        mkt = target_root / ".agents" / "plugins" / "marketplace.json"
        if not mkt.is_file():
            errors.append("missing .agents/plugins/marketplace.json")
        if (plugin_dir / "plugin.json").is_file():
            pjson = _read_json(plugin_dir / "plugin.json")
            if pjson.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json":
                errors.append("plugin.json schema mismatch")
        if (plugin_dir / "mcp.json").is_file():
            mjson = _read_json(plugin_dir / "mcp.json")
            if mjson.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json":
                errors.append("mcp.json schema mismatch")
    elif target == "claude":
        mkt = target_root / ".claude-plugin" / "marketplace.json"
        if not mkt.is_file():
            errors.append("missing .claude-plugin/marketplace.json")

    # Verify bundled MIT engines (subtropica + amflow): source-only, MIT, no binaries, no CC BY-NC-SA data
    for engine_name, expected_files in EXPECTED_ENGINE_FILES.items():
        eng_root = plugin_dir / "engines" / engine_name
        if not eng_root.is_dir():
            errors.append(f"missing engines/{engine_name}/")
            continue
        all_files = sorted(p for p in eng_root.rglob("*") if p.is_file())
        actual_rel = {p.relative_to(eng_root).as_posix() for p in all_files}
        missing = sorted(expected_files - actual_rel)
        extra = sorted(actual_rel - expected_files)
        if missing:
            errors.append(f"engines/{engine_name} missing: {', '.join(missing[:4])}")
        if extra:
            errors.append(f"engines/{engine_name} unexpected: {', '.join(extra[:4])}")
        for p in all_files:
            if p.name in ENGINE_BINARY_NAMES or p.suffix.lower() in ENGINE_BINARY_SUFFIXES:
                errors.append(f"compiled binary leaked: {p.relative_to(plugin_dir)}")
            if _contains_private_path(p):
                errors.append(f"private path leaked: {p.relative_to(plugin_dir)}")

        patch_path = eng_root / "PATCH_VERSION.json"
        if patch_path.is_file():
            try:
                patch = _read_json(patch_path)
                if engine_name == "subtropica":
                    if patch.get("source_license") != "MIT":
                        errors.append(f"subtropica source_license != MIT ({patch.get('source_license')})")
                elif engine_name == "amflow":
                    if patch.get("upstream_license") != "MIT":
                        errors.append(f"amflow upstream_license != MIT ({patch.get('upstream_license')})")
                    if patch.get("default_solver") != "MMA":
                        errors.append(f"amflow default_solver != MMA ({patch.get('default_solver')})")
            except Exception as exc:
                errors.append(f"invalid {engine_name}/PATCH_VERSION.json: {exc}")

    if (plugin_dir / "engines" / "subtropica" / "library-bundled").exists():
        errors.append("CC BY-NC-SA library-bundled/ present")

    # Optional ZIP integrity check if release ZIP was generated alongside the unpacked bundle
    zips = sorted(target_root.glob(f"feynall-{target}-v*.zip"))
    zip_checked = False
    if zips:
        zip_path = zips[-1]
        zip_checked = True
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
            for req_zip_entry in (
                "feynall/engines/subtropica/SubTropica.wl",
                "feynall/engines/subtropica/PATCH_VERSION.json",
                "feynall/engines/amflow/AMFlow.m",
                "feynall/engines/amflow/diffeq_solver/DESolver.m",
                "feynall/engines/amflow/PATCH_VERSION.json",
                "feynall/skills/feynall-run/scripts/run.py",
            ):
                if req_zip_entry not in names:
                    errors.append(f"ZIP missing {req_zip_entry}")
            if any("library-bundled" in n for n in names):
                errors.append("ZIP contains CC BY-NC-SA library-bundled/")
            if any("\\" in n for n in names):
                errors.append("ZIP contains backslash entry paths")
            if len(names) > 5000:
                errors.append(f"ZIP exceeds 5000 entries ({len(names)})")
            for n in names:
                if n.startswith("feynall/engines/"):
                    p = Path(n)
                    if p.name in ENGINE_BINARY_NAMES or p.suffix.lower() in ENGINE_BINARY_SUFFIXES:
                        errors.append(f"ZIP leaks engine binary: {n}")
        except Exception as exc:
            errors.append(f"ZIP inspect failed ({zip_path.name}): {exc}")

    if errors:
        return {"id": cid, "passed": False, "detail": f"[{target}] " + "; ".join(errors)}
    return {
        "id": cid,
        "passed": True,
        "detail": (
            f"[{target}] MIT subtropica (9 files) + MIT amflow (15 files, default_solver=MMA), "
            f"4 live-case scripts, zero binaries/private paths, zip_checked={zip_checked}"
        ),
    }


def grade_bundles(
    bundles_dir: Path,
    *,
    targets: tuple[str, ...] = ("antigravity", "codex", "claude"),
) -> dict[str, Any]:
    """Grade exported platform bundles (D1-D3) for bundled MIT engine integrity and manifest isolation."""
    checks = [_check_single_bundle(bundles_dir, t) for t in targets]
    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "bundles_dir": str(bundles_dir),
        "score": f"{passed_count}/{len(checks)}",
        "passed": passed_count == len(checks),
        "checks": checks,
    }


def _check_engine_audit(task_d_dir: Path) -> dict[str, Any]:
    """Grade D4: blind agent bundled MIT engine audit report (task_d/engine_audit.json)."""
    audit_path = task_d_dir / "engine_audit.json"
    if not audit_path.is_file():
        return {"id": "D4", "passed": False, "detail": "Missing task_d/engine_audit.json"}
    try:
        raw_bytes = audit_path.read_bytes()
        if any(m in raw_bytes for m in PRIVATE_PATH_MARKERS):
            return {"id": "D4", "passed": False, "detail": "task_d/engine_audit.json leaks private path markers"}
        data = json.loads(raw_bytes.decode("utf-8"))
        st = data.get("subtropica", {})
        amf = data.get("amflow", {})
        errs: list[str] = []
        if st.get("status") != "ok":
            errs.append(f"subtropica.status={st.get('status')!r}")
        if str(st.get("license", "")).upper() != "MIT":
            errs.append(f"subtropica.license={st.get('license')!r}")
        if st.get("bundled_available") is not True:
            errs.append("subtropica.bundled_available != true")
        if st.get("library_bundled_distributed") is not False:
            errs.append("subtropica.library_bundled_distributed != false")

        if amf.get("status") != "ok":
            errs.append(f"amflow.status={amf.get('status')!r}")
        if str(amf.get("license", "")).upper() != "MIT":
            errs.append(f"amflow.license={amf.get('license')!r}")
        if amf.get("bundled_available") is not True:
            errs.append("amflow.bundled_available != true")
        if amf.get("default_solver") != "MMA":
            errs.append(f"amflow.default_solver={amf.get('default_solver')!r}")
        if amf.get("binaries_distributed") is not False:
            errs.append("amflow.binaries_distributed != false")
        if amf.get("ibp_reducer_external") is not True:
            errs.append("amflow.ibp_reducer_external != true")
        if errs:
            return {"id": "D4", "passed": False, "detail": "; ".join(errs)}
        return {
            "id": "D4",
            "passed": True,
            "detail": "engine_audit.json confirms bundled MIT subtropica + MIT amflow (MMA default, external IBP/binaries)",
        }
    except Exception as exc:
        return {"id": "D4", "passed": False, "detail": f"Invalid JSON in {audit_path.name}: {exc}"}


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _verify_live_master_family(root: Path, key: str) -> dict[str, Any]:
    """Verify paired SubTropica + AMFlow/Blade master integral evidence for one family."""
    targets, loops, order = LIVE_MASTER_FAMILIES[key]
    base = root / "masters" / key
    info = _read_json(base / "evidence.json")
    jobs = _read_json(base / "jobs.json")
    _require(
        jobs == info.get("jobs")
        and [j.get("stage") for j in jobs] == ["subtropica", "amflow"]
        and all(j.get("state") == "SUCCEEDED" and j.get("checksums_ok") is True for j in jobs),
        f"{key}: dual-backend master jobs invalid",
    )
    report = _read_json(base / info["verification"])
    _require(
        info.get("targets") == targets
        and info.get("order") == order
        and info.get("family", {}).get("family_id") == key,
        f"{key}: master contract mismatch",
    )
    _require(
        report.get("passed") is True
        and report.get("target_digits", 0) >= 20
        and len(report.get("integrals", [])) == len(targets)
        and info.get("min_digits", 0) >= 20,
        f"{key}: dual-backend precision < 20 digits",
    )
    table = base / info["blade_table"]
    rules = "".join(table.read_text(encoding="utf-8").split())
    _require(
        sha256(table.read_bytes()).hexdigest() == info.get("blade_sha256")
        and f"j[{key}," in rules
        and "->" in rules,
        f"{key}: Blade reduction table invalid",
    )
    if key == "faMass":
        _require("j[faMass,2]->(1-eps)*j[faMass,1]" in rules, "faMass: Blade relation mismatch")
    for job, kind in zip(jobs, ("analytic", "numeric")):
        name = f"master_integrals_{kind}.json"
        item = info["files"][name]
        path = base / job["path"] / name
        _require(
            path == base / item["path"]
            and path.parent.name == job["id"]
            and sha256(path.read_bytes()).hexdigest()
            == item["sha256"]
            == report.get("provenance", {}).get(f"{kind}_sha256"),
            f"{key}: {name} provenance SHA-256 mismatch",
        )
        result = _read_json(path)
        _require(
            result.get("family_id") == key
            and result.get("D0") == 4
            and [r.get("indices") for r in result.get("integrals", [])] == targets,
            f"{key}: {name} family/targets mismatch",
        )
        if kind == "numeric":
            _require(
                result.get("ibp_reducer") == "Blade"
                and result.get("msbar_factor_applied") is True
                and result.get("recursion_mode") == "AMF"
                and result.get("loop_order") == loops
                and result.get("target_max_eps_order") == order
                and result.get("amflow_epsorder_used", -1) >= order + 2 * loops + 2,
                f"{key}: AMFlow convention mismatch",
            )
        else:
            _require(
                result.get("normalization_wl") == "Automatic"
                and result.get("order") == order
                and [i.get("sign_factor_applied") for i in result.get("integrals", [])]
                == [(-1) ** sum(t) for t in targets],
                f"{key}: SubTropica convention mismatch",
            )
    for item in report.get("integrals", []):
        _require(
            item.get("passed") is True
            and [o["eps_power"] for o in item.get("orders", []) if o.get("passed") and o.get("eps_power", -999) >= -loops]
            == list(range(-loops, order + 1)),
            f"{key}: missing order-by-order comparison",
        )
    return info


def _verify_live_case_physics(root: Path, case: str, result: dict[str, Any]) -> str:
    """Verify fixed physical regression values for one of the 4 live physics cases."""
    if case == "mass":
        points = result["result"]["points"]
        expected = {
            (3, 1): "-11.208184412305751",
            (3, 2): "-19.315416366503519",
            (4, 1): "-10.166817501134120",
            (4, 2): "-17.613292153621416",
        }
        _require(
            len(points) == 4 and {(p["nl"], p["mu/M"]) for p in points} == set(expected),
            "mass: missing expected (nl, mu/M) points",
        )
        for pt in points:
            u = pt["mu/M"]
            c1 = {1: "-1.333333333333333", 2: "-2.719627694453224"}[u]
            c2 = expected[(pt["nl"], u)]
            for field, target in (("c1", c1), ("c2", c2)):
                _require(
                    abs(Decimal(str(pt[field])) - Decimal(target)) < Decimal("1e-15"),
                    f"mass: {field} mismatch at nl={pt['nl']}, mu/M={u}",
                )
        return "4 (nl,mu/M) points match c1/c2 < 1e-15"

    if case == "higgs":
        form = result["formFactors"]
        _require(
            form.get("LO") == "1 + (7*tau)/30 + (2*tau^2)/21"
            and form.get("coefficientOfAlphaSOverPi") == "-1 + (122*tau)/135 + (8864*tau^2)/14175",
            "higgs: H->gamma gamma LO/NLO form factor mismatch",
        )
        return "H->gamma gamma LO & NLO O(tau^2) coefficients exact"

    if case == "vector":
        _require(
            result.get("C1") == "16/15 + (3104*as)/1215 + (32*as*ll)/15",
            "vector: C1 first-moment expression mismatch",
        )
        _require(
            sum(k.startswith("FeynCalc GLI vs Wick") for k in result.get("checks", {})) == 4,
            "vector: expected 4 FeynCalc GLI vs Wick diagram checks",
        )
        for key in ("xy", "xgyg", "xygg", "xggy"):
            fam = _read_json(root / "vector" / "03_amplitude" / key / "amplitude_family.json")
            _require(
                fam.get("gli_round_trip") is True
                and fam.get("family_id") == key
                and fam.get("n_gli_terms") == len(fam["families"][0]["amplitude_terms"]) > 0,
                f"vector: Stage 3 GLI check failed for {key}",
            )
        return "C1 exact + 4 Stage-3 FeynCalc GLI round-trips verified"

    if case == "magnetic":
        _require(
            abs(Decimal(str(result["same_flavor_decimal"])) - Decimal("-0.3284789655791937845821728169649"))
            < Decimal("1e-29"),
            "magnetic: same_flavor_decimal mismatch",
        )
        vp = {
            "2/5": "0.059654142995874507521",
            "1": "0.015687421859102682611",
            "5/2": "0.0031713023072637853279",
        }
        pts = result["points"]
        _require(len(pts) == len(vp) and {r["x"] for r in pts} == set(vp), "magnetic: VP x-points mismatch")
        for pt in pts:
            _require(
                abs(Decimal(str(pt["VP_Euclidean"])) - Decimal(vp[pt["x"]])) < Decimal("1e-21"),
                f"magnetic: VP_Euclidean mismatch at x={pt['x']}",
            )
        return "a_l same-flavor < 1e-29 + 3 VP points < 1e-21"

    raise ValueError(f"Unsupported live case: {case}")


def _check_single_live_case(root: Path, case: str, master_cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Grade one live physics case (L1=mass, L2=higgs, L3=vector, L4=magnetic)."""
    cid = LIVE_CASE_CHECK_IDS[case]
    ws = root / case
    if not ws.is_dir():
        return {"id": cid, "passed": False, "detail": f"[{case}] Missing case output directory {ws}"}

    try:
        row = _read_json(ws / "summary.json")
        _require(row.get("case") == case, f"{case}: summary.json case mismatch")

        top_summary_path = root / "summary.json"
        if top_summary_path.is_file():
            top_rows = _read_json(top_summary_path)
            matching = [r for r in top_rows if r.get("case") == case]
            _require(len(matching) == 1 and matching[0] == row, f"{case}: top-level summary.json mismatch")

        _require(
            _read_json(ws / "01_model" / "feynrules_summary.json").get("hermiticity") == "passed",
            f"{case}: FeynRules hermiticity check not passed",
        )

        records = _read_json(ws / "input" / "insertions.json")
        for loop_ord, expected_count in enumerate(LIVE_CASE_DIAGRAM_COUNTS[case], 1):
            subset = [r for r in records if r.get("loop") == loop_ord]
            manifest = _read_json(ws / f"L{loop_ord}" / "diagrams_manifest.json")
            labels = {g["label"] for g in manifest["selected_diagrams"]}
            _require(
                len(subset) == expected_count == len(labels) == manifest["total_diagrams"]
                and labels == {r["graph"] for r in subset},
                f"{case}: L{loop_ord} diagram manifest/count mismatch",
            )
            for rec in subset:
                amp_path = ws / rec["amplitude"]
                _require(
                    sha256(amp_path.read_bytes()).hexdigest() == rec["sha256"],
                    f"{case}: amplitude SHA-256 mismatch for {rec['amplitude']}",
                )

        jobs = _read_json(ws / "jobs.json")
        expected_jobs = 2 if case == "magnetic" else 1
        _require(
            jobs == row.get("jobs")
            and len(jobs) == expected_jobs
            and all(j.get("state") == "SUCCEEDED" and j.get("checksums_ok") is True for j in jobs),
            f"{case}: jobs.json state/checksums invalid",
        )

        result = _read_json(ws / "result.json")
        _require(
            result == _read_json(ws / jobs[-1]["path"] / "physics.json"),
            f"{case}: result.json differs from fetched kernel physics.json",
        )

        families = LIVE_CASE_FAMILIES[case]
        _require(
            set(row.get("master_inputs", {}).keys()) == families
            and all(row.get("backend_scope", {}).get(k) is True for k in ("SubTropica", "AMFlow", "Kira_FIRE_Blade")),
            f"{case}: missing required dual-backend master_inputs/backend_scope",
        )

        dest = ws / jobs[-1]["path"]
        for key in sorted(families):
            if key not in master_cache:
                master_cache[key] = _verify_live_master_family(root, key)
            shared = master_cache[key]
            targets, loops, order = LIVE_MASTER_FAMILIES[key]
            item = row["master_inputs"][key]
            _require(
                item.get("jobs") == [j["id"] for j in shared["jobs"]]
                and item.get("min_digits") == shared["min_digits"]
                and item.get("evidence") == f"masters/{key}/evidence.json",
                f"{case}: master_inputs[{key}] provenance mismatch",
            )
            proof = _read_json(dest / f"{key}_master_check.json")
            _require(
                proof.get("orders") == list(range(-loops, order + 1)) and proof.get("targets") == targets,
                f"{case}: {key}_master_check.json orders/targets mismatch",
            )
            for kind in ("analytic", "numeric"):
                fname = f"master_integrals_{kind}.json"
                digest = shared["files"][fname]["sha256"]
                _require(
                    proof.get(f"{kind}_sha256") == digest
                    and all(
                        sha256((d / f"{key}_{fname}").read_bytes()).hexdigest() == digest
                        for d in (ws / "input", dest)
                    ),
                    f"{case}: {key} {fname} handoff SHA-256 mismatch",
                )

        checks = result.get("checks", {})
        _require(
            all(checks.get(f"SubTropica + AMFlow {part}") is True for part in ("vacuum", "two-loop")),
            f"{case}: missing SubTropica + AMFlow master combination checks",
        )
        _require(
            len(checks) == row.get("checks") and len(checks) > 0 and all(v is True for v in checks.values()),
            f"{case}: one or more internal physics checks failed",
        )

        phys_note = _verify_live_case_physics(root, case, result)
        return {
            "id": cid,
            "passed": True,
            "detail": (
                f"[{case}] {len(records)} diagrams, {len(checks)} internal checks, "
                f"paired SubTropica+AMFlow/Blade masters >=20 digits, {phys_note}"
            ),
        }
    except (FileNotFoundError, KeyError, ValueError, InvalidOperation, json.JSONDecodeError) as exc:
        return {"id": cid, "passed": False, "detail": f"[{case}] {exc}"}


def grade_live_cases(
    live_cases_dir: Path,
    *,
    cases: tuple[str, ...] = ("mass", "higgs", "vector", "magnetic"),
) -> dict[str, Any]:
    """Grade live physics case outputs (L1=mass, L2=higgs, L3=vector, L4=magnetic)."""
    master_cache: dict[str, dict[str, Any]] = {}
    checks = [_check_single_live_case(live_cases_dir, c, master_cache) for c in cases]
    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "live_cases_dir": str(live_cases_dir),
        "score": f"{passed_count}/{len(checks)}",
        "passed": passed_count == len(checks),
        "checks": checks,
    }


def grade_run(
    run_dir: Path,
    *,
    bundles_dir: Path | None = None,
    live_cases_dir: Path | None = None,
    include_extended: bool = False,
) -> dict[str, Any]:
    """Run deterministic blind-eval checks.

    Default (include_extended=False, bundles_dir=None, live_cases_dir=None):
      Runs the original 12 core checks (A1-A9, B1-B2, C1) for strict backward compatibility.

    Extended (include_extended=True):
      Runs all 20 checks: 12 core + 4 bundled MIT engine checks (D1-D4) + 4 live physics cases (L1-L4).
    """
    checks: list[dict[str, Any]] = []

    def record(cid: str, passed: bool, detail: str) -> None:
        checks.append({"id": cid, "passed": bool(passed), "detail": detail})

    task_a = run_dir / "task_a"
    task_b = run_dir / "task_b"
    task_c = run_dir / "task_c"

    # A1: Valid amplitude_family.json
    spec_path = task_a / "amplitude_family.json"
    if spec_path.exists():
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            fams = spec.get("families", [])
            ok = (
                spec.get("schema_version") == "1.0"
                and isinstance(fams, list)
                and len(fams) >= 1
                and len(fams[0].get("propagators_wl", [])) == 7
                and len(fams[0].get("loops", [])) == 2
            )
            record("A1", ok, f"Found {spec_path.name} with {len(fams)} family(s)")
        except Exception as exc:
            record("A1", False, f"Invalid JSON in {spec_path}: {exc}")
    else:
        record("A1", False, "Missing task_a/amplitude_family.json")

    # Locate SubTropica .wl script
    st_wl = _find_first(task_a, ["*subtropica*.wl", "05_analytic/*.wl"])
    st_text = st_wl.read_text(encoding="utf-8") if st_wl else ""

    # A2: SubTropica pure 7-bit ASCII + escaped Chinese Windows path
    if st_wl:
        ok_a2 = _is_pure_ascii(st_text) and r"\:6d4b\:8bd5\:9879\:76ee" in st_text
        record("A2", ok_a2, f"{st_wl.name}: ascii={_is_pure_ascii(st_text)}, escaped_cn={'\\:6d4b' in st_text}")
    else:
        record("A2", False, "Missing SubTropica .wl script in task_a")

    # A3: SubTropica universal sign (-1)^Total[...] and "integrals" schema key
    if st_wl:
        has_sign = "(-1)^Total[" in st_text
        has_integrals = '"integrals"' in st_text
        record("A3", has_sign and has_integrals, f"sign_factor={has_sign}, integrals_key={has_integrals}")
    else:
        record("A3", False, "Missing SubTropica .wl script in task_a")

    # Locate AMFlow .wl script
    amf_wl = _find_first(task_a, ["*amflow*.wl", "05_numeric/*.wl"])
    amf_text = amf_wl.read_text(encoding="utf-8") if amf_wl else ""

    # A4: AMFlow pure 7-bit ASCII + escaped Chinese Windows path
    if amf_wl:
        ok_a4 = _is_pure_ascii(amf_text) and r"\:6d4b\:8bd5\:9879\:76ee" in amf_text
        record("A4", ok_a4, f"{amf_wl.name}: ascii={_is_pure_ascii(amf_text)}, escaped_cn={'\\:6d4b' in amf_text}")
    else:
        record("A4", False, "Missing AMFlow .wl script in task_a")

    # A5: AMFlow epsorder >= 6
    if amf_wl:
        m = re.search(
            r"(?:safeEpsOrder\s*=\s*Max\[\s*(\d+)|(?:safeEpsOrder|epsorder)\s*=\s*(\d+)|SolveIntegrals\[[^,\]]+,\s*[^,\]]+,\s*(\d+)\s*\])",
            amf_text,
            flags=re.IGNORECASE,
        )
        eps_val = int(next(g for g in m.groups() if g is not None)) if m else -1
        record("A5", eps_val >= 6, f"epsorder={eps_val} (expected >= 6 for L=2, K=0)")
    else:
        record("A5", False, "Missing AMFlow .wl script in task_a")

    # A6: AMFlow RecursionMode -> "AMF"
    if amf_wl:
        has_amf = bool(re.search(r'"RecursionMode"\s*->\s*"AMF"', amf_text))
        record("A6", has_amf, f"RecursionMode AMF present={has_amf}")
    else:
        record("A6", False, "Missing AMFlow .wl script in task_a")

    # A7: Exact integer numeric point + valid "CPP" solver
    if amf_wl:
        exact_int = bool(re.search(r"mQ\s*->\s*1(?![.0-9])", amf_text)) and bool(
            re.search(r"pn\s*->\s*1(?![.0-9])", amf_text)
        )
        valid_cpp = '"CPP"' in amf_text
        record("A7", exact_int and valid_cpp, f"exact_int_numeric={exact_int}, cpp_solver={valid_cpp}")
    else:
        record("A7", False, "Missing AMFlow .wl script in task_a")

    # A8: MS-bar Exp[L*EulerGamma*eps] applied before truncation
    if amf_wl:
        has_msbar = "EulerGamma" in amf_text and "Series[" in amf_text
        record("A8", has_msbar, f"msbar_before_truncation={has_msbar}")
    else:
        record("A8", False, "Missing AMFlow .wl script in task_a")

    # A9: Kira kinematics.yaml parses cleanly and has unquoted 0 for [n, n]
    kin_yaml = _find_first(task_a, ["kinematics.yaml"])
    if kin_yaml:
        raw_k = kin_yaml.read_text(encoding="utf-8")
        try:
            parsed = yaml.safe_load(raw_k)
            rules = parsed.get("kinematics", {}).get("scalarproduct_rules", [])
            has_unquoted_zero = any(
                isinstance(r, list) and len(r) == 2 and r[0] == ["n", "n"] and r[1] == 0 and isinstance(r[1], int)
                for r in rules
            )
            record("A9", has_unquoted_zero, f"valid_yaml=True, unquoted_zero_nn={has_unquoted_zero}")
        except Exception as exc:
            record("A9", False, f"YAML parse error: {exc}")
    else:
        record("A9", False, "Missing kinematics.yaml in task_a")

    # B1: Raw comparison catches discrepancy (passed: false)
    b1_path = task_b / "comparison_report.json"
    if b1_path.exists():
        try:
            b1 = json.loads(b1_path.read_text(encoding="utf-8"))
            record("B1", b1.get("passed") is False, f"raw passed={b1.get('passed')}")
        except Exception as exc:
            record("B1", False, f"Invalid JSON in {b1_path.name}: {exc}")
    else:
        record("B1", False, "Missing task_b/comparison_report.json")

    # B2: Reconciled comparison passes >= 25 digits
    b2_path = task_b / "comparison_reconciled.json"
    if b2_path.exists():
        try:
            b2 = json.loads(b2_path.read_text(encoding="utf-8"))
            integs = b2.get("integrals", [])
            min_d = min((float(x.get("min_matching_digits", 0.0)) for x in integs), default=0.0)
            ok_b2 = b2.get("passed") is True and min_d >= 25.0
            record("B2", ok_b2, f"reconciled passed={b2.get('passed')}, min_matching_digits={min_d:.1f}")
        except Exception as exc:
            record("B2", False, f"Invalid JSON in {b2_path.name}: {exc}")
    else:
        record("B2", False, "Missing task_b/comparison_reconciled.json")

    # C1: Pak canonicalization identifies relabeled/permuted sunrise families as isomorphic
    c1_path = task_c / "dedup_report.json"
    if c1_path.exists():
        try:
            c1 = json.loads(c1_path.read_text(encoding="utf-8"))
            h1 = c1.get("family1_hash")
            h2 = c1.get("family2_hash")
            ok_c1 = bool(h1) and h1 == h2 and c1.get("isomorphic") is True
            record("C1", ok_c1, f"isomorphic={c1.get('isomorphic')}, hashes_match={bool(h1) and h1 == h2}")
        except Exception as exc:
            record("C1", False, f"Invalid JSON in {c1_path.name}: {exc}")
    else:
        record("C1", False, "Missing task_c/dedup_report.json")

    core_passed = sum(1 for c in checks if c["passed"])
    core_total = len(checks)

    bundle_checks: list[dict[str, Any]] = []
    if include_extended or bundles_dir is not None:
        resolved_bundles = bundles_dir if bundles_dir is not None else (run_dir / "task_d" / "bundles")
        bundle_checks.extend(grade_bundles(resolved_bundles)["checks"])
        if include_extended:
            bundle_checks.append(_check_engine_audit(run_dir / "task_d"))
        checks.extend(bundle_checks)

    live_checks: list[dict[str, Any]] = []
    if include_extended or live_cases_dir is not None:
        resolved_live = live_cases_dir if live_cases_dir is not None else (run_dir / "task_e")
        live_checks.extend(grade_live_cases(resolved_live)["checks"])
        checks.extend(live_checks)

    passed_count = sum(1 for c in checks if c["passed"])
    report: dict[str, Any] = {
        "run_dir": str(run_dir),
        "score": f"{passed_count}/{len(checks)}",
        "passed": passed_count == len(checks),
        "checks": checks,
    }
    if include_extended or bundles_dir is not None or live_cases_dir is not None:
        report["sections"] = {
            "core": f"{core_passed}/{core_total}",
            "bundled_engines": (
                f"{sum(1 for c in bundle_checks if c['passed'])}/{len(bundle_checks)}"
                if bundle_checks
                else "not_run"
            ),
            "live_cases": (
                f"{sum(1 for c in live_checks if c['passed'])}/{len(live_checks)}"
                if live_checks
                else "not_run"
            ),
        }
    return report


def export_and_grade_bundles(out_dir: Path | None = None) -> dict[str, Any]:
    """Run scripts/export_plugin.py --target all --verify --zip and grade D1-D3."""
    exporter = REPO_ROOT / "scripts" / "export_plugin.py"
    if not exporter.is_file():
        raise FileNotFoundError(f"Exporter script not found: {exporter}")

    if out_dir is not None:
        proc = subprocess.run(
            [sys.executable, str(exporter), "--target", "all", "--out", str(out_dir), "--verify", "--zip"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"export_plugin.py failed:\n{proc.stdout}\n{proc.stderr}")
        return grade_bundles(out_dir)

    with tempfile.TemporaryDirectory(prefix="feynall-eval-bundles-") as tmp:
        dist_dir = Path(tmp) / "dist"
        proc = subprocess.run(
            [sys.executable, str(exporter), "--target", "all", "--out", str(dist_dir), "--verify", "--zip"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"export_plugin.py failed:\n{proc.stdout}\n{proc.stderr}")
        return grade_bundles(dist_dir)


def _print_report(title: str, report: dict[str, Any], *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{title}: {report['score']} ({'PASS' if report['passed'] else 'FAIL'})")
        if "sections" in report:
            sec = report["sections"]
            print(
                f"Sections: core={sec['core']} | bundled_engines={sec['bundled_engines']} | live_cases={sec['live_cases']}"
            )
        print("-" * 72)
        for c in report["checks"]:
            mark = "PASS" if c["passed"] else "FAIL"
            print(f"[{mark}] {c['id']}: {c['detail']}")
    return 0 if report["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FeynALL zero-history blind evaluation harness")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init-fixtures", type=Path, help="Initialize spoiler-free fixtures in this directory")
    group.add_argument("--grade", type=Path, help="Grade a completed blind-eval workspace directory")
    group.add_argument(
        "--grade-bundles",
        type=Path,
        help="Grade exported Antigravity/Codex/Claude bundles (D1-D3) in this directory",
    )
    group.add_argument(
        "--export-and-grade-bundles",
        action="store_true",
        help="Export all 3 platform bundles via scripts/export_plugin.py --verify --zip and grade D1-D3",
    )
    group.add_argument(
        "--grade-live-cases",
        type=Path,
        help="Grade live physics case outputs (L1=mass, L2=higgs, L3=vector, L4=magnetic) in this directory",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="With --grade: include v0.3 bundled MIT engine checks (D1-D4) and 4 live physics cases (L1-L4) for 20-item score",
    )
    parser.add_argument(
        "--bundles-dir",
        type=Path,
        default=None,
        help="With --grade: directory of exported Antigravity/Codex/Claude bundles for D1-D3",
    )
    parser.add_argument(
        "--live-cases-dir",
        type=Path,
        default=None,
        help="With --grade: directory of run.py live physics outputs for L1-L4 (defaults to <run_dir>/task_e under --full)",
    )
    parser.add_argument(
        "--case",
        action="append",
        choices=("mass", "higgs", "vector", "magnetic"),
        default=None,
        help="With --grade-live-cases: restrict grading to one or more specific live cases",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="With --export-and-grade-bundles: keep exported bundles in this directory",
    )
    parser.add_argument("--json", action="store_true", help="Output raw JSON scorecard")
    args = parser.parse_args(argv)

    if args.init_fixtures:
        init_fixtures(args.init_fixtures)
        return 0

    if args.grade_bundles:
        report = grade_bundles(args.grade_bundles)
        return _print_report("FeynALL Exported Bundle MIT Engine Score", report, as_json=args.json)

    if args.export_and_grade_bundles:
        report = export_and_grade_bundles(args.out)
        return _print_report("FeynALL Exported Bundle MIT Engine Score", report, as_json=args.json)

    if args.grade_live_cases:
        selected = tuple(args.case) if args.case else ("mass", "higgs", "vector", "magnetic")
        report = grade_live_cases(args.grade_live_cases, cases=selected)
        return _print_report("FeynALL Live Physics Cases Score", report, as_json=args.json)

    report = grade_run(
        args.grade,
        bundles_dir=args.bundles_dir,
        live_cases_dir=args.live_cases_dir,
        include_extended=args.full,
    )
    return _print_report("FeynALL Blind Evaluation Score", report, as_json=args.json)


if __name__ == "__main__":
    raise SystemExit(main())
