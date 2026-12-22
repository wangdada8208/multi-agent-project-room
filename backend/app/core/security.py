from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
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
_REVOKED_BEFORE_PREFIX = "mapr:auth:revoked-before:"
_SESSION_INDEX_PREFIX = "mapr:auth:session-index:"
_WS_TICKET_PREFIX = "mapr:auth:ws-ticket:"
_LEGACY_TOKEN_ENVIRONMENTS = {"development", "dev", "test", "testing", "local"}

_REVOKE_OTHER_SESSIONS_LUA = """
local cutoff = tonumber(ARGV[1])
local keep_sid = ARGV[2]
local revoked_prefix = ARGV[3]
local existing_raw = redis.call('GET', KEYS[1])
if existing_raw then
  local ok, existing = pcall(cjson.decode, existing_raw)
  if ok and type(existing) == 'table' then
    local existing_cutoff = tonumber(existing['cutoff'])
    if existing_cutoff and existing_cutoff >= cutoff then
      cutoff = existing_cutoff + 0.000001
    end
  end
end
local fallback_ttl = tonumber(ARGV[4]) or 0
local max_exp = cutoff + fallback_ttl
local index = redis.call('HGETALL', KEYS[2])
local revoked = 0
for i = 1, #index, 2 do
  local sid = index[i]
  local ok, meta = pcall(cjson.decode, index[i + 1])
  if not ok or type(meta) ~= 'table' then
    meta = {}
  end
  local iat = tonumber(meta['iat']) or 0
  local exp = tonumber(meta['exp']) or cutoff
  if exp > max_exp then
    max_exp = exp
  end
  if sid ~= keep_sid and iat <= cutoff and exp > cutoff then
    redis.call('SET', revoked_prefix .. sid, '1', 'EX', math.max(1, math.floor(exp - cutoff)))
    revoked = revoked + 1
  end
end
redis.call('SET', KEYS[1], cjson.encode({cutoff = cutoff, keep_sid = keep_sid}), 'EX', math.max(1, math.floor(max_exp - cutoff)))
return {string.format('%.17g', cutoff), revoked}
"""

_redis_client: Any = None
_redis_down_until = 0.0
_redis_generation = 0
_redis_lock = threading.Lock()
_redis_connect_lock = threading.Lock()
_memory_lock = threading.Lock()
_memory_revoked: dict[str, float] = {}
_memory_revoked_before: dict[str, dict[str, Any]] = {}
_memory_session_index: dict[str, dict[str, dict[str, float]]] = {}
_memory_ws_tickets: dict[str, dict[str, Any]] = {}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"pbkdf2_sha256$120000${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, password_hash: str | None) -> bool:
    if not isinstance(password, str) or not isinstance(password_hash, str):
        return False
    if not password_hash:
        return False
    try:
        scheme, rounds, salt_b64, digest_b64 = password_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(digest_b64.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _require_pbkdf2_rounds(rounds))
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
    global _redis_client, _redis_generation
    client = _redis_client
    _redis_client = None
    _redis_generation += 1
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def _mark_redis_down() -> None:
    global _redis_down_until
    client = None
    with _redis_lock:
        _redis_down_until = time.monotonic() + _REDIS_RETRY_SECONDS
        client = _redis_client
        _close_redis_client()
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def _get_redis_sync() -> Any:
    """Small synchronous client used by the existing sync token decoder.

    Token decoding is a synchronous API used by HTTP, SSE and WebSocket paths.
    The operation is a single bounded key read; Redis remains authoritative in
    production, while development/test environments may use the in-process
    fallback below when no shared Redis is reachable.
    """
    global _redis_client, _redis_down_until, _redis_generation
    now = time.monotonic()
    if now < _redis_down_until:
        return None
    with _redis_lock:
        if time.monotonic() < _redis_down_until:
            return None
        if _redis_client is not None:
            return _redis_client
    # Connect+ping outside _redis_lock (Wave 127B P2-3): a slow socket must
    # not block threads that only need the down-flag or the live client.
    # _redis_connect_lock single-flights construction; the generation check
    # below drops the candidate if _mark_redis_down invalidated it meanwhile
    # (double-check preserved, lock scope narrowed).
    with _redis_connect_lock:
        with _redis_lock:
            if time.monotonic() < _redis_down_until:
                return None
            if _redis_client is not None:
                return _redis_client
            generation = _redis_generation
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
            with _redis_lock:
                if _redis_generation == generation:
                    _redis_down_until = time.monotonic() + _REDIS_RETRY_SECONDS
            return None
        with _redis_lock:
            if _redis_generation != generation or time.monotonic() < _redis_down_until:
                try:
                    client.close()
                except Exception:
                    pass
                return _redis_client
            _redis_client = client
            return client


def _prune_memory(now: float | None = None) -> None:
    stamp = time.time() if now is None else now
    with _memory_lock:
        for key, expires_at in list(_memory_revoked.items()):
            if expires_at <= stamp:
                _memory_revoked.pop(key, None)
        for key, value in list(_memory_ws_tickets.items()):
            expires_at = _finite_number(value.get("exp"))
            if expires_at is None or expires_at <= stamp:
                _memory_ws_tickets.pop(key, None)
        for user_id, sessions in list(_memory_session_index.items()):
            for sid, metadata in list(sessions.items()):
                expires_at = _finite_number(metadata.get("exp"))
                if expires_at is None or expires_at <= stamp:
                    sessions.pop(sid, None)
            if not sessions:
                _memory_session_index.pop(user_id, None)
        for user_id, entry in list(_memory_revoked_before.items()):
            expires_at = _finite_number(entry.get("exp")) if isinstance(entry, dict) else None
            if expires_at is not None and expires_at <= stamp:
                _memory_revoked_before.pop(user_id, None)


def _finite_number(value: Any) -> float | None:
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return float(value)


def _session_index_key(user_id: str) -> str:
    return _SESSION_INDEX_PREFIX + user_id


def _revoked_before_key(user_id: str) -> str:
    return _REVOKED_BEFORE_PREFIX + user_id


def _coerce_revoked_before(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return {"malformed": True}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {"malformed": True}
    if not isinstance(value, dict):
        return {"malformed": True}
    cutoff = _finite_number(value.get("cutoff"))
    keep_sid = value.get("keep_sid")
    if cutoff is None or not isinstance(keep_sid, str) or not keep_sid:
        return {"malformed": True}
    return {"cutoff": cutoff, "keep_sid": keep_sid}


def _ticket_key(ticket: str) -> str:
    digest = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    return _WS_TICKET_PREFIX + digest


def _revoked_key(sid: str) -> str:
    return _REVOKED_PREFIX + sid


def register_session(user_id: str, sid: str, issued_at: float, expires_at: float) -> bool:
    iat = _finite_number(issued_at)
    exp = _finite_number(expires_at)
    if not user_id or not sid or iat is None or exp is None:
        return False
    if not _valid_pair(user_id, sid): return False
    now = time.time()
    if exp <= now:
        return True
    settings = get_settings()
    ttl = max(1, int(max(exp - now, settings.auth_token_ttl_minutes * 60)) + 60)
    encoded = json.dumps({"iat": iat, "exp": exp}, separators=(",", ":"))
    wrote_shared = False
    client = _get_redis_sync()
    if client is not None:
        try:
            pipeline = client.pipeline()
            pipeline.hset(_session_index_key(user_id), sid, encoded)
            pipeline.expire(_session_index_key(user_id), ttl)
            pipeline.execute()
            wrote_shared = True
        except Exception:
            _mark_redis_down()
    if _memory_fallback_allowed():
        _prune_memory()
        with _memory_lock:
            _memory_session_index.setdefault(user_id, {})[sid] = {"iat": iat, "exp": exp}
    return wrote_shared or _memory_fallback_allowed()


def session_claims_revoked(payload: dict[str, Any]) -> bool:
    if payload.get("typ") != "human":
        return False
    user_id = str(payload.get("sub") or "")
    if not user_id:
        return True
    sid_value = payload.get("sid")
    sid = str(sid_value) if sid_value else ""
    revoked = False
    before_value: Any = None
    store_available = False
    client = _get_redis_sync()
    if client is not None:
        try:
            revoked_value, before_value = client.mget([_revoked_key(sid), _revoked_before_key(user_id)])
            revoked = revoked_value is not None
            store_available = True
        except Exception:
            _mark_redis_down()
    if not store_available and _memory_fallback_allowed():
        stamp = time.time()
        _prune_memory(stamp)
        with _memory_lock:
            revoked = bool(sid and sid in _memory_revoked)
            before_value = _memory_revoked_before.get(user_id)
        store_available = True
    if not store_available:
        return True
    if revoked:
        return True
    before = _coerce_revoked_before(before_value)
    if before is None:
        return False
    if before.get("malformed"):
        return True
    if sid and sid == before["keep_sid"]:
        return False
    issued_at = _finite_number(payload.get("iat"))
    if issued_at is None:
        return True
    return issued_at <= float(before["cutoff"])


def validate_session_claims(payload: dict[str, Any], *, validate_session: bool = True) -> None:
    if payload.get("typ") != "human":
        return
    settings = get_settings()
    sid = payload.get("sid")
    if sid is None:
        if settings.environment not in _LEGACY_TOKEN_ENVIRONMENTS:
            raise ValueError("missing session id")
    elif not isinstance(sid, str) or not 16 <= len(sid) <= 64 or not sid.isalnum():
        raise ValueError("missing session id")
    if validate_session and session_claims_revoked(payload):
        raise ValueError("session revoked")


def _write_revoke_other_memory(user_id: str, keep_sid: str, cutoff: float) -> float:
    with _memory_lock:
        existing = _coerce_revoked_before(_memory_revoked_before.get(user_id))
        if existing and float(existing["cutoff"]) >= cutoff:
            cutoff = float(existing["cutoff"]) + 0.000001
        settings = get_settings()
        expires_at = cutoff + max(1, int(settings.auth_token_ttl_minutes) * 60) + 60
        existing_entry = _memory_revoked_before.get(user_id)
        existing_exp = _finite_number(existing_entry.get("exp")) if isinstance(existing_entry, dict) else None
        if existing_exp is not None:
            expires_at = max(expires_at, existing_exp)
        sessions = _memory_session_index.get(user_id, {})
        for metadata in sessions.values():
            session_exp = _finite_number(metadata.get("exp"))
            if session_exp is not None:
                expires_at = max(expires_at, session_exp)
        _memory_revoked_before[user_id] = {"cutoff": cutoff, "keep_sid": keep_sid, "exp": expires_at}
        for sid, metadata in sessions.items():
            iat = _finite_number(metadata.get("iat")) or 0.0
            exp = _finite_number(metadata.get("exp")) or cutoff
            if sid != keep_sid and iat <= cutoff < exp:
                _memory_revoked[sid] = exp
    return cutoff


def revoke_other_sessions(user_id: str, keep_sid: str) -> bool:
    if not _valid_pair(user_id, keep_sid): return False
    cutoff = time.time()
    wrote_shared = False
    client = _get_redis_sync()
    if client is not None:
        try:
            result = client.eval(
                _REVOKE_OTHER_SESSIONS_LUA,
                2,
                _revoked_before_key(user_id),
                _session_index_key(user_id),
                str(cutoff),
                keep_sid,
                _REVOKED_PREFIX,
                str(int(get_settings().auth_token_ttl_minutes) * 60 + 60),
            )
            if isinstance(result, (list, tuple)) and result:
                cutoff = float(result[0])
            wrote_shared = True
        except Exception:
            _mark_redis_down()
    memory_available = _memory_fallback_allowed()
    if memory_available:
        _prune_memory()
        _write_revoke_other_memory(user_id, keep_sid, cutoff)
    return wrote_shared or memory_available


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
    if not isinstance(sid, str) or not sid or len(sid) > 128 or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in sid):
        return False
    return sid in revoked_session_ids({sid})


def revoke_session(sid: str, expires_at: int | float) -> bool:
    """Revoke one session until its own token expiry.

    The memory copy is a development/test fallback and a same-process mirror.
    Production returns False when the shared revoke write is uncertain.
    """
    if not _clean_auth_identifier(sid):
        return False
    expiry = _finite_number(expires_at)
    if expiry is None:
        return False
    ttl = max(1, int(expiry - time.time()))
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


def ws_ticket_session_expired(payload: dict[str, Any], *, now: float | None = None) -> bool:
    session_exp = _finite_number(payload.get("session_exp"))
    if session_exp is None:
        return True
    stamp = time.time() if now is None else now
    return session_exp <= stamp


def issue_ws_ticket(
    user_id: str,
    user_type: str,
    sid: str,
    *,
    session_issued_at: float | None = None,
    session_expires_at: float | None = None,
) -> str | None:
    """Issue a server-held, single-use WebSocket ticket bound to one session."""
    settings = get_settings()
    ttl = int(settings.auth_ws_ticket_ttl_seconds)
    ticket = secrets.token_urlsafe(32)
    now = time.time()
    issued_at = _finite_number(session_issued_at)
    session_exp = _finite_number(session_expires_at)
    if issued_at is None or session_exp is None or session_exp <= now:
        return None
    if not register_session(user_id, sid, issued_at, session_exp):
        return None
    payload = {
        "sub": user_id,
        "typ": user_type,
        "sid": sid,
        "iat": issued_at,
        "exp": int(now) + ttl,
        "session_exp": session_exp,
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
    if not isinstance(payload, dict):
        return None
    if not payload.get("sub") or payload.get("typ") != "human" or not payload.get("sid"):
        return None
    if _finite_number(payload.get("exp")) is None or _finite_number(payload.get("iat")) is None:
        return None
    if int(payload.get("exp", 0)) <= int(time.time()):
        return None
    if ws_ticket_session_expired(payload):
        return None
    if session_claims_revoked(payload):
        return None
    return payload


def consume_ws_ticket(ticket: str) -> dict[str, Any] | None:
    """Atomically consume a ticket; a consumed ticket can never be reused."""
    if not isinstance(ticket, str):
        return None
    if not ticket or len(ticket) > 256:
        return None
    if any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in ticket):
        return None
    try:
        ticket.encode("utf-8")
    except UnicodeEncodeError:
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
    if not isinstance(payload, dict):
        return None
    return _valid_ws_ticket_payload(payload)


def _agent_token_ttl_minutes(settings: Any) -> int:
    if settings.agent_token_ttl_minutes is not None:
        ttl_minutes = settings.agent_token_ttl_minutes
    elif "auth_token_ttl_minutes" not in settings.model_fields_set:
        ttl_minutes = 60 * 24 * 7
    else:
        ttl_minutes = settings.auth_token_ttl_minutes
    return min(int(ttl_minutes), int(settings.agent_token_ttl_max_minutes))


def create_access_token(subject: str, user_type: str = "human", *, session_id: str | None = None) -> str:
    if not isinstance(subject, str) or not subject or "\0" in subject or any(0xD800 <= ord(ch) <= 0xDFFF for ch in subject):
        raise ValueError("Invalid token subject")
    if not isinstance(user_type, str) or not user_type or "\0" in user_type:
        raise ValueError("Invalid token user_type")
    if not _clean_auth_identifier(subject, max_len=256):
        raise ValueError("Invalid token subject")
    if not _clean_auth_identifier(user_type, max_len=64):
        raise ValueError("Invalid token user_type")
    if session_id is not None and not _clean_auth_identifier(session_id):
        raise ValueError("Invalid token session_id")
    settings = get_settings()
    ttl_minutes = settings.auth_token_ttl_minutes
    if user_type == "agent":
        ttl_minutes = _agent_token_ttl_minutes(settings)
    issued_at = time.time()
    payload = {
        "sub": subject,
        "typ": user_type,
        "iat": issued_at,
        "exp": int(issued_at) + ttl_minutes * 60,
    }
    if user_type == "human":
        payload["sid"] = session_id or uuid.uuid4().hex
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(settings.auth_secret_key.encode(), body.encode(), hashlib.sha256)
    token = f"{body}.{_b64(sig.digest())}"
    if user_type == "human":
        if not register_session(subject, str(payload["sid"]), issued_at, float(payload["exp"])):
            raise HTTPException(status_code=503, detail="Session indexing unavailable")
    return token


def _valid_pbkdf2_rounds(rounds: str) -> int | None:
    if not rounds.isascii() or not rounds.isdigit():
        return None
    count = int(rounds)
    return count if 1 <= count <= 1_000_000 else None


def _check_token_str(token: str) -> None:
    if not isinstance(token, str) or not token or any(ord(ch) <= 32 or ord(ch) == 127 for ch in token):
        raise ValueError("invalid token")


def _check_payload_times(payload: Any) -> None:
    if not isinstance(payload, dict) or _finite_number(payload.get("exp")) is None:
        raise ValueError("invalid payload")
    if "iat" in payload and _finite_number(payload.get("iat")) is None:
        raise ValueError("invalid iat")


def decode_access_token(token: str, *, validate_session: bool = True) -> dict[str, Any]:
    settings = get_settings()
    try:
        _check_token_str(token)
        body, sig = token.split(".", 1)
        expected = hmac.new(settings.auth_secret_key.encode(), body.encode(), hashlib.sha256)
        if not hmac.compare_digest(_b64(expected.digest()), sig):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
        _check_payload_times(payload)
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise ValueError("expired token")
        if not payload.get("sub"):
            raise ValueError("missing subject")
        if not payload.get("typ"):
            raise ValueError("missing token type")
        validate_session_claims(payload, validate_session=validate_session)
        if not isinstance(payload["sub"], str) or not isinstance(payload["typ"], str):
            raise ValueError("invalid claim type")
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


def _require_pbkdf2_rounds(rounds: str) -> int:
    if not rounds.isascii() or not rounds.isdigit():
        raise ValueError("invalid rounds")
    count = int(rounds)
    if not 1 <= count <= 1_000_000:
        raise ValueError("rounds out of range")
    return count


def _clean_auth_identifier(value: object, *, allow_space: bool = False, max_len: int = 128) -> bool:
    if not isinstance(value, str) or not value or len(value) > max_len:
        return False
    min_ord = 32 if allow_space else 33
    return not any(ord(ch) < min_ord or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)


def _valid_pair(user_id: object, sid: object) -> bool:
    return _clean_auth_identifier(user_id, max_len=256) and _clean_auth_identifier(sid)
