"""Adapt the upstream stdio server at process startup, without editing its files."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from typing import Any

import banana_core as core
import mcp_server as mcp

from imagination import credentials
from imagination.catalog import MODEL, register

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())["version"]
SINGLE = {"banana_plan", "banana_generate", "banana_edit"}
BACKGROUND: ContextVar[str | None] = ContextVar("background", default=None)
_upstream_format = core.resolve_provider_response_format
_upstream_open = core._open_provider_request
_upstream_tools = mcp.tool_definitions
_upstream_call = mcp.call_tool
_upstream_message = mcp.handle_message

# URIs are lookup keys only. Never resolve a caller-supplied path.
_GUIDES = {
    "imagination://guides/workflow": (
        "Imagination workflow",
        "imagination/skills/imagination/SKILL.md",
    ),
    "imagination://guides/visual-brief": (
        "Visual brief and prompts",
        "skills/banana/references/prompt-engineering.md",
    ),
    "imagination://guides/review": (
        "Review and recovery",
        "skills/banana/references/review-and-recovery.md",
    ),
}


def handle_message(message: dict[str, Any]) -> dict[str, Any] | None:
    """Keep the upstream session lifecycle, validation and tool dispatcher."""
    reply = _upstream_message(message)
    if reply is None:
        return None
    method = message.get("method")
    if method == "initialize" and "result" in reply:
        reply["result"]["capabilities"].setdefault("resources", {})
    # Only handle methods that upstream validated but does not implement.
    if reply.get("error", {}).get("code") != -32601:
        return reply
    result: dict[str, Any]
    if method == "resources/list":
        result = {
            "resources": [
                {"name": name, "uri": uri, "mimeType": "text/markdown"}
                for uri, (name, _) in _GUIDES.items()
            ]
        }
    elif method == "resources/templates/list":
        result = {"resourceTemplates": []}
    elif method == "resources/read":
        uri = message.get("params", {}).get("uri")
        if not isinstance(uri, str):
            return mcp._jsonrpc_error(reply["id"], -32602, "Specify a resource URI.")
        if uri not in _GUIDES:
            return mcp._jsonrpc_error(reply["id"], -32002, "Resource not found.")
        try:
            content = (ROOT / _GUIDES[uri][1]).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return mcp._jsonrpc_error(
                reply["id"], -32603, "Cannot read the installed guide."
            )
        result = {
            "contents": [{"uri": uri, "mimeType": "text/markdown", "text": content}]
        }
    else:
        return reply
    return {"jsonrpc": "2.0", "id": reply["id"], "result": result}


def credential() -> str:
    try:
        return credentials.read_key()
    except credentials.CredentialError as exc:
        raise core.BananaError("missing_api_key", str(exc)) from None


def open_request(request: urllib.request.Request, *, timeout: int) -> Any:
    request.add_header("User-Agent", f"Imagination/{VERSION}")
    if (
        request.full_url
        == "https://generativelanguage.googleapis.com/v1beta/interactions"
    ):
        request.add_header("Api-Revision", "2026-05-20")
    return _upstream_open(request, timeout=timeout)


def response_format(**options: Any) -> dict[str, Any]:
    # Upstream fingerprints this object before it issues or consumes an approval.
    result = _upstream_format(**options)
    if (background := BACKGROUND.get()) is not None:
        result["background"] = background
    return result


def tools() -> list[dict[str, Any]]:
    definitions = deepcopy(_upstream_tools())
    for tool in definitions:
        name = tool["name"]
        tool["name"] = name.replace("banana_", "imagination_", 1)
        tool["description"] = tool["description"].replace("banana_", "imagination_")
        props = tool["inputSchema"]["properties"]
        if name == "banana_models":
            props["model"] = {
                "type": "string",
                "minLength": 1,
                "description": "Return one model and its limits. Omit to read the full catalog.",
            }
        elif "model" in props:
            props["model"] = {
                "type": "string",
                "default": MODEL,
                "description": "Use a model ID from imagination_models.",
            }
        if "mime_type" in props:
            props["mime_type"]["enum"] = ["image/jpeg", "image/png"]
        if name in SINGLE:
            props["background"] = {
                "type": "string",
                "enum": ["auto", "opaque", "transparent"],
                "description": "Nano Banana 3 only. Transparent output requires PNG.",
            }
    definitions.append(
        {
            "name": "imagination_status",
            "description": "Report local configuration. Set probe to true for a read-only Google model lookup. No image generation.",
            "inputSchema": {
                "type": "object",
                "properties": {"probe": {"type": "boolean", "default": False}},
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "openWorldHint": True,
            },
        }
    )
    return definitions


def status(probe: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {
        "server": "imagination",
        "version": VERSION,
        "default_model": MODEL,
        "network_called": False,
        "generation_tested": False,
        "billing_verified": False,
        "credential": "unavailable",
    }
    try:
        key = credentials.read_key()
    except credentials.CredentialError:
        return result
    result["credential"] = (
        "environment"
        if os.environ.get("GEMINI_API_KEY", "").strip()
        else "macOS Keychain"
    )
    if not probe:
        return result
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}",
        headers={"x-goog-api-key": key},
    )
    result["network_called"] = True
    result["model_lookup"] = "unverified"
    try:
        with open_request(request, timeout=15) as response:
            data = json.loads(response.read(1024 * 1024))
        if isinstance(data, dict) and data.get("name") == f"models/{MODEL}":
            result["model_lookup"] = "available"
    except urllib.error.HTTPError as exc:
        result["http_status"] = exc.code
        exc.close()
    except (OSError, ValueError, RecursionError):
        result["model_lookup"] = "failed"
    return result


def call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    # The upstream dispatcher validates every argument against tools() first.
    if name == "imagination_models" and "model" in arguments:
        selected, details = core.get_model(arguments["model"])
        return mcp._text_result({"model": selected, **details})
    if name == "imagination_status":
        return mcp._text_result(status(arguments.get("probe", False)))
    name = name.replace("imagination_", "banana_", 1)
    args = dict(arguments)
    if (
        isinstance(args.get("image_size"), str)
        and args["image_size"].strip().lower() == "8k"
    ):
        args["image_size"] = "8K"
    background = args.pop("background", None)
    if background is not None:
        if name not in SINGLE or args.get("model", MODEL) != MODEL:
            raise core.BananaError(
                "unsupported_background", "Select Nano Banana 3 for background control."
            )
        if (
            background == "transparent"
            and args.setdefault("mime_type", "image/png") != "image/png"
        ):
            raise core.BananaError(
                "invalid_background", "Use image/png for a transparent background."
            )
    token = BACKGROUND.set(background)
    try:
        result = _upstream_call(name, args)
    finally:
        BACKGROUND.reset(token)
    if name == "banana_plan" and background:
        item = result["content"][0]
        plan = json.loads(item["text"])
        plan["approval_summary"]["background"] = background
        item["text"] = json.dumps(plan, ensure_ascii=False)
    return result


def configure() -> None:
    # These bindings belong to the dedicated stdio process. The original CLI,
    # Claude plugin and catalog on disk keep their upstream behavior.
    register(core.load_catalog())
    os.environ["BANANA_HOME"] = str(Path.home() / ".imagination")
    os.environ["BANANA_OUTPUT_DIR"] = os.environ.get("IMAGINATION_OUTPUT_DIR") or str(
        Path.home() / "Documents" / "Imagination"
    )
    core.api_key_from_env = credential
    core._open_provider_request = open_request
    core.resolve_provider_response_format = response_format
    mcp.SERVER_NAME, mcp.SERVER_VERSION = "imagination", VERSION
    mcp.tool_definitions = tools
    mcp.call_tool = call
    mcp.handle_message = handle_message


def main() -> int:
    configure()
    if sys.argv[1:] in (["--status"], ["--probe"]):
        report = status(sys.argv[1] == "--probe")
        print(json.dumps(report, indent=2))
        return int(
            report["credential"] == "unavailable"
            or report.get("model_lookup", "available") != "available"
        )
    if len(sys.argv) != 1:
        print(
            "Run server.py with --status, --probe, or no arguments for MCP.",
            file=sys.stderr,
        )
        return 2
    return mcp.main()
