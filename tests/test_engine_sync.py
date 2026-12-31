"""Tests for single-source engine bundle sync & integrity verification (Issue #11)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import sync_engines  # noqa: E402


def test_sync_engines_check_passes_for_bundled_engines() -> None:
    assert sync_engines.check_export_inventory_alignment() == []
    for engine in ("subtropica", "amflow"):
        assert sync_engines.check_engine(engine) == []


def test_patch_version_records_single_source_fork_metadata() -> None:
    for engine in ("subtropica", "amflow"):
        pv_path = REPO_ROOT / "plugins" / "feynall" / "engines" / engine / "PATCH_VERSION.json"
        meta = json.loads(pv_path.read_text(encoding="utf-8"))
        assert meta["fork_branch"] == "feynall"
        assert meta["fork_tag"].startswith("feynall-v")
        assert len(meta["fork_commit"]) == 40
        assert len(meta["upstream_commit"]) == 40
        assert meta["sync_tool"] == "scripts/sync_engines.py"
        assert isinstance(meta["file_sha256"], dict)
        assert set(meta["file_sha256"].keys()) == set(sync_engines.ENGINE_SPECS[engine]["synced_files"].keys())


def test_check_engine_detects_sha256_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_engines = tmp_path / "engines"
    shutil.copytree(REPO_ROOT / "plugins" / "feynall" / "engines", fake_engines)
    monkeypatch.setattr(sync_engines, "ENGINES_ROOT", fake_engines)

    assert sync_engines.check_engine("subtropica") == []
    target = fake_engines / "subtropica" / "mzv.wl"
    target.write_text(target.read_text(encoding="utf-8") + "\n(* drift *)\n", encoding="utf-8")

    errors = sync_engines.check_engine("subtropica")
    assert any("SHA-256 drift in mzv.wl" in err for err in errors)


def test_check_engine_rejects_binaries_and_cc_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_engines = tmp_path / "engines"
    shutil.copytree(REPO_ROOT / "plugins" / "feynall" / "engines", fake_engines)
    monkeypatch.setattr(sync_engines, "ENGINES_ROOT", fake_engines)

    (fake_engines / "amflow" / "diffeq_solver" / "desolver").write_bytes(b"\x7fELF")
    (fake_engines / "subtropica" / "library-bundled").mkdir()
    (fake_engines / "subtropica" / "library-bundled" / "entry.json").write_text("{}", encoding="utf-8")

    amf_errors = sync_engines.check_engine("amflow")
    st_errors = sync_engines.check_engine("subtropica")
    assert any("Forbidden binary" in err or "Unexpected extra file" in err for err in amf_errors)
    assert any("library-bundled" in err for err in st_errors)
