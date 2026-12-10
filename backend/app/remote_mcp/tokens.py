from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timestamps import as_utc
from app.remote_mcp.models import RemoteMcpToken

REMOTE_MCP_SCOPES = ("read", "write", "tasks", "approvals")
TOKEN_FORMAT = re.compile(r"^rmt_[0-9a-f]{32}_[A-Za-z0-9_-]{48}$")


def generate_token() -> str:
    """Return the only plaintext copy of a new remote MCP token."""
    return f"rmt_{uuid.uuid4().hex}_{secrets.token_urlsafe(36)}"


def valid_token_format(token: str) -> bool:
    return bool(TOKEN_FORMAT.fullmatch(token))


def token_hash(token: str, secret_key: str) -> str:
    """HMAC the presented bearer token before it is ever stored or compared."""
    return hmac.new(
        secret_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def token_preview(token: str) -> str:
    """Non-reversible display fragment; four hex chars cannot identify the secret."""
    return f"{token[:8]}…"


def expires_at_for_days(days: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)


def token_is_expired(token_row: RemoteMcpToken, now: datetime | None = None) -> bool:
    stamp = now or datetime.now(timezone.utc)
    expires_at = as_utc(token_row.expires_at)
    return expires_at is not None and expires_at <= stamp


def clean_client_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()[:80]
    if not cleaned or "\x00" in cleaned or cleaned.startswith("rmt_"):
        return None
    return cleaned


async def record_usage(
    db: AsyncSession,
    token_row: RemoteMcpToken,
    client_name: str | None,
    throttle_seconds: int,
) -> bool:
    """Update usage metadata at most once per configured throttle window."""
    now = datetime.now(timezone.utc)
    last_used = as_utc(token_row.last_used_at)
    if last_used is not None and now - last_used < timedelta(seconds=throttle_seconds):
        return False
    token_row.last_used_at = now
    cleaned = clean_client_name(client_name)
    if cleaned is not None:
        token_row.last_client_name = cleaned
    await db.flush()
    return True
