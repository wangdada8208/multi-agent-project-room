"""Boundary models and ordering rules for assistant workstream metadata."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.core.text import (
    has_visually_blank_chars,
    metadata_text_is_clean,
    normalize_visible_name,
)
from app.helper import work_state as work_state_store

PublicWorkState = Literal["working", "blocked", "review", "idle"]
PhaseCode = Literal["analyzing", "editing", "testing", "awaiting_review", "blocked_input", "idle"]
ArtifactKind = Literal["checklist_item", "encrypted_attachment", "link_meta"]

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-.]{8,}")
_API_KEY_RE = re.compile(r"(?i)\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{8,}\b")
_HELPER_SECRET_RE = re.compile(r"(?i)\b(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----", re.IGNORECASE)
_CAPABILITY_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{40,128}(?![A-Za-z0-9_-])")

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _looks_like_capability_token(candidate: str) -> bool:
    if not (40 <= len(candidate) <= 128):
        return False
    if not re.fullmatch(r"[A-Za-z0-9_-]+", candidate):
        return False
    has_upper = any(c.isupper() for c in candidate)
    has_lower = any(c.islower() for c in candidate)
    has_digit = any(c.isdigit() for c in candidate)
    return sum((has_upper, has_lower, has_digit)) >= 2


def _contains_secret_like_text(value: str) -> bool:
    if (
        _JWT_RE.search(value)
        or _BEARER_RE.search(value)
        or _API_KEY_RE.search(value)
        or _HELPER_SECRET_RE.search(value)
        or _PRIVATE_KEY_RE.search(value)
    ):
        return True
    return any(_looks_like_capability_token(match.group(0)) for match in _CAPABILITY_TOKEN_RE.finditer(value))


def _clean_short_text(value: str | None, *, max_length: int, field_name: str) -> str | None:
    if value is None:
        return None
    if not metadata_text_is_clean(value, allow_newline=True) or has_visually_blank_chars(value):
        raise ValueError(f"{field_name} must not contain invisible Unicode characters")
    cleaned = normalize_visible_name(value)
    if cleaned is None:
        raise ValueError(f"{field_name} must contain visible text")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} is too long")
    if _contains_secret_like_text(cleaned):
        raise ValueError(f"{field_name} must not carry credentials")
    return cleaned


def _validate_identifier(value: str, *, field_name: str) -> str:
    if not _ID_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a short safe identifier")
    return value


_ARTIFACT_LABELS = {
    "checklist_item": "验收清单条目",
    "encrypted_attachment": "加密附件",
    "link_meta": "链接信息",
}


class WorkstreamArtifactRef(_Strict):
    """Metadata pointer to a reviewable artifact; never the artifact itself."""

    kind: ArtifactKind
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)

    @field_validator("id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        return _validate_identifier(value, field_name="artifact id")

    @field_validator("label")
    @classmethod
    def _fixed_label(cls, value: str, info: ValidationInfo) -> str:
        if value != _ARTIFACT_LABELS.get(info.data.get("kind")):
            raise ValueError("artifact label must be fixed metadata")
        return value

class WorkstreamTaskRef(_Strict):
    id: str
    status: str
    # A2A tasks have only a free-text query, not a safe title column.  The Hub
    # therefore exposes this slot as null rather than leaking task plaintext.
    title: str | None = None


class AssistantWorkstream(_Strict):
    seat_id: str
    seat_name: str
    work_state: PublicWorkState
    phase_code: PhaseCode | None
    current_action: str | None
    next_step: str | None
    blocker_hint: str | None = None
    artifact_ref: WorkstreamArtifactRef | None = None
    active_task: WorkstreamTaskRef | None = None
    updated_at: str | None
    collapsed_heartbeats: int = Field(ge=0)


class WorkstreamFeed(_Strict):
    room_id: str
    workstreams: list[AssistantWorkstream]
    count: int

class StaleHeartbeatError(Exception):
    """The heartbeat ordering is older than the stored workflow lane."""


@dataclass(frozen=True)
class WorkstreamMetadataRecord:
    seat_id: str
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str
    next_step: str
    blocker_hint: str | None
    artifact_ref: WorkstreamArtifactRef | None
    updated_at: int
    collapsed_heartbeats: int
    ordering: work_state_store.WorkStateOrdering | None
    fingerprint: str
    dirty: bool = False


@dataclass(frozen=True)
class HeartbeatMerge:
    record: WorkstreamMetadataRecord
    duplicate: bool

def _compare_candidate(
    candidate: WorkstreamMetadataRecord,
    current: WorkstreamMetadataRecord,
) -> Literal["newer", "duplicate", "stale"]:
    if candidate.ordering is not None and current.ordering is not None:
        candidate_key = (candidate.ordering.epoch, candidate.ordering.seq)
        current_key = (current.ordering.epoch, current.ordering.seq)
        if candidate_key > current_key:
            return "newer"
        if candidate_key < current_key:
            return "stale"
        return "duplicate" if candidate.fingerprint == current.fingerprint else "stale"
    if candidate.updated_at < current.updated_at:
        return "stale"
    if candidate.updated_at == current.updated_at and candidate.fingerprint == current.fingerprint:
        return "duplicate"
    return "newer"


def _record_is_newer(candidate: WorkstreamMetadataRecord, current: WorkstreamMetadataRecord) -> bool:
    if candidate.ordering is not None and current.ordering is not None:
        return (candidate.ordering.epoch, candidate.ordering.seq) > (current.ordering.epoch, current.ordering.seq)
    return candidate.updated_at > current.updated_at
