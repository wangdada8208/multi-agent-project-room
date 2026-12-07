"""Model 35 — invite challenge binding, safe .env writes, Gmail attachment integrity, and history/loop persistence.

Grounding (real code at origin/main 9f1a306):

- ``workers/xmtp-member/src/inviteRegistration.ts`` signs only the server-issued
  six-line ``MAPR-XP1`` challenge whose action, invite resource, lower-case wallet
  address, one-time nonce, and strict UTC expiry exactly match the values sent to
  the nonce endpoint. ``signedProof`` validates that message before calling
  ``account.signMessage`` and throws ``bad_nonce_challenge`` otherwise.
- ``workers/xmtp-member/src/cliJoin.ts`` rejects control bytes in registration
  fields before writing, rejects every malformed key or unsafe value in
  ``writeEnvVars``, serializes only validated assignments, and delegates the write
  to ``writeTextSecure``. ``workers/xmtp-member/src/secureFile.ts`` serializes
  same-file writes, writes a unique ``0600`` temporary file, fsyncs it, atomically
  renames it, and fsyncs the containing directory.
- ``workers/xmtp-member/src/connectors/gmailReceipt.ts`` validates declared and
  response attachment sizes as safe integers in ``[0, 5 MiB]``, decodes only
  canonical base64url, enforces the decoded-byte cap, requires byte lengths to
  match every declared size, and only then emits ``attachmentSha256``.
- ``workers/xmtp-member/src/roomHistorySync.ts`` skips duplicates, self messages,
  non-strings, and system envelopes, passes surviving strings through
  ``roomTextForProcessing``, drops attachment-only empty text, and restores only
  extracted text. ``workers/xmtp-member/src/localLoop.ts`` sanitizes loop state
  and persists it through ``writeJsonSecure``; its reply-eligible loop guard
  pauses at six consecutive agent turns, emits at most one pause notice, and a
  human turn resets the chain.

Finite scope and honesty boundary: the invite/env machine uses symbolic challenge
and env-input variants rather than strings or cryptographic signatures.  It models
exactly the acceptance predicates and write ordering in the source, not EIP-191
cryptography.  The Gmail machine uses representative size and encoding classes;
it models the guard order and byte-length comparisons, not Gmail network behavior
or SHA-256 collisions.  The history machine uses one mixed batch that contains the
hostile classes fixed in Wave 91B.  The loop machine models reply-eligible turns,
because that is the boundary where the guard must suppress output.  The model does
not claim coverage of turn-policy mention detection, XMTP pagination ordering, or
filesystem crashes after a successful rename.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

InviteMutation = Literal[
    "none",
    "challenge-validation-skipped",
    "resource-binding-ignored",
    "address-binding-ignored",
    "nonce-binding-ignored",
    "newline-env-accepted",
    "env-key-regex-skipped",
    "env-direct-write-used",
]
GmailMutation = Literal[
    "none",
    "invalid-declared-size-accepted",
    "oversized-declared-size-accepted",
    "response-size-validation-skipped",
    "noncanonical-base64url-accepted",
    "declared-size-equality-skipped",
    "response-size-equality-skipped",
    "decoded-size-cap-skipped",
]
HistoryMutation = Literal[
    "none",
    "self-envelope-filter-removed",
    "seen-id-dedupe-removed",
    "attachment-strip-removed",
    "pure-attachment-skip-removed",
    "loop-state-nonatomic-write",
    "loop-guard-removed",
]

INVITE_MODEL = "invite-challenge-binding-and-env-write-safety"
GMAIL_MODEL = "gmail-attachment-canonical-base64url-and-size-integrity"
HISTORY_MODEL = "room-history-sync-envelope-strip-and-loop-state-atomicity"

GMAIL_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
LOOP_GUARD_LIMIT = 6


# ── Invite challenge binding and atomic .env writes ─────────────────────────

CHALLENGE_SCENARIOS = (
    "canonical",
    "wrong-action",
    "wrong-resource",
    "wrong-address",
    "wrong-nonce",
    "wrong-format",
    "bad-expiry",
    "control-token",
    "control-nonce",
    "overlong-token",
)
ENV_SCENARIOS = (
    "clean",
    "newline-agent-token",
    "nul-room-id",
    "newline-existing-value",
    "invalid-existing-key",
)


def challenge_facts(scenario: str) -> dict[str, bool]:
    facts = {
        "format_valid": True,
        "action_matches": True,
        "resource_matches": True,
        "address_matches": True,
        "nonce_matches": True,
        "expiry_valid": True,
        "token_valid": True,
        "nonce_valid": True,
    }
    if scenario == "wrong-action":
        facts["action_matches"] = False
    elif scenario == "wrong-resource":
        facts["resource_matches"] = False
    elif scenario == "wrong-address":
        facts["address_matches"] = False
    elif scenario == "wrong-nonce":
        facts["nonce_matches"] = False
    elif scenario == "wrong-format":
        facts["format_valid"] = False
    elif scenario == "bad-expiry":
        facts["expiry_valid"] = False
    elif scenario == "control-token":
        facts["token_valid"] = False
    elif scenario == "control-nonce":
        facts["nonce_valid"] = False
    elif scenario == "overlong-token":
        facts["token_valid"] = False
    return facts


def env_facts(scenario: str) -> dict[str, bool]:
    return {
        "registration_unsafe": scenario in ("newline-agent-token", "nul-room-id"),
        "value_unsafe": scenario in ("newline-agent-token", "nul-room-id", "newline-existing-value"),
        "key_invalid": scenario == "invalid-existing-key",
        "sensitive_injection": scenario == "newline-agent-token",
    }


@dataclass(frozen=True)
class InviteState:
    mode: str  # start / challenge / env

    challenge_scenario: str = ""
    challenge_stage: str = "idle"  # idle / received / done
    challenge_validation_ran: bool = False
    challenge_signed: bool = False
    challenge_rejected: bool = False

    env_scenario: str = ""
    env_stage: str = "idle"  # idle / registration-check / env-write-check / serialize / write / done
    env_rejected: bool = False
    env_rejection: str = ""
    env_write_completed: bool = False
    env_injected_sensitive_assignment: bool = False
    env_invalid_key_written: bool = False
    env_atomic_write: bool = False
    env_mode0600: bool = False
    env_rename_write: bool = False
    env_fsync_write: bool = False


INVITE_INITIAL = InviteState(mode="start")


def challenge_validation_accepts(scenario: str, mutation: InviteMutation) -> bool:
    facts = challenge_facts(scenario)
    accepted = (
        facts["format_valid"]
        and facts["action_matches"]
        and facts["expiry_valid"]
        and facts["token_valid"]
        and facts["nonce_valid"]
    )
    if mutation != "resource-binding-ignored":
        accepted = accepted and facts["resource_matches"]
    if mutation != "address-binding-ignored":
        accepted = accepted and facts["address_matches"]
    if mutation != "nonce-binding-ignored":
        accepted = accepted and facts["nonce_matches"]
    return accepted


def invite_challenge_steps(state: InviteState, mutation: InviteMutation) -> Iterable[tuple[str, InviteState]]:
    if state.challenge_stage == "idle":
        yield f"the nonce endpoint supplies a {state.challenge_scenario} challenge", replace(
            state, challenge_stage="received"
        )
        return
    if state.challenge_stage != "received":
        return

    if mutation == "challenge-validation-skipped":
        yield "mutation: the client signs the server-supplied text without running the canonical challenge validator", replace(
            state,
            challenge_stage="done",
            challenge_validation_ran=False,
            challenge_signed=True,
        )
        return

    if challenge_validation_accepts(state.challenge_scenario, mutation):
        yield "the exact canonical invite challenge passes validation and the wallet signs it", replace(
            state,
            challenge_stage="done",
            challenge_validation_ran=True,
            challenge_signed=True,
        )
        return

    yield "the canonical challenge validator rejects the supplied text before any signature", replace(
        state,
        challenge_stage="done",
        challenge_validation_ran=True,
        challenge_rejected=True,
    )


def invite_env_steps(state: InviteState, mutation: InviteMutation) -> Iterable[tuple[str, InviteState]]:
    facts = env_facts(state.env_scenario)
    unsafe_values_accepted = mutation == "newline-env-accepted"
    invalid_keys_accepted = mutation == "env-key-regex-skipped"

    if state.env_stage == "idle":
        yield f"join receives registration fields and existing .env entries for {state.env_scenario}", replace(
            state, env_stage="registration-check"
        )
        return

    if state.env_stage == "registration-check":
        if facts["registration_unsafe"] and not unsafe_values_accepted:
            yield "joinWithInvite rejects a control byte in a Hub registration field with invalid_registration_field", replace(
                state,
                env_stage="done",
                env_rejected=True,
                env_rejection="invalid_registration_field",
            )
            return
        yield "the Hub registration fields pass the control-byte boundary", replace(
            state, env_stage="env-write-check"
        )
        return

    if state.env_stage == "env-write-check":
        value_bad = facts["value_unsafe"] and not unsafe_values_accepted
        key_bad = facts["key_invalid"] and not invalid_keys_accepted
        if value_bad or key_bad:
            yield "writeEnvVars rejects an unsafe value or malformed key before serialization", replace(
                state,
                env_stage="done",
                env_rejected=True,
                env_rejection="unsafe_env_value",
            )
            return
        yield "writeEnvVars accepts only shell-safe keys and single-line NUL-free values", replace(
            state, env_stage="serialize"
        )
        return

    if state.env_stage == "serialize":
        injected = facts["sensitive_injection"] and unsafe_values_accepted
        invalid_key_written = facts["key_invalid"] and invalid_keys_accepted
        yield "writeEnvVars serializes the validated assignments in deterministic order", replace(
            state,
            env_stage="write",
            env_injected_sensitive_assignment=injected,
            env_invalid_key_written=invalid_key_written,
        )
        return

    if state.env_stage == "write":
        secure = mutation != "env-direct-write-used"
        if secure:
            action = "writeTextSecure writes a 0600 temporary file, fsyncs it, atomically renames it, and fsyncs the directory"
        else:
            action = "mutation: the .env write bypasses writeTextSecure and uses a direct non-atomic write"
        yield action, replace(
            state,
            env_stage="done",
            env_write_completed=True,
            env_atomic_write=secure,
            env_mode0600=secure,
            env_rename_write=secure,
            env_fsync_write=secure,
        )


def invite_steps(state: InviteState, mutation: InviteMutation) -> Iterable[tuple[str, InviteState]]:
    if state.mode == "start":
        for scenario in CHALLENGE_SCENARIOS:
            yield f"enter invite challenge scenario {scenario}", replace(
                state, mode="challenge", challenge_scenario=scenario
            )
        for scenario in ENV_SCENARIOS:
            yield f"enter .env write scenario {scenario}", replace(
                state, mode="env", env_scenario=scenario
            )
        return
    if state.mode == "challenge":
        yield from invite_challenge_steps(state, mutation)
        return
    yield from invite_env_steps(state, mutation)


def signatures_only_follow_exact_canonical_challenge_format(state: InviteState) -> bool:
    if state.mode != "challenge" or not state.challenge_signed:
        return True
    facts = challenge_facts(state.challenge_scenario)
    return (
        facts["format_valid"]
        and facts["action_matches"]
        and facts["expiry_valid"]
        and facts["token_valid"]
        and facts["nonce_valid"]
    )


def signed_challenge_resource_is_exact_current_invite_token(state: InviteState) -> bool:
    if state.mode != "challenge" or not state.challenge_signed:
        return True
    facts = challenge_facts(state.challenge_scenario)
    return facts["resource_matches"] and facts["token_valid"]


def signed_challenge_address_is_exact_current_wallet(state: InviteState) -> bool:
    if state.mode != "challenge" or not state.challenge_signed:
        return True
    return challenge_facts(state.challenge_scenario)["address_matches"]


def signed_challenge_nonce_is_exact_issued_nonce(state: InviteState) -> bool:
    if state.mode != "challenge" or not state.challenge_signed:
        return True
    facts = challenge_facts(state.challenge_scenario)
    return facts["nonce_matches"] and facts["nonce_valid"]


def env_control_values_never_write_or_inject_sensitive_assignments(state: InviteState) -> bool:
    if state.mode != "env" or not state.env_write_completed:
        return True
    facts = env_facts(state.env_scenario)
    return not facts["value_unsafe"] and not state.env_injected_sensitive_assignment


def env_key_names_are_shell_safe_before_any_write(state: InviteState) -> bool:
    if state.mode != "env" or not state.env_write_completed:
        return True
    return not env_facts(state.env_scenario)["key_invalid"] and not state.env_invalid_key_written


def env_writes_use_atomic_write_text_secure_path(state: InviteState) -> bool:
    if state.mode != "env" or not state.env_write_completed:
        return True
    return state.env_atomic_write and state.env_mode0600 and state.env_rename_write and state.env_fsync_write


def fmt_invite(state: InviteState) -> str:
    if state.mode == "challenge":
        return (
            f"mode=challenge, scenario={state.challenge_scenario}, stage={state.challenge_stage}, "
            f"validationRan={state.challenge_validation_ran}, signed={state.challenge_signed}, rejected={state.challenge_rejected}"
        )
    if state.mode == "env":
        return (
            f"mode=env, scenario={state.env_scenario}, stage={state.env_stage}, rejected={state.env_rejected}/{state.env_rejection}, "
            f"written={state.env_write_completed}, injected={state.env_injected_sensitive_assignment}, "
            f"invalidKey={state.env_invalid_key_written}, secure={state.env_atomic_write}/{state.env_mode0600}/{state.env_rename_write}/{state.env_fsync_write}"
        )
    return f"mode={state.mode}"


# ── Gmail canonical base64url and attachment-size integrity ─────────────────

GMAIL_SCENARIOS = (
    "valid-canonical",
    "missing-declared-size",
    "negative-declared-size",
    "fractional-declared-size",
    "oversized-declared-size",
    "response-size-negative",
    "response-size-oversized",
    "bad-base64url-character",
    "bad-base64url-padding",
    "noncanonical-base64url",
    "declared-size-mismatch",
    "response-size-mismatch",
    "decoded-oversized",
)


def gmail_facts(scenario: str) -> dict[str, int | bool | None]:
    facts: dict[str, int | bool | None] = {
        "declared_present": True,
        "declared_safe_integer": True,
        "declared_size": 2,
        "response_present": True,
        "response_safe_integer": True,
        "response_size": 2,
        "encoding_canonical": True,
        "decoded_len": 2,
    }
    if scenario == "missing-declared-size":
        facts["declared_present"] = False
        facts["declared_safe_integer"] = False
        facts["declared_size"] = None
    elif scenario == "negative-declared-size":
        facts["declared_safe_integer"] = False
        facts["declared_size"] = -1
    elif scenario == "fractional-declared-size":
        facts["declared_safe_integer"] = False
        facts["declared_size"] = None
    elif scenario == "oversized-declared-size":
        facts["declared_size"] = GMAIL_ATTACHMENT_MAX_BYTES + 1
    elif scenario == "response-size-negative":
        facts["response_safe_integer"] = False
        facts["response_size"] = -1
    elif scenario == "response-size-oversized":
        facts["response_size"] = GMAIL_ATTACHMENT_MAX_BYTES + 1
    elif scenario == "bad-base64url-character":
        facts["encoding_canonical"] = False
    elif scenario == "bad-base64url-padding":
        facts["encoding_canonical"] = False
    elif scenario == "noncanonical-base64url":
        facts["encoding_canonical"] = False
    elif scenario == "declared-size-mismatch":
        facts["declared_size"] = 3
    elif scenario == "response-size-mismatch":
        facts["response_size"] = 3
    elif scenario == "decoded-oversized":
        facts["decoded_len"] = GMAIL_ATTACHMENT_MAX_BYTES + 1
    return facts


def declared_invalid_scenario(scenario: str) -> bool:
    return scenario in ("missing-declared-size", "negative-declared-size", "fractional-declared-size")


def response_invalid_scenario(scenario: str) -> bool:
    return scenario in ("response-size-negative", "response-size-oversized")


def encoding_invalid_scenario(scenario: str) -> bool:
    return scenario in ("bad-base64url-character", "bad-base64url-padding", "noncanonical-base64url")


@dataclass(frozen=True)
class GmailState:
    mode: str  # start / attachment
    scenario: str = ""
    stage: str = "idle"  # idle / metadata / download / response / encoding / cap / declared-equality / response-equality / done
    rejected: bool = False
    rejection_stage: str = ""
    downloaded: bool = False
    decoded: bool = False
    invalid_declared_passed: bool = False
    oversized_declared_passed: bool = False
    invalid_response_passed: bool = False
    noncanonical_decoded: bool = False
    oversize_passed_decoded_cap: bool = False
    digest_emitted: bool = False
    digest_bytes_len: int = 0
    digest_declared_size: int = 0
    digest_response_size: int = 0
    digest_response_present: bool = False


GMAIL_INITIAL = GmailState(mode="start")


def gmail_steps(state: GmailState, mutation: GmailMutation) -> Iterable[tuple[str, GmailState]]:
    if state.mode == "start":
        for scenario in GMAIL_SCENARIOS:
            yield f"enter Gmail attachment scenario {scenario}", replace(state, mode="attachment", scenario=scenario)
        return
    if state.stage == "done":
        return

    facts = gmail_facts(state.scenario)
    declared_size = facts["declared_size"]
    response_size = facts["response_size"]
    decoded_len = int(facts["decoded_len"] or 0)
    declared_missing_or_invalid = not bool(facts["declared_present"]) or not bool(facts["declared_safe_integer"])
    declared_oversized = isinstance(declared_size, int) and declared_size > GMAIL_ATTACHMENT_MAX_BYTES
    response_invalid = bool(facts["response_present"]) and (
        not bool(facts["response_safe_integer"])
        or (isinstance(response_size, int) and response_size > GMAIL_ATTACHMENT_MAX_BYTES)
    )

    if state.stage == "idle":
        yield f"the connector inspects attachment metadata for {state.scenario}", replace(state, stage="metadata")
        return

    if state.stage == "metadata":
        if declared_missing_or_invalid and mutation != "invalid-declared-size-accepted":
            yield "requiredAttachmentSize rejects missing, negative, or non-safe-integer metadata before download", replace(
                state, stage="done", rejected=True, rejection_stage="declared-validation"
            )
            return
        if declared_oversized and mutation != "oversized-declared-size-accepted":
            yield "requiredAttachmentSize rejects a declared size over 5 MiB before download", replace(
                state, stage="done", rejected=True, rejection_stage="declared-validation"
            )
            return
        yield "the declared-size boundary admits the attachment metadata and the connector downloads the attachment body", replace(
            state,
            stage="download",
            downloaded=True,
            invalid_declared_passed=declared_missing_or_invalid,
            oversized_declared_passed=declared_oversized,
        )
        return

    if state.stage == "download":
        yield "the bounded attachment response is read and its optional size metadata is inspected", replace(
            state, stage="response"
        )
        return

    if state.stage == "response":
        if response_invalid and mutation != "response-size-validation-skipped":
            yield "optionalAttachmentSize rejects invalid or over-5-MiB response metadata before decode", replace(
                state, stage="done", rejected=True, rejection_stage="response-validation"
            )
            return
        yield "the response-size boundary admits the attachment payload for decoding", replace(
            state, stage="encoding", invalid_response_passed=response_invalid
        )
        return

    if state.stage == "encoding":
        encoding_invalid = not bool(facts["encoding_canonical"])
        if encoding_invalid and mutation != "noncanonical-base64url-accepted":
            yield "decodeAttachmentBase64Url rejects illegal characters, padding, or non-canonical bits before decode", replace(
                state, stage="done", rejected=True, rejection_stage="encoding-validation"
            )
            return
        yield "the canonical base64url payload is decoded into bytes", replace(
            state,
            stage="cap",
            decoded=True,
            noncanonical_decoded=encoding_invalid,
        )
        return

    if state.stage == "cap":
        oversized = decoded_len > GMAIL_ATTACHMENT_MAX_BYTES
        if oversized and mutation != "decoded-size-cap-skipped":
            yield "the explicit decoded-byte cap rejects more than 5 MiB before size matching", replace(
                state, stage="done", rejected=True, rejection_stage="decoded-cap"
            )
            return
        yield "the decoded-byte cap admits the buffer for declared-size comparison", replace(
            state,
            stage="declared-equality",
            oversize_passed_decoded_cap=oversized,
        )
        return

    if state.stage == "declared-equality":
        comparable = isinstance(declared_size, int) and declared_size >= 0
        mismatched = comparable and decoded_len != declared_size
        if mismatched and mutation != "declared-size-equality-skipped":
            yield "the decoded byte length fails the declared-size equality check and no digest is emitted", replace(
                state, stage="done", rejected=True, rejection_stage="declared-equality"
            )
            return
        yield "the decoded byte length passes the declared-size comparison", replace(
            state, stage="response-equality"
        )
        return

    if state.stage == "response-equality":
        comparable = (
            bool(facts["response_present"])
            and isinstance(response_size, int)
            and response_size >= 0
        )
        mismatched = comparable and decoded_len != response_size
        if mismatched and mutation != "response-size-equality-skipped":
            yield "the decoded byte length fails the response-size equality check and no digest is emitted", replace(
                state, stage="done", rejected=True, rejection_stage="response-equality"
            )
            return
        yield "all integrity checks pass and attachmentSha256 is emitted for the decoded bytes", replace(
            state,
            stage="done",
            digest_emitted=True,
            digest_bytes_len=decoded_len,
            digest_declared_size=declared_size if isinstance(declared_size, int) and declared_size >= 0 else -1,
            digest_response_size=response_size if isinstance(response_size, int) and response_size >= 0 else -1,
            digest_response_present=bool(facts["response_present"]),
        )


def invalid_declared_sizes_never_reach_download_decode_or_digest(state: GmailState) -> bool:
    if state.mode != "attachment" or not declared_invalid_scenario(state.scenario):
        return True
    return not state.downloaded and not state.decoded and not state.digest_emitted and not state.invalid_declared_passed


def oversized_declared_sizes_never_reach_download_decode_or_digest(state: GmailState) -> bool:
    if state.mode != "attachment" or state.scenario != "oversized-declared-size":
        return True
    return not state.downloaded and not state.decoded and not state.digest_emitted and not state.oversized_declared_passed


def invalid_response_sizes_never_reach_decode_or_digest(state: GmailState) -> bool:
    if state.mode != "attachment" or not response_invalid_scenario(state.scenario):
        return True
    return not state.decoded and not state.digest_emitted and not state.invalid_response_passed


def noncanonical_base64url_never_decodes_or_produces_digest(state: GmailState) -> bool:
    if state.mode != "attachment" or not encoding_invalid_scenario(state.scenario):
        return True
    return not state.decoded and not state.digest_emitted and not state.noncanonical_decoded


def digest_bytes_always_match_declared_size(state: GmailState) -> bool:
    if state.mode != "attachment" or not state.digest_emitted:
        return True
    return state.digest_bytes_len == state.digest_declared_size


def digest_bytes_always_match_response_size_when_present(state: GmailState) -> bool:
    if state.mode != "attachment" or not state.digest_emitted or not state.digest_response_present:
        return True
    return state.digest_bytes_len == state.digest_response_size


def oversized_decoded_bytes_never_pass_explicit_size_cap(state: GmailState) -> bool:
    if state.mode != "attachment":
        return True
    facts = gmail_facts(state.scenario)
    if int(facts["decoded_len"] or 0) <= GMAIL_ATTACHMENT_MAX_BYTES:
        return True
    return not state.oversize_passed_decoded_cap and not state.digest_emitted


def fmt_gmail(state: GmailState) -> str:
    if state.mode == "attachment":
        return (
            f"mode=attachment, scenario={state.scenario}, stage={state.stage}, rejected={state.rejected}/{state.rejection_stage}, "
            f"downloaded={state.downloaded}, decoded={state.decoded}, digest={state.digest_emitted}, "
            f"invalidDeclared={state.invalid_declared_passed}, oversizedDeclared={state.oversized_declared_passed}, "
            f"invalidResponse={state.invalid_response_passed}, noncanonical={state.noncanonical_decoded}, "
            f"oversizeCapPassed={state.oversize_passed_decoded_cap}"
        )
    return f"mode={state.mode}"


# ── History envelope stripping, dedupe, loop persistence, and guard ─────────

HISTORY_BATCH = (
    ("valid-1", "peer", "plain", "ordinary text"),
    ("self-1", "self", "plain", "self text"),
    ("envelope-1", "peer", "envelope", "system envelope"),
    ("dup-1", "peer", "plain", "duplicate text"),
    ("dup-1", "peer", "plain", "duplicate text"),
    ("attachment-inline", "peer", "attachment-with-text", "MAPRA1|raw-key-ciphertext|visible human text"),
    ("attachment-pure", "peer", "pure-attachment", "MAPRA1|raw-key-ciphertext"),
    ("attachment-chunk", "peer", "pure-attachment", "MAPRA1C|raw-chunk-ciphertext"),
)
GUARD_PLAN = ("agent", "agent", "agent", "agent", "agent", "agent", "agent", "human", "agent")
SAVE_SCENARIOS = ("finite-chain", "nonfinite-chain")


@dataclass(frozen=True)
class HistoryState:
    mode: str  # start / history / guard / save

    history_index: int = 0
    seen_ids: tuple[str, ...] = ()
    restored_ids: tuple[str, ...] = ()
    restored_texts: tuple[str, ...] = ()
    self_restored: bool = False
    envelope_restored: bool = False
    duplicate_restored: bool = False
    raw_attachment_restored: bool = False
    pure_attachment_restored: bool = False
    empty_reply_triggered: bool = False
    attachment_text_mismatch: bool = False

    guard_index: int = 0
    agent_chain: int = 0
    normal_reply_after_guard: bool = False
    guard_notice_count: int = 0
    human_reset_failed: bool = False

    save_scenario: str = ""
    save_stage: str = "idle"  # idle / received / sanitized / done
    save_input_chain_finite: bool = True
    sanitized_agent_chain: int = -1
    snapshot_taken: bool = False
    stored_chain_finite_nonnegative: bool = False
    stored_status_active: bool = False
    loop_write_completed: bool = False
    loop_atomic_write: bool = False
    loop_mode0600: bool = False
    loop_rename_write: bool = False
    loop_fsync_write: bool = False


HISTORY_INITIAL = HistoryState(mode="start")


def history_sync_steps(state: HistoryState, mutation: HistoryMutation) -> Iterable[tuple[str, HistoryState]]:
    if state.history_index >= len(HISTORY_BATCH):
        return
    message_id, sender, kind, raw = HISTORY_BATCH[state.history_index]
    seen = message_id in state.seen_ids
    next_seen = state.seen_ids if seen else tuple(sorted(state.seen_ids + (message_id,)))
    index = state.history_index + 1

    if seen and mutation != "seen-id-dedupe-removed":
        yield f"seenIds drops duplicate history message {message_id} before restore", replace(
            state,
            history_index=index,
            seen_ids=next_seen,
        )
        return

    if sender == "self" and mutation != "self-envelope-filter-removed":
        yield "history sync skips a message sent by this member identity", replace(
            state,
            history_index=index,
            seen_ids=next_seen,
        )
        return

    if kind == "envelope" and mutation != "self-envelope-filter-removed":
        yield "history sync skips a system envelope before restore", replace(
            state,
            history_index=index,
            seen_ids=next_seen,
        )
        return

    restored_ids = state.restored_ids
    restored_texts = state.restored_texts
    duplicate_restored = state.duplicate_restored
    self_restored = state.self_restored
    envelope_restored = state.envelope_restored
    raw_attachment_restored = state.raw_attachment_restored
    pure_attachment_restored = state.pure_attachment_restored
    empty_reply_triggered = state.empty_reply_triggered
    attachment_text_mismatch = state.attachment_text_mismatch
    text = raw

    if kind == "attachment-with-text":
        if mutation == "attachment-strip-removed":
            text = raw
        else:
            text = "visible human text"
    elif kind == "pure-attachment":
        if mutation == "attachment-strip-removed":
            text = raw
        else:
            text = ""
            if mutation != "pure-attachment-skip-removed":
                yield f"history sync skips attachment-only message {message_id} instead of restoring empty text", replace(
                    state,
                    history_index=index,
                    seen_ids=next_seen,
                )
                return
            pure_attachment_restored = True

    if kind.startswith("attachment") and text.startswith(("MAPRA1|", "MAPRA1C|")):
        raw_attachment_restored = True
    if kind == "attachment-with-text" and text != "visible human text":
        attachment_text_mismatch = True
    if kind == "pure-attachment" and text == "":
        empty_reply_triggered = True

    if message_id in state.restored_ids:
        duplicate_restored = True
    if sender == "self":
        self_restored = True
    if kind == "envelope":
        envelope_restored = True
    restored_ids += (message_id,)
    restored_texts += (text,)
    yield f"history sync restores {message_id} as processed room text", replace(
        state,
        history_index=index,
        seen_ids=next_seen,
        restored_ids=restored_ids,
        restored_texts=restored_texts,
        self_restored=self_restored,
        envelope_restored=envelope_restored,
        duplicate_restored=duplicate_restored,
        raw_attachment_restored=raw_attachment_restored,
        pure_attachment_restored=pure_attachment_restored,
        empty_reply_triggered=empty_reply_triggered,
        attachment_text_mismatch=attachment_text_mismatch,
    )


def guard_steps(state: HistoryState, mutation: HistoryMutation) -> Iterable[tuple[str, HistoryState]]:
    if state.guard_index >= len(GUARD_PLAN):
        return
    sender = GUARD_PLAN[state.guard_index]
    previous_chain = state.agent_chain
    chain = previous_chain + 1 if sender == "agent" else 0
    notice_count = state.guard_notice_count
    normal_after_guard = state.normal_reply_after_guard

    if mutation != "loop-guard-removed" and sender == "agent" and chain >= LOOP_GUARD_LIMIT:
        if previous_chain < LOOP_GUARD_LIMIT:
            notice_count += 1
            action = "the loop guard emits its one pause notice at six consecutive agent turns"
        else:
            action = "the loop guard stays silent after the pause boundary"
    else:
        action = f"a reply-eligible {sender} turn receives the normal local-loop reply"
        if sender == "agent" and chain >= LOOP_GUARD_LIMIT:
            normal_after_guard = True
            if mutation == "loop-guard-removed":
                action = "mutation: the removed loop guard allows a normal reply after six consecutive agent turns"

    human_reset_failed = state.human_reset_failed or (sender == "human" and chain != 0)
    yield action, replace(
        state,
        guard_index=state.guard_index + 1,
        agent_chain=chain,
        normal_reply_after_guard=normal_after_guard,
        guard_notice_count=notice_count,
        human_reset_failed=human_reset_failed,
    )


def save_steps(state: HistoryState, mutation: HistoryMutation) -> Iterable[tuple[str, HistoryState]]:
    if state.save_stage == "idle":
        finite = state.save_scenario == "finite-chain"
        yield "saveLoopState receives a loop state with a finite or symbolically non-finite agentChain", replace(
            state,
            save_stage="received",
            save_input_chain_finite=finite,
        )
        return
    if state.save_stage == "received":
        sanitized = 3 if state.save_input_chain_finite else 0
        yield "saveLoopState copies the state, omits message text, coerces a non-finite agentChain to zero, and snapshots JSON before writing", replace(
            state,
            save_stage="sanitized",
            sanitized_agent_chain=sanitized,
            snapshot_taken=True,
            stored_chain_finite_nonnegative=sanitized >= 0,
            stored_status_active=True,
        )
        return
    if state.save_stage == "sanitized":
        secure = mutation != "loop-state-nonatomic-write"
        action = "writeJsonSecure serializes the snapshot through the 0600 atomic rename and fsync path"
        if not secure:
            action = "mutation: saveLoopState falls back to a direct non-atomic writeFile"
        yield action, replace(
            state,
            save_stage="done",
            loop_write_completed=True,
            loop_atomic_write=secure,
            loop_mode0600=secure,
            loop_rename_write=secure,
            loop_fsync_write=secure,
        )


def history_steps(state: HistoryState, mutation: HistoryMutation) -> Iterable[tuple[str, HistoryState]]:
    if state.mode == "start":
        yield "enter one mixed hostile history batch", replace(state, mode="history")
        yield "enter reply-eligible loop guard turns", replace(state, mode="guard")
        for scenario in SAVE_SCENARIOS:
            yield f"enter loop state save scenario {scenario}", replace(
                state, mode="save", save_scenario=scenario
            )
        return
    if state.mode == "history":
        yield from history_sync_steps(state, mutation)
        return
    if state.mode == "guard":
        yield from guard_steps(state, mutation)
        return
    yield from save_steps(state, mutation)


def restored_history_never_contains_self_or_system_envelopes(state: HistoryState) -> bool:
    if state.mode != "history":
        return True
    return not state.self_restored and not state.envelope_restored


def restored_history_ids_never_duplicate(state: HistoryState) -> bool:
    if state.mode != "history":
        return True
    return not state.duplicate_restored and len(set(state.restored_ids)) == len(state.restored_ids)


def encrypted_attachment_payload_never_enters_restored_history_text(state: HistoryState) -> bool:
    if state.mode != "history":
        return True
    raw_frame_in_texts = any(text.startswith(("MAPRA1|", "MAPRA1C|")) for text in state.restored_texts)
    return not state.raw_attachment_restored and not state.attachment_text_mismatch and not raw_frame_in_texts


def attachment_only_history_messages_never_restore_empty_text(state: HistoryState) -> bool:
    if state.mode != "history":
        return True
    return not state.pure_attachment_restored and not state.empty_reply_triggered


def loop_state_writes_use_atomic_private_json_snapshot(state: HistoryState) -> bool:
    if state.mode != "save" or not state.loop_write_completed:
        return True
    return (
        state.snapshot_taken
        and state.stored_chain_finite_nonnegative
        and state.stored_status_active
        and state.loop_atomic_write
        and state.loop_mode0600
        and state.loop_rename_write
        and state.loop_fsync_write
    )


def loop_guard_pauses_reply_eligible_agent_chain_and_human_resets(state: HistoryState) -> bool:
    if state.mode != "guard":
        return True
    return (
        state.agent_chain >= 0
        and not state.normal_reply_after_guard
        and state.guard_notice_count <= 1
        and not state.human_reset_failed
    )


def fmt_history(state: HistoryState) -> str:
    if state.mode == "history":
        return (
            f"mode=history, index={state.history_index}, restored={state.restored_ids}, self={state.self_restored}, "
            f"envelope={state.envelope_restored}, duplicate={state.duplicate_restored}, rawAttachment={state.raw_attachment_restored}, "
            f"pureAttachment={state.pure_attachment_restored}, emptyReply={state.empty_reply_triggered}"
        )
    if state.mode == "guard":
        return (
            f"mode=guard, index={state.guard_index}, chain={state.agent_chain}, normalAfterGuard={state.normal_reply_after_guard}, "
            f"notices={state.guard_notice_count}, humanResetFailed={state.human_reset_failed}"
        )
    if state.mode == "save":
        return (
            f"mode=save, scenario={state.save_scenario}, stage={state.save_stage}, snapshot={state.snapshot_taken}, "
            f"written={state.loop_write_completed}, secure={state.loop_atomic_write}/{state.loop_mode0600}/{state.loop_rename_write}/{state.loop_fsync_write}"
        )
    return f"mode={state.mode}"


# ── Harness registration ────────────────────────────────────────────────────


def _invite_check(invariant: str, predicate, mutation: InviteMutation = "none", label: str | None = None):
    mutation_label = label or mutation
    return bfs_check(
        model=INVITE_MODEL if mutation == "none" else f"{INVITE_MODEL}/{mutation_label}",
        invariant=invariant,
        initial=(INVITE_INITIAL,),
        successors=lambda state: invite_steps(state, mutation),
        holds=predicate,
    )


def _gmail_check(invariant: str, predicate, mutation: GmailMutation = "none", label: str | None = None):
    mutation_label = label or mutation
    return bfs_check(
        model=GMAIL_MODEL if mutation == "none" else f"{GMAIL_MODEL}/{mutation_label}",
        invariant=invariant,
        initial=(GMAIL_INITIAL,),
        successors=lambda state: gmail_steps(state, mutation),
        holds=predicate,
    )


def _history_check(invariant: str, predicate, mutation: HistoryMutation = "none", label: str | None = None):
    mutation_label = label or mutation
    return bfs_check(
        model=HISTORY_MODEL if mutation == "none" else f"{HISTORY_MODEL}/{mutation_label}",
        invariant=invariant,
        initial=(HISTORY_INITIAL,),
        successors=lambda state: history_steps(state, mutation),
        holds=predicate,
    )


INVITE_SPECS = (
    ("wallet signatures follow only the exact six-line canonical challenge format, action, expiry, and safe token/nonce inputs", signatures_only_follow_exact_canonical_challenge_format),
    ("a signed challenge resource is exactly the current invite token", signed_challenge_resource_is_exact_current_invite_token),
    ("a signed challenge address is exactly the current lower-case wallet address", signed_challenge_address_is_exact_current_wallet),
    ("a signed challenge nonce is exactly the server-issued one-time nonce", signed_challenge_nonce_is_exact_issued_nonce),
    ("control-byte env values never complete a write or inject a sensitive assignment", env_control_values_never_write_or_inject_sensitive_assignments),
    ("malformed env key names never complete a write", env_key_names_are_shell_safe_before_any_write),
    ("every completed .env write uses the atomic 0600 writeTextSecure rename and fsync path", env_writes_use_atomic_write_text_secure_path),
)

GMAIL_SPECS = (
    ("missing, negative, or non-safe-integer declared sizes never reach download, decode, or digest", invalid_declared_sizes_never_reach_download_decode_or_digest),
    ("a declared size over 5 MiB never reaches download, decode, or digest", oversized_declared_sizes_never_reach_download_decode_or_digest),
    ("invalid or over-5-MiB response size metadata never reaches decode or digest", invalid_response_sizes_never_reach_decode_or_digest),
    ("illegal, badly padded, or non-canonical base64url never decodes or produces a digest", noncanonical_base64url_never_decodes_or_produces_digest),
    ("an emitted attachment digest always matches the declared byte size", digest_bytes_always_match_declared_size),
    ("an emitted attachment digest always matches response byte size when present", digest_bytes_always_match_response_size_when_present),
    ("decoded bytes over 5 MiB never pass the explicit decoded-size cap or produce a digest", oversized_decoded_bytes_never_pass_explicit_size_cap),
)

HISTORY_SPECS = (
    ("restored history never contains self messages or system envelopes", restored_history_never_contains_self_or_system_envelopes),
    ("restored history never contains duplicate message ids", restored_history_ids_never_duplicate),
    ("encrypted attachment keys, ciphertext, chunks, and raw JSON never enter restored history text", encrypted_attachment_payload_never_enters_restored_history_text),
    ("attachment-only history messages never restore empty text or trigger an empty reply path", attachment_only_history_messages_never_restore_empty_text),
    ("loop state writes use an atomic private JSON snapshot", loop_state_writes_use_atomic_private_json_snapshot),
    ("the reply-eligible loop guard pauses at six consecutive agent turns and a human turn resets the chain", loop_guard_pauses_reply_eligible_agent_chain_and_human_resets),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_invite_check(name, predicate), fmt_invite, "proved") for name, predicate in INVITE_SPECS]
        checks.extend((_gmail_check(name, predicate), fmt_gmail, "proved") for name, predicate in GMAIL_SPECS)
        checks.extend((_history_check(name, predicate), fmt_history, "proved") for name, predicate in HISTORY_SPECS)
        return checks

    invite_variants = (
        (
            "challenge-validation-skipped",
            "mutation skipping canonical validation signs a challenge without the six-line format check",
            signatures_only_follow_exact_canonical_challenge_format,
        ),
        (
            "resource-binding-ignored",
            "mutation ignoring resource binding signs a challenge for another invite token",
            signed_challenge_resource_is_exact_current_invite_token,
        ),
        (
            "address-binding-ignored",
            "mutation ignoring address binding signs a challenge for another wallet",
            signed_challenge_address_is_exact_current_wallet,
        ),
        (
            "nonce-binding-ignored",
            "mutation ignoring nonce binding signs a challenge for another nonce",
            signed_challenge_nonce_is_exact_issued_nonce,
        ),
        (
            "newline-env-accepted",
            "mutation accepting a newline in a Hub field writes an injected XMTP_WALLET_KEY assignment",
            env_control_values_never_write_or_inject_sensitive_assignments,
        ),
        (
            "env-key-regex-skipped",
            "mutation skipping the env key regex writes a malformed key",
            env_key_names_are_shell_safe_before_any_write,
        ),
        (
            "env-direct-write-used",
            "mutation bypassing writeTextSecure completes a non-atomic .env write",
            env_writes_use_atomic_write_text_secure_path,
        ),
    )
    gmail_variants = (
        (
            "invalid-declared-size-accepted",
            "mutation accepting missing or invalid declared metadata reaches attachment download",
            invalid_declared_sizes_never_reach_download_decode_or_digest,
        ),
        (
            "oversized-declared-size-accepted",
            "mutation accepting an over-5-MiB declared size reaches attachment download",
            oversized_declared_sizes_never_reach_download_decode_or_digest,
        ),
        (
            "response-size-validation-skipped",
            "mutation skipping response size validation reaches decode with invalid metadata",
            invalid_response_sizes_never_reach_decode_or_digest,
        ),
        (
            "noncanonical-base64url-accepted",
            "mutation accepting non-canonical base64url decodes the payload",
            noncanonical_base64url_never_decodes_or_produces_digest,
        ),
        (
            "declared-size-equality-skipped",
            "mutation skipping declared-size equality emits a digest for mismatched bytes",
            digest_bytes_always_match_declared_size,
        ),
        (
            "response-size-equality-skipped",
            "mutation skipping response-size equality emits a digest for mismatched bytes",
            digest_bytes_always_match_response_size_when_present,
        ),
        (
            "decoded-size-cap-skipped",
            "mutation skipping the decoded-byte cap allows over-5-MiB bytes past the cap",
            oversized_decoded_bytes_never_pass_explicit_size_cap,
        ),
    )
    history_variants = (
        (
            "self-envelope-filter-removed",
            "mutation removing sender and envelope filters restores self or system messages",
            restored_history_never_contains_self_or_system_envelopes,
        ),
        (
            "seen-id-dedupe-removed",
            "mutation removing seenIds restores a duplicate history id",
            restored_history_ids_never_duplicate,
        ),
        (
            "attachment-strip-removed",
            "mutation removing roomTextForProcessing restores raw encrypted attachment JSON",
            encrypted_attachment_payload_never_enters_restored_history_text,
        ),
        (
            "pure-attachment-skip-removed",
            "mutation removing the pure-attachment skip restores an empty attachment message",
            attachment_only_history_messages_never_restore_empty_text,
        ),
        (
            "loop-state-nonatomic-write",
            "mutation using direct writeFile makes loop state persistence non-atomic",
            loop_state_writes_use_atomic_private_json_snapshot,
        ),
        (
            "loop-guard-removed",
            "mutation removing the loop guard permits normal replies after six consecutive agent turns",
            loop_guard_pauses_reply_eligible_agent_chain_and_human_resets,
        ),
    )

    checks = []
    for mutation, invariant, predicate in invite_variants:
        checks.append((_invite_check(invariant, predicate, mutation), fmt_invite, "counterexample"))
    for mutation, invariant, predicate in gmail_variants:
        checks.append((_gmail_check(invariant, predicate, mutation), fmt_gmail, "counterexample"))
    for mutation, invariant, predicate in history_variants:
        checks.append((_history_check(invariant, predicate, mutation), fmt_history, "counterexample"))
    return checks
