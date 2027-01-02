"""Local-only MCP transport. Use the official versioned mcp-types wire schemas.

The plugin doesn't run an HTTP/OAuth server. Embedders can still use the full
SDK app via server.mcp. Both transports use the same typed Python handlers.
"""

from __future__ import annotations

import inspect
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from threading import Lock
from typing import Any, get_args

from mcp_types import PROTOCOL_VERSION_META_KEY, SERVER_INFO_META_KEY
from mcp_types.jsonrpc import JSONRPCRequest
from mcp_types.methods import CACHEABLE_METHODS, parse_client_request, serialize_server_result
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, LATEST_HANDSHAKE_VERSION, MODERN_PROTOCOL_VERSIONS
from pydantic import ConfigDict, ValidationError, create_model
from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import to_json, to_jsonable_python

from feynall_mcp import __version__

INFO = {"name": "feynall", "version": __version__}
CAPABILITIES = {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False}}
LOG = logging.getLogger("feynall_mcp")
# The lockfile resolves the last Python 3.10 SDK (2.3) with Pydantic's
# inferred titles. SDK 2.4 on newer interpreters omits that display metadata.
_INFER_TITLES = sys.version_info < (3, 11)


class _Schema(GenerateJsonSchema):
    def field_title_should_be_set(self, schema):
        return False


@cache
def _arguments(handler):
    fields = {p.name: (p.annotation, ... if p.default is p.empty else p.default)
              for p in inspect.signature(handler, eval_str=True).parameters.values()}
    return create_model(handler.__name__ + "Arguments", __config__=ConfigDict(hide_input_in_errors=True), **fields)


@cache
def _input_schema(handler):
    if _INFER_TITLES:
        return _arguments(handler).model_json_schema()
    schema = _arguments(handler).model_json_schema(schema_generator=_Schema)
    schema.pop("title", None)
    return schema


def _tool_schema(handler, hints):
    output = {"type": "object", "additionalProperties": True}
    if _INFER_TITLES:
        output["title"] = handler.__name__ + "DictOutput"
    return {"name": handler.__name__, "description": handler.__doc__, "inputSchema": _input_schema(handler),
            "annotations": hints, "outputSchema": output}


def _call(handler, name, arguments):
    if handler is None:
        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
    try:
        model = _arguments(handler)
        # Some desktop clients send arrays/objects as JSON strings. Keep
        # text and numeric strings intact (in particular strict tolerances).
        args = dict(arguments or {})
        for key, field in model.model_fields.items():
            value = args.get(key)
            if isinstance(value, str) and field.annotation is not str and str not in get_args(field.annotation):
                if value.lstrip().startswith(("[", "{")) or value == "null":
                    try:
                        args[key] = json.loads(value)
                    except ValueError:
                        pass
        result = to_jsonable_python(handler(**dict(model.model_validate(args))), inf_nan_mode="null")
        return {"content": [{"type": "text", "text": to_json(result).decode()}],
                "structuredContent": result, "isError": False}
    except Exception as exc:
        return {"content": [{"type": "text", "text": f"Error executing tool {name}: {exc}"}], "isError": True}


def _read(resources, uri):
    if uri in resources and "{" not in uri:
        text = resources[uri]()
    else:
        for pattern, fn in resources.items():
            prefix, marker, rest = pattern.partition("{")
            if marker and uri.startswith(prefix):
                # Both FeynALL templates end in one validated identifier or /status.
                suffix = rest.split("}", 1)[1]
                if uri.endswith(suffix):
                    text = fn(uri[len(prefix):len(uri) - len(suffix)])
                    break
        else:
            raise ValueError("Unknown resource")
    return {"contents": [{"uri": uri, "mimeType": "application/json", "text": text}]}


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class Session:
    def __init__(self, handlers, annotations, resources, instructions):
        self.tools = {fn.__name__: fn for fn in handlers}
        self.annotations = annotations
        self.resources = resources
        self.instructions = instructions
        self.version = None

    def dispatch(self, method, params):
        if method == "initialize":
            self.version = (params.protocol_version if params.protocol_version in HANDSHAKE_PROTOCOL_VERSIONS
                            else LATEST_HANDSHAKE_VERSION)
            return {"protocolVersion": self.version, "serverInfo": INFO, "instructions": self.instructions,
                    "capabilities": CAPABILITIES}
        if method == "server/discover":
            return {"supportedVersions": list(MODERN_PROTOCOL_VERSIONS), "instructions": self.instructions,
                    "capabilities": CAPABILITIES}
        if method == "ping":
            return {}
        if method == "prompts/list":
            return {"prompts": []}
        if method == "tools/list":
            return {"tools": [_tool_schema(fn, self.annotations[name]) for name, fn in self.tools.items()]}
        if method == "tools/call":
            return _call(self.tools.get(params.name), params.name, params.arguments)
        if method in ("resources/list", "resources/templates/list"):
            template = method == "resources/templates/list"
            return {"resourceTemplates" if template else "resources": [
                {"uriTemplate" if template else "uri": uri, "name": fn.__name__,
                 "description": fn.__doc__, "mimeType": "application/json"}
                for uri, fn in self.resources.items() if ("{" in uri) == template
            ]}
        if method == "resources/read":
            return _read(self.resources, str(params.uri))
        raise KeyError(method)

    def reply(self, req: JSONRPCRequest) -> dict[str, Any]:
        method, params = req.method, req.params or {}
        meta = params.get("_meta", {})
        version = meta.get(PROTOCOL_VERSION_META_KEY) if isinstance(meta, dict) else None
        if version is None:
            if self.version is None and method not in ("initialize", "ping"):
                return _error(req.id, -32002, "Session not initialized")
            version = self.version or LATEST_HANDSHAKE_VERSION
        elif version not in MODERN_PROTOCOL_VERSIONS:
            return _error(req.id, -32602, "Unsupported MCP protocol version")
        try:
            parsed = parse_client_request(method, version, params)
            result = self.dispatch(method, parsed.params)
        except KeyError:
            return _error(req.id, -32601, "Method not found")
        except ValidationError:
            return _error(req.id, -32602, f"Invalid parameters for {method}")
        except ValueError as exc:
            return _error(req.id, -32002 if method == "resources/read" else -32602, str(exc))
        if version in MODERN_PROTOCOL_VERSIONS:
            result.update({"_meta": {SERVER_INFO_META_KEY: INFO}, "resultType": "complete"})
            if method in CACHEABLE_METHODS:
                result.update(cacheScope="private", ttlMs=0)
        wire = serialize_server_result(method, version, result)
        return {"jsonrpc": "2.0", "id": req.id, "result": wire}

    def safe_reply(self, req: JSONRPCRequest) -> dict[str, Any]:
        try:
            return self.reply(req)
        except Exception:
            LOG.exception("MCP request failed: %s", req.method)
            return _error(req.id, -32603, "Internal error")


def serve(handlers, annotations, resources, instructions) -> None:
    """Read one UTF-8 frame per line. Keep ping and job status responsive during long calls."""
    session = Session(handlers, annotations, resources, instructions)
    lock = Lock()
    pending = {}

    def send(response):
        sys.stdout.buffer.write(to_json(response) + b"\n")
        sys.stdout.buffer.flush()

    def work(req):
        response = session.safe_reply(req)
        with lock:
            # A cancelled sync call may finish after a client has reused its ID.
            if req.id in pending and pending[req.id][0] is req:
                del pending[req.id]
                send(response)

    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="mcp") as pool:
        for line in sys.stdin.buffer:
            try:
                data = json.loads(line)
                if (isinstance(data, dict) and "id" not in data and data.get("jsonrpc") == "2.0"
                        and isinstance(data.get("method"), str)):
                    if data.get("method") == "notifications/cancelled":
                        params = data.get("params")
                        key = params.get("requestId") if isinstance(params, dict) else None
                        if type(key) in (str, int):
                            with lock:
                                old = pending.pop(key, None)
                                if old is not None:
                                    old[1].cancel()
                    continue
                req = JSONRPCRequest.model_validate(data)
            except ValidationError:
                with lock:
                    send(_error(None, -32600, "Invalid request"))
                continue
            except (ValueError, RecursionError):
                with lock:
                    send(_error(None, -32700, "Parse error"))
                continue
            with lock:
                if req.id in pending or len(pending) >= 64:
                    send(_error(req.id, -32600, "Duplicate ID or too many pending requests"))
                elif req.method in ("tools/call", "resources/read"):
                    pending[req.id] = (req, pool.submit(work, req))
                else:
                    send(session.safe_reply(req))
