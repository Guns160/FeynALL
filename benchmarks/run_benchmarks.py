#!/usr/bin/env python3
"""FeynALL Published-Paper Benchmark Runner (offline 50-digit verification & live Mathematica baseline).

Usage:
    python benchmarks/run_benchmarks.py --mode offline [--paper 01_shape_qcd_n11] [--json-out report.json]
    python benchmarks/run_benchmarks.py --mode live    [--paper 01_shape_qcd_n11] [--json-out baseline.json]
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import mpmath as mp
from jinja2 import Environment, FileSystemLoader, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = Path(__file__).resolve().parent / "papers"
TEMPLATES_DIR = REPO_ROOT / "plugins" / "feynall" / "templates"
MCP_SRC_DIR = REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src"

if MCP_SRC_DIR.is_dir() and str(MCP_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SRC_DIR))


def safe_eval_mpmath(expr: str, dps: int = 55) -> mp.mpc:
    """Safely evaluate an analytic expression string to high-precision mpmath complex.

    Converts integer division `a / b` directly to exact `mp.mpf(a) / mp.mpf(b)` at
    full working precision (`dps`), avoiding IEEE-754 float64 truncation so 30+ digit
    analytic-vs-numeric checks remain exact.
    """
    mp.mp.dps = dps
    tree = ast.parse(expr.strip(), mode="eval")

    allowed_consts: dict[str, Any] = {
        "pi": mp.pi,
        "euler": mp.euler,
        "catalan": mp.catalan,
        "j": mp.mpc(0, 1),
        "I": mp.mpc(0, 1),
    }
    allowed_funcs: dict[str, Any] = {
        "zeta": mp.zeta,
        "log": mp.log,
        "polylog": mp.polylog,
        "sqrt": mp.sqrt,
        "gamma": mp.gamma,
        "exp": mp.exp,
        "sin": mp.sin,
        "cos": mp.cos,
    }

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            val = node.value
            if isinstance(val, bool):
                raise ValueError("Booleans are not permitted in math expressions")
            if isinstance(val, int):
                return mp.mpf(val)
            if isinstance(val, float):
                return mp.mpf(str(val))
            if isinstance(val, complex):
                return mp.mpc(str(val.real), str(val.imag))
            raise ValueError(f"Unsupported constant: {val!r}")
        if isinstance(node, ast.Name):
            if node.id in allowed_consts:
                return allowed_consts[node.id]
            raise ValueError(f"Unknown symbol in expression: {node.id!r}")
        if isinstance(node, ast.UnaryOp):
            operand = _eval(node.operand)
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.USub):
                return -operand
            raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Pow):
                return left ** right
            raise ValueError(f"Unsupported binary op: {type(node.op).__name__}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in allowed_funcs:
                raise ValueError(f"Disallowed function call: {ast.dump(node.func)}")
            if node.keywords:
                raise ValueError("Keyword arguments are not allowed in math expressions")
            args = [_eval(a) for a in node.args]
            return allowed_funcs[node.func.id](*args)
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    result = _eval(tree)
    return mp.mpc(result)


def compare_complex_digits(
    analytic: mp.mpc,
    numeric: mp.mpc,
    required_digits: int,
) -> dict[str, Any]:
    """Compute absolute error, relative error, and matching significant digits."""
    abs_err = abs(analytic - numeric)
    scale = max(abs(analytic), abs(numeric))
    if scale == 0:
        rel_err = abs_err
        matching_digits = 50.0 if abs_err == 0 else float(-mp.log10(abs_err))
        passed = abs_err < mp.mpf(10) ** (-required_digits)
    else:
        rel_err = abs_err / scale
        if rel_err == 0:
            matching_digits = 50.0
        else:
            matching_digits = float(-mp.log10(rel_err))
        # Allow a tiny 0.5-digit rounding tolerance on the final printed digit
        passed = matching_digits >= (required_digits - 0.5)

    return {
        "passed": bool(passed),
        "analytic_re": mp.nstr(analytic.real, 35),
        "analytic_im": mp.nstr(analytic.imag, 35),
        "numeric_re": mp.nstr(numeric.real, 35),
        "numeric_im": mp.nstr(numeric.imag, 35),
        "abs_err": mp.nstr(abs_err, 6),
        "rel_err": mp.nstr(rel_err, 6),
        "matching_digits": round(matching_digits, 2),
        "required_digits": required_digits,
    }


def _render_benchmark_scripts(bench: dict[str, Any]) -> dict[str, Any]:
    """Render SubTropica, AMFlow, and Kira Jinja2 templates with StrictUndefined to verify conventions."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    phys = bench["physics"]
    conv = bench["conventions"]
    target0 = bench["target_integrals"][0]

    n_loops = int(target0.get("override_loop_order", phys["loop_order"]))
    max_ord = int(target0["max_eps_order"])
    amflow_epsorder = max_ord + 2 * n_loops + 2
    recursion_mode = (
        "AMF"
        if (phys["kinematic_region"] != "euclidean" or phys["has_linear_propagators"])
        else "AMF"
    )
    apply_msbar = "EulerGamma" in conv["loop_measure"]

    # Build kinematic rules in CenterDot syntax for SubTropica
    kin_cd = [
        r.replace("^2", "") if False else r
        for r in phys["kinematics_wl"]
    ]
    sub_ctx = {
        "header_comment": f"Benchmark {bench['id']} ({bench['paper']['arxiv']})",
        "family_id": phys["family_id"],
        "loops_wl": "{" + ", ".join(phys["loops"][:n_loops]) + "}",
        "prop_centerdot_wl": "{" + ", ".join(phys["propagators_centerdot_wl"]) + "}",
        "kin_centerdot_wl": "{" + ", ".join(kin_cd) + "}",
        "exponents_list": "{{" + ", ".join(str(x) for x in target0["indices"]) + "}}",
        "order": max_ord,
        "method_polys_and_pairs": target0.get("subtropica_method", "Standard"),
        "normalization_wl": conv.get("subtropica_custom_normalization_wl") or "Automatic",
        "gauge_wl": conv.get("subtropica_gauge_wl"),
        "apply_universal_sign": bool(conv.get("subtropica_apply_universal_sign", True)),
        "rationalize": "Automatic",
        "output_json_wl": f'"out_{bench["id"]}_subtropica.json"',
    }
    sub_rendered = env.get_template("subtropica_eval.wl.j2").render(**sub_ctx)

    num_rules = ", ".join(
        f"{k} -> {v}" for k, v in target0["expected_numeric"]["kin_point"].items()
    )
    j_indices = ", ".join(str(x) for x in target0["indices"])
    from feynall_mcp.encoding import wl_family_symbol

    family_wl = wl_family_symbol(phys["family_id"])
    amf_ctx = {
        "family_wl": family_wl,
        "header_comment": f"Benchmark {bench['id']} ({bench['paper']['arxiv']})",
        "amflow_dir_wl": '"/opt/hep/amflow"',
        "family_id": phys["family_id"],
        "loops_wl": "{" + ", ".join(phys["loops"][:n_loops]) + "}",
        "legs_wl": "{" + ", ".join(phys["external_momenta"]) + "}",
        "conservation_wl": "{" + ", ".join(phys.get("conservation", [])) + "}",
        "replacement_wl": "{" + ", ".join(phys["kinematics_wl"]) + "}",
        "propagators_wl": "{" + ", ".join(phys["propagators_wl"]) + "}",
        "prescriptions_wl": "{" + ", ".join(str(x) for x in phys["prescriptions"][:n_loops]) + "}",
        "cut_wl": "{" + ", ".join(str(x) for x in phys["cut_vector"]) + "}",
        "numeric_wl": "{" + num_rules + "}",
        "targets_wl": "{j[" + family_wl + ", " + j_indices + "]}",
        "precision_digits": max(20, int(target0["expected_numeric"]["precision_digits"])),
        "target_max_eps_order": max_ord,
        "amflow_epsorder": amflow_epsorder,
        "recursion_mode": recursion_mode,
        "de_solver": "CPP",
        "threads": 4,
        "apply_msbar_factor": apply_msbar,
        "output_json_wl": f'"out_{bench["id"]}_amflow.json"',
    }
    amf_rendered = env.get_template("amflow_solve.wl.j2").render(**amf_ctx)

    checks = {
        "subtropica_utf8_header": '$CharacterEncoding = "UTF-8";' in sub_rendered,
        "subtropica_eps_context_bound": "Global`eps = SubTropica`eps;" in sub_rendered,
        "subtropica_timing_instrumented": "AbsoluteTiming[" in sub_rendered,
        "amflow_utf8_header": '$CharacterEncoding = "UTF-8";' in amf_rendered,
        "amflow_epsorder_headroom_enforced": f"Max[{amflow_epsorder}," in amf_rendered,
        "amflow_amf_mode_guard": '"RecursionMode" -> "AMF"' in amf_rendered,
        "amflow_timing_instrumented": "AbsoluteTiming[" in amf_rendered,
        "amflow_epsorder_value": amflow_epsorder,
        "subtropica_universal_sign": -1 if (sum(target0["indices"]) % 2) else 1,
    }
    return {
        "passed": all(v for k, v in checks.items() if isinstance(v, bool)),
        "checks": checks,
    }


def verify_paper_offline(paper_dir: Path) -> dict[str, Any]:
    """Run full offline verification for one published-paper benchmark directory."""
    t0 = time.perf_counter()
    bench_path = paper_dir / "benchmark.json"
    bench = json.loads(bench_path.read_text(encoding="utf-8"))

    # Basic structural contract verification
    required_top = {"schema_version", "id", "title", "paper", "physics", "conventions", "target_integrals"}
    missing = required_top - set(bench.keys())
    if missing:
        raise ValueError(f"{bench_path}: missing required keys {sorted(missing)}")

    # Verify companion WL scripts exist and start with UTF-8 encoding
    wl_files = sorted(paper_dir.glob("*.wl"))
    wl_checks = {}
    for wf in wl_files:
        text = wf.read_text(encoding="utf-8")
        wl_checks[wf.name] = '$CharacterEncoding = "UTF-8";' in text

    # Verify convention & template rendering
    template_report = _render_benchmark_scripts(bench)

    # Verify analytic-vs-numeric 30+ / published-digit agreement via exact mpmath
    target_reports: list[dict[str, Any]] = []
    all_targets_passed = True

    for target in bench["target_integrals"]:
        mpmath_exprs = target["expected_analytic"].get("eps_coefficients_mpmath_expr") or {}
        expected_num = target["expected_numeric"]
        req_digits = int(expected_num["precision_digits"])
        num_coeffs = expected_num["eps_coefficients"]

        order_reports: dict[str, Any] = {}
        target_ok = True
        for ord_key, expr_str in mpmath_exprs.items():
            if ord_key not in num_coeffs:
                continue
            an_val = safe_eval_mpmath(expr_str, dps=60)
            num_entry = num_coeffs[ord_key]
            num_val = mp.mpc(mp.mpf(str(num_entry["re"])), mp.mpf(str(num_entry["im"])))
            cmp = compare_complex_digits(an_val, num_val, req_digits)
            order_reports[ord_key] = cmp
            if not cmp["passed"]:
                target_ok = False

        if not order_reports:
            target_ok = False
        if not target_ok:
            all_targets_passed = False

        target_reports.append({
            "id": target["id"],
            "indices": target["indices"],
            "universal_sign": -1 if (sum(target["indices"]) % 2) else 1,
            "passed": target_ok,
            "orders": order_reports,
        })

    # Optional cross-check with feynall_mcp.conventions when installed
    mcp_conv_ok = True
    try:
        from feynall_mcp.conventions import (
            choose_amflow_recursion_mode,
            compute_amflow_epsorder,
            subtropica_universal_sign,
        )
        t0_int = bench["target_integrals"][0]
        n_loops = int(t0_int.get("override_loop_order", bench["physics"]["loop_order"]))
        assert subtropica_universal_sign(t0_int["indices"]) == (
            -1 if sum(t0_int["indices"]) % 2 else 1
        )
        assert compute_amflow_epsorder(t0_int["max_eps_order"], n_loops) == (
            t0_int["max_eps_order"] + 2 * n_loops + 2
        )
        if bench["physics"]["kinematic_region"] == "physical" or bench["physics"]["has_linear_propagators"]:
            mode = choose_amflow_recursion_mode(
                kinematic_region=bench["physics"]["kinematic_region"],
                has_linear=bench["physics"]["has_linear_propagators"],
            )
            assert mode == "AMF"
    except ImportError:
        pass
    except AssertionError:
        mcp_conv_ok = False

    elapsed = time.perf_counter() - t0
    passed = (
        all_targets_passed
        and template_report["passed"]
        and all(wl_checks.values())
        and mcp_conv_ok
    )
    return {
        "id": bench["id"],
        "title": bench["title"],
        "arxiv": bench["paper"]["arxiv"],
        "passed": passed,
        "timing_sec": round(elapsed, 6),
        "wl_scripts_utf8": wl_checks,
        "template_conventions": template_report,
        "mcp_conventions_ok": mcp_conv_ok,
        "targets": target_reports,
    }


def run_paper_live(paper_dir: Path, wolframscript: str, timeout_sec: int = 600) -> dict[str, Any]:
    """Execute real SubTropica and/or AMFlow Wolfram scripts for Phase-2 1.0x baseline timing."""
    t0 = time.perf_counter()
    bench = json.loads((paper_dir / "benchmark.json").read_text(encoding="utf-8"))
    runs: dict[str, Any] = {}

    for script_name, out_name in (
        ("run_subtropica.wl", "out_subtropica.json"),
        ("run_amflow.wl", "out_amflow.json"),
    ):
        script_path = paper_dir / script_name
        if not script_path.exists():
            continue
        if script_name == "run_amflow.wl" and not os.environ.get("AMFLOW_PATH") and bench['id'] != '04_linear_propagator_hqet':
            runs[script_name] = {"skipped": True, "reason": "AMFLOW_PATH not set"}
            continue
        out_path = paper_dir / out_name
        previous = out_path.stat().st_mtime_ns if out_path.exists() else None
        ts = time.perf_counter()
        proc = subprocess.run(
            [wolframscript, "-file", str(script_path)],
            cwd=str(paper_dir),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        dt = time.perf_counter() - ts
        fresh = out_path.is_file() and out_path.stat().st_mtime_ns != previous
        parsed_out = json.loads(out_path.read_text(encoding="utf-8")) if fresh and proc.returncode == 0 else None
        runs[script_name] = {
            "exit_code": proc.returncode,
            "fresh_output": parsed_out is not None,
            "wall_sec": round(dt, 4),
            "output_json": parsed_out,
            "stderr_tail": proc.stderr[-500:] if proc.stderr else "",
        }

    report = {
        "id": bench["id"],
        "arxiv": bench["paper"]["arxiv"],
        "timing_sec": round(time.perf_counter() - t0, 4),
        "runs": runs,
    }
    if bench['id'] == '04_linear_propagator_hqet':
        # 普通 live 只启动一圈 AMFlow；不能用其退出码认证两圈 J9。
        data = runs.get('run_subtropica.wl', {}).get('output_json')
        companion = data.get('companion_hqet_2loop') if isinstance(data, dict) else None
        status = companion.get('fixed_point_status') if isinstance(companion, dict) else None
        report['j9'] = {'target_verified': False,
                        'status': 'computed_unverified' if status == 'computed_unverified' else 'failed',
                        'reason': '需要单独的 verify_j9.py 双后端固定点报告'}
    return report


def discover_paper_dirs(selected: str | None = None) -> list[Path]:
    dirs = sorted(p for p in PAPERS_DIR.iterdir() if p.is_dir() and (p / "benchmark.json").exists())
    if selected:
        dirs = [d for d in dirs if d.name == selected]
        if not dirs:
            raise SystemExit(f"Benchmark paper not found: {selected!r}")
    return dirs


def _paper_live_completed(paper: dict[str, Any]) -> bool:
    """Return True iff at least one script executed and every non-skipped run produced fresh output."""
    runs = paper.get("runs") or {}
    executed = [run for run in runs.values() if not run.get("skipped")]
    return bool(executed) and all(bool(run.get("fresh_output")) for run in executed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FeynALL Published-Paper Benchmark Runner")
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--paper", default=None, help="Run only one paper slug (e.g. 01_shape_qcd_n11)")
    parser.add_argument("--json-out", default=None, help="Write full JSON benchmark report to path")
    parser.add_argument("--timeout", type=int, default=600, help="Per-script timeout in live mode (seconds)")
    args = parser.parse_args(argv)

    t_all = time.perf_counter()
    paper_dirs = discover_paper_dirs(args.paper)

    if args.mode == "offline":
        results = [verify_paper_offline(d) for d in paper_dirs]
        all_ok = all(r["passed"] for r in results)
        summary = {
            "schema_version": "1.0",
            "mode": "offline",
            "total_papers": len(results),
            "passed_papers": sum(1 for r in results if r["passed"]),
            "all_passed": all_ok,
            "timing_sec": round(time.perf_counter() - t_all, 6),
            "papers": results,
        }
        for r in results:
            status = "PASS" if r["passed"] else "FAIL"
            print(f"[{status}] {r['id']} ({r['arxiv']})  {r['timing_sec']:.4f}s")
            for t in r["targets"]:
                min_dig = min((o["matching_digits"] for o in t["orders"].values()), default=0.0)
                print(
                    f"       - {t['id']}: {'OK' if t['passed'] else 'FAIL'} "
                    f"({len(t['orders'])} eps orders, min_digits={min_dig:.1f}, sign={t['universal_sign']:+d})"
                )
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return 0 if all_ok else 1

    wolframscript = os.environ.get("FEYNALL_WOLFRAMSCRIPT") or shutil.which("wolframscript")
    if not wolframscript:
        print("[ERROR] wolframscript not found on PATH (set FEYNALL_WOLFRAMSCRIPT).", file=sys.stderr)
        return 2

    live_results = [run_paper_live(d, wolframscript, timeout_sec=args.timeout) for d in paper_dirs]
    summary = {
        "schema_version": "1.0",
        "mode": "live",
        "wolframscript": wolframscript,
        "total_papers": len(live_results),
        "timing_sec": round(time.perf_counter() - t_all, 4),
        "papers": live_results,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    # 新输出是作业完成的必要条件，不是物理验证。
    completed = bool(live_results) and all(_paper_live_completed(paper) for paper in live_results)
    if not completed or any(p.get('j9', {}).get('status') == 'failed' for p in live_results):
        return 1
    # 3 表示脚本正常产出，但没有两圈目标的独立证明。
    return 3 if any(p.get('j9', {}).get('target_verified') is False for p in live_results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
