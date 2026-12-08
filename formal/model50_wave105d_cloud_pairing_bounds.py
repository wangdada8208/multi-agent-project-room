"""Model 50 — Wave 105D cloud-seat token durability and pairing rotation bounds.

Grounding in Wave 105D (PR #325) on origin/main:

- ``workers/xmtp-member/src/helper/cloudSeat.ts`` awaits an asynchronous
  ``onToken`` callback before assigning the renewed token to the poller's
  memory and before the lease can become online.  Renewal is requested only
  when the caller passes ``renewToken``.
- ``workers/xmtp-member/src/runtime/process.ts`` requests renewal only for a
  cloud-owned pairing (``cloudSeatId && !localSeatId``), rotates the durable
  pairing file before assigning ``activeToken`` or calling
  ``setCurrentHubToken``, and passes the current ``activeToken`` to revocation
  cleanup rather than the process-start token.
- ``workers/xmtp-member/src/bot-bridge.ts`` likewise awaits
  ``writeJsonSecure(seatFile, ...)`` before mutating its in-memory bridge seat.
- ``workers/xmtp-member/src/pairingCredentials.ts`` rotates only the scoped
  ``MAPR_AGENT_TOKEN``/``HUB_TOKEN`` lines for the matching seat, recognizes a
  crash retry whose durable values are already the next token as
  ``already_rotated``, converges mixed old/new durable state, and publishes the
  edit through a compare-reread, exclusive ``0600`` temporary file, fsync,
  atomic rename, and directory fsync.

Finite scope: tokens and file lines are symbolic values.  Filesystem crashes
inside individual kernel calls are represented by their observable before/after
states, not by a full crash-semantics lattice.  The security ordering is the
proof object: durable write before memory commit, memory commit before online,
and compare before rename.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CLOUD_MODEL = "wave105d-cloud-seat-durable-token-lifecycle-boundary"
PAIRING_MODEL = "wave105d-pairing-token-atomic-0600-idempotent-rotation"

CloudMutation = Literal[
    "none",
    "memory-before-durable",
    "online-before-durable",
    "stale-token-cleanup",
    "renew-local-seat",
]
PairingMutation = Literal[
    "none",
    "stale-retry-rewrites",
    "partial-line-replacement",
    "unrelated-line-dropped",
    "insecure-temp-mode",
    "rename-without-compare",
    "previous-gate-widened",
]

OLD = "old-token"
NEW = "next-token"
OTHER = "other-token"


# ── Machine 1: cloud-seat renewal durability, memory commit, and cleanup ─────


@dataclass(frozen=True)
class CloudFixture:
    client: str  # runtime / bridge
    first_status: str  # active / removed
    local_seat: bool
    renewal_offered: bool
    renewal_success: bool
    persistence_success: bool
    later_removal: bool
    confirmed_removal: bool


CLOUD_CASES = {
    "runtime-cloud-rotate-then-confirmed-remove": CloudFixture(
        "runtime", "active", False, True, True, True, True, True
    ),
    "runtime-cloud-persistence-failure": CloudFixture(
        "runtime", "active", False, True, True, False, False, False
    ),
    "runtime-cloud-renewal-http-failure": CloudFixture(
        "runtime", "active", False, True, False, True, False, False
    ),
    "runtime-local-no-renew-then-confirmed-remove": CloudFixture(
        "runtime", "active", True, False, False, True, True, True
    ),
    "runtime-cloud-ambiguous-removed-response": CloudFixture(
        "runtime", "removed", False, True, False, True, False, False
    ),
    "bridge-cloud-rotate-online": CloudFixture(
        "bridge", "active", False, True, True, True, False, False
    ),
}


@dataclass(frozen=True)
class CloudState:
    scenario: str
    stage: str = "get"  # get / renewal-decision / persist / after-active / removal / terminal
    events: tuple[str, ...] = ()
    durable_token: str = OLD
    memory_token: str = OLD
    poller_token: str = OLD
    post_count: int = 0
    write_count: int = 0
    rotation_attempted: bool = False
    persistence_failed: bool = False
    online: bool = False
    removed: bool = False
    stopped: bool = False
    cleanup_called: bool = False
    cleanup_token: str = ""
    confirmed_cleanup: bool = False
    terminal: bool = False


CLOUD_INITIAL = tuple(CloudState(case) for case in CLOUD_CASES)


def _cloud_finish(state: CloudState, **updates) -> CloudState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _cloud_active_without_renewal(state: CloudState, fixture: CloudFixture) -> CloudState:
    events = state.events + ("active-seat-keeps-current-token", "lease-online")
    nxt = replace(state, events=events, online=True, stage="after-active")
    if fixture.later_removal:
        return nxt
    return _cloud_finish(nxt)


def _cloud_steps(state: CloudState, mutation: CloudMutation) -> Iterable[tuple[str, CloudState]]:
    if state.terminal:
        return
    fixture = CLOUD_CASES[state.scenario]
    cloud_owned = not fixture.local_seat

    if state.stage == "get":
        if fixture.first_status == "removed":
            yield "the first seat read is already removed so no renewal POST is attempted", replace(
                state,
                stage="removal",
                events=state.events + ("seat-read-removed",),
                removed=True,
            )
            return
        yield "the seat read is active and renewal is gated by the caller's exact ownership mode", replace(
            state,
            stage="renewal-decision",
            events=state.events + ("seat-read-active",),
        )
        return

    if state.stage == "renewal-decision":
        renew = cloud_owned and fixture.renewal_offered
        if mutation == "renew-local-seat" and fixture.local_seat:
            renew = True
        if not renew:
            yield "a helper-local or non-renewing seat skips the token renewal POST", _cloud_active_without_renewal(
                state, fixture
            )
            return
        if fixture.renewal_success:
            yield "the active cloud seat renewal returns a new bearer token", replace(
                state,
                stage="persist",
                events=state.events + ("token-renewal-post", "new-token-received"),
                post_count=state.post_count + 1,
                rotation_attempted=True,
            )
            return
        yield "a failed renewal keeps the old token and does not change the active verdict", _cloud_active_without_renewal(
            replace(
                state,
                events=state.events + ("token-renewal-post", "renewal-failed-old-token-retained"),
                post_count=state.post_count + 1,
                rotation_attempted=True,
            ),
            fixture,
        )
        return

    if state.stage == "persist":
        write_action = "the renewed token is written to durable seat state before any memory commit"
        if fixture.client == "runtime":
            write_action = "rotatePairingToken durably rotates the env file before activeToken changes"
        else:
            write_action = "writeJsonSecure durably replaces bot-bridge seat.json before currentSeat changes"

        if mutation == "memory-before-durable":
            yield "mutation: memory is committed before the durable token write", replace(
                state,
                stage="after-active" if fixture.persistence_success else "terminal",
                terminal=not fixture.persistence_success,
                events=state.events + ("memory-commit", write_action, "lease-online")
                if fixture.persistence_success
                else state.events + ("memory-commit", "durable-token-write-failed"),
                durable_token=NEW if fixture.persistence_success else OLD,
                memory_token=NEW,
                poller_token=NEW,
                write_count=1,
                online=fixture.persistence_success,
                persistence_failed=not fixture.persistence_success,
            )
            return

        if mutation == "online-before-durable":
            yield "mutation: the lease goes online before the durable token write", replace(
                state,
                stage="after-active" if fixture.persistence_success else "terminal",
                terminal=not fixture.persistence_success,
                events=state.events + ("lease-online", write_action, "memory-commit")
                if fixture.persistence_success
                else state.events + ("lease-online", "durable-token-write-failed"),
                durable_token=NEW if fixture.persistence_success else OLD,
                memory_token=NEW if fixture.persistence_success else OLD,
                poller_token=NEW if fixture.persistence_success else OLD,
                write_count=1 if fixture.persistence_success else 0,
                online=True,
                persistence_failed=not fixture.persistence_success,
            )
            return

        if not fixture.persistence_success:
            yield "a durable rotation failure escapes before memory commit and before lease online", _cloud_finish(
                state,
                events=state.events + ("durable-token-write-failed",),
                persistence_failed=True,
            )
            return

        yield write_action, replace(
            state,
            stage="after-active",
            events=state.events + (write_action, "memory-commit", "lease-online"),
            durable_token=NEW,
            memory_token=NEW,
            poller_token=NEW,
            write_count=1,
            online=True,
        )
        return

    if state.stage == "after-active":
        if fixture.later_removal:
            yield "a later explicit seat read reports removal after the active rotation", replace(
                state,
                stage="removal",
                events=state.events + ("later-seat-read-removed",),
                removed=True,
            )
            return
        yield "the active cloud-seat lease tick completes", _cloud_finish(state)
        return

    if state.stage == "removal":
        stopped = replace(
            state,
            events=state.events + ("member-or-bridge-stops-before-credential-cleanup",),
            stopped=True,
        )
        confirmed = fixture.confirmed_removal

        should_cleanup = fixture.client == "runtime" and cloud_owned and confirmed
        if not should_cleanup:
            yield "unconfirmed removal, bridge state, or helper-local ownership never clears pairing credentials", _cloud_finish(
                stopped,
                confirmed_cleanup=False,
            )
            return
        cleanup_token = OLD if mutation == "stale-token-cleanup" else stopped.memory_token
        action = "confirmed cloud-owned revocation cleanup uses the current activeToken"
        if mutation == "stale-token-cleanup":
            action = "mutation: revocation cleanup uses the stale process-start token"
        yield action, _cloud_finish(
            stopped,
            events=stopped.events + ("clearRevokedPairing",),
            cleanup_called=True,
            cleanup_token=cleanup_token,
            confirmed_cleanup=True,
        )


def _event_order_valid(events: tuple[str, ...], first: str, second: str) -> bool:
    return first in events and second in events and events.index(first) < events.index(second)


def successful_cloud_rotation_persists_durable_token_before_memory_and_online(state: CloudState) -> bool:
    if not state.terminal or not state.rotation_attempted or state.persistence_failed or state.write_count == 0:
        return True
    durable_write = "rotatePairingToken durably rotates the env file before activeToken changes"
    if CLOUD_CASES[state.scenario].client == "bridge":
        durable_write = "writeJsonSecure durably replaces bot-bridge seat.json before currentSeat changes"
    return (
        state.durable_token == NEW
        and state.memory_token == NEW
        and state.poller_token == NEW
        and state.online
        and _event_order_valid(state.events, durable_write, "memory-commit")
        and _event_order_valid(state.events, "memory-commit", "lease-online")
    )


def failed_durable_rotation_never_commits_memory_or_goes_online(state: CloudState) -> bool:
    if not state.terminal or not state.persistence_failed:
        return True
    return state.memory_token == OLD and state.poller_token == OLD and not state.online


def revocation_cleanup_uses_current_active_token_only_for_confirmed_cloud_owned_pairing(state: CloudState) -> bool:
    if not state.terminal:
        return True
    fixture = CLOUD_CASES[state.scenario]
    cloud_owned = not fixture.local_seat
    expected_cleanup = (
        state.scenario == "runtime-cloud-rotate-then-confirmed-remove"
        and fixture.client == "runtime"
        and cloud_owned
    )
    if state.cleanup_called != expected_cleanup:
        return False
    if not state.cleanup_called:
        return True
    return (
        state.confirmed_cleanup
        and state.cleanup_token == state.memory_token == NEW
        and state.cleanup_token != OLD
        and state.stopped
        and state.events.index("member-or-bridge-stops-before-credential-cleanup") < state.events.index("clearRevokedPairing")
    )


def helper_local_seats_never_renew_cloud_tokens_while_cloud_owned_active_seats_do(state: CloudState) -> bool:
    if not state.terminal and state.stage != "after-active":
        return True
    fixture = CLOUD_CASES[state.scenario]
    if fixture.first_status != "active":
        return state.post_count == 0
    if fixture.local_seat:
        return state.post_count == 0 and not state.rotation_attempted
    if fixture.renewal_offered:
        return state.post_count == 1 and state.rotation_attempted
    return True


def fmt_cloud(state: CloudState) -> str:
    return (
        f"cloud[{state.scenario}, stage={state.stage}, durable={state.durable_token}, "
        f"memory={state.memory_token}, online={state.online}, post={state.post_count}, "
        f"cleanup={state.cleanup_token or '-'}]"
    )


# ── Machine 2: pairing token rotation atomicity and crash-retry idempotence ──


@dataclass(frozen=True)
class PairingFixture:
    file_exists: bool = True
    private_mode: bool = True
    seat_match: bool = True
    agent_value: str = OLD
    hub_value: str = OLD
    next_valid: bool = True
    concurrent_change: bool = False


PAIRING_CASES = {
    "both-old-rotate": PairingFixture(),
    "both-next-crash-retry": PairingFixture(agent_value=NEW, hub_value=NEW),
    "mixed-agent-old-hub-next": PairingFixture(agent_value=OLD, hub_value=NEW),
    "wrong-seat": PairingFixture(seat_match=False),
    "missing-previous-token": PairingFixture(agent_value=OTHER, hub_value=OTHER),
    "insecure-file-mode": PairingFixture(private_mode=False),
    "missing-env-file": PairingFixture(file_exists=False),
    "invalid-next-with-newline": PairingFixture(next_valid=False),
    "concurrent-env-change": PairingFixture(concurrent_change=True),
}


@dataclass(frozen=True)
class PairingState:
    scenario: str
    stage: str = "entry"  # entry / read / classify / edit / temp-open / temp-write / reread / rename / dirsync / terminal
    events: tuple[str, ...] = ()
    result: str = ""
    error: str = ""
    agent_value: str = OLD
    hub_value: str = OLD
    unrelated_preserved: bool = True
    write_attempts: int = 0
    temp_mode: int = 0
    temp_exists: bool = False
    temp_fsynced: bool = False
    temp_closed: bool = False
    compare_performed: bool = False
    rename_performed: bool = False
    dirsynced: bool = False
    terminal: bool = False


PAIRING_INITIAL = tuple(
    PairingState(
        case,
        agent_value=fixture.agent_value,
        hub_value=fixture.hub_value,
    )
    for case, fixture in PAIRING_CASES.items()
)


def _pairing_finish(state: PairingState, **updates) -> PairingState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _pairing_values(state: PairingState) -> tuple[str, ...]:
    return (state.agent_value, state.hub_value)


def _pairing_steps(state: PairingState, mutation: PairingMutation) -> Iterable[tuple[str, PairingState]]:
    if state.terminal:
        return
    fixture = PAIRING_CASES[state.scenario]

    if state.stage == "entry":
        if not fixture.next_valid:
            yield "newline NUL or empty next tokens are rejected before reading or writing the pairing file", _pairing_finish(
                state,
                events=state.events + ("validate-next-token", "invalid-pairing-token-rotation"),
                error="invalid_pairing_token_rotation",
            )
            return
        yield "the requested seat and token pair passes the non-empty lexical validation", replace(
            state,
            stage="read",
            events=state.events + ("validate-next-token",),
        )
        return

    if state.stage == "read":
        if not fixture.file_exists:
            yield "a missing env file is not applicable and is not created by rotation", _pairing_finish(
                state,
                events=state.events + ("lstat-ENOENT", "return-not-applicable"),
                result="not_applicable",
            )
            return
        if not fixture.private_mode:
            yield "a non-regular or group/other-accessible pairing file fails closed before reading", _pairing_finish(
                state,
                events=state.events + ("lstat-mode-refused", "insecure-pairing-file"),
                error="insecure_pairing_file",
            )
            return
        yield "the private regular pairing file is read once as the original compare image", replace(
            state,
            stage="classify",
            events=state.events + ("lstat-private-regular-file", "read-original-env"),
        )
        return

    if state.stage == "classify":
        tokens = set(_pairing_values(state))
        gate_widened = mutation == "previous-gate-widened"
        if not fixture.seat_match and not gate_widened:
            yield "a different seat id is not applicable and leaves every token line untouched", _pairing_finish(
                state,
                events=state.events + ("seat-id-mismatch", "return-not-applicable"),
                result="not_applicable",
            )
            return
        already = tokens == {NEW}
        if already and mutation != "stale-retry-rewrites":
            yield "a crash retry whose durable token pair is already rotated returns already_rotated without writing", _pairing_finish(
                state,
                events=state.events + ("all-current-tokens-match-next", "return-already-rotated"),
                result="already_rotated",
            )
            return
        if OLD not in tokens and not (already and mutation == "stale-retry-rewrites") and not gate_widened:
            yield "a file without the previous token is not applicable so another seat or newer rotation is never rewound", _pairing_finish(
                state,
                events=state.events + ("previous-token-absent", "return-not-applicable"),
                result="not_applicable",
            )
            return
        action = "the matching seat and previous token enter scoped line replacement"
        if already and mutation == "stale-retry-rewrites":
            action = "mutation: already_rotated retry enters the write path again"
        elif gate_widened and (not fixture.seat_match or OLD not in tokens):
            action = "mutation: the seat or previous-token gate is widened"
        yield action, replace(
            state,
            stage="edit",
            events=state.events + ("seat-and-previous-token-match",),
        )
        return

    if state.stage == "edit":
        agent_after = NEW if state.agent_value == OLD else state.agent_value
        hub_after = NEW if state.hub_value == OLD else state.hub_value
        if mutation == "partial-line-replacement" and state.hub_value == OLD:
            hub_after = OLD
        unrelated = mutation != "unrelated-line-dropped"
        action = "only exact previous-valued MAPR_AGENT_TOKEN and HUB_TOKEN lines are replaced"
        if mutation == "partial-line-replacement":
            action = "mutation: only one scoped token line is replaced"
        elif mutation == "unrelated-line-dropped":
            action = "mutation: unrelated env lines are dropped from the replacement"
        yield action, replace(
            state,
            stage="temp-open",
            events=state.events + ("scoped-line-replacement",),
            agent_value=agent_after,
            hub_value=hub_after,
            unrelated_preserved=unrelated,
        )
        return

    if state.stage == "temp-open":
        mode = 0o640 if mutation == "insecure-temp-mode" else 0o600
        action = "a same-directory temporary env file is opened wx with owner-only 0600 permissions"
        if mutation == "insecure-temp-mode":
            action = "mutation: the temporary env file is opened with group-readable permissions"
        yield action, replace(
            state,
            stage="temp-write",
            events=state.events + ("open-temp-wx",),
            write_attempts=state.write_attempts + 1,
            temp_mode=mode,
            temp_exists=True,
        )
        return

    if state.stage == "temp-write":
        yield "the replacement bytes are written fsynced and closed before publication", replace(
            state,
            stage="reread",
            events=state.events + ("write-temp", "fsync-temp", "close-temp"),
            temp_fsynced=True,
            temp_closed=True,
        )
        return

    if state.stage == "reread":
        compare = mutation != "rename-without-compare"
        events = state.events + (("reread-original-compare",) if compare else ("mutation-skip-original-compare",))
        if fixture.concurrent_change and compare:
            yield "a concurrent env change is detected by the original-image compare and blocks rename", _pairing_finish(
                state,
                events=events + ("pairing-changed", "unlink-temp"),
                error="pairing_changed",
                compare_performed=True,
                temp_exists=False,
            )
            return
        action = "the unchanged original image permits atomic publication"
        if not compare:
            action = "mutation: rename proceeds without the original-image compare"
        yield action, replace(
            state,
            stage="rename",
            events=events,
            compare_performed=compare,
        )
        return

    if state.stage == "rename":
        yield "the temporary file is atomically renamed over the pairing env file", replace(
            state,
            stage="dirsync",
            events=state.events + ("rename-temp-over-env",),
            rename_performed=True,
            temp_exists=False,
        )
        return

    if state.stage == "dirsync":
        yield "the containing directory is fsynced after rename and the rotation reports rotated", _pairing_finish(
            state,
            events=state.events + ("fsync-directory", "return-rotated"),
            result="rotated",
            dirsynced=True,
        )


EXPECTED_PAIRING_OUTCOME = {
    "both-old-rotate": ("result", "rotated"),
    "both-next-crash-retry": ("result", "already_rotated"),
    "mixed-agent-old-hub-next": ("result", "rotated"),
    "wrong-seat": ("result", "not_applicable"),
    "missing-previous-token": ("result", "not_applicable"),
    "insecure-file-mode": ("error", "insecure_pairing_file"),
    "missing-env-file": ("result", "not_applicable"),
    "invalid-next-with-newline": ("error", "invalid_pairing_token_rotation"),
    "concurrent-env-change": ("error", "pairing_changed"),
}


def rotation_results_match_the_exact_durable_input_lattice(state: PairingState) -> bool:
    if not state.terminal:
        return True
    field, expected = EXPECTED_PAIRING_OUTCOME[state.scenario]
    return getattr(state, field) == expected and (state.error == "" if field == "result" else state.result == "")


def successful_rotation_converges_scoped_tokens_and_preserves_unrelated_lines(state: PairingState) -> bool:
    if not state.terminal or state.result != "rotated":
        return True
    return (
        state.agent_value == NEW
        and state.hub_value == NEW
        and OLD not in _pairing_values(state)
        and state.unrelated_preserved
    )


def crash_retry_is_write_free_and_mixed_durable_state_converges(state: PairingState) -> bool:
    if not state.terminal:
        return True
    if state.scenario == "both-next-crash-retry":
        return state.result == "already_rotated" and state.write_attempts == 0 and not state.rename_performed
    if state.scenario == "mixed-agent-old-hub-next":
        return state.result == "rotated" and state.agent_value == NEW and state.hub_value == NEW
    return True


def successful_rotation_is_private_fsynced_compared_atomic_and_dirsynced(state: PairingState) -> bool:
    if not state.terminal or state.result != "rotated":
        return True
    required = (
        "open-temp-wx",
        "write-temp",
        "fsync-temp",
        "close-temp",
        "reread-original-compare",
        "rename-temp-over-env",
        "fsync-directory",
    )
    positions = []
    for event in required:
        if event not in state.events:
            return False
        positions.append(state.events.index(event))
    return (
        positions == sorted(positions)
        and state.write_attempts == 1
        and state.temp_mode == 0o600
        and state.temp_fsynced
        and state.temp_closed
        and state.compare_performed
        and state.rename_performed
        and state.dirsynced
        and not state.temp_exists
    )


def concurrent_pairing_env_change_always_blocks_rename(state: PairingState) -> bool:
    if not state.terminal or state.scenario != "concurrent-env-change":
        return True
    return (
        state.error == "pairing_changed"
        and state.compare_performed
        and not state.rename_performed
        and not state.dirsynced
        and not state.temp_exists
    )


def fmt_pairing(state: PairingState) -> str:
    return (
        f"pairing[{state.scenario}, stage={state.stage}, result={state.result or '-'}, "
        f"agent={state.agent_value}, hub={state.hub_value}, writes={state.write_attempts}, "
        f"rename={state.rename_performed}, error={state.error or '-'}]"
    )


# ── Harness ──────────────────────────────────────────────────────────────────


def _cloud_check(invariant: str, predicate, mutation: CloudMutation = "none"):
    return bfs_check(
        model=CLOUD_MODEL if mutation == "none" else f"{CLOUD_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLOUD_INITIAL,
        successors=lambda state: _cloud_steps(state, mutation),
        holds=predicate,
    )


def _pairing_check(invariant: str, predicate, mutation: PairingMutation = "none"):
    return bfs_check(
        model=PAIRING_MODEL if mutation == "none" else f"{PAIRING_MODEL}/{mutation}",
        invariant=invariant,
        initial=PAIRING_INITIAL,
        successors=lambda state: _pairing_steps(state, mutation),
        holds=predicate,
    )


CLOUD_SPECS = (
    ("successful cloud rotation persists durable token before memory and online", successful_cloud_rotation_persists_durable_token_before_memory_and_online),
    ("failed durable rotation never commits memory or goes online", failed_durable_rotation_never_commits_memory_or_goes_online),
    ("revocation cleanup uses current active token only for confirmed cloud owned pairing", revocation_cleanup_uses_current_active_token_only_for_confirmed_cloud_owned_pairing),
    ("helper local seats never renew cloud tokens while cloud owned active seats do", helper_local_seats_never_renew_cloud_tokens_while_cloud_owned_active_seats_do),
)

PAIRING_SPECS = (
    ("rotation results match the exact durable input lattice", rotation_results_match_the_exact_durable_input_lattice),
    ("successful rotation converges scoped tokens and preserves unrelated lines", successful_rotation_converges_scoped_tokens_and_preserves_unrelated_lines),
    ("crash retry is write free and mixed durable state converges", crash_retry_is_write_free_and_mixed_durable_state_converges),
    ("successful rotation is private fsynced compared atomic and dirsynced", successful_rotation_is_private_fsynced_compared_atomic_and_dirsynced),
    ("concurrent pairing env change always blocks rename", concurrent_pairing_env_change_always_blocks_rename),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_cloud_check(name, predicate), fmt_cloud, "proved") for name, predicate in CLOUD_SPECS]
        checks.extend((_pairing_check(name, predicate), fmt_pairing, "proved") for name, predicate in PAIRING_SPECS)
        return checks

    cloud_variants = (
        ("memory-before-durable", "mutation committing memory before durable rotation violates persistence ordering", successful_cloud_rotation_persists_durable_token_before_memory_and_online),
        ("online-before-durable", "mutation going online before durable rotation violates the offline-until-durable boundary", successful_cloud_rotation_persists_durable_token_before_memory_and_online),
        ("stale-token-cleanup", "mutation cleaning with the stale process-start token misses the current revoked credential", revocation_cleanup_uses_current_active_token_only_for_confirmed_cloud_owned_pairing),
        ("renew-local-seat", "mutation renewing a helper-local seat violates the cloud-owned renewal boundary", helper_local_seats_never_renew_cloud_tokens_while_cloud_owned_active_seats_do),
    )
    pairing_variants = (
        ("stale-retry-rewrites", "mutation rewriting an already rotated retry violates write-free idempotence", crash_retry_is_write_free_and_mixed_durable_state_converges),
        ("partial-line-replacement", "mutation replacing only one scoped token line leaves a mixed credential", successful_rotation_converges_scoped_tokens_and_preserves_unrelated_lines),
        ("unrelated-line-dropped", "mutation dropping unrelated env lines destroys user configuration", successful_rotation_converges_scoped_tokens_and_preserves_unrelated_lines),
        ("insecure-temp-mode", "mutation creating a group-readable temporary env file violates private rotation", successful_rotation_is_private_fsynced_compared_atomic_and_dirsynced),
        ("rename-without-compare", "mutation renaming without the original-image compare overwrites concurrent edits", concurrent_pairing_env_change_always_blocks_rename),
        ("previous-gate-widened", "mutation widening the seat or previous-token gate rotates the wrong pairing", rotation_results_match_the_exact_durable_input_lattice),
    )

    checks = []
    for mutation, invariant, predicate in cloud_variants:
        checks.append((_cloud_check(invariant, predicate, mutation), fmt_cloud, "counterexample"))
    for mutation, invariant, predicate in pairing_variants:
        checks.append((_pairing_check(invariant, predicate, mutation), fmt_pairing, "counterexample"))
    return checks
