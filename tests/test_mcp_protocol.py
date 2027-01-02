"""End-to-end real stdio MCP protocol test starting feynall-mcp and verifying all 19 tools & 5 resources."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

EXPECTED_TOOLS = {
    "env_doctor",
    "profile_manage",
    "project_manage",
    "spec_validate",
    "convert_conventions",
    "generate_script",
    "wolfram_eval_quick",
    "compare_numeric",
    "compare_pysecdec_aux",
    "export_report",
    "submit_job",
    "job_status",
    "job_logs",
    "job_fetch_outputs",
    "job_cancel",
    "pak_canonicalize",
    "mi_cache_lookup",
    "daemon_manage",
    "accel_profile",
}

EXPECTED_STATIC_RESOURCES = {
    "feynall://env/capabilities",
    "feynall://profiles",
    "feynall://accel/status",
}

EXPECTED_RESOURCE_TEMPLATES = {
    "feynall://workspace/{id}/status",
    "feynall://jobs/{job_id}",
}


def _extract_json(call_result) -> dict:
    """Extract JSON dict from an MCP CallToolResult across mcp 1.x/2.x."""
    sc = getattr(call_result, "structured_content", None) or getattr(call_result, "structuredContent", None)
    if isinstance(sc, dict):
        return sc
    texts = [getattr(c, "text", "") for c in call_result.content if getattr(c, "text", "")]
    assert texts, f"Empty tool response: {call_result}"
    return json.loads(texts[0])


@pytest.mark.asyncio
async def test_feynall_mcp_stdio_full_protocol_roundtrip(tmp_path: Path) -> None:
    plugin_root = Path(__file__).resolve().parents[1] / "plugins" / "feynall"
    data_dir = tmp_path / "feynall_data"
    env = dict(os.environ)
    env["FEYNALL_PLUGIN_ROOT"] = str(plugin_root)
    env["FEYNALL_DATA_DIR"] = str(data_dir)
    env["FEYNALL_AUTO_HYPERFLINT"] = "0"  # Never touch a developer's installation in protocol tests.
    env["PYTHONUTF8"] = "1"

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "feynall_mcp.server"],
        cwd=str(plugin_root / "mcp_server"),
        env=env,
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init_res = await session.initialize()
            sinfo = getattr(init_res, "server_info", None) or getattr(init_res, "serverInfo", None)
            assert sinfo is not None and sinfo.name == "feynall"
            assert init_res.instructions is not None
            assert len(init_res.instructions) <= 512
            assert "Tier B" in init_res.instructions

            # 1. Verify all 14 tools registered
            tools_res = await session.list_tools()
            tool_names = {t.name for t in tools_res.tools}
            assert tool_names == EXPECTED_TOOLS

            # 2. Verify all 4 resources (2 static + 2 templates)
            res_list = await session.list_resources()
            static_uris = {str(r.uri) for r in res_list.resources}
            assert EXPECTED_STATIC_RESOURCES.issubset(static_uris)

            tmpl_list = await session.list_resource_templates()
            tmpls = getattr(tmpl_list, "resource_templates", None) or getattr(tmpl_list, "resourceTemplates", [])
            tmpl_uris = {str(getattr(t, "uri_template", None) or getattr(t, "uriTemplate", "")) for t in tmpls}
            assert EXPECTED_RESOURCE_TEMPLATES.issubset(tmpl_uris)

            # 3. Call env_doctor(mode="quick") and profile_manage(action="list")
            doc = _extract_json(await session.call_tool("env_doctor", {"mode": "quick"}))
            assert "host" in doc and "tools" in doc and "recommended_routing" in doc

            profs = _extract_json(await session.call_tool("profile_manage", {"action": "list"}))
            assert "local" in profs["profiles"]

            # 4. Initialize workspace with Chinese folder name (simulating Windows 组会1228.pdf path)
            ws = tmp_path / "程序" / "N11_demo"
            proj = _extract_json(
                await session.call_tool(
                    "project_manage",
                    {"action": "init", "workspace_dir": str(ws), "name": "N11_demo"},
                )
            )
            assert proj["unicode_path_mode"] is True
            assert Path(proj["project_json_path"]).exists()

            # MCP must reject coercible inputs before the comparison tries to read any files.
            for invalid_sigma in (True, "5"):
                rejected = await session.call_tool(
                    "compare_pysecdec_aux", {"workspace_dir": str(ws), "sigma_tolerance": invalid_sigma},
                )
                assert getattr(rejected, "is_error", None) or getattr(rejected, "isError", False)
                assert any("sigma_tolerance" in getattr(item, "text", "") for item in rejected.content)

            # 5. Write amplitude_family.json and validate via spec_validate
            fam_file = ws / "03_amplitude" / "amplitude_family.json"
            fam_file.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "diagram_label": "T6 C2 N11",
                        "families": [
                            {
                                "family_id": "n11fam",
                                "loops": ["k1", "k2"],
                                "external_momenta": ["p", "n"],
                                "kinematics_wl": ["p^2 -> mb^2", "n^2 -> 0", "p*n -> pn"],
                                "mass_dimensions": {"mb": 1, "pn": 2},
                                "propagators_wl": [
                                    "k1^2",
                                    "k2^2",
                                    "(k1 + k2)^2",
                                    "(k2 - p)^2 - mb^2",
                                    "(k1 + p)^2 - mb^2",
                                    "k1*n",
                                    "k2*n",
                                ],
                                "feynman_prescriptions": [1, 1],
                                "cut_vector": [0, 0, 0, 0, 0, 0, 0],
                                "amplitude_terms": [{"indices": [1, 0, 1, 1, 0, 0, 0], "coeff_wl": "1"}],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            val = _extract_json(
                await session.call_tool(
                    "spec_validate",
                    {"schema_type": "amplitude_family", "path": str(fam_file), "workspace_dir": str(ws)},
                )
            )
            assert val["valid"] is True

            # 6. Call convert_conventions (SubTropica + AMFlow) & generate_script
            conv_st = _extract_json(
                await session.call_tool(
                    "convert_conventions",
                    {
                        "family_spec_path": str(fam_file),
                        "source_tool": "feyncalc",
                        "target_tool": "subtropica",
                        "integrals": [[1, 0, 1, 1, 0, 0, 0]],
                        "workspace_dir": str(ws),
                    },
                )
            )
            assert conv_st["sign_factor"] == -1

            gen_amf = _extract_json(
                await session.call_tool(
                    "generate_script",
                    {"stage": "amflow", "workspace_dir": str(ws), "spec_path": str(fam_file)},
                )
            )
            assert gen_amf["ascii_safe_encoded"] is True
            assert Path(gen_amf["entry_script_path"]).exists()

            # 7. Real async job submit -> status -> logs -> fetch_outputs
            demo_py = ws / "05_analytic" / "demo_job.py"
            demo_py.write_text("import json, pathlib; print('demo_done'); pathlib.Path('summary.json').write_text(json.dumps({'status': 'ok'}))\n", encoding="utf-8")
            sub = _extract_json(
                await session.call_tool(
                    "submit_job",
                    {"workspace_dir": str(ws), "stage": "subtropica", "entry_script_or_config": str(demo_py)},
                )
            )
            jid = sub["job_id"]
            st = _extract_json(
                await session.call_tool(
                    "job_status",
                    {"workspace_dir": str(ws), "job_id": jid, "wait_seconds": 10},
                )
            )
            assert st["state"] == "SUCCEEDED"

            logs = _extract_json(await session.call_tool("job_logs", {"workspace_dir": str(ws), "job_id": jid}))
            assert any("demo_done" in ln for ln in logs["lines"])

            fetched = _extract_json(
                await session.call_tool("job_fetch_outputs", {"workspace_dir": str(ws), "job_id": jid})
            )
            assert fetched["checksums_ok"] is True

            # 8. compare_numeric + export_report
            an_file = ws / "05_analytic" / "master_integrals_analytic.json"
            num_file = ws / "05_numeric" / "master_integrals_numeric.json"
            an_file.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "integrals": [
                            {
                                "id": "M1",
                                "indices": [1, 0, 1, 1, 0, 0, 0],
                                "eps_coefficients_symbolic": {"-2": "1/2", "-1": "5/4", "0": "11/8 + 5*Pi^2/12"},
                                "eps_coefficients_mpmath_expr": {"-2": "1/2", "-1": "5/4", "0": "11/8 + 5*pi**2/12"},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            num_file.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "integrals": [
                            {
                                "id": "M1",
                                "indices": [1, 0, 1, 1, 0, 0, 0],
                                "kin_point": {"mb": 1},
                                "eps_coefficients": {
                                    "-2": {"re": "0.50000000000000000000000000000000000", "im": "0"},
                                    "-1": {"re": "1.2500000000000000000000000000000000", "im": "0"},
                                    "0": {"re": "5.48733516712056609118103791661506297", "im": "0"},
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cmp_res = _extract_json(
                await session.call_tool(
                    "compare_numeric",
                    {
                        "analytic_path": str(an_file),
                        "numeric_path": str(num_file),
                        "kin_point": {"mb": 1},
                        "target_digits": 25,
                        "workspace_dir": str(ws),
                    },
                )
            )
            assert cmp_res["passed"] is True
            assert cmp_res["integrals"][0]["min_matching_digits"] >= 25.0

            rep_res = _extract_json(await session.call_tool("export_report", {"workspace_dir": str(ws)}))
            assert len(rep_res["output_files"]) == 3
            assert Path(rep_res["reproduce_script_path"]).exists()

            # 9. Exercise Phase-2 acceleration tools (pak_canonicalize, mi_cache_lookup, daemon_manage, accel_profile)
            pak_res = _extract_json(
                await session.call_tool(
                    "pak_canonicalize",
                    {
                        "family_spec_path": str(fam_file),
                        "integrals": [[1, 0, 1, 1, 0, 0, 0], [1, 0, 0, 0, 0, 0, 0]],
                        "workspace_dir": str(ws),
                    },
                )
            )
            assert pak_res["unique_count"] == 1
            assert pak_res["scaleless_count"] == 1
            ihash = pak_res["unique_representatives"][0]["pak_integral_hash"]

            st_res = _extract_json(
                await session.call_tool(
                    "mi_cache_lookup",
                    {
                        "action": "store",
                        "entry": {
                            "pak_integral_hash": ihash,
                            "pak_sector_hash": pak_res["unique_representatives"][0]["pak_sector_hash"],
                            "family_id": "n11fam",
                            "indices": [1, 0, 1, 1, 0, 0, 0],
                            "eps_order": 0,
                            "analytic_wl": "1/(2*eps^2) + 5/(4*eps) + 11/8 + 5*Pi^2/12",
                            "verified_digits": 35.0,
                        },
                    },
                )
            )
            assert st_res["stored"] is True

            lk_res = _extract_json(
                await session.call_tool("mi_cache_lookup", {"action": "lookup", "pak_hashes": [ihash]})
            )
            assert ihash in lk_res["mi_cache_hits"]

            dm_res = _extract_json(await session.call_tool("daemon_manage", {"action": "status"}))
            assert dm_res["daemon"] == "polymake"

            ap_res = _extract_json(
                await session.call_tool("accel_profile", {"action": "configure", "mode": "max", "workspace_dir": str(ws)})
            )
            assert ap_res["accel"]["mode"] == "max"
            assert ap_res["accel"]["subtropica_channel"] == "feynall-fast"

            # 10. Read all 5 MCP resources
            r_cap = await session.read_resource("feynall://env/capabilities")
            assert "host" in r_cap.contents[0].text
            r_prof = await session.read_resource("feynall://profiles")
            assert "local" in r_prof.contents[0].text
            r_acc = await session.read_resource("feynall://accel/status")
            assert "fork_registry" in r_acc.contents[0].text
            r_ws = await session.read_resource("feynall://workspace/N11_demo/status")
            assert "N11_demo" in r_ws.contents[0].text
            r_job = await session.read_resource(f"feynall://jobs/{jid}")
            assert jid in r_job.contents[0].text


@pytest.mark.asyncio
async def test_feynall_mcp_console_entrypoint_antigravity_zero_env(tmp_path: Path) -> None:
    """Verify the installed `feynall-mcp` entrypoint works with zero PLUGIN_ROOT env vars (Antigravity mode)."""
    plugin_root = Path(__file__).resolve().parents[1] / "plugins" / "feynall"
    entrypoint = Path(sys.executable).parent / "feynall-mcp"
    assert entrypoint.exists(), f"Console entrypoint missing: {entrypoint}"

    env = dict(os.environ)
    for k in ("FEYNALL_PLUGIN_ROOT", "PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
        env.pop(k, None)
    env["FEYNALL_DATA_DIR"] = str(tmp_path / "agy_data")
    env["FEYNALL_AUTO_HYPERFLINT"] = "0"
    env["FEYNALL_CLIENT"] = "antigravity"

    server_params = StdioServerParameters(
        command=str(entrypoint),
        args=[],
        cwd=str(plugin_root / "mcp_server"),
        env=env,
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            # Test wolfram_eval_quick saves reproducible .wl even if Mathematica is absent on CI box
            ws = tmp_path / "agy_ws"
            ws.mkdir()
            ev = _extract_json(
                await session.call_tool(
                    "wolfram_eval_quick",
                    {"workspace_dir": str(ws), "code": "Print[1 + 1];", "timeout_sec": 5},
                )
            )
            assert Path(ev["saved_script_path"]).exists()
            assert '$CharacterEncoding = "UTF-8";' in Path(ev["saved_script_path"]).read_text(encoding="utf-8")

