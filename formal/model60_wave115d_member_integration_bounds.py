"""Model 60 — Wave 115D member engine, integration, config, and Hub boundaries.

Grounding in Wave 115D on origin/main:

- ``workers/xmtp-member/src/engines/index.ts`` rejects malformed engine
  environment without echoing operator-controlled values or control characters.
- ``workers/xmtp-member/src/engines/cliEngines.ts`` passes only whitelisted
  environment variables to generic CLI agents, closes the process group even
  after a normally exiting child, and rejects hard-linked output artifacts
  before reading them.
- ``workers/xmtp-member/src/configWrite/atomic.ts`` rejects hard-linked config
  targets before rotation and can purge all rotated backups after a successful
  removal; ``configWrite/remove.ts`` enables that purge for MCP removal.
- ``workers/xmtp-member/src/personalAgents/detect.ts`` sanitizes probe text
  before it enters helper views.
- ``workers/xmtp-member/src/helper/hubClient.ts`` validates heartbeat schema
  fail-closed before trusting reconciliation state.
- ``workers/xmtp-member/src/consentActions.ts`` bounds receipt resend backoff
  and persists a refreshed outbox before any network send.

Finite scope: secrets, control characters, hard links, malformed JSON, and
retry times are adversarial atoms. The machine models the security-relevant
ordering and fail-closed branches pinned by source anchors, not the TypeScript
runtime or filesystem itself.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave115d-member-engine-integration-config-hub-response-boundary"

Mutation = Literal[
    "none",
    "echo-env-secret",
    "echo-env-control",
    "copy-all-env",
    "skip-normal-exit-kill",
    "accept-hardlink-output",
    "skip-backup-purge",
    "unsafe-probe-version",
    "skip-heartbeat-schema",
    "no-receipt-backoff",
    "uncapped-receipt-backoff",
    "send-before-persist",
    "accept-target-hardlink",
]


@dataclass(frozen=True)
class Member115DState:
    phase: int = 0
    events: frozenset[str] = frozenset()
    env_parsed: bool = False
    env_error_echoes_secret: bool = False
    env_error_has_control: bool = False
    cli_spawned: bool = False
    cli_cross_secret_present: bool = False
    cli_closed: bool = False
    grandchild_alive: bool = False
    output_attempted: bool = False
    output_secret_leaked: bool = False
    removal_completed: bool = False
    backup_token_remaining: bool = False
    probe_completed: bool = False
    unsafe_probe_visible: bool = False
    heartbeat_completed: bool = False
    malformed_heartbeat_trusted: bool = False
    first_started: bool = False
    first_elapsed_ms: int = 0
    first_attempted: bool = False
    first_send: bool = False
    first_backoff_violation: bool = False
    capped_started: bool = False
    capped_elapsed_ms: int = 0
    capped_attempted: bool = False
    capped_send: bool = False
    capped_backoff_violation: bool = False
    refresh_attempted: bool = False
    unpersisted_network_send: bool = False
    atomic_edit_attempted: bool = False
    hardlink_target_overwritten: bool = False


INITIAL = (Member115DState(),)
FIRST_BACKOFF_MS = 30_000
CAPPED_BACKOFF_MS = 600_000


def _events(state: Member115DState, *events: str) -> frozenset[str]:
    return state.events | frozenset(events)


def steps(state: Member115DState, mutation: Mutation) -> Iterable[tuple[str, Member115DState]]:
    # A fixed protocol phase keeps the explicit state space small while preserving
    # the ordering that the production anchors enforce. Timing branches are the
    # only nondeterministic inputs.
    if state.phase == 0:
        yield "parse hostile invalid engine environment", replace(
            state,
            phase=1,
            events=_events(state, "validate-engine-env", "reject-invalid-env-before-use"),
            env_parsed=True,
            env_error_echoes_secret=mutation == "echo-env-secret",
            env_error_has_control=mutation == "echo-env-control",
        )
        return

    if state.phase == 1:
        yield "spawn generic cli agent with inherited parent environment", replace(
            state,
            phase=2,
            events=_events(state, "construct-cli-child-env", "copy-only-whitelisted-env" if mutation != "copy-all-env" else "copy-all-parent-env"),
            cli_spawned=True,
            cli_cross_secret_present=mutation == "copy-all-env",
        )
        return

    if state.phase == 2:
        normal_close_kill = mutation != "skip-normal-exit-kill"
        yield "normally exiting cli child reaches close event", replace(
            state,
            phase=3,
            events=_events(state, "child-close", "kill-process-group-on-normal-exit" if normal_close_kill else "skip-process-group-kill"),
            cli_closed=True,
            grandchild_alive=not normal_close_kill,
        )
        return

    if state.phase == 3:
        accept_hardlink = mutation == "accept-hardlink-output"
        yield "read codex output artifact that is a host hardlink", replace(
            state,
            phase=4,
            events=_events(state, "stat-output-artifact", "accept-hardlink-before-read" if accept_hardlink else "reject-hardlink-before-read"),
            output_attempted=True,
            output_secret_leaked=accept_hardlink,
        )
        return

    if state.phase == 4:
        purge = mutation != "skip-backup-purge"
        yield "remove personal-agent MCP configuration with token-bearing rotated backups", replace(
            state,
            phase=5,
            events=_events(state, "atomic-remove-config", "purge-rotated-backups" if purge else "leave-rotated-backups"),
            removal_completed=True,
            backup_token_remaining=not purge,
        )
        return

    if state.phase == 5:
        sanitize = mutation != "unsafe-probe-version"
        yield "personal agent probe emits control characters secret and private path", replace(
            state,
            phase=6,
            events=_events(state, "sanitize-probe-before-view" if sanitize else "raw-probe-enters-view"),
            probe_completed=True,
            unsafe_probe_visible=not sanitize,
        )
        return

    if state.phase == 6:
        validate = mutation != "skip-heartbeat-schema"
        yield "hub heartbeat response has malformed empty schema", replace(
            state,
            phase=7,
            events=_events(state, "validate-heartbeat-schema" if validate else "trust-unvalidated-heartbeat", "reject-malformed-heartbeat" if validate else "empty-trusted-reconciliation"),
            heartbeat_completed=True,
            malformed_heartbeat_trusted=not validate,
        )
        return

    if state.phase == 7:
        yield "first receipt resend failure records retry timestamp", replace(
            state,
            phase=8,
            events=_events(state, "record-first-receipt-failure"),
            first_started=True,
        )
        return

    if state.phase == 8:
        yield "first receipt backoff clock reaches 29999 ms", replace(state, phase=9, first_elapsed_ms=29_999)
        yield "first receipt backoff clock reaches 30001 ms", replace(state, phase=9, first_elapsed_ms=30_001)
        return

    if state.phase == 9:
        send = mutation == "no-receipt-backoff" or state.first_elapsed_ms >= FIRST_BACKOFF_MS
        violation = send and state.first_elapsed_ms < FIRST_BACKOFF_MS
        yield "maintenance tick considers first failed receipt", replace(
            state,
            phase=10,
            events=_events(state, "evaluate-first-receipt-backoff", "send-before-first-backoff-deadline" if violation else "first-retry-not-before-deadline"),
            first_attempted=True,
            first_send=send,
            first_backoff_violation=violation,
        )
        return

    if state.phase == 10:
        yield "eighth receipt resend failure records capped retry timestamp", replace(
            state,
            phase=11,
            events=_events(state, "record-capped-receipt-failure"),
            capped_started=True,
        )
        return

    if state.phase == 11:
        yield "capped receipt backoff clock reaches 599999 ms", replace(state, phase=12, capped_elapsed_ms=599_999)
        yield "capped receipt backoff clock reaches 600000 ms", replace(state, phase=12, capped_elapsed_ms=600_000)
        return

    if state.phase == 12:
        if mutation == "uncapped-receipt-backoff":
            send = state.capped_elapsed_ms >= FIRST_BACKOFF_MS
        else:
            send = state.capped_elapsed_ms >= CAPPED_BACKOFF_MS
        violation = send and state.capped_elapsed_ms < CAPPED_BACKOFF_MS
        yield "maintenance tick considers eighth failed receipt", replace(
            state,
            phase=13,
            events=_events(state, "evaluate-capped-receipt-backoff", "send-before-ten-minute-cap" if violation else "capped-retry-not-before-deadline"),
            capped_attempted=True,
            capped_send=send,
            capped_backoff_violation=violation,
        )
        return

    if state.phase == 13:
        send_first = mutation == "send-before-persist"
        yield "refresh expired receipt grant while queue persistence reports failure", replace(
            state,
            phase=14,
            events=_events(state, "send-before-durable-outbox" if send_first else "persist-refreshed-outbox-before-network", "fail-closed-before-network" if not send_first else "network-send-with-unpersisted-outbox"),
            refresh_attempted=True,
            unpersisted_network_send=send_first,
        )
        return

    if state.phase == 14:
        accept_target = mutation == "accept-target-hardlink"
        yield "atomic config edit sees hard-linked target", replace(
            state,
            phase=15,
            events=_events(state, "validate-target-before-rotate", "overwrite-hardlinked-target" if accept_target else "reject-hardlinked-target-before-rotate"),
            atomic_edit_attempted=True,
            hardlink_target_overwritten=accept_target,
        )
        return


# ── Real-code invariants ─────────────────────────────────────────────────


def invalid_engine_environment_never_echoes_operator_secret(state: Member115DState) -> bool:
    return not (state.env_parsed and state.env_error_echoes_secret)


def invalid_engine_environment_never_echoes_control_characters(state: Member115DState) -> bool:
    return not (state.env_parsed and state.env_error_has_control)


def generic_cli_child_environment_excludes_unrelated_provider_and_wallet_secrets(state: Member115DState) -> bool:
    return not (state.cli_spawned and state.cli_cross_secret_present)


def normal_cli_exit_closes_process_group_before_completion(state: Member115DState) -> bool:
    return not (state.cli_closed and state.grandchild_alive)


def hardlinked_codex_output_is_rejected_before_content_can_cross_output_channel(state: Member115DState) -> bool:
    return not (state.output_attempted and state.output_secret_leaked)


def successful_mcp_removal_purges_rotated_backups_containing_seat_token(state: Member115DState) -> bool:
    return not (state.removal_completed and state.backup_token_remaining)


def personal_agent_probe_text_is_sanitized_before_helper_views(state: Member115DState) -> bool:
    return not (state.probe_completed and state.unsafe_probe_visible)


def malformed_heartbeat_schema_fails_closed_before_trusted_reconciliation(state: Member115DState) -> bool:
    return not (state.heartbeat_completed and state.malformed_heartbeat_trusted)


def first_failed_receipt_resend_waits_for_initial_thirty_second_backoff(state: Member115DState) -> bool:
    return not state.first_backoff_violation


def repeated_failed_receipt_resend_backoff_is_capped_at_ten_minutes(state: Member115DState) -> bool:
    return not state.capped_backoff_violation


def refreshed_receipt_outbox_is_durable_before_any_network_send(state: Member115DState) -> bool:
    return not (state.refresh_attempted and state.unpersisted_network_send)


def atomic_config_write_rejects_hardlinked_target_before_rotation_or_overwrite(state: Member115DState) -> bool:
    return not (state.atomic_edit_attempted and state.hardlink_target_overwritten)


SPECS = (
    ("invalid engine environment never echoes operator secret", invalid_engine_environment_never_echoes_operator_secret),
    ("invalid engine environment never echoes control characters", invalid_engine_environment_never_echoes_control_characters),
    ("generic cli child environment excludes unrelated provider and wallet secrets", generic_cli_child_environment_excludes_unrelated_provider_and_wallet_secrets),
    ("normal cli exit closes process group before completion", normal_cli_exit_closes_process_group_before_completion),
    ("hardlinked codex output is rejected before content can cross output channel", hardlinked_codex_output_is_rejected_before_content_can_cross_output_channel),
    ("successful mcp removal purges rotated backups containing seat token", successful_mcp_removal_purges_rotated_backups_containing_seat_token),
    ("personal agent probe text is sanitized before helper views", personal_agent_probe_text_is_sanitized_before_helper_views),
    ("malformed heartbeat schema fails closed before trusted reconciliation", malformed_heartbeat_schema_fails_closed_before_trusted_reconciliation),
    ("first failed receipt resend waits for initial thirty second backoff", first_failed_receipt_resend_waits_for_initial_thirty_second_backoff),
    ("repeated failed receipt resend backoff is capped at ten minutes", repeated_failed_receipt_resend_backoff_is_capped_at_ten_minutes),
    ("refreshed receipt outbox is durable before any network send", refreshed_receipt_outbox_is_durable_before_any_network_send),
    ("atomic config write rejects hardlinked target before rotation or overwrite", atomic_config_write_rejects_hardlinked_target_before_rotation_or_overwrite),
)


def fmt(state: Member115DState) -> str:
    return (
        f"member115[env={state.env_error_echoes_secret}/{state.env_error_has_control}, "
        f"cli={state.cli_cross_secret_present}/{state.grandchild_alive}, "
        f"out={state.output_secret_leaked}, backups={state.backup_token_remaining}, "
        f"probe={state.unsafe_probe_visible}, hub={state.malformed_heartbeat_trusted}, "
        f"retry={state.first_elapsed_ms}/{state.capped_elapsed_ms}, send={state.unpersisted_network_send}, "
        f"atomic={state.hardlink_target_overwritten}]"
    )


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt, "proved") for name, predicate in SPECS]

    variants = (
        ("echo-env-secret", "mutation echoing invalid engine env values leaks operator-controlled secrets", invalid_engine_environment_never_echoes_operator_secret),
        ("echo-env-control", "mutation echoing invalid engine env values carries control characters into operator surfaces", invalid_engine_environment_never_echoes_control_characters),
        ("copy-all-env", "mutation copying all parent environment leaks unrelated provider and wallet secrets", generic_cli_child_environment_excludes_unrelated_provider_and_wallet_secrets),
        ("skip-normal-exit-kill", "mutation skipping normal-exit process-group cleanup leaves a detached grandchild", normal_cli_exit_closes_process_group_before_completion),
        ("accept-hardlink-output", "mutation accepting hardlinked output artifacts lets host content cross the output channel", hardlinked_codex_output_is_rejected_before_content_can_cross_output_channel),
        ("skip-backup-purge", "mutation skipping backup purge retains rotated files containing the removed seat token", successful_mcp_removal_purges_rotated_backups_containing_seat_token),
        ("unsafe-probe-version", "mutation admitting raw probe text exposes control secrets or private paths in helper views", personal_agent_probe_text_is_sanitized_before_helper_views),
        ("skip-heartbeat-schema", "mutation skipping heartbeat schema validation turns malformed JSON into trusted reconciliation", malformed_heartbeat_schema_fails_closed_before_trusted_reconciliation),
        ("no-receipt-backoff", "mutation removing receipt backoff retries every maintenance tick", first_failed_receipt_resend_waits_for_initial_thirty_second_backoff),
        ("uncapped-receipt-backoff", "mutation using uncapped short retry delay violates the ten minute high-count boundary", repeated_failed_receipt_resend_backoff_is_capped_at_ten_minutes),
        ("send-before-persist", "mutation sending before durable queue persistence publishes an unpersisted refreshed grant", refreshed_receipt_outbox_is_durable_before_any_network_send),
        ("accept-target-hardlink", "mutation accepting a hardlinked config target overwrites an attacker-controlled alias", atomic_config_write_rejects_hardlinked_target_before_rotation_or_overwrite),
    )
    return [(_check(invariant, predicate, mutation), fmt, "counterexample") for mutation, invariant, predicate in variants]
