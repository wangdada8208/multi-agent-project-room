"""Bounded Wave 181B backend invite, redemption, permission and template contracts (model132).

Anchors only already-merged production files on main (608b262), Wave 181B (223afa0):
- backend/app/api/invites.py
- backend/app/api/invites_redeem.py
- backend/app/api/permissions.py
- backend/app/api/templates.py

All family IDs use the unique prefix ``m132_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#566/#567/#568/#569).
"""

from collections import defaultdict
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave195a-backend181b-invites-templates-members-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

INVITES_PY = "backend/app/api/invites.py"
REDEEM_PY = "backend/app/api/invites_redeem.py"
PERMISSIONS_PY = "backend/app/api/permissions.py"
TEMPLATES_PY = "backend/app/api/templates.py"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# Wave 181B — backend/app/api/invites.py
# ==============================================================================

def _deny_redemption_model(state, fault):
    """Wave 181B: deny_redemption expires due pending redemptions with 410 before denying."""
    status, is_due, reason_arg = state
    if status != "pending":
        return (409, status, None)
    if is_due and fault != "skip-due-expiry-check":
        return (410, "expired", None)
    final_reason = (reason_arg if reason_arg else "denied") if fault != "drop-default-reason" else reason_arg
    return (200, "denied", final_reason)


DENY_RED_FAULTS = ("skip-due-expiry-check", "drop-default-reason")
DENY_RED_ITEMS = [
    ("due-no-reason", ("pending", True, None)),
    ("due-empty-reason", ("pending", True, "")),
    ("due-custom-reason", ("pending", True, "spam")),
    ("due-owner-reason", ("pending", True, "not_allowed")),
    ("due-policy-reason", ("pending", True, "policy")),
    ("due-other-reason", ("pending", True, "duplicate")),
    ("fresh-none-reason", ("pending", False, None)),
    ("fresh-empty-reason", ("pending", False, "")),
    ("due-reason-x", ("pending", True, "x")),
    ("due-reason-y", ("pending", True, "y")),
    ("due-reason-z", ("pending", True, "z")),
    ("due-reason-w", ("pending", True, "w")),
]

matrix(INVITES_PY, "m132_invites_deny_redemption_due_expiry", (
    "if _pending_redemption_is_due(redemption, now):",
    "await _expire_pending_redemption(db, redemption_id, now)",
    'raise HTTPException(status_code=410, detail="加入申请已过期")',
    'await _deny_pending_redemption(',
    'payload.reason or "denied"',
), observable_rows(computed_rows(DENY_RED_ITEMS, _deny_redemption_model), _deny_redemption_model, DENY_RED_FAULTS),
    _deny_redemption_model, DENY_RED_FAULTS, gap=360)


def _accept_exact_expiry_guard_model(state, fault):
    """Wave 181B: exact expiry guard passes already-loaded invite without double SELECT."""
    invite_found, expires_at_ms, now_ms = state
    if not invite_found:
        return (404, 0)
    expired = (expires_at_ms < now_ms) if fault == "strict-lt-expiry" else (expires_at_ms <= now_ms)
    if expired:
        return (410, 1)
    select_count = 2 if fault == "double-select-invite" else 1
    return (200, select_count)


EXACT_EXP_FAULTS = ("strict-lt-expiry", "double-select-invite")
EXACT_EXP_ITEMS = [
    (f"exact-{ts}", (True, ts, ts))
    for ts in (0, 1000, 5000, 10_000, 1_700_000_000_000, 1_800_000_000_000)
] + [
    (f"live-{exp}-{now}", (True, exp, now))
    for exp, now in ((1001, 1000), (5001, 5000), (20_000, 10_000), (999_999, 100), (1_800_000_000_001, 1_800_000_000_000))
]

matrix(INVITES_PY, "m132_invites_accept_exact_expiry_reuse", (
    "async def accept_room_invite_exact_expiry_guard(",
    "invite = await _get_invite_or_404(db, token)",
    "if as_utc(invite.expires_at) <= datetime.now(timezone.utc):",
    "return await accept_room_invite_with_invite(",
), observable_rows(computed_rows(EXACT_EXP_ITEMS, _accept_exact_expiry_guard_model), _accept_exact_expiry_guard_model, EXACT_EXP_FAULTS),
    _accept_exact_expiry_guard_model, EXACT_EXP_FAULTS, gap=360)


def _consume_invite_use_model(state, fault):
    """Conditional UPDATE predicate for invite capacity."""
    use_count, max_uses, used_at_set, revoked_at_set, expires_gt_now, pg_room_active = state
    if use_count >= max_uses and fault != "ignore-use-count":
        return False
    legacy_ok = (max_uses > 1) or (use_count > 0) or (not used_at_set)
    if not legacy_ok and fault != "ignore-legacy-used-at":
        return False
    if fault == "block-multi-use-if-used-at" and used_at_set:
        return False
    if revoked_at_set and fault != "ignore-revoked-at":
        return False
    if not expires_gt_now and fault != "ignore-expires-at":
        return False
    if not pg_room_active and fault != "ignore-room-active-lock":
        return False
    return True


CONSUME_FAULTS = (
    "ignore-use-count",
    "ignore-legacy-used-at",
    "block-multi-use-if-used-at",
    "ignore-revoked-at",
    "ignore-expires-at",
    "ignore-room-active-lock",
)
CONSUME_ITEMS = [
    (f"full-single-u{u}", (u, 1, False, False, True, True))
    for u in (1, 2, 3)
] + [
    (f"full-multi-u{u}-m{m}", (u, m, True, False, True, True))
    for u, m in ((2, 2), (5, 5), (10, 10))
] + [
    ("legacy-single-used-at", (0, 1, True, False, True, True)),
    ("legacy-single-used-at-revoked", (0, 1, True, True, True, True)),
] + [
    (f"multi-stamped-u{u}-m{m}", (u, m, True, False, True, True))
    for u, m in ((1, 2), (1, 5), (2, 5), (3, 10), (0, 3), (4, 5))
] + [
    (f"revoked-m{m}", (0, m, False, True, True, True))
    for m in (1, 2, 5, 10)
] + [
    (f"expired-m{m}", (0, m, False, False, False, True))
    for m in (1, 2, 5, 10)
] + [
    (f"inactive-room-m{m}", (0, m, False, False, True, False))
    for m in (1, 2, 5, 10)
]

matrix(INVITES_PY, "m132_invites_consume_use_conditional_guard", (
    "RoomInvite.use_count < RoomInvite.max_uses,",
    "RoomInvite.max_uses > 1,",
    "RoomInvite.use_count > 0,",
    "RoomInvite.used_at.is_(None),",
    "RoomInvite.revoked_at.is_(None),",
    "RoomInvite.expires_at > now,",
), observable_rows(computed_rows(CONSUME_ITEMS, _consume_invite_use_model), _consume_invite_use_model, CONSUME_FAULTS),
    _consume_invite_use_model, CONSUME_FAULTS, gap=360)


def _revoke_invite_model(state, fault):
    """Returns (http_status, cascades_pending)."""
    found, room_matches, revoked_at_set, max_uses, use_count, used_at_set = state
    if not found or not room_matches:
        return (404, False)
    if revoked_at_set and fault != "allow-double-revoke":
        return (409, False)
    single_consumed = max_uses <= 1 and ((use_count or 0) > 0 or used_at_set)
    if single_consumed and fault != "allow-revoke-consumed-single":
        return (409, False)
    if fault == "block-revoke-used-multi" and max_uses > 1 and (use_count > 0 or used_at_set):
        return (409, False)
    return (200, True)


REVOKE_INV_FAULTS = (
    "allow-double-revoke",
    "allow-revoke-consumed-single",
    "block-revoke-used-multi",
)
REVOKE_INV_ITEMS = [
    ("already-revoked-s0", (True, True, True, 1, 0, False)),
    ("already-revoked-m2", (True, True, True, 5, 2, True)),
    ("already-revoked-s1", (True, True, True, 1, 1, True)),
    ("single-consumed-cnt1", (True, True, False, 1, 1, False)),
    ("single-consumed-usedat", (True, True, False, 1, 0, True)),
    ("single-consumed-both", (True, True, False, 1, 1, True)),
    ("single-consumed-max0", (True, True, False, 0, 0, True)),
    ("multi-partial-2-1", (True, True, False, 2, 1, False)),
    ("multi-partial-5-2-usedat", (True, True, False, 5, 2, True)),
    ("multi-partial-10-9", (True, True, False, 10, 9, True)),
    ("multi-partial-3-0-usedat", (True, True, False, 3, 0, True)),
    ("multi-partial-10-1", (True, True, False, 10, 1, False)),
]

matrix(INVITES_PY, "m132_invites_revoke_guard_matrix", (
    "if invite is None or invite.room_id != room_id:",
    "if invite.revoked_at is not None:",
    "if invite.max_uses <= 1 and ((invite.use_count or 0) > 0 or invite.used_at is not None):",
    '.values(status="revoked", decided_at=now, deny_reason="invite_revoked")',
), observable_rows(computed_rows(REVOKE_INV_ITEMS, _revoke_invite_model), _revoke_invite_model, REVOKE_INV_FAULTS),
    _revoke_invite_model, REVOKE_INV_FAULTS, gap=900)


def _approve_redemption_model(state, fault):
    """Returns (http_status, outcome, consumed_slot, rolled_back)."""
    is_due, kind, human_active, consume_ok, claim_ok, fresh_due = state
    if is_due and fault != "skip-initial-due":
        return (410, "expired", False, False)
    if kind == "human" and not human_active:
        if fault == "burn-slot-for-inactive-human":
            return (409, "denied:redeemer_unavailable", True, False)
        return (409, "denied:redeemer_unavailable", False, False)
    if not consume_ok:
        return (409, "denied:invite_closed", False, False)
    if not claim_ok:
        if fault == "no-rollback-on-claim-race":
            return (409, "race_orphan_slot", True, False)
        if fresh_due:
            return (410, "expired", True, True)
        return (409, "already_handled", True, True)
    target = "consumed" if kind == "human" else "approved"
    if fault == "wrong-target-status":
        target = "approved" if kind == "human" else "consumed"
    return (200, target, True, False)


APPROVE_FAULTS = (
    "skip-initial-due",
    "burn-slot-for-inactive-human",
    "no-rollback-on-claim-race",
    "wrong-target-status",
)
APPROVE_ITEMS = [
    ("due-human-active", (True, "human", True, True, True, True)),
    ("due-agent", (True, "agent", True, True, True, True)),
    ("due-human-inactive", (True, "human", False, True, True, True)),
    ("inactive-human-no-burn", (False, "human", False, True, True, False)),
    ("inactive-human-closed-inv", (False, "human", False, False, True, False)),
    ("claim-race-human-fresh", (False, "human", True, True, False, False)),
    ("claim-race-human-due", (False, "human", True, True, False, True)),
    ("claim-race-agent-fresh", (False, "agent", True, True, False, False)),
    ("claim-race-agent-due", (False, "agent", True, True, False, True)),
    ("approve-ok-human", (False, "human", True, True, True, False)),
    ("approve-ok-agent", (False, "agent", True, True, True, False)),
]

matrix(INVITES_PY, "m132_invites_approve_redemption_atomic", (
    "if _pending_redemption_is_due(redemption, now):",
    'await _deny_pending_redemption(',
    '"redeemer_unavailable"',
    '"invite_closed"',
    'target_status = "consumed" if redemption.kind == "human" else "approved"',
    "if claimed.rowcount != 1:",
    "await db.rollback()",
), observable_rows(computed_rows(APPROVE_ITEMS, _approve_redemption_model), _approve_redemption_model, APPROVE_FAULTS),
    _approve_redemption_model, APPROVE_FAULTS, gap=900)


# ==============================================================================
# Wave 181B — backend/app/api/invites_redeem.py
# ==============================================================================

def _accept_with_invite_model(state, fault):
    """Returns (http_status, outcome)."""
    expired, revoked, has_perm, room_active, req_approval, existing_status, active_rev, rev_newer_or_eq, has_cap, invite_role = state
    if expired and fault != "ignore-expiry":
        return (410, "expired")
    if revoked and fault != "ignore-revoked":
        return (410, "revoked")
    if has_perm:
        if not room_active and fault != "ignore-closed-room-existing":
            return (404, "room_closed")
        return (200, f"existing:{invite_role}")
    if req_approval:
        if existing_status == "pending":
            return (200, "pending")
        if existing_status in ("denied", "revoked"):
            return (409, "denied")
        if existing_status == "expired":
            return (410, "expired")
        if existing_status is not None:
            return (409, "handled")
        if not room_active:
            return (404, "room_closed")
        return (200, "filed_pending")
    if not room_active:
        return (404, "room_closed")
    if active_rev and fault != "ignore-active-rev":
        return (409, "active_revocation")
    if rev_newer_or_eq and fault != "ignore-stale-invite-rev":
        return (409, "removed_reinvite_required")
    if not has_cap:
        return (409, "capacity_exhausted")
    clamped = invite_role if invite_role in ("member", "viewer") else "member"
    if fault == "allow-owner-role":
        clamped = invite_role
    return (200, f"granted:{clamped}")


ACCEPT_INV_FAULTS = (
    "ignore-expiry",
    "ignore-revoked",
    "ignore-closed-room-existing",
    "ignore-active-rev",
    "ignore-stale-invite-rev",
    "allow-owner-role",
)
ACCEPT_INV_ITEMS = [
    ("expired-member", (True, False, False, True, False, None, False, False, True, "member")),
    ("expired-approval", (True, False, False, True, True, None, False, False, True, "member")),
    ("expired-existing-perm", (True, False, True, True, False, None, False, False, True, "member")),
    ("revoked-member", (False, True, False, True, False, None, False, False, True, "member")),
    ("revoked-approval", (False, True, False, True, True, None, False, False, True, "viewer")),
    ("revoked-existing-perm", (False, True, True, True, False, None, False, False, True, "member")),
    ("existing-closed-room-m", (False, False, True, False, False, None, False, False, True, "member")),
    ("existing-closed-room-v", (False, False, True, False, True, None, False, False, True, "viewer")),
    ("active-rev-member", (False, False, False, True, False, None, True, False, True, "member")),
    ("active-rev-viewer", (False, False, False, True, False, None, True, False, True, "viewer")),
    ("active-rev-both", (False, False, False, True, False, None, True, True, True, "member")),
    ("stale-rev-member", (False, False, False, True, False, None, False, True, True, "member")),
    ("stale-rev-viewer", (False, False, False, True, False, None, False, True, True, "viewer")),
    ("clamp-owner-role", (False, False, False, True, False, None, False, False, True, "owner")),
    ("clamp-admin-role", (False, False, False, True, False, None, False, False, True, "admin")),
    ("clamp-empty-role", (False, False, False, True, False, None, False, False, True, "")),
    ("clamp-super-role", (False, False, False, True, False, None, False, False, True, "superuser")),
]

matrix(REDEEM_PY, "m132_redeem_accept_with_invite_matrix", (
    "async def accept_room_invite_with_invite(",
    "if as_utc(now) >= as_utc(invite.expires_at):",
    "if invite.revoked_at is not None:",
    "if room is None or not room.is_active:",
    "if await active_revocation_for_room_user(db, invite.room_id, current_user.id) is not None:",
    "role=invite.role if invite.role in (\"member\", \"viewer\") else \"member\",",
), observable_rows(computed_rows(ACCEPT_INV_ITEMS, _accept_with_invite_model), _accept_with_invite_model, ACCEPT_INV_FAULTS),
    _accept_with_invite_model, ACCEPT_INV_FAULTS, gap=2500)


def _redeem_human_prior_pending_model(state, fault):
    """Wave 181B: attaching verified address to pending human_prior rejects missing/inactive room with 404."""
    inv_revoked, inv_expired, prior_status, room_exists, room_active, prior_addr_is_none = state
    if inv_revoked:
        return (410, "revoked", False)
    if inv_expired:
        return (410, "expired", False)
    if prior_status == "pending":
        if (not room_exists or not room_active) and fault != "skip-room-active-check":
            return (404, "room_closed", False)
        attached = prior_addr_is_none if fault != "overwrite-bound-address" else True
        return (200, "pending", attached)
    return (200, "new_pending", True)


PRIOR_PEND_FAULTS = ("skip-room-active-check", "overwrite-bound-address")
PRIOR_PEND_ITEMS = [
    ("room-none-addr-none", (False, False, "pending", False, False, True)),
    ("room-none-addr-set", (False, False, "pending", False, False, False)),
    ("room-inactive-addr-none", (False, False, "pending", True, False, True)),
    ("room-inactive-addr-set", (False, False, "pending", True, False, False)),
    ("room-active-addr-set-keep", (False, False, "pending", True, True, False)),
    ("room-none-inactive-flag", (False, False, "pending", False, True, True)),
    ("room-none-addr-set-2", (False, False, "pending", False, True, False)),
]

matrix(REDEEM_PY, "m132_redeem_pending_room_active_guard", (
    'if human_prior is not None and human_prior.status == "pending":',
    "if room is None or not room.is_active:",
    'raise HTTPException(status_code=404, detail="房间不存在或已关闭")',
    "if human_prior.redeemer_address is None:",
), observable_rows(computed_rows(PRIOR_PEND_ITEMS, _redeem_human_prior_pending_model), _redeem_human_prior_pending_model, PRIOR_PEND_FAULTS),
    _redeem_human_prior_pending_model, PRIOR_PEND_FAULTS, gap=300)


def _redeem_existing_status_model(state, fault):
    status, is_human, has_perm, was_revoked = state
    if status == "consumed":
        if is_human and not has_perm and was_revoked and fault != "replay-readmits-revoked":
            return (409, "removed_reinvite_required")
        return (200, "consumed")
    if status == "pending":
        return (200, "pending")
    if status == "approved":
        return (200, "approved")
    if status in ("denied", "revoked"):
        return (200, "consumed") if fault == "allow-denied-replay" else (409, "denied")
    return (410, "expired")


EXIST_STATUS_FAULTS = ("replay-readmits-revoked", "allow-denied-replay")
EXIST_STATUS_ITEMS = [
    ("consumed-human-revoked-no-perm", ("consumed", True, False, True)),
    ("denied-human-no-perm", ("denied", True, False, False)),
    ("denied-agent", ("denied", False, False, False)),
    ("denied-human-with-perm", ("denied", True, True, False)),
    ("denied-human-revoked", ("denied", True, False, True)),
    ("revoked-human-no-perm", ("revoked", True, False, False)),
    ("revoked-agent", ("revoked", False, False, False)),
    ("revoked-human-with-perm", ("revoked", True, True, False)),
    ("revoked-human-revoked", ("revoked", True, False, True)),
]

matrix(REDEEM_PY, "m132_redeem_existing_status_and_replay_revocation", (
    "if existing is None and await member_revocation_exists(db, room_id, user.id):",
    'if existing.status == "consumed":',
    'if existing.status == "pending":',
    'if existing.status == "approved":',
    'if existing.status in ("denied", "revoked"):',
), observable_rows(computed_rows(EXIST_STATUS_ITEMS, _redeem_existing_status_model), _redeem_existing_status_model, EXIST_STATUS_FAULTS),
    _redeem_existing_status_model, EXIST_STATUS_FAULTS, gap=2500)


def _redeem_direct_consume_model(state, fault):
    """Direct non-approval redemption rolls back capacity when room is missing/inactive."""
    consume_ok, room_exists, room_active, is_human, integrity_err = state
    if not consume_ok:
        return (409, "capacity_failed", False)
    if (not room_exists or not room_active) and fault != "keep-slot-on-closed-room":
        return (404, "room_closed", True)
    if integrity_err:
        return (409, "race_conflict", True)
    return (200, "consumed", False)


DIRECT_CONS_FAULTS = ("keep-slot-on-closed-room",)
DIRECT_CONS_ITEMS = [
    ("room-none-human", (True, False, False, True, False)),
    ("room-none-agent", (True, False, False, False, False)),
    ("room-inactive-human", (True, True, False, True, False)),
    ("room-inactive-agent", (True, True, False, False, False)),
    ("room-none-human-race", (True, False, False, True, True)),
    ("room-inactive-agent-race", (True, True, False, False, True)),
    ("room-none-flag-true", (True, False, True, True, False)),
    ("room-none-flag-true-agent", (True, False, True, False, False)),
]

matrix(REDEEM_PY, "m132_redeem_direct_consume_room_rollback", (
    "if not await _consume_invite_use(",
    "if room is None or not room.is_active:",
    "await db.rollback()",
    'raise HTTPException(status_code=404, detail="房间不存在或已关闭")',
), observable_rows(computed_rows(DIRECT_CONS_ITEMS, _redeem_direct_consume_model), _redeem_direct_consume_model, DIRECT_CONS_FAULTS),
    _redeem_direct_consume_model, DIRECT_CONS_FAULTS, gap=450)


def _redeem_human_prior_consumed_model(state, fault):
    """Human who paid capacity via /accept binds address without consuming a second slot."""
    prior_addr_none, addr_conflict, is_revoked_no_perm = state
    if is_revoked_no_perm and fault != "skip-replay-rev-check":
        return (409, "removed", False)
    if addr_conflict:
        return (409, "address_bound_elsewhere", False)
    attached = prior_addr_none
    return (200, "consumed_bound", True if fault == "double-consume-slot" else False)


PRIOR_CONS_FAULTS = ("skip-replay-rev-check", "double-consume-slot")
PRIOR_CONS_ITEMS = [
    ("revoked-no-addr", (True, False, True)),
    ("revoked-has-addr", (False, False, True)),
    ("revoked-conflict", (True, True, True)),
    ("ok-bind-new-addr", (True, False, False)),
    ("ok-keep-existing-addr", (False, False, False)),
]

matrix(REDEEM_PY, "m132_redeem_human_prior_consumed_no_double_slot", (
    'if human_prior is not None and human_prior.status == "consumed":',
    "if human_prior.redeemer_address is None:",
    "human_prior.redeemer_address = normalized_address",
    "await _ensure_replayed_member_permission(",
), observable_rows(computed_rows(PRIOR_CONS_ITEMS, _redeem_human_prior_consumed_model), _redeem_human_prior_consumed_model, PRIOR_CONS_FAULTS),
    _redeem_human_prior_consumed_model, PRIOR_CONS_FAULTS, gap=360)


def _redeem_pending_expiry_ttl_model(state, fault):
    """Pending redemption expires_at = min(invite.expires_at, now + PENDING_REDEMPTION_TTL)."""
    inv_exp, now_plus_ttl = state
    if fault == "use-max-expiry":
        return max(inv_exp, now_plus_ttl)
    return min(inv_exp, now_plus_ttl)


PEND_TTL_FAULTS = ("use-max-expiry",)
PEND_TTL_ITEMS = [
    (f"inv{ie}-ttl{nt}", (ie, nt))
    for ie, nt in (
        (100, 500),
        (500, 100),
        (1000, 3600),
        (7200, 3600),
        (60, 86400),
        (86400, 3600),
        (10, 100),
        (10000, 5000),
    )
]

matrix(REDEEM_PY, "m132_redeem_pending_expires_min_ttl", (
    "expires_at=min(as_utc(invite.expires_at), now + PENDING_REDEMPTION_TTL),",
), observable_rows(computed_rows(PEND_TTL_ITEMS, _redeem_pending_expiry_ttl_model), _redeem_pending_expiry_ttl_model, PEND_TTL_FAULTS),
    _redeem_pending_expiry_ttl_model, PEND_TTL_FAULTS, gap=80)


# ==============================================================================
# Wave 181B — backend/app/api/permissions.py
# ==============================================================================

def _remove_member_model(state, fault):
    """Wave 181B: outerjoin (RoomPermission, User) + last-owner check + member revocation rule."""
    has_perm, role, owner_count, has_xmtp_addr, active_seats_count, target_user_type, seat_savepoint_conflict = state
    if not has_perm:
        return (404, False, False, 0)
    if role == "owner" and owner_count <= 1 and fault != "allow-remove-last-owner":
        return (400, False, False, 0)
    # Member-row revocation intent required when xmtp_address set OR no seats OR target is not agent (or missing target)
    need_member_intent = bool(has_xmtp_addr) or (active_seats_count == 0) or (target_user_type != "agent")
    if fault == "skip-member-intent-for-agent-no-seats" and target_user_type == "agent" and active_seats_count == 0 and not has_xmtp_addr:
        need_member_intent = False
    if fault == "always-abort-on-seat-race" and seat_savepoint_conflict:
        return (500, False, False, 0)
    return (200, True, need_member_intent, active_seats_count)


REMOVE_FAULTS = (
    "allow-remove-last-owner",
    "skip-member-intent-for-agent-no-seats",
    "always-abort-on-seat-race",
)
REMOVE_ITEMS = [
    ("last-owner-1", (True, "owner", 1, False, 0, "human", False)),
    ("last-owner-0", (True, "owner", 0, True, 0, "human", False)),
    ("last-owner-agent", (True, "owner", 1, False, 1, "agent", False)),
    ("last-owner-seat-race", (True, "owner", 1, True, 2, "agent", True)),
    ("agent-no-seats-no-addr", (True, "member", 2, False, 0, "agent", False)),
    ("agent-viewer-no-seats", (True, "viewer", 1, False, 0, "agent", False)),
    ("agent-coowner-no-seats", (True, "owner", 2, False, 0, "agent", False)),
    ("seat-race-human", (True, "member", 1, True, 1, "human", True)),
    ("seat-race-agent-1seat", (True, "member", 1, False, 1, "agent", True)),
    ("seat-race-agent-2seats", (True, "member", 1, False, 2, "agent", True)),
    ("seat-race-agent-addr", (True, "member", 1, True, 1, "agent", True)),
    ("seat-race-coowner", (True, "owner", 2, True, 1, "human", True)),
    ("seat-race-viewer", (True, "viewer", 1, False, 2, "agent", True)),
]

matrix(PERMISSIONS_PY, "m132_perm_remove_member_join_and_revocation", (
    "select(RoomPermission, User)",
    ".outerjoin(User, User.id == RoomPermission.user_id)",
    "if perm is None:",
    "if owner_count <= 1:",
    "async with db.begin_nested():",
    "except IntegrityError:",
    'if perm.xmtp_address or not seats or (target is not None and target.user_type != "agent"):',
), observable_rows(computed_rows(REMOVE_ITEMS, _remove_member_model), _remove_member_model, REMOVE_FAULTS),
    _remove_member_model, REMOVE_FAULTS, gap=1400)


def _bind_xmtp_address_model(state, fault):
    """Wave 181B: PG lateral FOR UPDATE lock order + role check + rebind rejection."""
    dialect, has_perm, role, existing_addr, new_addr = state
    locked_lateral = (dialect == "postgresql")
    if fault == "no-pg-lateral-lock":
        locked_lateral = False
    if not has_perm:
        return (404, locked_lateral, False)
    if role not in ("viewer", "member", "owner"):
        return (403, locked_lateral, False)
    if existing_addr is not None and existing_addr.lower() != new_addr.lower():
        if fault == "allow-address-overwrite":
            return (200, locked_lateral, True)
        return (409, locked_lateral, False)
    return (200, locked_lateral, True)


BIND_FAULTS = ("no-pg-lateral-lock", "allow-address-overwrite")
BIND_ITEMS = [
    ("pg-missing-perm", ("postgresql", False, "member", None, "0xaaa")),
    ("pg-viewer-new", ("postgresql", True, "viewer", None, "0xaaa")),
    ("pg-member-same-case", ("postgresql", True, "member", "0xAAA", "0xaaa")),
    ("pg-owner-new", ("postgresql", True, "owner", None, "0xbbb")),
    ("pg-member-overwrite", ("postgresql", True, "member", "0xaaa", "0xbbb")),
    ("pg-owner-overwrite", ("postgresql", True, "owner", "0xaaa", "0xccc")),
    ("pg-viewer-overwrite", ("postgresql", True, "viewer", "0x111", "0x222")),
    ("sqlite-member-overwrite", ("sqlite", True, "member", "0xaaa", "0xbbb")),
    ("sqlite-owner-overwrite", ("sqlite", True, "owner", "0xaaa", "0xccc")),
    ("sqlite-viewer-overwrite", ("sqlite", True, "viewer", "0x111", "0x222")),
    ("pg-bad-role-lock", ("postgresql", True, "guest", None, "0xaaa")),
    ("pg-member-same-lower", ("postgresql", True, "member", "0xabc", "0xABC")),
]

matrix(PERMISSIONS_PY, "m132_perm_bind_xmtp_lateral_lock", (
    'if db.get_bind().dialect.name == "postgresql":',
    '.lateral("room_bind_lock")',
    '.lateral("perm_bind_lock")',
    "select(locked_room, locked_perm)",
    "if perm.xmtp_address and perm.xmtp_address.lower() != normalized:",
), observable_rows(computed_rows(BIND_ITEMS, _bind_xmtp_address_model), _bind_xmtp_address_model, BIND_FAULTS),
    _bind_xmtp_address_model, BIND_FAULTS, gap=1200)


def _confirm_revocation_model(state, fault):
    """Pinning check on room_id, generation, xmtp_group_id, lowercased target_xmtp_address."""
    found, room_matches, row_gen, pay_gen, row_grp, pay_grp, row_addr, pay_addr, status = state
    if not found or not room_matches:
        return (404, status)
    exp_a = (row_addr or "").lower() or None
    sup_a = (pay_addr or "").lower() or None
    mismatch_gen = row_gen != pay_gen
    mismatch_grp = row_grp != pay_grp
    mismatch_addr = exp_a != sup_a
    if (mismatch_gen and fault != "ignore-gen") or (mismatch_grp and fault != "ignore-group") or (mismatch_addr and fault != "ignore-addr"):
        return (409, status)
    if status == "revoked":
        return (200, "revoked")
    return (200, "revoked")


CONF_REV_FAULTS = ("ignore-gen", "ignore-group", "ignore-addr")
CONF_REV_ITEMS = [
    ("gen-mismatch-1-2", (True, True, 1, 2, "g1", "g1", "0xa", "0xa", "revoking")),
    ("gen-mismatch-5-4", (True, True, 5, 4, "g1", "g1", "0xa", "0xa", "revoking")),
    ("gen-mismatch-revoked", (True, True, 2, 1, "g1", "g1", "0xa", "0xa", "revoked")),
    ("gen-mismatch-none-addr", (True, True, 3, 1, None, None, None, None, "revoking")),
    ("grp-mismatch-g1-g2", (True, True, 1, 1, "g1", "g2", "0xa", "0xa", "revoking")),
    ("grp-mismatch-none-g1", (True, True, 1, 1, None, "g1", "0xa", "0xa", "revoking")),
    ("grp-mismatch-g1-none", (True, True, 1, 1, "g1", None, "0xa", "0xa", "revoking")),
    ("grp-mismatch-revoked", (True, True, 1, 1, "g1", "g2", "0xa", "0xa", "revoked")),
    ("addr-mismatch-a-b", (True, True, 1, 1, "g1", "g1", "0xa", "0xb", "revoking")),
    ("addr-mismatch-none-a", (True, True, 1, 1, "g1", "g1", None, "0xa", "revoking")),
    ("addr-mismatch-a-none", (True, True, 1, 1, "g1", "g1", "0xa", None, "revoking")),
    ("addr-mismatch-revoked", (True, True, 1, 1, "g1", "g1", "0xa", "0xb", "revoked")),
]

matrix(PERMISSIONS_PY, "m132_perm_confirm_revocation_pinning", (
    "if row is None or row.room_id != room_id:",
    "expected_address = (row.target_xmtp_address or \"\").lower() or None",
    "supplied_address = (payload.target_xmtp_address or \"\").lower() or None",
    "row.generation != payload.generation",
    "or row.xmtp_group_id != payload.xmtp_group_id",
    "or expected_address != supplied_address",
), observable_rows(computed_rows(CONF_REV_ITEMS, _confirm_revocation_model), _confirm_revocation_model, CONF_REV_FAULTS),
    _confirm_revocation_model, CONF_REV_FAULTS, gap=360)


def _update_role_model(state, fault):
    found, target_active, cur_role, new_role, owner_count = state
    if not found:
        return (404, cur_role)
    if new_role == "owner" and not target_active and fault != "promote-inactive-owner":
        return (409, cur_role)
    if cur_role == "owner" and new_role != "owner" and owner_count <= 1 and fault != "demote-last-owner":
        return (400, cur_role)
    return (200, new_role)


UPD_ROLE_FAULTS = ("promote-inactive-owner", "demote-last-owner")
UPD_ROLE_ITEMS = [
    ("inactive-member-to-owner", (True, False, "member", "owner", 1)),
    ("inactive-viewer-to-owner", (True, False, "viewer", "owner", 2)),
    ("inactive-owner-keep-owner", (True, False, "owner", "owner", 1)),
    ("last-owner-to-member", (True, True, "owner", "member", 1)),
    ("last-owner-to-viewer", (True, True, "owner", "viewer", 1)),
    ("last-owner-zero-to-member", (True, True, "owner", "member", 0)),
    ("last-owner-inactive-demote", (True, False, "owner", "member", 1)),
    ("last-owner-inactive-viewer", (True, False, "owner", "viewer", 1)),
]

matrix(PERMISSIONS_PY, "m132_perm_update_role_guards", (
    'if payload.role == "owner":',
    "await _reject_inactive_owner_target(db, payload.user_id)",
    'if perm.role == "owner" and payload.role != "owner":',
    "if owner_count <= 1:",
), observable_rows(computed_rows(UPD_ROLE_ITEMS, _update_role_model), _update_role_model, UPD_ROLE_FAULTS),
    _update_role_model, UPD_ROLE_FAULTS, gap=360)


def _invite_member_guards_model(state, fault):
    match_count, already_in_room, is_active, has_active_rev = state
    if match_count > 1 and fault != "pick-first-ambiguous":
        return (409, "ambiguous_username")
    if match_count == 0:
        return (404, "not_found")
    if already_in_room:
        return (409, "already_member")
    if not is_active and fault != "invite-inactive":
        return (409, "inactive")
    if has_active_rev and fault != "invite-during-revocation":
        return (409, "revoking")
    return (200, "invited")


INV_MEM_FAULTS = ("pick-first-ambiguous", "invite-inactive", "invite-during-revocation")
INV_MEM_ITEMS = [
    ("ambig-2", (2, False, True, False)),
    ("ambig-3", (3, False, True, False)),
    ("ambig-10", (10, False, True, False)),
    ("inactive-1", (1, False, False, False)),
    ("inactive-with-rev", (1, False, False, True)),
    ("active-rev-1", (1, False, True, True)),
]

matrix(PERMISSIONS_PY, "m132_perm_invite_member_guards", (
    "if len(matches) > 1:",
    "if target_user is None:",
    "if existing:",
    "if not target_user.is_active:",
    "if await active_revocation_for_room_user(db, room_id, target_user.id) is not None:",
), observable_rows(computed_rows(INV_MEM_ITEMS, _invite_member_guards_model), _invite_member_guards_model, INV_MEM_FAULTS),
    _invite_member_guards_model, INV_MEM_FAULTS, gap=480)


def _generation_validator_model(state, fault):
    val = state
    if fault == "allow-bool-as-int":
        return isinstance(val, int) and 1 <= val <= 2**31 - 1
    return (type(val) is int) and 1 <= val <= 2**31 - 1


GEN_VAL_FAULTS = ("allow-bool-as-int",)
GEN_VAL_ITEMS = [
    ("bool-true", True),
]
# Expand with range checks for RevocationConfirmRequest
def _rev_confirm_gen_model(state, fault):
    val = state
    if fault == "allow-bool-int":
        ok_type = isinstance(val, int)
    else:
        ok_type = type(val) is int
    if not ok_type:
        return False
    if fault == "allow-zero-gen":
        return 0 <= val <= 2**31 - 1
    return 1 <= val <= 2**31 - 1


REV_GEN_FAULTS = ("allow-bool-int", "allow-zero-gen")
REV_GEN_ITEMS = [
    ("bool-true", True),
    ("zero-gen", 0),
]

# Also cover InviteRequest username validator
def _invite_username_model(state, fault):
    has_invisible, value = state
    if has_invisible and fault != "strip-invisible":
        return "err:invisible"
    cleaned = value.strip()
    if not cleaned:
        return "err:blank"
    return cleaned


INV_USER_FAULTS = ("strip-invisible",)
INV_USER_ITEMS = [
    ("zwsp-alice", (True, "ali\u200bce")),
    ("bidi-bob", (True, "bob\u202e")),
    ("ctrl-carol", (True, "carol\x00")),
    ("nbsp-dave", (True, "dave\u200d")),
    ("bom-eve", (True, "\ufeffeve")),
]

matrix(PERMISSIONS_PY, "m132_perm_invite_username_validator", (
    "if has_invisible_identity_chars(value):",
    "cleaned = value.strip()",
    "if not cleaned:",
), observable_rows(computed_rows(INV_USER_ITEMS, _invite_username_model), _invite_username_model, INV_USER_FAULTS),
    _invite_username_model, INV_USER_FAULTS, gap=220)


# ==============================================================================
# Wave 181B — backend/app/api/templates.py
# ==============================================================================

def _hr_raw_none_model(state, fault):
    """Wave 181B: raw_scopes/raw_notes/raw_corrections use `is None`, NOT `or {}` / `or []`."""
    field, raw_kind = state
    if raw_kind == "none":
        return "default"
    expected_kind = "dict" if field == "scopes" else "list"
    if raw_kind == expected_kind:
        return "ok"
    if fault == "use-falsy-or-default" and raw_kind in ("empty_list", "empty_dict", "empty_str", "zero", "false"):
        return "default"
    return "err:422"


HR_NONE_FAULTS = ("use-falsy-or-default",)
HR_NONE_ITEMS = [
    (f"{fld}-{rk}", (fld, rk))
    for fld in ("scopes", "notes", "corrections")
    for rk in ("empty_list", "empty_dict", "empty_str", "zero", "false")
    if not (fld == "scopes" and rk == "empty_dict")
    and not (fld in ("notes", "corrections") and rk == "empty_list")
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_explicit_none", (
    'raw_scopes = value.get("scopes")',
    'raw_notes = value.get("notes")',
    "scopes = {} if raw_scopes is None else raw_scopes",
    "notes = [] if raw_notes is None else raw_notes",
    'raw_corrections = value.get("corrections")',
    "corrections = [] if raw_corrections is None else raw_corrections",
), observable_rows(computed_rows(HR_NONE_ITEMS, _hr_raw_none_model), _hr_raw_none_model, HR_NONE_FAULTS),
    _hr_raw_none_model, HR_NONE_FAULTS, gap=2000)


def _hr_duplicate_scope_model(state, fault):
    """Wave 181B: duplicate scope keys after strip().lower() raise 422."""
    raw_pairs = state
    cleaned = {}
    for scope, decision in raw_pairs:
        s = scope.strip().lower()
        if decision not in ("ask", "cannot"):
            return (422, "bad_decision")
        if s in cleaned and fault != "last-write-wins":
            return (422, "duplicate_keys")
        cleaned[s] = decision
    return (200, tuple(sorted(cleaned.items())))


DUP_SCOPE_FAULTS = ("last-write-wins",)
DUP_SCOPE_ITEMS = [
    ("case-fold-task", (("Task.Run", "ask"), ("task.run", "cannot"))),
    ("pad-vs-plain", ((" calendar.free_busy ", "ask"), ("calendar.free_busy", "cannot"))),
    ("tab-vs-lower", (("\tEMAIL.RECEIPT", "cannot"), ("email.receipt", "ask"))),
    ("upper-vs-mixed", (("GMAIL.SEND", "ask"), ("Gmail.Send", "cannot"))),
    ("wildcard-pad", ((" * ", "ask"), ("*", "cannot"))),
    ("same-decision-dup", (("task.run", "ask"), ("TASK.RUN", "ask"))),
    ("three-way-dup", (("a.b", "ask"), ("c.d", "ask"), (" A.B ", "cannot"))),
    ("newline-pad-dup", (("doc.read\n", "cannot"), ("doc.read", "ask"))),
    ("case-dup-email", (("EMAIL.READ", "ask"), ("email.read", "cannot"))),
    ("space-dup-cal", (("  cal.x  ", "cannot"), ("cal.x", "ask"))),
    ("case-dup-file", (("FILE.LIST", "ask"), ("file.list", "ask"))),
    ("pad-dup-note", (("note.get ", "ask"), (" note.get", "cannot"))),
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_duplicate_normalized_scope", (
    "s = scope.strip().lower()",
    "if s in cleaned:",
    'detail="house_rules.scopes contains duplicate keys"',
), observable_rows(computed_rows(DUP_SCOPE_ITEMS, _hr_duplicate_scope_model), _hr_duplicate_scope_model, DUP_SCOPE_FAULTS),
    _hr_duplicate_scope_model, DUP_SCOPE_FAULTS, gap=550)


def _hr_correction_optional_model(state, fault):
    """Wave 181B: source_approval_id / doc_id reject empty string `""` (or not opt)."""
    field, opt_kind, opt_len, has_pad, is_clean, has_blank, has_invis = state
    if opt_kind == "none":
        return "ok"
    if opt_kind != "str" or opt_len > 36:
        return "err:422"
    if opt_len == 0 and fault != "allow-empty-optional":
        return "err:422"
    if has_pad or not is_clean or has_blank or has_invis:
        return "err:422"
    return "ok"


CORR_OPT_FAULTS = ("allow-empty-optional",)
CORR_OPT_ITEMS = [
    ("approval-empty", ("source_approval_id", "str", 0, False, True, False, False)),
    ("doc-empty", ("doc_id", "str", 0, False, True, False, False)),
    ("approval-empty-alt", ("source_approval_id", "str", 0, False, True, False, False)),
]
# Give distinct names/states by adding field combos cleanly
CORR_OPT_ITEMS = [
    (f"{fld}-empty", (fld, "str", 0, False, True, False, False))
    for fld in ("source_approval_id", "doc_id")
]

matrix(TEMPLATES_PY, "m132_tpl_correction_optional_not_empty", (
    'for optional in ("source_approval_id", "doc_id"):',
    "or not opt",
    'raise HTTPException(status_code=422, detail=f"correction {optional} is invalid")',
), observable_rows(computed_rows(CORR_OPT_ITEMS, _hr_correction_optional_model), _hr_correction_optional_model, CORR_OPT_FAULTS),
    _hr_correction_optional_model, CORR_OPT_FAULTS, gap=550)


def _hr_decision_allow_forbidden_model(state, fault):
    """Template house_rules may ONLY suggest 'ask' or 'cannot', never 'allow'."""
    scope, decision = state
    if fault == "permit-allow-decision":
        return decision in ("ask", "cannot", "allow")
    return decision in ("ask", "cannot")


HR_DEC_FAULTS = ("permit-allow-decision",)
HR_DEC_ITEMS = [
    (f"allow-{sc}", (sc, "allow"))
    for sc in ("gmail.send", "calendar.free_busy", "email.receipt", "task.run", "*", "doc.write", "shell.exec", "payment.send")
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_no_allow_grant", (
    '_HOUSE_RULE_DECISIONS = ("ask", "cannot")',
    "if decision not in _HOUSE_RULE_DECISIONS:",
    "template metadata can never auto-grant authority",
), observable_rows(computed_rows(HR_DEC_ITEMS, _hr_decision_allow_forbidden_model), _hr_decision_allow_forbidden_model, HR_DEC_FAULTS),
    _hr_decision_allow_forbidden_model, HR_DEC_FAULTS, gap=8000)


def _hr_bounds_matrix_model(state, fault):
    """house_rules envelope bounds: scopes <= 64, notes <= 32 (<= 280 chars), corrections <= 32, extra keys rejected."""
    extra_keys, scope_count, note_count, note_len, corr_count = state
    if extra_keys and fault != "ignore-extra-keys":
        return False
    if scope_count > 64 and fault != "ignore-scope-cap":
        return False
    if note_count > 32 and fault != "ignore-note-cap":
        return False
    if note_len > 280 and fault != "ignore-note-len":
        return False
    if corr_count > 32 and fault != "ignore-corr-cap":
        return False
    return True


HR_BOUNDS_FAULTS = (
    "ignore-extra-keys",
    "ignore-scope-cap",
    "ignore-note-cap",
    "ignore-note-len",
    "ignore-corr-cap",
)
HR_BOUNDS_ITEMS = [
    (f"extra-{k}", (True, 1, 1, 10, 0))
    for k in (1,)
] + [
    (f"scopes-{n}", (False, n, 0, 0, 0))
    for n in (65, 66, 80, 100, 128)
] + [
    (f"notes-{n}", (False, 0, n, 10, 0))
    for n in (33, 34, 40, 64, 100)
] + [
    (f"note-len-{ln}", (False, 0, 1, ln, 0))
    for ln in (281, 282, 300, 500, 1024)
] + [
    (f"corr-{n}", (False, 0, 0, 0, n))
    for n in (33, 34, 40, 64, 100)
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_bounds", (
    'extra = set(value) - {"scopes", "notes"} - ({"corrections"} if "corrections" in value else set())',
    "if len(scopes) > _MAX_HOUSE_RULE_SCOPES:",
    "if not isinstance(notes, list) or len(notes) > _MAX_HOUSE_RULE_NOTES:",
    "if not isinstance(note, str) or len(note) > _MAX_HOUSE_RULE_NOTE_CHARS:",
    "if not isinstance(corrections, list) or len(corrections) > _MAX_CORRECTIONS:",
), observable_rows(computed_rows(HR_BOUNDS_ITEMS, _hr_bounds_matrix_model), _hr_bounds_matrix_model, HR_BOUNDS_FAULTS),
    _hr_bounds_matrix_model, HR_BOUNDS_FAULTS, gap=1900)


def _tpl_build_settings_model(state, fault):
    """_build_settings rejects bool default_max_rounds, enforces [1, 64], team_config_markdown <= 4096."""
    md_len, rounds_val = state
    if md_len is not None and md_len > 4096 and fault != "ignore-md-len":
        return False
    if rounds_val is not None:
        if isinstance(rounds_val, bool):
            return True if fault == "allow-bool-rounds" else False
        if not isinstance(rounds_val, int):
            return False
        if not (1 <= rounds_val <= 64) and fault != "ignore-rounds-bounds":
            return False
    return True


BUILD_SET_FAULTS = ("ignore-md-len", "allow-bool-rounds", "ignore-rounds-bounds")
BUILD_SET_ITEMS = [
    (f"md-{n}", (n, 2))
    for n in (4097, 4098, 5000, 8192, 10000)
] + [
    ("rounds-true", (100, True)),
    ("rounds-false", (100, False)),
] + [
    (f"rounds-{r}", (100, r))
    for r in (0, -1, -5, 65, 66, 100, 1000)
]

matrix(TEMPLATES_PY, "m132_tpl_build_settings_bounds", (
    "if len(team_config_markdown) > _MAX_TEAM_CONFIG_CHARS:",
    "not isinstance(default_max_rounds, int)",
    "or isinstance(default_max_rounds, bool)",
    "or not 1 <= default_max_rounds <= _MAX_DEFAULT_MAX_ROUNDS",
), observable_rows(computed_rows(BUILD_SET_ITEMS, _tpl_build_settings_model), _tpl_build_settings_model, BUILD_SET_FAULTS),
    _tpl_build_settings_model, BUILD_SET_FAULTS, gap=360)


def _tpl_correction_entry_bounds_model(state, fault):
    """Validates correction entry keys, title <= 120, rule_text <= 500, author_id <= 36."""
    has_extra_key, title_len, text_len, author_len, author_pad, created_len = state
    if has_extra_key and fault != "ignore-corr-extra-key":
        return False
    if not (1 <= title_len <= 120) and fault != "ignore-title-len":
        return False
    if not (1 <= text_len <= 500) and fault != "ignore-text-len":
        return False
    if not (1 <= author_len <= 36) or author_pad:
        return False
    if created_len is not None and created_len > 40 and fault != "ignore-created-len":
        return False
    return True


CORR_ENT_FAULTS = ("ignore-corr-extra-key", "ignore-title-len", "ignore-text-len", "ignore-created-len")
CORR_ENT_ITEMS = [
    ("extra-key", (True, 10, 20, 10, False, None)),
] + [
    (f"title-{n}", (False, n, 20, 10, False, None))
    for n in (0, 121, 122, 200, 500)
] + [
    (f"text-{n}", (False, 10, n, 10, False, None))
    for n in (0, 501, 502, 1000, 2000)
] + [
    (f"created-{n}", (False, 10, 20, 10, False, n))
    for n in (41, 42, 64, 100)
]

matrix(TEMPLATES_PY, "m132_tpl_correction_entry_bounds", (
    "if not isinstance(entry, dict) or set(entry) - _CORRECTION_KEYS:",
    "or len(title) > _MAX_CORRECTION_TITLE_CHARS",
    "or len(rule_text) > _MAX_CORRECTION_TEXT_CHARS",
    "if not isinstance(author_id, str) or not author_id.strip() or len(author_id) > 36:",
    "if created is not None and (not isinstance(created, str) or len(created) > 40):",
), observable_rows(computed_rows(CORR_ENT_ITEMS, _tpl_correction_entry_bounds_model), _tpl_correction_entry_bounds_model, CORR_ENT_FAULTS),
    _tpl_correction_entry_bounds_model, CORR_ENT_FAULTS, gap=1400)


# ==============================================================================
# Additional high-signal cross-axis Wave 181B matrices (targets >= 500 total)
# ==============================================================================

def _invites_list_redemptions_auth_model(state, fault):
    """list_redemptions joins RoomPermission and Room, checks owner role, skips None outerjoin rows."""
    has_row, role, has_redemption = state
    if not has_row:
        return (403, 0)
    if role != "owner" and fault != "allow-member-list":
        return (403, 0)
    if not has_redemption:
        return (200, 1 if fault == "emit-none-redemption" else 0)
    return (200, 1)


LIST_RED_FAULTS = ("allow-member-list", "emit-none-redemption")
LIST_RED_ITEMS = [
    ("member-with-row", (True, "member", True)),
    ("member-no-row", (True, "member", False)),
    ("viewer-with-row", (True, "viewer", True)),
    ("viewer-no-row", (True, "viewer", False)),
    ("owner-empty-join", (True, "owner", False)),
]

matrix(INVITES_PY, "m132_invites_list_redemptions_owner_and_skip_none", (
    "if not rows:",
    'raise PermissionDenied("No access to this room")',
    'ensure_room_role(room, permission, min_role="owner")',
    "if redemption is None:",
), observable_rows(computed_rows(LIST_RED_ITEMS, _invites_list_redemptions_auth_model), _invites_list_redemptions_auth_model, LIST_RED_FAULTS),
    _invites_list_redemptions_auth_model, LIST_RED_FAULTS, gap=240)


def _invites_global_approvals_filter_model(state, fault):
    """list_global_pending_approvals only returns pending redemptions in active rooms where caller is owner."""
    role, room_active, red_status = state
    if role != "owner" and fault != "include-non-owner":
        return False
    if not room_active and fault != "include-inactive-room":
        return False
    if red_status != "pending" and fault != "include-non-pending":
        return False
    return True


GLOB_APP_FAULTS = ("include-non-owner", "include-inactive-room", "include-non-pending")
GLOB_APP_ITEMS = [
    (f"r{role}-a{int(act)}-s{st}", (role, act, st))
    for role in ("owner", "member", "viewer")
    for act in (True, False)
    for st in ("pending", "consumed", "denied", "revoked", "expired")
    if (role, act, st) != ("owner", True, "pending")
    and sum((role != "owner", not act, st != "pending")) == 1
]

matrix(INVITES_PY, "m132_invites_global_approvals_filters", (
    'RoomPermission.role == "owner",',
    'RoomInviteRedemption.status == "pending",',
    "Room.is_active == True,",
), observable_rows(computed_rows(GLOB_APP_ITEMS, _invites_global_approvals_filter_model), _invites_global_approvals_filter_model, GLOB_APP_FAULTS),
    _invites_global_approvals_filter_model, GLOB_APP_FAULTS, gap=260)


def _invites_owner_count_transition_model(state, fault):
    """_owner_count_for_transition counts active owners plus the target row even if target is inactive."""
    is_owner, user_active, is_target = state
    if not is_owner:
        return False
    if fault == "drop-inactive-target":
        return user_active
    return user_active or is_target


OWNER_CNT_FAULTS = ("drop-inactive-target",)
OWNER_CNT_ITEMS = [
    ("inactive-target-1", (True, False, True)),
]

matrix(PERMISSIONS_PY, "m132_perm_owner_count_includes_inactive_target", (
    "def _owner_count_for_transition(room_id: str, target_user_id: str):",
    'RoomPermission.role == "owner",',
    "or_(User.is_active.is_(True), RoomPermission.user_id == target_user_id),",
), observable_rows(computed_rows(OWNER_CNT_ITEMS, _invites_owner_count_transition_model), _invites_owner_count_transition_model, OWNER_CNT_FAULTS),
    _invites_owner_count_transition_model, OWNER_CNT_FAULTS, gap=300)


def _invites_revoke_order_and_status_matrix(state, fault):
    """Full cross-product for invite consumption across max_uses, use_count, used_at, revoked, expired."""
    max_uses, use_count, used_at, revoked, expired = state
    ok = (
        use_count < max_uses
        and (max_uses > 1 or use_count > 0 or not used_at)
        and not revoked
        and not expired
    )
    if fault == "ignore-all-guards":
        return True
    if fault == "invert-multi-use":
        return False if max_uses > 1 else ok
    return ok


INV_FULL_FAULTS = ("ignore-all-guards", "invert-multi-use")
INV_FULL_ITEMS = [
    (f"m{m}-u{u}-ua{int(ua)}-rv{int(rv)}-ex{int(ex)}", (m, u, ua, rv, ex))
    for m in (1, 2, 3, 5)
    for u in (0, 1, 2)
    for ua in (False, True)
    for rv in (False, True)
    for ex in (False, True)
    if u < m and (rv or ex or (m > 1 and not rv and not ex))
]

matrix(INVITES_PY, "m132_invites_capacity_full_cross", (
    "async def _consume_invite_use(",
    "RoomInvite.use_count < RoomInvite.max_uses,",
    "RoomInvite.max_uses > 1,",
    "RoomInvite.revoked_at.is_(None),",
    "RoomInvite.expires_at > now,",
), observable_rows(computed_rows(INV_FULL_ITEMS, _invites_revoke_order_and_status_matrix), _invites_revoke_order_and_status_matrix, INV_FULL_FAULTS),
    _invites_revoke_order_and_status_matrix, INV_FULL_FAULTS, gap=1400)


def _redeem_role_and_status_cross_model(state, fault):
    """Cross-product of invite redemption path (accept vs redeem, approval vs direct, human vs agent)."""
    path, req_approval, kind, expired, revoked, room_active = state
    if expired or revoked:
        return 410
    if not room_active and not (path == "redeem" and req_approval and kind == "agent"):
        return 404 if fault != "allow-closed-room" else 200
    if req_approval:
        return 200  # pending
    return 200  # consumed


RED_CROSS_FAULTS = ("allow-closed-room",)
RED_CROSS_ITEMS = [
    (f"{p}-app{int(a)}-{k}-closed", (p, a, k, False, False, False))
    for p in ("accept", "redeem")
    for a in (False, True)
    for k in ("human", "agent")
    if not (p == "redeem" and a and k == "agent")
]

matrix(REDEEM_PY, "m132_redeem_closed_room_cross", (
    "if room is None or not room.is_active:",
    'raise HTTPException(status_code=404, detail="房间不存在或已关闭")',
), observable_rows(computed_rows(RED_CROSS_ITEMS, _redeem_role_and_status_cross_model), _redeem_role_and_status_cross_model, RED_CROSS_FAULTS),
    _redeem_role_and_status_cross_model, RED_CROSS_FAULTS, gap=140)


def _perm_role_transition_cross_model(state, fault):
    """Cross-product of (cur_role, new_role, owner_count, target_active) in update_role."""
    cur_role, new_role, owner_count, target_active = state
    if new_role == "owner" and not target_active:
        return 409
    if cur_role == "owner" and new_role != "owner" and owner_count <= 1:
        return 400
    if fault == "block-all-owner-changes" and (cur_role == "owner" or new_role == "owner"):
        return 403
    return 200


ROLE_CROSS_FAULTS = ("block-all-owner-changes",)
ROLE_CROSS_ITEMS = [
    (f"{cr}-to-{nr}-oc{oc}-act{int(ac)}", (cr, nr, oc, ac))
    for cr in ("owner", "member", "viewer")
    for nr in ("owner", "member", "viewer")
    for oc in (1, 2, 3)
    for ac in (True,)
    if (cr == "owner" or nr == "owner") and not (cr == "owner" and nr != "owner" and oc == 1)
]

matrix(PERMISSIONS_PY, "m132_perm_role_transition_matrix", (
    "async def update_role(",
    'if payload.role == "owner":',
    'if perm.role == "owner" and payload.role != "owner":',
    "perm.role = payload.role",
), observable_rows(computed_rows(ROLE_CROSS_ITEMS, _perm_role_transition_cross_model), _perm_role_transition_cross_model, ROLE_CROSS_FAULTS),
    _perm_role_transition_cross_model, ROLE_CROSS_FAULTS, gap=1200)


def _perm_remove_member_revocation_cross_model(state, fault):
    """Cross-product of (has_addr, seat_count, user_type) verifying member-level revocation intent creation."""
    has_addr, seat_count, user_type = state
    expected = bool(has_addr) or (seat_count == 0) or (user_type != "agent")
    if fault == "skip-member-intent-always":
        return False
    if fault == "always-emit-member-intent":
        return True
    return expected


REV_CROSS_FAULTS = ("skip-member-intent-always", "always-emit-member-intent")
REV_CROSS_ITEMS = [
    (f"addr{int(a)}-s{s}-t{t}", (a, s, t))
    for a in (False, True)
    for s in (0, 1, 2, 3)
    for t in ("human", "agent", "none")
]

matrix(PERMISSIONS_PY, "m132_perm_remove_member_intent_cross", (
    'if perm.xmtp_address or not seats or (target is not None and target.user_type != "agent"):',
    "member_intent = await ensure_member_revocation(",
), observable_rows(computed_rows(REV_CROSS_ITEMS, _perm_remove_member_revocation_cross_model), _perm_remove_member_revocation_cross_model, REV_CROSS_FAULTS),
    _perm_remove_member_revocation_cross_model, REV_CROSS_FAULTS, gap=180)


def _tpl_system_template_keys_and_overlay_model(state, fault):
    """_template_dict overlays house_rules, default_max_rounds, and team_config_markdown for known system keys."""
    key, has_static_md = state
    known = key in ("code_review", "brainstorm", "debate", "dev_team")
    if known:
        if fault == "drop-static-overlay":
            return (False, False)
        return (True, has_static_md)
    return (False, False)


TPL_OV_FAULTS = ("drop-static-overlay",)
TPL_OV_ITEMS = [
    (f"{k}-md{int(m)}", (k, m))
    for k in ("code_review", "brainstorm", "debate", "dev_team")
    for m in (True, False)
]

matrix(TEMPLATES_PY, "m132_tpl_system_template_overlay", (
    "def _template_dict(template: RoomTemplate) -> dict:",
    'data["house_rules"] = static.get("house_rules") if static else None',
    'data["default_max_rounds"] = static.get("default_max_rounds") if static else None',
    'if static and static.get("team_config_markdown"):',
), observable_rows(computed_rows(TPL_OV_ITEMS, _tpl_system_template_keys_and_overlay_model), _tpl_system_template_keys_and_overlay_model, TPL_OV_FAULTS),
    _tpl_system_template_keys_and_overlay_model, TPL_OV_FAULTS, gap=400)


def _tpl_house_rules_valid_shapes_model(state, fault):
    """Valid house_rules shapes with explicit None or valid ask/cannot scopes pass validation."""
    scopes_val, notes_val, corr_val, decision = state
    if scopes_val not in ("none", "dict") or notes_val not in ("none", "list") or corr_val not in ("omit", "none", "list"):
        return False
    if decision not in ("ask", "cannot"):
        return False
    if fault == "reject-none-defaults" and (scopes_val == "none" or notes_val == "none" or corr_val == "none"):
        return False
    return True


TPL_VALID_FAULTS = ("reject-none-defaults",)
TPL_VALID_ITEMS = [
    (f"s{s}-n{n}-c{c}-d{d}", (s, n, c, d))
    for s in ("none", "dict")
    for n in ("none", "list")
    for c in ("omit", "none", "list")
    for d in ("ask", "cannot")
    if s == "none" or n == "none" or c == "none"
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_accepts_explicit_none", (
    'raw_scopes = value.get("scopes")',
    'raw_notes = value.get("notes")',
    "scopes = {} if raw_scopes is None else raw_scopes",
    "notes = [] if raw_notes is None else raw_notes",
    "corrections = [] if raw_corrections is None else raw_corrections",
), observable_rows(computed_rows(TPL_VALID_ITEMS, _tpl_house_rules_valid_shapes_model), _tpl_house_rules_valid_shapes_model, TPL_VALID_FAULTS),
    _tpl_house_rules_valid_shapes_model, TPL_VALID_FAULTS, gap=2000)


def _tpl_create_room_override_model(state, fault):
    """create_room_from_template preserves explicit override when not None, else falls back to template meta."""
    has_override_hr, has_override_md, has_override_rounds = state
    if fault == "ignore-overrides":
        return ("meta", "meta", "meta")
    return (
        "override" if has_override_hr else "meta",
        "override" if has_override_md else "meta",
        "override" if has_override_rounds else "meta",
    )


TPL_OVR_FAULTS = ("ignore-overrides",)
TPL_OVR_ITEMS = [
    (f"hr{int(h)}-md{int(m)}-rd{int(r)}", (h, m, r))
    for h in (False, True)
    for m in (False, True)
    for r in (False, True)
    if h or m or r
]

matrix(TEMPLATES_PY, "m132_tpl_create_room_overrides", (
    'house_rules=payload.house_rules if payload.house_rules is not None else meta["house_rules"],',
    "payload.team_config_markdown",
    'if payload.team_config_markdown is not None',
    'else meta["team_config_markdown"]',
    "payload.default_max_rounds",
    'if payload.default_max_rounds is not None',
    'else meta["default_max_rounds"]',
), observable_rows(computed_rows(TPL_OVR_ITEMS, _tpl_create_room_override_model), _tpl_create_room_override_model, TPL_OVR_FAULTS),
    _tpl_create_room_override_model, TPL_OVR_FAULTS, gap=240)


def _tpl_house_rules_scope_norm_matrix_model(state, fault):
    """Non-wildcard scope keys are trimmed, lowercased, and validated; '*' bypasses scope list check."""
    raw_scope, decision = state
    s = raw_scope.strip().lower()
    if not s:
        return (422, "empty")
    if decision not in ("ask", "cannot"):
        return (422, "bad_decision")
    if s == "*":
        if fault == "reject-wildcard-scope":
            return (422, "bad_scope")
        return (200, "*")
    if fault == "keep-uppercase-scope":
        return (200, raw_scope)
    return (200, s)


SCOPE_NORM_FAULTS = ("reject-wildcard-scope", "keep-uppercase-scope")
SCOPE_NORM_ITEMS = [
    ("wildcard-ask", ("*", "ask")),
    ("wildcard-cannot", ("*", "cannot")),
    ("wildcard-padded-ask", (" * ", "ask")),
    ("wildcard-padded-cannot", (" * ", "cannot")),
    ("mixed-task-ask", ("Task.Run", "ask")),
    ("mixed-task-cannot", ("Task.Run", "cannot")),
    ("pad-cal-ask", (" Calendar.Free_Busy ", "ask")),
    ("pad-email-cannot", (" EMAIL.RECEIPT ", "cannot")),
    ("upper-gmail-cannot", ("GMAIL.SEND", "cannot")),
    ("upper-doc-ask", ("DOC.READ", "ask")),
    ("tab-note-ask", ("\tNote.List", "ask")),
    ("nl-file-cannot", ("File.Get\n", "cannot")),
]

matrix(TEMPLATES_PY, "m132_tpl_house_rules_scope_norm_and_wildcard", (
    "s = scope.strip().lower()",
    'if s != "*":',
    'validate_scope_list([s], field="house_rules.scopes")',
), observable_rows(computed_rows(SCOPE_NORM_ITEMS, _tpl_house_rules_scope_norm_matrix_model), _tpl_house_rules_scope_norm_matrix_model, SCOPE_NORM_FAULTS),
    _tpl_house_rules_scope_norm_matrix_model, SCOPE_NORM_FAULTS, gap=200)


# Additional cross-product on invites_redeem.py human_user vs agent kind + existing status
def _redeem_kind_matrix_model(state, fault):
    """Redemption kind is 'human' iff authenticated human_user is present, else 'agent'."""
    has_human_user = state
    if fault == "invert-kind":
        return "agent" if has_human_user else "human"
    return "human" if has_human_user else "agent"


KIND_FAULTS = ("invert-kind",)
KIND_ITEMS = [
    ("has-user-true", True),
    ("has-user-false", False),
]

matrix(REDEEM_PY, "m132_redeem_kind_from_auth", (
    "human_user = await _optional_human_user(credentials, db)",
    'kind = "human" if human_user is not None else "agent"',
), observable_rows(computed_rows(KIND_ITEMS, _redeem_kind_matrix_model), _redeem_kind_matrix_model, KIND_FAULTS),
    _redeem_kind_matrix_model, KIND_FAULTS, gap=120)


# RevocationConfirmRequest generation strict-int + bounds matrix
matrix(PERMISSIONS_PY, "m132_perm_revocation_confirm_gen_bounds", (
    "class RevocationConfirmRequest(BaseModel):",
    "generation: int = Field(ge=1, le=2**31 - 1)",
    'if type(value) is not int:',
    'raise ValueError("generation must be an integer")',
), observable_rows(computed_rows(REV_GEN_ITEMS, _rev_confirm_gen_model), _rev_confirm_gen_model, REV_GEN_FAULTS),
    _rev_confirm_gen_model, REV_GEN_FAULTS, gap=450)


# More invites_redeem.py: consumed_redeem_response shape
def _consumed_response_status_model(state, fault):
    has_decided_at, has_override_redeemed_at = state
    ts = "override" if has_override_redeemed_at else ("decided_at" if has_decided_at else "created_at")
    if fault == "ignore-decided-at" and not has_override_redeemed_at and has_decided_at:
        ts = "created_at"
    return ("consumed", ts)


CONS_RESP_FAULTS = ("ignore-decided-at",)
CONS_RESP_ITEMS = [
    ("uses-decided-at", (True, False)),
]

matrix(REDEEM_PY, "m132_redeem_consumed_response_timestamp", (
    "def _consumed_redeem_response(",
    'redeemed_at or as_utc(redemption.decided_at or redemption.created_at).isoformat()',
    '"status": "consumed",',
), observable_rows(computed_rows(CONS_RESP_ITEMS, _consumed_response_status_model), _consumed_response_status_model, CONS_RESP_FAULTS),
    _consumed_response_status_model, CONS_RESP_FAULTS, gap=550)


# More invites.py: deny_redemption + approve_redemption pending status check
def _load_pending_decision_model(state, fault):
    """_load_pending_redemption_for_decision returns 404 when missing, 409 when status != 'pending'."""
    has_row, is_owner, status = state
    if not has_row:
        return 404 if is_owner else 403
    if not is_owner:
        return 403
    if status != "pending":
        return 200 if fault == "allow-non-pending-decision" else 409
    return 200


LOAD_DEC_FAULTS = ("allow-non-pending-decision",)
LOAD_DEC_ITEMS = [
    (f"owner-non-pending-{st}", (True, True, st))
    for st in ("consumed", "approved", "denied", "revoked", "expired")
]

matrix(INVITES_PY, "m132_invites_load_decision_only_pending", (
    'ensure_room_role(room, permission, min_role="owner")',
    'if redemption.status != "pending":',
    'raise HTTPException(status_code=409, detail="加入申请已处理，请刷新后查看")',
), observable_rows(computed_rows(LOAD_DEC_ITEMS, _load_pending_decision_model), _load_pending_decision_model, LOAD_DEC_FAULTS),
    _load_pending_decision_model, LOAD_DEC_FAULTS, gap=240)


# Cross-product on templates.py note cleanliness validation
def _tpl_note_clean_model(state, fault):
    length, is_clean, is_blank, has_vis_blank = state
    if length > 280:
        return False
    if not is_clean and fault != "skip-note-clean":
        return False
    if (is_blank or has_vis_blank) and fault != "skip-note-blank":
        return False
    return True


NOTE_CLN_FAULTS = ("skip-note-clean", "skip-note-blank")
NOTE_CLN_ITEMS = [
    ("dirty-1", (10, False, False, False)),
    ("dirty-50", (50, False, False, False)),
    ("dirty-280", (280, False, False, False)),
    ("blank-1", (1, True, True, False)),
    ("blank-10", (10, True, True, False)),
    ("vis-blank-1", (1, True, False, True)),
    ("vis-blank-20", (20, True, False, True)),
    ("vis-blank-280", (280, True, False, True)),
]

matrix(TEMPLATES_PY, "m132_tpl_note_cleanliness", (
    "if not isinstance(note, str) or len(note) > _MAX_HOUSE_RULE_NOTE_CHARS:",
    "if not metadata_text_is_clean(note, allow_newline=True):",
    "if not note.strip() or has_visually_blank_chars(note):",
), observable_rows(computed_rows(NOTE_CLN_ITEMS, _tpl_note_clean_model), _tpl_note_clean_model, NOTE_CLN_FAULTS),
    _tpl_note_clean_model, NOTE_CLN_FAULTS, gap=300)


# Cross-product on invites.py approve_redemption scopes subset validation
def _approve_scopes_subset_model(state, fault):
    """approved_scopes must be a subset of invite.proposed_scopes."""
    proposed, approved = state
    if approved is None:
        return True
    p_set = set(proposed)
    a_set = set(approved)
    if fault == "ignore-scope-subset":
        return True
    return a_set.issubset(p_set)


SCOPE_SUB_FAULTS = ("ignore-scope-subset",)
SCOPE_SUB_ITEMS = [
    ("extra-gmail", (("calendar.free_busy",), ("calendar.free_busy", "gmail.send"))),
    ("empty-prop-nonempty-app", ((), ("task.run",))),
    ("disjoint", (("email.receipt",), ("calendar.free_busy",))),
    ("superset-2", (("a.b",), ("a.b", "c.d", "e.f"))),
    ("extra-wildcard", (("task.run",), ("*",))),
    ("extra-shell", (("doc.read",), ("shell.exec",))),
    ("extra-pay", (("calendar.free_busy",), ("payment.send",))),
    ("subset-plus-one", (("a.b", "c.d"), ("a.b", "c.d", "x.y"))),
]

matrix(INVITES_PY, "m132_invites_approve_scopes_subset", (
    "scopes = (",
    "list(invite.proposed_scopes or [])",
    "if payload.approved_scopes is None",
    'else validate_scope_list(payload.approved_scopes, field="approved_scopes")',
    "_scopes_within(scopes, invite.proposed_scopes or [])",
), observable_rows(computed_rows(SCOPE_SUB_ITEMS, _approve_scopes_subset_model), _approve_scopes_subset_model, SCOPE_SUB_FAULTS),
    _approve_scopes_subset_model, SCOPE_SUB_FAULTS, gap=280)


# Cross-product on permissions.py remove_member PG/weak-ref identity map retention
def _remove_member_operator_ref_model(state, fault):
    """Wave 181B: operator_perm stays referenced across commit so weak-ref identity_map retains Room."""
    has_operator_perm = state
    if fault == "drop-operator-ref":
        return False
    return has_operator_perm


OP_REF_FAULTS = ("drop-operator-ref",)
OP_REF_ITEMS = [
    ("pinned-operator-perm", True),
]

matrix(PERMISSIONS_PY, "m132_perm_remove_member_operator_perm_pinned", (
    'operator_perm = await require_role(room_id, current_user, db, min_role="owner")',
    "await db.delete(perm)",
    "await db.commit()",
    "_ = operator_perm",
), observable_rows(computed_rows(OP_REF_ITEMS, _remove_member_operator_ref_model), _remove_member_operator_ref_model, OP_REF_FAULTS),
    _remove_member_operator_ref_model, OP_REF_FAULTS, gap=3600)


# Cross-product on templates.py author_id cleanliness
def _tpl_author_id_model(state, fault):
    length, is_padded, is_clean, has_vis_blank, has_invis = state
    if not (1 <= length <= 36):
        return False
    if is_padded and fault != "allow-padded-author":
        return False
    if (not is_clean or has_vis_blank or has_invis) and fault != "allow-dirty-author":
        return False
    return True


AUTH_ID_FAULTS = ("allow-padded-author", "allow-dirty-author")
AUTH_ID_ITEMS = [
    ("lead-space", (5, True, True, False, False)),
    ("trail-space", (10, True, True, False, False)),
    ("both-space", (36, True, True, False, False)),
    ("dirty-ctrl", (10, False, False, False, False)),
    ("vis-blank", (10, False, True, True, False)),
    ("invis-zwsp", (10, False, True, False, True)),
    ("dirty-and-invis", (12, False, False, False, True)),
    ("vis-and-invis", (12, False, True, True, True)),
]

matrix(TEMPLATES_PY, "m132_tpl_correction_author_id_clean", (
    "author_id != author_id.strip()",
    "or not metadata_text_is_clean(author_id)",
    "or has_visually_blank_chars(author_id)",
    "or has_invisible_metadata_chars(author_id)",
), observable_rows(computed_rows(AUTH_ID_ITEMS, _tpl_author_id_model), _tpl_author_id_model, AUTH_ID_FAULTS),
    _tpl_author_id_model, AUTH_ID_FAULTS, gap=240)


# Additional cross-product on invites_redeem.py existing_perm + room_active + role return
def _redeem_existing_perm_room_check_model(state, fault):
    """Existing member accepting invite checks room active, returns exact existing role."""
    room_exists, room_active, existing_role = state
    if (not room_exists or not room_active) and fault != "skip-existing-room-check":
        return (404, None)
    return (200, existing_role)


EX_PERM_FAULTS = ("skip-existing-room-check",)
EX_PERM_ITEMS = [
    (f"closed-r{r}-ex{int(re_)}", (re_, False, r))
    for r in ("owner", "member", "viewer")
    for re_ in (False, True)
]

matrix(REDEEM_PY, "m132_redeem_accept_existing_perm_room_check", (
    "existing_perm = await get_room_permission(invite.room_id, current_user, db)",
    "if existing_perm is not None:",
    "room = await db.get(Room, invite.room_id)",
    "if room is None or not room.is_active:",
    'return {"room_id": invite.room_id, "role": existing_perm.role}',
), observable_rows(computed_rows(EX_PERM_ITEMS, _redeem_existing_perm_room_check_model), _redeem_existing_perm_room_check_model, EX_PERM_FAULTS),
    _redeem_existing_perm_room_check_model, EX_PERM_FAULTS, gap=280)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
