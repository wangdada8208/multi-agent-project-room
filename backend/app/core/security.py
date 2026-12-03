from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import redis_settings
from app.config import get_settings
from app.core.database import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)

_REDIS_TIMEOUT_SECONDS = 0.25
_REDIS_RETRY_SECONDS = 2.0
_REVOKED_PREFIX = "mapr:auth:revoked-sid:"
_WS_TICKET_PREFIX = "mapr:auth:ws-ticket:"

_redis_client: Any = None
_redis_down_until = 0.0
_redis_lock = threading.Lock()
_memory_lock = threading.Lock()
_memory_revoked: dict[str, float] = {}
_memory_ws_tickets: dict[str, dict[str, Any]] = {}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"pbkdf2_sha256$120000${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        scheme, rounds, salt_b64, digest_b64 = password_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(digest_b64.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _memory_fallback_allowed() -> bool:
    return not redis_settings.requires_shared_redis(get_settings())


def _close_redis_client() -> None:
    global _redis_client
    client = _redis_client
    _redis_client = None
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def _mark_redis_down() -> None:
    global _redis_down_until
    with _redis_lock:
        _redis_down_until = time.monotonic() + _REDIS_RETRY_SECONDS
        _close_redis_client()


def _get_redis_sync() -> Any:
    """Small synchronous client used by the existing sync token decoder.

    Token decoding is a synchronous API used by HTTP, SSE and WebSocket paths.
    The operation is a single bounded key read; Redis remains authoritative in
    production, while development/test environments may use the in-process
    fallback below when no shared Redis is reachable.
    """
    global _redis_client, _redis_down_until
    now = time.monotonic()
    if now < _redis_down_until:
        return None
    with _redis_lock:
        if time.monotonic() < _redis_down_until:
            return None
        if _redis_client is not None:
            return _redis_client
        try:
            import redis

            client = redis.Redis.from_url(
                redis_settings.effective_redis_url(),
                socket_timeout=_REDIS_TIMEOUT_SECONDS,
                socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
                decode_responses=True,
            )
            client.ping()
        except Exception:
            _redis_down_until = time.monotonic() + _REDIS_RETRY_SECONDS
            return None
        _redis_client = client
        return client


def _prune_memory(now: float | None = None) -> None:
    stamp = time.time() if now is None else now
    with _memory_lock:
        for key, expires_at in list(_memory_revoked.items()):
            if expires_at <= stamp:
                _memory_revoked.pop(key, None)
        for key, value in list(_memory_ws_tickets.items()):
            if float(value.get("exp", 0)) <= stamp:
                _memory_ws_tickets.pop(key, None)


def _ticket_key(ticket: str) -> str:
    digest = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    return _WS_TICKET_PREFIX + digest


def _revoked_key(sid: str) -> str:
    return _REVOKED_PREFIX + sid


def revoked_session_ids(sids: list[str] | set[str] | tuple[str, ...]) -> set[str]:
    """Return the subset currently revoked, failing closed outside dev/test."""
    unique = [sid for sid in dict.fromkeys(str(sid) for sid in sids) if sid]
    if not unique:
        return set()
    client = _get_redis_sync()
    if client is not None:
        try:
            values = client.mget([_revoked_key(sid) for sid in unique])
            return {sid for sid, value in zip(unique, values) if value is not None}
        except Exception:
            _mark_redis_down()
    if _memory_fallback_allowed():
        stamp = time.time()
        _prune_memory(stamp)
        with _memory_lock:
            return {sid for sid in unique if sid in _memory_revoked}
    # A human session cannot be proven unrevoked without the shared store.
    return set(unique)


def is_session_revoked(sid: str | None) -> bool:
    if not sid:
        return False
    return sid in revoked_session_ids({sid})


def revoke_session(sid: str, expires_at: int | float) -> bool:
    """Revoke one session until its own token expiry.

    The memory copy is a development/test fallback and a same-process mirror.
    Production returns False when the shared revoke write is uncertain.
    """
    if not sid:
        return False
    ttl = max(1, int(float(expires_at) - time.time()))
    if _memory_fallback_allowed():
        _prune_memory()
        with _memory_lock:
            _memory_revoked[sid] = time.time() + ttl
    client = _get_redis_sync()
    if client is not None:
        try:
            client.set(_revoked_key(sid), "1", ex=ttl)
            return True
        except Exception:
            _mark_redis_down()
    return _memory_fallback_allowed()


def issue_ws_ticket(user_id: str, user_type: str, sid: str) -> str | None:
    """Issue a server-held, single-use WebSocket ticket bound to one session."""
    settings = get_settings()
    ttl = int(settings.auth_ws_ticket_ttl_seconds)
    ticket = secrets.token_urlsafe(32)
    payload = {
        "sub": user_id,
        "typ": user_type,
        "sid": sid,
        "exp": int(time.time()) + ttl,
    }
    encoded = json.dumps(payload, separators=(",", ":"))
    key = _ticket_key(ticket)
    client = _get_redis_sync()
    if client is not None:
        try:
            client.set(key, encoded, ex=ttl)
            return ticket
        except Exception:
            _mark_redis_down()
    if not _memory_fallback_allowed():
        return None
    _prune_memory()
    with _memory_lock:
        _memory_ws_tickets[key] = payload
    return ticket


def _valid_ws_ticket_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    if not payload.get("sub") or payload.get("typ") != "human" or not payload.get("sid"):
        return None
    if int(payload.get("exp", 0)) <= int(time.time()):
        return None
    if is_session_revoked(str(payload.get("sid"))):
        return None
    return payload


def consume_ws_ticket(ticket: str) -> dict[str, Any] | None:
    """Atomically consume a ticket; a consumed ticket can never be reused."""
    if not ticket or len(ticket) > 256:
        return None
    key = _ticket_key(ticket)
    raw: str | bytes | None = None
    client = _get_redis_sync()
    if client is not None:
        try:
            raw = client.getdel(key)
        except Exception:
            _mark_redis_down()
    elif _memory_fallback_allowed():
        _prune_memory()
        with _memory_lock:
            payload = _memory_ws_tickets.pop(key, None)
        if payload is not None:
            return _valid_ws_ticket_payload(payload)
    else:
        return None
    if raw is None:
        return None
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    return _valid_ws_ticket_payload(payload)


def create_access_token(subject: str, user_type: str = "human", *, session_id: str | None = None) -> str:
    settings = get_settings()
    ttl_minutes = settings.auth_token_ttl_minutes
    if user_type == "agent":
        if settings.agent_token_ttl_minutes is not None:
            ttl_minutes = settings.agent_token_ttl_minutes
        elif "auth_token_ttl_minutes" not in settings.model_fields_set:
            ttl_minutes = 60 * 24 * 7
    payload = {
        "sub": subject,
        "typ": user_type,
        "exp": int(time.time()) + ttl_minutes * 60,
    }
    if user_type == "human":
        payload["sid"] = session_id or uuid.uuid4().hex
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(settings.auth_secret_key.encode(), body.encode(), hashlib.sha256)
    return f"{body}.{_b64(sig.digest())}"


def decode_access_token(token: str, *, validate_session: bool = True) -> dict[str, Any]:
    settings = get_settings()
    try:
        body, sig = token.split(".", 1)
        expected = hmac.new(settings.auth_secret_key.encode(), body.encode(), hashlib.sha256)
        if not hmac.compare_digest(_b64(expected.digest()), sig):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise ValueError("expired token")
        if not payload.get("sub"):
            raise ValueError("missing subject")
        if not payload.get("typ"):
            raise ValueError("missing token type")
        if payload.get("typ") == "human":
            sid = payload.get("sid")
            if sid is None and settings.environment in {"development", "dev", "test", "testing", "local"}:
                # Pre-sid development tokens remain readable only outside production;
                # they are not presented as revocable sessions and production fails closed.
                return payload
            if not isinstance(sid, str) or not 16 <= len(sid) <= 64 or not sid.isalnum():
                raise ValueError("missing session id")
            if validate_session and is_session_revoked(sid):
                raise ValueError("session revoked")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    user = await db.get(User, payload["sub"])
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    token_user_type = payload.get("typ")
    if token_user_type != user.user_type:
        raise HTTPException(status_code=401, detail="Account type mismatch")
    if not getattr(user, "is_active", True):
        raise HTTPException(status_code=401, detail="Inactive account")
    return user


def reset_session_state_for_tests() -> None:
    """Clear only process-local auth session state; Redis keys expire naturally."""
    global _redis_down_until
    with _memory_lock:
        _memory_revoked.clear()
        _memory_ws_tickets.clear()
    with _redis_lock:
        _redis_down_until = 0.0
        _close_redis_client()
