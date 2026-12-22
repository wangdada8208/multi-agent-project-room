"""Serialization codec for ephemeral workstream metadata records."""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator

from app.activity.workstream_models import (
    PhaseCode,
    PublicWorkState,
    WorkstreamArtifactRef,
    WorkstreamMetadataRecord,
    _clean_short_text,
    _Strict,
)
from app.core.json_boundary import json_text_has_nonfinite_number
from app.helper import work_state as work_state_store

class _StoredWire(_Strict):
    v: Literal[1]
    seat_id: str = Field(min_length=1, max_length=64)
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str = Field(max_length=120)
    next_step: str = Field(max_length=120)
    blocker_hint: str | None = Field(default=None, max_length=120)
    artifact_ref: WorkstreamArtifactRef | None = None
    updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)
    collapsed_heartbeats: int = Field(strict=True, ge=1)
    epoch: int | None = Field(default=None, strict=True, gt=0, le=work_state_store.MAX_ORDERING_INTEGER)
    seq: int | None = Field(default=None, strict=True, gt=0, le=work_state_store.MAX_ORDERING_INTEGER)
    fingerprint: str = Field(min_length=64, max_length=64)

    @model_validator(mode="after")
    def _ordering_pair(self) -> "_StoredWire":
        if (self.epoch is None) != (self.seq is None):
            raise ValueError("epoch and seq must be supplied together")
        return self

    @field_validator("seat_id")
    @classmethod
    def _safe_seat_id(cls, value: str) -> str:
        if ":" in value or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value):
            raise ValueError("invalid seat_id")
        return value

    @field_validator("collapsed_heartbeats")
    @classmethod
    def _cap_collapsed_heartbeats(cls, value: int) -> int:
        if value > 2**63 - 1:
            raise ValueError("collapsed_heartbeats exceeds BIGINT range")
        return value

    @field_validator("fingerprint")
    @classmethod
    def _hex_fingerprint(cls, value: str) -> str:
        if any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("fingerprint must be lowercase hex")
        return value

    @field_validator("current_action", "next_step", "blocker_hint")
    @classmethod
    def _safe_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _clean_short_text(value, max_length=120, field_name=info.field_name)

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


_MAX_STORED_WIRE_BYTES = 16384


def _is_storable_wire_input(raw: object) -> bool:
    if isinstance(raw, bytes):
        return len(raw) <= _MAX_STORED_WIRE_BYTES and b"\0" not in raw
    if isinstance(raw, str):
        return (
            len(raw) <= _MAX_STORED_WIRE_BYTES
            and "\0" not in raw
            and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw)
            and len(raw.encode("utf-8")) <= _MAX_STORED_WIRE_BYTES
        )
    return False


def _parse_stored(raw: object, seat_id: str) -> WorkstreamMetadataRecord | None:
    if (
        not isinstance(seat_id, str)
        or not seat_id
        or len(seat_id) > 64
        or ":" in seat_id
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in seat_id)
    ):
        return None
    if not _is_storable_wire_input(raw):
        return None
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if not isinstance(raw, str) or json_text_has_nonfinite_number(raw):
            return None
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("seat_id") != seat_id:
            return None
        return _record_from_wire(_StoredWire.model_validate(data))
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    except RecursionError:
        return None
