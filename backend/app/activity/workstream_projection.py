"""Projection helpers turning workstream metadata into API views."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import cast

from app.activity.workstream_models import (
    AssistantWorkstream,
    PhaseCode,
    PublicWorkState,
    WorkstreamMetadataRecord,
    WorkstreamTaskRef,
    _contains_secret_like_text,
)
from app.core.text import normalize_visible_name
from app.core.timestamps import as_utc
from app.helper import work_state as work_state_store

def internal_work_state(state: PublicWorkState) -> work_state_store.WorkState:
    return cast(work_state_store.WorkState, "needs_review" if state == "review" else state)


def _iso_ns(value_ns: int) -> str:
    if isinstance(value_ns, bool) or not isinstance(value_ns, int) or value_ns < 0:
        raise ValueError("Invalid timestamp nanoseconds")
    try:
        return datetime.fromtimestamp(value_ns / 1_000_000_000, timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("Timestamp nanoseconds out of range") from exc


def _datetime_ns(value: datetime) -> int:
    if not isinstance(value, datetime):
        raise ValueError("Invalid datetime")
    ts = as_utc(value).timestamp()
    if not math.isfinite(ts) or ts < 0:
        raise ValueError("Timestamp out of range")
    return int(ts * 1_000_000_000)


def _fallback_phase(state: PublicWorkState) -> PhaseCode | None:
    if state == "blocked":
        return "blocked_input"
    if state == "review":
        return "awaiting_review"
    if state == "idle":
        return "idle"
    return None


def build_workstream_view(
    *,
    seat_id: str,
    seat_name: str,
    base_state: work_state_store.SeatWorkStateRecord,
    metadata: WorkstreamMetadataRecord | None,
    active_task: WorkstreamTaskRef | None,
    latest_activity_ns: int | None,
) -> AssistantWorkstream:
    if metadata is not None:
        state = metadata.work_state
        phase = metadata.phase_code
        current_action = metadata.current_action
        next_step = metadata.next_step
        blocker_hint = metadata.blocker_hint
        artifact_ref = metadata.artifact_ref
        collapsed = metadata.collapsed_heartbeats
        updated_ns = metadata.updated_at
    else:
        state = cast(PublicWorkState, "review" if base_state.work_state == "needs_review" else base_state.work_state)
        phase = _fallback_phase(state)
        current_action = None
        next_step = None
        blocker_hint = None
        artifact_ref = None
        collapsed = 0
        updated_ns = base_state.updated_at or 0
    if latest_activity_ns is not None and (isinstance(latest_activity_ns, bool) or not isinstance(latest_activity_ns, int) or latest_activity_ns < 0):
        raise ValueError("Invalid latest_activity_ns")
    if latest_activity_ns is not None:
        updated_ns = max(updated_ns, latest_activity_ns)
    clean_seat_name = normalize_visible_name(seat_name) or "Assistant"
    if _contains_secret_like_text(clean_seat_name):
        clean_seat_name = "Assistant"
    return AssistantWorkstream(
        seat_id=seat_id,
        seat_name=clean_seat_name,
        work_state=state,
        phase_code=phase,
        current_action=current_action,
        next_step=next_step,
        blocker_hint=blocker_hint,
        artifact_ref=artifact_ref,
        active_task=active_task,
        updated_at=_iso_ns(updated_ns) if updated_ns else None,
        collapsed_heartbeats=collapsed,
    )


_WORK_STATE_PRIORITY: dict[str, int] = {"blocked": 0, "review": 1, "working": 2, "idle": 3}


def sort_workstreams(views: list[AssistantWorkstream]) -> list[AssistantWorkstream]:
    def key(view: AssistantWorkstream) -> tuple[int, float, str]:
        timestamp = 0.0
        if view.updated_at:
            timestamp = as_utc(datetime.fromisoformat(view.updated_at.replace("Z", "+00:00"))).timestamp()
        return (_WORK_STATE_PRIORITY[view.work_state], -timestamp, view.seat_id)

    return sorted(views, key=key)
