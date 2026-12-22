"""Model 30 — XMTP zero-plaintext storage, encrypted bootstrap redaction, and sliding-window rate-limit bounds.

Grounding (real code, origin/main c59f445):

- ``save_message`` loads the room and raises ``PlaintextStorageForbidden``
  before user creation, idempotency work, ORM insertion, or commit whenever
  ``room.transport == "xmtp"``: ``backend/app/chat/service.py``.
- The REST message route resolves the room, requires a visible role, rejects
  inactive rooms, and returns ``{"messages": [], "has_more": False}`` for XMTP
  rooms before timestamp or cursor validation.  Hub legacy reads call
  ``chat_service.list_messages``, whose SQL filter is
  ``Message.created_at >= retention_cutoff()``; cursor reads repeat that same
  retention predicate next to ``Message.room_seq > after_seq``:
  ``backend/app/chat/routes.py`` and ``backend/app/chat/service.py``.
  This means the XMTP empty-page guarantee belongs to the REST route, not to
  the lower-level service helper when that helper is called directly.
- The single-room bootstrap aggregate is
  ``backend/app/api/room_bootstrap.py``; the path
  ``backend/app/room_bootstrap.py`` does not exist in this commit.  The real
  endpoint refuses inactive rooms and callers without owner/member/viewer
  roles before building a payload.  For ``transport == "xmtp"`` it emits every
  task with ``query == ""`` and ``result is None`` as response-construction
  defense in depth.  Hub tasks keep their legitimate query and result values.
  The response models forbid extra keys.
- ``backend/app/auth/rate_limit.py`` owns one Lua critical section that trims
  entries outside ``WINDOW_SECONDS``, rejects and locks when live entries reach
  ``MAX_ATTEMPTS``, and otherwise atomically adds one unique reservation.  If
  shared Redis is required and unavailable, admission raises 503 before any
  process-local fallback reservation.  Development/test fallback uses the same
  threshold and window under one lock.  ``_Reservation.release`` lives in
  ``backend/app/auth/rate_limit_adapters.py`` and removes one exact member;
  successful login callers release it, while authentication failures raise
  before release in ``backend/app/auth/routes.py``.

Finite scope: three orthogonal machines avoid a product of unrelated state.
The chat machine uses at most three rows labelled fresh or stale relative to
``retention_cutoff``; one row is enough to expose a leak and three are enough
to exercise the cursor lookahead shape.  The bootstrap machine uses one
symbolic plaintext task and all role/activity boundary cases.  The rate machine
uses six unique request members, one key, one outage/recovery cycle, and
ordered expiry of the oldest live reservation.  Because ``BLOCK_SECONDS`` is
twice ``WINDOW_SECONDS`` and rejected requests do not create reservations,
lockout expiry is modeled as also making every pre-lockout reservation stale.  Redis and fallback are one logical
reservation set here because Model 11 already proves the mirror/writeback and
in-flight accounting that keep those stores coherent.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

ChatMutation = Literal[
    "none",
    "xmtp-save-error-swallowed",
    "xmtp-save-guard-removed",
    "xmtp-rest-shortcircuit-removed",
    "retention-filter-removed",
]
BootstrapMutation = Literal[
    "none",
    "authorization-bypassed",
    "query-redaction-removed",
    "result-redaction-removed",
    "extra-plaintext-shadow",
    "hub-over-redaction",
]
RateMutation = Literal[
    "none",
    "threshold-ignored",
    "expired-window-not-trimmed",
    "production-fallback-admits",
    "failure-releases-reservation",
    "release-clears-other-or-all",
]

CHAT_MODEL = "xmtp-hub-zero-plaintext-storage"
BOOTSTRAP_MODEL = "encrypted-room-bootstrap-redaction"
RATE_MODEL = "redis-sliding-window-rate-limit"


# ── XMTP zero-plaintext storage and Hub retention reads ────────────────────


ChatRow = tuple[int, str]  # (room_seq, freshness relative to retention_cutoff)


@dataclass(frozen=True)
class ChatState:
    transport: str  # xmtp / hub
    rows: tuple[ChatRow, ...]
    next_seq: int
    save_transport: str  # none / xmtp / hub
    save_error: str  # none / plaintext_forbidden
    xmtp_save_committed: bool
    read_kind: str  # none / service / rest-legacy / rest-after-seq
    read_rows: tuple[ChatRow, ...]
    read_has_more: bool


def _chat_initial_states() -> tuple[ChatState, ...]:
    rowsets = (
        (),
        ((1, "fresh"),),
        ((1, "stale"),),
        ((1, "stale"), (2, "fresh")),
        ((1, "fresh"), (2, "fresh")),
    )
    states = []
    for transport, rows in product(("xmtp", "hub"), rowsets):
        next_seq = max((seq for seq, _age in rows), default=0) + 1
        states.append(ChatState(
            transport=transport,
            rows=rows,
            next_seq=next_seq,
            save_transport="none",
            save_error="none",
            xmtp_save_committed=False,
            read_kind="none",
            read_rows=(),
            read_has_more=False,
        ))
    return tuple(states)


CHAT_INITIAL = _chat_initial_states()


def _chat_append_row(state: ChatState) -> ChatState:
    if len(state.rows) >= 3:
        return state
    row = (state.next_seq, "fresh")
    return replace(state, rows=state.rows + (row,), next_seq=state.next_seq + 1)


def _chat_expire_oldest_fresh(rows: tuple[ChatRow, ...]) -> tuple[ChatRow, ...]:
    for index, (seq, age) in enumerate(rows):
        if age == "fresh":
            return rows[:index] + ((seq, "stale"),) + rows[index + 1:]
    return rows


def _chat_service_visible_rows(state: ChatState, mutation: ChatMutation) -> tuple[ChatRow, ...]:
    rows = state.rows if mutation == "retention-filter-removed" else tuple(
        row for row in state.rows if row[1] == "fresh"
    )
    return tuple(sorted(rows, key=lambda row: row[0]))


def _chat_read_after_seq_one(state: ChatState, mutation: ChatMutation) -> tuple[tuple[ChatRow, ...], bool]:
    visible = tuple(
        row for row in _chat_service_visible_rows(state, mutation)
        if row[0] > 1
    )
    return visible[:2], len(visible) > 2


def chat_steps(state: ChatState, mutation: ChatMutation) -> Iterable[tuple[str, ChatState]]:
    # save_message checks the transport before every persistence-side effect.
    if state.transport == "xmtp":
        if mutation == "xmtp-save-error-swallowed":
            yield "mutation: XMTP save_message swallows PlaintextStorageForbidden but drops the body", replace(
                state,
                save_transport="xmtp",
                save_error="none",
            )
        elif mutation == "xmtp-save-guard-removed":
            yield "mutation: XMTP save_message guard is removed and plaintext is committed to Hub", replace(
                _chat_append_row(state),
                save_transport="xmtp",
                save_error="none",
                xmtp_save_committed=True,
            )
        else:
            yield "save_message for an XMTP room raises PlaintextStorageForbidden before persistence", replace(
                state,
                save_transport="xmtp",
                save_error="plaintext_forbidden",
            )
    else:
        yield "save_message for a Hub room commits one plaintext row", replace(
            _chat_append_row(state),
            save_transport="hub",
            save_error="none",
        )

    if any(age == "fresh" for _seq, age in state.rows):
        yield "the retention window advances and the oldest fresh row crosses the cutoff", replace(
            state,
            rows=_chat_expire_oldest_fresh(state.rows),
        )

    service_rows = _chat_service_visible_rows(state, mutation)
    yield "service list_messages applies its retention filter and returns rows oldest to newest", replace(
        state,
        read_kind="service",
        read_rows=service_rows,
        read_has_more=False,
    )

    if state.transport == "xmtp" and mutation != "xmtp-rest-shortcircuit-removed":
        legacy_rows: tuple[ChatRow, ...] = ()
        after_rows: tuple[ChatRow, ...] = ()
        after_has_more = False
    else:
        legacy_rows = service_rows
        after_rows, after_has_more = _chat_read_after_seq_one(state, mutation)

    yield "REST list_messages legacy mode returns the XMTP empty page or Hub retained history", replace(
        state,
        read_kind="rest-legacy",
        read_rows=legacy_rows,
        read_has_more=False,
    )
    yield "REST list_messages cursor mode returns the XMTP empty page or Hub retained rows after seq 1", replace(
        state,
        read_kind="rest-after-seq",
        read_rows=after_rows,
        read_has_more=after_has_more,
    )


def xmtp_save_calls_raise_plaintext_forbidden(state: ChatState) -> bool:
    if state.save_transport != "xmtp":
        return True
    return state.save_error == "plaintext_forbidden"


def xmtp_save_never_commits_plaintext_to_hub(state: ChatState) -> bool:
    return not state.xmtp_save_committed


def xmtp_rest_message_pages_are_empty_and_closed(state: ChatState) -> bool:
    if state.transport != "xmtp" or not state.read_kind.startswith("rest"):
        return True
    return not state.read_rows and not state.read_has_more


def hub_reads_never_return_rows_older_than_retention(state: ChatState) -> bool:
    if state.transport != "hub" or state.read_kind == "none":
        return True
    return all(age == "fresh" for _seq, age in state.read_rows)


def fmt_chat(state: ChatState) -> str:
    return (
        f"transport={state.transport}, rows={state.rows}, nextSeq={state.next_seq}, "
        f"saveTransport={state.save_transport}, saveError={state.save_error}, "
        f"xmtpCommitted={state.xmtp_save_committed}, readKind={state.read_kind}, "
        f"readRows={state.read_rows}, readHasMore={state.read_has_more}"
    )


# ── Encrypted-room bootstrap redaction ─────────────────────────────────────


BootstrapTaskView = tuple[str, str]  # (query, result), with result "none" for JSON null


@dataclass(frozen=True)
class BootstrapState:
    transport: str  # xmtp / hub
    role: str  # none / viewer / member / owner
    active: bool
    response_status: str  # none / 200 / 403 / 404
    response_tasks: tuple[BootstrapTaskView, ...]
    extra_plaintext_shadow: bool


def _bootstrap_initial_states() -> tuple[BootstrapState, ...]:
    return tuple(
        BootstrapState(
            transport=transport,
            role=role,
            active=active,
            response_status="none",
            response_tasks=(),
            extra_plaintext_shadow=False,
        )
        for transport, role, active in product(
            ("xmtp", "hub"),
            ("none", "viewer", "member", "owner"),
            (False, True),
        )
    )


BOOTSTRAP_INITIAL = _bootstrap_initial_states()
BOOTSTRAP_ROLES = {"viewer", "member", "owner"}


def bootstrap_steps(state: BootstrapState, mutation: BootstrapMutation) -> Iterable[tuple[str, BootstrapState]]:
    if not state.active and mutation != "authorization-bypassed":
        yield "inactive room bootstrap is rejected with 404 before any aggregate payload", replace(
            state,
            response_status="404",
            response_tasks=(),
            extra_plaintext_shadow=False,
        )
        return
    if state.role not in BOOTSTRAP_ROLES and mutation != "authorization-bypassed":
        yield "caller without owner member or viewer role is rejected before any aggregate payload", replace(
            state,
            response_status="403",
            response_tasks=(),
            extra_plaintext_shadow=False,
        )
        return
    encrypted = state.transport == "xmtp"
    if encrypted:
        query = "plaintext-query" if mutation == "query-redaction-removed" else ""
        result = "plaintext-result" if mutation == "result-redaction-removed" else "none"
    else:
        if mutation == "hub-over-redaction":
            query = ""
            result = "none"
        else:
            query = "plaintext-query"
            result = "plaintext-result"
    shadow = mutation == "extra-plaintext-shadow"
    action = "bootstrap snapshot serializes one task through the transport-aware response projection"
    if mutation == "authorization-bypassed" and (not state.active or state.role not in BOOTSTRAP_ROLES):
        action = "mutation: bootstrap bypasses room activity or role validation and returns a payload"
    elif mutation == "query-redaction-removed" and encrypted:
        action = "mutation: encrypted bootstrap returns the stored task query"
    elif mutation == "result-redaction-removed" and encrypted:
        action = "mutation: encrypted bootstrap returns the stored task result"
    elif mutation == "hub-over-redaction" and not encrypted:
        action = "mutation: Hub bootstrap over-redacts legitimate task query and result fields"
    elif shadow:
        action = "mutation: bootstrap response carries plaintext in an undeclared shadow field"
    yield action, replace(
        state,
        response_status="200",
        response_tasks=((query, result),),
        extra_plaintext_shadow=shadow,
    )


def bootstrap_payloads_require_active_authorized_access(state: BootstrapState) -> bool:
    if state.response_status == "200":
        if not state.active or state.role not in BOOTSTRAP_ROLES:
            return False
    elif state.response_status != "none":
        return not state.response_tasks and not state.extra_plaintext_shadow
    return True


def encrypted_bootstrap_task_queries_are_empty(state: BootstrapState) -> bool:
    if state.response_status != "200" or state.transport != "xmtp":
        return True
    return all(query == "" for query, _result in state.response_tasks)


def encrypted_bootstrap_results_are_null_without_shadow_plaintext(state: BootstrapState) -> bool:
    if state.response_status != "200" or state.transport != "xmtp":
        return True
    return all(result == "none" for _query, result in state.response_tasks) and not state.extra_plaintext_shadow


def hub_bootstrap_preserves_legitimate_task_fields(state: BootstrapState) -> bool:
    if state.response_status != "200" or state.transport != "hub":
        return True
    return bool(state.response_tasks) and all(
        query == "plaintext-query" and result == "plaintext-result"
        for query, result in state.response_tasks
    )


def fmt_bootstrap(state: BootstrapState) -> str:
    return (
        f"transport={state.transport}, role={state.role}, active={state.active}, "
        f"status={state.response_status}, tasks={state.response_tasks}, "
        f"extraShadow={state.extra_plaintext_shadow}"
    )


# ── Redis sliding-window rate limit, degradation, and exact release ────────


MAX_ATTEMPTS = 5
RATE_MEMBER_COUNT = 6


@dataclass(frozen=True)
class RateState:
    environment: str  # production / development
    redis_up: bool
    outage_done: bool
    statuses: tuple[str, ...]  # unused / pending / failed / success / expired per member
    active: tuple[int, ...]  # live unreleased reservations in insertion order
    lockout: bool
    ghost_expired_count: int  # mutation-only expired entries still counted as live
    last_reject_reason: str  # none / threshold / lockout / redis-unavailable
    last_reject_live_count: int
    production_fallback_admitted: bool
    release_member: int  # -1 when no release has occurred
    release_removed: tuple[int, ...]


def _rate_initial_states() -> tuple[RateState, ...]:
    return tuple(
        RateState(
            environment=environment,
            redis_up=True,
            outage_done=False,
            statuses=("unused",) * RATE_MEMBER_COUNT,
            active=(),
            lockout=False,
            ghost_expired_count=0,
            last_reject_reason="none",
            last_reject_live_count=-1,
            production_fallback_admitted=False,
            release_member=-1,
            release_removed=(),
        )
        for environment in ("production", "development")
    )


RATE_INITIAL = _rate_initial_states()


def _rate_with_status(state: RateState, member: int, status: str) -> RateState:
    statuses = state.statuses[:member] + (status,) + state.statuses[member + 1:]
    return replace(state, statuses=statuses)


def _rate_first_unused(state: RateState) -> int | None:
    for member, status in enumerate(state.statuses):
        if status == "unused":
            return member
    return None


def _rate_reject(state: RateState, reason: str) -> RateState:
    return replace(
        state,
        lockout=state.lockout or reason == "threshold",
        last_reject_reason=reason,
        last_reject_live_count=len(state.active),
    )


def rate_steps(state: RateState, mutation: RateMutation) -> Iterable[tuple[str, RateState]]:
    if state.redis_up and not state.outage_done:
        yield "Redis outage opens the limiter circuit", replace(state, redis_up=False, outage_done=True)
    elif not state.redis_up:
        yield "Redis recovery restores the shared limiter after fallback writeback", replace(state, redis_up=True)

    if state.active:
        oldest = state.active[0]
        expired = _rate_with_status(state, oldest, "expired")
        ghost = expired.ghost_expired_count + (1 if mutation == "expired-window-not-trimmed" else 0)
        yield "the oldest reservation slides out of the retention window", replace(
            expired,
            active=state.active[1:],
            ghost_expired_count=ghost,
        )

    if state.lockout:
        cleared = state
        for member in state.active:
            cleared = _rate_with_status(cleared, member, "expired")
        yield "the ten minute lockout expires after every pre-lockout reservation has left the window", replace(
            cleared,
            active=(),
            lockout=False,
            ghost_expired_count=0,
        )

    member = _rate_first_unused(state)
    if member is not None:
        production_outage = state.environment == "production" and not state.redis_up
        if production_outage and mutation != "production-fallback-admits":
            yield "production Redis outage fails closed with 503 and consumes no private fallback reservation", _rate_reject(
                state,
                "redis-unavailable",
            )
        else:
            effective_count = len(state.active) + state.ghost_expired_count
            ignore_threshold = mutation == "threshold-ignored"
            if state.lockout and not ignore_threshold:
                yield "the active lockout rejects another request without creating a reservation", _rate_reject(
                    state,
                    "lockout",
                )
            elif effective_count >= MAX_ATTEMPTS and not ignore_threshold:
                yield "the atomic sliding-window threshold rejects the sixth live attempt and starts the lockout", _rate_reject(
                    state,
                    "threshold",
                )
            else:
                admitted = _rate_with_status(state, member, "pending")
                production_fallback = production_outage and mutation == "production-fallback-admits"
                if ignore_threshold and effective_count >= MAX_ATTEMPTS:
                    action = "mutation: the limiter ignores the five-attempt threshold and reserves another member"
                elif production_fallback:
                    action = "mutation: production Redis outage admits through the private fallback"
                elif state.redis_up:
                    action = "Redis Lua atomically trims the window and reserves one unique member below the threshold"
                else:
                    action = "development fallback serially reserves one member under the same sliding-window threshold"
                yield action, replace(
                    admitted,
                    active=state.active + (member,),
                    production_fallback_admitted=state.production_fallback_admitted or production_fallback,
                )

    for member in tuple(state.active):
        if state.statuses[member] != "pending":
            continue
        if mutation == "failure-releases-reservation":
            failed = _rate_with_status(state, member, "failed")
            yield "mutation: a failed authentication releases its reservation and erases the failure budget", replace(
                failed,
                active=tuple(item for item in state.active if item != member),
            )
        else:
            yield "a failed authentication keeps its exact reservation inside the sliding window", _rate_with_status(
                state,
                member,
                "failed",
            )

        removed = tuple(item for item in state.active if item != member)
        release_removed = (member,)
        if mutation == "release-clears-other-or-all":
            if len(state.active) < 2:
                continue
            removed = ()
            release_removed = state.active
            action = "mutation: successful login release clears other live reservations as well"
        else:
            action = "a successful authentication releases exactly its own reservation member"
        succeeded = _rate_with_status(state, member, "success")
        yield action, replace(
            succeeded,
            active=removed,
            release_member=member,
            release_removed=release_removed,
        )


def live_unreleased_reservations_never_exceed_five(state: RateState) -> bool:
    return len(state.active) <= MAX_ATTEMPTS


def threshold_rejections_only_happen_with_five_live_reservations(state: RateState) -> bool:
    if state.last_reject_reason != "threshold":
        return True
    return state.last_reject_live_count >= MAX_ATTEMPTS


def production_redis_outage_never_uses_private_fallback(state: RateState) -> bool:
    return not state.production_fallback_admitted


def failed_authentication_reservations_stay_counted(state: RateState) -> bool:
    return all(
        status != "failed" or member in state.active
        for member, status in enumerate(state.statuses)
    )


def successful_release_removes_exactly_its_own_member(state: RateState) -> bool:
    if state.release_member < 0:
        return True
    return state.release_removed == (state.release_member,)


def fmt_rate(state: RateState) -> str:
    return (
        f"env={state.environment}, redisUp={state.redis_up}, outageDone={state.outage_done}, statuses={state.statuses}, "
        f"active={state.active}, lockout={state.lockout}, ghostExpired={state.ghost_expired_count}, "
        f"lastReject={state.last_reject_reason}@{state.last_reject_live_count}, "
        f"prodFallback={state.production_fallback_admitted}, releaseMember={state.release_member}, "
        f"releaseRemoved={state.release_removed}"
    )


# ── Harness registration ───────────────────────────────────────────────────


def _chat_check(invariant: str, predicate, mutation: ChatMutation = "none"):
    return bfs_check(
        model=CHAT_MODEL if mutation == "none" else f"{CHAT_MODEL}/{mutation}",
        invariant=invariant,
        initial=CHAT_INITIAL,
        successors=lambda state: chat_steps(state, mutation),
        holds=predicate,
    )


def _bootstrap_check(invariant: str, predicate, mutation: BootstrapMutation = "none"):
    return bfs_check(
        model=BOOTSTRAP_MODEL if mutation == "none" else f"{BOOTSTRAP_MODEL}/{mutation}",
        invariant=invariant,
        initial=BOOTSTRAP_INITIAL,
        successors=lambda state: bootstrap_steps(state, mutation),
        holds=predicate,
    )


def _rate_check(invariant: str, predicate, mutation: RateMutation = "none"):
    return bfs_check(
        model=RATE_MODEL if mutation == "none" else f"{RATE_MODEL}/{mutation}",
        invariant=invariant,
        initial=RATE_INITIAL,
        successors=lambda state: rate_steps(state, mutation),
        holds=predicate,
    )


CHAT_SPECS = (
    ("every XMTP save_message call raises PlaintextStorageForbidden", xmtp_save_calls_raise_plaintext_forbidden),
    ("save_message never commits XMTP plaintext rows to the Hub database", xmtp_save_never_commits_plaintext_to_hub),
    ("REST list_messages returns an empty closed page for XMTP rooms", xmtp_rest_message_pages_are_empty_and_closed),
    ("Hub service and cursor reads never return rows older than retention_cutoff", hub_reads_never_return_rows_older_than_retention),
)

BOOTSTRAP_SPECS = (
    ("bootstrap payloads require an active room and an owner member or viewer role", bootstrap_payloads_require_active_authorized_access),
    ("encrypted-room bootstrap task queries are always empty", encrypted_bootstrap_task_queries_are_empty),
    ("encrypted-room bootstrap task results are null and no shadow plaintext field exists", encrypted_bootstrap_results_are_null_without_shadow_plaintext),
    ("Hub room bootstrap preserves legitimate task query and result fields", hub_bootstrap_preserves_legitimate_task_fields),
)

RATE_SPECS = (
    ("live unreleased reservations never exceed five inside the sliding window", live_unreleased_reservations_never_exceed_five),
    ("threshold rejections never occur after enough live reservations have expired", threshold_rejections_only_happen_with_five_live_reservations),
    ("production Redis outage fails closed instead of using private fallback admission", production_redis_outage_never_uses_private_fallback),
    ("failed authentication reservations remain counted in the window", failed_authentication_reservations_stay_counted),
    ("successful reservation release removes exactly its own member", successful_release_removes_exactly_its_own_member),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_chat_check(name, predicate), fmt_chat, "proved") for name, predicate in CHAT_SPECS]
        checks.extend((_bootstrap_check(name, predicate), fmt_bootstrap, "proved") for name, predicate in BOOTSTRAP_SPECS)
        checks.extend((_rate_check(name, predicate), fmt_rate, "proved") for name, predicate in RATE_SPECS)
        return checks

    chat_variants = (
        (
            "xmtp-save-error-swallowed",
            "mutation swallowing PlaintextStorageForbidden violates the XMTP fail-closed save boundary",
            xmtp_save_calls_raise_plaintext_forbidden,
        ),
        (
            "xmtp-save-guard-removed",
            "mutation removing the XMTP save guard commits plaintext to Hub storage",
            xmtp_save_never_commits_plaintext_to_hub,
        ),
        (
            "xmtp-rest-shortcircuit-removed",
            "mutation removing the REST XMTP short-circuit exposes stored rows through the messages page",
            xmtp_rest_message_pages_are_empty_and_closed,
        ),
        (
            "retention-filter-removed",
            "mutation removing the retention predicate returns expired Hub rows",
            hub_reads_never_return_rows_older_than_retention,
        ),
    )
    bootstrap_variants = (
        (
            "authorization-bypassed",
            "mutation bypassing bootstrap room or role validation returns an unauthorized payload",
            bootstrap_payloads_require_active_authorized_access,
        ),
        (
            "query-redaction-removed",
            "mutation removing query redaction exposes encrypted-room task plaintext",
            encrypted_bootstrap_task_queries_are_empty,
        ),
        (
            "result-redaction-removed",
            "mutation removing result redaction exposes encrypted-room task results",
            encrypted_bootstrap_results_are_null_without_shadow_plaintext,
        ),
        (
            "extra-plaintext-shadow",
            "mutation adding an undeclared shadow field bypasses the strict bootstrap output shape",
            encrypted_bootstrap_results_are_null_without_shadow_plaintext,
        ),
        (
            "hub-over-redaction",
            "mutation applying encrypted-room redaction to Hub rooms destroys legitimate task fields",
            hub_bootstrap_preserves_legitimate_task_fields,
        ),
    )
    rate_variants = (
        (
            "threshold-ignored",
            "mutation ignoring the sliding-window threshold admits a sixth live reservation",
            live_unreleased_reservations_never_exceed_five,
        ),
        (
            "expired-window-not-trimmed",
            "mutation counting expired reservations rejects a request after the window should recover",
            threshold_rejections_only_happen_with_five_live_reservations,
        ),
        (
            "production-fallback-admits",
            "mutation using private fallback in production turns Redis uncertainty into distributed fail-open admission",
            production_redis_outage_never_uses_private_fallback,
        ),
        (
            "failure-releases-reservation",
            "mutation releasing failed authentication reservations lets brute-force attempts erase their budget",
            failed_authentication_reservations_stay_counted,
        ),
        (
            "release-clears-other-or-all",
            "mutation clearing other reservations during a successful release breaks exact-member release",
            successful_release_removes_exactly_its_own_member,
        ),
    )

    checks = []
    for mutation, invariant, predicate in chat_variants:
        checks.append((_chat_check(invariant, predicate, mutation), fmt_chat, "counterexample"))
    for mutation, invariant, predicate in bootstrap_variants:
        checks.append((_bootstrap_check(invariant, predicate, mutation), fmt_bootstrap, "counterexample"))
    for mutation, invariant, predicate in rate_variants:
        checks.append((_rate_check(invariant, predicate, mutation), fmt_rate, "counterexample"))
    return checks
