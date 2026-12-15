"""Persistence, ledger, and input boundary models for Wave 171D (#502)."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from unicodedata import category

from model67util import SourceCase, TransitionCase

MODEL = "wave175a-member171d-store-ledger-rules-atomic"
MEMBER = "workers/xmtp-member/src/"
TASK = MEMBER + "taskStore.ts"
LEDGER = MEMBER + "ledger.ts"
REVOKE = MEMBER + "revocations.ts"
TRIGGER = MEMBER + "triggers.ts"
OUTGOING = MEMBER + "outgoingRequests.ts"
RULES = MEMBER + "rulesEngine.ts"
INBOX = MEMBER + "inbox.ts"
JSONL = MEMBER + "boundedJsonl.ts"
CONSOLE = MEMBER + "ownerConsole.ts"


def case(name, path, fragments, initial, expected, transition, mutation, *, actions=("evaluate",)):
    def step(value, action, broken):
        return transition(value, action, mutation if broken else "")

    source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap=1800)
    return TransitionCase(path, source, initial, actions, step, expected)


@dataclass(frozen=True)
class TaskRecord:
    status: str = "pending"
    results: tuple[int, ...] = ()
    verdicts: tuple[int, ...] = ()
    updated: int = 0
    task_round: int = 1


@dataclass(frozen=True)
class TaskWrite:
    memory: tuple[TaskRecord, ...]
    disk: tuple[TaskRecord, ...]
    operation: str
    outcome: str = ""
    duplicate: bool = False
    incoming_round: int | None = None


def task_write(state, action, mutation):
    records = state.memory
    if state.operation == "add":
        if state.duplicate and mutation != "accept duplicate":
            return replace(state, outcome="refused")
        if len(records) >= 2:
            terminal = next((i for i, record in enumerate(records)
                             if record.status in ("completed", "escalated")), None)
            if terminal is None and mutation != "evict active":
                return replace(state, outcome="refused")
            index = terminal if terminal is not None else 0
            records = records[:index] + records[index + 1:]
        proposed = (*records, TaskRecord(updated=1))
    else:
        old = records[0]
        if old.status in ("completed", "escalated") and mutation != "update terminal":
            return replace(state, outcome="refused")
        if state.operation == "result":
            expected_round = old.task_round + len(old.results)
            incoming_round = expected_round if state.incoming_round is None else state.incoming_round
            if incoming_round != expected_round and mutation != "accept wrong round":
                return replace(state, outcome="refused")
            updated = replace(old, results=(*old.results, incoming_round)[-64:], updated=old.updated + 1)
        else:
            updated = replace(old, verdicts=(*old.verdicts, old.results[-1])[-64:],
                              updated=old.updated + 1, status="completed")
        proposed = (updated, *records[1:])
    if action == "save succeeds":
        return replace(state, memory=proposed, disk=proposed, outcome="saved")
    if state.operation == "add":
        memory = proposed if mutation == "leave proposed records" else state.memory
    else:
        old, updated = state.memory[0], proposed[0]
        record = replace(old, **{mutation: getattr(updated, mutation)}) if mutation else old
        memory = (record, *state.memory[1:])
    return replace(state, memory=memory, outcome="write failed")


def task_cases():
    add = ("async add(task: TaskEnvelope)", "const previous = this.items.slice();",
           "await this.save();", "this.items = previous;")
    for name, records in (
        ("empty", ()),
        ("evicts-completed", (TaskRecord("completed"), TaskRecord())),
        ("evicts-escalated", (TaskRecord(), TaskRecord("escalated"))),
    ):
        state = TaskWrite(records, records, "add")
        yield case(f"task-add-{name}-rolls-back", TASK, add, state, replace(state, outcome="write failed"),
                   task_write, "leave proposed records", actions=("save fails",))
    records = (TaskRecord(), TaskRecord("retrying"))
    state = TaskWrite(records, records, "add")
    yield case("task-add-refuses-full-active-store", TASK,
               ("async add(task: TaskEnvelope)", "if (terminalIndex < 0) return false;"),
               state, replace(state, outcome="refused"), task_write, "evict active", actions=("save succeeds",))
    state = TaskWrite((TaskRecord(),), (TaskRecord(),), "add", duplicate=True)
    yield case("task-add-refuses-duplicate-request-id", TASK,
               ("async add(task: TaskEnvelope)", "if (this.items.some((item) => item.request_id === task.request_id))"),
               state, replace(state, outcome="refused"), task_write, "accept duplicate", actions=("save succeeds",))
    for operation, fields, signature, restore in (
        ("result", ("results", "updated"), "async recordResult(",
         ("found.results = previousResults;", "found.updated_at = previousUpdatedAt;")),
        ("verdict", ("verdicts", "status", "updated"), "async recordVerdict(",
         ("found.verdicts = previousVerdicts;", "found.status = previousStatus;", "found.updated_at = previousUpdatedAt;")),
    ):
        for size in (1, 63, 64):
            rounds = tuple(range(1, size + 1))
            records = (TaskRecord("retrying", rounds, rounds if operation == "verdict" else (), 5),)
            state = TaskWrite(records, records, operation)
            for field in fields:
                yield case(f"task-{operation}-restores-{field}-at-{size}", TASK,
                           (signature, "await this.save();", *restore), state,
                           replace(state, outcome="write failed"), task_write, field, actions=("save fails",))
            if operation == "result":
                updated = replace(records[0], results=(*rounds, size + 1)[-64:], updated=6)
                yield case(f"task-result-retry-after-rollback-{size}", TASK,
                           (signature, "this.enqueue(async () => {", *restore), state,
                           replace(state, memory=(updated,), disk=(updated,), outcome="saved"),
                           task_write, "results", actions=("save fails", "save succeeds"))
        if operation == "result":
            round_record = TaskRecord("retrying", (1,), (), 5, task_round=1)
            for incoming, label in ((1, "replayed"), (3, "skipped")):
                round_state = TaskWrite((round_record,), (round_record,), "result", incoming_round=incoming)
                yield case(f"task-result-refuses-{label}-round", TASK,
                           (signature, "if (durable.round !== found.task.round + found.results.length) return false;"),
                           round_state, replace(round_state, outcome="refused"), task_write,
                           "accept wrong round", actions=("save succeeds",))
        for status in ("completed", "escalated"):
            records = (TaskRecord(status, (1,)),)
            state = TaskWrite(records, records, operation)
            yield case(f"task-{operation}-leaves-{status}", TASK,
                       (signature, 'if (found.status === "completed" || found.status === "escalated") return false;'),
                       state, replace(state, outcome="refused"), task_write, "update terminal", actions=("save succeeds",))


@dataclass(frozen=True)
class Revocations:
    entries: tuple[tuple[str, str], ...]
    rooms: tuple[str, ...] = ()
    global_marker: bool = False


@dataclass(frozen=True)
class RevocationWrite:
    memory: Revocations
    disk: Revocations
    key: tuple[str, str]
    capacity: int = 1
    outcome: str = ""


def revocation_write(state, action, mutation):
    operation, result = action.split()
    old = state.memory
    key = (state.key[0].lower(), state.key[1])
    entries, rooms, global_marker = old.entries, old.rooms, old.global_marker
    if operation == "remove":
        if key not in entries:
            return state
        entries = tuple(entry for entry in entries if entry != key)
    elif key not in entries:
        if len(entries) >= state.capacity:
            (_, room), *tail = entries
            entries = tuple(tail)
            if not global_marker and room not in rooms:
                if len(rooms) >= 64 and mutation != "overflow past cap":
                    global_marker, rooms = True, ()
                else:
                    rooms = (*rooms, room)
        entries = (*entries, key)
    proposed = Revocations(entries, rooms, global_marker)
    if result == "succeeds":
        return replace(state, memory=proposed, disk=proposed, outcome="saved")
    if mutation in {"entries", "rooms", "global_marker"}:
        memory = replace(old, **{mutation: getattr(proposed, mutation)})
    else:
        memory = old
    return replace(state, memory=memory, outcome="write failed")


def revocation_cases():
    rooms = tuple(f"room-{i}" for i in range(64))
    for name, before, action, fields in (
        ("first-overflow", Revocations((("0xa", "old"),)), "add", ("entries", "rooms")),
        ("global-overflow", Revocations((("0xa", "old"),), rooms), "add",
         ("entries", "rooms", "global_marker")),
        ("already-overflowed", Revocations((("0xa", "old"),), ("old",)), "add", ("entries",)),
        ("remove-exact", Revocations((("0xa", "old"),), ("old",)), "remove", ("entries",)),
    ):
        state = RevocationWrite(before, before, ("0xA", "old") if action == "remove" else ("0xB", "new"))
        fragments = (f"async {action}(", "const previous = this.snapshotState();",
                     "await writeJsonSecure(this.file, this.persisted());", "this.restoreState(previous);")
        for field in fields:
            yield case(f"revocation-{name}-restores-{field}", REVOKE, fragments, state,
                       replace(state, outcome="write failed"), revocation_write, field,
                       actions=(f"{action} fails",))
    before = Revocations((("0xa", "old"),), rooms)
    state = RevocationWrite(before, before, ("0xB", "new"))
    after = Revocations((("0xb", "new"),), (), True)
    yield case("revocation-global-overflow-is-persisted-after-retry", REVOKE,
               ("if (this.overflowConversations.size >= MAX_OVERFLOW_CONVERSATIONS)",
                "this.overflowConversations.clear();", "if (this.overflowAll !== null) out.push("),
               state, replace(state, memory=after, disk=after, outcome="saved"),
               revocation_write, "overflow past cap", actions=("add fails", "add succeeds"))


def registry_load(state, _, mutation):
    store, memory, rows, limit = state
    records = tuple(row for row in rows if row is not None)
    if len(records) != len(rows) and mutation != "ignore invalid row":
        return ("corrupt", memory)
    if store == "outgoing" and mutation != "ignore size" and (
        len(records) > limit or (len(records) == limit and mutation == "reject at cap")
    ):
        return ("corrupt", memory)
    if len(set(records)) != len(records) and mutation != "ignore duplicates":
        return ("corrupt", memory)
    return ("loaded", records[-limit:] if store in ("task", "trigger") else records)


def registry_cases():
    for store, path, duplicate, invalid in (
        ("task", TASK, "requestIds.has(normalized.request_id)", "if (!normalized ||"),
        ("trigger", TRIGGER, "new Set(items.map((item) => item.id)).size !== items.length", "items.length !== raw.length"),
        ("outgoing", OUTGOING, "new Set(items.map((item) => item.request_id)).size !== items.length", "items.length !== raw.length"),
        ("inbox", INBOX, "grantIds.has(entry.grant_id)", "!isInboxEntry(entry)"),
    ):
        signature = "export async function readInbox(" if store == "inbox" else "async load(): Promise<void>"
        for name, rows, mutation, fragment in (
            ("adjacent-duplicate", ("a", "a", "b"), "ignore duplicates", duplicate),
            ("separated-duplicate", ("a", "b", "a"), "ignore duplicates", duplicate),
            ("invalid-row", ("a", None, "b"), "ignore invalid row", invalid),
        ):
            memory = () if store == "inbox" else ("already loaded",)
            yield case(f"{store}-rejects-{name}", path, (signature, fragment, "corrupt; refusing to load"),
                       (store, memory, rows, 2 if store != "outgoing" else 1000),
                       ("corrupt", memory), registry_load, mutation)
    yield case("outgoing-rejects-over-capacity-file", OUTGOING,
               ("async load(): Promise<void>", "if (items.length > MAX_ENTRIES)", "this.items = items;"),
               ("outgoing", ("retained",), tuple(range(1001)), 1000), ("corrupt", ("retained",)),
               registry_load, "ignore size")
    yield case("outgoing-accepts-exact-capacity-file", OUTGOING,
               ("async load(): Promise<void>", "if (items.length > MAX_ENTRIES)", "this.items = items;"),
               ("outgoing", ("retained",), tuple(range(1000)), 1000), ("loaded", tuple(range(1000))),
               registry_load, "reject at cap")


@dataclass(frozen=True)
class AtomicWrite:
    memory: tuple
    disk: tuple
    operation: str
    outcome: str = ""


def atomic_write(state, action, mutation):
    if state.operation in ("add", "register"):
        proposed = (*state.memory, "new")
    elif state.operation == "remove":
        proposed = (state.memory[0], *state.memory[2:])
    elif state.operation == "toggle":
        proposed = ((state.memory[0][0], 1 - state.memory[0][1]), *state.memory[1:])
    elif state.operation == "respond":
        proposed = ((state.memory[0][0], 1, 1), *state.memory[1:])
    else:
        proposed = ((state.memory[0][0], state.memory[0][1] + 1), *state.memory[1:])
    if action == "save succeeds":
        return replace(state, memory=proposed, disk=proposed, outcome="saved")
    if mutation == "leave partial":
        memory = proposed
    elif mutation == "restore at wrong index" and state.operation == "remove":
        memory = (*proposed, state.memory[1])
    elif mutation in {"leave responded", "leave grant"} and state.operation == "respond":
        key, old_responded, old_grant = state.memory[0]
        partial = (key, 1 if mutation == "leave responded" else old_responded,
                   1 if mutation == "leave grant" else old_grant)
        memory = (partial, *state.memory[1:])
    else:
        memory = state.memory
    return replace(state, memory=memory, outcome="write failed")


def atomic_write_cases():
    simple = AtomicWrite(("a", "b", "c"), ("a", "b", "c"), "remove")
    yield case("trigger-remove-write-failure-restores-index", TRIGGER,
               ("async remove(id: string)", "const [removed] = this.items.splice(idx, 1);",
                "await writeJsonSecure(this.file, this.items);", "this.items.splice(idx, 0, removed);"),
               simple, replace(simple, outcome="write failed"), atomic_write, "restore at wrong index",
               actions=("save fails",))
    for name, path, operation, memory, mutation, fragments in (
        ("trigger-add-write-failure-restores-memory", TRIGGER, "add", ("a",), "leave partial",
         ("async add(config: TriggerConfig)", "this.items.push({ ...v.config, seen_ids: [] });",
          "await writeJsonSecure(this.file, this.items);", "this.items.pop();")),
        ("trigger-toggle-write-failure-restores-enabled", TRIGGER, "toggle", (("a", 0),), "leave partial",
         ("async setEnabled(id: string", "const previous = found.enabled;", "found.enabled = enabled;",
          "found.enabled = previous;")),
        ("trigger-update-write-failure-restores-record", TRIGGER, "patch", (("a", 1),), "leave partial",
         ("async updateState(id: string", "const previous = this.items[idx];", "this.items[idx] = updated;",
          "this.items[idx] = previous;")),
        ("outgoing-register-write-failure-restores-memory", OUTGOING, "register", ("a",), "leave partial",
         ("async register(", "const previous = this.items.slice();", "this.items.push(normalized);",
          "this.items = previous;")),
        ("outgoing-response-write-failure-restores-responded-at", OUTGOING, "respond", (("a", 0, 0),), "leave responded",
         ("async markResponded(", "const previousRespondedAt = found.responded_at;",
          "found.responded_at = now.toISOString();", "found.responded_at = previousRespondedAt;")),
        ("outgoing-response-write-failure-restores-response-grant", OUTGOING, "respond", (("a", 0, 0),), "leave grant",
         ("async markResponded(", "const previousGrantId = found.response_grant_id;",
          "if (responseGrantId) found.response_grant_id = responseGrantId;",
          "found.response_grant_id = previousGrantId;")),
    ):
        state = AtomicWrite(memory, memory, operation)
        yield case(name, path, fragments, state, replace(state, outcome="write failed"),
                   atomic_write, mutation, actions=("save fails",))


def timestamp(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        return parsed.replace(microsecond=parsed.microsecond // 1000 * 1000)
    except ValueError:
        return None


@dataclass(frozen=True)
class Row:
    at: str
    kind: str = "task"
    seq: int | None = None
    prev: str | None = None
    digest: str | None = None
    payload_hash: str | None = None


def row_hash(row):
    body = {
        "at": row.at,
        "kind": row.kind,
        "request_id": None,
        "peer": None,
        "sender": None,
        "scope": None,
        "reason": None,
        "payload_hash": row.payload_hash,
        "seq": row.seq,
        "prev_hash": row.prev,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(f"{row.prev}|{canonical}".encode()).hexdigest()


def chained(row, seq, prev):
    row = replace(row, seq=seq, prev=prev)
    return replace(row, digest=row_hash(row))


def ledger_append(state, _, mutation):
    rows, incoming, base, signer, uncommitted_tail = state
    if uncommitted_tail and mutation == "keep partial tail":
        return ("corrupt", None)
    if base and mutation != "ignore base trust":
        if not base[2]:
            return ("corrupt", None)
        if signer is None:
            return ("base signer required", None)
        if signer != "owner":
            return ("corrupt", None)
    seq, previous = (base[0], base[1]) if base else (0, "GENESIS")
    latest = None
    for row in rows:
        if row is None:
            if mutation == "skip malformed JSON":
                continue
            return ("corrupt", None)
        fields = (row.seq is not None, row.prev is not None, row.digest is not None)
        at = timestamp(row.at)
        if (at is None or not 0 < len(row.kind) <= 64) and mutation != "skip event shape":
            return ("corrupt", None)
        if not any(fields):
            if (base or seq) and mutation != "allow late legacy":
                return ("corrupt", None)
            continue
        if not all(fields) and mutation != "ignore partial fields":
            return ("corrupt", None)
        for invalid, guard in (
            (row.seq is not None and row.seq != seq + 1, "ignore sequence"),
            (row.prev is not None and row.prev != previous, "ignore previous hash"),
            (row.digest is not None and row.digest != row_hash(row), "ignore entry hash"),
            (latest is not None and at is not None and at < latest, "ignore regression"),
        ):
            if invalid and mutation != guard:
                return ("corrupt", None)
        seq, previous, latest = row.seq or seq, row.digest or previous, at
    incoming_at = timestamp(incoming.at)
    if incoming_at is None and mutation != "allow invalid append time":
        return ("invalid timestamp", None)
    if latest is not None and incoming_at is not None and incoming_at < latest and mutation != "allow backwards append":
        incoming = replace(incoming, at=latest.isoformat(timespec="milliseconds").replace("+00:00", "Z"))
    if mutation == "trust caller chain":
        return ("appended", incoming)
    return ("appended", chained(incoming, seq + 1, previous))


@dataclass(frozen=True)
class LedgerCompaction:
    rows: tuple[Row, ...]
    incoming: Row
    max_entries: int
    keep_entries: int
    signer: str | None
    corrupt: bool = False


def compaction_append(state, _, mutation):
    invalid_config = (not isinstance(state.max_entries, int) or state.max_entries <= 0
                      or not isinstance(state.keep_entries, int) or state.keep_entries <= 0
                      or state.keep_entries >= state.max_entries)
    if invalid_config:
        return ("accepted config",) if mutation == "accept invalid compaction config" else ("invalid config",)
    if state.corrupt and mutation != "compact unverified chain":
        return ("corrupt",)
    count = len(state.rows)
    needs_compaction = count + 1 > state.max_entries and mutation != "skip compaction"
    if not needs_compaction and state.signer is None and mutation == "require signer below cap":
        return ("base signer required",)
    base = None
    retained = state.rows
    if needs_compaction:
        if state.signer is None and mutation != "compact without signer":
            return ("base signer required",)
        retained = state.rows[-state.keep_entries:]
        dropped = state.rows[count - len(retained) - 1]
        base = (dropped.seq, dropped.digest)
    previous = retained[-1] if retained else None
    seq = (previous.seq or 0) + 1 if previous else 1
    previous_hash = previous.digest if previous else "GENESIS"
    return ("compacted" if needs_compaction else "appended", base,
            tuple(row.seq for row in retained), chained(state.incoming, seq, previous_hash))


def ledger_cases():
    at = "2026-06-12T00:00:00.000Z"
    before = "2026-06-11T22:59:59-01:00"
    future = "2026-06-12T01:00:01+01:00"
    first = chained(Row(at), 1, "GENESIS")
    second = chained(Row(future), 2, first.digest)
    incoming = Row(future)
    scan = "async function lastChainedEntry("
    append = "async function appendChainedLocked("
    for name, rows, mutation, fragments in (
        ("malformed-first", (None, first), "skip malformed JSON", ("parsed = JSON.parse(trimmed);", "throw corrupt();")),
        ("malformed-middle", (first, None, second), "skip malformed JSON", ("parsed = JSON.parse(trimmed);", "throw corrupt();")),
        ("malformed-last", (first, None), "skip malformed JSON", ("parsed = JSON.parse(trimmed);", "throw corrupt();")),
        ("missing-digest", (first, replace(second, digest=None)), "ignore partial fields", ("if (!hasSeq || !hasPrevHash || !hasEntryHash",)),
        ("sequence-gap", (first, chained(Row(future), 3, first.digest)), "ignore sequence",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "record.seq !== expectedSeq + 1")),
        ("broken-link", (first, chained(Row(future), 2, "unrelated")), "ignore previous hash",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "record.prev_hash !== expectedHash")),
        ("changed-payload", (first, replace(second, kind="verdict")), "ignore entry hash",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "record.entry_hash !== computeEntryHash(record.prev_hash, record)")),
        ("changed-timestamp", (first, replace(second, at="2026-06-13T00:00:00Z")), "ignore entry hash",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "record.entry_hash !== computeEntryHash(record.prev_hash, record)")),
        ("changed-payload-hash", (first, replace(second, payload_hash="attacker-controlled")), "ignore entry hash",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "record.entry_hash !== computeEntryHash(record.prev_hash, record)")),
        ("time-regression", (first, chained(Row(before), 2, first.digest)), "ignore regression",
         ("const atMs = strictIsoTimestampMs(record.at) as number;", "atMs < latestAtMs")),
        ("legacy-after-chain", (first, Row(at)), "allow late legacy",
         ("chainStarted = true;", "expectedSeq = record.seq as number;", "chainedEntries += 1;",
          "if (chainStarted || !validLedgerEventShape(record)) throw corrupt();")),
        ("invalid-event-kind", (chained(Row(at, ""), 1, "GENESIS"),), "skip event shape", ("!validLedgerEventShape(record)) throw corrupt();",)),
        ("invalid-event-time", (chained(Row("2026-02-30T00:00:00Z"), 1, "GENESIS"),), "skip event shape", ("!validLedgerEventShape(record)) throw corrupt();",)),
    ):
        yield case(f"ledger-refuses-{name}", LEDGER, (scan, *fragments), (rows, incoming, None, None, False),
                   ("corrupt", None), ledger_append, mutation, actions=("append",))
    for name, value in (
        ("date-only", "2026-06-12"), ("impossible-day", "2026-02-30T00:00:00Z"),
        ("missing-zone", "2026-06-12T00:00:00"), ("leap-second", "2026-06-12T00:00:60Z"),
        ("hour-24", "2026-06-12T24:01:00Z"),
    ):
        yield case(f"ledger-append-invalid-{name}", LEDGER,
                   (append, "const entryAtMs = strictIsoTimestampMs(entry.at);", 'throw new Error("ledger_invalid_timestamp");'),
                   ((first,), Row(value), None, None, False), ("invalid timestamp", None),
                   ledger_append, "allow invalid append time", actions=("append",))
    for name, rows, new, expected, tail, mutation, fragments in (
        ("clamp-backwards-time", (first,), Row(before), chained(Row(at), 2, first.digest), False,
         "allow backwards append", ("entryAtMs < prev.atMs", "base.at = new Date(prev.atMs).toISOString();")),
        ("ignore-caller-chain", (first,), Row(future, seq=77, prev="caller", digest="caller"), second, False,
         "trust caller chain", ('if (key === "seq" || key === "prev_hash" || key === "entry_hash") continue;', "seq: prev.seq + 1")),
        ("discard-partial-tail", (first,), incoming, second, True,
         "keep partial tail", ("await discardUncommittedJsonlTail(file);", "let prev = await lastChainedEntry(file);")),
    ):
        yield case(f"ledger-{name}", LEDGER, fragments, (rows, new, None, None, tail),
                   ("appended", expected), ledger_append, mutation, actions=("append",))
    for name, base, signer, fragments in (
        ("unverified", (7, "signed", False), "owner", ("!(await verifyLedgerBaseSignature(base))",)),
        ("missing-key", (7, "signed", True), None, ('if (!options.baseSignerKey) throw new Error("ledger_base_signer_required");',)),
        ("wrong-key", (7, "signed", True), "different", ("if (prev.baseSigner !== expectedSigner)",)),
    ):
        expected = "base signer required" if name == "missing-key" else "corrupt"
        yield case(f"ledger-base-{name}", LEDGER, fragments, ((), incoming, base, signer, False),
                   (expected, None), ledger_append, "ignore base trust", actions=("append",))
    later = "2026-06-12T01:00:00.000Z"
    third = chained(Row(later), 3, second.digest)
    compaction_incoming = Row("2026-06-12T02:00:00.000Z")
    compaction_rows = (first, second, third)
    compaction_scan = "if (prev.chainedEntries + 1 > options.maxEntries) {"
    compaction_fn = "async function compactLedgerIfNeeded("
    missing_signer = LedgerCompaction((first, second), compaction_incoming, 2, 1, None)
    yield case("ledger-compaction-refuses-missing-signer", LEDGER,
               (compaction_scan, 'if (!options.baseSignerKey) throw new Error("ledger_base_signer_required");'),
               missing_signer, ("base signer required",), compaction_append, "compact without signer",
               actions=("append",))
    signed_state = LedgerCompaction(compaction_rows, compaction_incoming, 3, 2, "owner")
    signed_expected = ("compacted", (1, first.digest), (2, 3), chained(compaction_incoming, 4, third.digest))
    yield case("ledger-compaction-signs-dropped-base-and-keeps-tail", LEDGER,
               (compaction_scan, compaction_fn, "const retained = chained.slice(-options.keepEntries);",
                "const dropped = chained[chained.length - retained.length - 1];",
                "const signedBase = await signLedgerBase(dropped.seq, dropped.entry_hash, options.baseSignerKey);"),
               signed_state, signed_expected, compaction_append, "skip compaction", actions=("append",))
    unverified_state = replace(signed_state, corrupt=True)
    yield case("ledger-compaction-refuses-unverified-chain", LEDGER,
               (compaction_scan, compaction_fn, "const verification = await verifyLedger(file, { baseSigner: signer });",
                'throw new Error("ledger_compaction_refused_unverified_chain");'),
               unverified_state, ("corrupt",), compaction_append, "compact unverified chain", actions=("append",))
    below_cap = LedgerCompaction((first,), compaction_incoming, 2, 1, None)
    below_expected = ("appended", None, (1,), chained(compaction_incoming, 2, first.digest))
    yield case("ledger-compaction-not-required-before-cap", LEDGER,
               (compaction_scan, "await compactLedgerIfNeeded(file, options);"),
               below_cap, below_expected, compaction_append, "require signer below cap", actions=("append",))
    for name, maximum, keep in (
        ("zero-max", 0, 1), ("zero-keep", 2, 0), ("equal-keep", 2, 2), ("over-keep", 2, 3),
    ):
        state = LedgerCompaction((), compaction_incoming, maximum, keep, "owner")
        yield case(f"ledger-compaction-config-{name}", LEDGER,
                   ("export async function appendLedger(",
                    'if (!Number.isInteger(maxEntries) || maxEntries <= 0) throw new Error("invalid_ledger_max_entries");',
                    'if (!Number.isInteger(keepEntries) || keepEntries <= 0 || keepEntries >= maxEntries) throw new Error("invalid_ledger_keep_entries");'),
                   state, ("invalid config",), compaction_append, "accept invalid compaction config",
                   actions=("append",))


JS_WHITESPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def has_control(value):
    return any(category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for char in value)


def rule_boundary(state, _, mutation):
    mode, value = state
    scope = value if mode != "actor" else "read"
    actor = value if mode == "actor" else "owner"
    normalized = scope.strip(JS_WHITESPACE).lower()
    if mutation != "skip raw check" and (has_control(scope) or has_control(actor)):
        diagnostic = f"invalid_rule_key:{value}" if mutation == "echo raw key" else "invalid_rule_key:control_text"
        return False if mode == "configuration" else ("cannot", diagnostic)
    if has_control(normalized) or has_control(actor):
        return ("cannot", f"invalid_rule_key:{value}") if mutation == "echo raw key" else (
            "cannot", "invalid_rule_key:control_text")
    return True if mode == "configuration" else ("ask", "house:*=ask")


def over_cap(count, limit, mutation):
    return count > limit or (count == limit and mutation == "reject at cap")


def ingress(state, _, mutation):
    kind, payload, limit = state
    if kind == "inbox":
        invalid = over_cap(payload, 1000, mutation) and mutation != "ignore inbox cap"
        return "invalid_inbox_max_entries" if invalid else "load inbox"
    if kind == "jsonl":
        record = json.dumps({"x": payload}, separators=(",", ":"), ensure_ascii=False) + "\n"
        count = len(record) if mutation == "count code points" else len(record.encode("utf-8"))
        if mutation == "omit newline":
            count -= 1
        return "bounded_jsonl_record_too_large" if over_cap(count, limit, mutation) else "append"
    if kind == "query":
        invalid = any(ord(char) < 32 or ord(char) == 127 for char in payload)
        invalid = invalid or (mutation != "ascii only" and has_control(payload))
        return "invalid_query" if invalid else "accepted"
    if over_cap(sum(map(len, payload)), limit, mutation) and mutation != "ignore body cap":
        return "body too large"
    try:
        text = b"".join(payload).decode(errors="replace" if mutation == "decode with replacement" else "strict")
        if text:
            json.loads(text)
        return "accepted"
    except (UnicodeError, ValueError):
        return "bad json"


def input_cases():
    for label, char in (("tab", "\t"), ("line-feed", "\n"), ("bom", "\ufeff"), ("line-separator", "\u2028")):
        for mode, fragments, expected in (
            ("configuration", ("function validRuleScope(", "if (hasUnicodeControlText(scope)) return false;", "const normalized = normalizeScope(scope);"), False),
            ("scope", ("export function decide(", "hasUnicodeControlText(input.scope)", 'rule: "invalid_rule_key:control_text"'), ("cannot", "invalid_rule_key:control_text")),
        ):
            yield case(f"rules-{mode}-rejects-{label}-before-trim", RULES, fragments,
                       (mode, f"read{char}"), expected, rule_boundary, "skip raw check")
    for label, char in (("c1", "\u0085"), ("bidi", "\u202e"), ("surrogate", "\ud800"), ("paragraph", "\u2029")):
        yield case(f"rules-actor-{label}-uses-fixed-diagnostic", RULES,
                   ("export function decide(", "hasUnicodeControlText(input.actor)", 'rule: "invalid_rule_key:control_text"'),
                   ("actor", f"owner{char}"), ("cannot", "invalid_rule_key:control_text"), rule_boundary, "echo raw key")
        yield case(f"trigger-query-rejects-{label}", TRIGGER,
                   ("export function validateTriggerConfig(", 'if (hasUnicodeControlText(raw.query)) return fail("invalid_query");'),
                   ("query", f"from:sender{char}", 200), "invalid_query", ingress, "ascii only")
    for label, invalid in (("truncated-2-byte", b"\xc2"), ("truncated-3-byte", b"\xe4\xb8"),
                           ("truncated-4-byte", b"\xf0\x9f\x98"), ("bad-continuation", b"\x80"),
                           ("surrogate-encoding", b"\xed\xa0\x80"), ("overlong", b"\xc0\xaf")):
        yield case(f"console-rejects-{label}", CONSOLE,
                   ("const bytes = Buffer.concat(chunks);", 'new TextDecoder("utf-8", { fatal: true }).decode(bytes);', "resolve(JSON.parse("),
                   ("console", (b'{"x":"', invalid, b'"}'), 16 * 1024), "bad json", ingress, "decode with replacement")
    body = b'{"x":"' + "界".encode() * 5460 + b'"}'
    yield case("console-counts-body-bytes-across-chunks", CONSOLE,
               ('req.on("data", (chunk: Buffer) => {', "size += chunk.length;", "if (size > MAX_BODY)", "req.destroy();"),
               ("console", (body[:8192], body[8192:]), 16 * 1024), "body too large", ingress, "ignore body cap")
    exact_body = b'{"x":"' + b"a" * 16376 + b'"}'
    yield case("console-accepts-body-at-exact-byte-cap", CONSOLE,
               ('req.on("data", (chunk: Buffer) => {', "size += chunk.length;", "if (size > MAX_BODY)"),
               ("console", (exact_body[:8192], exact_body[8192:]), 16 * 1024), "accepted", ingress, "reject at cap")
    for label, value, count in (("two-byte", "é", 10), ("three-byte", "界", 11), ("four-byte", "😀", 12)):
        yield case(f"jsonl-{label}-record-bounded-by-bytes", JSONL,
                   ("const recordBytes = Buffer.byteLength(record,", "if (recordBytes > maxBytes)", "const key = path.resolve(filePath);"),
                   ("jsonl", value, count), "bounded_jsonl_record_too_large", ingress, "count code points")
    for label, value, count in (("two-byte", "é", 11), ("three-byte", "界", 12), ("four-byte", "😀", 13)):
        yield case(f"jsonl-{label}-record-accepts-exact-byte-cap", JSONL,
                   ("const recordBytes = Buffer.byteLength(record,", "if (recordBytes > maxBytes)"),
                   ("jsonl", value, count), "append", ingress, "reject at cap")
    yield case("jsonl-includes-line-terminator-in-cap", JSONL,
               ("const record = ", "const recordBytes = Buffer.byteLength(record,", "if (recordBytes > maxBytes)"),
               ("jsonl", "a", 9), "bounded_jsonl_record_too_large", ingress, "omit newline")
    yield case("jsonl-accepts-line-terminator-at-exact-cap", JSONL,
               ("const record = ", "const recordBytes = Buffer.byteLength(record,", "if (recordBytes > maxBytes)"),
               ("jsonl", "a", 10), "append", ingress, "reject at cap")
    yield case("inbox-accepts-configured-cap-1000", INBOX,
               ("export async function appendInboxOnce(", "if (maxEntries > DEFAULT_MAX_INBOX_ENTRIES)"),
               ("inbox", 1000, 1000), "load inbox", ingress, "reject at cap")
    for size in (1001, 10_000):
        yield case(f"inbox-rejects-configured-cap-{size}", INBOX,
                   ("export async function appendInboxOnce(", "if (maxEntries > DEFAULT_MAX_INBOX_ENTRIES)", "const normalizedEntry = normalizeInboxEntry(entry);"),
                   ("inbox", size, 1000), "invalid_inbox_max_entries", ingress, "ignore inbox cap")


CASES = (*task_cases(), *revocation_cases(), *registry_cases(), *atomic_write_cases(), *ledger_cases(), *input_cases())
SOURCE_CASES = defaultdict(list)
for item in CASES:
    SOURCE_CASES[item.path].append(item.source)


def run_checks(*, mutate=False):
    return [item.run(MODEL, mutate=mutate) for item in CASES]
