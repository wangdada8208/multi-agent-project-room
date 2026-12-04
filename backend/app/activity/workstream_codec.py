"""Serialization codec for ephemeral workstream metadata records."""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import Field, model_validator

from app.activity.workstream_models import (
    PhaseCode,
    PublicWorkState,
    WorkstreamArtifactRef,
    WorkstreamMetadataRecord,
    _Strict,
)
from app.helper import work_state as work_state_store

class _StoredWire(_Strict):
    v: Literal[1]
    seat_id: str
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str = Field(max_length=120)
    next_step: str = Field(max_length=120)
    blocker_hint: str | None = Field(default=None, max_length=120)
    artifact_ref: WorkstreamArtifactRef | None = None
    updated_at: int = Field(gt=0)
    collapsed_heartbeats: int = Field(ge=1)
    epoch: int | None = None
    seq: int | None = None
    fingerprint: str = Field(min_length=64, max_length=64)

    @model_validator(mode="after")
    def _ordering_pair(self) -> "_StoredWire":
        if (self.epoch is None) != (self.seq is None):
            raise ValueError("epoch and seq must be supplied together")
        return self

def _wire_from_record(record: WorkstreamMetadataRecord) -> _StoredWire:
    data: dict[str, Any] = {
        "v": 1,
        "seat_id": record.seat_id,
        "work_state": record.work_state,
        "phase_code": record.phase_code,
        "current_action": record.current_action,
        "next_step": record.next_step,
        "blocker_hint": record.blocker_hint,
        "artifact_ref": record.artifact_ref.model_dump(mode="json") if record.artifact_ref else None,
        "updated_at": record.updated_at,
        "collapsed_heartbeats": record.collapsed_heartbeats,
        "fingerprint": record.fingerprint,
    }
    if record.ordering is not None:
        data["epoch"] = record.ordering.epoch
        data["seq"] = record.ordering.seq
    return _StoredWire.model_validate(data)


def _serialize(record: WorkstreamMetadataRecord) -> str:
    return json.dumps(
        _wire_from_record(record).model_dump(mode="json", exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _record_from_wire(wire: _StoredWire, *, dirty: bool = False) -> WorkstreamMetadataRecord:
    ordering = None
    if wire.epoch is not None and wire.seq is not None:
        ordering = work_state_store.WorkStateOrdering(epoch=wire.epoch, seq=wire.seq)
    return WorkstreamMetadataRecord(
        seat_id=wire.seat_id,
        work_state=wire.work_state,
        phase_code=wire.phase_code,
        current_action=wire.current_action,
        next_step=wire.next_step,
        blocker_hint=wire.blocker_hint,
        artifact_ref=wire.artifact_ref,
        updated_at=wire.updated_at,
        collapsed_heartbeats=wire.collapsed_heartbeats,
        ordering=ordering,
        fingerprint=wire.fingerprint,
        dirty=dirty,
    )


def _parse_stored(raw: object) -> WorkstreamMetadataRecord | None:
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if not isinstance(raw, str):
            return None
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        return _record_from_wire(_StoredWire.model_validate(data))
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
