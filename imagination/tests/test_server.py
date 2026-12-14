"""Offline contract tests for the actual upstream MCP dispatcher and Imagination."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from copy import deepcopy
from email.message import Message
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

from tests._support import PNG_1X1, FakeResponse, completed_response

import banana_core as core
import mcp_server as mcp

from imagination import bridge, credentials
from imagination.catalog import MODEL, register
from tests.test_models_and_plans import brief_for_references, supplied_visual_brief

FIXTURE = "local-test-fixture"
OLDER = "gemini-nano-banana-2.1"


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Restore every hook so the original suite can run in the same interpreter.
        env = patch.dict(os.environ, {"GEMINI_API_KEY": FIXTURE})
        env.start()
        cls.addClassCleanup(env.stop)
        for module, names in [
            (
                core,
                [
                    "api_key_from_env",
                    "_open_provider_request",
                    "resolve_provider_response_format",
                ],
            ),
            (
                mcp,
                [
                    "SERVER_NAME",
                    "SERVER_VERSION",
                    "tool_definitions",
                    "call_tool",
                    "handle_message",
                ],
            ),
        ]:
            for name in names:
                cls.addClassCleanup(setattr, module, name, getattr(module, name))
        core.load_catalog.cache_clear()
        cls.addClassCleanup(core.load_catalog.cache_clear)
        bridge.configure()

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve()
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "BANANA_HOME": str(self.path / "state"),
                    "BANANA_OUTPUT_DIR": str(self.path / "out"),
                },
            )
        )
        self.transport: Mock = self.enterContext(patch.object(bridge, "_upstream_open"))
        self.transport.side_effect = AssertionError("Unexpected network call")
        self.session = mcp.McpSession()
        init = self.rpc("initialize", {"protocolVersion": "2025-11-25"})
        self.assertEqual(init["serverInfo"]["name"], "imagination")
        self.session.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        msg = self.session.handle(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )
        assert msg is not None
        self.assertNotIn("error", msg)
        result: dict[str, Any] = msg["result"]
        return result

    def invoke(
        self, tool: str, expected_error: str | None = None, **args: Any
    ) -> dict[str, Any]:
        result = self.rpc(
            "tools/call", {"name": "imagination_" + tool, "arguments": args}
        )
        self.assertNotIn(FIXTURE, json.dumps(result))
        self.content = result["content"]
        data: dict[str, Any] = json.loads(self.content[0]["text"])
        self.assertEqual(
            result["isError"], expected_error is not None, data.get("message")
        )
        self.assertEqual(data.get("code"), expected_error)
        return data

    def allow_fixture(self, mime: str = "image/jpeg") -> None:
        self.transport.side_effect = None
        self.transport.return_value = FakeResponse(
            {**completed_response(mime_type=mime), "model": MODEL}
        )

    def test_read_only_guides(self) -> None:
        self.assertEqual(
            self.rpc("resources/templates/list", {}), {"resourceTemplates": []}
        )
        guides = self.rpc("resources/list", {})["resources"]
        self.assertEqual(len(guides), 3)
        for guide in guides:
            item = self.rpc("resources/read", {"uri": guide["uri"]})["contents"][0]
            self.assertEqual(item["mimeType"], "text/markdown")
            self.assertIn("# ", item["text"])
        for uri in (
            "file:///etc/hosts",
            "imagination://guides/../../credentials.py",
            None,
        ):
            reply = self.session.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "resources/read",
                    "params": {"uri": uri},
                }
            )
            assert reply
            self.assertEqual(reply["error"]["code"], -32602 if uri is None else -32002)
        fresh = mcp.McpSession()
        response = fresh.handle({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
        assert response
        self.assertIn("error", response)
        self.transport.assert_not_called()

    def test_schema_and_catalog(self) -> None:
        definitions = self.rpc("tools/list", {})["tools"]
        self.assertEqual(
            {d["name"] for d in definitions},
            {
                "imagination_" + s
                for s in (
                    "models",
                    "status",
                    "plan",
                    "generate",
                    "edit",
                    "portfolio_plan",
                    "portfolio_generate",
                    "typeset",
                )
            },
        )
        c = self.invoke("models")
        self.assertEqual(c["default_model"], MODEL)
        self.assertIn(MODEL, c["api_profiles"]["interactions"]["supported_models"])
        self.assertEqual(len(c["models"][MODEL]["aspect_ratios"]), 14)
        self.assertIn(OLDER, c["models"])
        self.assertEqual(c["models"][OLDER]["verified_on"], c["upstream_verified_on"])
        self.assertEqual(
            self.invoke("models", model=MODEL), {"model": MODEL, **c["models"][MODEL]}
        )
        self.invoke("models", "unsupported_model", model="unavailable")
        with self.assertRaisesRegex(RuntimeError, "Upstream"):
            register(deepcopy(c))
        self.invoke("plan", "invalid_arguments", prompt="a cup", api_key="unwanted")
        self.invoke("plan", "unsupported_model", prompt="a cup", model="nano-banana-3")

    def test_sizes_prices_and_limits(self) -> None:
        for size, rate in [
            ("1K", 0.0336),
            ("2K", 0.0504),
            ("4K", 0.113),
            ("8K", 0.3402),
        ]:
            p = self.invoke(
                "plan",
                prompt="A white cup",
                image_size=size.lower(),
                aspect_ratio="3:4",
            )
            self.assertFalse(p["network_called"])
            self.assertEqual(p["model"], MODEL)
            self.assertEqual(
                p["provider_response_format"],
                {
                    "type": "image",
                    "image_size": size,
                    "aspect_ratio": "3:4",
                    "mime_type": "image/jpeg",
                },
            )
            self.assertEqual(p["estimated_image_output_usd"], rate)
        self.assertEqual(core.estimate_image_cost(MODEL, "8K", batch=True), 0.1701)
        self.invoke("plan", "unsupported_image_size", prompt="a cup", image_size="512")
        self.invoke(
            "plan",
            "unsupported_image_size",
            prompt="a cup",
            model=OLDER,
            image_size="8K",
        )
        self.invoke(
            "plan",
            "unsupported_output_type",
            prompt="a cup",
            model=OLDER,
            mime_type="image/png",
        )
        self.invoke(
            "plan", "unsupported_aspect_ratio", prompt="a cup", aspect_ratio="4:7"
        )
        self.invoke(
            "plan",
            "unsupported_background",
            prompt="a cup",
            model=OLDER,
            background="opaque",
        )
        self.invoke(
            "plan",
            "invalid_background",
            prompt="a cup",
            background="transparent",
            mime_type="image/jpeg",
        )
        self.assertNotIn(
            "background",
            self.invoke("plan", prompt="a cup")["provider_response_format"],
        )
        self.transport.assert_not_called()

    def test_png_exact_plan_redaction_and_single_use(self) -> None:
        args: dict[str, Any] = dict(
            prompt="One blue cup",
            image_size="8K",
            background="transparent",
            thinking_level="high",
        )
        plan = self.invoke("plan", **args)
        self.assertEqual(plan["approval_summary"]["background"], "transparent")
        self.assertEqual(plan["output_mime_type"], "image/png")
        args["approval_id"] = plan["approval_id"]
        for delta in (
            {"image_size": "2K"},
            {"background": "opaque", "mime_type": "image/png"},
            {"prompt": "Two cups"},
        ):
            self.invoke("generate", "plan_mismatch", **{**args, **delta})
        self.transport.assert_not_called()
        self.allow_fixture("image/png")
        result = self.invoke("generate", **args)
        self.transport.assert_called_once()
        req = self.transport.call_args.args[0]
        self.assertEqual(
            req.full_url,
            "https://generativelanguage.googleapis.com/v1beta/interactions",
        )
        self.assertEqual(req.get_header("X-goog-api-key"), FIXTURE)
        self.assertEqual(req.get_header("Api-revision"), "2026-05-20")
        payload = json.loads(req.data)
        self.assertFalse(payload["store"])
        self.assertEqual(payload["model"], MODEL)
        self.assertEqual(payload["response_format"], plan["provider_response_format"])
        self.assertEqual(payload["generation_config"]["thinking_level"], "high")
        self.assertEqual(self.content[-1]["mimeType"], "image/png")
        artifact = result["artifacts"][0]
        self.assertEqual(Path(artifact["path"]).read_bytes(), PNG_1X1)
        meta = Path(artifact["metadata_path"]).read_text()
        self.assertNotIn(FIXTURE, meta)
        self.assertEqual(json.loads(meta)["brief_sha256"], plan["brief_sha256"])
        self.invoke("generate", "approval_already_used", **args)
        self.transport.assert_called_once()

    def test_edit_binds_user_references(self) -> None:
        photo = self.path / "private.png"
        photo.write_bytes(PNG_1X1)
        refs = [
            dict(
                path=str(photo),
                disclosure_alias="cup",
                role="object",
                purpose="Keep shape",
            )
        ]
        args: dict[str, Any] = dict(
            prompt="Make it blue",
            references=refs,
            visual_brief=brief_for_references(refs),
        )
        p = self.invoke("plan", operation="edit", **args)
        self.assertNotIn(str(photo), json.dumps(p))
        photo.write_bytes(PNG_1X1 + b"modified")
        self.invoke("edit", "plan_mismatch", approval_id=p["approval_id"], **args)
        self.transport.assert_not_called()
        photo.write_bytes(PNG_1X1)
        self.allow_fixture()
        self.invoke("edit", approval_id=p["approval_id"], **args)
        payload = json.loads(self.transport.call_args.args[0].data)
        self.assertEqual(payload["input"][-1]["type"], "image")
        self.assertEqual(payload["model"], MODEL)

    def test_character_and_object_limits(self) -> None:
        path = self.path / "ref.png"
        path.write_bytes(PNG_1X1)

        def item(role: str, i: int) -> dict[str, Any]:
            return dict(
                path=str(path),
                disclosure_alias=f"view {i}",
                role=role,
                purpose="Keep shape",
            )

        refs = [item("character", i) for i in range(4)] + [
            item("object", i + 4) for i in range(10)
        ]
        brief = brief_for_references(refs)
        for ref in brief["references"][:4]:
            ref["authority"]["identity_or_likeness"] = "affirmed"
        self.assertEqual(
            self.invoke("plan", prompt="A group", references=refs, visual_brief=brief)[
                "reference_count"
            ],
            14,
        )
        for role, n in (("character", 5), ("object", 11), ("style", 1)):
            self.invoke(
                "plan",
                f"too_many_{role}_references",
                prompt="A group",
                references=[item(role, i) for i in range(n)],
            )

    def test_portfolio_and_legacy_model(self) -> None:
        args: dict[str, Any] = dict(
            prompts=["A cup"],
            models=[MODEL, OLDER],
            visual_brief=supplied_visual_brief(),
        )
        p = self.invoke("portfolio_plan", **args)
        self.assertEqual(p["request_count"], 2)
        self.assertEqual(
            self.invoke("plan", prompt="A cup", model=OLDER)["model"], OLDER
        )
        self.invoke(
            "portfolio_plan",
            "unsupported_image_size",
            image_size="8K",
            **{**args, "visual_brief": supplied_visual_brief(image_size="8K")},
        )

    def test_stored_continuation_and_grounding(self) -> None:
        args: dict[str, Any] = dict(
            prompt="New light",
            previous_interaction_id="turn1",
            visual_brief=supplied_visual_brief(),
        )
        self.invoke(
            "plan", "continuation_requires_storage", operation="continue", **args
        )
        args.update(store=True, web_search=True, image_search=True)
        p = self.invoke("plan", operation="continue", **args)
        self.assertEqual(p["search_provider_retention_days"], 30)
        self.allow_fixture()
        self.invoke("generate", approval_id=p["approval_id"], **args)
        payload = json.loads(self.transport.call_args.args[0].data)
        self.assertEqual(payload["previous_interaction_id"], "turn1")
        self.assertEqual(
            payload["tools"][0]["search_types"], ["web_search", "image_search"]
        )

    def test_failed_call_is_not_retried(self) -> None:
        p = self.invoke("plan", prompt="A cup")
        args: dict[str, Any] = dict(prompt="A cup", approval_id=p["approval_id"])
        self.transport.side_effect = urllib.error.HTTPError(
            "https://example.invalid",
            403,
            FIXTURE,
            Message(),
            io.BytesIO(FIXTURE.encode()),
        )
        failed = self.rpc(
            "tools/call", {"name": "imagination_generate", "arguments": args}
        )
        self.assertTrue(failed["isError"])
        self.assertNotIn(FIXTURE, json.dumps(failed))
        self.invoke("generate", "approval_already_used", **args)
        self.transport.assert_called_once()

    def test_model_switch_requires_new_approval(self) -> None:
        plan = self.invoke("plan", prompt="One cup")
        self.invoke(
            "generate",
            "plan_mismatch",
            model=OLDER,
            prompt="One cup",
            approval_id=plan["approval_id"],
        )
        self.transport.assert_not_called()

    def test_credentials_stay_in_the_right_account(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": FIXTURE}):
            with patch.object(
                credentials,
                "_security",
                side_effect=credentials.CredentialError("absent"),
            ):
                self.assertEqual(self.invoke("status")["credential"], "unavailable")
        with patch.object(credentials, "_security") as security:
            security.return_value.SecKeychainAddGenericPassword.return_value = -25299
            with self.assertRaisesRegex(
                credentials.CredentialError, "already has a key"
            ):
                credentials.add_key(FIXTURE)
            with self.assertRaises(credentials.CredentialError):
                credentials.add_key("invalid\nheader")
            security.return_value.SecKeychainAddGenericPassword.assert_called_once()

    def test_status_with_and_without_credential(self) -> None:
        self.assertEqual(self.invoke("status")["credential"], "environment")
        with patch.object(
            credentials, "read_key", side_effect=credentials.CredentialError("absent")
        ):
            self.assertEqual(
                self.invoke("status", probe=True)["credential"], "unavailable"
            )
            self.invoke("plan", prompt="A cup")
        self.transport.assert_not_called()
        self.transport.side_effect = None
        self.transport.return_value = FakeResponse({"name": "models/" + MODEL})
        self.assertEqual(self.invoke("status", probe=True)["model_lookup"], "available")
        request = self.transport.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertNotIn(FIXTURE, request.full_url)
        self.transport.side_effect = urllib.error.HTTPError(
            "https://example.invalid",
            403,
            FIXTURE,
            Message(),
            io.BytesIO(FIXTURE.encode()),
        )
        self.assertEqual(self.invoke("status", probe=True)["http_status"], 403)

    def test_plugin_stdio_with_manifest_arguments(self) -> None:
        config = json.loads((bridge.ROOT / "imagination/mcp.json").read_text())[
            "mcpServers"
        ]["imagination"]
        messages: list[dict[str, Any]] = [
            {
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            },
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
        ]
        data = "".join(json.dumps({"jsonrpc": "2.0", **msg}) + "\n" for msg in messages)
        result = subprocess.run(
            [sys.executable, *config["args"]],
            input=data,
            cwd=bridge.ROOT / config["cwd"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(rows[0]["result"]["serverInfo"]["name"], "imagination")
        self.assertEqual(len(rows[1]["result"]["tools"]), 8)
        self.assertNotIn(FIXTURE, result.stderr + result.stdout)
