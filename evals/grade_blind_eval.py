#!/usr/bin/env python3
"""Fixture generator and deterministic grader for FeynALL zero-history blind evaluations.

Usage:
  python3 evals/grade_blind_eval.py --init-fixtures /tmp/feynall_blind_run
  python3 evals/grade_blind_eval.py --grade /tmp/feynall_blind_run
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import mpmath
import yaml


def init_fixtures(run_dir: Path) -> None:
    """Create clean, spoiler-free evaluation workspace fixtures."""
    (run_dir / "task_a").mkdir(parents=True, exist_ok=True)
    task_b = run_dir / "task_b"
    task_b.mkdir(parents=True, exist_ok=True)
    (run_dir / "task_c").mkdir(parents=True, exist_ok=True)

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


def grade_run(run_dir: Path) -> dict[str, Any]:
    """Run all 12 deterministic checks on a completed blind-eval workspace."""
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

    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "run_dir": str(run_dir),
        "score": f"{passed_count}/{len(checks)}",
        "passed": passed_count == len(checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FeynALL zero-history blind evaluation harness")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init-fixtures", type=Path, help="Initialize spoiler-free fixtures in this directory")
    group.add_argument("--grade", type=Path, help="Grade a completed blind-eval workspace directory")
    parser.add_argument("--json", action="store_true", help="Output raw JSON scorecard")
    args = parser.parse_args(argv)

    if args.init_fixtures:
        init_fixtures(args.init_fixtures)
        return 0

    report = grade_run(args.grade)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"FeynALL Blind Evaluation Score: {report['score']} ({'PASS' if report['passed'] else 'FAIL'})")
        print("-" * 72)
        for c in report["checks"]:
            mark = "PASS" if c["passed"] else "FAIL"
            print(f"[{mark}] {c['id']}: {c['detail']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
