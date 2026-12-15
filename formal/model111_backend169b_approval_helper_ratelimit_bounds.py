"""Finite backend boundary models for Wave 169B (#499).

A guard observes the input or locked snapshot at its production decision
point. Each witness changes one admissible input or snapshot; its mutant
omits only the predicate named by that witness. Commits, token issuance,
and writes are modeled as atomic effects after their listed prerequisites.
"""

import hashlib
import ipaddress
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Callable

from model67util import SourceCase, TransitionCase, run_transition_case

MODEL = "wave174a-backend169b-approval-helper-ratelimit-boundary"

APPROVAL_ROUTES = "backend/app/approval/routes.py"
APPROVAL_SERVICE = "backend/app/approval/service.py"
PROXY = "backend/app/auth/rate_limit_proxy.py"
LIMITER = "backend/app/auth/rate_limit.py"
PAIRING = "backend/app/helper/service_pairing.py"
SEATS = "backend/app/helper/service_seats.py"
COMMON = "backend/app/helper/service_common.py"
REPORT = "backend/app/helper/service_work_states.py"
STORE = "backend/app/helper/work_state.py"


@dataclass(frozen=True)
class Guard:
    field: str
    accepts: Callable[[object], bool]
    allowed: object
    denied: tuple[tuple[str, object], ...]
    fragment: str
    rejection: str


@dataclass(frozen=True)
class Policy:
    name: str
    path: str
    entry: str
    effect: str
    guards: tuple[Guard, ...]


def require(field, allowed, denied, fragment, rejection, *, accepts=None):
    if accepts is None:
        accepts = lambda value: value == allowed
    return Guard(field, accepts, allowed, denied, fragment, rejection)


def role(field, fragment, rejection="403"):
    return require(field, "member", (("viewer", "viewer"), ("absent", None)),
                   fragment, rejection, accepts=lambda value: value in ("owner", "member"))


def length(field, limit, fragment, rejection, *, minimum=0):
    denied = ((f"over-{limit}", "x" * (limit + 1)),)
    if minimum:
        denied += (("empty", ""),)
    return require(field, "x" * limit, denied, fragment, rejection,
                   accepts=lambda value: minimum <= len(value) <= limit)


def condition(field, fragment, rejection):
    return require(field, True, (("false", False),), fragment, rejection)


POLICIES = (
    Policy("create", APPROVAL_ROUTES, "class CreateApprovalRequest(", "accept request", (
        length("title", 256, "title: str = Field(min_length=1, max_length=256)", "422", minimum=1),
        length("description", 4096, 'description: str = Field(default="", max_length=4096)', "422"),
        length("task-id", 100, "task_id: Optional[str] = Field(default=None, max_length=100)", "422"),
        length("requested-action", 256, "requested_action: Optional[str] = Field(default=None, max_length=256)", "422"),
        length("risk-summary", 1024, "risk_summary: Optional[str] = Field(default=None, max_length=1024)", "422"),
        require("risk", "medium", (("unsupported", "critical"),),
                'pattern="^(low|medium|high)$"', "422", accepts=lambda value: value in ("low", "medium", "high")),
        condition("finite-metadata", "if json_tree_has_nonfinite_number(value):", "422"),
        condition("metadata-byte-cap", 'if len(serialized.encode("utf-8")) > 4096:', "422"),
    )),
    Policy("text", APPROVAL_ROUTES, "def _reject_forbidden_text", "retain text", (
        condition("unicode-category", "unicodedata.category(char) in forbidden", "422"),
        condition("visually-blank", "or has_visually_blank_chars(char)", "422"),
        condition("invisible-modifier", "or is_invisible_unicode_modifier(char)", "422"),
    )),
    Policy("approval-metadata", APPROVAL_SERVICE, "def validate_approval_metadata", "accept metadata", (
        condition("object", "if not isinstance(metadata, dict):", "invalid metadata"),
        condition("bounded-identifiers", "if not isinstance(value, str) or len(value) > 100:", "invalid metadata"),
        condition("identifier-control", "_check_single_line_identifier(value,", "invalid metadata"),
        condition("params-type", "if params is not None and not isinstance(params, (dict, list, str)):", "invalid metadata"),
        condition("bounded-task-id", "if not isinstance(task_id, str) or len(task_id) > 100:", "invalid metadata"),
        condition("recursive-text", "_validate_metadata_tree(metadata)", "invalid metadata"),
        condition("finite", "if json_tree_has_nonfinite_number(metadata):", "invalid metadata"),
        condition("byte-cap", 'if len(serialized.encode("utf-8")) > 4096:', "invalid metadata"),
    )),
    Policy("single-request", APPROVAL_ROUTES, "class DecideRequest(", "accept decision", (
        require("decision", "approved", (("invalid", "approve"), ("empty", "")),
                'decision: str = Field(pattern="^(approved|rejected)$")', "422",
                accepts=lambda value: value in ("approved", "rejected")),
    )),
    Policy("batch-request", APPROVAL_ROUTES, "class BatchDecideRequest(", "accept batch", (
        require("id-count", 100, (("empty", 0), ("over-100", 101)),
                "approval_ids: list[str] = Field(min_length=1, max_length=100)", "422",
                accepts=lambda value: 1 <= value <= 100),
        require("item-id", "x" * 36, (("blank", " "), ("over-36", "x" * 37)),
                "not item.strip() or len(item) > 36", "422",
                accepts=lambda value: bool(value.strip()) and len(value) <= 36),
    )),
    Policy("room-list", APPROVAL_ROUTES, "async def list_approvals(", "read requested room", (
        condition("authorized-room", "room, permission = await get_room_access(room_id, current_user, db)", "room unavailable"),
        condition("authorized-role", "ensure_room_role(room, permission)", "room unavailable"),
    )),
    Policy("decision", APPROVAL_SERVICE, "async def decide_approval(", "claim pending approval", (
        condition("valid-decision", 'if decision not in ("approved", "rejected"):', "invalid decision"),
        condition("approval-present", "if approval is None:", "not found"),
        condition("provided-room", "decider_permission.room_id != approval.room_id", "permission denied"),
        condition("provided-user", "or decider_permission.user_id != decider_id", "permission denied"),
        role("provided-role", 'or decider_permission.role not in ("owner", "member")', "permission denied"),
        condition("active-room", "if not (room and room.is_active", "permission denied"),
        condition("active-user", 'getattr(decider, "is_active", True)', "permission denied"),
        require("user-type", "human", (("agent", "agent"),), 'decider.user_type == "human"', "permission denied"),
        role("fresh-role", 'fresh_permission.role in ("owner", "member")', "permission denied"),
        condition("hub-transport", 'if enforce_hub_transport and room.transport == "xmtp":', "transport conflict"),
        require("snapshot-status", "pending", (("opposite-terminal", "rejected"),),
                'if approval.status != "pending":', "decision conflict"),
        condition("approved-metadata", "validate_approval_metadata(approval.approval_meta)", "invalid metadata"),
        condition("still-pending", 'Approval.status == "pending")', "claim lost"),
    )),
    Policy("batch-preflight", APPROVAL_SERVICE, "async def decide_batch(", "start claims", (
        condition("valid-decision", 'if decision not in ("approved", "rejected"):', "invalid decision"),
        condition("nonempty", "if not ordered_ids:", "invalid batch"),
        condition("all-present", "if missing:", "not found"),
        condition("no-high-risk", "if high_risk_ids:", "individual confirmation required"),
    )),
    Policy("pair-consumption", PAIRING, "row = await _find_code(db, code, PAIR_CODE_PREFIX", "mint helper token", (
        condition("known-code", "if row is None:", "invalid pair"),
        condition("active-human-owner", 'owner is None or owner.user_type != "human" or not owner.is_active', "invalid pair"),
        condition("pair-kind", 'HelperCode.kind == "pair",', "consumption lost"),
        condition("unused-code", "HelperCode.consumed_at.is_(None)", "consumption lost"),
        condition("unexpired-code", "HelperCode.expires_at > now", "consumption lost"),
        condition("claimed-once", "if consumed.rowcount != 1:", "consumption lost"),
    )),
    Policy("helper-room-list", PAIRING, "async def list_helper_rooms(", "return room", (
        condition("locked-helper-exists", "if locked_helper is None or locked_helper.revoked_at is not None:", "401"),
        condition("locked-helper-live", "locked_helper.revoked_at is not None", "401"),
        condition("locked-owner", "RoomPermission.user_id == helper.owner_user_id", "omit room"),
        condition("active-room", ".where(Room.is_active == True)", "omit room"),
    )),
    Policy("seat-status", SEATS, "async def get_seat(", "return seat status", (
        condition("locked-helper-live", "if locked_helper is None or locked_helper.revoked_at is not None:", "401"),
        condition("seat-present", "if row is None:", "404"),
        condition("own-seat", "if seat.helper_id != helper.id:", "404"),
    )),
    Policy("refresh-token", SEATS, "async def refresh_agent_token(", "mint seat token", (
        condition("locked-helper-present", "if locked_helper is None or locked_helper.revoked_at is not None:", "401"),
        condition("locked-helper-live", "locked_helper.revoked_at is not None:", "401"),
        condition("seat-present", "if seat is None or seat.helper_id != locked_helper.id:", "404"),
        condition("initial-seat-owner", "seat is None or seat.helper_id != locked_helper.id:", "404"),
        condition("initial-not-removed", "if seat.removed_at is not None:", "409 removed"),
        condition("initial-not-paused", "if seat.paused_at is not None:", "409 paused"),
        condition("fresh-seat-owner", "seat = await _fresh_seat_under_room_lock(db, seat_id)\n    if seat.helper_id != locked_helper.id:", "404"),
        condition("fresh-not-removed", 'raise HTTPException(404, "Seat not found")\n    if seat.removed_at is not None:', "409 removed"),
        condition("fresh-not-paused", 'raise HTTPException(409, "Seat removed")\n    if seat.paused_at is not None:\n        raise HTTPException(409, "Seat paused")\n    await _check_owner_member_role_under_room_lock', "409 paused"),
        role("fresh-sponsor-role", "await _check_owner_member_role_under_room_lock(db, seat.room_id, locked_helper.owner_user_id)"),
    )),
    Policy("joined-sponsor", COMMON, "async def _check_owner_member_role_under_room_lock(", "accept sponsor", (
        condition("same-room", "RoomPermission.room_id == room_id,", "403"),
        condition("same-user", "RoomPermission.user_id == user_id,", "403"),
        condition("room-active", "Room.is_active.is_(True),", "403"),
        role("current-role", 'if permission is None or permission.role not in ("owner", "member"):', "403"),
    )),
    Policy("report", REPORT, "async def set_seat_work_state_by_helper(", "store work state", (
        condition("locked-helper-live", "if locked_helper is None or locked_helper.revoked_at is not None:", "401"),
        condition("active-owner", "if owner is None or not owner.is_active:", "403"),
        role("initial-role", 'await require_role(room_id, owner, db, min_role="member")'),
        condition("initial-helper", "if seat.helper_id != helper.id:", "404"),
        condition("room-active", "if room is None or not room.is_active:", "403"),
        condition("fresh-seat-exists", "if seat is None or seat.room_id != room_id or seat.helper_id != locked_helper.id:", "404"),
        condition("fresh-room-match", "seat.room_id != room_id or seat.helper_id != locked_helper.id:", "404"),
        condition("fresh-helper-match", "or seat.helper_id != locked_helper.id:", "404"),
        condition("fresh-not-removed", 'if seat is None or seat.room_id != room_id or seat.helper_id != locked_helper.id:\n        raise HTTPException(404, "Seat not found")\n    if seat.removed_at is not None:', "409 removed"),
        condition("fresh-not-paused", 'raise HTTPException(409, "Seat paused")\n    locked_permission =', "409 paused"),
        role("fresh-role", 'if locked_permission is None or locked_permission.role not in ("owner", "member"):'),
    )),
    Policy("work-state-record", STORE, "def _parse_stored(", "read stored work state", (
        condition("wire-type", "if not isinstance(raw, str):", "ignore record"),
        condition("json-object", "if not isinstance(data, dict):", "ignore record"),
        condition("exact-keys", 'if keys not in ({"work_state", "updated_at"}, {"work_state", "updated_at", "epoch", "seq"}):', "ignore record"),
        require("work-state", "idle", (("unknown", "paused"), ("oversize", "x" * 257)),
                'state = _validate_work_state(data["work_state"])', "ignore record",
                accepts=lambda value: value in ("idle", "working", "blocked", "needs_review")),
        require("timestamp-type", 1, (("boolean", True), ("string", "1")),
                "type(updated_at) is not int", "ignore record", accepts=lambda value: type(value) is int),
        require("timestamp-range", 2**63 - 1, (("zero", 0), ("negative", -1), ("over-int64", 2**63)),
                "not 0 < updated_at <= _MAX_TIMESTAMP_NS", "ignore record",
                accepts=lambda value: 0 < value <= 2**63 - 1),
        condition("ordering-valid", 'WorkStateOrdering(epoch=data["epoch"], seq=data["seq"])', "ignore record"),
    )),
)


def guard_cases():
    for policy in POLICIES:
        for guard in policy.guards:
            for label, value in guard.denied:
                name = f"{policy.name}-{guard.field}-{label}"
                case = SourceCase(name, f"{name}: {guard.rejection} precedes {policy.effect}",
                                  f"omit {guard.field}", (policy.entry, guard.fragment), gap=3400)
                yield policy, guard, value, case


def run_policy(policy, target, invalid, case, *, mutate):
    def step(state, action, broken):
        if state != "eligible":
            return state
        if action == policy.effect:
            return action
        guard = guards[action]
        value = invalid if guard is target else guard.allowed
        if not (broken and guard is target) and not guard.accepts(value):
            return guard.rejection
        return state

    guards = {guard.field: guard for guard in policy.guards}
    return run_transition_case(
        MODEL, case, initial="eligible", actions=(*guards, policy.effect),
        step=step, expected=target.rejection, mutate=mutate,
    )


def observation(name, path, fragments, initial, expected, step, *, actions=("observe boundary",)):
    case = SourceCase(name, f"{name}: observed outcome is {expected!r}", name, fragments, gap=2800)
    return TransitionCase(path, case, initial, actions, step, expected)


def normalized_ip(host):
    try:
        parsed = ipaddress.ip_address(host)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)
    return str(parsed).partition("%")[0]


def proxy_key(request, mutation):
    peer, header = request
    trusted = {"10.0.0.1", "10.0.0.2"}
    direct = normalized_ip(peer)
    if direct is None:
        digest = hashlib.sha256(peer.encode("utf-8", "surrogatepass")).hexdigest()[:32]
        direct = f"xff:{digest}"
    if not header or (direct not in trusted and mutation != "trust-headers"):
        return direct
    hops = [hop.strip() for hop in header.split(",") if hop.strip()]
    if not hops:
        return "" if mutation == "empty-key" else direct
    for hop in (hops if mutation == "walk-left" else reversed(hops)):
        resolved = normalized_ip(hop)
        if resolved not in trusted:
            if resolved is None:
                return hop if mutation == "keep-invalid" else direct
            return hop if mutation == "keep-spelling" else resolved
    return normalized_ip(hops[-1] if mutation == "last-trusted" else hops[0])


PROXY_CASES = (
    ("direct-peer-owns-key", ("192.0.2.4", "198.51.100.1"), "192.0.2.4", "trust-headers",
     ("if not forwarded or not _is_trusted_proxy(client_host):", "return _rate_limit_bucket_key(client_host)")),
    ("empty-chain-uses-direct-peer", ("10.0.0.1", " , "), "10.0.0.1", "empty-key",
     ('if hop.strip()', "if not hops:", "return _rate_limit_bucket_key(client_host)")),
    ("nearest-untrusted-hop-wins", ("10.0.0.1", "198.51.100.1, 192.0.2.4, 10.0.0.2"),
     "192.0.2.4", "walk-left", ("for hop in reversed(hops):", "if not _is_trusted_proxy(hop):")),
    ("malformed-hop-uses-direct-peer", ("10.0.0.1", "not-an-ip"), "10.0.0.1", "keep-invalid",
     ("hop = hop if _unmapped_ip(hop) else client_host", "return _rate_limit_bucket_key(hop)")),
    ("malformed-hop-stops-chain", ("10.0.0.1", "192.0.2.4, invalid, 10.0.0.2"), "10.0.0.1", "keep-invalid",
     ("if not _is_trusted_proxy(hop):", "hop = hop if _unmapped_ip(hop) else client_host")),
    ("control-containing-hop-uses-direct-peer", ("10.0.0.1", "invalid\tliteral"), "10.0.0.1", "keep-invalid",
     ("for hop in reversed(hops):", "hop = hop if _unmapped_ip(hop) else client_host",
      "return _rate_limit_bucket_key(hop)")),
    ("mapped-ip-collapses-into-ipv4", ("10.0.0.1", "::ffff:192.0.2.4"), "192.0.2.4", "keep-spelling",
     ("_unmapped_ipv4_host(hop.strip())", "return _rate_limit_bucket_key(hop)")),
    ("trusted-only-chain-uses-origin", ("10.0.0.1", "10.0.0.1, 10.0.0.2"), "10.0.0.1", "last-trusted",
     ("for hop in reversed(hops):", "return _rate_limit_bucket_key(hops[0])")),
)


@dataclass(frozen=True)
class Window:
    attempts: tuple[int, ...] = ()
    now: int = 0
    blocked_until: int = 0
    response: int = 0


def limiter_step(state, action, mutation):
    if action == "advance past the window":
        return replace(state, now=2)
    if action == "shared Redis unavailable":
        return replace(state, response=200 if mutation == "local-fallback" else 503)
    if state.now < state.blocked_until and mutation != "ignore-lockout":
        return replace(state, response=429)
    live = tuple(t for t in state.attempts if t > state.now - 2 or mutation == "keep-expired")
    if len(live) >= 2 and mutation != "ignore-cap":
        return replace(state, attempts=live, blocked_until=state.now + 3, response=429)
    attempts = live if mutation == "skip-reservation" else live + (state.now,)
    return replace(state, attempts=attempts, response=200)


LIMITER_CASES = (
    ("in-window-reservations-accumulate", ("reserve", "reserve"), Window((0, 0), response=200),
     "skip-reservation", ("redis.call('ZADD', attempts_key, now, member)", "return 0")),
    ("threshold-rejects-before-reserving", ("reserve", "reserve", "reserve"),
     Window((0, 0), blocked_until=3, response=429), "ignore-cap",
     ("redis.call('ZCARD', attempts_key) >= max_attempts", "return 2")),
    ("window-trims-cutoff-inclusively", ("reserve", "reserve", "advance past the window", "reserve"),
     Window((2,), now=2, response=200), "keep-expired",
     ("local cutoff = now - window", "redis.call('ZREMRANGEBYSCORE', attempts_key, '-inf', cutoff)")),
    ("fallback-reserves-in-same-lock", ("reserve", "reserve"), Window((0, 0), response=200),
     "skip-reservation", ("with _fallback_state_lock:", "_fallback_reject_when_full_locked(keys, now)", "_attempts[key].append(member)")),
    ("fallback-lockout-denies-before-trim", ("reserve", "reserve", "reserve", "advance past the window", "reserve"),
     Window((0, 0), now=2, blocked_until=3, response=429), "ignore-lockout",
     ("def _fallback_prepare_window_locked(", "if now < _blocked_until.get(key, 0.0):")),
    ("required-redis-fails-closed", ("shared Redis unavailable",), Window(response=503), "local-fallback",
     ("async def _check_rate_limit_async(", "if _shared_rate_limit_required():", "_raise_shared_rate_limit_unavailable()")),
)


@dataclass(frozen=True)
class Batch:
    requested: tuple[str, ...]
    committed: tuple[str, ...] = ()
    staged: tuple[str, ...] = ()
    response: tuple[str, ...] = ()
    broadcast: tuple[str, ...] = ()


def batch_step(state, action, mutation):
    if action == "claim in lock order":
        order = tuple(dict.fromkeys(state.requested))
        if mutation != "input-lock-order":
            order = tuple(sorted(order))
        return replace(state, staged=order)
    if action == "later claim fails":
        return replace(state, committed=state.staged if mutation == "partial-commit" else (), staged=())
    if action == "commit":
        return replace(state, committed=state.staged)
    if action == "return and broadcast":
        order = state.committed if mutation == "sorted-response" else tuple(
            item for item in dict.fromkeys(state.requested) if item in state.committed
        )
        return replace(state, response=order, broadcast=order)
    raise ValueError(action)


BATCH_CASES = (
    ("batch-lock-order-is-room-then-approval", ("claim in lock order",),
     Batch(("B/1", "A/2"), staged=("A/2", "B/1")), "input-lock-order",
     ("room_by_id = ", "process_ids = sorted(ordered_ids, key=lambda aid: (room_by_id[aid], aid))")),
    ("later-failure-rolls-back-earlier-claim", ("claim in lock order", "later claim fails"),
     Batch(("B/1", "A/2")), "partial-commit",
     ("result = await decide_approval(", "commit=False,", "except Exception:", "await db.rollback()")),
    ("batch-output-keeps-deduplicated-input-order", ("claim in lock order", "commit", "return and broadcast"),
     Batch(("B/1", "A/2", "B/1"), ("A/2", "B/1"), ("A/2", "B/1"), ("B/1", "A/2"), ("B/1", "A/2")),
     "sorted-response", ("ordered_ids = list(dict.fromkeys(str(a) for a in approval_ids))",
                         "for approval_id in ordered_ids:", "return [results_by_id[aid] for aid in ordered_ids]")),
)


@dataclass(frozen=True)
class ApprovalWrite:
    permissions: tuple[tuple[str, str, str], ...]
    room: str = "approval-room"
    actor: str = "decider"
    status: str = "pending"
    writes: int = 0
    result: str = ""


def decision_step(state, action, mutation):
    if action == "another reviewer rejects under the lock":
        return replace(state, status="rejected", writes=1)
    fresh = next((
        role for room, user, role in state.permissions
        if (room == state.room or mutation == "drop-room")
        and (user == state.actor or mutation == "drop-user")
    ), None)
    if fresh not in ("owner", "member"):
        return replace(state, result="permission denied")
    if state.status != "pending" and mutation != "overwrite-terminal":
        return replace(state, result="idempotent" if state.status == action else "decision conflict")
    return replace(state, status=action, writes=state.writes + 1, result="claimed")


def approval_write_cases():
    for field, permissions, fragment in (
        ("room", (("other-room", "decider", "owner"),),
         ".join(room_cte, RoomPermission.room_id == room_cte.c.id)"),
        ("user", (("approval-room", "other-user", "owner"),),
         ".where(RoomPermission.user_id == decider_id)"),
    ):
        initial = ApprovalWrite(permissions)
        yield observation(
            f"merged-read-binds-permission-to-{field}", APPROVAL_SERVICE,
            ("permission_cte = (", fragment, ".with_for_update(of=RoomPermission)"),
            initial, replace(initial, result="permission denied"),
            lambda state, action, broken, mutant=f"drop-{field}": decision_step(
                state, action, mutant if broken else None
            ),
            actions=("approved",),
        )
    initial = ApprovalWrite((("approval-room", "decider", "owner"),))
    for decision, result in (("approved", "decision conflict"), ("rejected", "idempotent")):
        yield observation(
            f"merged-read-after-terminal-{decision}", APPROVAL_SERVICE,
            ('if approval.status == decision:', "raise ApprovalDecisionConflict(",
             'if approval.status != "pending":', "return terminal_or_conflict()"),
            initial, replace(initial, status="rejected", writes=1, result=result),
            lambda state, action, broken: decision_step(
                state, action, "overwrite-terminal" if broken else None
            ),
            actions=("another reviewer rejects under the lock", decision),
        )


def transition_cases():
    yield from approval_write_cases()
    for name, request, expected, mutation, fragments in PROXY_CASES:
        yield observation(name, PROXY, fragments, request, expected,
                          lambda value, _, broken, mutant=mutation: proxy_key(value, mutant if broken else None),
                          actions=("resolve proxy chain into bucket",))
    for name, actions, expected, mutation, fragments in LIMITER_CASES:
        yield observation(name, LIMITER, fragments, Window(), expected,
                          lambda value, event, broken, mutant=mutation: limiter_step(value, event, mutant if broken else None),
                          actions=actions)
    for name, actions, expected, mutation, fragments in BATCH_CASES:
        yield observation(name, APPROVAL_SERVICE, fragments, Batch(expected.requested), expected,
                          lambda value, event, broken, mutant=mutation: batch_step(value, event, mutant if broken else None),
                          actions=actions)


def source_cases():
    groups = defaultdict(list)
    for policy, _, _, case in guard_cases():
        groups[policy.path].append(case)
    for transition in transition_cases():
        groups[transition.path].append(transition.source)
    return groups


SOURCE_CASES = source_cases()


def run_checks(*, mutate: bool = False):
    return [
        *(run_policy(policy, guard, value, case, mutate=mutate)
          for policy, guard, value, case in guard_cases()),
        *(case.run(MODEL, mutate=mutate) for case in transition_cases()),
    ]
