from __future__ import annotations
"""A2A Unified Task Service — handles state transitions, CAS concurrency, and audit events."""

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask, TaskEvent
from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.observability import metrics

logger = logging.getLogger(__name__)

TASK_EXPIRY_BATCH_SIZE = 200
MAX_TASK_EXPIRY_TIMEOUT_SECONDS = 10 * 365 * 86400
MAX_TASK_EVENT_SEQ = 2**31 - 1


def _ok_tid(value: object) -> bool:
    return bool(value) and _is_storable_task_text(value)


def _is_storable_task_text(value: object) -> bool:
    return (
        isinstance(value, str)
        and "\0" not in value
        and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    )

ACTIVE_STATUSES = ("submitted", "working", "input_required", "queued")
TERMINAL_STATUSES = ("completed", "failed", "canceled")
VALID_STATUSES = ACTIVE_STATUSES + TERMINAL_STATUSES

SENSITIVE_KEY_PATTERNS = (
    "token",
    "password",
    "secret",
    "authorization",
    "auth_token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "enrollment_key",
    "private_key",
    "signature",
    "session",
    "otp",
    "verification_code",
    "auth_code",
)

# Separator-insensitive forms of the sensitive key names above, plus the
# header/query spellings (`x-api-key`, `pass_word`, `private-key`, ...) that a
# raw substring check misses. ``pwd``/``passwd`` cover the legacy key names.
_SENSITIVE_KEY_COMPACT = (
    "token",
    "password",
    "secret",
    "authorization",
    "apikey",
    "enrollmentkey",
    "privatekey",
    "signature",
    "passwd",
    "pwd",
    "cookie",
    "credential",
    "sessionid",
    "sessiontoken",
    "sessionkey",
    "verificationcode",
    "authcode",
)

MAX_SANITIZE_DEPTH = 32

JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
# RFC 6750 b64token alphabet: a bearer credential may contain `+`, `/` and
# trailing `=` padding; stopping the match at the first such character left
# the remainder of the credential visible in scrubbed payloads.
BEARER_PATTERN = re.compile(r"(bearer\s+)[A-Za-z0-9_\-\.+/=~]+", re.IGNORECASE)
# Other HTTP auth schemes carry whole credentials after the scheme word.
AUTH_SCHEME_PATTERN = re.compile(r"\b(Basic|Digest|Negotiate|NTLM|Hawk)\s+[^\s,;\"']+", re.IGNORECASE)
# Authorization is sensitive regardless of scheme: AWS4-HMAC-SHA256 and other
# multi-parameter schemes do not fit the single-token Basic/Negotiate shape.
AUTHORIZATION_HEADER_PATTERN = re.compile(
    r"\b((?:proxy-)?authorization\s*:\s*)[^\r\n]*", re.IGNORECASE
)
# A Digest header continues with comma-separated parameters after its first
# token, so the remainder of an `Authorization: Digest ...` line is scrubbed.
DIGEST_HEADER_PATTERN = re.compile(r"(authorization\s*:\s*Digest\s+)[^\r\n]*", re.IGNORECASE)
# scheme://user:password@host credentials inside free-form strings.
URL_USERINFO_PATTERN = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.\-]*://)[^/@\s]+@")
COOKIE_HEADER_PATTERN = re.compile(r"(?i)\b((?:set-)?cookie\s*:\s*)[^\r\n]*")
# Bare `name=value` credentials embedded in text (`token=...`,
# `OPENAI_API_KEY: ...`, quoted dict reprs). Capture any bounded identifier
# and let `_is_sensitive_key` decide; exact-name-only matching missed composite
# environment variable names and quoted `{'api_key': '...'}` error text.
_CREDENTIAL_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Za-z][A-Za-z0-9_.-]{0,120})(['\"]?)(\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
API_KEY_PATTERN = re.compile(r"\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{16,}\b", re.IGNORECASE)
# Vendor-shaped bearer tokens with unambiguous prefixes (GitHub, AWS access
# key ids, Slack) and Google API keys, which the generic pattern cannot see.
KNOWN_TOKEN_PATTERN = re.compile(
    r"\b(?:"
    r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{35}"
    r"|ya29\.[A-Za-z0-9_\-]{8,}"
    r"|(?:mhp|mpc|mjt)_[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"
    r")(?![A-Za-z0-9_\-])"
)
# An unterminated PEM tail is still key material: redact through end-of-string
# when truncation or upstream error formatting removed the closing marker.
PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)",
    re.IGNORECASE,
)
HEX_PRIVATE_KEY_PATTERN = re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b", re.IGNORECASE)


def _is_sensitive_key(key: Any) -> bool:
    lower_k = str(key).lower()
    if any(pat in lower_k for pat in SENSITIVE_KEY_PATTERNS):
        return True
    compact_k = re.sub(r"[^a-z0-9]", "", lower_k)
    return any(pat in compact_k for pat in _SENSITIVE_KEY_COMPACT)


def _redact_credential_assignment(match: re.Match[str]) -> str:
    key = match.group(1)
    if not _is_sensitive_key(key):
        return match.group(0)
    return f"{key}{match.group(2)}{match.group(3)}[REDACTED]"


def _scrub_text(val: str) -> str:
    if "private key" in val.lower():
        val = PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)
    val = URL_USERINFO_PATTERN.sub(r"\g<scheme>[REDACTED]@", val)
    lowered = val.lower()
    if "authorization" in lowered:
        val = AUTHORIZATION_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
        val = DIGEST_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
    val = AUTH_SCHEME_PATTERN.sub(r"\1 [REDACTED]", val)
    if "bearer" in val.lower():
        val = BEARER_PATTERN.sub(r"\1[REDACTED]", val)
    val = COOKIE_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
    val = _CREDENTIAL_ASSIGNMENT.sub(_redact_credential_assignment, val)
    if "eyJ" in val:
        val = JWT_PATTERN.sub("[REDACTED_JWT]", val)
    val = API_KEY_PATTERN.sub("[REDACTED_KEY]", val)
    val = KNOWN_TOKEN_PATTERN.sub("[REDACTED_KEY]", val)
    val = HEX_PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)
    return val


def sanitize_payload(payload: Any, _depth: int = 0) -> Any:
    """Recursively scrub sensitive keys and token-like strings from audit event payloads.

    Containers nested deeper than MAX_SANITIZE_DEPTH (the shared JSON
    boundary depth) collapse to a marker instead of recursing until
    RecursionError on adversarial inputs.
    """
    if isinstance(payload, dict):
        if _depth > MAX_SANITIZE_DEPTH:
            return "[TRUNCATED]"
        sanitized: dict[str, Any] = {}
        for k, v in payload.items():
            if _is_sensitive_key(k):
                sanitized[str(k)] = "[REDACTED]"
            else:
                k = _scrub_text(str(k))
                sanitized[str(k)] = sanitize_payload(v, _depth + 1)
        return sanitized
    if isinstance(payload, (list, tuple)):
        if _depth > MAX_SANITIZE_DEPTH:
            return "[TRUNCATED]"
        return [sanitize_payload(item, _depth + 1) for item in payload]
    if isinstance(payload, str):
        return _scrub_text(payload)
    if isinstance(payload, (int, float, bool)) or payload is None:
        return payload
    return _scrub_text(str(payload))


def _peek_room_id(session, task_id: str) -> str | None:
    """Room id of an already-loaded task row, without emitting SQL.

    Reads the identity map's instance dicts directly so expired rows never
    trigger a lazy refresh; a miss simply falls back to the SELECT path.
    """
    for obj in list(getattr(session, "identity_map", {}).values()):
        data = getattr(obj, "__dict__", {})
        if isinstance(obj, A2ATask) and data.get("id") == task_id:
            return data.get("room_id")
    return None


async def notify_task(session, task_id, room_id: str | None = None):
    """Signal the task's authorized room through the ONE shared PG wakeup bus.

    Callers that already resolved the room in this transaction may pass it
    (or stash it in ``session.info``) to skip the extra SELECT; standalone
    callers keep the lookup.
    """
    from app.chat.pg_wakeup import signal_in_transaction
    if not _ok_tid(task_id):
        return
    if room_id is None:
        room_id = session.info.get(f"mapr_room:{task_id}") or _peek_room_id(session, task_id)
    if room_id is None:
        room_id = (await session.execute(select(A2ATask.room_id).where(A2ATask.id == task_id))).scalar_one_or_none()
    if room_id:
        await signal_in_transaction(session, "room", room_id)


async def _append_event(
    session: AsyncSession,
    task_id: str,
    event_type: str,
    payload: Optional[dict] = None,
    explicit_seq: Optional[int] = None,
    *,
    room_id: str | None = None,
) -> TaskEvent:
    """Append an immutable audit event for a task with strictly monotonic event_seq.

    Uses atomic increment on parent task row (event_seq = event_seq + 1 RETURNING event_seq)
    to serialize concurrent transactions and prevent sequence collisions.
    """
    # The task row is usually already loaded by the caller (identity-map
    # peek, no SQL); stash its immutable room_id so the wakeup below needs
    # no second SELECT. A peek miss keeps the original lookup.
    peeked_room = _peek_room_id(session, task_id)
    if peeked_room:
        session.info[f"mapr_room:{task_id}"] = peeked_room
    if explicit_seq is not None and (
        type(explicit_seq) is not int or not 1 <= explicit_seq <= MAX_TASK_EVENT_SEQ
    ):
        raise ValueError("Invalid task event sequence")
    clean_payload = sanitize_payload(payload) if payload is not None else None

    if explicit_seq is not None:
        next_seq = explicit_seq
    else:
        # Atomic parent-row increment; the signed INTEGER boundary is part of the CAS.
        stmt = (
            update(A2ATask)
            .where(A2ATask.id == task_id, A2ATask.event_seq < MAX_TASK_EVENT_SEQ)
            .values(event_seq=A2ATask.event_seq + 1)
            .returning(A2ATask.event_seq)
        )
        next_seq = (await session.execute(stmt)).scalar_one()

    event = TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task_id,
        event_seq=next_seq,
        event_type=event_type,
        payload=clean_payload,
        created_at=datetime.now(timezone.utc),
    )
    session.add(event)
    await session.flush()
    if room_id is None:
        await notify_task(session, task_id)
    else:
        await notify_task(session, task_id, room_id=room_id)
    return event


def _validate_create_task_ids(task_id, room_id, source_message_id, approval_id, context_id) -> None:
    if task_id is not None and not _ok_tid(task_id):
        raise ValueError("Invalid task_id")
    for field_name, field_value in (
        ("room_id", room_id),
        ("source_message_id", source_message_id),
        ("approval_id", approval_id),
        ("context_id", context_id),
    ):
        if field_value is not None and not _is_storable_task_text(field_value):
            raise ValueError(f"Invalid {field_name}")


def _strip_unstorable_task_text(text: str) -> str:
    return "".join(ch for ch in text if ch != "\0" and not (0xD800 <= ord(ch) <= 0xDFFF))


class TaskService:
    """Core transaction and CAS operations for A2A tasks and audit events."""

    @staticmethod
    async def pause_task(session: AsyncSession, task_id: str, reason: str) -> None:
        """Interrupt active work for owner review without claiming an execution outcome."""
        if not _ok_tid(task_id):
            return
        paused = (await session.execute(
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(("submitted", "queued", "working")),
            )
            .values(status="input_required")
            .returning(A2ATask.room_id)
        )).one_or_none()
        if paused is not None:
            await _append_event(session, task_id, "status_changed", {
                "to_status": "input_required", "reason": reason}, room_id=paused.room_id)

    @staticmethod
    async def create_task(
        session: AsyncSession,
        *,
        query: str,
        target_agent: Optional[str] = None,
        source_agent: str = "hub",
        task_id: Optional[str] = None,
        room_id: Optional[str] = None,
        source_message_id: Optional[str] = None,
        approval_id: Optional[str] = None,
        context_id: Optional[str] = None,
        initial_status: str = "submitted",
        metadata: Optional[dict] = None,
    ) -> tuple[A2ATask, TaskEvent]:
        """Create a new task and record its initial task_created event."""
        _validate_create_task_ids(task_id, room_id, source_message_id, approval_id, context_id)
        if not _is_storable_task_text(query):
            raise ValueError("Invalid query")
        if not _is_storable_task_text(source_agent) or not source_agent:
            raise ValueError("Invalid source_agent")
        if target_agent is not None and not _is_storable_task_text(target_agent):
            raise ValueError("Invalid target_agent")
        if initial_status not in VALID_STATUSES:
            raise ValueError(f"Invalid initial task status: {initial_status}")

        tid = task_id or str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        task = A2ATask(
            id=tid,
            context_id=context_id,
            source_agent=source_agent,
            target_agent=target_agent,
            query=query,
            status=initial_status,
            room_id=room_id,
            source_message_id=source_message_id,
            approval_id=approval_id,
            event_seq=1,
            created_at=now,
        )
        session.add(task)
        await session.flush()

        event_payload = {
            "status": initial_status,
            "target_agent": target_agent,
            "source_agent": source_agent,
            "room_id": room_id,
        }
        if metadata:
            event_payload.update(metadata)

        event = await _append_event(
            session,
            task_id=tid,
            event_type="task_created",
            payload=event_payload,
            explicit_seq=1,
        )
        return task, event

    @staticmethod
    async def start_task(
        session: AsyncSession,
        task_id: str,
    ) -> tuple[Optional[A2ATask], Optional[TaskEvent], str]:
        """CAS transition: move submitted/queued/input_required task to working."""
        if not _is_storable_task_text(task_id) or not task_id: return None, None, "not_found"
        stmt = (
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(("submitted", "queued", "input_required")),
            )
            .values(status="working")
            .returning(A2ATask)
            .execution_options(populate_existing=True)
        )
        task = (await session.execute(stmt)).scalars().first()
        if task is not None:
            await session.flush()
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="status_changed",
                payload={"to_status": "working"},
            )
            return task, event, "working"

        # Check existing state
        task = await session.get(A2ATask, task_id)
        if not task:
            return None, None, "not_found"
        if task.status == "working":
            return task, None, "already_working"
        return task, None, f"terminal_{task.status}"

    @staticmethod
    async def complete_task(
        session: AsyncSession,
        task_id: str,
        result_data: Any,
    ) -> tuple[Optional[A2ATask], Optional[TaskEvent], str]:
        """CAS transition: complete a task; reject late completion after cancel."""
        if not _ok_tid(task_id): return None, None, "not_found"
        now = datetime.now(timezone.utc)
        stmt = (
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(ACTIVE_STATUSES),
            )
            .values(
                status="completed",
                result=result_data,
                completed_at=now,
            )
            .returning(A2ATask)
        )
        if json_tree_has_nonfinite_number(result_data):
            raise ValueError("Task result must contain only finite JSON numbers")
        res = await session.execute(stmt)
        task = res.scalars().first()
        if task is not None:
            await session.flush()
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="task_completed",
                payload={"status": "completed"},
            )
            return task, event, "completed"

        task = await session.get(A2ATask, task_id)
        if not task:
            return None, None, "not_found"

        if task.status == "canceled":
            # Late result discarded! Do not overwrite canceled status
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="late_result_discarded",
                payload={
                    "attempted_status": "completed",
                    "current_status": "canceled",
                    "info": "Late completion discarded because task is already canceled",
                },
            )
            metrics.increment("task_service.late_completion_discarded", current_status="canceled")
            logger.warning(
                "Late completion discarded for canceled task",
                extra={
                    "task_id": task_id,
                    "attempted_status": "completed",
                    "current_status": "canceled",
                },
            )
            return task, event, "canceled_overridden_rejected"

        if task.status == "completed":
            return task, None, "already_completed"

        if task.status == "failed":
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="late_result_discarded",
                payload={
                    "attempted_status": "completed",
                    "current_status": "failed",
                },
            )
            return task, event, "failed_overridden_rejected"

        return task, None, f"invalid_state_{task.status}"

    @staticmethod
    async def fail_task(
        session: AsyncSession,
        task_id: str,
        error: str,
    ) -> tuple[Optional[A2ATask], Optional[TaskEvent], str]:
        """CAS transition: mark task as failed. Rejects late failure if task was already canceled."""
        if not task_id or not _is_storable_task_text(task_id): return None, None, "not_found"
        # Scrub credentials from error text before storing/broadcasting.
        error = sanitize_payload(error) if isinstance(error, str) else sanitize_payload(str(error))
        error = _strip_unstorable_task_text(error)
        now = datetime.now(timezone.utc)
        stmt = (
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(ACTIVE_STATUSES),
            )
            .values(
                status="failed",
                result={"error": error},
                completed_at=now,
            )
            .returning(A2ATask)
        )
        res = await session.execute(stmt)
        task = res.scalars().first()
        if task is not None:
            await session.flush()
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="task_failed",
                payload={"status": "failed", "error": error[:500]},
            )
            return task, event, "failed"

        task = await session.get(A2ATask, task_id)
        if not task:
            return None, None, "not_found"

        if task.status == "canceled":
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="late_failure_discarded",
                payload={
                    "attempted_status": "failed",
                    "current_status": "canceled",
                },
            )
            return task, event, "canceled_overridden_rejected"

        if task.status == "failed":
            return task, None, "already_failed"

        if task.status == "completed":
            return task, None, "already_completed"

        return task, None, f"invalid_state_{task.status}"

    @staticmethod
    async def cancel_task(
        session: AsyncSession,
        task_id: str,
        reason: str = "canceled",
    ) -> tuple[Optional[A2ATask], Optional[TaskEvent], str]:
        """CAS transition: cancel a task. Completed/failed tasks cannot be canceled."""
        if not _is_storable_task_text(task_id) or not task_id: return None, None, "not_found"
        now = datetime.now(timezone.utc)
        stmt = (
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(ACTIVE_STATUSES),
            )
            .values(
                status="canceled",
                completed_at=now,
            )
            .returning(A2ATask)
        )
        res = await session.execute(stmt)
        task = res.scalars().first()
        if task is not None:
            await session.flush()
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="task_canceled",
                payload={"status": "canceled", "reason": reason},
            )
            return task, event, "canceled"

        task = await session.get(A2ATask, task_id)
        if not task:
            return None, None, "not_found"
        if task.status == "canceled":
            return task, None, "already_canceled"
        if task.status == "completed":
            return task, None, "already_completed"
        if task.status == "failed":
            return task, None, "already_failed"

        return task, None, f"invalid_state_{task.status}"

    @staticmethod
    async def link_approval(
        session: AsyncSession,
        task_id: str,
        approval_id: str,
        status: str = "input_required",
    ) -> tuple[Optional[A2ATask], Optional[TaskEvent]]:
        """Link approval ID and move status to input_required or working."""
        if type(status) is not str or status not in {"input_required", "working"}:
            raise ValueError("invalid approval-linked task status")
        if approval_id is not None and (not _is_storable_task_text(approval_id) or not approval_id):
            raise ValueError("invalid approval_id")
        if not _is_storable_task_text(task_id) or not task_id:
            return None, None
        stmt = (
            update(A2ATask)
            .where(
                A2ATask.id == task_id,
                A2ATask.status.in_(("submitted", "working", "input_required")),
            )
            .values(
                approval_id=approval_id,
                status=status,
            )
            .returning(A2ATask)
            .execution_options(populate_existing=True)
        )
        task = (await session.execute(stmt)).scalars().first()
        if task is not None:
            await session.flush()
            event = await _append_event(
                session,
                task_id=task_id,
                event_type="approval_linked",
                payload={"approval_id": approval_id, "status": status},
            )
            return task, event

        task = await session.get(A2ATask, task_id)
        return task, None

    @staticmethod
    async def get_task(session: AsyncSession, task_id: str) -> Optional[A2ATask]:
        """Fetch a task by ID."""
        if not _is_storable_task_text(task_id) or not task_id:
            return None
        return await session.get(A2ATask, task_id)

    @staticmethod
    async def get_task_events(
        session: AsyncSession,
        task_id: str,
        after_seq: int = 0,
        limit: int = 100,
    ) -> list[TaskEvent]:
        """Fetch audit events for a task ordered by event_seq strictly ascending."""
        if not _is_storable_task_text(task_id) or not task_id:
            return []
        # Boundary types are not trusted: a str/bool/float cursor or limit
        # must degrade to the defaults instead of raising TypeError in SQL.
        after_seq = after_seq if type(after_seq) is int and after_seq > 0 else 0
        limit = limit if type(limit) is int else 100
        stmt = (
            select(TaskEvent)
            .where(
                TaskEvent.task_id == task_id,
                TaskEvent.event_seq > after_seq,
            )
            .order_by(TaskEvent.event_seq.asc()).limit(min(max(limit, 1), 100))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def list_tasks(
        session: AsyncSession,
        page: int = 1,
        limit: int = 50,
        status: Optional[str] = None,
        context_id: Optional[str] = None,
        offset: Optional[int] = None,
    ) -> list[A2ATask]:
        """List tasks with optional status/context filters (stable ordering)."""
        # Clamp the window at the boundary: non-int or non-positive page /
        # limit values would otherwise emit a negative OFFSET (PostgreSQL
        # rejects it with a 500) or an unbounded scan. An explicit offset
        # lets callers fetch limit+1 rows for an exact has-more probe
        # without shifting the page window.
        page = page if type(page) is int and page >= 1 else 1
        limit = min(limit, 10000) if type(limit) is int and limit >= 1 else 50
        if type(offset) is not int or offset < 0:
            offset = (page - 1) * limit
        if offset > 2**63 - 1:
            return []
        if type(status) is not str:
            status = None
        elif status and not _is_storable_task_text(status):
            return []
        if type(context_id) is not str:
            context_id = None
        elif context_id and not _is_storable_task_text(context_id):
            return []
        stmt = select(A2ATask).order_by(A2ATask.created_at.desc(), A2ATask.id.desc())
        if status:
            stmt = stmt.where(A2ATask.status == status)
        if context_id:
            stmt = stmt.where(A2ATask.context_id == context_id)
        stmt = stmt.offset(offset).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def list_room_tasks(
        session: AsyncSession,
        room_id: str,
        page: int = 1,
        limit: int = 50,
        status: Optional[str] = None,
    ) -> list[A2ATask]:
        """List tasks for a room with optional status filter."""
        page = page if type(page) is int and page >= 1 else 1
        limit = min(limit, 10000) if type(limit) is int and limit >= 1 else 50
        if (page - 1) * limit > 2**63 - 1:
            return []
        if not _is_storable_task_text(room_id) or not room_id:
            return []
        if type(status) is not str:
            status = None
        elif status and not _is_storable_task_text(status):
            return []
        stmt = (
            select(A2ATask)
            .where(A2ATask.room_id == room_id)
            .order_by(A2ATask.created_at.desc(), A2ATask.id)
        )
        if status:
            stmt = stmt.where(A2ATask.status == status)
        stmt = stmt.offset((page - 1) * limit).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def expire_stale_tasks(
        session: AsyncSession,
        timeout_seconds: int,
        room_id: str | None = None,
    ) -> list[A2ATask]:
        """Expire stale active tasks beyond timeout cutoff."""
        if type(timeout_seconds) is not int or timeout_seconds < 0:
            raise ValueError("Invalid task expiry timeout")
        if timeout_seconds > MAX_TASK_EXPIRY_TIMEOUT_SECONDS:
            raise ValueError("Invalid task expiry timeout")
        if room_id is not None and (not _is_storable_task_text(room_id) or not room_id):
            return []
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=timeout_seconds)
        stmt = select(A2ATask).where(
            A2ATask.status.in_(("submitted", "working")),
            A2ATask.created_at < cutoff,
        )
        if room_id is not None:
            stmt = stmt.where(A2ATask.room_id == room_id)
        stmt = stmt.order_by(A2ATask.created_at, A2ATask.id).limit(TASK_EXPIRY_BATCH_SIZE)
        res = await session.execute(stmt)
        stale_tasks = list(res.scalars().all())

        expired: list[A2ATask] = []
        for task in stale_tasks:
            t, _, res_code = await TaskService.fail_task(
                session,
                task.id,
                error=f"Task timed out after {timeout_seconds} seconds",
            )
            if res_code == "failed" and t:
                expired.append(t)
        return expired
