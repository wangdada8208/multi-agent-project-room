"""Wave 184A bounded backend routine/invite and room-search/checklist contracts.

Database inputs classify invitation, routine, permission, and template states.
Browser inputs classify keyboard, highlighting, checklist, markdown, and header
events.  The models perform no I/O; they encode the current source behavior as
small deterministic transition systems.
"""

from collections import defaultdict
import math
import re
from urllib.parse import urlsplit

from model67util import SourceCase, TransitionCase

MODEL = "wave184a-backend175b-frontend177c-routines-invites-search-checklist"
INVITES_SUPPORT = "backend/app/api/invites_support.py"
INVITES_AGENT = "backend/app/api/invites_agent.py"
INVITES_IDENTITY = "backend/app/api/invites_identity.py"
ROUTINES = "backend/app/routines/routes.py"
PERMISSIONS = "backend/app/api/permissions.py"
TEMPLATES = "backend/app/api/templates.py"
TEXT_HIGHLIGHT = "frontend/src/lib/textHighlight.ts"
ROOM_SEARCH = "frontend/src/components/room/RoomSearch.tsx"
CHECKLIST = "frontend/src/components/room/RoomChecklistCard.tsx"
INVITE_SECTION = "frontend/src/components/panels/PermissionsInviteSection.tsx"
MARKDOWN = "frontend/src/components/room/MarkdownLite.tsx"
MESSAGE_ITEM = "frontend/src/components/room/MessageItem.tsx"
ROOM_HEADER = "frontend/src/components/room/RoomHeader.tsx"


def cases(path, family, fragments, step, rows, *, gap=450):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def row(name, initial, actions, step, fault):
    value = initial
    for action in actions:
        value = step(value, action, None)
    return name, initial, actions, value, fault


# ---------------------------------------------------------------------------
# Backend invitation boundaries
# ---------------------------------------------------------------------------


def invite_state_step(state, action, fault):
    revoked, expired, use_count, max_uses, legacy_used = state
    effective_max = max_uses or 1
    if fault == "treat missing max uses as zero" and max_uses is None:
        effective_max = 0

    def evaluate():
        if revoked:
            return "revoked"
        if expired:
            return "expired"
        at_capacity = use_count >= effective_max
        if fault == "allow exact capacity reuse":
            at_capacity = use_count > effective_max
        if at_capacity:
            return "exhausted"
        if effective_max == 1 and legacy_used and fault != "ignore legacy single-use stamp":
            return "exhausted"
        return "open"

    result = evaluate()
    if fault == "check expiry before revocation" and revoked and expired:
        result = "expired"
    if fault == "invert invite state":
        result = "open" if result != "open" else "exhausted"
    return result


def invite_state_cases():
    fragments = (
        "def _invite_state(invite: RoomInvite, now: datetime) -> str:",
        "if invite.revoked_at is not None:",
        'return "revoked"',
        "if as_utc(now) >= as_utc(invite.expires_at):",
        'return "expired"',
        "if (invite.use_count or 0) >= (invite.max_uses or 1):",
        'return "exhausted"',
        "if (invite.max_uses or 1) == 1 and invite.used_at is not None:",
        'return "open"',
    )
    specs = [
        ("revoked-and-expired", (True, True, 0, 1, False), "check expiry before revocation"),
        ("revoked-open", (True, False, 0, 1, False), "invert invite state"),
        ("expired-open", (False, True, 0, 1, False), "invert invite state"),
        ("exact-capacity", (False, False, 1, 1, False), "allow exact capacity reuse"),
        ("over-capacity", (False, False, 3, 2, False), "invert invite state"),
        ("legacy-single-use", (False, False, 0, 1, True), "ignore legacy single-use stamp"),
        ("legacy-multi-use-open", (False, False, 0, 2, True), "invert invite state"),
        ("legacy-and-count-exhausted", (False, False, 1, 1, True), "invert invite state"),
        ("open-single", (False, False, 0, 1, False), "invert invite state"),
        ("open-multi", (False, False, 1, 3, False), "invert invite state"),
        ("missing-max-open", (False, False, 0, None, False), "treat missing max uses as zero"),
        ("missing-max-used", (False, False, 1, None, False), "allow exact capacity reuse"),
        ("none-count-open", (False, False, 0, 2, False), "invert invite state"),
        ("zero-count-single-open", (False, False, 0, 1, False), "invert invite state"),
    ]
    yield from cases(INVITES_SUPPORT, "backend-invite-state-precedence", fragments, invite_state_step, (
        row(name, initial, ("evaluate",), invite_state_step, fault) for name, initial, fault in specs
    ), gap=650)


def pending_guard_step(state, action, fault):
    exists, revoked, expired, pending = state
    if not exists:
        return "allow" if fault == "skip fresh invite read" else 404
    if revoked and fault != "ignore revoked invite in pending guard":
        return 410
    if expired and fault != "ignore expired invite in pending guard":
        return 410
    cap = 64
    if fault == "pending cap off by one":
        cap = 63
    if pending >= cap and fault != "ignore pending redemption cap":
        return 429
    if fault == "reject first pending redemption":
        return 429
    return "allow"


def pending_guard_cases():
    fragments = (
        "async def _pending_redemption_guard(db: AsyncSession, token: str) -> None:",
        "invite_stmt.execution_options(populate_existing=True)",
        "if invite is None:",
        "if invite.revoked_at is not None:",
        "if as_utc(now) >= as_utc(invite.expires_at):",
        'RoomInviteRedemption.status == "pending",',
        "RoomInviteRedemption.expires_at > now",
        "if (pending or 0) >= MAX_PENDING_REDEMPTIONS_PER_TOKEN:",
    )
    specs = [
        ("missing", (False, False, False, 0), "skip fresh invite read"),
        ("revoked", (True, True, False, 0), "ignore revoked invite in pending guard"),
        ("expired", (True, False, True, 0), "ignore expired invite in pending guard"),
        ("cap-64", (True, False, False, 64), "ignore pending redemption cap"),
        ("cap-63", (True, False, False, 63), "pending cap off by one"),
        ("allow-first", (True, False, False, 0), "reject first pending redemption"),
        ("allow-middle", (True, False, False, 31), "reject first pending redemption"),
        ("revoked-precedes-cap", (True, True, False, 99), "ignore revoked invite in pending guard"),
    ]
    yield from cases(INVITES_SUPPORT, "backend-pending-redemption-guard", fragments, pending_guard_step, (
        row(name, initial, ("guard",), pending_guard_step, fault) for name, initial, fault in specs
    ), gap=800)


def deliver_step(state, action, fault):
    status, kind, user, seat_present, seat_removed, room_present, room_active, due, expire_race = state
    if status == "pending":
        if due and fault == "deliver expired pending registration":
            return 200, "consumed", True
        if due:
            if expire_race == "expired":
                return 410, "expired", False
            if expire_race == "missing":
                return 404, "missing", False
            return 200, "pending", False
        if fault == "mark pending registration consumed":
            return 200, "consumed", True
        return 200, "pending", False
    if status in ("denied", "revoked", "expired") and fault == "revive terminal redemption":
        return 200, "consumed", True
    if status == "denied":
        return 409, "denied", False
    if status == "revoked":
        return 410, "revoked", False
    if status == "expired":
        return 410, "expired", False
    if kind != "agent" and fault != "allow non-agent redemption delivery":
        return 409, status, False
    if user in ("missing", "inactive", "human") and fault != "skip agent liveness and type check":
        return 409, status, False
    if not seat_present and fault != "deliver without seat row":
        return 409, status, False
    if seat_removed and fault != "ignore removed seat on delivery":
        return 409, "revoked", False
    if (not room_present or not room_active) and fault != "trust inactive or missing room":
        return 404, status, False
    final = "consumed" if status == "approved" else status
    token = True
    if fault == "redeliver approval without consuming":
        final = status
    if fault == "reopen consumed registration" and status == "consumed":
        final = "approved"
        token = False
    return 200, final, token


def deliver_cases():
    fragments = (
        "async def _deliver_or_raise(",
        'if status == "pending":',
        "if await _expire_pending_redemption(db, redemption.id, now):",
        'if status == "denied":',
        'if status == "revoked":',
        'if redemption.kind != "agent":',
        'or agent_user.user_type != "agent"',
        'or not getattr(agent_user, "is_active", True)',
        "if seat.removed_at is not None:",
        "if room is None or not room.is_active:",
        'if status == "approved":',
        'redemption.status = "consumed"',
        "agent_token=create_access_token(redemption.agent_user_id, \"agent\"),",
    )
    base = ("approved", "agent", "agent-active", True, False, True, True, False, "none")
    specs = [
        ("pending-live", ("pending", "agent", "agent-active", True, False, True, True, False, "none"), "mark pending registration consumed"),
        ("pending-due-expired", ("pending", "agent", "agent-active", True, False, True, True, True, "expired"), "deliver expired pending registration"),
        ("pending-due-race-pending", ("pending", "agent", "agent-active", True, False, True, True, True, "pending"), "deliver expired pending registration"),
        ("pending-due-row-missing", ("pending", "agent", "agent-active", True, False, True, True, True, "missing"), "deliver expired pending registration"),
        ("denied", ("denied", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("revoked", ("revoked", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("expired", ("expired", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("human-kind", ("approved", "human", "agent-active", True, False, True, True, False, "none"), "allow non-agent redemption delivery"),
        ("missing-user", ("approved", "agent", "missing", True, False, True, True, False, "none"), "skip agent liveness and type check"),
        ("inactive-user", ("approved", "agent", "inactive", True, False, True, True, False, "none"), "skip agent liveness and type check"),
        ("human-user", ("approved", "agent", "human", True, False, True, True, False, "none"), "skip agent liveness and type check"),
        ("missing-seat", ("approved", "agent", "agent-active", False, False, True, True, False, "none"), "deliver without seat row"),
        ("removed-seat", ("approved", "agent", "agent-active", True, True, True, True, False, "none"), "ignore removed seat on delivery"),
        ("missing-room", ("approved", "agent", "agent-active", True, False, False, True, False, "none"), "trust inactive or missing room"),
        ("inactive-room", ("approved", "agent", "agent-active", True, False, True, False, False, "none"), "trust inactive or missing room"),
        ("approved-live", base, "redeliver approval without consuming"),
        ("consumed-live", ("consumed", "agent", "agent-active", True, False, True, True, False, "none"), "reopen consumed registration"),
        ("approved-extra-seat-state", base, "skip agent liveness and type check"),
        ("approved-room-live", base, "trust inactive or missing room"),
        ("consumed-room-live", ("consumed", "agent", "agent-active", True, False, True, True, False, "none"), "reopen consumed registration"),
        ("denied-live-seat", ("denied", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("revoked-live-seat", ("revoked", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("expired-live-seat", ("expired", "agent", "agent-active", True, False, True, True, False, "none"), "revive terminal redemption"),
        ("approved-kind-first", ("approved", "human", "agent-active", True, False, True, True, False, "none"), "allow non-agent redemption delivery"),
    ]
    # Positive approved rows need mutations that actually change their own path.
    specs[15] = ("approved-live", base, "redeliver approval without consuming")
    specs[17] = ("approved-extra-seat-state", base, "redeliver approval without consuming")
    specs[18] = ("approved-room-live", base, "redeliver approval without consuming")
    yield from cases(INVITES_AGENT, "backend-agent-registration-delivery", fragments, deliver_step, (
        row(name, initial, ("deliver",), deliver_step, fault) for name, initial, fault in specs
    ), gap=1050)


def identity_seat_step(state, action, fault):
    existing_type, active, cleaned_name, seat_state, active_revocation = state
    events = []
    if existing_type != "agent" and fault != "allow non-agent identity conflict":
        return 409, ("identity-conflict",)
    events.append("identity-ok")
    if not active and fault != "allow inactive agent identity":
        return 409, (*events, "inactive-agent")
    if seat_state == "removed" and active_revocation and fault != "ignore active seat revocation":
        return 409, (*events, "seat-revoking")
    if seat_state == "missing":
        events.append("create-seat")
        if fault == "create duplicate invite seat":
            events.append("create-seat")
    else:
        events.append("revive-seat")
        if fault == "do not clear removed seat fields":
            events.append("removed-kept")
        else:
            events.extend(("pending-group", "clear-removed", "clear-paused"))
    if fault == "skip member permission repair":
        pass
    else:
        events.append("permission-ensured")
    return 200, tuple(events)


def identity_seat_cases():
    fragments = (
        "def _agent_username_for_address(address: str) -> str:",
        'return f"agent-xmtp-{address}"',
        "cleaned_display_name = normalize_visible_name(display_name)",
        'if existing.user_type != "agent":',
        'display_name=(cleaned_display_name or "云端助手")[:128],',
        ".on_conflict_do_nothing()",
        "if seat.removed_at is not None and await active_revocation_for_seat(db, seat) is not None:",
        'seat.group_status = "pending"',
        "seat.group_added_at = None",
        "seat.paused_at = None",
        "seat.removed_at = None",
        "if not agent.is_active:",
    )
    specs = [
        ("identity-conflict", ("human", True, "助手", "missing", False), "allow non-agent identity conflict"),
        ("inactive-agent", ("agent", False, "助手", "missing", False), "allow inactive agent identity"),
        ("create-clean", ("agent", True, "助手", "missing", False), "create duplicate invite seat"),
        ("create-fallback-name", ("agent", True, "", "missing", False), "create duplicate invite seat"),
        ("revive-removed", ("agent", True, "助手", "removed", False), "do not clear removed seat fields"),
        ("revive-paused", ("agent", True, "助手", "paused", False), "do not clear removed seat fields"),
        ("revocation-blocks-revive", ("agent", True, "助手", "removed", True), "ignore active seat revocation"),
        ("active-seat-revive", ("agent", True, "助手", "active", False), "do not clear removed seat fields"),
        ("permission-repair", ("agent", True, "助手", "missing", False), "skip member permission repair"),
        ("inactive-precedes-seat", ("agent", False, "助手", "removed", True), "allow inactive agent identity"),
        ("conflict-precedes-inactive", ("human", False, "助手", "removed", True), "allow non-agent identity conflict"),
        ("unicode-display-name", ("agent", True, "云端助手甲", "missing", False), "create duplicate invite seat"),
    ]
    yield from cases(INVITES_IDENTITY, "backend-agent-identity-seat-grant", fragments, identity_seat_step, (
        row(name, initial, ("grant",), identity_seat_step, fault) for name, initial, fault in specs
    ), gap=2600)


# ---------------------------------------------------------------------------
# Backend routines, permissions, and templates
# ---------------------------------------------------------------------------


def routine_projection_step(state, action, fault):
    enabled, latest, older, today_count, yesterday_count = state
    chosen = latest
    if fault == "pick oldest routine event":
        chosen = older
    runs = today_count
    if fault == "count yesterday as today":
        runs += yesterday_count
    if fault == "drop zero routine count" and runs == 0:
        runs = None
    next_present = enabled
    if fault == "schedule disabled routine":
        next_present = True
    if fault == "omit enabled routine next slot":
        next_present = False
    return chosen, runs, next_present


def routine_cases():
    fragments = (
        "func.row_number().over(",
        "partition_by=ActivityEvent.subject_id,",
        "ActivityEvent.created_at.desc(),",
        "ActivityEvent.id.desc(),",
        "ActivityEvent.created_at >= day_start,",
        "ActivityEvent.created_at < day_start + timedelta(days=1),",
        "func.coalesce(today_counts.c.count, 0),",
        '"last_status": latest_status,',
        'next_slot(routine["cadence"], now).isoformat()',
        'if routine.get("enabled", True) else None',
        '"runs_today": runs_today,',
    )
    specs = [
        ("latest-tie-id", (True, "new-high-id", "new-low-id", 2, 3), "pick oldest routine event"),
        ("today-count", (True, "ok", "old", 2, 3), "count yesterday as today"),
        ("zero-count", (True, "ok", "old", 0, 3), "drop zero routine count"),
        ("disabled-no-next", (False, "ok", "old", 1, 0), "schedule disabled routine"),
        ("enabled-next", (True, "ok", "old", 1, 0), "omit enabled routine next slot"),
        ("no-events-zero", (True, None, None, 0, 0), "drop zero routine count"),
        ("latest-none-older", (True, "failed", "ok", 1, 1), "pick oldest routine event"),
        ("today-boundary", (True, "ok", "old", 1, 99), "count yesterday as today"),
        ("disabled-with-events", (False, "ok", "old", 4, 2), "schedule disabled routine"),
        ("zero-no-events-enabled", (True, None, None, 0, 0), "omit enabled routine next slot"),
    ]
    yield from cases(ROUTINES, "backend-routine-state-projection", fragments, routine_projection_step, (
        row(name, initial, ("project",), routine_projection_step, fault) for name, initial, fault in specs
    ), gap=900)


def correction_step(state, action, fault):
    transport, source_given, existing, approval_matches, version_max = state
    if source_given and not approval_matches and fault != "trust foreign source approval":
        return 422, "foreign-approval", 0, 0
    if source_given and existing and fault != "duplicate existing correction":
        return 200, "reused", 0, 0
    if version_max and fault != "ignore settings version cap":
        return 409, "version-capped", 0, 0
    doc = transport != "xmtp"
    if fault == "write xmtp correction doc":
        doc = True
    if fault == "skip knowledge doc":
        doc = False
    return 200, ("doc" if doc else "settings-only"), 1, 1


def correction_cases():
    fragments = (
        "if approval is None or approval.room_id != room_id:",
        'raise HTTPException(status_code=422, detail="source_approval_id does not belong to this room")',
        'entry.get("source_approval_id") == payload.source_approval_id',
        'return {"entry": existing, "doc_id": existing.get("doc_id"), "reused": True}',
        "if (room.settings_version or 0) >= 2**31 - 1:",
        'if room.transport != "xmtp":',
        "doc = await knowledge_service.create_doc(",
        '"author_id": current_user.id,',
        "new_house[\"corrections\"].append(entry)",
        "room.settings_version = (room.settings_version or 0) + 1",
    )
    specs = [
        ("foreign-approval", ("hub", True, False, False, False), "trust foreign source approval"),
        ("reuse-existing", ("hub", True, True, True, False), "duplicate existing correction"),
        ("version-capped", ("hub", False, False, True, True), "ignore settings version cap"),
        ("hub-doc", ("hub", False, False, True, False), "skip knowledge doc"),
        ("xmtp-no-doc", ("xmtp", False, False, True, False), "write xmtp correction doc"),
        ("source-none-hub", ("hub", False, False, True, False), "skip knowledge doc"),
        ("reuse-xmtp", ("xmtp", True, True, True, False), "duplicate existing correction"),
        ("cap-xmtp", ("xmtp", False, False, True, True), "ignore settings version cap"),
    ]
    yield from cases(ROUTINES, "backend-correction-house-rule", fragments, correction_step, (
        row(name, initial, ("write",), correction_step, fault) for name, initial, fault in specs
    ), gap=1800)


def role_update_step(state, action, fault):
    exists, current, new, target_active, owner_count = state
    if not exists:
        return (200, new) if fault == "write missing permission row" else (404, current)
    if new == "owner" and not target_active and fault != "promote inactive owner target":
        return 409, current
    if current == "owner" and new != "owner":
        effective_count = owner_count
        if fault == "exclude target from owner count":
            effective_count -= 1
        if effective_count <= 1 and fault != "skip final owner floor":
            return 400, current
    if fault == "invert role write":
        new = "owner" if new != "owner" else "member"
    return 200, new


def role_cases():
    fragments = (
        "async def _lock_room_for_owner_transition(db: AsyncSession, room_id: str) -> None:",
        "or_(User.is_active.is_(True), RoomPermission.user_id == target_user_id),",
        "async def _reject_inactive_owner_target",
        'if payload.role == "owner":',
        'if perm.role == "owner" and payload.role != "owner":',
        "owner_count = (await db.execute(owners_stmt)).scalar() or 0",
        "if owner_count <= 1:",
        "perm.role = payload.role",
    )
    specs = [
        ("missing-permission", (False, "member", "viewer", True, 2), "write missing permission row"),
        ("promote-active", (True, "member", "owner", True, 1), "invert role write"),
        ("promote-inactive", (True, "member", "owner", False, 1), "promote inactive owner target"),
        ("demote-last-owner", (True, "owner", "member", True, 1), "skip final owner floor"),
        ("demote-one-of-two", (True, "owner", "member", True, 2), "exclude target from owner count"),
        ("demote-inactive-target-counted", (True, "owner", "viewer", False, 2), "exclude target from owner count"),
        ("member-to-viewer", (True, "member", "viewer", False, 1), "invert role write"),
        ("owner-to-owner", (True, "owner", "owner", True, 1), "invert role write"),
    ]
    yield from cases(PERMISSIONS, "backend-owner-role-transition", fragments, role_update_step, (
        row(name, initial, ("update",), role_update_step, fault) for name, initial, fault in specs
    ), gap=9000)


def revocation_confirm_step(state, action, fault):
    room_match, generation_match, group_match, address_match, status = state
    if not room_match:
        if fault == "confirm wrong-room revocation":
            return 200, "revoked", "confirmed"
        return 404, status, "missing"
    pinned = generation_match and group_match and address_match
    if fault == "skip revocation pins":
        pinned = True
    if not pinned:
        return 409, status, "mismatch"
    if status == "revoked":
        if fault == "duplicate revoked confirmation":
            return 200, "revoked", "confirmed-again"
        return 200, "revoked", "replayed"
    if fault == "leave revocation pending":
        return 200, "revoking", "unchanged"
    return 200, "revoked", "confirmed"


def revocation_cases():
    fragments = (
        "await _lock_room_for_owner_transition(db, room_id)",
        'await require_role(room_id, current_user, db, min_role="owner")',
        "if row is None or row.room_id != room_id:",
        "expected_address = (row.target_xmtp_address or \"\").lower() or None",
        "row.generation != payload.generation",
        "or row.xmtp_group_id != payload.xmtp_group_id",
        "or expected_address != supplied_address",
        'if row.status == "revoked":',
        'row.status = "revoked"',
        "row.confirmed_by = current_user.id",
    )
    specs = [
        ("wrong-room", (False, True, True, True, "revoking"), "confirm wrong-room revocation"),
        ("generation-mismatch", (True, False, True, True, "revoking"), "skip revocation pins"),
        ("group-mismatch", (True, True, False, True, "revoking"), "skip revocation pins"),
        ("address-mismatch", (True, True, True, False, "revoking"), "skip revocation pins"),
        ("first-confirm", (True, True, True, True, "revoking"), "leave revocation pending"),
        ("replay-confirm", (True, True, True, True, "revoked"), "duplicate revoked confirmation"),
    ]
    yield from cases(PERMISSIONS, "backend-revocation-confirmation-pins", fragments, revocation_confirm_step, (
        row(name, initial, ("confirm",), revocation_confirm_step, fault) for name, initial, fault in specs
    ), gap=850)


def bind_address_step(state, action, fault):
    perm_exists, bound, proof_valid = state
    if not perm_exists:
        return (200, "bound") if fault == "bind missing membership row" else (404, "missing")
    if not proof_valid and fault != "skip signed nonce proof":
        return 401, "proof"
    if bound == "other" and fault != "overwrite conflicting bound address":
        return 409, "conflict"
    if fault == "drop bound address":
        return 200, "unbound"
    return 200, "bound"


def bind_cases():
    fragments = (
        "await _lock_room_for_owner_transition(db, room_id)",
        "room, perm = await get_room_access(room_id, current_user, db)",
        "if perm is None:",
        "await require_signed_nonce(db, action=ACTION_BIND_ADDRESS",
        "if perm.xmtp_address and perm.xmtp_address.lower() != normalized:",
        "await db.rollback(); raise HTTPException(status_code=409",
        "perm.xmtp_address = normalize_address(payload.xmtp_address)",
    )
    specs = [
        ("missing-membership", (False, None, True), "bind missing membership row"),
        ("bad-proof", (True, None, False), "skip signed nonce proof"),
        ("conflicting-binding", (True, "other", True), "overwrite conflicting bound address"),
        ("first-bind", (True, None, True), "drop bound address"),
    ]
    yield from cases(PERMISSIONS, "backend-xmtp-address-binding", fragments, bind_address_step, (
        row(name, initial, ("bind",), bind_address_step, fault) for name, initial, fault in specs
    ), gap=760)


def house_rules_step(state, action, fault):
    scope, decision, note_valid, extra_key = state
    forbidden = scope in ("payment", "credentials", "wallet")
    if extra_key and fault != "allow unsupported house rule keys":
        return 422, "extra"
    if not note_valid and fault != "allow invalid house rule note":
        return 422, "note"
    if not scope.strip() and fault != "allow blank house scope":
        return 422, "scope"
    if forbidden and fault != "allow forbidden house scope":
        return 422, "forbidden"
    if decision not in ("ask", "cannot") and fault != "allow auto-grant house decision":
        return 422, "decision"
    if fault == "invert house rule validation":
        return 422, "inverted"
    return 200, scope.strip().lower(), decision


def house_rule_cases():
    fragments = (
        "def _validate_house_rules(value) -> dict:",
        "extra = set(value) - {\"scopes\", \"notes\"}",
        "if len(scopes) > _MAX_HOUSE_RULE_SCOPES:",
        "if not metadata_text_is_clean(note, allow_newline=True):",
        "if not isinstance(scope, str) or not scope.strip():",
        "validate_scope_list([s], field=\"house_rules.scopes\")",
        "if decision not in _HOUSE_RULE_DECISIONS:",
        "template metadata can never auto-grant authority",
        "cleaned[s] = decision",
    )
    specs = [
        ("wildcard-ask", ("*", "ask", True, False), "invert house rule validation"),
        ("calendar-cannot", ("calendar.read", "cannot", True, False), "invert house rule validation"),
        ("auto-grant", ("calendar.read", "allow", True, False), "allow auto-grant house decision"),
        ("payment-forbidden", ("payment", "ask", True, False), "allow forbidden house scope"),
        ("credentials-forbidden", ("credentials", "cannot", True, False), "allow forbidden house scope"),
        ("blank-scope", (" ", "ask", True, False), "allow blank house scope"),
        ("bad-note", ("calendar.read", "ask", False, False), "allow invalid house rule note"),
        ("extra-key", ("calendar.read", "ask", True, True), "allow unsupported house rule keys"),
    ]
    yield from cases(TEMPLATES, "backend-template-house-rules", fragments, house_rules_step, (
        row(name, initial, ("validate",), house_rules_step, fault) for name, initial, fault in specs
    ), gap=900)


def scope_boundary_step(state, action, fault):
    scope_count, note_count, correction_count, decision = state
    if scope_count > 64 and fault != "raise house scope cap":
        return 422, "scopes"
    if note_count > 32 and fault != "raise house note cap":
        return 422, "notes"
    if correction_count > 128 and fault != "raise correction cap":
        return 422, "corrections"
    if decision == "grant" and fault != "treat grant as ask":
        return 422, "decision"
    if fault == "reject first boundary item":
        return 422, "strict"
    return 200, "valid"


def scope_boundary_cases():
    fragments = (
        "if len(scopes) > _MAX_HOUSE_RULE_SCOPES:",
        "if not isinstance(notes, list) or len(notes) > _MAX_HOUSE_RULE_NOTES:",
        "if decision not in _HOUSE_RULE_DECISIONS:",
        "if not isinstance(corrections, list) or len(corrections) > _MAX_CORRECTIONS:",
    )
    specs = [
        ("scopes-boundary", (64, 0, 0, "ask"), "reject first boundary item"),
        ("scopes-over", (65, 0, 0, "ask"), "raise house scope cap"),
        ("notes-boundary", (0, 32, 0, "ask"), "reject first boundary item"),
        ("notes-over", (0, 33, 0, "ask"), "raise house note cap"),
        ("corrections-over", (0, 0, 129, "ask"), "raise correction cap"),
        ("grant-decision", (1, 0, 0, "grant"), "treat grant as ask"),
    ]
    yield from cases(TEMPLATES, "backend-template-house-rule-limits", fragments, scope_boundary_step, (
        row(name, initial, ("validate",), scope_boundary_step, fault) for name, initial, fault in specs
    ), gap=1400)


def template_create_step(state, action, fault):
    is_system, rounds, valid_name, override = state
    if not is_system and fault != "use non-system template":
        return 404, None, 0
    rounds_valid = isinstance(rounds, int) and not isinstance(rounds, bool) and 1 <= rounds <= 16
    if fault == "accept boolean max rounds" and isinstance(rounds, bool):
        rounds_valid = True
    if not rounds_valid and fault != "accept out-of-range max rounds":
        return 422, None, 0
    if not valid_name and fault != "accept invisible room name":
        return 422, None, 0
    version = 0 if fault == "start settings version at zero" else 1
    return 200, ("owner", "template", rounds, override), version


def template_create_cases():
    fragments = (
        "not isinstance(default_max_rounds, int)",
        "or isinstance(default_max_rounds, bool)",
        "or not 1 <= default_max_rounds <= _MAX_DEFAULT_MAX_ROUNDS",
        "RoomTemplate.key == payload.template_key,",
        "RoomTemplate.is_system.is_(True),",
        'raise HTTPException(status_code=404, detail="Template not found")',
        "meta = _template_dict(template)",
        "settings = _build_settings(",
        "settings_version=1,",
        'role="owner",',
    )
    specs = [
        ("system-default", (True, 4, True, False), "start settings version at zero"),
        ("non-system", (False, 4, True, False), "use non-system template"),
        ("bool-rounds", (True, True, True, False), "accept boolean max rounds"),
        ("zero-rounds", (True, 0, True, False), "accept out-of-range max rounds"),
        ("high-rounds", (True, 17, True, False), "accept out-of-range max rounds"),
        ("boundary-rounds", (True, 16, True, False), "start settings version at zero"),
        ("bad-name", (True, 4, False, False), "accept invisible room name"),
        ("override-metadata", (True, 2, True, True), "start settings version at zero"),
    ]
    yield from cases(TEMPLATES, "backend-template-room-create", fragments, template_create_step, (
        row(name, initial, ("create",), template_create_step, fault) for name, initial, fault in specs
    ), gap=2500)


# ---------------------------------------------------------------------------
# Frontend text highlighting and search
# ---------------------------------------------------------------------------


def split_parts_correct(text, query):
    needle = query.strip().lower()
    if not text or not needle:
        return ((text, False),)
    haystack = text.lower()
    parts = []
    cursor = 0
    found = haystack.find(needle, cursor)
    while found != -1:
        if found > cursor:
            parts.append((text[cursor:found], False))
        parts.append((text[found:found + len(needle)], True))
        cursor = found + len(needle)
        found = haystack.find(needle, cursor)
    if cursor == 0:
        return ((text, False),)
    if cursor < len(text):
        parts.append((text[cursor:], False))
    return tuple(parts)


def split_step(state, action, fault):
    text, query = state
    if fault is None or fault == "invert match flags":
        parts = split_parts_correct(text, query)
    elif fault == "treat highlight query as regex":
        try:
            matches = list(re.finditer(query.strip(), text, re.IGNORECASE))
        except re.error:
            matches = []
        if not matches:
            parts = ((text, False),)
        else:
            out = []
            cursor = 0
            for match in matches:
                if match.start() > cursor:
                    out.append((text[cursor:match.start()], False))
                out.append((text[match.start():match.end()], True))
                cursor = match.end()
            if cursor < len(text):
                out.append((text[cursor:], False))
            parts = tuple(out)
    elif fault == "case sensitive highlight match":
        needle = query.strip()
        parts = split_parts_correct(text, query) if not needle else tuple(
            (part, matched) for part, matched in split_parts_correct(text, query)
        )
        # Re-run the same substring scan without lowercasing.
        if needle:
            out = []
            cursor = 0
            found = text.find(needle, cursor)
            while found != -1:
                if found > cursor:
                    out.append((text[cursor:found], False))
                out.append((text[found:found + len(needle)], True))
                cursor = found + len(needle)
                found = text.find(needle, cursor)
            if cursor == 0:
                parts = ((text, False),)
            else:
                if cursor < len(text):
                    out.append((text[cursor:], False))
                parts = tuple(out)
    elif fault == "advance one character after match":
        needle = query.strip().lower()
        if not text or not needle:
            parts = ((text, False),)
        else:
            haystack = text.lower()
            out = []
            cursor = 0
            found = haystack.find(needle, cursor)
            while found != -1:
                if found > cursor:
                    out.append((text[cursor:found], False))
                out.append((text[found:found + len(needle)], True))
                cursor = found + 1
                found = haystack.find(needle, cursor)
            if cursor == 0:
                parts = ((text, False),)
            else:
                if cursor < len(text):
                    out.append((text[cursor:], False))
                parts = tuple(out)
    elif fault == "do not trim highlight query":
        parts = split_parts_correct(text, "x" if not query.strip() else query)
        if query != query.strip():
            needle = query.lower()
            haystack = text.lower()
            idx = haystack.find(needle)
            parts = ((text, False),) if idx < 0 else ((text[:idx], False), (text[idx:idx + len(needle)], True), (text[idx + len(needle):], False))
    else:
        parts = split_parts_correct(text, query)
    if fault == "invert match flags":
        return tuple((part, not matched) for part, matched in parts)
    return parts


def split_cases():
    fragments = (
        "export function splitTextMatches(text: string, query: string): TextMatchPart[] {",
        "const needle = query.trim().toLowerCase();",
        "if (!text || !needle) return [{ text, match: false }];",
        "const haystack = text.toLowerCase();",
        "let found = haystack.indexOf(needle, cursor);",
        "cursor = found + needle.length;",
        "if (cursor === 0) return [{ text, match: false }];",
    )
    specs = [
        ("case-insensitive", ("Alpha beta ALPHA", "alpha"), "invert match flags"),
        ("regex-plus-literal", ("aaab a+b end", "a+b"), "treat highlight query as regex"),
        ("regex-dotstar-literal", ("literal .* text", ".*"), "treat highlight query as regex"),
        ("case-sensitive", ("needle Needle needle", "Needle"), "case sensitive highlight match"),
        ("overlap-aa", ("aaa", "aa"), "advance one character after match"),
        ("blank-query", ("a b", " "), "do not trim highlight query"),
        ("empty-text", ("", "x"), "invert match flags"),
        ("adjacent", ("xxabcabcxx", "abc"), "invert match flags"),
        ("no-match", ("plain text", "zzz"), "invert match flags"),
        ("unicode-text", ("Éclair éclair", "éclair"), "case sensitive highlight match"),
        ("punctuation", ("a+b/c+d", "c+d"), "treat highlight query as regex"),
        ("tabs-trimmed", ("one two", "\ttwo\t"), "do not trim highlight query"),
        ("overlap-banana", ("banana", "ana"), "advance one character after match"),
        ("multiple-case", ("One oNE one", "one"), "invert match flags"),
        ("empty-query", ("abc", ""), "invert match flags"),
        ("regex-brackets", ("x[abc]y [abc]", "[abc]"), "treat highlight query as regex"),
        ("whole-text", ("exact", "exact"), "invert match flags"),
        ("trailing-partial", ("abcab", "abc"), "invert match flags"),
    ]
    yield from cases(TEXT_HIGHLIGHT, "frontend-text-highlight-split", fragments, split_step, (
        row(name, initial, ("split",), split_step, fault) for name, initial, fault in specs
    ), gap=600)


def excerpt_correct(text, query, max_len):
    normalized = re.sub(r"\s+", " ", text).strip()
    if len(normalized) <= max_len:
        return normalized
    needle = query.strip().lower()
    match = normalized.lower().find(needle) if needle else -1
    if match < 0:
        return normalized[:max(1, max_len - 1)] + "…"
    context = max(18, (max_len - min(len(needle), max_len)) // 2)
    start = max(0, match - context)
    end = min(len(normalized), start + max_len)
    if end - start < max_len:
        start = max(0, end - max_len)
    return ("…" if start > 0 else "") + normalized[start:end] + ("…" if end < len(normalized) else "")


def excerpt_step(state, action, fault):
    text, query, max_len = state
    if fault == "truncate short excerpt":
        normalized = re.sub(r"\s+", " ", text).strip()
        return normalized[:max(1, max_len - 1)] + "…"
    if fault == "do not collapse excerpt whitespace":
        normalized = text.strip()
        if len(normalized) <= max_len:
            return normalized
        needle = query.strip().lower()
        match = normalized.lower().find(needle) if needle else -1
        if match < 0:
            return normalized[:max(1, max_len - 1)] + "…"
        context = max(18, (max_len - min(len(needle), max_len)) // 2)
        start = max(0, match - context)
        end = min(len(normalized), start + max_len)
        if end - start < max_len:
            start = max(0, end - max_len)
        return ("…" if start > 0 else "") + normalized[start:end] + ("…" if end < len(normalized) else "")
    if fault == "excerpt from tail":
        normalized = re.sub(r"\s+", " ", text).strip()
        return normalized[-max_len:] if len(normalized) > max_len else normalized
    if fault == "case sensitive excerpt match":
        normalized = re.sub(r"\s+", " ", text).strip()
        if len(normalized) <= max_len:
            return normalized
        needle = query.strip()
        match = normalized.find(needle) if needle else -1
        if match < 0:
            return normalized[:max(1, max_len - 1)] + "…"
        # For the modeled inputs a case-sensitive hit still uses the same centering.
    result = excerpt_correct(text, query, max_len)
    if fault == "omit excerpt ellipses":
        return result.replace("…", "")
    return result


def excerpt_cases():
    fragments = (
        "export function excerptAroundMatch(text: string, query: string, maxLength = 132): string {",
        'const normalized = text.replace(/\\s+/gu, " ").trim();',
        "if (normalized.length <= maxLength) return normalized;",
        "const needle = query.trim().toLowerCase();",
        'if (matchIndex < 0) return `${normalized.slice(0, Math.max(1, maxLength - 1))}…`;',
        "const context = Math.max(18, Math.floor((maxLength - Math.min(needle.length, maxLength)) / 2));",
        'return `${start > 0 ? "…" : ""}${excerpt}${end < normalized.length ? "…" : ""}`;',
    )
    long_text = "0123456789" * 20
    center_text = "a" * 80 + "needle" + "b" * 80
    specs = [
        ("short-unchanged", ("short text", "text", 132), "truncate short excerpt"),
        ("long-no-match", (long_text, "zzz", 40), "excerpt from tail"),
        ("centered-match", (center_text, "needle", 50), "excerpt from tail"),
        ("whitespace-collapsed", ("a\n\n b\t c" + "x" * 80, "none", 40), "do not collapse excerpt whitespace"),
        ("match-casefold", ("x" * 60 + "Needle" + "y" * 60, "needle", 40), "case sensitive excerpt match"),
        ("blank-query", (long_text, " ", 40), "excerpt from tail"),
        ("long-needle", ("start " + "n" * 80 + " end", "n" * 70, 40), "omit excerpt ellipses"),
        ("match-at-start", ("needle" + "x" * 100, "needle", 40), "omit excerpt ellipses"),
        ("match-at-end", ("x" * 100 + "needle", "needle", 40), "omit excerpt ellipses"),
        ("max-one", (long_text, "zzz", 1), "excerpt from tail"),
        ("multiline-match", ("a\n" * 40 + "needle" + "b\n" * 40, "needle", 40), "do not collapse excerpt whitespace"),
        ("no-match-ellipses", (long_text, "zzz", 40), "omit excerpt ellipses"),
    ]
    yield from cases(TEXT_HIGHLIGHT, "frontend-text-highlight-excerpt", fragments, excerpt_step, (
        row(name, initial, ("excerpt",), excerpt_step, fault) for name, initial, fault in specs
    ), gap=700)


def search_key_step(state, action, fault):
    focus, active, count, closed = state
    source, key = action.split(":", 1)
    if key == "Escape":
        return focus, active, count, False if fault == "ignore search escape" else True
    if source == "results":
        count = int(key)
        if active is not None and active >= count:
            active = None if fault != "keep stale active result" else active
        if focus >= count and fault != "keep stale result focus":
            focus = -1
        return focus, active, count, closed
    index = focus
    if source == "input":
        if key in ("Enter", "ShiftEnter") and count == 0 and fault == "select missing empty search result":
            active = 0
        elif key in ("Enter", "ShiftEnter") and count > 0:
            delta = -1 if key == "ShiftEnter" else 1
            if fault == "reverse search enter direction":
                delta = -delta
            base = active if active is not None and 0 <= active < count else (-1 if delta > 0 else 0)
            selected = base + delta
            if fault != "drop search modulo wrap":
                selected = (selected + count) % count
            active = selected if 0 <= selected < count else None
        elif key == "ArrowDown" and count > 0:
            focus = count - 1 if fault == "reverse input search arrows" else 0
        elif key == "ArrowUp" and count > 0:
            focus = 0 if fault == "reverse input search arrows" else count - 1
    elif source == "result":
        if key == "Enter":
            if fault == "select next result on enter" and count > 0:
                active = (index + 1) % count
            else:
                active = index if 0 <= index < count else active
        elif key == "ShiftEnter" and count > 0:
            delta = 1 if fault == "reverse search enter direction" else -1
            selected = index + delta
            active = selected if fault == "drop search modulo wrap" else (selected + count) % count
        elif key == "ArrowDown":
            if fault == "reverse result arrow direction":
                focus = index - 1 if index > 0 else -1
            elif index + 1 < count:
                focus = index + 1
            else:
                focus = (index + 1) % count if fault == "wrap result arrow at input boundary" else -1
        elif key == "ArrowUp":
            if fault == "reverse result arrow direction":
                focus = index + 1 if index + 1 < count else -1
            elif index > 0:
                focus = index - 1
            else:
                focus = count - 1 if fault == "wrap result arrow at input boundary" else -1
        elif key == "Home":
            focus = count - 1 if fault == "swap home and end result keys" else 0
        elif key == "End":
            focus = 0 if fault == "swap home and end result keys" else count - 1
    return focus, active, count, closed


def search_key_cases():
    fragments = (
        "const base = activeResultIndex >= 0 ? activeResultIndex : delta > 0 ? -1 : 0;",
        "selectResult((base + delta + count) % count);",
        "if (event.key === \"Enter\" && search.searchResults.length > 0)",
        "focusResult(0);",
        "focusResult(search.searchResults.length - 1);",
        "if (event.shiftKey) selectResult((index - 1 + search.searchResults.length) % search.searchResults.length);",
        "if (index + 1 < search.searchResults.length) focusResult(index + 1);",
        "else inputRef.current?.focus();",
        '} else if (event.key === "Home") {',
        '} else if (event.key === "End") {',
    )
    specs = [
        ("input-enter-first", (-1, None, 3, False), ("input:Enter",), "reverse search enter direction"),
        ("input-shift-enter-last", (-1, None, 3, False), ("input:ShiftEnter",), "drop search modulo wrap"),
        ("input-enter-forward", (-1, 0, 3, False), ("input:Enter",), "reverse search enter direction"),
        ("input-shift-back-wrap", (-1, 0, 3, False), ("input:ShiftEnter",), "drop search modulo wrap"),
        ("input-enter-end-wrap", (-1, 2, 3, False), ("input:Enter",), "drop search modulo wrap"),
        ("input-arrow-down", (-1, None, 3, False), ("input:ArrowDown",), "reverse input search arrows"),
        ("input-arrow-up", (-1, None, 3, False), ("input:ArrowUp",), "reverse input search arrows"),
        ("input-escape", (-1, None, 3, False), ("input:Escape",), "ignore search escape"),
        ("empty-enter", (-1, None, 0, False), ("input:Enter",), "select missing empty search result"),
        ("result-enter", (1, None, 3, False), ("result:Enter",), "select next result on enter"),
        ("result-shift-enter", (1, None, 3, False), ("result:ShiftEnter",), "reverse search enter direction"),
        ("result-shift-first-wrap", (0, None, 3, False), ("result:ShiftEnter",), "drop search modulo wrap"),
        ("result-down-middle", (1, None, 3, False), ("result:ArrowDown",), "reverse result arrow direction"),
        ("result-down-last-input", (2, None, 3, False), ("result:ArrowDown",), "wrap result arrow at input boundary"),
        ("result-up-middle", (1, None, 3, False), ("result:ArrowUp",), "reverse result arrow direction"),
        ("result-up-first-input", (0, None, 3, False), ("result:ArrowUp",), "wrap result arrow at input boundary"),
        ("result-home", (2, None, 4, False), ("result:Home",), "swap home and end result keys"),
        ("result-end", (0, None, 4, False), ("result:End",), "swap home and end result keys"),
        ("result-escape", (2, 1, 3, False), ("result:Escape",), "ignore search escape"),
        ("active-one-forward", (-1, 1, 4, False), ("input:Enter",), "reverse search enter direction"),
        ("active-one-backward", (-1, 1, 4, False), ("input:ShiftEnter",), "reverse search enter direction"),
        ("results-shrink-active", (1, 2, 4, False), ("results:2",), "keep stale active result"),
        ("results-shrink-focus", (3, 1, 4, False), ("results:2",), "keep stale result focus"),
        ("single-enter-forward", (-1, 0, 1, False), ("input:Enter",), "drop search modulo wrap"),
        ("single-shift-back", (-1, 0, 1, False), ("input:ShiftEnter",), "drop search modulo wrap"),
        ("five-end-key", (1, None, 5, False), ("result:End",), "swap home and end result keys"),
    ]
    yield from cases(ROOM_SEARCH, "frontend-room-search-keyboard", fragments, search_key_step, (
        row(name, initial, actions, search_key_step, fault) for name, initial, actions, fault in specs
    ), gap=1050)


def search_lifecycle_step(state, action, fault):
    show, query, submitted, searching, error, count, encrypted, active = state[:8]
    if action == "submit":
        current = query.strip()
        if fault != "do not submit trimmed query":
            query = current
        submitted = query
        active = None
    elif action.startswith("change:"):
        query = action.split(":", 1)[1]
        if fault != "keep submitted query after typing":
            submitted = ""
        if fault != "keep active result after typing":
            active = None
    elif action == "hide":
        show = False
        if fault != "keep search state after hide":
            submitted = ""
            active = None
    elif action.startswith("results:"):
        count = int(action.split(":", 1)[1])
    if not show:
        return show, query, submitted, searching, error, count, encrypted, active, False, False, False
    current = query.strip()
    if encrypted:
        ran = bool(current)
    else:
        ran = bool(submitted and submitted == current)
        if fault == "treat stale hub search as submitted":
            ran = bool(submitted)
    empty = ran and not searching and not error and count == 0
    if fault == "show empty over search error":
        empty = ran and not searching and count == 0
    if fault == "ignore nonempty search results in empty state":
        empty = ran and not searching and not error
    if fault == "never show empty search state":
        empty = False
    return show, query, submitted, searching, error, count, encrypted, active, True, empty, ran


def search_lifecycle_cases():
    fragments = (
        "if (!search.showSearch) {",
        'setSubmittedQuery("");',
        "setActiveResultId(null);",
        "const currentQuery = search.searchQuery.trim();",
        "const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);",
        "const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;",
        'onChange={(event) => { setSubmittedQuery(""); setActiveResultId(null); search.setSearchQuery(event.target.value); }}',
    )
    specs = [
        ("hub-submit-empty", (True, "abc", "", False, "", 0, False, None), ("submit",), "never show empty search state"),
        ("hub-stale-after-typing", (True, "abc", "", False, "", 0, False, None), ("submit", "change:abcd"), "keep submitted query after typing"),
        ("encrypted-live-empty", (True, "abc", "", False, "", 0, True, None), ("change:abc",), "never show empty search state"),
        ("hide-resets", (True, "abc", "abc", False, "", 0, False, 2), ("hide",), "keep search state after hide"),
        ("error-blocks-empty", (True, "abc", "", False, "err", 0, False, None), ("submit",), "show empty over search error"),
        ("results-block-empty", (True, "abc", "", False, "", 2, False, None), ("submit",), "ignore nonempty search results in empty state"),
        ("typing-clears-active", (True, "abc", "abc", False, "", 2, False, 1), ("change:abcd",), "keep active result after typing"),
        ("trimmed-submit", (True, " abc ", "", False, "", 0, False, None), ("submit",), "do not submit trimmed query"),
    ]
    yield from cases(ROOM_SEARCH, "frontend-room-search-lifecycle", fragments, search_lifecycle_step, (
        row(name, initial, actions, search_lifecycle_step, fault) for name, initial, actions, fault in specs
    ), gap=4200)


# ---------------------------------------------------------------------------
# Frontend checklist and invite panel
# ---------------------------------------------------------------------------


def checklist_progress_step(state, action, fault):
    total, done = state
    if total == 0:
        percent = 0
        label = "0 项"
    else:
        ratio = done / total * 100
        percent = math.floor(ratio + 0.5)
        if fault == "floor checklist completion percent":
            percent = math.floor(ratio)
        if fault == "increment checklist completion percent":
            percent += 1
        label = f"{done}/{total} · {percent}%"
    maximum = max(1, total)
    if fault == "allow zero checklist progress max":
        maximum = total
    if fault == "hide empty checklist count" and total == 0:
        label = ""
    return label, percent, maximum


def checklist_progress_cases():
    fragments = (
        'const done = items.filter((item) => item.status === "done").length;',
        "const completionPercent = items.length === 0 ? 0 : Math.round((done / items.length) * 100);",
        '{items.length === 0 ? "0 项" : `${done}/${items.length} · ${completionPercent}%`}',
        "<progress aria-label=\"清单完成进度\" value={done} max={Math.max(1, items.length)} />",
    )
    specs = [
        ("empty", (0, 0), "hide empty checklist count"),
        ("one-zero", (1, 0), "increment checklist completion percent"),
        ("one-done", (1, 1), "increment checklist completion percent"),
        ("half", (2, 1), "increment checklist completion percent"),
        ("third", (3, 1), "increment checklist completion percent"),
        ("two-thirds", (3, 2), "floor checklist completion percent"),
        ("quarter", (4, 1), "increment checklist completion percent"),
        ("three-quarters", (4, 3), "increment checklist completion percent"),
        ("five-eighths", (8, 5), "floor checklist completion percent"),
        ("zero-progress-max", (0, 0), "allow zero checklist progress max"),
    ]
    yield from cases(CHECKLIST, "frontend-checklist-progress", fragments, checklist_progress_step, (
        row(name, initial, ("render",), checklist_progress_step, fault) for name, initial, fault in specs
    ), gap=1300)


def checklist_event_step(state, action, fault):
    if state[0] == "ime":
        _, pending, submits = state
        if action == "key:composition-enter":
            pending = fault != "ignore ime composition enter"
        elif action == "key:plain-enter":
            pending = fault == "swallow plain enter"
        elif action == "timeout":
            if fault != "do not reset ime enter flag":
                pending = False
        elif action == "submit":
            if pending and fault != "submit swallowed ime enter":
                pending = fault == "keep ime enter flag after submit"
            else:
                submits += 1
                pending = False
        elif action == "key:plain-enter" and fault == "swallow plain enter":
            pending = True
        return "ime", pending, submits
    room_match, item_present, open_group, highlighted, cleared = state
    if action == "focus-event":
        if room_match or fault == "accept wrong room checklist focus":
            highlighted = fault != "do not highlight missing checklist item" or item_present
            open_group = item_present and fault != "do not open containing checklist group"
    elif action == "timeout" and fault != "keep checklist highlight forever":
        highlighted = False
        cleared = True
    return room_match, item_present, open_group, highlighted, cleared


def checklist_event_cases():
    ime_fragments = (
        "const noteImeEnter = (event: KeyboardEvent<HTMLInputElement>) => {",
        'if (event.key !== "Enter") return;',
        "if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {",
        "imeEnterRef.current = true;",
        "window.setTimeout(() => {",
        "imeEnterRef.current = false;",
        "const ignore = imeEnterRef.current;",
        "if (!ignoreImeEnterSubmit()) saveManual();",
    )
    ime_specs = [
        ("composition-enter-swallowed", ("ime", False, 0), ("key:composition-enter", "submit"), "ignore ime composition enter"),
        ("plain-enter-submits", ("ime", False, 0), ("key:plain-enter", "submit"), "swallow plain enter"),
        ("flag-clears-after-submit", ("ime", False, 0), ("key:composition-enter", "submit", "submit"), "keep ime enter flag after submit"),
        ("timeout-clears", ("ime", False, 0), ("key:composition-enter", "timeout", "submit"), "do not reset ime enter flag"),
        ("double-composition", ("ime", False, 0), ("key:composition-enter", "key:composition-enter", "submit"), "submit swallowed ime enter"),
        ("manual-edit-shared", ("ime", False, 1), ("key:composition-enter", "submit"), "ignore ime composition enter"),
    ]
    yield from cases(CHECKLIST, "frontend-checklist-ime-enter", ime_fragments, checklist_event_step, (
        row(name, initial, actions, checklist_event_step, fault) for name, initial, actions, fault in ime_specs
    ), gap=4500)
    focus_fragments = (
        "const onFocusItem = (event: Event) => {",
        "if (!(event instanceof CustomEvent) || event.detail?.roomId !== roomId) return;",
        "setHighlightedId(itemId);",
        'const group = item?.closest("details");',
        "if (group) group.open = true;",
        "element?.focus({ preventScroll: true });",
        "clearHighlight = window.setTimeout(() => setHighlightedId(null), 2400);",
        "window.clearTimeout(clearHighlight);",
    )
    focus_specs = [
        ("matching-room", (True, True, False, False, False), ("focus-event",), "do not open containing checklist group"),
        ("wrong-room", (False, True, False, False, False), ("focus-event",), "accept wrong room checklist focus"),
        ("missing-item", (True, False, False, False, False), ("focus-event",), "do not highlight missing checklist item"),
        ("timeout-clears", (True, True, False, False, False), ("focus-event", "timeout"), "keep checklist highlight forever"),
    ]
    yield from cases(CHECKLIST, "frontend-checklist-focus-event", focus_fragments, checklist_event_step, (
        row(name, initial, actions, checklist_event_step, fault) for name, initial, actions, fault in focus_specs
    ), gap=850)


def invite_status_step(state, action, fault):
    revoked, remaining, expired = state
    if revoked and fault != "ignore revoked invite status":
        return "已吊销"
    if remaining <= 0 and fault != "ignore exhausted invite status":
        return "已用完"
    if expired and fault != "ignore expired invite status":
        return "已过期"
    if fault == "off by one invite remaining":
        remaining -= 1
    return f"剩余 {remaining} 次"


def invite_status_cases():
    fragments = (
        "function inviteStatusLabel(inv: RoomInviteView): string {",
        'if (inv.revoked_at) return "已吊销";',
        "const remaining = (inv.max_uses ?? 1) - (inv.use_count ?? 0);",
        'if (remaining <= 0) return "已用完";',
        'if (inv.is_expired) return "已过期";',
        "return `剩余 ${remaining} 次`;",
    )
    specs = [
        ("revoked", (True, 3, False), "ignore revoked invite status"),
        ("revoked-exhausted-expired", (True, 0, True), "ignore revoked invite status"),
        ("exhausted", (False, 0, False), "ignore exhausted invite status"),
        ("exhausted-expired", (False, 0, True), "ignore exhausted invite status"),
        ("expired", (False, 2, True), "ignore expired invite status"),
        ("remaining-one", (False, 1, False), "off by one invite remaining"),
        ("remaining-three", (False, 3, False), "off by one invite remaining"),
        ("negative-remaining", (False, -2, False), "ignore exhausted invite status"),
    ]
    yield from cases(INVITE_SECTION, "frontend-invite-status-precedence", fragments, invite_status_step, (
        row(name, initial, ("render",), invite_status_step, fault) for name, initial, fault in specs
    ), gap=600)


def invite_direct_step(state, action, fault):
    address, adding, client, group = state
    trimmed = address.strip() if fault != "do not trim direct add address" else address
    if fault == "reject padded direct add address" and address != address.strip():
        trimmed = ""
    button = bool(trimmed) and not adding and client and group
    if fault == "enable direct add while busy":
        button = bool(trimmed) and client and group
    enter = bool(trimmed)
    if fault == "require xmtp client for direct add enter":
        enter = enter and client
    if fault == "require xmtp group for direct add enter":
        enter = enter and group
    return button, enter


def invite_direct_cases():
    fragments = (
        'onKeyDown={(e) => e.key === "Enter" && directAddress.trim() && void handleDirectAdd()}',
        "disabled={addingDirect || !directAddress.trim() || !xmtpClient || !xmtpGroupId}",
        '{addingDirect ? "加入中…" : "直接加入"}',
        "请先在聊天区解锁你的本机加密身份以启用直接拉群。",
    )
    specs = [
        ("ready", (" 0xabc ", False, True, True), "reject padded direct add address"),
        ("blank", ("   ", False, True, True), "do not trim direct add address"),
        ("adding", ("0xabc", True, True, True), "enable direct add while busy"),
        ("no-client", ("0xabc", False, False, True), "require xmtp client for direct add enter"),
        ("no-group", ("0xabc", False, True, False), "require xmtp group for direct add enter"),
    ]
    yield from cases(INVITE_SECTION, "frontend-direct-add-gate", fragments, invite_direct_step, (
        row(name, initial, ("render",), invite_direct_step, fault) for name, initial, fault in specs
    ), gap=620)


def invite_scope_step(state, action, fault):
    scopes, scope, checked = state
    if fault == "invert scope checkbox write":
        checked = not checked
    if checked:
        result = scopes if scope in scopes or fault == "duplicate checked scope" else (*scopes, scope)
    else:
        result = tuple(item for item in scopes if item != scope)
        if fault == "leave unchecked scope":
            result = scopes
    return result


def invite_scope_cases():
    fragments = (
        "checked={invScopeChecks.includes(scope)}",
        "setInvScopeChecks((prev) =>",
        "e.target.checked ? [...prev, scope] : prev.filter((s) => s !== scope),",
    )
    specs = [
        ("check-new", ((), "calendar.read", True), "invert scope checkbox write"),
        ("uncheck-existing", (("calendar.read", "mail.read"), "calendar.read", False), "leave unchecked scope"),
        ("check-other-keeps", (("mail.read",), "calendar.read", True), "duplicate checked scope"),
    ]
    yield from cases(INVITE_SECTION, "frontend-invite-scope-toggle", fragments, invite_scope_step, (
        row(name, initial, ("toggle",), invite_scope_step, fault) for name, initial, fault in specs
    ), gap=520)


# ---------------------------------------------------------------------------
# Frontend markdown, message targeting, and header controls
# ---------------------------------------------------------------------------


def safe_link_step(state, action, fault):
    raw = state
    href = raw.strip()
    if not href or any(ch.isspace() for ch in href) or any(ord(ch) < 32 or ord(ch) == 127 for ch in href) or "\\" in href:
        return ("external", href) if fault == "allow whitespace markdown link" else None
    lower = href.lower()
    if lower.startswith(("http://", "https://")):
        parsed = urlsplit(href)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            return ("external", href) if fault != "mark external markdown link internal" else ("internal", href)
        return None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", href) or href.startswith("//"):
        if fault == "allow unsafe markdown scheme":
            return ("external", href)
        return None
    if fault == "reject safe relative markdown link":
        return None
    return "internal", href


def markdown_link_cases():
    fragments = (
        "function safeLinkUrl(raw: string): SafeLink | null {",
        "const href = raw.trim();",
        'if (!href || WHITESPACE.test(href) || CONTROL_CHARACTER.test(href) || href.includes("\\\\")) return null;',
        "if (/^https?:\\/\\//iu.test(href)) {",
        "return (url.protocol === \"http:\" || url.protocol === \"https:\") && url.hostname",
        "if (URL_SCHEME.test(href) || href.startsWith(\"//\")) return null;",
        'return url.protocol === "https:" ? { href, external: false } : null;',
    )
    specs = [
        ("https", "https://example.com/x", "mark external markdown link internal"),
        ("http", "http://example.com/x", "mark external markdown link internal"),
        ("javascript", "javascript:alert(1)", "allow unsafe markdown scheme"),
        ("data", "data:text/html,x", "allow unsafe markdown scheme"),
        ("protocol-relative", "//example.com/x", "allow unsafe markdown scheme"),
        ("whitespace", "https://example.com/a b", "allow whitespace markdown link"),
        ("relative", "/rooms/abc", "reject safe relative markdown link"),
        ("anchor", "#section", "reject safe relative markdown link"),
    ]
    yield from cases(MARKDOWN, "frontend-markdown-safe-link", fragments, safe_link_step, (
        row(name, value, ("link",), safe_link_step, fault) for name, value, fault in specs
    ), gap=820)


def markdown_highlight_step(state, action, fault):
    kinds, count = state
    highlighted = 0
    for kind in kinds:
        is_text = kind == "text"
        if fault == "highlight markdown code and mentions":
            is_text = True
        if fault == "suppress markdown text highlighting":
            is_text = False
        if is_text:
            highlighted += count
    return highlighted


def markdown_highlight_cases():
    fragments = (
        "function HighlightedInlineText({ text, query }: { text: string; query?: string }) {",
        "if (!query?.trim()) return <>{text}</>;",
        "splitTextMatches(text, query).map",
        "function renderInline(nodes: readonly InlineNode[]",
        'case "text":',
        "<HighlightedInlineText text={node.text} query={highlightQuery} />",
        'case "code":',
        'case "mention":',
    )
    specs = [
        ("text-only", (("text",), 2), "suppress markdown text highlighting"),
        ("code-not-highlighted", (("code",), 2), "highlight markdown code and mentions"),
        ("mention-not-highlighted", (("mention",), 2), "highlight markdown code and mentions"),
        ("mixed", (("text", "code", "text"), 1), "highlight markdown code and mentions"),
        ("nested-text", (("strong", "text"), 1), "highlight markdown code and mentions"),
    ]
    yield from cases(MARKDOWN, "frontend-markdown-highlight-target", fragments, markdown_highlight_step, (
        row(name, initial, ("render",), markdown_highlight_step, fault) for name, initial, fault in specs
    ), gap=640)


def code_collapse_step(state, action, fault):
    lines, expanded = state
    threshold = 14
    if fault == "collapse fourteen line code block":
        threshold = 13
    collapsible = lines > threshold
    if fault == "collapse every code block":
        collapsible = True
    collapsed = collapsible and (not expanded or fault == "ignore expanded code state")
    label = f"展开全部 {lines} 行" if collapsed else "收起"
    if fault == "invert code toggle label":
        label = "收起" if collapsed else f"展开全部 {lines} 行"
    return collapsible, collapsed, label


def code_collapse_cases():
    fragments = (
        "const COLLAPSED_CODE_LINE_COUNT = 14;",
        "const collapsible = lineCount > COLLAPSED_CODE_LINE_COUNT;",
        "const collapsed = collapsible && !expanded;",
        'data-collapsed={collapsed ? "true" : "false"}',
        '<span>{collapsed ? `展开全部 ${lineCount} 行` : "收起"}</span>',
    )
    specs = [
        ("fourteen", (14, False), "collapse fourteen line code block"),
        ("fifteen", (15, False), "invert code toggle label"),
        ("fifteen-expanded", (15, True), "ignore expanded code state"),
        ("one", (1, False), "collapse every code block"),
        ("twenty-expanded", (20, True), "ignore expanded code state"),
    ]
    yield from cases(MARKDOWN, "frontend-code-collapse-boundary", fragments, code_collapse_step, (
        row(name, initial, ("render",), code_collapse_step, fault) for name, initial, fault in specs
    ), gap=4200)


def message_step(state, action, fault):
    kind = state[0]
    if kind == "highlight":
        _, message_id, highlight_id = state
        targeted = message_id == highlight_id
        if fault == "highlight every message row":
            targeted = True
        if fault == "drop targeted message highlight":
            targeted = False
        return "highlight", targeted
    if kind == "copy":
        _, text, attachment, content = state
        if text:
            value = text
        elif attachment:
            value = "加密附件"
        else:
            value = content
        if fault == "copy raw encrypted attachment envelope" and attachment and not text:
            value = content
        if fault == "copy empty attachment fallback" and attachment and not text:
            value = ""
        if fault == "copy empty message body":
            value = ""
        return "copy", value
    _, moved, interactive = state
    threshold = 12
    if fault == "open menu at twelve pixel drag":
        threshold = 11
    if fault == "ignore interactive message target":
        interactive = False
    opened = moved < threshold and not interactive
    if fault == "never open touch message menu":
        opened = False
    return "touch", opened


def message_cases():
    highlight_fragments = (
        "export interface MessageSearchHighlight {",
        "messageId: string;",
        "searchHighlightQuery={searchHighlight?.messageId === item.message.id ? searchHighlight.query : undefined}",
    )
    specs = [
        ("highlight-target", ("highlight", "m1", "m1"), "drop targeted message highlight"),
        ("highlight-neighbor-hidden", ("highlight", "m2", "m1"), "highlight every message row"),
        ("highlight-empty-id", ("highlight", "", "m1"), "highlight every message row"),
        ("highlight-same-empty", ("highlight", "", ""), "drop targeted message highlight"),
    ]
    yield from cases(MESSAGE_ITEM, "frontend-message-search-target", highlight_fragments, message_step, (
        row(name, initial, ("render",), message_step, fault) for name, initial, fault in specs
    ), gap=10000)
    copy_fragments = (
        "function readableMessageBody(content: string): { text: string; isAttachment: boolean }",
        'if (parsed.kind === "invalid") return { text: "【无法打开的附件】", isAttachment: true };',
        '<MessageCopyButton text={body.text || (body.isAttachment ? "加密附件" : message.content)} />',
    )
    copy_specs = [
        ("copy-body", ("copy", "hello", False, "raw"), "copy empty message body"),
        ("copy-attachment-fallback", ("copy", "", True, "{\"attachment\":true}"), "copy raw encrypted attachment envelope"),
        ("copy-invalid-fallback", ("copy", "", True, "invalid"), "copy empty attachment fallback"),
    ]
    yield from cases(MESSAGE_ITEM, "frontend-message-copy-fallback", copy_fragments, message_step, (
        row(name, initial, ("copy",), message_step, fault) for name, initial, fault in copy_specs
    ), gap=6200)
    touch_fragments = (
        'target.closest("a,button,input,textarea,select,summary,[role=\\"button\\"]")',
        "if (event.pointerType !== \"touch\") return;",
        "const moved = Math.hypot(event.clientX - touchStart.current.x, event.clientY - touchStart.current.y);",
        "if (moved < 12 && !isInteractiveTarget(event.target)) setMenu(true);",
    )
    touch_specs = [
        ("touch-still", ("touch", 0, False), "never open touch message menu"),
        ("touch-eleven", ("touch", 11, False), "open menu at twelve pixel drag"),
        ("touch-button", ("touch", 0, True), "ignore interactive message target"),
    ]
    yield from cases(MESSAGE_ITEM, "frontend-message-touch-menu", touch_fragments, message_step, (
        row(name, initial, ("pointerup",), message_step, fault) for name, initial, fault in touch_specs
    ), gap=3600)


def header_step(state, action, fault):
    if state[0] == "checklist":
        _, total, done = state
        shown = total is not None and total > 0
        if fault == "show zero checklist count":
            shown = total is not None
        if fault == "show undefined checklist count":
            shown = True
        if fault == "hide positive checklist count" and total and total > 0:
            shown = False
        return "checklist", f"{done}/{total}" if shown else None
    _, open_menu, event, quiet_active = state
    if event == "toggle":
        open_menu = not open_menu
    elif event == "outside" and fault != "ignore quiet menu outside pointer":
        open_menu = False
    elif event == "escape" and fault != "ignore quiet menu escape":
        open_menu = False
    elif event == "choose-hour":
        if fault != "keep quiet menu open after choice":
            open_menu = False
    return "quiet", open_menu, quiet_active


def header_cases():
    fragments = (
        "if (event.target instanceof Node && quietMenuRef.current && !quietMenuRef.current.contains(event.target)) {",
        "setQuietMenuOpen(false);",
        'if (event.key === "Escape") setQuietMenuOpen(false);',
        "function chooseQuiet(until: number | null) {",
        "onQuietUntilChange?.(until);",
        "checklist.total !== undefined && checklist.total > 0 && <span>{checklist.done}/{checklist.total}</span>",
    )
    specs = [
        ("checklist-positive", ("checklist", 4, 2), ("render",), "hide positive checklist count"),
        ("checklist-zero", ("checklist", 0, 0), ("render",), "show zero checklist count"),
        ("checklist-undefined", ("checklist", None, 0), ("render",), "show undefined checklist count"),
        ("quiet-outside", ("quiet", True, "outside", False), ("event",), "ignore quiet menu outside pointer"),
        ("quiet-escape", ("quiet", True, "escape", False), ("event",), "ignore quiet menu escape"),
        ("quiet-choice", ("quiet", True, "choose-hour", False), ("event",), "keep quiet menu open after choice"),
    ]
    yield from cases(ROOM_HEADER, "frontend-room-header-controls", fragments, header_step, (
        row(name, initial, actions, header_step, fault) for name, initial, actions, fault in specs
    ), gap=3000)


# ---------------------------------------------------------------------------
# Case inventory
# ---------------------------------------------------------------------------


def backend_cases():
    yield from invite_state_cases()
    yield from pending_guard_cases()
    yield from deliver_cases()
    yield from identity_seat_cases()
    yield from routine_cases()
    yield from correction_cases()
    yield from role_cases()
    yield from revocation_cases()
    yield from bind_cases()
    yield from house_rule_cases()
    yield from scope_boundary_cases()
    yield from template_create_cases()


def frontend_cases():
    yield from split_cases()
    yield from excerpt_cases()
    yield from search_key_cases()
    yield from search_lifecycle_cases()
    yield from checklist_progress_cases()
    yield from checklist_event_cases()
    yield from invite_status_cases()
    yield from invite_direct_cases()
    yield from invite_scope_cases()
    yield from markdown_link_cases()
    yield from markdown_highlight_cases()
    yield from code_collapse_cases()
    yield from message_cases()
    yield from header_cases()


TRANSITIONS = tuple((*backend_cases(), *frontend_cases()))

SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
