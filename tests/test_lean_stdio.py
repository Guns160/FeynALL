"""Pin the public SDK contract while the local server uses only its wire types."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from mcp_types.jsonrpc import JSONRPCRequest

from feynall_mcp import server, stdio


def session():
    return stdio.Session(server._tools, server._tool_annotations, server._resources, server.SERVER_INSTRUCTIONS)


def request(client, method, params=None, modern=False):
    if modern:
        params = {**(params or {}), "_meta": {
            stdio.PROTOCOL_VERSION_META_KEY: "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"}}}
    frame = JSONRPCRequest(jsonrpc="2.0", id="client-42", method=method, params=params)
    result = client.reply(frame)
    assert result["id"] == "client-42"
    return result


def initialize(client, version="2025-11-25"):
    params = {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}
    return request(client, "initialize", params)["result"]


@pytest.mark.parametrize("version", ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"])
def test_versioned_protocol_and_all_resource_schemas(version, tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path))
    client = session()
    modern = version == "2026-07-28"

    def call(method, params=None):
        response = request(client, method, params, modern)["result"]
        if modern:
            assert response["_meta"][stdio.SERVER_INFO_META_KEY]["name"] == "feynall"
            assert response["resultType"] == "complete"
            if method in stdio.CACHEABLE_METHODS:
                assert response["cacheScope"] == "private" and response["ttlMs"] == 0
        return response

    if modern:
        assert version in call("server/discover")["supportedVersions"]
    else:
        assert initialize(client, version)["protocolVersion"] == version
        assert call("ping") == {}
    tools = call("tools/list")["tools"]
    assert len(tools) == 19 and {t["name"] for t in tools} == set(client.tools)
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
    assert len(call("resources/list")["resources"]) == 3
    assert len(call("resources/templates/list")["resourceTemplates"]) == 2
    contents, = call("resources/read", {"uri": "feynall://profiles"})["contents"]
    assert json.loads(contents["text"])["default_profile"] == "local"
    missing, = call("resources/read", {"uri": "feynall://jobs/nonexistent"})["contents"]
    assert "error" in json.loads(missing["text"])
    out = call("tools/call", {"name": "profile_manage", "arguments": {"action": "list"}})
    assert json.loads(out["content"][0]["text"])["default_profile"] == "local"


def test_sdk_parity_for_every_tool():
    sdk = server.mcp._tool_manager._tools
    client = session()
    initialize(client)
    actual = request(client, "tools/list")["result"]["tools"]
    assert {t["name"] for t in actual} == set(sdk)
    for tool in actual:
        original = sdk[tool["name"]]
        assert tool["inputSchema"] == original.parameters
        assert tool["outputSchema"] == original.output_schema
        assert tool["annotations"] == original.annotations.model_dump(by_alias=True, exclude_none=True)
        assert tool["description"] == original.description


def test_desktop_nested_json_and_strict_validation():
    def handler(text: str, options: dict, values: list[int]):
        return {"text": text, "options": options, "values": values}

    response = stdio._call(handler, "test", {"text": "[42]", "values": "[0,1]", "options": '{"a":2}'})
    assert response["structuredContent"] == {"text": "[42]", "values": [0, 1], "options": {"a": 2}}
    assert json.loads(response["content"][0]["text"]) == response["structuredContent"]
    client = session()
    assert "error" in request(client, "tools/call", {"name": "job_cancel"})
    assert initialize(client, "unknown")["protocolVersion"] == stdio.LATEST_HANDSHAKE_VERSION
    assert request(client, "arbitrary/handler")["error"]["code"] == -32601
    assert request(client, "tools/call", {"arguments": {}})["error"]["code"] == -32602
    assert request(client, "tools/call", {"name": "_get_mcp"})["result"]["isError"]
    for value in [True, "5", "sensitive-test-value"]:
        args = {"name": "compare_pysecdec_aux", "arguments": {"workspace_dir": ".", "sigma_tolerance": value}}
        result = request(client, "tools/call", args)["result"]
        assert result["isError"]
        assert "sensitive-test-value" not in result["content"][0]["text"]


def test_corrupt_input_does_not_break_stdio_or_import_full_sdk(tmp_path):
    src = Path(server.__file__).resolve().parents[1]
    code = """
import sys
from feynall_mcp import server
server.main()
assert not {'mcp', 'starlette', 'uvicorn', 'cryptography', 'httpx', 'httpx2'} & sys.modules.keys()
"""
    env = dict(os.environ, PYTHONPATH=str(src), FEYNALL_DATA_DIR=str(tmp_path), FEYNALL_AUTO_HYPERFLINT="0")
    frames = [
        b"\xff", b"[]", b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":42}}',
        b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
    ]
    proc = subprocess.run([sys.executable, "-c", code], env=env, input=b"\n".join(frames) + b"\n",
                          check=True, timeout=20, capture_output=True)
    malformed, invalid, pong = map(json.loads, proc.stdout.splitlines())
    assert malformed["error"]["code"] == -32700
    assert invalid["error"]["code"] == -32600
    assert pong == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_cancelled_call_cannot_swallow_reused_id_or_block_ping(monkeypatch):
    started, release = Event(), Event()

    def slow():
        started.set()
        assert release.wait(5)
        return {"finished": True}

    def frames():
        yield b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25",' \
              b'"capabilities":{},"clientInfo":{"name":"client","version":"1"}}}'
        yield b'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"slow"}}'
        assert started.wait(5)
        yield b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":2}}'
        yield b'{"jsonrpc":"2.0","id":2,"method":"ping"}'
        release.set()

    stream = BytesIO()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdin", SimpleNamespace(buffer=frames()))
        patch.setattr(sys, "stdout", SimpleNamespace(buffer=stream))
        stdio.serve([slow], {"slow": {}}, {}, "")
    init, pong = map(json.loads, stream.getvalue().splitlines())
    assert init["id"] == 1 and pong == {"jsonrpc": "2.0", "id": 2, "result": {}}
