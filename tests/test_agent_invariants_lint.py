"""Negative-proof tests for the repository-level agent invariant lint."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_agent_invariants as lint


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class AgentInvariantLintTest(unittest.TestCase):
    def isolated(self):
        return tempfile.TemporaryDirectory()

    def test_markdown_link_check_fails_on_a_dead_local_link(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(root, "docs/guide.md", "[missing](./missing.md)\n")
            violations = lint.check_markdown_links(root)
        self.assertTrue(violations)
        self.assertIn("missing.md", violations[0])
        self.assertIn("Repair the path", violations[0])

    def test_route_authentication_fails_on_an_unprotected_post_route(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/api/routes.py",
                "from fastapi import APIRouter\n"
                "router = APIRouter()\n"
                "@router.post('/api/v1/private')\n"
                "async def insecure():\n"
                "    return {}\n",
            )
            violations = lint.check_route_authentication(root)
        self.assertTrue(violations)
        self.assertIn("no authenticated dependency", violations[0])
        self.assertIn("Depends(get_current_user)", violations[0])

    def test_route_authentication_accepts_a_current_user_dependency(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/api/routes.py",
                "from fastapi import APIRouter, Depends\n"
                "router = APIRouter()\n"
                "@router.post('/api/v1/private')\n"
                "async def secure(user = Depends(get_current_user)):\n"
                "    return {}\n",
            )
            self.assertEqual(lint.check_route_authentication(root), [])

    def test_sensitive_query_check_fails_on_a_new_signature_query_parameter(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/api/routes.py",
                "from fastapi import Query\n"
                "async def endpoint(signature: str = Query(default='')):\n"
                "    return {}\n",
            )
            violations = lint.check_sensitive_query_parameters(root)
        self.assertTrue(violations)
        self.assertIn("URL query string", violations[0])
        self.assertIn("headers or a request body", violations[0])

    def test_sensitive_query_check_accepts_the_current_websocket_legacy_boundary(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/chat/ws_handler.py",
                "from fastapi import Query\n"
                "async def handle_chat(token: str = Query(default=''), ticket: str = Query(default='')):\n"
                "    return {}\n",
            )
            self.assertEqual(lint.check_sensitive_query_parameters(root), [])

    def test_sensitive_query_check_accepts_the_current_invite_status_legacy_boundary(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/api/invites_agent.py",
                "from fastapi import Query\n"
                "async def agent_register_status(nonce: str = Query(default=''), signature: str = Query(default='')):\n"
                "    return {}\n",
            )
            self.assertEqual(lint.check_sensitive_query_parameters(root), [])

    def test_sensitive_query_check_fails_on_an_extra_credential_next_to_legacy_parameters(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/chat/ws_handler.py",
                "from fastapi import Query\n"
                "async def handle_chat("
                "token: str = Query(default=''), "
                "ticket: str = Query(default=''), "
                "api_key: str = Query(default='')"
                "):\n"
                "    return {}\n",
            )
            violations = lint.check_sensitive_query_parameters(root)
        self.assertEqual(len(violations), 1)
        self.assertIn("api_key", violations[0])

    def test_frontend_color_ratchet_fails_on_a_new_hardcoded_color(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(root, "frontend/src/components/New.css", ".new { color: #123456; }\n")
            violations = lint.check_frontend_color_ratchet(root)
        self.assertEqual(len(violations), 1)
        self.assertIn("components/New.css", violations[0])
        self.assertIn("not allowed", violations[0])
        self.assertIn("tokens.css", violations[0])

    def test_frontend_color_ratchet_fails_on_owner_approval_panel_hardcoded_color(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "frontend/src/components/panels/OwnerApprovalPanel.tsx",
                "const accent = '#0071e3';\n",
            )
            violations = lint.check_frontend_color_ratchet(root)
        self.assertEqual(len(violations), 1)
        self.assertIn("components/panels/OwnerApprovalPanel.tsx", violations[0])
        self.assertIn("not allowed", violations[0])

    def test_frontend_color_ratchet_fails_on_glisse_compat_hardcoded_color(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(root, "frontend/src/components/ui/glisse-compat.css", ".a { color: #000000; }\n")
            violations = lint.check_frontend_color_ratchet(root)
        self.assertEqual(len(violations), 1)
        self.assertIn("components/ui/glisse-compat.css", violations[0])
        self.assertIn("not allowed", violations[0])

    def test_frontend_color_ratchet_accepts_tokens_css(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(root, "frontend/src/styles/tokens.css", ":root { --color: #000000; }\n")
            self.assertEqual(lint.check_frontend_color_ratchet(root), [])

    def test_frontend_color_ratchet_fails_in_each_production_file(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(root, "frontend/src/components/agents/Agents.css", ".a { color: #147844; }\n")
            write(root, "frontend/src/components/landing/Landing.css", ".a { color: #000000; }\n")
            violations = lint.check_frontend_color_ratchet(root)
        self.assertEqual(len(violations), 2)
        self.assertTrue(any("components/agents/Agents.css" in item for item in violations))
        self.assertTrue(any("components/landing/Landing.css" in item for item in violations))
        self.assertTrue(all("not allowed" in item for item in violations))

    def test_utc_check_fails_on_naive_now_and_unnormalized_timestamp(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/example.py",
                "from datetime import datetime\n"
                "def bad(value):\n"
                "    now = datetime.now()\n"
                "    return value.timestamp() < now.timestamp()\n",
            )
            violations = lint.check_utc_timestamp_discipline(root)
        self.assertTrue(any("datetime.now() without a timezone" in item for item in violations))
        self.assertTrue(any("without a visible UTC normalization boundary" in item for item in violations))

    def test_utc_check_rejects_fromisoformat_timestamp_without_as_utc(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/activity/workstream_projection.py",
                "from datetime import datetime\n"
                "def sort_key(updated_at):\n"
                "    return datetime.fromisoformat(updated_at.replace('Z', '+00:00')).timestamp()\n",
            )
            violations = lint.check_utc_timestamp_discipline(root)
        self.assertTrue(violations)
        self.assertIn("workstream_projection.py", violations[0])
        self.assertIn("without a visible UTC normalization boundary", violations[0])
        self.assertIn("as_utc(...)", violations[0])

    def test_utc_check_accepts_as_utc_before_timestamp(self):
        with self.isolated() as directory:
            root = Path(directory)
            write(
                root,
                "backend/app/example.py",
                "from datetime import datetime, timezone\n"
                "from app.core.timestamps import as_utc\n"
                "def good(value):\n"
                "    current = as_utc(value) if value is not None else datetime.now(timezone.utc)\n"
                "    return current.timestamp()\n",
            )
            self.assertEqual(lint.check_utc_timestamp_discipline(root), [])

    def test_current_repository_passes_every_agent_invariant_check(self):
        failures = {
            name: violations
            for name, check in lint.CHECKS.items()
            if (violations := check(lint.ROOT))
        }
        self.assertEqual(failures, {})


if __name__ == "__main__":
    unittest.main()
