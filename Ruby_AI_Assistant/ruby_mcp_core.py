"""
Ruby MCP Core - tiny zero-dependency MCP stdio server framework
===============================================================
Node.js illama, Python-la mattum MCP server run panna ithu use aagum.
Protocol: JSON-RPC 2.0 over stdin/stdout (newline delimited)

Supports:
  - initialize / notifications/initialized
  - tools/list
  - tools/call
  - ping
"""

from __future__ import annotations

import inspect
import json
import sys
import traceback
from typing import Any, Callable, Dict

PROTOCOL_FALLBACK = "2025-06-18"

_TYPE_MAP = {
    "str": "string",
    "int": "integer",
    "float": "number",
    "bool": "boolean",
    "list": "array",
    "dict": "object",
}


def _log(msg: str) -> None:
    """Logs go to stderr only - stdout is reserved for MCP protocol."""
    sys.stderr.write(f"[ruby-mcp] {msg}\n")
    sys.stderr.flush()


class RubyMCPServer:
    def __init__(self, name: str, version: str = "1.0.0") -> None:
        self.name = name
        self.version = version
        self._tools: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------ tools
    def tool(self, name: str | None = None, description: str | None = None) -> Callable:
        def decorator(fn: Callable) -> Callable:
            tool_name = name or fn.__name__
            doc = (description or inspect.getdoc(fn) or tool_name).strip()
            self._tools[tool_name] = {
                "fn": fn,
                "definition": {
                    "name": tool_name,
                    "description": doc,
                    "inputSchema": self._build_schema(fn),
                },
            }
            return fn

        return decorator

    @staticmethod
    def _build_schema(fn: Callable) -> Dict[str, Any]:
        sig = inspect.signature(fn)
        props: Dict[str, Any] = {}
        required: list[str] = []

        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue
            ann = param.annotation
            # `from __future__ import annotations` makes annotations plain strings
            ann_name = ann if isinstance(ann, str) else getattr(ann, "__name__", "str")
            type_name = _TYPE_MAP.get(ann_name, "string")
            prop: Dict[str, Any] = {"type": type_name}
            if param.default is not inspect.Parameter.empty:
                prop["default"] = param.default
            else:
                required.append(param_name)
            props[param_name] = prop

        schema: Dict[str, Any] = {"type": "object", "properties": props}
        if required:
            schema["required"] = required
        return schema

    # -------------------------------------------------------------- dispatch
    def _handle(self, msg: Dict[str, Any]) -> Dict[str, Any] | None:
        method = msg.get("method", "")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications never get a response
        if msg_id is None and method.startswith("notifications/"):
            return None

        if method == "initialize":
            requested = params.get("protocolVersion") or PROTOCOL_FALLBACK
            return self._ok(msg_id, {
                "protocolVersion": requested,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": self.name, "version": self.version},
            })

        if method == "ping":
            return self._ok(msg_id, {})

        if method == "tools/list":
            return self._ok(msg_id, {"tools": [t["definition"] for t in self._tools.values()]})

        if method == "tools/call":
            tool_name = params.get("name", "")
            args = params.get("arguments") or {}
            entry = self._tools.get(tool_name)
            if entry is None:
                return self._err(msg_id, -32602, f"Unknown tool: {tool_name}")
            try:
                result = entry["fn"](**args)
                text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
                return self._ok(msg_id, {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                })
            except Exception as exc:  # noqa: BLE001 - tool errors must be returned, not crash
                _log(f"tool '{tool_name}' error: {exc}\n{traceback.format_exc()}")
                return self._ok(msg_id, {
                    "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                    "isError": True,
                })

        return self._err(msg_id, -32601, f"Method not found: {method}")

    @staticmethod
    def _ok(msg_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _err(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    # ------------------------------------------------------------------- run
    def run(self) -> None:
        _log(f"{self.name} v{self.version} started ({len(self._tools)} tools)")
        for raw in sys.stdin.buffer:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                _log(f"bad json: {exc}")
                continue

            response = self._handle(msg)
            if response is None:
                continue
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
