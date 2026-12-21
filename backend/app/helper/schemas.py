"""Wire format between Hub, website and local helper.

Field names must match workers/xmtp-member/src/helper/types.ts and frontend/src/lib/localHelper.ts.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app.core.text import has_invisible_identity_chars, normalize_visible_name
from app.core.timestamps import validate_client_timestamp


def _room_id(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in value)
    ):
        raise ValueError("invalid room_id")
    return value

AgentKind = Literal["claude-code", "codex", "gemini-cli", "cli-agent", "openai-compatible", "webhook", "http-model", "cloud-agent"]
GroupStatus = Literal["pending", "added", "removed"]
SeatStatus = Literal["starting", "running", "crashed", "stopped", "revoked"]
SeatSource = Literal["helper", "invite"]
# 信任分级（借鉴 agentroom.chat 的诚实分级）：席位回话时明文会流向的边界。
# local-cli=只在本机；cloud-api=发给第三方云接口；custom-webhook=发给用户自配地址。
TrustTier = Literal["local-cli", "cloud-api", "custom-webhook"]

TRUST_TIER_BY_KIND: dict[str, TrustTier] = {
    "claude-code": "local-cli",
    "codex": "local-cli",
    "gemini-cli": "local-cli",
    "cli-agent": "local-cli",
    "openai-compatible": "cloud-api",
    "http-model": "cloud-api",
    "webhook": "custom-webhook",
    # 通过可复用邀请自助注册的云端 Agent：明文会流到对方云端，分级 cloud-api。
    "cloud-agent": "cloud-api",
}


def trust_tier(kind: str) -> TrustTier:
    return TRUST_TIER_BY_KIND.get(kind, "custom-webhook")

_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
# agent_key 会拼进本机文件路径（~/.mapr/agents/<key>.secret），只放行
# [a-z0-9-] 裸键与 magpie:/manual: 前缀形态，杜绝路径分隔符与冒号滥用。
_AGENT_KEY = re.compile(r"^([a-z0-9][a-z0-9-]{0,62}|magpie:[a-z0-9][a-z0-9-]{0,62}|manual:[0-9a-f-]{36})$")
_SEAT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_HEARTBEAT_ROOM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,35}$")
_AGENT_KIND_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _address(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid address")
    if not _ADDRESS.fullmatch(value):
        raise ValueError("invalid address")
    return value.lower()


def _agent_key(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid agent_key")
    if not _AGENT_KEY.fullmatch(value):
        raise ValueError("invalid agent_key")
    # agent-<owner-prefix>- plus the key must fit users.username (64 chars).
    if len(value) > 45:
        raise ValueError("agent_key too long")
    return value


# ── human (logged-in website user) ──

class PairingCodeResponse(_Strict):
    code: str
    expires_at: str
    install_command: str


class JoinTicketRequest(_Strict):
    room_id: str = Field(min_length=1, max_length=36)
    agent_key: str = Field(max_length=64)
    owner_xmtp_address: str

    _check_key = field_validator("agent_key")(_agent_key)
    _check_address = field_validator("owner_xmtp_address")(_address)
    _check_room_id = field_validator("room_id")(_room_id)


class JoinTicketResponse(_Strict):
    ticket: str
    expires_at: str


class HelperDeviceView(_Strict):
    id: str
    device_name: str
    platform: str
    created_at: str
    last_seen_at: Optional[str]
    revoked: bool


class SeatView(_Strict):
    seat_id: str
    room_id: str
    agent_user_id: str
    agent_display_name: str
    owner_user_id: str
    kind: AgentKind
    trust_tier: TrustTier
    xmtp_address: str
    group_status: GroupStatus
    source: SeatSource
    paused_at: Optional[str]


class SeatPeer(_Strict):
    """房间里某个席位的最小公开信息；同群成员本来就能看到彼此的 XMTP 地址。"""

    agent_display_name: str
    kind: AgentKind
    trust_tier: TrustTier
    xmtp_address: str
    source: SeatSource
    paused_at: Optional[str]


# ── helper (Bearer helper token) ──

class PairRequest(_Strict):
    code: SecretStr
    device_name: str = Field(min_length=1, max_length=64)
    platform: Literal["darwin", "linux", "win32"]

    @field_validator("device_name")
    @classmethod
    def _clean_device_name(cls, value: str) -> str:
        cleaned = normalize_visible_name(value)
        if cleaned is None:
            raise ValueError("设备名不能为空白或不可见字符")
        return cleaned


class PairResponse(_Strict):
    helper_id: str
    helper_token: str
    owner_user_id: str
    owner_display_name: str


class HubRoom(_Strict):
    id: str
    name: str
    xmtp_group_id: Optional[str]
    role: Literal["owner", "member", "viewer"]


class _SeatCommon(_Strict):
    agent_key: str = Field(max_length=64)
    kind: AgentKind
    display_name: str = Field(min_length=1, max_length=64)
    xmtp_address: str

    _check_key = field_validator("agent_key")(_agent_key)
    _check_address = field_validator("xmtp_address")(_address)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        cleaned = normalize_visible_name(value)
        if cleaned is None:
            raise ValueError("助手显示名不能为空白或不可见字符")
        return cleaned


class CreateSeatViaTicket(_SeatCommon):
    via: Literal["ticket"]
    ticket: SecretStr


class CreateSeatViaLocal(_SeatCommon):
    via: Literal["local"]
    room_id: str = Field(min_length=1, max_length=36)

    _check_room_id = field_validator("room_id")(_room_id)


CreateSeatRequest = Union[CreateSeatViaTicket, CreateSeatViaLocal]


class SeatGrant(_Strict):
    seat_id: str
    room_id: str
    room_name: str
    agent_user_id: str
    agent_username: str
    agent_token: str
    xmtp_group_id: Optional[str]
    allowed_senders: list[str]


class SeatStatusResponse(_Strict):
    xmtp_group_id: Optional[str]
    group_status: GroupStatus


class AgentSeatStatus(_Strict):
    """云端 Agent 自查视图（GET /api/v1/agent-seats/{id}）。

    被撤席位也必须可读：移除通知可能丢失，云端 Agent 靠这个端点 fail-closed。
    """

    seat_id: str
    room_id: str
    source: SeatSource
    group_status: GroupStatus
    paused_at: Optional[str]
    removed_at: Optional[str]


class HeartbeatAgent(_Strict):
    key: str = Field(max_length=64)
    kind: str = Field(max_length=32)
    version: Optional[str] = Field(default=None, max_length=64)

    _check_key = field_validator("key")(_agent_key)

    @field_validator("kind")
    @classmethod
    def _check_kind_token(cls, value: str) -> str:
        if not _AGENT_KIND_TOKEN.fullmatch(value):
            raise ValueError("invalid agent kind")
        return value

    @field_validator("version")
    @classmethod
    def _check_version_text(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and has_invisible_identity_chars(value):
            raise ValueError("invalid agent version")
        return value


class HeartbeatSeat(_Strict):
    seat_id: str = Field(min_length=1, max_length=64)
    status: SeatStatus

    @field_validator("seat_id")
    @classmethod
    def _check_seat_id(cls, value: str) -> str:
        if not _SEAT_ID.fullmatch(value):
            raise ValueError("invalid seat_id")
        return value


class HeartbeatRequest(_Strict):
    agents: list[HeartbeatAgent] = Field(default_factory=list, max_length=32)
    seats: list[HeartbeatSeat] = Field(default_factory=list, max_length=256)
    since_revocation_ts: AwareDatetime | None = None
    settings_version: dict[
        Annotated[str, Field(min_length=1, max_length=36)],
        Annotated[int, Field(ge=-1, le=2147483647, strict=True)],
    ] | None = Field(default=None, max_length=256)

    @field_validator("since_revocation_ts")
    @classmethod
    def _check_since_revocation_ts(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            validate_client_timestamp(value, field="since_revocation_ts")
        return value

    @field_validator("settings_version")
    @classmethod
    def _check_settings_version_room_ids(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        if value is not None:
            for room_id in value:
                if not _HEARTBEAT_ROOM_ID.fullmatch(room_id):
                    raise ValueError("invalid settings_version room id")
        return value

    @model_validator(mode="after")
    def _check_unique_entries(self) -> "HeartbeatRequest":
        seat_ids = [seat.seat_id for seat in self.seats]
        if len(seat_ids) != len(set(seat_ids)):
            raise ValueError("duplicate seat_id in heartbeat")
        agent_keys = [agent.key for agent in self.agents]
        if len(agent_keys) != len(set(agent_keys)):
            raise ValueError("duplicate agent key in heartbeat")
        return self


class HeartbeatRoom(_Strict):
    """心跳顺带下发的房间安全元数据（Hub 建议；本机规则永远优先）。

    settings_json 只装模板键与 House Rules 建议，绝不装正文。
    """

    id: str
    settings_version: int
    settings_json: Optional[dict]


class HeartbeatResponse(_Strict):
    revoked: bool
    seats_to_stop: list[str]
    # WP5：暂停只停进程不删数据，绝不复用 seats_to_stop（那会触发本机
    # 数据清理）。
    seats_to_pause: list[str] = Field(default_factory=list)
    rooms: list[HeartbeatRoom] = Field(default_factory=list)
    revocation_cursor: str | None = None


class LocalHelperSessionRequest(_Strict):
    instance: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    seat_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
