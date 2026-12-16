"""Wave 185A finite backend models of authentication and room/seat lifecycle.

Database, clock and store responses enter as finite observations. Outcomes
include rejection order and durable effects so identical HTTP statuses can
still distinguish writes, rollback and early exits.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, product

from model67util import SourceCase, TransitionCase
from modelcheck import bfs_check

MODEL = "wave185a-backend-auth-rooms-helper-sessions"
AUTH = "backend/app/auth/routes.py"
OTP = "backend/app/auth/email_otp.py"
RATE = "backend/app/auth/rate_limit.py"
ROOM = "backend/app/api/rooms.py"
MEMBER = "backend/app/api/permissions.py"
BINDING = "backend/app/api/agent_bindings.py"
SEAT = "backend/app/helper/service_seats.py"
WORK = "backend/app/helper/service_work_states.py"
SECURITY = "backend/app/core/security.py"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


@dataclass(frozen=True)
class GuardCase:
    source: SourceCase
    decisions: tuple[tuple[str, str], ...]
    failed: tuple[str, ...]
    expected: str
    success: str

    def run(self, model, *, mutate=False):
        def successors(state):
            index, outcome = state
            if outcome is not None:
                return
            if index == len(self.decisions):
                outcome = self.success
                if mutate and self.source.mutation_outcome == "omit final effect":
                    outcome = "no successful effect"
                yield "finish operation", (index, outcome)
                return
            guard, rejection = self.decisions[index]
            bypass = mutate and guard == self.source.mutation_outcome
            if guard in self.failed and not bypass:
                yield f"{guard}: reject", (index, rejection)
            else:
                yield f"{guard}: continue", (index + 1, None)

        result = bfs_check(
            model=f"{model}/{self.source.name}-mutant" if mutate else model,
            invariant=self.source.invariant,
            initial=((0, None),),
            successors=successors,
            holds=lambda state: state[1] is None or state[1] == self.expected,
        )
        return result, lambda state: state[1] or "continue", "counterexample" if mutate else "proved"


def register(path, family, fragments, rows, step, gap=400):
    for name, initial, actions, expected, fault in rows:
        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def guard_cases(path, family, start, guards, end, success, *, gap=400, incompatible=()):
    """Cover every single failure and every two-failure precedence boundary."""
    fragments = (start, *(fragment for _, fragment, _ in guards), end)
    decisions = {key: rejection for key, _, rejection in guards}
    rows = [("all-pass", (), success, "omit final effect")]
    for key, rejection in decisions.items():
        rows.append((key, (key,), rejection, key))
    for first, second in combinations(decisions, 2):
        if decisions[first] != decisions[second] and (first, second) not in incompatible:
            rows.append((f"{first}-before-{second}", (second, first),
                         decisions[first], first))

    ordered_decisions = tuple(decisions.items())
    for name, failed, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap)
        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(GuardCase(source, ordered_decisions, failed, expected, success))


guard_cases(AUTH, "password-change-commit", "async def change_password(", (
    ("wrong-session", 'if current_user.user_type != "human" or token_payload.get("typ") != "human" or not sid:', "400 before reservation"),
    ("inactive", "if not current_user.is_active:", "401 after credential lock"),
    ("wrong-password", "if not current_user.password_hash or not verify_password", "401 before either revocation"),
    ("first-revocation-fails", 'if not revoke_other_sessions(current_user.id, str(sid)):', "503 before password write"),
    ("second-revocation-fails", 'if not revoke_other_sessions(current_user.id, str(sid)):', "503 after password commit"),
), 'return {"changed": True, "revoked_other_sessions": True}', "password committed and others revoked", gap=450)

guard_cases(AUTH, "password-login-side-effects", "async def login(request:", (
    ("no-usable-password", "if not verify_password(payload.password, password_hash) or not has_usable_hash or user is None:", "401 invalid credentials"),
    ("inactive", 'if not getattr(user, "is_active", True):', "401 inactive"),
), "return _auth_response(user, access_token=access_token)",
    "release current attempt, clear account attempts, issue access token", gap=1400)

guard_cases(AUTH, "email-login-order", "async def login_with_email_code(", (
    ("otp-rejected", 'await verify_and_consume_email_otp(normalized_email, payload.code, "login", settings)', "OTP rejected before user lookup"),
    ("not-human", 'if user is None or user.user_type != "human":', "401 unknown or nonhuman"),
    ("inactive", 'if not getattr(user, "is_active", True):', "401 inactive after consuming code"),
), "return _auth_response(user)", "release attempt and commit last-seen and verification time")

for endpoint, effect, store_fragment in (
    ("logout", "revoke presented sid", 'if not revoke_session(str(sid), int(payload.get("exp", 0))):'),
    ("revoke_other_browser_sessions", "revoke other sessions", 'if not revoke_other_sessions(current_user.id, str(sid)):'),
    ("create_ws_ticket", "issue ticket with parent session times", "if ticket is None:"),
):
    rejection = "403" if endpoint == "create_ws_ticket" else "400"
    guard_cases(AUTH, f"browser-{endpoint.replace('_', '-')}", f"async def {endpoint}(", (
        ("nonhuman", 'if current_user.user_type != "human" or payload.get("typ") != "human" or not sid:', rejection),
        ("store-unavailable", store_fragment, "503"),
    ), 'raise HTTPException(status_code=503, detail=', effect)

guard_cases(ROOM, "room-soft-close-order", "async def deactivate_room(", (
    ("not-owner", 'if not permission or permission.role != "owner":', "403"),
    ("missing-or-inactive", "if room is None or not room.is_active: raise not_found", "404"),
), "room.is_active = False", "commit inactive room", gap=600)

guard_cases(MEMBER, "replace-member-role", "async def update_role(", (
    ("not-owner", 'await require_role(room_id, current_user, db, min_role="owner")', "403 before target read"),
    ("no-membership", "if perm is None:", "404 before target validation"),
    ("inactive-owner-promotion", "await _reject_inactive_owner_target(db, payload.user_id)", "reject owner promotion"),
    ("last-owner-demotion", "if owner_count <= 1:", "400 preserve last owner"),
), "perm.role = payload.role", "write and commit role",
    incompatible=(("inactive-owner-promotion", "last-owner-demotion"),))

guard_cases(MEMBER, "delete-room-member", "async def remove_member(", (
    ("not-owner", 'await require_role(room_id, current_user, db, min_role="owner")', "403 before target read"),
    ("no-membership", "if perm is None:", "404 before seat read"),
    ("last-owner-removal", "if owner_count <= 1:", "400 preserve last owner"),
), "await db.delete(perm)", "persist revocation intents and delete membership", gap=2400)

guard_cases(BINDING, "agent-claim-transaction", "async def claim_invitation(", (
    ("rate-limited", '_limit_attempt(user.id, "claim", 20, 60)', "429 before invitation lookup"),
    ("code-too-long", "if len(code) > 128:", "409 before invitation lookup"),
    ("digest-or-invite-missing", "if invite is None or not hmac.compare_digest", "409 before owner lookup"),
    ("unavailable-issuer", 'if owner is None or owner.user_type != "human" or not owner.is_active:', "409 before consuming"),
    ("cannot-consume", "if consumed.rowcount != 1:", "409 rollback without binding"),
    ("already-bound", "if bound.rowcount != 1:", "409 rollback consumption"),
), "await db.commit()", "commit invitation consumption and agent binding", gap=750)

guard_cases(BINDING, "agent-issue-target", "async def issue_invitation(", (
    ("not-human", 'if owner.user_type != "human":', "403 before issue rate check"),
    ("rate-limited", '_limit_attempt(owner.id, "issue", 10, 600)', "429 before owner lock"),
    ("owner-unavailable", 'raise HTTPException(403, "Owner unavailable")', "403 before issuance count"),
    ("count-limit", "if count >= 10:", "429 rollback before target lookup"),
    ("target-missing-or-nonagent", 'if target is None or target.user_type != "agent":', "403 before target identity check"),
    ("target-ambiguous", "if len(matches) != 1 or matches[0].id != target.id:", "403 before active check"),
    ("target-inactive", "if not target.is_active:", "403 before invite write"),
), 'response.headers["Cache-Control"] = "no-store"', "persist salted invite and return no-store code", gap=850)

guard_cases(SEAT, "helper-refresh-under-lock", "async def refresh_agent_token(", (
    ("helper-unavailable", "if locked_helper is None or locked_helper.revoked_at is not None:", "reject helper before reading seat"),
    ("initial-seat-mismatch", "if seat is None or seat.helper_id != locked_helper.id:", "404 before room lock"),
    ("initial-seat-removed", "if seat.removed_at is not None:", "409 removed before room lock"),
    ("initial-seat-paused", "if seat.paused_at is not None:", "409 paused before room lock"),
    ("fresh-seat-mismatch", "if seat.helper_id != locked_helper.id:", "404 under room lock"),
    ("fresh-seat-removed", "if seat.removed_at is not None:", "409 removed under room lock"),
    ("fresh-seat-paused", "if seat.paused_at is not None:", "409 paused under room lock"),
    ("owner-no-longer-member", "await _check_owner_member_role_under_room_lock", "403 under room lock"),
), 'return create_access_token(seat.agent_user_id, "agent")', "issue agent access token")

guard_cases(SEAT, "agent-self-refresh-revalidation", "async def refresh_agent_seat_token(", (
    ("initial-seat-mismatch", "if seat is None or seat.agent_user_id != user.id:", "404 before room lock"),
    ("fresh-seat-mismatch", "if seat.agent_user_id != user.id:", "404 under room lock"),
    ("membership-lost", "await _require_seat_agent_membership(db, seat)", "deny token after membership loss"),
    ("sponsor-lost-authority", "await _require_seat_sponsor_authority_under_room_lock(db, seat)", "deny token after sponsor loses authority"),
), 'return create_access_token(seat.agent_user_id, "agent")', "mint token for current seat identity", gap=650)

guard_cases(WORK, "helper-report-under-lock", "async def set_seat_work_state_by_helper(", (
    ("helper-unavailable", "if locked_helper is None or locked_helper.revoked_at is not None:", "reject helper"),
    ("owner-unavailable", "if owner is None or not owner.is_active:", "403 owner before room lock"),
    ("role-too-low", 'await require_role(room_id, owner, db, min_role="member")', "403 role before room lock"),
    ("seat-mismatch", "if seat.helper_id != helper.id:", "404 before room lock"),
    ("seat-removed", "if seat.removed_at is not None:", "409 removed before room lock"),
    ("seat-paused", "if seat.paused_at is not None:", "409 paused before room lock"),
    ("room-inactive", "if room is None or not room.is_active:", "403 room under lock"),
    ("fresh-owner-unavailable", "if owner is None or not owner.is_active:", "403 owner under lock"),
    ("fresh-seat-mismatch", "if seat is None or seat.room_id != room_id or seat.helper_id != locked_helper.id:", "404 under room lock"),
    ("fresh-seat-removed", "if seat.removed_at is not None:", "409 removed under lock"),
    ("fresh-seat-paused", "if seat.paused_at is not None:", "409 paused under lock"),
    ("fresh-role-too-low", 'if locked_permission is None or locked_permission.role not in ("owner", "member"):', "403 role under lock"),
), "await work_state_store.set_seat_work_state(room_id, seat_id, state)", "write ephemeral state")

guard_cases(WORK, "human-report-work-state", "async def set_seat_work_state_by_user(", (
    ("role-too-low", 'await require_role(room_id, user, db, min_role="member")', "403 before looking up seat"),
    ("seat-mismatch", "seat = await _seat_in_room(db, room_id, seat_id)", "404"),
    ("cannot-manage", "if not await _can_manage_seat(db, seat, user):", "403 after looking up seat"),
    ("removed", "if seat.removed_at is not None:", "409 removed"),
    ("paused", "if seat.paused_at is not None:", "409 paused"),
), "await work_state_store.set_seat_work_state(room_id, seat_id, state)", "write ephemeral state")


def verify_local_otp(state, code, fault):
    stored, attempts, remaining, _ = state
    if code != "malformed" or fault == "accept noncanonical text":
        if stored is None:
            return None, 0, 0, "missing"
        if remaining < 0 or (remaining == 0 and fault != "accept at expiration"):
            return None, 0, 0, "expired"
        if code == stored or code == "malformed":
            return (stored, attempts, remaining, "accepted") if fault == "leave accepted code reusable" else (None, 0, 0, "accepted")
        attempts += 1
        if attempts >= 5 and fault != "keep exhausted code":
            return None, 0, 0, "exhausted"
        return stored, attempts, remaining, "mismatch"
    return stored, attempts, remaining, "invalid"


register(OTP, "local-otp-lifecycle", (
    "MAX_OTP_ATTEMPTS = 5",
    "async def verify_and_consume_email_otp(",
    "if not _otp_code_is_canonical(code):",
    "if entry is None:",
    "if now >= expires_at:",
    "if hmac.compare_digest(stored_digest, expected_digest):",
    "_fallback_codes.pop(c_key, None)",
    "if attempts >= MAX_OTP_ATTEMPTS:",
    "_fallback_codes[c_key] = (stored_digest, attempts, expires_at)",
), (
    ("success-then-replay", ("correct", 0, 1, ""), ("correct", "correct"), (None, 0, 0, "missing"), "leave accepted code reusable"),
    ("valid-at-exact-expiration", ("correct", 0, 0, ""), ("correct",), (None, 0, 0, "expired"), "accept at expiration"),
    ("malformed-keeps-entry", ("correct", 2, 1, ""), ("malformed",), ("correct", 2, 1, "invalid"), "accept noncanonical text"),
    ("final-mismatch-then-correct", ("correct", 4, 1, ""), ("wrong", "correct"), (None, 0, 0, "missing"), "keep exhausted code"),
    ("final-mismatch", ("correct", 4, 1, ""), ("wrong",), (None, 0, 0, "exhausted"), "keep exhausted code"),
), verify_local_otp, gap=15000)


def reserve_attempt(state, action, fault):
    ip, account, in_flight, expired, blocked_until = state
    if blocked_until > 0 or (blocked_until == 0 and fault == "keep block at expiry"):
        return "blocked"
    if fault == "count expired IP attempts":
        ip += expired
    if fault == "ignore in-flight attempts":
        in_flight = 0
    if max(ip + in_flight, account) >= (6 if fault == "allow exact limit" else 5):
        return "429"
    return ip + 1, account + 1


register(RATE, "fallback-window-reserve", (
    "def _fallback_prepare_window_locked(",
    "if now < _blocked_until.get(key, 0.0):",
    "_entry_timestamp(entry) > cutoff",
    "local_count = len(_attempts.get(key, [])) + int(_inflight_counts.get(key, 0))",
    "if local_count >= MAX_ATTEMPTS:",
    "def _fallback_check_and_reserve(",
    "with _fallback_state_lock:",
    "_attempts[key].append(member)",
), (
    ("block-expires-at-now", (3, 2, 0, 0, 0), ("reserve",), (4, 3), "keep block at expiry"),
    ("ip-at-limit", (5, 0, 0, 0, -1), ("reserve",), "429", "allow exact limit"),
    ("account-at-limit", (0, 5, 0, 0, -1), ("reserve",), "429", "allow exact limit"),
    ("in-flight-at-limit", (4, 1, 1, 0, -1), ("reserve",), "429", "ignore in-flight attempts"),
    ("expired-at-cutoff", (4, 2, 0, 1, -1), ("reserve",), (5, 3), "count expired IP attempts"),
), reserve_attempt)


def session_revoked(state, action, fault):
    human, available, explicit, marker, keep, issued = state
    if not human and fault != "apply human session revocation to agent":
        return False
    if not available:
        return fault != "fail open on unavailable store"
    if explicit and fault != "ignore explicit revocation":
        return True
    if marker == "absent":
        return False
    if marker == "malformed":
        return fault != "accept malformed cutoff"
    if keep and fault != "revoke kept session":
        return False
    if issued is None:
        return fault != "accept missing issuance time"
    return issued < 0 if fault == "allow issuance at cutoff" else issued <= 0


register(SECURITY, "browser-session-revocation-cutoff", (
    "def session_claims_revoked(", 'if payload.get("typ") != "human":',
    "if not store_available:", "if revoked:", "if before is None:",
    'if before.get("malformed"):', 'if sid and sid == before["keep_sid"]:',
    "if issued_at is None:", 'return issued_at <= float(before["cutoff"])',
), (
    (name, initial, ("check-session",), expected, fault)
    for name, initial, expected, fault in (
        ("agent-ignores-cutoff-store", (False, False, False, "absent", False, 0), False, "apply human session revocation to agent"),
        ("shared-store-unavailable", (True, False, False, "absent", False, 1), True, "fail open on unavailable store"),
        ("explicit-revocation-precedes-keep", (True, True, True, "present", True, 0), True, "ignore explicit revocation"),
        ("corrupt-cutoff-precedes-keep", (True, True, False, "malformed", True, 0), True, "accept malformed cutoff"),
        ("kept-session-at-cutoff", (True, True, False, "present", True, 0), False, "revoke kept session"),
        ("kept-session-before-cutoff", (True, True, False, "present", True, -1), False, "revoke kept session"),
        ("missing-issuance", (True, True, False, "present", False, None), True, "accept missing issuance time"),
        ("other-session-at-cutoff", (True, True, False, "present", False, 0), True, "allow issuance at cutoff"),
    )
), session_revoked, gap=1200)


def seat_pause(state, action, fault):
    removed, paused_at, tick = state
    if removed and fault != "allow pause changes to removed seat":
        return state
    if action == "pause" and (paused_at is None or fault == "overwrite existing pause time"):
        paused_at = tick
    elif action == "resume" and paused_at is not None and fault != "leave resumed seat paused":
        paused_at = None
    return removed, paused_at, tick + 1


register(SEAT, "pause-resume-idempotence", (
    "async def set_seat_paused(",
    "seat = await _fresh_seat_under_room_lock(db, seat_id)",
    "if seat.removed_at is not None:",
    "if paused and seat.paused_at is None:",
    "seat.paused_at = now",
    "elif not paused and seat.paused_at is not None:",
    "seat.paused_at = None",
), (
    ("repeat-pause", (False, None, 1), ("pause", "pause"), (False, 1, 3), "overwrite existing pause time"),
    ("pause-then-resume", (False, None, 1), ("pause", "resume"), (False, None, 3), "leave resumed seat paused"),
    ("removed-pause", (True, None, 1), ("pause",), (True, None, 1), "allow pause changes to removed seat"),
    ("removed-resume", (True, 0, 1), ("resume",), (True, 0, 1), "allow pause changes to removed seat"),
    ("resume-then-repeat-pause", (False, 0, 1), ("resume", "pause", "pause"), (False, 2, 4), "overwrite existing pause time"),
), seat_pause, gap=700)


def room_create(state, action, fault):
    room, role, committed = state
    if action == "flush-room":
        return True, None, False
    if action == "add-creator":
        return room, "member" if fault == "downgrade creator" else "owner", False
    return room, role, True


register(ROOM, "room-creation-owner", (
    "async def create_room(", "created_by=current_user.id,", "db.add(room)", "await db.flush()",
    "room_id=room.id,", "user_id=current_user.id,", 'role="owner",', "db.add(perm)", "await db.commit()",
), (
    ("creator-permission-committed", (False, None, False), ("flush-room", "add-creator", "commit"),
     (True, "owner", True), "downgrade creator"),
), room_create)


def heartbeat_bucket(state, action, fault):
    revoked, removed, paused, newer, reported = state
    if removed:
        if newer or (reported and fault != "omit reported removals") or fault == "include stale unreported removals":
            return "stop"
        return "omit"
    if paused and (not revoked or fault == "pause revoked helper seats"):
        return "pause"
    return "omit"


register(SEAT, "heartbeat-removal-cursor", (
    "async def heartbeat(", "AgentSeat.removed_at > since,",
    "AgentSeat.id.in_([seat.seat_id for seat in req.seats]),",
    "if helper.revoked_at is None:", "AgentSeat.removed_at.is_(None)",
    "paused = [] if helper.revoked_at is not None else [",
    "seats_to_stop=[seat_id for seat_id, _ in rows]",
    "seats_to_pause=list(paused)",
), (
    (f"{'revoked' if revoked else 'live'}-{'paused' if paused else 'unpaused'}-{key}",
     (revoked, removed, paused, newer, reported), ("classify",), outcome, fault)
    for revoked, paused in product((False, True), repeat=2)
    for key, removed, newer, reported, outcome, fault in (
        ("old-reported-removal", True, False, True, "stop", "omit reported removals"),
        ("old-unreported-removal", True, False, False, "omit", "include stale unreported removals"),
        *( (("active-seat", False, False, False, "omit", "pause revoked helper seats"),)
          if revoked and paused else ()),
    )
), heartbeat_bucket, gap=1700)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
