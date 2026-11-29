"""Source anchors tying every executable model to the production code.

The models are intentionally small.  These anchors are the anti-staleness
contract: if a guarded line or architectural ordering changes, the suite stops
and reports a modeling-error candidate instead of silently reusing an old proof.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Anchor:
    id: str
    model: str
    path: str
    pattern: str
    meaning: str


def A(id: str, model: str, path: str, pattern: str, meaning: str) -> Anchor:
    return Anchor(id, model, path, pattern, meaning)


ANCHORS = [
    A("m1.capacity.conditional-update", "room-membership", "backend/app/api/invites.py",
      r"RoomInvite\.use_count < RoomInvite\.max_uses", "invite capacity is a conditional UPDATE"),
    A("m1.capacity.rowcount", "room-membership", "backend/app/api/invites.py",
      r"return result\.rowcount == 1", "capacity success is judged by rowcount"),
    A("m1.approval.pending-claim", "room-membership", "backend/app/api/invites.py",
      r"RoomInviteRedemption\.id == redemption_id,[\s\S]{0,240}?RoomInviteRedemption\.status == \"pending\"",
      "approval claims only a pending redemption"),
    A("m1.approval.atomic-rollback", "room-membership", "backend/app/api/invites.py",
      r"Roll back the capacity consumption above atomically\.[\s\S]{0,120}?await db\.rollback\(\)",
      "failed approval rolls capacity back in the same transaction"),
    A("m1.revoke.pending-cascade", "room-membership", "backend/app/api/invites.py",
      r"update\(RoomInviteRedemption\)[\s\S]{0,300}?status=\"revoked\"",
      "invite revocation cascades pending redemptions"),
    A("m1.owner.room-row-lock", "room-membership", "backend/app/api/permissions.py",
      r"def _lock_room_for_owner_transition[\s\S]{0,500}?with_for_update",
      "owner transitions take the parent room row lock on PostgreSQL"),
    A("m1.owner.count-under-lock", "room-membership", "backend/app/api/permissions.py",
      r"await _lock_room_for_owner_transition\(db, room_id\)[\s\S]{0,340}?if owner_count <= 1:",
      "owner survival count is checked inside the serialized room-row critical section"),
    A("m1.remove.hub-delete", "room-membership", "backend/app/api/permissions.py",
      r"await db\.delete\(perm\)", "backend member removal deletes the Hub row directly"),
    A("m1.remove.frontend-group-first", "room-membership", "frontend/src/components/panels/PermissionsPanel.tsx",
      r"removeAddressFromXmtpGroup[\s\S]{0,1800}?method: \"DELETE\"",
      "the shipped panel attempts XMTP removal before Hub deletion"),
    A("m2.lua.atomic-check-reserve", "rate-limit", "backend/app/auth/rate_limit.py",
      r"ZCARD[\s\S]{0,700}?ZADD", "Redis threshold check and reservation are inside one Lua script"),
    A("m2.fallback.private-bucket", "rate-limit", "backend/app/auth/rate_limit.py",
      r"def _fallback_check_and_reserve[\s\S]{0,700}?_attempts\[key\]\.append\(member\)",
      "fallback admission uses process-local attempt lists"),
    A("m2.fallback.mirror-always", "rate-limit", "backend/app/auth/rate_limit.py",
      r"The in-process mirror is always updated", "Redis-served writes also update process memory"),
    A("m2.recovery.merge-before-eval", "rate-limit", "backend/app/auth/rate_limit.py",
      r"_sync_fallback_to_redis_async\(client, keys\)[\s\S]{0,500}?LUA_CHECK_AND_RESERVE",
      "fallback entries merge into Redis before the shared atomic check"),
    A("m2.workstate.server-timestamp", "seat-work-state", "backend/app/helper/work_state.py",
      r"now_ns = _now_ns\(\)[\s\S]{0,140}?record = _StoredRecord\(state, now_ns, dirty=True\)",
      "write order is only the server processing timestamp"),
    A("m2.workstate.idle-tombstone", "seat-work-state", "backend/app/helper/work_state.py",
      r"async def set_seat_work_state[\s\S]{0,360}?record = _StoredRecord\(state, now_ns, dirty=True\)[\s\S]{0,320}?_write_entry_to_redis",
      "explicit idle is written as the same timestamped record shape rather than deleted"),
    A("m2.workstate.write-if-newer", "seat-work-state", "backend/app/helper/work_state.py",
      r"_WRITE_IF_NEWER_LUA[\s\S]{0,500}?remote_updated_at > candidate_updated_at",
      "Redis writes are timestamp-compare-and-set so older records cannot overwrite newer ones"),
    A("m2.workstate.dirty-writeback", "seat-work-state", "backend/app/helper/work_state.py",
      r"if mirrored is None or not mirrored\.dirty[\s\S]{0,500}?remote\.updated_at > mirrored\.updated_at",
      "only dirty mirror entries write back, and a newer remote record is adopted"),
    A("m2.reporter.enum-only", "seat-work-state", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"const body: WorkStateRequestBody = \{ work_state: state \};", "helper reports exactly one enum field"),
    A("m3.route.keyed-remount", "xmtp-frontend", "frontend/src/App.tsx",
      r"return <RoomPage key=\{`\$\{userId\}:\$\{roomId\}`\} />", "room switches remount per-room React state"),
    A("m3.lock.composite-clears-plaintext", "xmtp-frontend", "frontend/src/hooks/room/useRoomWorkspace.ts",
      r"const lock = useCallback\(\(\) => \{[\s\S]{0,180}?clearXmtpMessages\(\);[\s\S]{0,180}?lockXmtpSession\(\);",
      "the room lock action clears plaintext copies before locking the key"),
    A("m3.lock.clears-key", "xmtp-frontend", "frontend/src/hooks/room/useXmtpSession.ts",
      r"const lock = useCallback\(\(\) => \{[\s\S]{0,260}?lockXmtpIdentity\(\);[\s\S]{0,260}?dispatch\(\{ type: \"lock\" \}\);",
      "session lock clears the private key and reducer state"),
    A("m3.client.create-timeout", "xmtp-frontend", "frontend/src/hooks/room/useXmtpSession.ts",
      r"creation\.cancel\(\);[\s\S]{0,180}?reason: \"connect\"", "client creation has a timeout cancellation path"),
    A("m3.listener.deadline", "xmtp-frontend", "frontend/src/hooks/room/useXmtpMessages.ts",
      r"createXmtpDeadline\(\)[\s\S]{0,500}?withXmtpDeadline", "listener startup operations share a deadline"),
    A("m3.history.retained", "xmtp-frontend", "frontend/src/hooks/room/useXmtpMessages.ts",
      r"useState<\{ groupId: string; messages: RawXmtpMessage\[\] \}>", "decrypted history is React state retained by group"),
    A("m3.history.lock-generation", "xmtp-frontend", "frontend/src/hooks/room/useXmtpMessages.ts",
      r"generation\.current \+= 1[\s\S]{0,900}?generationAtStart = generation\.current[\s\S]{0,900}?isCurrent\(\)",
      "clearing on lock invalidates in-flight sync and stream callbacks"),
    A("m3.history.visibility-gate", "xmtp-frontend", "frontend/src/hooks/room/useXmtpMessages.ts",
      r"const visible = identityUnlocked && plaintextVisible[\s\S]{0,180}?rawXmtpMessages: visible && history\?\.groupId === groupId",
      "history is returned only while unlocked in a ready plaintext-visible session"),
    A("m3.session.client-key-gate", "xmtp-frontend", "frontend/src/hooks/room/useXmtpSession.ts",
      r"xmtpClient: enabled && key \? client : null", "the client object is not exposed after the key is locked"),
    A("m3.display.requires-ready-unlocked", "xmtp-frontend", "frontend/src/hooks/room/useRoomWorkspace.ts",
      r"if \(!xmtpPlaintextVisible\) return \[\];", "workspace display derivation emits no XMTP plaintext unless ready and unlocked"),
    A("m3.render.search-withheld", "xmtp-frontend", "frontend/src/pages/RoomPage.tsx",
      r"search=\{!isEncrypted \|\| workspace\.xmtpPlaintextVisible",
      "the encrypted search panel is removed while plaintext is not visible"),
    A("m3.render.composer-withheld", "xmtp-frontend", "frontend/src/pages/RoomPage.tsx",
      r"\(workspace\.canSendNow \|\| !isEncrypted\) && <div hidden=\{!workspace\.canSendNow\}>",
      "an encrypted composer is unmounted unless the room can send, while hub drafts keep the old hidden behavior"),
    A("m3.render.messages-unconditional", "xmtp-frontend", "frontend/src/components/room/MessageList.tsx",
      r"\{messages\.map", "MessageList renders every supplied message"),
    A("m4.chat.xmtp-guard", "zero-plaintext", "backend/app/chat/service.py",
      r"room\.transport == \"xmtp\"[\s\S]{0,120}?raise PlaintextStorageForbidden", "chat persistence rejects XMTP plaintext"),
    A("m4.files.xmtp-guard", "zero-plaintext", "backend/app/files/routes.py",
      r"room\.transport == \"xmtp\"[\s\S]{0,120}?body_not_on_hub", "file API rejects XMTP bodies"),
    A("m4.docs.xmtp-guard", "zero-plaintext", "backend/app/knowledge/routes.py",
      r"room\.transport == \"xmtp\"[\s\S]{0,120}?body_not_on_hub", "document API rejects XMTP bodies"),
    A("m4.a2a.xmtp-guard", "zero-plaintext", "backend/app/a2a/http_protocol.py",
      r"room\.transport == 'xmtp'[\s\S]{0,140}?Encrypted room plaintext is not accepted", "A2A plaintext submission rejects XMTP rooms"),
    A("m4.approval.xmtp-guard", "zero-plaintext", "backend/app/approval/routes.py",
      r"room\.transport == \"xmtp\"[\s\S]{0,180}?body_not_on_hub", "approval free text rejects XMTP rooms"),
    A("m4.activity.strict-schema", "zero-plaintext", "backend/app/activity/schemas.py",
      r"model_config = ConfigDict\(extra=\"forbid\"\)", "activity schemas forbid unexpected body-carrying keys"),
    A("m4.activity.no-xmtp-title", "zero-plaintext", "backend/app/activity/service.py",
      r"title=approval\.title if plaintext_room else None", "activity reads omit approval titles for XMTP"),
    A("m4.checklist.ciphertext-at-rest", "zero-plaintext", "frontend/src/lib/encryptedRoomChecklist.ts",
      r"name: \"AES-GCM\"[\s\S]{0,900}?storage\.setItem\(storageKey, JSON\.stringify\(record\)\)",
      "checklist writes ciphertext to browser storage"),
    A("m4.settings.closed-schema", "zero-plaintext", "backend/app/api/rooms.py",
      r"_SAFE_SETTINGS_KEYS = frozenset\(\{[\s\S]{0,260}?\"suggested_scopes\"",
      "room settings use a closed safe-metadata key schema"),
    A("m4.settings.plaintext-key-rejection", "zero-plaintext", "backend/app/api/rooms.py",
      r"_validate_safe_settings_schema\(settings, validate_scope_list\)[\s\S]{0,180}?_reject_plaintext_carrier_keys\(settings\)",
      "settings validation rejects unsupported and plaintext-carrying keys before storage"),
    A("m4.settings.stored-verbatim", "zero-plaintext", "backend/app/api/rooms.py",
      r"room\.settings_json = payload\.settings", "only validated settings are stored verbatim"),
]


def verify_anchors(repo_root: Path = REPO_ROOT) -> list[dict]:
    results = []
    for anchor in ANCHORS:
        path = repo_root / anchor.path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        found = bool(text and re.search(anchor.pattern, text))
        results.append({
            "id": anchor.id,
            "model": anchor.model,
            "path": anchor.path,
            "meaning": anchor.meaning,
            "found": found,
        })
    return results


def missing_anchors(results: list[dict]) -> list[dict]:
    return [item for item in results if not item["found"]]
