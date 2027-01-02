"""Comprehensive manifest, cross-platform parity, skill, Antigravity, and exporter tests for FeynALL."""

from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - fallback when run under isolated pipx pytest
    yaml = None

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "feynall"
EXPORTER = REPO_ROOT / "scripts" / "export_plugin.py"

EXPECTED_SKILLS = {
    "feynall-setup",
    "feynall-run",
    "feynrules-model",
    "feynarts-feyncalc",
    "ibp-reduction",
    "subtropica-analytic",
    "amflow-numeric",
    "loop-verify-report",
}

OPENAI_CATEGORIES = {
    "Productivity",
    "Creativity",
    "Developer Tools",
    "Business & Operations",
    "Data & Analytics",
    "Communication",
    "Education & Research",
    "Security",
    "Finance",
    "Healthcare",
    "Travel",
    "Entertainment",
    "Other",
}

CLAUDE_RESERVED_MARKETPLACE_NAMES = {
    "claude-code-marketplace",
    "claude-code-plugins",
    "claude-plugins-official",
    "anthropic-marketplace",
    "anthropic-plugins",
    "agent-skills",
    "anthropic-agent-skills",
    "inline",
    "builtin",
    "skills-dir",
    "synced",
    "org",
    "org-provisioned",
    "unknown",
    "constructor",
    "toString",
    "valueOf",
}


def _load_json(path: Path) -> dict:
    assert path.is_file(), f"Missing JSON file: {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_frontmatter(md_path: Path) -> tuple[dict, str]:
    text = md_path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{md_path}: missing opening YAML frontmatter ---"
    parts = text.split("\n---\n", 1)
    assert len(parts) == 2, f"{md_path}: unclosed YAML frontmatter ---"
    fm_raw = parts[0][4:]
    if yaml is not None:
        fm = yaml.safe_load(fm_raw)
    else:
        fm = {}
        for line in fm_raw.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            assert ":" in line, f"{md_path}: invalid frontmatter line: {line!r}"
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    assert isinstance(fm, dict), f"{md_path}: frontmatter must be a YAML mapping"
    return fm, parts[1]


def _relative_luminance(hex_color: str) -> float:
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", hex_color), f"Invalid 6-digit hex color: {hex_color}"
    channels = [int(hex_color[i : i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(hex1: str, hex2: str) -> float:
    l1, l2 = _relative_luminance(hex1), _relative_luminance(hex2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_forbidden_paths_absent():
    assert not (PLUGIN_ROOT / "bin").exists(), "Top-level bin/ breaks claude.ai & Cowork installs"
    assert not (PLUGIN_ROOT / "CLAUDE.md").exists(), "Root CLAUDE.md inside plugin triggers validation warning"
    assert not (PLUGIN_ROOT / "hooks.json").exists(), "Root Agent Plugins 1.1 hooks.json unsupported by Codex"


def test_agent_plugins_v1_0_0_manifest_and_mcp():
    pjson = _load_json(PLUGIN_ROOT / "plugin.json")
    mjson = _load_json(PLUGIN_ROOT / "mcp.json")

    assert pjson["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert mjson["$schema"] == "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"

    allowed_top = {
        "$schema",
        "name",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "extensions",
    }
    assert set(pjson.keys()) <= allowed_top
    assert re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", pjson["name"])
    assert "--" not in pjson["name"] and ".." not in pjson["name"]
    assert 1 <= len(pjson["name"]) <= 64
    assert set(pjson["author"].keys()) <= {"name", "email", "url"}

    assert set(mjson.keys()) == {"$schema", "mcpServers"}
    servers = mjson["mcpServers"]
    assert list(servers.keys()) == ["feynall"], "Default manifest must declare only feynall (no bundled Wolfram Cloud)"

    srv = servers["feynall"]
    assert set(srv.keys()) <= {"type", "command", "args", "env", "cwd"}
    assert "extensions" not in srv, "Per-server extensions in mcp.json are dropped by Codex (#53658)"
    assert srv["type"] == "stdio"
    assert "${" not in srv["command"] and " " not in srv["command"]
    assert "PLUGIN_ROOT" not in srv.get("env", {})
    assert "PLUGIN_DATA" not in srv.get("env", {})
    assert "${PLUGIN_ROOT}" in " ".join(srv.get("args", []))


def test_openai_codex_constraints_and_fallback_manifest():
    pjson = _load_json(PLUGIN_ROOT / "plugin.json")
    codex_fallback = _load_json(PLUGIN_ROOT / ".codex-plugin" / "plugin.json")
    codex_mkt = _load_json(REPO_ROOT / ".agents" / "plugins" / "marketplace.json")

    oai = pjson["extensions"]["com.openai"]
    assert oai["requires_local_executor"] is True
    assert oai["onboardingSkill"].startswith("./")
    assert (PLUGIN_ROOT / oai["onboardingSkill"]).is_file()

    for label, iface in [("extensions.com.openai", oai["interface"]), (".codex-plugin", codex_fallback["interface"])]:
        assert 1 <= len(iface["displayName"]) <= 30, f"{label}: displayName > 30 chars"
        assert "\n" not in iface["displayName"]
        assert 1 <= len(iface["shortDescription"]) <= 30, f"{label}: shortDescription > 30 chars"
        assert "\n" not in iface["shortDescription"]
        assert 1 <= len(iface["longDescription"]) <= 4000
        assert iface["category"] in OPENAI_CATEGORIES
        assert len(iface["capabilities"]) <= 20
        prompts = iface["defaultPrompt"]
        assert 1 <= len(prompts) <= 3
        for pr in prompts:
            assert len(pr) <= 128 and "\n" not in pr and "@" not in pr
        assert _contrast_ratio(iface["brandColor"], "#FFFFFF") >= 2.0
        assert _contrast_ratio(iface["brandColorDark"], "#212121") >= 2.0
        for asset_key in ("composerIcon", "logo"):
            rel = iface[asset_key]
            assert rel.startswith("./")
            assert (PLUGIN_ROOT / rel).is_file()

    assert oai["interface"] == codex_fallback["interface"]
    assert codex_fallback["skills"] == "./skills/"
    assert codex_fallback["mcpServers"] == "./.mcp.json"
    assert "apps" not in codex_fallback

    assert codex_mkt["name"] == "feynall-plugins"
    entry = codex_mkt["plugins"][0]
    assert entry["name"] == "feynall"
    assert entry["source"] == {"source": "local", "path": "./plugins/feynall"}
    assert entry["category"] in OPENAI_CATEGORIES
    assert entry["policy"]["installation"] in {"AVAILABLE", "INSTALLED_BY_DEFAULT", "NOT_AVAILABLE"}


def test_claude_code_and_cowork_manifests():
    cjson = _load_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json")
    cmkt = _load_json(REPO_ROOT / ".claude-plugin" / "marketplace.json")
    dot_mcp = _load_json(PLUGIN_ROOT / ".mcp.json")

    assert cjson["name"] == "feynall"
    assert not cjson["name"].startswith(("claude-", "anthropic-", "anthropics-", "cc-plugin-"))
    assert "engines" not in cjson, "Omit engines for Claude Code v2.0.15-2.1.75 compat"
    assert (PLUGIN_ROOT / cjson["icon"]).is_file()

    assert cmkt["name"] == "feynall-plugins"
    assert cmkt["name"] not in CLAUDE_RESERVED_MARKETPLACE_NAMES
    entry = cmkt["plugins"][0]
    assert entry["name"] == cjson["name"]
    assert entry["source"] == "./plugins/feynall"
    assert entry["strict"] is True
    assert "version" not in entry, "Keep version only in plugin.json to avoid validate warning"

    raw_dot_mcp = (PLUGIN_ROOT / ".mcp.json").read_text(encoding="utf-8")
    assert "${user_config." not in raw_dot_mcp, "Cowork drops MCP servers referencing unset user_config"
    assert list(dot_mcp["mcpServers"].keys()) == ["feynall"]
    srv = dot_mcp["mcpServers"]["feynall"]
    assert srv["command"] == "uv"
    assert "${CLAUDE_PLUGIN_ROOT}" in " ".join(srv["args"])

    # Anthropic directory README >= 40 non-code words + LICENSE
    readme_text = (PLUGIN_ROOT / "README.md").read_text(encoding="utf-8")
    no_code = re.sub(r"```.*?```", "", readme_text, flags=re.DOTALL)
    assert len(re.findall(r"\b\w+\b", no_code)) >= 40
    assert (PLUGIN_ROOT / "LICENSE").read_text(encoding="utf-8").strip()

    # Subagent validation
    agent_path = PLUGIN_ROOT / "agents" / "convention-auditor.md"
    fm, body = _parse_frontmatter(agent_path)
    assert fm["name"] == "convention-auditor"
    assert fm["description"] and body.strip()


def test_cross_manifest_metadata_parity():
    pjson = _load_json(PLUGIN_ROOT / "plugin.json")
    cjson = _load_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json")
    xjson = _load_json(PLUGIN_ROOT / ".codex-plugin" / "plugin.json")
    mjson = _load_json(PLUGIN_ROOT / "mcp.json")
    dmcp = _load_json(PLUGIN_ROOT / ".mcp.json")

    for field in ("name", "version", "description", "author", "homepage", "repository", "license", "keywords"):
        assert pjson[field] == cjson[field] == xjson[field], f"Metadata drift on field '{field}'"

    assert mjson["mcpServers"]["feynall"]["command"] == dmcp["mcpServers"]["feynall"]["command"]
    assert mjson["mcpServers"]["feynall"]["args"][-1] == dmcp["mcpServers"]["feynall"]["args"][-1] == "feynall-mcp"


def test_icon_png_valid_square_512():
    icon_path = PLUGIN_ROOT / "assets" / "icon.png"
    assert icon_path.is_file()
    data = icon_path.read_bytes()
    assert len(data) <= 5 * 1024 * 1024
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "assets/icon.png is not a valid PNG file"
    assert data[12:16] == b"IHDR", "assets/icon.png missing IHDR chunk"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (512, 512)


def test_antigravity_native_files():
    agy_index = _load_json(REPO_ROOT / ".agents" / "plugins.json")
    assert agy_index == {"entries": [{"path": "plugins"}]}
    assert (REPO_ROOT / "plugins" / "feynall" / "plugin.json").is_file()

    mcp_cfg = _load_json(PLUGIN_ROOT / "mcp_config.json")
    srv = mcp_cfg["mcpServers"]["feynall"]
    assert srv["command"] == "uv"
    assert srv["args"] == ["run", "--directory", "./mcp_server", "--locked", "--exact", "feynall-mcp"]
    assert srv["env"]["FEYNALL_CLIENT"] == "antigravity"
    assert "type" not in srv

    rules_file = PLUGIN_ROOT / "rules" / "AGENTS.md"
    assert rules_file.is_file()
    size = rules_file.stat().st_size
    assert 200 < size < 4096, f"Antigravity rules/AGENTS.md must be concise (<4 KB), got {size} bytes"


def test_all_eight_skills_portable_and_complete():
    skills_dir = PLUGIN_ROOT / "skills"
    found = {p.name for p in skills_dir.iterdir() if p.is_dir()}
    assert found == EXPECTED_SKILLS

    for skill_name in sorted(EXPECTED_SKILLS):
        sdir = skills_dir / skill_name
        skill_md = sdir / "SKILL.md"
        assert skill_md.is_file()
        fm, body = _parse_frontmatter(skill_md)

        assert fm["name"] == skill_name
        assert isinstance(fm["description"], str) and 20 <= len(fm["description"]) <= 1024
        assert len(f"feynall:{skill_name}") <= 64, "Combined plugin:skill identity exceeds 64 chars"
        assert body.strip()

        full_text = skill_md.read_text(encoding="utf-8")
        assert "${CLAUDE_SKILL_DIR}" not in full_text, f"{skill_name}: do not hardcode CLAUDE_SKILL_DIR"
        assert "${CLAUDE_PLUGIN_ROOT}" not in full_text, f"{skill_name}: do not hardcode CLAUDE_PLUGIN_ROOT"

        # Every referenced references/*.md must exist
        refs = set(re.findall(r"references/[A-Za-z0-9_.-]+\.md", full_text))
        assert refs, f"{skill_name}: expected at least one progressive-disclosure reference file"
        for ref_rel in refs:
            assert (sdir / ref_rel).is_file(), f"{skill_name}: missing referenced file {ref_rel}"


def test_amflow_bundle_is_source_only_and_path_neutral():
    root = PLUGIN_ROOT / "engines" / "amflow"
    assert (root / "AMFlow.m").is_file()
    assert (root / "diffeq_solver" / "DESolver.m").is_file()
    assert not (root / "DESolver.m").exists()
    assert not (root / "desolver").exists()
    assert not (root / "diffeq_solver" / "desolver").exists()

    patch = _load_json(root / "PATCH_VERSION.json")
    assert patch["upstream_version"] == "2.0"
    assert patch["upstream_license"] == "MIT"
    assert patch["solver_source"] == "diffeq_solver/DESolver.m"
    assert patch["default_solver"] == "MMA"
    assert patch["binary_policy"] == "not distributed; optional local build only"

    amflow = (root / "AMFlow.m").read_text(encoding="utf-8")
    assert '$PackageInfo = {"2.0", "10-July-2026"};' in amflow
    assert '"DESolver" -> "MMA"' in amflow
    assert "@pku.edu.cn" not in amflow

    private_markers = ("/Users/", "/data/home/", "xiao-liu/", "xiao6@", "\\\\wsl.localhost\\")
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in {".m", ".md", ".json"}:
            data = path.read_text(encoding="utf-8")
            assert not any(marker in data for marker in private_markers), path

    expected = {
        "AMFlow.m",
        "diffeq_solver/DESolver.m",
        "LICENSE.md",
        "PATCH_VERSION.json",
        "README.md",
        "README-upstream.md",
        "ibp_interface/Blade/install.m",
        "ibp_interface/Blade/interface.m",
        "ibp_interface/FIRE+LiteRed/install.m",
        "ibp_interface/FIRE+LiteRed/interface.m",
        "ibp_interface/FiniteFlow+LiteRed/install.m",
        "ibp_interface/FiniteFlow+LiteRed/interface.m",
        "ibp_interface/FiniteFlow+LiteRed/sup.m",
        "ibp_interface/Kira/install.m",
        "ibp_interface/Kira/interface.m",
    }
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert actual == expected


def test_export_plugin_converter_end_to_end(tmp_path: Path):
    out_dir = tmp_path / "dist"
    proc = subprocess.run(
        [sys.executable, str(EXPORTER), "--target", "all", "--out", str(out_dir), "--verify", "--zip"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Exporter failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    # Verify pristine per-target isolation
    agy = out_dir / "antigravity" / "feynall"
    assert (agy / "plugin.json").is_file()
    assert (agy / "mcp_config.json").is_file()
    assert (agy / "rules" / "AGENTS.md").is_file()
    assert not (agy / ".claude-plugin").exists()
    assert not (agy / ".mcp.json").exists()

    cdx = out_dir / "codex" / "feynall"
    assert (cdx / "plugin.json").is_file()
    assert (cdx / "mcp.json").is_file()
    assert (cdx / ".codex-plugin" / "plugin.json").is_file()
    assert (out_dir / "codex" / ".agents" / "plugins" / "marketplace.json").is_file()
    assert not (cdx / "mcp_config.json").exists()
    assert not (cdx / "rules").exists()
    assert not (cdx / ".claude-plugin").exists()

    cld = out_dir / "claude" / "feynall"
    assert (cld / ".claude-plugin" / "plugin.json").is_file()
    assert (cld / ".mcp.json").is_file()
    assert (cld / "agents" / "convention-auditor.md").is_file()
    assert (out_dir / "claude" / ".claude-plugin" / "marketplace.json").is_file()
    assert not (cld / "plugin.json").exists()
    assert not (cld / "mcp.json").exists()
    assert not (cld / "mcp_config.json").exists()
    assert not (cld / "rules").exists()

    for plugin in (agy, cdx, cld):
        repair = plugin / "scripts/repair_hyperflint.py"
        assert (plugin / "scripts/build_hyperflint.sh").is_file()
        for script in (repair, plugin / "scripts/build_hyperflint.sh"):
            assert script.read_bytes() == (PLUGIN_ROOT / "scripts" / script.name).read_bytes()
        for manifest in ("mcp.json", ".mcp.json", "mcp_config.json"):
            if (plugin / manifest).is_file():
                launch = _load_json(plugin / manifest)["mcpServers"]["feynall"]
                assert launch["args"][-3:] == ["--locked", "--exact", "feynall-mcp"]
                assert launch["env"]["UV_PROJECT_ENVIRONMENT"] == ".venv"
        runtime = plugin / "mcp_server"
        packages = tomllib.loads((runtime / "uv.lock").read_text(encoding="utf-8"))["package"]
        names = {pkg["name"] for pkg in packages}
        assert {"mcp-types", "pyyaml", "pydantic", "mpmath", "jinja2"} <= names
        assert not names.intersection({"mcp", "cryptography", "pytest", "uvicorn", "starlette"})
        assert all(d["name"] in names for pkg in packages for d in pkg.get("dependencies", []))
        original = tomllib.loads((PLUGIN_ROOT / "mcp_server/uv.lock").read_text(encoding="utf-8"))
        assert all(pkg in original["package"] for pkg in packages if pkg["name"] != "feynall-mcp")
        dry = subprocess.run([sys.executable, str(repair), "--dry-run"], cwd=tmp_path,
                             capture_output=True, text=True, check=True)
        assert _load_json(plugin / "engines/subtropica/PATCH_VERSION.json")["fork_commit"] in dry.stdout

    version = _load_json(PLUGIN_ROOT / "plugin.json")["version"]
    agy_zip = out_dir / "antigravity" / f"feynall-antigravity-v{version}.zip"
    cdx_zip = out_dir / "codex" / f"feynall-codex-v{version}.zip"
    claude_zip = out_dir / "claude" / f"feynall-claude-v{version}.zip"
    assert agy_zip.is_file() and cdx_zip.is_file() and claude_zip.is_file()
    with zipfile.ZipFile(agy_zip, "r") as zf:
        agy_names = set(zf.namelist())
        assert "feynall/plugin.json" in agy_names
        assert "feynall/mcp_config.json" in agy_names
        assert "feynall/rules/AGENTS.md" in agy_names
        assert "feynall/.claude-plugin/plugin.json" not in agy_names
    with zipfile.ZipFile(cdx_zip, "r") as zf:
        cdx_names = set(zf.namelist())
        assert "feynall/plugin.json" in cdx_names
        assert "feynall/mcp.json" in cdx_names
        assert "feynall/.codex-plugin/plugin.json" in cdx_names
        assert "feynall/mcp_config.json" not in cdx_names
    with zipfile.ZipFile(claude_zip, "r") as zf:
        names = set(zf.namelist())
        assert "feynall/.claude-plugin/plugin.json" in names
        assert "feynall/.mcp.json" in names
        assert "feynall/assets/icon.png" in names
        for skill_name in EXPECTED_SKILLS:
            assert f"feynall/skills/{skill_name}/SKILL.md" in names
        assert not any(n.startswith("feynall/bin/") for n in names)
        assert not any(n.startswith("feynall/rules/") for n in names)
        assert "feynall/mcp_config.json" not in names

    scripts = PLUGIN_ROOT / "skills/feynall-run/scripts"
    sources = {"feynall/" + p.relative_to(PLUGIN_ROOT).as_posix() for p in scripts.rglob("*")
               if p.suffix in {".py", ".wl"}}
    for archive in (agy_names, cdx_names, names):
        contents = {n for n in archive if n.startswith("feynall/skills/feynall-run/scripts/")}
        assert contents == sources
        assert "feynall/skills/feynall-run/scripts/run.py" in contents
        for case in ("mass", "vector", "higgs", "magnetic"):
            assert any(n.startswith(f"feynall/skills/feynall-run/scripts/{case}/") for n in contents)

    # Test --print-global-antigravity-mcp output
    snip_proc = subprocess.run(
        [sys.executable, str(EXPORTER), "--print-global-antigravity-mcp"],
        capture_output=True,
        text=True,
        check=True,
    )
    snippet = json.loads(snip_proc.stdout)
    mcp_args = snippet["mcpServers"]["feynall"]["args"]
    dir_idx = mcp_args.index("--directory") + 1
    assert Path(mcp_args[dir_idx]).is_absolute()
    assert mcp_args[dir_idx].endswith("plugins/feynall/mcp_server")
