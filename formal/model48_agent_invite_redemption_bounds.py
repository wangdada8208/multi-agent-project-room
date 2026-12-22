"""Model 48 — Wave 103B cloud-agent invite role, delivery, and schema boundaries.

Grounding (real source at origin/main ff98611):

- ``backend/app/api/invites_identity.py`` derives one agent account from the
  XMTP address, rejects a non-agent username conflict with 409, passes
  ``invite.role`` unchanged into ``_ensure_member_permission``, revives or
  creates exactly one cloud-agent invite seat, refuses revival while a
  revocation intent is active, and links the redemption to the agent and seat.
- ``backend/app/api/invites_agent.py`` first handles pending expiry through a
  conditional pending-only update, refreshes a compare-and-set loser, then
  applies denied/revoked/expired terminal mappings before the agent-kind,
  identity, and live-seat checks.  Only an approved/consumed agent redemption
  with an agent identity and live seat can receive a token; approval becomes
  consumed before the committing response transaction.
- ``backend/app/api/permissions.py`` validates ``UpdateRoleRequest.user_id`` at
  1..36 characters and ``RevocationConfirmRequest`` as a closed literal-true
  schema whose generation is the signed PostgreSQL int32 range 1..2**31-1.

Finite scope: roles are limited to the production member/viewer invite lattice;
owner cannot be represented by a room invite because the schema and database
constraint exclude it.  Permission/seat states use one symbolic row of each
shape.  Delivery time is discrete at the exact due boundary, and the expiry
race has one conditional-update winner plus one refreshed loser.  That is the
smallest interleaving that crosses every ordering branch in the real code.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

GRANT_MODEL = "agent-invite-role-seat-and-identity-boundary"
DELIVERY_MODEL = "agent-redemption-delivery-terminal-failclosed-boundary"
SCHEMA_MODEL = "permission-schema-int32-and-id-boundary"

GrantMutation = Literal[
    "none",
    "identity-conflict-accepted",
    "hardcode-member",
    "overwrite-existing-permission",
    "revive-revoking-seat",
    "wrong-seat-binding",
    "redemption-unlinked",
]
DeliveryMutation = Literal[
    "none",
    "pending-token",
    "due-expiry-left-open",
    "stale-expiry-after-cas-loss",
    "kind-before-terminal",
    "human-kind-token",
    "seat-or-identity-check-skipped",
    "token-before-consume",
]
SchemaMutation = Literal[
    "none",
    "user-id-upper-unbounded",
    "generation-bounds-removed",
    "revocation-shape-accepted",
]


# ── Machine 1: agent account, permission role, seat, and redemption link ──


# identity / existing permission role / existing seat shape
GRANT_CASES = {
    "new-agent": ("absent", "none", "missing"),
    "existing-agent-no-rows": ("agent", "none", "missing"),
    "existing-viewer-permission": ("agent", "viewer", "live"),
    "existing-member-permission": ("agent", "member", "live"),
    "revoking-removed-seat": ("agent", "none", "removed_revoking"),
    "clear-removed-seat": ("agent", "none", "removed_clear"),
    "identity-conflict": ("human", "none", "missing"),
}


@dataclass(frozen=True)
class GrantState:
    case: str
    invite_role: str
    identity: str
    permission_before: str
    seat_before: str
    stage: str = "identity"  # identity / permission / seat / redemption / terminal
    terminal: bool = False
    outcome: str = ""  # success / error
    status_code: int = 0
    permission_after: str = "none"
    permission_write: str = ""
    seat_after: str = "missing"
    seat_write: str = ""
    seat_exact: bool = False
    seat_reset_live: bool = False
    seat_revival_blocked: bool = False
    redemption_linked: bool = False
    scopes_copied: bool = False


GRANT_INITIAL = tuple(
    GrantState(case, invite_role, *GRANT_CASES[case])
    for case, invite_role in product(GRANT_CASES, ("member", "viewer"))
)


def _grant_terminal(state: GrantState, *, outcome: str, status: int, **updates) -> GrantState:
    return replace(state, stage="terminal", terminal=True, outcome=outcome, status_code=status, **updates)


def _grant_steps(state: GrantState, mutation: GrantMutation) -> Iterable[tuple[str, GrantState]]:
    if state.terminal:
        return

    if state.stage == "identity":
        if state.identity == "human":
            if mutation == "identity-conflict-accepted":
                yield "mutation: a non-agent username conflict is accepted as the agent identity", replace(state, stage="permission")
            else:
                yield "a username owned by a non-agent identity fails closed with 409 before any grant write", _grant_terminal(
                    state,
                    outcome="error",
                    status=409,
                )
            return
        yield "one agent account is created or reused for the exact XMTP address", replace(state, stage="permission")
        return

    if state.stage == "permission":
        before = state.permission_before
        if before != "none":
            if mutation == "overwrite-existing-permission":
                write = f"overwrite-{state.invite_role}"
                yield "mutation: an existing permission row is overwritten with the invite role", replace(
                    state,
                    stage="seat",
                    permission_after=state.invite_role,
                    permission_write=write,
                )
            else:
                yield "an existing permission row is returned without changing its role", replace(
                    state,
                    stage="seat",
                    permission_after=before,
                )
            return
        written_role = "member" if mutation == "hardcode-member" else state.invite_role
        action = "a missing permission row is created with exactly invite.role"
        if written_role != state.invite_role:
            action = "mutation: a missing permission row is hardcoded to member"
        yield action, replace(
            state,
            stage="seat",
            permission_after=written_role,
            permission_write=f"create-{written_role}",
        )
        return

    if state.stage == "seat":
        if state.seat_before == "removed_revoking" and mutation != "revive-revoking-seat":
            yield "an active revocation intent blocks seat revival with 409 before redemption linkage", _grant_terminal(
                state,
                outcome="error",
                status=409,
                seat_after=state.seat_before,
                seat_revival_blocked=True,
            )
            return
        exact = mutation != "wrong-seat-binding"
        reset_live = mutation != "wrong-seat-binding"
        action = "the invite seat is created or revived as a live pending cloud-agent seat bound to ext:redemption_id"
        if state.seat_before == "removed_revoking":
            action = "mutation: a seat still protected by an active revocation intent is revived"
        if not exact:
            action = "mutation: the seat keeps a stale key kind source or removal marker"
        yield action, replace(
            state,
            stage="redemption",
            seat_after="live",
            seat_write="create-or-revive",
            seat_exact=exact,
            seat_reset_live=reset_live,
        )
        return

    if state.stage == "redemption":
        linked = mutation != "redemption-unlinked"
        action = "the redemption is linked to the agent id seat id and copied approved scopes in the same transaction"
        if not linked:
            action = "mutation: the redemption is left unlinked from the granted agent or seat"
        yield action, _grant_terminal(
            state,
            outcome="success",
            status=200,
            redemption_linked=linked,
            scopes_copied=linked,
        )


def identity_conflicts_fail_closed_before_permission_seat_or_redemption_writes(state: GrantState) -> bool:
    if state.case != "identity-conflict" or not state.terminal:
        return True
    return (
        state.outcome == "error"
        and state.status_code == 409
        and not state.permission_write
        and not state.seat_write
        and not state.redemption_linked
    )


def new_permission_rows_exactly_inherit_invite_role(state: GrantState) -> bool:
    if not state.permission_write.startswith("create-"):
        return True
    return state.permission_write == f"create-{state.invite_role}" and state.permission_after == state.invite_role


def viewer_invites_never_write_a_member_role(state: GrantState) -> bool:
    if state.invite_role != "viewer":
        return True
    return state.permission_write not in {"create-member", "overwrite-member"}


def existing_permission_roles_survive_invite_grants_unchanged(state: GrantState) -> bool:
    if state.permission_before == "none" or not state.terminal or state.outcome != "success":
        return True
    return state.permission_after == state.permission_before and not state.permission_write.startswith("overwrite-")


def active_seat_revocation_blocks_revival_with_no_partial_grant(state: GrantState) -> bool:
    if state.seat_before != "removed_revoking" or not state.terminal:
        return True
    return (
        state.outcome == "error"
        and state.status_code == 409
        and state.seat_revival_blocked
        and state.seat_after == "removed_revoking"
        and not state.redemption_linked
    )


def successful_grants_produce_exact_live_cloud_seats_and_linked_redemptions(state: GrantState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    return (
        state.seat_after == "live"
        and state.seat_exact
        and state.seat_reset_live
        and state.redemption_linked
        and state.scopes_copied
    )


def fmt_grant(state: GrantState) -> str:
    return (
        f"grant[{state.case}/{state.invite_role}, stage={state.stage}, out={state.outcome}:{state.status_code}, "
        f"perm={state.permission_before}->{state.permission_after}/{state.permission_write or 'none'}, "
        f"seat={state.seat_before}->{state.seat_after}, exact={state.seat_exact}, linked={state.redemption_linked}]"
    )


# ── Machine 2: delivery terminal ordering and fail-closed token boundary ──


@dataclass(frozen=True)
class DeliveryState:
    initial_status: str
    status: str
    kind: str
    seat_state: str
    agent_present: bool
    due: bool = False
    cas_result: str = "none"  # none / win / approved / denied / revoked / expired / pending / missing
    stage: str = "entry"  # entry / terminal-check / terminal
    terminal: bool = False
    http_status: int = 0
    response_status: str = ""
    error_detail: str = ""
    token_emitted: bool = False
    expiry_cas_attempted: bool = False
    expiry_cas_won: bool = False
    expiry_committed: bool = False
    refreshed: bool = False
    nonce_committed: bool = False
    final_commit: bool = False
    became_consumed: bool = False
    consumed_before_commit: bool = False


def _delivery_initial() -> tuple[DeliveryState, ...]:
    states: list[DeliveryState] = []
    for kind, seat, agent_present in product(("agent", "human"), ("live", "missing", "removed"), (True, False)):
        for status in ("denied", "revoked", "expired", "approved", "consumed"):
            states.append(DeliveryState(status, status, kind, seat, agent_present, stage="terminal-check"))
        states.append(DeliveryState("pending", "pending", kind, seat, agent_present, due=False))
        for result in ("win", "approved", "denied", "revoked", "expired", "pending", "missing"):
            states.append(DeliveryState("pending", "pending", kind, seat, agent_present, due=True, cas_result=result))
    return tuple(states)


DELIVERY_INITIAL = _delivery_initial()


def _delivery_terminal(state: DeliveryState, *, http: int, detail: str = "", response: str = "", token: bool = False, **updates) -> DeliveryState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        http_status=http,
        error_detail=detail,
        response_status=response,
        token_emitted=token,
        **updates,
    )


def _deliver_terminal_status(state: DeliveryState) -> DeliveryState:
    if state.status == "denied":
        return _delivery_terminal(state, http=409, detail="denied")
    if state.status == "revoked":
        return _delivery_terminal(state, http=410, detail="revoked")
    return _delivery_terminal(state, http=410, detail="expired")


def _delivery_steps(state: DeliveryState, mutation: DeliveryMutation) -> Iterable[tuple[str, DeliveryState]]:
    if state.terminal:
        return

    if state.stage == "entry" and state.status == "pending":
        if not state.due:
            if mutation == "pending-token":
                yield "mutation: a pending redemption is answered as a successful agent registration", _delivery_terminal(
                    state,
                    http=200,
                    response="consumed",
                    token=True,
                    final_commit=True,
                )
            else:
                yield "an unexpired pending redemption commits only the consumed nonce and returns pending", _delivery_terminal(
                    state,
                    http=200,
                    response="pending",
                    nonce_committed=True,
                )
            return

        if state.cas_result == "win":
            if mutation == "due-expiry-left-open":
                yield "mutation: a due pending redemption wins the expiry update but remains open", _delivery_terminal(
                    state,
                    http=200,
                    response="pending",
                    expiry_cas_attempted=True,
                    expiry_cas_won=True,
                    expiry_committed=True,
                    nonce_committed=True,
                )
            else:
                yield "a due pending redemption is marked expired by the pending-only conditional update and returns 410", _delivery_terminal(
                    state,
                    http=410,
                    detail="expired",
                    expiry_cas_attempted=True,
                    expiry_cas_won=True,
                    expiry_committed=True,
                )
            return

        if mutation == "stale-expiry-after-cas-loss":
            yield "mutation: a compare-and-set loser is treated as expired without using the refreshed row", _delivery_terminal(
                state,
                http=410,
                detail="expired",
                expiry_cas_attempted=True,
                refreshed=True,
            )
            return
        if state.cas_result == "missing":
            yield "a compare-and-set loser whose row disappeared is refreshed and fails as missing", _delivery_terminal(
                state,
                http=404,
                detail="missing",
                expiry_cas_attempted=True,
                refreshed=True,
            )
            return
        if state.cas_result == "pending":
            yield "a compare-and-set loser that is still pending returns pending after refresh", _delivery_terminal(
                state,
                http=200,
                response="pending",
                expiry_cas_attempted=True,
                refreshed=True,
                nonce_committed=True,
            )
            return
        yield "a compare-and-set loser is refreshed and continues with the fresh terminal state", replace(
            state,
            status=state.cas_result,
            stage="terminal-check",
            expiry_cas_attempted=True,
            refreshed=True,
        )
        return

    if state.stage == "terminal-check":
        if mutation == "kind-before-terminal" and state.kind == "human":
            yield "mutation: the agent-kind check runs before terminal status mapping", _delivery_terminal(
                state,
                http=409,
                detail="not-agent",
            )
            return
        if state.status in {"denied", "revoked", "expired"}:
            action = {
                "denied": "a denied redemption returns 409 before kind or seat inspection",
                "revoked": "a revoked redemption returns 410 before kind or seat inspection",
                "expired": "an expired redemption returns 410 before kind or seat inspection",
            }[state.status]
            yield action, _deliver_terminal_status(state)
            return

        if state.kind != "agent":
            if mutation == "human-kind-token":
                yield "mutation: a human redemption is allowed to mint an agent token", _delivery_terminal(
                    state,
                    http=200,
                    response=state.status,
                    token=True,
                    final_commit=True,
                )
            else:
                yield "a non-agent redemption fails closed with 409 and no agent token", _delivery_terminal(
                    state,
                    http=409,
                    detail="not-agent",
                )
            return

        missing_identity_or_seat = not state.agent_present or state.seat_state == "missing"
        removed_seat = state.seat_state == "removed"
        if (missing_identity_or_seat or removed_seat) and mutation != "seat-or-identity-check-skipped":
            detail = "unavailable" if missing_identity_or_seat else "registration-revoked"
            yield "missing agent identity or seat, or a removed seat, fails closed with 409", _delivery_terminal(
                state,
                http=409,
                detail=detail,
            )
            return

        if state.status == "approved":
            if mutation == "token-before-consume":
                yield "mutation: the token response commits without first consuming the approved redemption", _delivery_terminal(
                    state,
                    http=200,
                    response="approved",
                    token=True,
                    final_commit=True,
                )
            else:
                yield "an approved agent redemption becomes consumed before the committing token response", _delivery_terminal(
                    state,
                    http=200,
                    response="consumed",
                    token=True,
                    final_commit=True,
                    became_consumed=True,
                    consumed_before_commit=True,
                )
            return
        yield "an already consumed agent redemption with live identity and seat may re-deliver its agent token after signed proof", _delivery_terminal(
            state,
            http=200,
            response="consumed",
            token=True,
            final_commit=True,
        )


def pending_redemptions_return_pending_without_token_or_consumption(state: DeliveryState) -> bool:
    if state.initial_status != "pending" or not state.terminal:
        return True
    if state.refreshed and state.status != "pending":
        return True
    if state.expiry_cas_won and state.error_detail == "expired":
        return not state.token_emitted
    if state.response_status == "pending":
        return not state.token_emitted and not state.became_consumed and state.nonce_committed
    return not state.token_emitted


def due_pending_redemptions_expire_through_cas_before_other_decisions(state: DeliveryState) -> bool:
    if state.initial_status != "pending" or not state.due or state.cas_result != "win" or not state.terminal:
        return True
    return (
        state.expiry_cas_attempted
        and state.expiry_cas_won
        and state.expiry_committed
        and state.http_status == 410
        and state.error_detail == "expired"
        and not state.token_emitted
    )


def expiry_cas_losers_refresh_and_obey_the_fresh_redemption_state(state: DeliveryState) -> bool:
    if state.initial_status != "pending" or not state.due or state.cas_result in {"none", "win", "pending", "missing"}:
        return True
    if not state.terminal:
        return True
    fresh = state.cas_result
    if fresh == "denied":
        return state.http_status == 409 and state.error_detail == "denied" and not state.token_emitted
    if fresh == "revoked":
        return state.http_status == 410 and state.error_detail == "revoked" and not state.token_emitted
    if fresh == "expired":
        return state.http_status == 410 and state.error_detail == "expired" and not state.token_emitted
    if fresh == "approved":
        if state.kind == "agent" and state.agent_present and state.seat_state == "live":
            return state.token_emitted and state.response_status == "consumed"
        return state.http_status == 409 and not state.token_emitted
    return True


def denied_revoked_and_expired_keep_exact_terminal_priority_without_tokens(state: DeliveryState) -> bool:
    if not state.terminal or state.status not in {"denied", "revoked", "expired"}:
        return True
    expected = {"denied": (409, "denied"), "revoked": (410, "revoked"), "expired": (410, "expired")}[state.status]
    return (state.http_status, state.error_detail) == expected and not state.token_emitted


def human_redemptions_never_cross_the_agent_token_boundary(state: DeliveryState) -> bool:
    if state.kind != "human" or not state.terminal:
        return True
    return not state.token_emitted


def agent_tokens_require_live_identity_seat_and_consumption_before_commit(state: DeliveryState) -> bool:
    if not state.terminal or not state.token_emitted:
        return True
    if not (state.kind == "agent" and state.agent_present and state.seat_state == "live" and state.final_commit):
        return False
    if state.initial_status == "approved" or (state.initial_status == "pending" and state.cas_result == "approved"):
        return state.became_consumed and state.consumed_before_commit and state.response_status == "consumed"
    return state.status == "consumed" or state.response_status == "consumed"


def fmt_delivery(state: DeliveryState) -> str:
    return (
        f"delivery[{state.initial_status}->{state.status}/{state.kind}, seat={state.seat_state}, "
        f"cas={state.cas_result}, http={state.http_status}/{state.error_detail or state.response_status}, "
        f"token={state.token_emitted}, consumed={state.became_consumed}]"
    )


# ── Machine 3: permission schema boundaries ──


@dataclass(frozen=True)
class SchemaState:
    surface: str  # update-role / revoke-confirm
    case: str
    stage: str = "boundary"  # boundary / service / terminal
    terminal: bool = False
    accepted: bool = False
    validation_error: bool = False
    db_touched: bool = False
    write_committed: bool = False


UPDATE_CASES = {
    "uid-empty-valid-role": (0, "member"),
    "uid-one-valid-role": (1, "member"),
    "uid-36-valid-role": (36, "viewer"),
    "uid-37-valid-role": (37, "viewer"),
    "uid-72-valid-role": (72, "owner"),
    "uid-valid-bad-role": (36, "superuser"),
}

REVOKE_CASES = {
    "generation-zero": (0, True, False, 0, 0),
    "generation-one": (1, True, False, 0, 0),
    "generation-int32-max": (2**31 - 1, True, False, 128, 42),
    "generation-int32-overflow": (2**31, True, False, 0, 0),
    "generation-negative": (-1, True, False, 0, 0),
    "confirmed-false": (7, False, False, 0, 0),
    "extra-key": (7, True, True, 0, 0),
    "optional-fields-overlong": (7, True, False, 129, 43),
}


SCHEMA_INITIAL = tuple(
    [SchemaState("update-role", case) for case in UPDATE_CASES]
    + [SchemaState("revoke-confirm", case) for case in REVOKE_CASES]
)


def _schema_terminal(state: SchemaState, *, accepted: bool, validation_error: bool = False, **updates) -> SchemaState:
    return replace(state, terminal=True, accepted=accepted, validation_error=validation_error, **updates)


def _schema_steps(state: SchemaState, mutation: SchemaMutation) -> Iterable[tuple[str, SchemaState]]:
    if state.terminal:
        return

    if state.stage == "boundary":
        if state.surface == "update-role":
            length, role = UPDATE_CASES[state.case]
            upper_ok = length <= 36 or mutation == "user-id-upper-unbounded"
            valid = 1 <= length and upper_ok and role in {"owner", "member", "viewer"}
        else:
            generation, confirmed, extra, group_len, address_len = REVOKE_CASES[state.case]
            if mutation == "generation-bounds-removed":
                generation_ok = True
            else:
                generation_ok = 1 <= generation <= 2**31 - 1
            shape_ok = confirmed and not extra and group_len <= 128 and address_len <= 42
            if mutation == "revocation-shape-accepted":
                shape_ok = True
            valid = generation_ok and shape_ok
        if not valid:
            yield "the closed request schema rejects the out-of-bound input before authorization or database lookup", _schema_terminal(
                state,
                accepted=False,
                validation_error=True,
            )
            return
        yield "the exact boundary-valid request passes schema validation", replace(state, stage="service")
        return

    if state.stage == "service":
        yield "only a schema-valid request reaches the locked permission or revocation service path", _schema_terminal(
            state,
            accepted=True,
            db_touched=True,
            write_committed=True,
        )


def update_role_user_id_boundary_is_exactly_one_through_36_before_lookup(state: SchemaState) -> bool:
    if state.surface != "update-role" or not state.terminal:
        return True
    length, role = UPDATE_CASES[state.case]
    expected = 1 <= length <= 36 and role in {"owner", "member", "viewer"}
    if state.accepted != expected:
        return False
    return state.db_touched == expected and state.validation_error == (not expected)


def revocation_generation_boundary_is_exactly_signed_int32_before_confirmation(state: SchemaState) -> bool:
    if state.surface != "revoke-confirm" or not state.terminal:
        return True
    generation, confirmed, extra, group_len, address_len = REVOKE_CASES[state.case]
    shape_expected = confirmed and not extra and group_len <= 128 and address_len <= 42
    generation_expected = 1 <= generation <= 2**31 - 1
    if not shape_expected:
        return True
    if state.accepted != generation_expected:
        return False
    return state.db_touched == generation_expected and state.validation_error == (not generation_expected)


def revocation_confirmation_requires_literal_true_closed_schema_and_bounded_optional_fields(state: SchemaState) -> bool:
    if state.surface != "revoke-confirm" or not state.terminal:
        return True
    generation, confirmed, extra, group_len, address_len = REVOKE_CASES[state.case]
    generation_ok = 1 <= generation <= 2**31 - 1
    shape_expected = confirmed and not extra and group_len <= 128 and address_len <= 42
    if not generation_ok:
        return True
    if state.accepted != shape_expected:
        return False
    return state.db_touched == shape_expected and state.validation_error == (not shape_expected)


def fmt_schema(state: SchemaState) -> str:
    return f"schema[{state.surface}/{state.case}, accepted={state.accepted}, validation={state.validation_error}, db={state.db_touched}]"


# ── Harness ──


def _grant_check(invariant: str, predicate, mutation: GrantMutation = "none"):
    return bfs_check(
        model=GRANT_MODEL if mutation == "none" else f"{GRANT_MODEL}/{mutation}",
        invariant=invariant,
        initial=GRANT_INITIAL,
        successors=lambda state: _grant_steps(state, mutation),
        holds=predicate,
    )


def _delivery_check(invariant: str, predicate, mutation: DeliveryMutation = "none"):
    return bfs_check(
        model=DELIVERY_MODEL if mutation == "none" else f"{DELIVERY_MODEL}/{mutation}",
        invariant=invariant,
        initial=DELIVERY_INITIAL,
        successors=lambda state: _delivery_steps(state, mutation),
        holds=predicate,
    )


def _schema_check(invariant: str, predicate, mutation: SchemaMutation = "none"):
    return bfs_check(
        model=SCHEMA_MODEL if mutation == "none" else f"{SCHEMA_MODEL}/{mutation}",
        invariant=invariant,
        initial=SCHEMA_INITIAL,
        successors=lambda state: _schema_steps(state, mutation),
        holds=predicate,
    )


GRANT_SPECS = (
    ("identity conflicts fail closed before permission seat or redemption writes", identity_conflicts_fail_closed_before_permission_seat_or_redemption_writes),
    ("new permission rows exactly inherit invite role", new_permission_rows_exactly_inherit_invite_role),
    ("viewer invites never write a member role", viewer_invites_never_write_a_member_role),
    ("existing permission roles survive invite grants unchanged", existing_permission_roles_survive_invite_grants_unchanged),
    ("active seat revocation blocks revival with no partial grant", active_seat_revocation_blocks_revival_with_no_partial_grant),
    ("successful grants produce exact live cloud seats and linked redemptions", successful_grants_produce_exact_live_cloud_seats_and_linked_redemptions),
)

DELIVERY_SPECS = (
    ("pending redemptions return pending without token or consumption", pending_redemptions_return_pending_without_token_or_consumption),
    ("due pending redemptions expire through CAS before other decisions", due_pending_redemptions_expire_through_cas_before_other_decisions),
    ("expiry CAS losers refresh and obey the fresh redemption state", expiry_cas_losers_refresh_and_obey_the_fresh_redemption_state),
    ("denied revoked and expired keep exact terminal priority without tokens", denied_revoked_and_expired_keep_exact_terminal_priority_without_tokens),
    ("human redemptions never cross the agent token boundary", human_redemptions_never_cross_the_agent_token_boundary),
    ("agent tokens require live identity seat and consumption before commit", agent_tokens_require_live_identity_seat_and_consumption_before_commit),
)

SCHEMA_SPECS = (
    ("UpdateRoleRequest user_id boundary is exactly one through 36 before lookup", update_role_user_id_boundary_is_exactly_one_through_36_before_lookup),
    ("RevocationConfirmRequest generation boundary is exactly signed int32 before confirmation", revocation_generation_boundary_is_exactly_signed_int32_before_confirmation),
    ("revocation confirmation requires literal true closed schema and bounded optional fields", revocation_confirmation_requires_literal_true_closed_schema_and_bounded_optional_fields),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_grant_check(name, predicate), fmt_grant, "proved") for name, predicate in GRANT_SPECS]
        checks.extend((_delivery_check(name, predicate), fmt_delivery, "proved") for name, predicate in DELIVERY_SPECS)
        checks.extend((_schema_check(name, predicate), fmt_schema, "proved") for name, predicate in SCHEMA_SPECS)
        return checks

    grant_variants = (
        ("identity-conflict-accepted", "mutation accepting a human username conflict crosses the identity boundary", identity_conflicts_fail_closed_before_permission_seat_or_redemption_writes),
        ("hardcode-member", "mutation hardcoding member breaks exact invite-role inheritance", new_permission_rows_exactly_inherit_invite_role),
        ("hardcode-member", "mutation hardcoding member escalates a viewer invite write", viewer_invites_never_write_a_member_role),
        ("overwrite-existing-permission", "mutation overwriting an existing role violates permission preservation", existing_permission_roles_survive_invite_grants_unchanged),
        ("revive-revoking-seat", "mutation reviving a seat under active revocation bypasses the fail-closed boundary", active_seat_revocation_blocks_revival_with_no_partial_grant),
        ("wrong-seat-binding", "mutation corrupting seat fields breaks the exact cloud-seat contract", successful_grants_produce_exact_live_cloud_seats_and_linked_redemptions),
        ("redemption-unlinked", "mutation skipping redemption linkage breaks the durable grant contract", successful_grants_produce_exact_live_cloud_seats_and_linked_redemptions),
    )
    delivery_variants = (
        ("pending-token", "mutation emitting a token for a pending redemption crosses the approval boundary", pending_redemptions_return_pending_without_token_or_consumption),
        ("due-expiry-left-open", "mutation leaving a due pending redemption open breaks exact expiry", due_pending_redemptions_expire_through_cas_before_other_decisions),
        ("stale-expiry-after-cas-loss", "mutation using stale expiry after a lost CAS hides the fresh terminal state", expiry_cas_losers_refresh_and_obey_the_fresh_redemption_state),
        ("kind-before-terminal", "mutation checking kind before terminal status breaks response priority", denied_revoked_and_expired_keep_exact_terminal_priority_without_tokens),
        ("human-kind-token", "mutation minting an agent token for a human redemption crosses the kind boundary", human_redemptions_never_cross_the_agent_token_boundary),
        ("seat-or-identity-check-skipped", "mutation skipping identity or live-seat checks emits an unsafe token", agent_tokens_require_live_identity_seat_and_consumption_before_commit),
        ("token-before-consume", "mutation emitting a token before consuming approval breaks redemption finality", agent_tokens_require_live_identity_seat_and_consumption_before_commit),
    )
    schema_variants = (
        ("user-id-upper-unbounded", "mutation removing the user_id upper bound reaches database lookup with overlong input", update_role_user_id_boundary_is_exactly_one_through_36_before_lookup),
        ("generation-bounds-removed", "mutation removing generation bounds accepts values outside signed int32", revocation_generation_boundary_is_exactly_signed_int32_before_confirmation),
        ("revocation-shape-accepted", "mutation accepting extra or false confirmation fields breaks the closed attestation schema", revocation_confirmation_requires_literal_true_closed_schema_and_bounded_optional_fields),
    )

    checks = []
    for mutation, invariant, predicate in grant_variants:
        checks.append((_grant_check(invariant, predicate, mutation), fmt_grant, "counterexample"))
    for mutation, invariant, predicate in delivery_variants:
        checks.append((_delivery_check(invariant, predicate, mutation), fmt_delivery, "counterexample"))
    for mutation, invariant, predicate in schema_variants:
        checks.append((_schema_check(invariant, predicate, mutation), fmt_schema, "counterexample"))
    return checks
