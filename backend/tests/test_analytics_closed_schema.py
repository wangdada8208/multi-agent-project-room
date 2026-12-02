"""Closed analytics schema proofs for the Hub zero-plaintext boundary."""
from __future__ import annotations

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

SENTINEL = "这是一段绝不可进入Hub的XMTP正文 sentinel-plaintext-5318008"


async def test_analytics_accepts_closed_facts(client: AsyncClient, auth_headers):
    cases = [
        {"event_type": "room_enter"},
        {"event_type": "room_create", "metadata": {"via": "home_template_drawer"}},
        {"event_type": "message_send", "metadata": {"sender_type": "human"}},
    ]
    for payload in cases:
        resp = await client.post("/api/v1/analytics/track", json=payload, headers=auth_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"ok": True}


@pytest.mark.parametrize(
    "payload",
    [
        {"event_type": "message_send", "metadata": {"body": SENTINEL}},
        {"event_type": "message_send", "metadata": {"sender_type": SENTINEL}},
        {"event_type": "room_create", "metadata": {"via": "home_blank_drawer", "title": SENTINEL}},
        {"event_type": "room_enter", "metadata": {"message": SENTINEL}},
        {"event_type": SENTINEL, "metadata": {"sender_type": "human"}},
        {"event_type": "message_send", "metadata": {"sender_type": "agent"}, "plaintext": SENTINEL},
    ],
)
async def test_analytics_rejects_unknown_keys_free_text_and_unknown_events(
    client: AsyncClient, auth_headers, payload
):
    resp = await client.post("/api/v1/analytics/track", json=payload, headers=auth_headers)
    assert resp.status_code == 422
    # The global validation handler must not echo attacker-controlled plaintext
    # in either input or context fields.
    assert SENTINEL not in resp.text
