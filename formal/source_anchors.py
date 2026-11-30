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
    A("m5.summary.membership-scoped-rooms", "attention-queue-isolation", "backend/app/api/home_summary.py",
      r"RoomPermission\.user_id == user\.id,[\s\S]{0,180}?RoomPermission\.role\.in_\(\(\"viewer\", \"member\", \"owner\"\)\)",
      "home-summary starts only from rooms tied to the requester's permission row"),
    A("m5.summary.member-work-states", "attention-queue-isolation", "backend/app/api/home_summary.py",
      r"member_room_ids = \[[\s\S]{0,180}?if role_by_room\[room_id\] in \(\"owner\", \"member\"\)",
      "work-state rows are collected only for owner/member rooms"),
    A("m5.summary.owner-only-redemptions", "attention-queue-isolation", "backend/app/api/home_summary.py",
      r"owned_room_ids = \[room_id for room_id in room_ids if role_by_room\[room_id\] == \"owner\"\]",
      "pending approvals are queried only for owner rooms"),
    A("m5.frontend.owner-only-approvals", "attention-queue-isolation", "frontend/src/lib/domain/attentionQueue.ts",
      r"const pendingApprovals = roomSummary\.role === \"owner\"[\s\S]{0,220}?: \[\];",
      "the frontend drops approval rows for every non-owner role"),
    A("m5.frontend.viewer-work-filter", "attention-queue-isolation", "frontend/src/lib/domain/attentionQueue.ts",
      r"const workStates = roomSummary\.role === \"viewer\" \? \[\] : roomSummary\.workStates \?\? \[\];",
      "the frontend drops work-state rows for viewers"),
    A("m5.frontend.priority-order", "attention-queue-isolation", "frontend/src/lib/domain/attentionQueue.ts",
      r"case \"decide\": return 0;[\s\S]{0,120}?case \"blocked\": return 1;[\s\S]{0,120}?case \"review\": return 2;[\s\S]{0,120}?case \"working\": return 3;[\s\S]{0,120}?case \"idle\": return 4;",
      "decide/blocked/review/working/idle are a total priority order"),
    A("m5.frontend.working-quiet-count", "attention-queue-isolation", "frontend/src/lib/domain/attentionQueue.ts",
      r"const workingCount = workStates\.filter\(\(state\) => state\.workState === \"working\"\)\.length;",
      "ordinary working is counted only for the quiet room pill input"),
    A("m5.strip.empty-hidden", "attention-queue-isolation", "frontend/src/components/rooms/AttentionStrip.tsx",
      r"if \(items\.length === 0\) return null;", "an empty attention queue hides the whole container"),
    A("m6.lock.finish-clears-class", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/components/room/E2eeBadge.tsx",
      r"document\.body\.classList\.remove\(LOCKING_CLASS\);[\s\S]{0,120}?onLock\?\.\(\);",
      "the tactile finish path removes the interaction-blocking class before the workspace lock callback"),
    A("m6.lock.reduced-motion-immediate", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/components/room/E2eeBadge.tsx",
      r"if \(prefersReducedMotion\(\)\) \{\s*finishLock\(\);\s*return;\s*\}",
      "reduced motion takes the immediate lock path"),
    A("m6.lock.full-motion-timer", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/components/room/E2eeBadge.tsx",
      r"window\.setTimeout\(finishLock, LOCK_EXIT_MS\)", "full motion converges through the 170ms finish timer"),
    A("m6.lock.unmount-cleanup", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/components/room/E2eeBadge.tsx",
      r"useEffect\(\(\) => \(\) => \{[\s\S]{0,180}?window\.clearTimeout\(timerRef\.current\);[\s\S]{0,120}?document\.body\.classList\.remove\(LOCKING_CLASS\);[\s\S]{0,80}?\}, \[\]\);",
      "unmount cleanup clears the timer and body class"),
    A("m6.identity.module-session-key", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/xmtpUnlockSession.ts",
      r"let unlockedPrivateKey: string \| null = null;[\s\S]{0,500}?SESSION_UNLOCK_STORAGE_KEY",
      "the unlocked private key survives room-component unmount in module/session state"),
    A("m6.identity.lock-clears-key", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/xmtpUnlockSession.ts",
      r"export function lockXmtpIdentity\(\): void \{\s*unlockedPrivateKey = null;[\s\S]{0,180}?removeItem\(SESSION_UNLOCK_STORAGE_KEY\)",
      "the real lock boundary clears both module and session key copies"),
    A("m6.checklist.locked-save-rejected", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/encryptedRoomChecklist.ts",
      r"if \(!storage \|\| !keyMaterial \|\| !subtleCryptoAvailable\(\)\) return false;",
      "a checklist save without key material is rejected before storage"),
    A("m6.checklist.cipher-record", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/encryptedRoomChecklist.ts",
      r"const record: StoredChecklistRecord = \{ v: 1, iv: bytesToHex\(iv\), ct: bytesToHex\(new Uint8Array\(ciphertext\)\) \};",
      "checklist persistence serializes exactly the AES-GCM v/iv/ct record"),
    A("m6.checklist.storage-write", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/encryptedRoomChecklist.ts",
      r"storage\.setItem\(storageKey, JSON\.stringify\(record\)\)", "only the serialized ciphertext record reaches browser storage"),
    A("m6.checklist.no-network-in-storage-module", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/lib/encryptedRoomChecklist.ts",
      r"\A(?![\s\S]*\bfetch\s*\()(?![\s\S]*apiFetch)[\s\S]*export async function saveEncryptedRoomChecklist",
      "the checklist storage module has no network or Hub call"),
    A("m6.checklist.no-network-in-hook", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/hooks/room/useRoomChecklist.ts",
      r"\A(?![\s\S]*\bfetch\s*\()(?![\s\S]*apiFetch)[\s\S]*export function useRoomChecklist",
      "the checklist hook has no network or Hub call"),
    A("m6.checklist.hook-lock", "tactile-lock-and-checklist-zero-plaintext", "frontend/src/hooks/room/useRoomChecklist.ts",
      r"if \(!keyMaterial\) \{\s*lockScope\(scopeKey\);\s*return;\s*\}",
      "loss of key material locks the checklist scope"),
    A("m7.reporter.sequence-increment", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"entry\.latestSequence \+= 1;", "each accepted state advances the per-seat lane sequence"),
    A("m7.reporter.abort-stale-inflight", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"if \(entry\.inflight && entry\.inflight\.state !== state\) \{\s*entry\.inflightAbort\?\.abort\(\);\s*\}",
      "a different newer state aborts the older in-flight request"),
    A("m7.reporter.retry-sequence-guard", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"entry\.stopped \|\| entry\.latestSequence !== record\.sequence \|\| entry\.pending",
      "retry callbacks discard stopped, stale, or superseded records"),
    A("m7.reporter.retry-latest-only", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"outcome\.kind === \"retryable\"[\s\S]{0,180}?entry\.latestSequence === candidate\.sequence[\s\S]{0,180}?scheduleRetry",
      "only a still-latest retryable failure schedules backoff"),
    A("m7.reporter.stop-cleanup", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"entry\.stopped = true;[\s\S]{0,220}?clearRetry\(entry\);[\s\S]{0,120}?clearRefresh\(entry\);[\s\S]{0,120}?entry\.inflightAbort\?\.abort\(\);",
      "stop cancels retry/refresh timers and aborts in-flight work"),
    A("m7.reporter.body-type-whitelist", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"type WorkStateRequestBody = \{\s*work_state: SeatWorkState;\s*\};",
      "the request body type contains exactly one enum key"),
    A("m7.reporter.body-serialization", "work-state-lane-ordering", "workers/xmtp-member/src/helper/workStateReporter.ts",
      r"const body: WorkStateRequestBody = \{ work_state: state \};[\s\S]{0,420}?body: JSON\.stringify\(body\),",
      "serialization uses only the typed one-key body"),
    A("m7.seats.explicit-idle-stop", "work-state-lane-ordering", "workers/xmtp-member/src/helper/seats.ts",
      r"state\.status = \"stopped\";[\s\S]{0,100}?reportWorkState\(seat, \"idle\"\);",
      "seat shutdown paths report explicit idle"),
    A("m7.hub.update-schema", "work-state-lane-ordering", "backend/app/helper/work_state.py",
      r"class WorkStateUpdate[\s\S]{0,180}?model_config = ConfigDict\(extra=\"forbid\"\)[\s\S]{0,120}?work_state: WorkState",
      "the Hub write schema forbids every key except the work_state enum"),
    A("m7.hub.server-timestamp", "work-state-lane-ordering", "backend/app/helper/work_state.py",
      r"now_ns = _now_ns\(\)[\s\S]{0,140}?record = _StoredRecord\(state, now_ns, dirty=True\)",
      "Hub write order is assigned at server processing time, not client sequence time"),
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
