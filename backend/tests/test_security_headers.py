"""Browser security headers must survive every HTTP status class."""

import pytest
from httpx import AsyncClient

from app.main import SecurityHeadersMiddleware


EXPECTED_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
}


def assert_exact_security_headers(response) -> None:
    for name, expected in EXPECTED_HEADERS.items():
        assert response.headers.get_list(name) == [expected]


async def register_user(client: AsyncClient, username: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "Password123!", "display_name": username},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "json_body", "status"),
    [
        ("GET", "/health", None, 200),
        ("GET", "/api/v1/auth/me", None, 401),
        ("GET", "/api/v1/definitely-missing", None, 404),
        ("POST", "/api/v1/auth/register", {}, 422),
    ],
)
async def test_security_headers_on_success_auth_error_not_found_and_validation_error(
    client: AsyncClient,
    method: str,
    path: str,
    json_body: dict | None,
    status: int,
):
    response = await client.request(method, path, json=json_body)
    assert response.status_code == status
    assert_exact_security_headers(response)


@pytest.mark.asyncio
async def test_security_headers_on_forbidden_response(client: AsyncClient):
    owner_headers = await register_user(client, "security_header_owner")
    outsider_headers = await register_user(client, "security_header_outsider")
    created = await client.post("/api/v1/rooms", json={"name": "安全头测试房间"}, headers=owner_headers)
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]

    response = await client.get(f"/api/v1/rooms/{room_id}", headers=outsider_headers)

    assert response.status_code == 403
    assert_exact_security_headers(response)


@pytest.mark.asyncio
async def test_security_headers_replace_duplicates_on_error_responses():
    frames = []

    async def downstream(_scope, _receive, send):
        await send({
            "type": "http.response.start",
            "status": 500,
            "headers": [
                (b"x-frame-options", b"unsafe-duplicate"),
                (b"referrer-policy", b"unsafe-url"),
                (b"content-type", b"application/json"),
            ],
        })
        await send({"type": "http.response.body", "body": b"{}"})

    async def send(frame):
        frames.append(frame)

    await SecurityHeadersMiddleware(downstream)({"type": "http"}, None, send)

    start = next(frame for frame in frames if frame["type"] == "http.response.start")
    headers = {}
    for raw_name, value in start["headers"]:
        headers.setdefault(raw_name.lower(), []).append(value)
    assert headers[b"x-content-type-options"] == [b"nosniff"]
    assert headers[b"referrer-policy"] == [b"no-referrer"]
    assert headers[b"x-frame-options"] == [b"DENY"]
    assert headers[b"content-type"] == [b"application/json"]
