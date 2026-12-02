"""Production fail-closed authentication admission when shared Redis is uncertain."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.auth import email_otp, rate_limit
from app.config import Settings


def _production_settings() -> Settings:
    return Settings(
        environment="production",
        auth_secret_key="a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
        email_provider="resend",
        email_api_key="re_test_key",
        email_from_address="noreply@example.com",
        redis_url="redis://shared-redis.example/0",
    )


def _request(host: str = "198.51.100.231") -> MagicMock:
    request = MagicMock()
    request.client.host = host
    request.headers.get.return_value = None
    return request


def _assert_unavailable(exc: HTTPException) -> None:
    assert exc.status_code == 503
    assert exc.headers["Retry-After"] == "5"
    assert "稍后" in exc.detail


def test_production_sync_check_fails_closed_without_redis(monkeypatch):
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _production_settings())
    monkeypatch.setattr(rate_limit, "_get_redis_sync", lambda: None)
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()

    with pytest.raises(HTTPException) as caught:
        rate_limit._check_rate_limit_sync(_request(), "login", identifier="prod-victim")

    _assert_unavailable(caught.value)
    assert not rate_limit._attempts, "production outage must not create private admission state"


@pytest.mark.asyncio
async def test_production_async_check_fails_closed_when_redis_result_is_uncertain(monkeypatch):
    class BrokenRedis:
        async def eval(self, *args):
            raise ConnectionError("synthetic Redis uncertainty")

    monkeypatch.setattr(rate_limit, "get_settings", lambda: _production_settings())
    monkeypatch.setattr(rate_limit, "_get_redis_async", AsyncMock(return_value=BrokenRedis()))
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()

    with pytest.raises(HTTPException) as caught:
        await rate_limit.check_rate_limit(_request(), "login", identifier="prod-victim")

    _assert_unavailable(caught.value)
    assert not rate_limit._attempts, "uncertain shared result must not become private admission"


@pytest.mark.asyncio
async def test_production_email_otp_issue_and_verify_fail_closed(monkeypatch):
    settings = _production_settings()
    monkeypatch.setattr(email_otp, "_get_redis_async", AsyncMock(return_value=None))
    email_otp._fallback_codes.clear()
    email_otp._fallback_cooldowns.clear()

    with pytest.raises(HTTPException) as cooldown:
        await email_otp.check_email_otp_cooldown("user@example.com", "login", settings)
    _assert_unavailable(cooldown.value)

    with pytest.raises(HTTPException) as issued:
        await email_otp.issue_email_otp("user@example.com", "login", settings)
    _assert_unavailable(issued.value)

    # Even if a development fallback entry is somehow present in memory, a
    # production worker must not use it as an oracle while Redis is unavailable.
    digest = email_otp._otp_digest(settings, "login", "user@example.com", "123456")
    email_otp._fallback_codes[email_otp._code_key("login", "user@example.com")] = (
        digest, 0, 999999999999.0,
    )
    with pytest.raises(HTTPException) as verified:
        await email_otp.verify_and_consume_email_otp("user@example.com", "123456", "login", settings)
    _assert_unavailable(verified.value)
