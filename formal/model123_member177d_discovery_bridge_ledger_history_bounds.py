"""Bounded source contracts for the merged Wave 177D member worker."""

from collections import defaultdict
from itertools import product
import re

from model67util import SourceCase, TransitionCase

MODEL = "wave186a-member177d-discovery-bridge-ledger-history"
DETECT = "workers/xmtp-member/src/helper/detectedAssistants.ts"
BRIDGE = "workers/xmtp-member/src/bot-bridge.ts"
LEDGER = "workers/xmtp-member/src/ledger.ts"
ACTIVITY = "workers/xmtp-member/src/helper/activitySync.ts"
HISTORY = "workers/xmtp-member/src/roomHistorySync.ts"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


def register(path, family, fragments, rows, step, *, actions=("evaluate",), gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def directory_view(state, event, fault):
    platform, dirs = state
    seen = set()
    out = []
    for raw in dirs:
        if len(out) >= 256 and fault != "remove directory cap":
            break
        directory = raw.strip()
        if not directory:
            continue
        if platform == "win32":
            absolute = bool(re.match(r"(?:[A-Za-z]:)?[/\\]", directory))
            key = re.sub(r"[/\\]+", r"\\", directory).rstrip("\\").lower()
        else:
            absolute = directory.startswith("/")
            key = directory.rstrip("/") or "/"
        if not absolute or (key in seen and fault != "keep duplicate"):
            continue
        seen.add(key)
        out.append(directory)
    return len(out), out[0] if out else None, out[-1] if out else None


def directory_inputs(platform, size, alias):
    dirs = tuple(f"C:/Tool{i}" if platform == "win32" else f"/Tool{i}" for i in range(size))
    return ("", "relative", f" {dirs[0]} ", alias, *dirs[1:]), dirs


for platform, aliases in (("win32", ("c:/tool0/", "C:\\TOOL0", "C://Tool0//")),
                          ("linux", ("/Tool0/", " /Tool0 ", "/Tool0////"))):
    register(DETECT, f"discovery-directories-{platform}", (
        "function normalizeDirKey(", "export const MAX_ASSISTANT_SEARCH_DIRS = 256;",
        "export function dedupeSearchDirs(", "if (out.length >= MAX_ASSISTANT_SEARCH_DIRS) break;",
        'const dir = String(raw ?? "").trim();', "if (!dir) continue;",
        'platform === "win32" ? path.win32.isAbsolute(dir) : path.posix.isAbsolute(dir)',
        "if (!absolute) continue;", "const key = normalizeDirKey(dir, platform);",
        "if (seen.has(key)) continue;", "out.push(dir);",
    ), (
        (f"{size}-{index}", (platform, raw), (min(256, size), dirs[0], dirs[min(256, size) - 1]),
         "remove directory cap" if size > 256 else "keep duplicate")
        for size, (index, alias) in product((1, 2, 254, 255, 256, 257, 258, 300), enumerate(aliases))
        for raw, dirs in (directory_inputs(platform, size, alias),)
    ), directory_view)


def extension_view(state, event, fault):
    platform, command, raw = state
    if platform != "win32":
        return (command,)
    names = [command]
    seen = set()
    for value in raw or (".exe", ".cmd", ".bat", ".com"):
        if len(names) == 33 and fault != "remove extension cap":
            break
        ext = value.strip().lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,16}", ext) and fault != "ignore extension grammar":
            continue
        if ext in seen and fault != "keep extension duplicate":
            continue
        seen.add(ext)
        names.append(command + ext)
    return tuple(names)


register(DETECT, "discovery-extension-grammar", (
    "const MAX_WINDOWS_PATH_EXTS = 32;", r"const WINDOWS_PATH_EXT_RE = /^\.[A-Za-z0-9]{1,16}$/;",
    "function windowsPathExtensions(", "if (out.length >= MAX_WINDOWS_PATH_EXTS) break;",
    "const ext = raw.trim().toLowerCase();", "if (!WINDOWS_PATH_EXT_RE.test(ext) || seen.has(ext)) continue;",
    'if (platform !== "win32") return [command];', "const exts = windowsPathExtensions(rawExts);",
    'return [command, ...exts.map((ext) => `${command}${ext}`)];',
), (
    *((f"malformed-{command}-{index}", ("win32", command, (".EXE", invalid, " .CMD ", ".exe")),
       (command, command + ".exe", command + ".cmd"), "ignore extension grammar")
      for command, (index, invalid) in product(
          ("codex", "cursor-agent", "agent"),
          enumerate((".", "..", "exe", ".a b", ".a-b", ".é", ".a_b", "." + "a" * 17, ".a.b", ".a/b", ".a\\b")),
      )),
    *((f"cap-{command}-{count}", ("win32", command, tuple(f".X{i}" for i in range(count))),
       (command, *(f"{command}.x{i}" for i in range(32))), "remove extension cap")
      for command, count in product(("codex", "agent", "cursor"), (33, 34, 64))),
), extension_view, gap=3400)


def discovery_priority(state, event, fault):
    commands, names, dirs, probes = state
    for command in commands:
        for name in names:
            for directory in dirs:
                hit = dict(probes).get((command, name, directory), "absent")
                if hit == "executable" or (hit == "error" and fault == "count failed probe"):
                    return command, True
    return None, False


register(DETECT, "discovery-probe-order", (
    "outer: for (const command of entry.commandCandidates)",
    "for (const fileName of executableNames(command, platform, pathExts))",
    "for (const dir of searchDirs)", "found = await deps.isExecutable(filePath);",
    "} catch {", "found = false;", "if (found)", "commandName = command;", "break outer;",
    "const detected = commandName !== null;",
), (
    (f"{first}-{second}-{later}-{error_dir}",
     ((first, second), ("bare", "exe"), ("path", "fallback"),
      (((first, "bare", error_dir), "error"), ((second, "exe", "fallback"), later))),
     (second, True) if later == "executable" else (None, False), "count failed probe")
    for first, second in (("cursor-agent", "agent"), ("agent", "cursor"))
    for later, error_dir in product(("executable", "absent"), ("path", "fallback"))
), discovery_priority)


def bridge_read(state, event, fault):
    parent, leaf, mode, size, utf8 = state
    if parent != "safe" and fault != "skip parent guard":
        return "reject-parent"
    if leaf == "missing":
        return "missing"
    if leaf == "symlink" and fault != "allow leaf link":
        return "reject-open"
    if leaf == "directory" or mode & 0o077:
        return "reject-private-file"
    if size > 65536 and fault != "skip read limit":
        return "reject-size"
    return "loaded" if utf8 else "reject-encoding"


register(BRIDGE, "bridge-state-read", (
    "async function assertBridgeStatePathSafe(", "assertNoSymlinkedPathComponents(path.dirname(file),",
    "async function readState(", "await assertBridgeStatePathSafe(file);",
    "constants.O_RDONLY | constants.O_NOFOLLOW", 'error.code === "ENOENT"',
    "if (!info.isFile() || (info.mode & 0o077) !== 0)", "if (info.size > 64 * 1024)",
    "const bytes = Buffer.alloc(64 * 1024 + 1);",
    "if (total > 64 * 1024)", "if (!isUtf8(bytes.subarray(0, total)))",
), (
    *((f"linked-parent-{leaf}-{mode:o}-{size}", ("linked", leaf, mode, size, True),
       "reject-parent", "skip parent guard")
      for leaf, mode, size in product(("missing", "symlink", "file"), (0o600, 0o644), (65536, 65537))),
    *((f"linked-leaf-{mode:o}-{size}-{utf8}", ("safe", "symlink", mode, size, utf8),
       "reject-open", "allow leaf link")
      for mode, size, utf8 in product((0o600, 0o640), (65536, 65537), (False, True))),
    *((f"oversized-{mode:o}-{size}-{utf8}", ("safe", "file", mode, size, utf8),
       "reject-size", "skip read limit")
      for mode, size, utf8 in product((0o400, 0o600), (65537, 131072), (False, True))),
), bridge_read)


def bridge_renew(state, event, fault):
    token, next_token, writable, persisted, writes = state
    if event == "renew" and token != next_token:
        if not writable and fault != "publish before persistence":
            return token, next_token, writable, persisted, writes + 1
        return next_token, next_token, writable, next_token if writable else persisted, writes + 1
    return state


register(BRIDGE, "bridge-token-persistence", (
    "onToken: async (token) => {", "if (token === currentSeat.agent_token) return;",
    "await writeJsonSecure(seatFile, { ...currentSeat, agent_token: token });",
    "currentSeat.agent_token = token;",
), (
    (f"{current}-{renewal}", (current, renewal, False, current, 0),
     (current, renewal, False, current, 1), "publish before persistence")
    for current, renewal in product(("prior", "renewed", "later"), repeat=2)
    if current != renewal
), bridge_renew, actions=("renew",))


def ledger_directory(state, event, fault):
    before, after = state
    if not before and fault != "skip pre-create validation":
        return "reject-before-create"
    if not after and fault != "skip post-create validation":
        return "reject-before-lock"
    return "lock"


register(LEDGER, "ledger-directory-validation", (
    "const dir = path.dirname(file);",
    'await assertNoSymlinkedPathComponents(dir, () => new Error("unsafe_ledger_directory"));',
    "await mkdir(dir, { recursive: true, mode: 0o700 });",
    'await assertNoSymlinkedPathComponents(dir, () => new Error("unsafe_ledger_directory"));',
    "await chmod(dir, 0o700);", 'const lockFile = `${file}.append-lock`;',
), (
    ("unsafe-before", (False, True), "reject-before-create", "skip pre-create validation"),
    ("unsafe-throughout", (False, False), "reject-before-create", "skip pre-create validation"),
    ("unsafe-after-create", (True, False), "reject-before-lock", "skip post-create validation"),
), ledger_directory)


def chain_issues(state, event, fault):
    base_seq, rows = state
    prev_seq = base_seq
    prev_hash = "base"
    prev_at = None
    issues = []
    for seq, parent, digest, computed, at in rows:
        for issue, valid in (
            ("sequence_gap", seq == prev_seq + 1),
            ("prev_link_mismatch", parent == prev_hash),
            ("entry_hash_mismatch", digest == computed),
            ("invalid_timestamp", at is not None),
            ("timestamp_regression", at is None or prev_at is None or at >= prev_at),
        ):
            if not valid and fault != issue:
                issues.append(issue)
        if at is not None:
            prev_at = at
        prev_seq, prev_hash = seq, digest
    return tuple(issues)


def ledger_rows(base, position, issue, flat_time):
    rows = []
    parent = "base"
    seq = base
    for index in range(4):
        seq += 1 + (index == position and issue == "sequence_gap")
        digest = f"hash-{index}"
        at = 100 + (0 if flat_time else index)
        rows.append((seq, "other" if index == position and issue == "prev_link_mismatch" else parent,
                     digest, "other" if index == position and issue == "entry_hash_mismatch" else digest,
                     (None if issue == "invalid_timestamp" else 99)
                     if index == position and issue in ("invalid_timestamp", "timestamp_regression") else at))
        parent = digest
    return tuple(rows)


register(LEDGER, "ledger-chain-continuity", (
    "let prevSeq = opts?.base?.seq ?? 0;", "let prevHash = opts?.base?.entry_hash ?? LEDGER_GENESIS_PREV_HASH;",
    "if (atMs === null)", 'code: "invalid_timestamp"',
    "atMs < previousChainedAtMs", 'code: "timestamp_regression"',
    "if (seq !== prevSeq + 1)", 'code: "sequence_gap"',
    "if (prev !== prevHash)", 'code: "prev_link_mismatch"',
    "if (hash !== computeEntryHash(prev, entry))", 'code: "entry_hash_mismatch"',
    "prevSeq = seq;", "prevHash = hash;",
), (
    (f"{base}-{position}-{issue}-{flat}", (base, ledger_rows(base, position, issue, flat)), (issue,), issue)
    for base, position, issue, flat in product(
        (0, 24), range(4),
        ("sequence_gap", "prev_link_mismatch", "entry_hash_mismatch", "invalid_timestamp", "timestamp_regression"),
        (False, True),
    )
    if position > 0 or issue != "timestamp_regression"
), chain_issues, gap=2100)


def verify_base(state, event, fault):
    first, shape, signer, signature = state
    if not first or not shape:
        return False
    return (signer == "expected" or fault == "ignore expected signer") and (
        signature or fault == "ignore base signature"
    )


register(LEDGER, "ledger-signed-base", (
    "const parsedBase = parseLedgerBase(parsed);",
    "if (total === 1 && parsedBase)", 'code: "invalid_base"',
    "const expected = opts?.baseSigner?.toLowerCase();",
    "if (!expected || base.signer !== expected || !await verifyLedgerBaseSignature(base))",
), (
    ("absent-expected-signer", (True, True, "absent", True), False, "ignore expected signer"),
    ("different-expected-signer", (True, True, "different", True), False, "ignore expected signer"),
    ("bad-signature", (True, True, "expected", False), False, "ignore base signature"),
), verify_base)


def anchored_head(state, event, fault):
    head, base, requested, actual, expected = state
    if requested <= 0:
        return "verified"
    if (head is None or head < requested) and fault != "ignore truncated head":
        return "anchor_truncated"
    if head is None or head < requested:
        return "verified"
    if base is not None and requested < base and fault != "require pre-compaction entry":
        return "verified"
    if actual is None:
        return "anchor_missing"
    if actual != expected and fault != "ignore hash mismatch":
        return "anchor_hash_mismatch"
    return "verified"


register(LEDGER, "ledger-anchored-head", (
    "const head = chained > 0 ? { seq: prevSeq, entry_hash: prevHash } : null;",
    "if (anchor && anchor.head_seq > 0)", "if (!head || head.seq < anchor.head_seq)",
    'code: "anchor_truncated"', "opts?.base && anchor.head_seq < opts.base.seq",
    "const anchoredHash = bySeq.get(anchor.head_seq);",
    "if (anchoredHash === undefined)", 'code: "anchor_missing"',
    "anchoredHash !== anchor.head_hash", 'code: "anchor_hash_mismatch"',
), (
    ("missing-chained-head", (None, None, 2, None, "expected"), "anchor_truncated", "ignore truncated head"),
    ("short-chained-head", (3, None, 4, None, "expected"), "anchor_truncated", "ignore truncated head"),
    ("covered-by-compaction", (12, 8, 7, None, "expected"), "verified", "require pre-compaction entry"),
    ("compaction-base-mismatch", (12, 8, 8, "different", "expected"),
     "anchor_hash_mismatch", "ignore hash mismatch"),
    ("retained-entry-mismatch", (12, 8, 10, "different", "expected"),
     "anchor_hash_mismatch", "ignore hash mismatch"),
), anchored_head)


def checkpoint_upload(state, event, fault):
    guard, prev, head, last_seen, uploaded, outcome = state
    if event == "evaluate":
        gates = dict(guard)
        gates["fresh"] = head > prev
        if fault in gates:
            gates[fault] = True
        return guard, prev, head, last_seen, all(gates.values()), outcome
    if event == "response" and uploaded and (outcome == "ok" or fault == "advance on failure"):
        return guard, prev, head, head, uploaded, outcome
    return state


CHECKPOINT_GATES = ("signed-shape", "signature", "room", "stream", "stream-size", "ledger-anchor")
register(ACTIVITY, "activity-checkpoint-admission", (
    "const verification = await verifyLedger(ledgerFile, { baseSigner, anchoredCheckpoint: anchor });",
    'if (!verification.ok) throw new Error("checkpoint ledger verification failed");',
    "const checkpointVerification = isSignedLedgerCheckpoint(rawCp)",
    "await verifyLedgerCheckpoint(rawCp, ledgerSigner)", "isSignedLedgerCheckpoint(rawCp) &&",
    "checkpointVerification.ok &&", "rawCp.room_id === rec.roomId &&",
    "rawCp.stream_id === ledgerSigner &&", "rawCp.stream_id.length > 0 &&", "rawCp.stream_id.length <= 64",
    "if (rawCp.head_seq > prevSeq)",
    "ledgerVerification = await verifyAnchoredCheckpointLedger(ledgerFile, ledgerSigner, rawCp);",
    "await client.reportCheckpoints([rawCp]);", "progress.checkpointSeq.set(rec.seatId, rawCp.head_seq);",
), (
    (f"{fault}-{prev}-{delta}-{outcome}", (guards, prev, head, prev, False, outcome),
     (guards, prev, head, prev, fault == "advance on failure", outcome), fault)
    for fault, prev, delta, outcome in product(
        (*CHECKPOINT_GATES, "fresh", "advance on failure"), (-1, 0, 17), (0, 1, 2), ("ok", "failed"),
    )
    if (delta == 0) == (fault == "fresh") and (fault != "advance on failure" or outcome == "failed")
    for guards in (tuple((gate, gate != fault) for gate in CHECKPOINT_GATES),)
    for head in (prev + delta,)
), checkpoint_upload, actions=("evaluate", "response"), gap=3100)


def history_message(state, event, fault):
    size, hidden, string, stamp, prior = state
    valid = string and 0 < size <= 256 and (not hidden or fault == "ignore hidden character")
    if fault == "ignore byte limit":
        valid = string and size > 0 and not hidden
    if fault == "allow empty id":
        valid = string and size <= 256 and not hidden
    if fault == "accept nonstring id":
        valid = not hidden and 0 < size <= 256
    cursor = prior if prior > stamp else stamp
    return cursor, ("raw" if valid else "digest") if cursor == stamp else "prior", not valid


register(HISTORY, "history-malformed-id-cursor", (
    "const MAX_HISTORY_MESSAGE_ID_BYTES = 256;", 'typeof value === "string" && value.length > 0',
    'Buffer.byteLength(value, "utf8") <= MAX_HISTORY_MESSAGE_ID_BYTES', "!HIDDEN_IDENTIFIER_RE.test(value)",
    'const hash = createHash("sha256");', 'return `sha256:${hash.digest("hex")}`;',
    "id: malformedHistoryCursorId(rawItem.id)", "const {item,validMessageId}=historyCursorItem(rawItem);",
    "if (pageMaxNs === null || ns >= pageMaxNs)", "pageMaxId = item.id;",
    "if (!validMessageId) { skipped += 1; continue; }",
), (
    (f"{shape}-{stamp}-{prior}", (size, hidden, string, stamp, prior),
     (max(stamp, prior), "digest" if stamp >= prior else "prior", True), fault)
    for (shape, size, hidden, string, fault), stamp, prior in product(
        (("empty", 0, False, True, "allow empty id"), ("overlong", 257, False, True, "ignore byte limit"),
         ("multibyte-overlong", 258, False, True, "ignore byte limit"),
         ("hidden", 12, True, True, "ignore hidden character"),
         ("nonstring", 12, False, False, "accept nonstring id")),
        (1, 100, 200), (0, 100, 300),
    )
), history_message, gap=3700)


def page_advance(state, event, fault):
    page_limit, fetch, full, previous_max, page_max, after = state
    if not full:
        return "stop"
    if page_max is not None and previous_max == page_max:
        if fetch >= 1000 and fault != "continue past tie cap":
            return "overflow"
        next_fetch = max(fetch + 1, fetch * 2)
        if fault != "remove tie growth clamp":
            next_fetch = min(1000, next_fetch)
    else:
        next_fetch = page_limit
    next_after = (page_max or 0) - 1
    return next_fetch, next_after if fault == "allow rewind" else max(after, next_after)


register(HISTORY, "history-bounded-page-advance", (
    "const MAX_HISTORY_TIE_FETCH_LIMIT = 1_000;", "if (batch.length < fetchLimit) break;",
    "if (pageMaxNs !== null && prevMax === pageMaxNs)",
    'if (fetchLimit >= MAX_HISTORY_TIE_FETCH_LIMIT) throw new Error("history_timestamp_tie_overflow");',
    "Math.min(MAX_HISTORY_TIE_FETCH_LIMIT, Math.max(fetchLimit + 1, fetchLimit * 2));",
    "} else { fetchLimit = pageLimit; }",
    "const previousAfterNs = afterNs ?? 0n;", "afterNs = (pageMaxNs ?? 0n) - 1n;",
    "if (afterNs < previousAfterNs) afterNs = previousAfterNs;",
), (
    *((f"tie-{page_limit}-{fetch}-{stamp}", (page_limit, fetch, True, stamp, stamp, 0),
       "overflow" if fetch == 1000 else (1000, stamp - 1),
       "continue past tie cap" if fetch == 1000 else "remove tie growth clamp")
      for page_limit, fetch, stamp in product((125, 200, 500), (501, 800, 999, 1000), (1, 100))),
    *((f"rewind-{page_limit}-{stamp}-{after}", (page_limit, page_limit, True, None, stamp, after),
       (page_limit, after), "allow rewind")
      for page_limit, stamp, after in product((1, 200, 500), (None, 0, 4), (4, 20))),
), page_advance, gap=7900)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
