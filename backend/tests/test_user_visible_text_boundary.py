"""Wave 16C: user-visible name boundaries and plain-language error details."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.templates import seed_system_templates
from app.core.security import create_access_token
from app.models.user import User


async def _register(client: AsyncClient, username: str, display_name: str = "测试用户") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "secret123", "display_name": display_name},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
@pytest.mark.parametrize("display_name", ["   ", " \u200b\t ", "\u200e\u2028"])
async def test_register_rejects_invisible_display_name(client: AsyncClient, display_name: str):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": "visibleuser", "password": "secret123", "display_name": display_name},
    )
    assert resp.status_code == 422, resp.text
    assert "显示名不能为空白或不可见字符" in resp.text


@pytest.mark.asyncio
async def test_register_collapses_display_name_whitespace_and_controls(client: AsyncClient):
    body = await _register(client, "visiblename", "  林\n  小满\u200b  ")
    assert body["user"]["display_name"] == "林 小满"


@pytest.mark.asyncio
async def test_display_name_preserves_meaningful_unicode_joiners(client: AsyncClient):
    body = await _register(client, "emojiname", "  家庭 👨\u200d👩\u200d👧\u200d👦  ")
    assert body["user"]["display_name"] == "家庭 👨\u200d👩\u200d👧\u200d👦"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/rooms", "/api/v1/templates/create-room"])
async def test_create_room_rejects_invisible_name(
    client: AsyncClient, auth_headers: dict[str, str], db: AsyncSession, path: str
):
    await seed_system_templates(db)
    payload = {"name": " \u200b\t "}
    if path.startswith("/api/v1/templates"):
        payload = {"template_key": "code_review", **payload}
    resp = await client.post(path, headers=auth_headers, json=payload)
    assert resp.status_code == 422, resp.text
    assert "房间名称不能为空白或不可见字符" in resp.text


@pytest.mark.asyncio
async def test_create_room_cleans_description_and_bounds_it(client: AsyncClient, auth_headers: dict[str, str]):
    resp = await client.post(
        "/api/v1/rooms",
        headers=auth_headers,
        json={"name": "发布准备", "description": "  完成\u200b  发布\n准备  "},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["room"]["description"] == "完成 发布 准备"

    too_long = await client.post(
        "/api/v1/rooms",
        headers=auth_headers,
        json={"name": "过长简介", "description": "x" * 1025},
    )
    assert too_long.status_code == 422


@pytest.mark.asyncio
async def test_helper_seat_rejects_invisible_display_name(client: AsyncClient, db: AsyncSession):
    owner = User(username="boundaryowner", display_name="Owner", user_type="human")
    db.add(owner)
    await db.commit()
    owner_headers = {"Authorization": f"Bearer {create_access_token(owner.id, 'human')}"}
    code_resp = await client.post("/api/v1/helpers/pairing-codes", headers=owner_headers)
    assert code_resp.status_code == 201, code_resp.text
    pair_resp = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code_resp.json()["code"], "device_name": "dev", "platform": "linux"},
    )
    assert pair_resp.status_code == 200, pair_resp.text

    resp = await client.post(
        "/api/v1/helpers/me/seats",
        headers={"Authorization": f"Bearer {pair_resp.json()['helper_token']}"},
        json={
            "via": "local",
            "room_id": "room-unused-because-validation-fails",
            "agent_key": "codex",
            "kind": "codex",
            "display_name": " \u200b\t ",
            "xmtp_address": "0x" + "a" * 40,
        },
    )
    assert resp.status_code == 422, resp.text
    assert "助手显示名不能为空白或不可见字符" in resp.text


@pytest.mark.asyncio
async def test_member_management_errors_are_plain_chinese(client: AsyncClient, auth_headers: dict[str, str]):
    created = await client.post("/api/v1/rooms", headers=auth_headers, json={"name": "成员管理"})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]

    missing = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=auth_headers,
        json={"username": "missing_user", "role": "member"},
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "没有找到这个用户"

    target = await _register(client, "member_target")
    first = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=auth_headers,
        json={"username": "member_target", "role": "member"},
    )
    assert first.status_code == 200, first.text
    duplicate = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=auth_headers,
        json={"username": "member_target", "role": "member"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "该用户已经在房间里"

    me = await client.get("/api/v1/auth/me", headers=auth_headers)
    owner_id = me.json()["user"]["id"]
    remove_owner = await client.delete(
        f"/api/v1/rooms/{room_id}/members/{owner_id}", headers=auth_headers
    )
    assert remove_owner.status_code == 400
    assert remove_owner.json()["detail"] == "至少需要保留一名房主"
    assert target["user"]["id"]


@pytest.mark.asyncio
async def test_room_and_invite_not_found_errors_are_plain_chinese(client: AsyncClient, auth_headers: dict[str, str]):
    room = await client.get("/api/v1/rooms/not-a-room", headers=auth_headers)
    assert room.status_code == 403
    assert room.json()["detail"] == "你还没有这个房间的访问权限"

    invite = await client.get("/api/v1/invites/not-a-token")
    assert invite.status_code == 404
    assert invite.json()["detail"] == "邀请链接不存在或已失效"


@pytest.mark.asyncio
async def test_login_machine_compatible_error_contract_is_unchanged(client: AsyncClient):
    await _register(client, "contractuser")
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "contractuser", "password": "wrong-password"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"
