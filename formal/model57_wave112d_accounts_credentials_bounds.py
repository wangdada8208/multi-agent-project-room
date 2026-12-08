"""Model 57 — Wave 112D account-store and credential-file boundaries.

Grounding in Wave 112D (PR #347) on origin/main:

- ``workers/xmtp-member/src/accounts.ts`` serializes AccountStore mutations,
  rolls memory back when the durable JSON write fails, rejects duplicate and
  over-capacity additions without a write, trims an over-limit persisted store
  by writing the trimmed image before adopting it, and stores only the four
  metadata fields.
- Credential files are resolved as pure file names inside the credential root,
  opened once with ``O_NOFOLLOW``, validated by ``fstat`` on that same handle
  (regular file, exact ``0600``, one hard link, bounded size), and read in
  bounded chunks without following stat→read replacement races.

Finite scope: the production 64-account and 64 KiB credential ceilings are
scaled down so every overflow, rollback, and oversized-read branch isreachable.
The production constants and ordering are pinned by source anchors.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ACCOUNT_STORE_MODEL = "wave112d-account-store-serialized-rollback-metadata-boundary"
ACCOUNT_LOAD_MODEL = "wave112d-account-load-normalization-trim-failclosed-boundary"
CREDENTIAL_MODEL = "wave112d-credential-nofollow-single-handle-fstat-bounded-read-boundary"

# ── Machine 1: AccountStore mutation serialization and rollback ───────────

ACCOUNT_CAPACITY = 3  # finite witness for production DEFAULT_MAX_ACCOUNTS = 64
ACCOUNT_OPS = (
    "add-work",
    "add-alt",
    "add-secret",
    "add-work-again",
    "add-overflow",
    "remove-work",
)

# operation -> (kind, account id, input carries a secret field)
ACCOUNT_OP_DEFS = {
    "add-work": ("add", "work", False),
    "add-alt": ("add", "alt", False),
    "add-secret": ("add", "secret-file", True),
    "add-work-again": ("add", "work", False),
    "add-overflow": ("add", "overflow", False),
    "remove-work": ("remove", "work", False),
}

# scenario -> operations whose durable write fails
ACCOUNT_STORE_SCENARIOS = {
    "all-writes-succeed": (),
    "first-write-fails": ("add-work",),
    "secret-write-fails": ("add-secret",),
    "remove-write-fails": ("remove-work",),
}

AccountStoreMutation = Literal[
    "none",
    "lifo-serializer",
    "overlap-active",
    "no-rollback",
    "skip-durable-write",
    "accept-rejected-write",
    "persist-secret-metadata",
    "lose-completion",
]


@dataclass(frozen=True)
class ActiveAccountWrite:
    op: str
    snapshot: tuple[str, ...]


@dataclass(frozen=True)
class AccountStoreState:
    scenario: str
    arrivals: tuple[str, ...] = ACCOUNT_OPS
    queued: tuple[str, ...] = ()
    active: tuple[ActiveAccountWrite, ...] = ()
    memory: tuple[str, ...] = ()
    durable: tuple[str, ...] = ()
    start_order: tuple[str, ...] = ()
    completed: tuple[str, ...] = ()
    write_attempts: tuple[str, ...] = ()
    write_images: tuple[tuple[str, tuple[str, ...]], ...] = ()
    outcomes: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    rollback_records: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = ()
    secret_copies: int = 0
    events: tuple[str, ...] = ()


ACCOUNT_STORE_INITIAL = tuple(AccountStoreState(scenario) for scenario in ACCOUNT_STORE_SCENARIOS)


def _account_image_after_write(memory: tuple[str, ...], op: str) -> tuple[str, ...]:
    kind, account_id, _ = ACCOUNT_OP_DEFS[op]
    if kind == "add":
        return memory + (account_id,)
    return tuple(item for item in memory if item != account_id)


def _account_rejection(memory: tuple[str, ...], op: str) -> str | None:
    kind, account_id, _ = ACCOUNT_OP_DEFS[op]
    if kind == "add":
        if account_id in memory:
            return "duplicate"
        if len(memory) >= ACCOUNT_CAPACITY:
            return "full"
        return None
    if account_id not in memory:
        return "missing"
    return None


def _settle_account_write(
    state: AccountStoreState,
    active_index: int,
    mutation: AccountStoreMutation,
) -> AccountStoreState:
    active_write = state.active[active_index]
    op = active_write.op
    kind, account_id, input_has_secret = ACCOUNT_OP_DEFS[op]
    remaining_active = state.active[:active_index] + state.active[active_index + 1:]

    rejection = None if mutation == "accept-rejected-write" else _account_rejection(state.memory, op)
    events = state.events
    write_attempts = state.write_attempts
    write_images = state.write_images
    rollback_records = state.rollback_records
    outcomes = state.outcomes
    memory = state.memory
    durable = state.durable
    secret_copies = state.secret_copies

    if rejection is not None:
        image = memory
        outcomes += ((op, rejection, image),)
        events += (f"reject-{rejection}-without-write:{op}", f"return-rejection:{op}")
    else:
        image = _account_image_after_write(memory, op)
        events += (f"memory-mutate:{op}",)
        if input_has_secret and mutation == "persist-secret-metadata":
            secret_copies += 1
            events += (f"mutation-persist-secret-metadata:{op}",)
        elif input_has_secret:
            events += (f"strip-secret-metadata:{op}",)

        write_fails = op in ACCOUNT_STORE_SCENARIOS[state.scenario]
        if mutation == "skip-durable-write":
            result = "added" if kind == "add" else "removed"
            outcomes += ((op, result, image),)
            events += (f"mutation-skip-durable-write:{op}", f"return-success:{op}")
            memory = image
        elif write_fails:
            write_attempts += (op,)
            events += (f"durable-write-failed:{op}",)
            after_failure = image if mutation == "no-rollback" else active_write.snapshot
            rollback_records += ((op, active_write.snapshot, after_failure),)
            memory = after_failure
            outcomes += ((op, "error", after_failure),)
            events += (
                "mutation-no-rollback" if mutation == "no-rollback" else f"rollback-exact-snapshot:{op}",
                f"raise-write-error:{op}",
            )
        else:
            write_attempts += (op,)
            write_images += ((op, image),)
            memory = image
            durable = image
            result = "added" if kind == "add" else "removed"
            outcomes += ((op, result, image),)
            events += (f"write-commit:{op}", f"return-success:{op}")

    completed = state.completed if mutation == "lose-completion" else state.completed + (op,)
    return replace(
        state,
        active=remaining_active,
        memory=memory,
        durable=durable,
        completed=completed,
        write_attempts=write_attempts,
        write_images=write_images,
        outcomes=outcomes,
        rollback_records=rollback_records,
        secret_copies=secret_copies,
        events=events,
    )


def account_store_steps(state: AccountStoreState, mutation: AccountStoreMutation) -> Iterable[tuple[str, AccountStoreState]]:
    if state.arrivals:
        op = state.arrivals[0]
        yield "invoke the next account mutation and append it to the promise serializer", replace(
            state,
            arrivals=state.arrivals[1:],
            queued=state.queued + (op,),
            events=state.events + (f"enqueue:{op}",),
        )

    if state.queued and (not state.active or mutation == "overlap-active"):
        index = len(state.queued) - 1 if mutation == "lifo-serializer" else 0
        op = state.queued[index]
        queued = state.queued[:index] + state.queued[index + 1:]
        yield "start one serialized account mutation with a deep pre-write snapshot", replace(
            state,
            queued=queued,
            active=state.active + (ActiveAccountWrite(op, state.memory),),
            start_order=state.start_order + (op,),
            events=state.events + (f"start:{op}",),
        )

    for index, active_write in enumerate(state.active):
        yield f"settle serialized account mutation {active_write.op} through rejection write success or rollback", _settle_account_write(state, index, mutation)


def account_serializer_starts_invocations_in_fifo_order(state: AccountStoreState) -> bool:
    positions = {op: index for index, op in enumerate(ACCOUNT_OPS)}
    indexes = [positions[op] for op in state.start_order]
    return all(left < right for left, right in zip(indexes, indexes[1:]))


def account_serializer_never_overlaps_active_mutations(state: AccountStoreState) -> bool:
    return len(state.active) <= 1


def account_failed_durable_writes_restore_the_exact_snapshot(state: AccountStoreState) -> bool:
    return all(after == snapshot for _, snapshot, after in state.rollback_records)


def account_successful_mutations_persist_the_exact_memory_image(state: AccountStoreState) -> bool:
    for op, result, image in state.outcomes:
        if result in {"added", "removed"} and (op, image) not in state.write_images:
            return False
    return True


def account_rejections_never_attempt_a_durable_write(state: AccountStoreState) -> bool:
    for op, result, _ in state.outcomes:
        if result in {"duplicate", "full", "missing"} and op in state.write_attempts:
            return False
    return True


def account_ids_never_duplicate_in_memory_or_durable(state: AccountStoreState) -> bool:
    return len(set(state.memory)) == len(state.memory) and len(set(state.durable)) == len(state.durable)


def account_store_never_exceeds_its_bounded_capacity(state: AccountStoreState) -> bool:
    return len(state.memory) <= ACCOUNT_CAPACITY and len(state.durable) <= ACCOUNT_CAPACITY


def account_metadata_never_carries_secret_material(state: AccountStoreState) -> bool:
    return state.secret_copies == 0


def account_success_is_returned_only_after_the_durable_write_commit(state: AccountStoreState) -> bool:
    for op, result, _ in state.outcomes:
        if result not in {"added", "removed"}:
            continue
        write_event = f"write-commit:{op}"
        return_event = f"return-success:{op}"
        if write_event not in state.events or return_event not in state.events:
            return False
        if state.events.index(write_event) >= state.events.index(return_event):
            return False
    return True


def every_invoked_account_mutation_settles_exactly_once(state: AccountStoreState) -> bool:
    if state.arrivals or state.queued or state.active:
        return True
    return sorted(state.completed) == sorted(ACCOUNT_OPS) and len(set(state.completed)) == len(state.completed)


def fmt_account_store(state: AccountStoreState) -> str:
    return f"accounts[q={state.queued}, active={len(state.active)}, mem={state.memory}, durable={state.durable}]"


# ── Machine 2: persisted account normalization and overflow trimming ──────

ACCOUNT_LOAD_CAPACITY = 3
ACCOUNT_CRED_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}\.json$")
ACCOUNT_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


@dataclass(frozen=True)
class RawAccountEntry:
    account_id: str
    service: str
    label: str
    cred_path: str
    secret: bool = False
    control_label: bool = False


def _raw(account_id: str, service: str = "gmail", label: str = "mail", cred: str | None = None, **kwargs) -> RawAccountEntry:
    return RawAccountEntry(account_id, service, label, cred or f"{account_id}.json", **kwargs)


# case -> (file kind, entries, trim write fails)
ACCOUNT_LOAD_CASES = {
    "valid-two": ("array", (_raw("work"), _raw("alt", service="google_calendar")), False),
    "extra-secret": ("array", (_raw("work", secret=True),), False),
    "malformed-json": ("malformed", (), False),
    "non-array": ("non-array", (), False),
    "invalid-control-label": ("array", (_raw("good"), _raw("bad", control_label=True)), False),
    "duplicate-id": ("array", (_raw("dup"), _raw("dup")), False),
    "overflow-four": ("array", tuple(_raw(f"e{index}") for index in range(4)), False),
    "overflow-write-failure": ("array", tuple(_raw(f"e{index}") for index in range(4)), True),
}

AccountLoadMutation = Literal[
    "none",
    "filter-corrupt-entry",
    "tolerate-duplicates",
    "keep-secret-field",
    "trim-oldest",
    "memory-before-trim-write",
]


@dataclass(frozen=True)
class AccountLoadState:
    case: str
    terminal: bool = False
    outcome: str = ""
    memory: tuple[str, ...] = ()
    durable_trim: tuple[str, ...] = ()
    trim_write_attempted: bool = False
    events: tuple[str, ...] = ()


ACCOUNT_LOAD_INITIAL = tuple(AccountLoadState(case) for case in ACCOUNT_LOAD_CASES)


def _valid_raw_account(entry: RawAccountEntry) -> bool:
    return (
        bool(ACCOUNT_ID_RE.fullmatch(entry.account_id))
        and entry.service in {"gmail", "google_calendar"}
        and 1 <= len(entry.label) <= 64
        and not entry.control_label
        and bool(ACCOUNT_CRED_RE.fullmatch(entry.cred_path))
    )


def _normalized_account(entry: RawAccountEntry, keep_secret: bool = False) -> str:
    encoded = f"{entry.account_id}|{entry.service}|{entry.label}|{entry.cred_path}"
    return encoded + "|secret" if keep_secret and entry.secret else encoded


def account_load_steps(state: AccountLoadState, mutation: AccountLoadMutation) -> Iterable[tuple[str, AccountLoadState]]:
    if state.terminal:
        return
    file_kind, entries, trim_write_fails = ACCOUNT_LOAD_CASES[state.case]
    events = state.events + ("read-accounts-store-nofollow",)
    if file_kind != "array":
        yield "reject a malformed or non-array accounts store fail closed", replace(
            state,
            terminal=True,
            outcome="error-corrupt",
            events=events + ("parse-fail-closed",),
        )
        return

    invalid = [entry for entry in entries if not _valid_raw_account(entry)]
    duplicate = len({entry.account_id for entry in entries}) != len(entries)
    if invalid and mutation == "filter-corrupt-entry":
        entries = tuple(entry for entry in entries if _valid_raw_account(entry))
        events += ("mutation-filter-corrupt-entry",)
    elif invalid:
        yield "reject any invalid metadata entry instead of silently filtering it", replace(
            state,
            terminal=True,
            outcome="error-corrupt",
            events=events + ("invalid-entry-fail-closed",),
        )
        return

    if duplicate and mutation != "tolerate-duplicates":
        yield "reject duplicate persisted account ids fail closed", replace(
            state,
            terminal=True,
            outcome="error-corrupt",
            events=events + ("duplicate-id-fail-closed",),
        )
        return
    if duplicate:
        events += ("mutation-tolerate-duplicates",)

    keep_secret = mutation == "keep-secret-field"
    normalized = tuple(_normalized_account(entry, keep_secret) for entry in entries)
    if keep_secret:
        events += ("mutation-keep-secret-field",)
    else:
        events += ("strip-non-whitelisted-fields",)

    if len(normalized) > ACCOUNT_LOAD_CAPACITY:
        normalized = normalized[-ACCOUNT_LOAD_CAPACITY:] if mutation != "trim-oldest" else normalized[:ACCOUNT_LOAD_CAPACITY]
        write_events = ("write-trimmed-store-before-memory-adoption",)
        memory_events = ("adopt-trimmed-memory-image",)
        if mutation == "memory-before-trim-write":
            events += memory_events + write_events + ("mutation-memory-before-trim-write",)
        else:
            events += write_events + memory_events
        if trim_write_fails:
            yield "fail the load when the trimmed durable image cannot be written", replace(
                state,
                terminal=True,
                outcome="error-trim-write",
                memory=normalized if mutation == "memory-before-trim-write" else (),
                trim_write_attempted=True,
                events=events + ("trim-write-fails",),
            )
            return
        yield "write the newest bounded suffix durably before adopting it in memory", replace(
            state,
            terminal=True,
            outcome="loaded",
            memory=normalized,
            durable_trim=normalized,
            trim_write_attempted=True,
            events=events + ("trim-write-commits",),
        )
        return

    yield "load only normalized whitelist-shaped account metadata", replace(
        state,
        terminal=True,
        outcome="loaded",
        memory=normalized,
        events=events + ("adopt-normalized-memory-image",),
    )


def corrupt_or_duplicate_account_stores_fail_closed_without_memory_adoption(state: AccountLoadState) -> bool:
    if not state.terminal or state.case not in {"malformed-json", "non-array", "invalid-control-label", "duplicate-id"}:
        return True
    return state.outcome == "error-corrupt" and not state.memory


def loaded_account_entries_have_only_whitelist_shaped_metadata(state: AccountLoadState) -> bool:
    if not state.terminal or state.outcome != "loaded":
        return True
    for encoded in state.memory:
        parts = encoded.split("|")
        if len(parts) != 4:
            return False
        account_id, service, label, cred_path = parts
        if not ACCOUNT_ID_RE.fullmatch(account_id):
            return False
        if service not in {"gmail", "google_calendar"}:
            return False
        if not 1 <= len(label) <= 64:
            return False
        if not ACCOUNT_CRED_RE.fullmatch(cred_path):
            return False
    return True


def loaded_account_metadata_strips_secret_fields(state: AccountLoadState) -> bool:
    return not any(encoded.endswith("|secret") for encoded in state.memory)


def overflowing_account_loads_keep_only_the_newest_bounded_suffix(state: AccountLoadState) -> bool:
    if not state.terminal or not state.case.startswith("overflow") or state.outcome != "loaded":
        return True
    _, entries, _ = ACCOUNT_LOAD_CASES[state.case]
    expected = tuple(_normalized_account(entry) for entry in entries[-ACCOUNT_LOAD_CAPACITY:])
    return state.memory == expected and state.durable_trim == expected


def account_overflow_trim_is_durable_before_memory_adoption(state: AccountLoadState) -> bool:
    if not state.terminal or not state.case.startswith("overflow") or state.outcome != "loaded":
        return True
    write = "write-trimmed-store-before-memory-adoption"
    adopt = "adopt-trimmed-memory-image"
    return write in state.events and adopt in state.events and state.events.index(write) < state.events.index(adopt)


def failed_account_trim_write_never_shrinks_memory(state: AccountLoadState) -> bool:
    if not state.terminal or state.case != "overflow-write-failure":
        return True
    return state.outcome == "error-trim-write" and not state.memory and state.trim_write_attempted


def valid_account_loads_persist_no_secret_and_match_normalized_input(state: AccountLoadState) -> bool:
    if not state.terminal or state.case not in {"valid-two", "extra-secret"} or state.outcome != "loaded":
        return True
    _, entries, _ = ACCOUNT_LOAD_CASES[state.case]
    expected = tuple(_normalized_account(entry) for entry in entries)
    return state.memory == expected and not state.durable_trim


def fmt_account_load(state: AccountLoadState) -> str:
    return f"accountload[{state.case}, outcome={state.outcome or '-'}, memory={len(state.memory)}]"


# ── Machine 3: credential path, O_NOFOLLOW, fstat, and bounded read ───────

CRED_CAP_BYTES = 8  # finite witness for production CREDENTIAL_FILE_MAX_BYTES = 64 KiB

# case -> (path kind, mode, hard links, fstat size, actual readable bytes, JSON object valid, realpath contained)
CREDENTIAL_CASES = {
    "valid-small": ("regular", 0o600, 1, 6, 6, True, True),
    "symlink-inside": ("symlink", 0o600, 1, 6, 6, True, True),
    "symlink-escape": ("symlink", 0o600, 1, 6, 6, True, False),
    "hardlink": ("regular", 0o600, 2, 6, 6, True, True),
    "mode-0640": ("regular", 0o640, 1, 6, 6, True, True),
    "directory": ("directory", 0o600, 1, 0, 0, False, True),
    "oversize-declared": ("regular", 0o600, 1, CRED_CAP_BYTES + 1, CRED_CAP_BYTES + 1, True, True),
    "growth-during-read": ("regular", 0o600, 1, 6, CRED_CAP_BYTES + 1, True, True),
    "missing": ("missing", 0o600, 1, 0, 0, False, True),
    "malformed-json": ("regular", 0o600, 1, 6, 6, False, True),
}

CredentialMutation = Literal[
    "none",
    "follow-symlink",
    "skip-realpath-containment",
    "stat-then-reopen",
    "ignore-hardlink",
    "accept-mode-0640",
    "unbounded-read",
    "leak-handle",
    "log-secret",
]


@dataclass(frozen=True)
class CredentialState:
    case: str
    terminal: bool = False
    outcome: str = ""
    secret_returned: bool = False
    bytes_read: int = 0
    retained_bytes: int = 0
    handle_open_count: int = 0
    handle_close_count: int = 0
    fstat_handle: int = 0
    read_handle: int = 0
    events: tuple[str, ...] = ()


CREDENTIAL_INITIAL = tuple(CredentialState(case) for case in CREDENTIAL_CASES)


def _reject_credential(state: CredentialState, events: tuple[str, ...], reason: str, opened: int = 0, closed: int = 0) -> CredentialState:
    return replace(
        state,
        terminal=True,
        outcome=f"reject:{reason}",
        handle_open_count=opened,
        handle_close_count=closed,
        events=events + (f"reject-{reason}",),
    )


def credential_steps(state: CredentialState, mutation: CredentialMutation) -> Iterable[tuple[str, CredentialState]]:
    if state.terminal:
        return
    kind, mode, nlink, fstat_size, actual_bytes, json_valid, contained = CREDENTIAL_CASES[state.case]
    events = state.events + ("resolve-pure-credential-file-name", "realpath-credential-root", "realpath-credential-target")
    opened = 0
    closed = 0

    if not contained and mutation != "skip-realpath-containment":
        yield "reject a credential target whose real path escapes the credential root before opening it", _reject_credential(
            state, events, "cred_symlink_escapes_root"
        )
        return
    if not contained:
        events += ("mutation-skip-realpath-containment",)

    if kind == "missing":
        events += ("open-o-nofollow",)
        yield "map a missing credential file to cred_not_file", _reject_credential(state, events, "cred_not_file")
        return

    events += ("open-o-nofollow",)
    if kind == "symlink" and mutation != "follow-symlink":
        yield "reject every final symlink through O_NOFOLLOW even when its target stays inside the root", _reject_credential(
            state, events, "cred_symlink"
        )
        return
    if kind == "symlink":
        events += ("mutation-follow-symlink",)

    opened = 1
    fstat_handle = 1
    read_handle = 1
    events += ("fstat-opened-handle",)

    if kind != "regular" and not (kind == "symlink" and mutation == "follow-symlink"):
        closed = 1
        yield "reject a credential path that is not a regular file and close its handle", _reject_credential(
            state, events, "cred_not_file", opened, closed
            )
        return
    if mode != 0o600 and not (mutation == "accept-mode-0640" and mode == 0o640):
        closed = 1
        yield "reject any credential mode other than exact 0600", _reject_credential(
            state, events, "cred_insecure_mode", opened, closed
        )
        return
    if mode == 0o640:
        events += ("mutation-accept-mode-0640",)
    if nlink != 1 and mutation != "ignore-hardlink":
        closed = 1
        yield "reject a credential inode with more than one hard link", _reject_credential(
            state, events, "cred_hardlink", opened, closed
        )
        return
    if nlink != 1:
        events += ("mutation-ignore-hardlink",)
    if fstat_size > CRED_CAP_BYTES:
        closed = 1
        yield "reject a credential whose fstat size already exceeds the byte cap before reading", _reject_credential(
            state, events, "cred_too_large", opened, closed
        )
        return

    if mutation == "stat-then-reopen":
        opened = 2
        closed = 1
        read_handle = 2
        events += ("mutation-close-and-reopen-path-after-fstat", "read-reopened-handle")
    else:
        events += ("read-same-open-handle",)

    if mutation == "unbounded-read":
        bytes_read = actual_bytes + 4
        retained = bytes_read
        events += ("mutation-unbounded-read",)
    else:
        bytes_read = min(actual_bytes, CRED_CAP_BYTES + 1)
        retained = min(actual_bytes, CRED_CAP_BYTES)
    if actual_bytes > CRED_CAP_BYTES and mutation != "unbounded-read":
        closed += 1
        yield "stop at the cap plus one byte when a credential grows during the read", replace(
            state,
            terminal=True,
            outcome="reject:cred_too_large",
            bytes_read=bytes_read,
            retained_bytes=retained,
            handle_open_count=opened,
            handle_close_count=closed,
            fstat_handle=fstat_handle,
            read_handle=read_handle,
            events=events + ("bounded-chunked-read", "reject-cred_too_large"),
        )
        return

    if not json_valid:
        closed += 1
        yield "reject malformed credential JSON after the bounded read", replace(
            state,
            terminal=True,
            outcome="reject:cred_malformed",
            bytes_read=bytes_read,
            retained_bytes=retained,
            handle_open_count=opened,
            handle_close_count=closed,
            fstat_handle=fstat_handle,
            read_handle=read_handle,
            events=events + ("bounded-chunked-read", "parse-json-object", "reject-cred_malformed"),
        )
        return

    if mutation == "leak-handle":
        closed = max(0, closed - 1)
        events += ("mutation-leak-handle",)
    else:
        closed += 1
    if mutation == "log-secret":
        events += ("mutation-log-secret",)
    yield "return parsed credential material only after every same-handle validation passes", replace(
        state,
        terminal=True,
        outcome="secret",
        secret_returned=True,
        bytes_read=bytes_read,
        retained_bytes=retained,
        handle_open_count=opened,
        handle_close_count=closed,
        fstat_handle=fstat_handle,
        read_handle=read_handle,
        events=events + ("bounded-chunked-read", "parse-json-object", "close-credential-handle"),
    )


def credential_final_symlinks_are_never_trusted_even_inside_the_root(state: CredentialState) -> bool:
    if not state.terminal or not state.case.startswith("symlink"):
        return True
    return state.outcome.startswith("reject:") and not state.secret_returned


def credential_realpath_containment_is_enforced_before_open(state: CredentialState) -> bool:
    if not state.terminal:
        return True
    if state.case == "symlink-escape" and "open-o-nofollow" in state.events:
        return False
    if "open-o-nofollow" not in state.events:
        return True
    return state.events.index("realpath-credential-target") < state.events.index("open-o-nofollow")


def credential_hardlinks_are_rejected(state: CredentialState) -> bool:
    if not state.terminal or state.case != "hardlink":
        return True
    return state.outcome == "reject:cred_hardlink" and not state.secret_returned


def credential_mode_must_be_exactly_0600(state: CredentialState) -> bool:
    if not state.terminal or state.case != "mode-0640":
        return True
    return state.outcome == "reject:cred_insecure_mode" and not state.secret_returned


def credential_objects_must_be_regular_files(state: CredentialState) -> bool:
    if not state.terminal or state.case != "directory":
        return True
    return state.outcome == "reject:cred_not_file" and not state.secret_returned


def credential_reads_are_bounded_through_size_and_growth_races(state: CredentialState) -> bool:
    if not state.terminal:
        return True
    if state.bytes_read > CRED_CAP_BYTES + 1 or state.retained_bytes > CRED_CAP_BYTES:
        return False
    if state.case in {"oversize-declared", "growth-during-read"}:
        return state.outcome == "reject:cred_too_large" and not state.secret_returned
    return True


def credential_nofollow_open_precedes_fstat_and_read(state: CredentialState) -> bool:
    if not state.terminal or "open-o-nofollow" not in state.events:
        return True
    open_index = state.events.index("open-o-nofollow")
    if "fstat-opened-handle" in state.events and open_index >= state.events.index("fstat-opened-handle"):
        return False
    read_events = ("read-same-open-handle", "read-reopened-handle")
    indexes = [state.events.index(event) for event in read_events if event in state.events]
    return not indexes or all(open_index < index for index in indexes)


def credential_fstat_and_read_use_one_open_handle(state: CredentialState) -> bool:
    if not state.terminal or state.handle_open_count == 0 or state.read_handle == 0:
        return True
    return state.handle_open_count == 1 and state.fstat_handle == state.read_handle


def credential_material_is_returned_only_for_a_valid_regular_private_json_object(state: CredentialState) -> bool:
    if not state.terminal or not state.secret_returned:
        return True
    return state.case == "valid-small" and state.outcome == "secret" and state.retained_bytes <= CRED_CAP_BYTES


def credential_handles_close_and_secret_material_is_never_logged(state: CredentialState) -> bool:
    if not state.terminal:
        return True
    return state.handle_open_count == state.handle_close_count and "mutation-log-secret" not in state.events


def fmt_credential(state: CredentialState) -> str:
    return f"credential[{state.case}, outcome={state.outcome or '-'}, bytes={state.bytes_read}]"


# ── Check wiring ───────────────────────────────────────────────────────────


def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


ACCOUNT_STORE_SPECS = (
    ("account serializer starts invoked mutations in FIFO order", account_serializer_starts_invocations_in_fifo_order),
    ("account serializer never overlaps active mutations", account_serializer_never_overlaps_active_mutations),
    ("account failed durable writes restore the exact pre-write snapshot", account_failed_durable_writes_restore_the_exact_snapshot),
    ("account successful mutations persist the exact memory image", account_successful_mutations_persist_the_exact_memory_image),
    ("account duplicate full and missing rejections never attempt durable writes", account_rejections_never_attempt_a_durable_write),
    ("account ids never duplicate in memory or durable state", account_ids_never_duplicate_in_memory_or_durable),
    ("account store never exceeds its bounded capacity", account_store_never_exceeds_its_bounded_capacity),
    ("account metadata never carries secret material", account_metadata_never_carries_secret_material),
    ("account success is returned only after durable write commit", account_success_is_returned_only_after_the_durable_write_commit),
    ("every invoked account mutation settles exactly once", every_invoked_account_mutation_settles_exactly_once),
)

ACCOUNT_LOAD_SPECS = (
    ("corrupt or duplicate account stores fail closed without memory adoption", corrupt_or_duplicate_account_stores_fail_closed_without_memory_adoption),
    ("loaded account entries have only whitelist shaped metadata", loaded_account_entries_have_only_whitelist_shaped_metadata),
    ("loaded account metadata strips secret fields", loaded_account_metadata_strips_secret_fields),
    ("overflowing account loads keep only the newest bounded suffix", overflowing_account_loads_keep_only_the_newest_bounded_suffix),
    ("account overflow trim is durable before memory adoption", account_overflow_trim_is_durable_before_memory_adoption),
    ("failed account trim writes never shrink memory", failed_account_trim_write_never_shrinks_memory),
    ("valid account loads match the normalized input image", valid_account_loads_persist_no_secret_and_match_normalized_input),
)

CREDENTIAL_SPECS = (
    ("credential final symlinks are never trusted even inside the root", credential_final_symlinks_are_never_trusted_even_inside_the_root),
    ("credential realpath containment is enforced before open", credential_realpath_containment_is_enforced_before_open),
    ("credential hardlinks are rejected", credential_hardlinks_are_rejected),
    ("credential mode must be exactly 0600", credential_mode_must_be_exactly_0600),
    ("credential objects must be regular files", credential_objects_must_be_regular_files),
    ("credential reads are bounded through size and growth races", credential_reads_are_bounded_through_size_and_growth_races),
    ("credential O_NOFOLLOW open precedes fstat and read", credential_nofollow_open_precedes_fstat_and_read),
    ("credential fstat and read use one open handle", credential_fstat_and_read_use_one_open_handle),
    ("credential material returns only for a valid regular private JSON object", credential_material_is_returned_only_for_a_valid_regular_private_json_object),
    ("credential handles close and secret material is never logged", credential_handles_close_and_secret_material_is_never_logged),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(ACCOUNT_STORE_MODEL, name, ACCOUNT_STORE_INITIAL, account_store_steps, predicate), fmt_account_store, "proved")
            for name, predicate in ACCOUNT_STORE_SPECS
        ]
        checks.extend(
            (_check(ACCOUNT_LOAD_MODEL, name, ACCOUNT_LOAD_INITIAL, account_load_steps, predicate), fmt_account_load, "proved")
            for name, predicate in ACCOUNT_LOAD_SPECS
        )
        checks.extend(
            (_check(CREDENTIAL_MODEL, name, CREDENTIAL_INITIAL, credential_steps, predicate), fmt_credential, "proved")
            for name, predicate in CREDENTIAL_SPECS
        )
        return checks

    checks = []
    account_store_variants = (
        ("lifo-serializer", "mutation pumping the account serializer LIFO reorders mutations", account_serializer_starts_invocations_in_fifo_order),
        ("overlap-active", "mutation overlapping account writes breaks atomic serializer ownership", account_serializer_never_overlaps_active_mutations),
        ("no-rollback", "mutation skipping rollback leaves memory ahead of durable storage", account_failed_durable_writes_restore_the_exact_snapshot),
        ("skip-durable-write", "mutation reporting success without durable write loses account metadata", account_successful_mutations_persist_the_exact_memory_image),
        ("accept-rejected-write", "mutation accepting duplicate or full writes breaks the bounded unique registry", account_store_never_exceeds_its_bounded_capacity),
        ("persist-secret-metadata", "mutation keeping secret fields violates metadata-only account storage", account_metadata_never_carries_secret_material),
        ("lose-completion", "mutation losing completion breaks exactly-once serializer accounting", every_invoked_account_mutation_settles_exactly_once),
    )
    checks.extend(
        (_check(ACCOUNT_STORE_MODEL, invariant, ACCOUNT_STORE_INITIAL, account_store_steps, predicate, mutation), fmt_account_store, "counterexample")
        for mutation, invariant, predicate in account_store_variants
    )
    account_load_variants = (
        ("filter-corrupt-entry", "mutation filtering corrupt entries silently rewrites trust decisions", corrupt_or_duplicate_account_stores_fail_closed_without_memory_adoption),
        ("tolerate-duplicates", "mutation tolerating duplicate account ids creates routing ambiguity", corrupt_or_duplicate_account_stores_fail_closed_without_memory_adoption),
        ("keep-secret-field", "mutation retaining extra secret fields violates metadata-only normalization", loaded_account_metadata_strips_secret_fields),
        ("trim-oldest", "mutation trimming the newest accounts violates overflow retention order", overflowing_account_loads_keep_only_the_newest_bounded_suffix),
        ("memory-before-trim-write", "mutation adopting memory before trim persistence reverses recovery order", account_overflow_trim_is_durable_before_memory_adoption),
    )
    checks.extend(
        (_check(ACCOUNT_LOAD_MODEL, invariant, ACCOUNT_LOAD_INITIAL, account_load_steps, predicate, mutation), fmt_account_load, "counterexample")
        for mutation, invariant, predicate in account_load_variants
    )
    credential_variants = (
        ("follow-symlink", "mutation following the final symlink reopens the link substitution boundary", credential_final_symlinks_are_never_trusted_even_inside_the_root),
        ("skip-realpath-containment", "mutation skipping realpath containment lets credentials escape the root", credential_realpath_containment_is_enforced_before_open),
        ("stat-then-reopen", "mutation reopening after fstat reintroduces the replacement race", credential_fstat_and_read_use_one_open_handle),
        ("ignore-hardlink", "mutation ignoring hard links allows a second writer to share the secret inode", credential_hardlinks_are_rejected),
        ("accept-mode-0640", "mutation accepting group readable credentials weakens the exact 0600 boundary", credential_mode_must_be_exactly_0600),
        ("unbounded-read", "mutation reading without the byte cap defeats memory bounding", credential_reads_are_bounded_through_size_and_growth_races),
        ("leak-handle", "mutation leaking a handle breaks bounded resource ownership", credential_handles_close_and_secret_material_is_never_logged),
        ("log-secret", "mutation logging credential contents exposes secret material", credential_handles_close_and_secret_material_is_never_logged),
    )
    checks.extend(
        (_check(CREDENTIAL_MODEL, invariant, CREDENTIAL_INITIAL, credential_steps, predicate, mutation), fmt_credential, "counterexample")
        for mutation, invariant, predicate in credential_variants
    )
    return checks
