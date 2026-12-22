"""Wire schemas for the WP4 activity API.

Every inbound model is ``extra="forbid"``: any unexpected key — including
body-carrying fields like ``payload``, ``content``, ``params``,
``params_hash``, ``digest``, ``body``, ``to``, ``subject``, ``text`` or
``message`` — is rejected with 422. The worker's outbound allowlist is
generated from these OpenAPI models.

Checkpoint ``created_at`` stays a raw string: the EIP-191 message
(``"MAPR1-LEDGER-CHECKPOINT " + canonicalJson(payload)``) covers the exact
ISO text the worker emitted, so re-serializing a parsed datetime would
break signature verification whenever the sender used a different
precision.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.text import has_visually_blank_chars
from app.core.timestamps import validate_client_timestamp


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


_HEAD_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_SIGNATURE_RE = re.compile(r"^0x[0-9a-fA-F]{130}$")

MAX_BATCH = 100
MAX_LIMIT = 200
MAX_POSTGRES_INTEGER = 2**31 - 1


def parse_iso_datetime(value: str, *, field: str = "created_at") -> datetime:
    """Parse an ISO-8601 timestamp; naive values are treated as UTC."""
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 64
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    ):
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def reject_unicode_control_text(value: str, *, field: str) -> str:
    """Reject invisible/control text in single-line metadata identifiers."""
    if (
        any(unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for char in value)
        or has_visually_blank_chars(value)
    ):
        raise ValueError(f"{field} must not contain Unicode control characters")
    return value


class SafeActivityEventIn(_Strict):
    """Whitelist mirror of ``SafeActivityEvent`` in workers activity.ts
    (plus the Hub-only ``app``/``stream_seq`` metadata fields)."""

    id: str = Field(min_length=1, max_length=36)
    room_id: str = Field(min_length=1, max_length=36)
    actor_kind: Literal["human", "agent", "helper", "system"]
    actor_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=48)
    app: Optional[str] = Field(default=None, max_length=32)
    status: Optional[str] = Field(default=None, max_length=24)
    subject_id: Optional[str] = Field(default=None, max_length=64)
    stream_seq: Optional[int] = Field(default=None, ge=0, le=MAX_POSTGRES_INTEGER)
    created_at: datetime

    @field_validator("stream_seq", mode="before")
    @classmethod
    def _check_stream_seq_integer(cls, v):
        if v is not None and type(v) is not int:
            raise ValueError("stream_seq must be an integer")
        return v

    @field_validator("created_at")
    @classmethod
    def _check_client_created_at(cls, v: datetime) -> datetime:
        checked = v if v.tzinfo is not None else v.replace(tzinfo=timezone.utc)
        validate_client_timestamp(checked, field="created_at")
        return checked

    @field_validator("id", "room_id", "actor_id", "kind", "app", "status", "subject_id")
    @classmethod
    def _check_control_text(cls, v: str | None) -> str | None:
        if v is not None:
            reject_unicode_control_text(v, field="activity metadata")
        return v


class ActivityEventBatchIn(_Strict):
    events: list[SafeActivityEventIn] = Field(default_factory=list, max_length=MAX_BATCH)


class SignedCheckpointIn(_Strict):
    """Mirror of ``SignedLedgerCheckpoint`` in workers activity.ts.

    ``signer`` is the EIP-191 signer address; ``created_at`` is kept as the
    verbatim signed string so the canonical message can be rebuilt exactly.
    """

    version: Literal[1]
    room_id: str = Field(min_length=1, max_length=36)
    stream_id: str = Field(min_length=1, max_length=64)
    head_seq: int = Field(ge=0, le=MAX_POSTGRES_INTEGER)
    head_hash: str
    entry_count: int = Field(ge=0, le=MAX_POSTGRES_INTEGER)
    created_at: str = Field(min_length=1, max_length=64)
    signer: str = Field(min_length=42, max_length=42)
    signature: str = Field(min_length=132, max_length=132)

    @field_validator("room_id", "stream_id")
    @classmethod
    def _check_control_text(cls, v: str) -> str:
        return reject_unicode_control_text(v, field="checkpoint metadata")

    @field_validator("head_hash")
    @classmethod
    def _check_hash(cls, v: str) -> str:
        if not _HEAD_HASH_RE.fullmatch(v):
            raise ValueError("head_hash must be 64 lowercase hex chars")
        return v

    @field_validator("signer")
    @classmethod
    def _check_signer(cls, v: str) -> str:
        if not _ADDRESS_RE.fullmatch(v):
            raise ValueError("signer must be a 0x-prefixed address")
        return v

    @field_validator("signature")
    @classmethod
    def _check_signature(cls, v: str) -> str:
        if not _SIGNATURE_RE.fullmatch(v):
            raise ValueError("signature must be 0x-prefixed 65-byte hex")
        return v

    @field_validator("created_at")
    @classmethod
    def _check_created_at(cls, v: str) -> str:
        parsed = parse_iso_datetime(v)
        checked = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        validate_client_timestamp(checked, field="checkpoint created_at")
        return v

    def signed_payload(self) -> dict:
        """The exact object the worker canonicalized before signing."""
        return {
            "version": self.version,
            "room_id": self.room_id,
            "stream_id": self.stream_id,
            "head_seq": self.head_seq,
            "head_hash": self.head_hash,
            "entry_count": self.entry_count,
            "created_at": self.created_at,
        }

    def checkpoint_at(self) -> datetime:
        return parse_iso_datetime(self.created_at)

    @field_validator("head_seq", "entry_count", mode="before")
    @classmethod
    def _check_checkpoint_integer(cls, v):
        if type(v) is not int:
            raise ValueError("checkpoint integer fields must be integers")
        return v


class CheckpointBatchIn(_Strict):
    checkpoints: list[SignedCheckpointIn] = Field(
        default_factory=list, max_length=MAX_BATCH
    )


class IngestResult(_Strict):
    accepted: int = Field(ge=0, le=MAX_POSTGRES_INTEGER)
    duplicates: int = Field(ge=0, le=MAX_POSTGRES_INTEGER)

    @field_validator("accepted", "duplicates", mode="before")
    @classmethod
    def _check_ingest_counts(cls, v):
        if type(v) is not int:
            raise ValueError("ingest counts must be integers")
        return v


class ActivityItem(_Strict):
    id: str
    source: str  # "activity" | "task_event" | "approval"
    actor_kind: Optional[str]
    actor_id: Optional[str]
    kind: str
    app: Optional[str] = None
    status: Optional[str] = None
    subject_id: Optional[str] = None
    stream_seq: Optional[int] = None
    reported_by: Optional[str] = None
    created_at: Optional[str] = None
    # Only populated for Hub-cleartext (non-XMTP) rooms — see service.py.
    title: Optional[str] = None


class CheckpointView(_Strict):
    id: str
    stream_id: str
    signer_address: str
    head_seq: int
    head_hash: str
    entry_count: int
    signature: str
    reported_by: Optional[str] = None
    checkpoint_at: str
    created_at: str


class ActivityFeed(_Strict):
    room_id: str
    items: list[ActivityItem]
    checkpoints: list[CheckpointView]
    count: int
