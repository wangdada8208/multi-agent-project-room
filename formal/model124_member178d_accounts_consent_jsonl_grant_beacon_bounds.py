"""Bounded contracts for the Wave 178D XMTP member/account privacy surfaces."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, product
import math
import re
import unicodedata

from model67util import SourceCase, TransitionCase
from modelcheck import bfs_check

MODEL = "wave187a-member178d-accounts-consent-jsonl-grant-beacon"
ACCOUNTS = "workers/xmtp-member/src/accounts.ts"
ACTIVITY = "workers/xmtp-member/src/activity.ts"
JSONL = "workers/xmtp-member/src/boundedJsonl.ts"
CONSENT = "workers/xmtp-member/src/consentQueue.ts"
GRANT = "workers/xmtp-member/src/grant.ts"
POINTER = "workers/xmtp-member/src/pointerBeacon.ts"
SECURE = "workers/xmtp-member/src/secureFile.ts"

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


def register(path, family, fragments, rows, step, *, actions=("evaluate",), gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def guard_cases(path, family, start, guards, end, success, *, gap=500, incompatible=()):
    fragments = (start, *(fragment for _, fragment, _ in guards), end)
    decisions = {key: rejection for key, _, rejection in guards}
    rows = [("all-pass", (), success, "omit final effect")]
    for key, rejection in decisions.items():
        rows.append((key, (key,), rejection, key))
    for first, second in combinations(decisions, 2):
        if decisions[first] != decisions[second] and (first, second) not in incompatible:
            rows.append((f"{first}-before-{second}", (second, first), decisions[first], first))

    ordered_decisions = tuple(decisions.items())
    for name, failed, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)
        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(GuardCase(source, ordered_decisions, failed, expected, success))


def has_control(text, *, allow_joiners=False):
    allowed = {"\u200c", "\u200d"} if allow_joiners else set()
    return any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} and ch not in allowed for ch in text)


ACCOUNT_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
CRED_FILE_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}\.json$")


def normalize_account(raw):
    account_id, service, label, cred_path, extra = raw
    if not ACCOUNT_ID_RE.fullmatch(account_id or ""):
        return None, False
    if service not in ("gmail", "google_calendar"):
        return None, False
    if not isinstance(label, str) or not 1 <= len(label) <= 64 or has_control(label):
        return None, False
    if not CRED_FILE_RE.fullmatch(cred_path or ""):
        return None, False
    return (account_id, service, label, cred_path), bool(extra)


def account_normalize_step(state, event, fault):
    normalized, scrub = normalize_account(state)
    if fault == "accept invalid account metadata" and normalized is None:
        account_id, service, label, cred_path, _extra = state
        return ("accepted", account_id, service, label, cred_path, True)
    if fault == "retain secret metadata" and normalized is not None:
        return ("normalized", normalized, False)
    if fault == "reject valid account metadata" and normalized is not None:
        return ("rejected",)
    return ("normalized", normalized, scrub) if normalized is not None else ("invalid",)


account_rows = []
valid_account = ("work.mail", "gmail", "工作邮箱", "work.json", False)
for index, raw in enumerate((
    valid_account,
    ("a" * 64, "google_calendar", "Calendar", "c.json", True),
    ("", "gmail", "label", "c.json", False),
    ("bad/id", "gmail", "label", "c.json", False),
    ("a" * 65, "gmail", "label", "c.json", False),
    ("id", "slack", "label", "c.json", False),
    ("id", "gmail", "", "c.json", False),
    ("id", "gmail", "x" * 65, "c.json", False),
    ("id", "gmail", "bad\u200blabel", "c.json", False),
    ("id", "gmail", "label", "", False),
    ("id", "gmail", "label", "../c.json", False),
    ("id", "gmail", "label", "/tmp/c.json", False),
    ("id", "gmail", "label", "c.txt", False),
    ("id", "gmail", "label", "a" * 125 + ".json", False),
    ("id", "gmail", "label", "a" * 124 + ".json", False),
    ("id", "google_calendar", "汉字标签", "c.json", True),
)):
    expected = account_normalize_step(raw, "evaluate", None)
    fault = "reject valid account metadata" if expected[0] == "normalized" else "accept invalid account metadata"
    if expected[0] == "normalized" and expected[2]:
        fault = "retain secret metadata"
    account_rows.append((f"normalize-{index}", raw, expected, fault))
register(ACCOUNTS, "accounts-metadata-shape", (
    "const ACCOUNT_ID_RE = /^[a-zA-Z0-9._-]{1,64}$/;",
    'const ACCOUNT_SERVICES = ["gmail", "google_calendar"] as const;',
    "export const CRED_FILE_RE = /^[a-zA-Z0-9._-]{1,128}\\.json$/;",
    "LABEL_CONTROL_CHARS.test(raw.label)",
    "return { id: raw.id, service: raw.service, label: raw.label, cred_path: raw.cred_path };",
), account_rows, account_normalize_step, gap=1100)


def credential_path_step(state, event, fault):
    root, cred_path, basename_matches, inside_root = state
    if not CRED_FILE_RE.fullmatch(cred_path or ""):
        outcome = "invalid_cred_path"
    elif not basename_matches:
        outcome = "cred_path_escapes_root"
    elif not inside_root:
        outcome = "cred_path_escapes_root"
    else:
        outcome = f"{root}/{cred_path}"
    if fault == "accept invalid credential path" and outcome == "invalid_cred_path":
        return f"{root}/{cred_path}"
    if fault == "accept escaping credential path" and outcome == "cred_path_escapes_root":
        return f"{root}/escaped.json"
    if fault == "reject safe credential path" and outcome.startswith(f"{root}/") and outcome != "invalid_cred_path":
        return "cred_path_escapes_root"
    return outcome


register(ACCOUNTS, "accounts-credential-path-root", (
    "export function resolveCredentialPath(credDir: string, credPath: string): string {",
    'throw new Error("invalid_cred_path");',
    "const root = path.resolve(credDir);",
    "const resolved = path.resolve(root, credPath);",
    'throw new Error("cred_path_escapes_root");',
    "return resolved;",
), (
    (name, state, credential_path_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("plain", ("/cred", "a.json", True, True), "reject safe credential path"),
        ("dotfile", ("/cred", ".a.json", True, True), "reject safe credential path"),
        ("longest-valid", ("/cred", "a" * 124 + ".json", True, True), "reject safe credential path"),
        ("too-long", ("/cred", "a" * 129 + ".json", True, True), "accept invalid credential path"),
        ("empty", ("/cred", "", True, True), "accept invalid credential path"),
        ("parent", ("/cred", "../a.json", True, True), "accept invalid credential path"),
        ("absolute", ("/cred", "/tmp/a.json", True, True), "accept invalid credential path"),
        ("separator", ("/cred", "sub/a.json", True, True), "accept invalid credential path"),
        ("wrong-basename", ("/cred", "a.json", False, True), "accept escaping credential path"),
        ("outside-root", ("/cred", "a.json", True, False), "accept escaping credential path"),
    )
), credential_path_step, gap=900)


guard_cases(ACCOUNTS, "accounts-credential-file-open", "async function openCredentialFileNoFollow(file: string): Promise<FileHandle> {", (
    ("symlink-open", 'if (code === "ELOOP") throw new Error("cred_symlink");', "cred_symlink"),
    ("missing-file", 'if (code === "ENOENT") throw new Error("cred_not_file");', "cred_not_file"),
    ("not-regular", 'if (!st.isFile()) throw new Error("cred_not_file");', "cred_not_file"),
    ("insecure-mode", 'if ((st.mode & 0o777) !== 0o600) throw new Error("cred_insecure_mode");', "cred_insecure_mode"),
    ("hardlinked", 'if (st.nlink !== 1) throw new Error("cred_hardlink");', "cred_hardlink"),
    ("too-large", 'if (st.size > CREDENTIAL_FILE_MAX_BYTES) throw new Error("cred_too_large");', "cred_too_large"),
), "return handle;", "verified credential handle", gap=700)


def account_add_step(state, event, fault):
    valid, duplicate, count, maximum, write_fails = state
    if not valid:
        outcome = ("invalid", count)
    elif duplicate:
        outcome = ("duplicate", count)
    elif count >= maximum:
        outcome = ("full", count)
    elif write_fails:
        outcome = ("write-error", count)
    else:
        outcome = ("added", count + 1)
    if fault == "accept invalid account" and outcome[0] == "invalid":
        return ("added", count + 1)
    if fault == "accept duplicate account" and outcome[0] == "duplicate":
        return ("added", count + 1)
    if fault == "exceed account cap" and outcome[0] == "full":
        return ("added", count + 1)
    if fault == "lose add rollback" and outcome[0] == "write-error":
        return ("write-error", count + 1)
    if fault == "drop successful add" and outcome[0] == "added":
        return ("added", count)
    return outcome


register(ACCOUNTS, "accounts-add-atomicity", (
    "async add(entry: AccountEntry): Promise<AccountAddResult> {",
    'if (!normalized) return "invalid";',
    'if (this.items.some((i) => i.id === normalized.id)) return "duplicate";',
    'if (this.items.length >= this.maxAccounts) return "full";',
    "this.items.push(normalized);",
    "await writeJsonSecure(this.file, this.items);",
    "this.items = previous;",
), (
    (name, state, account_add_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("first", (True, False, 0, 64, False), "drop successful add"),
        ("at-cap-minus-one", (True, False, 63, 64, False), "drop successful add"),
        ("at-cap", (True, False, 64, 64, False), "exceed account cap"),
        ("duplicate", (True, True, 2, 64, False), "accept duplicate account"),
        ("invalid", (False, False, 2, 64, False), "accept invalid account"),
        ("write-failure", (True, False, 2, 64, True), "lose add rollback"),
        ("write-failure-empty", (True, False, 0, 64, True), "lose add rollback"),
    )
), account_add_step, gap=900)


def account_load_step(state, event, fault):
    missing, malformed, non_array, invalid_row, duplicates, count, maximum, extra = state
    if missing:
        outcome = ("empty", 0, False)
    elif malformed or non_array or invalid_row or duplicates:
        outcome = ("refuse-load", 0, False)
    else:
        kept = min(count, maximum)
        rewrite = count > maximum or extra
        outcome = ("loaded", kept, rewrite)
    if fault == "load corrupt account store" and outcome[0] == "refuse-load":
        return ("loaded", 1, False)
    if fault == "keep extra account metadata" and outcome[0] == "loaded" and extra:
        return ("loaded", outcome[1], False)
    if fault == "drop loaded accounts" and outcome[0] == "loaded":
        return ("loaded", 0, outcome[2])
    if fault == "invent missing account" and outcome[0] == "empty":
        return ("loaded", 1, False)
    return outcome


register(ACCOUNTS, "accounts-load-fail-closed", (
    'throw new Error("Accounts store is corrupt; refusing to load");',
    "if (!Array.isArray(raw))",
    "if (items.length !== raw.length)",
    "if (seen.has(item.id))",
    "const next = items.slice(-this.maxAccounts);",
    "if (items.length > this.maxAccounts) await writeJsonSecure(this.file, next);",
    "else if (scrub) await writeJsonSecure(this.file, next);",
), (
    (name, state, account_load_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("missing", (True, False, False, False, False, 0, 64, False), "invent missing account"),
        ("valid", (False, False, False, False, False, 2, 64, False), "drop loaded accounts"),
        ("malformed-json", (False, True, False, False, False, 1, 64, False), "load corrupt account store"),
        ("non-array", (False, False, True, False, False, 1, 64, False), "load corrupt account store"),
        ("invalid-row", (False, False, False, True, False, 1, 64, False), "load corrupt account store"),
        ("duplicate-id", (False, False, False, False, True, 2, 64, False), "load corrupt account store"),
        ("over-cap", (False, False, False, False, False, 65, 64, False), "drop loaded accounts"),
        ("extra-metadata", (False, False, False, False, False, 2, 64, True), "keep extra account metadata"),
    )
), account_load_step, gap=900)


def json_line_step(state, event, fault):
    kind = state
    valid = kind in ("object", "nested-object", "array-object-inside")
    if fault == "accept non object json line" and not valid:
        return True
    if fault == "reject object json line" and valid:
        return False
    return valid


register(JSONL, "jsonl-single-line-shape", (
    "function isValidJsonLine(line: string): boolean {",
    "const value = JSON.parse(line);",
    "return value !== null && typeof value === \"object\" && !Array.isArray(value);",
), (
    (kind, kind, json_line_step(kind, "evaluate", None), "reject object json line" if json_line_step(kind, "evaluate", None) else "accept non object json line")
    for kind in ("object", "nested-object", "array-object-inside", "array", "null", "string", "number", "boolean", "malformed")
), json_line_step, gap=600)


def fit_tail(lines, max_lines, max_bytes):
    kept = []
    total = 0
    for line in reversed(lines):
        if len(kept) >= max_lines:
            break
        size = len(line.encode()) + 1
        if total + size > max_bytes:
            break
        kept.insert(0, line)
        total += size
    return tuple(kept), total


def fit_tail_step(state, event, fault):
    lines, max_lines, max_bytes = state
    kept, total = fit_tail(lines, max_lines, max_bytes)
    if fault == "keep overlarge jsonl tail":
        return tuple(lines), sum(len(line.encode()) + 1 for line in lines)
    if fault == "drop newest jsonl line" and kept:
        return kept[:-1], total - (len(kept[-1].encode()) + 1)
    return kept, total


fit_rows = []
for lines, max_lines, max_bytes in (
    (("a", "bb", "ccc"), 3, 100),
    (("a", "bb", "ccc"), 2, 100),
    (("a", "bb", "ccc"), 3, 6),
    (("abcdef", "xy"), 3, 4),
    (("中文", "x"), 2, 8),
    (("a", "b", "c", "d"), 2, 100),
):
    fit_rows.append((f"{len(fit_rows)}-{max_lines}-{max_bytes}", (lines, max_lines, max_bytes), fit_tail_step((lines, max_lines, max_bytes), "evaluate", None), "keep overlarge jsonl tail" if len(fit_tail(lines, max_lines, max_bytes)[0]) < len(lines) else "drop newest jsonl line"))
register(JSONL, "jsonl-tail-half-rewrite", (
    "function fitTail(lines: string[], maxLines: number, maxBytes: number): string[] {",
    "for (let i = lines.length - 1; i >= 0 && kept.length < maxLines; i -= 1) {",
    "if (bytes + lineBytes > maxBytes) break;",
    "kept.unshift(lines[i]);",
    "const targetLines = Math.max(1, Math.floor(maxLines / 2));",
    "const targetBytes = Math.max(1, Math.floor(maxBytes / 2));",
), fit_rows, fit_tail_step, gap=4200)


def jsonl_append_step(state, event, fault):
    lines, bytes_used, record_bytes, max_lines, max_bytes, unsafe_file, dirty = state
    if unsafe_file:
        outcome = ("unsafe", lines, bytes_used)
    elif lines < max_lines and bytes_used + record_bytes <= max_bytes:
        outcome = ("append", lines + 1, bytes_used + record_bytes)
    else:
        target_lines = max(1, max_lines // 2)
        target_bytes = max(1, max_bytes // 2)
        outcome = ("rewrite", min(target_lines, lines + 1), min(target_bytes, bytes_used + record_bytes))
    if fault == "append to unsafe jsonl file" and outcome[0] == "unsafe":
        return ("append", lines + 1, bytes_used + record_bytes)
    if fault == "append beyond jsonl bounds" and outcome[0] == "rewrite":
        return ("append", lines + 1, bytes_used + record_bytes)
    if fault == "rewrite within jsonl bounds" and outcome[0] == "append":
        return ("rewrite", lines, bytes_used)
    return outcome


register(JSONL, "jsonl-append-or-rewrite-boundary", (
    "if (disk && (!disk.isFile() || disk.nlink !== 1)) throw new Error(\"unsafe_bounded_jsonl_file\");",
    "if (state.lines < maxLines && state.bytes + recordBytes <= maxBytes) {",
    "await appendStateFileNoFollow(key, record);",
    "const targetLines = Math.max(1, Math.floor(maxLines / 2));",
    "await writeTextSecure(key, rewritten);",
), (
    (name, state, jsonl_append_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("append-empty", (0, 0, 10, 4, 100, False, False), "rewrite within jsonl bounds"),
        ("append-boundary", (3, 89, 11, 4, 100, False, False), "rewrite within jsonl bounds"),
        ("line-cap", (4, 10, 1, 4, 100, False, False), "append beyond jsonl bounds"),
        ("byte-cap", (1, 100, 1, 4, 100, False, False), "append beyond jsonl bounds"),
        ("unsafe-hardlink", (1, 10, 1, 4, 100, True, False), "append to unsafe jsonl file"),
        ("dirty-scan-append", (1, 10, 1, 4, 100, False, True), "rewrite within jsonl bounds"),
    )
), jsonl_append_step, gap=3600)


def secure_exclusive_step(state, event, fault):
    error_code = state
    if fault == "expose raw exclusive write error":
        return ("raw", error_code)
    if error_code == "EEXIST":
        return ("command_failed", "EEXIST")
    return ("throws-plain-command-failed",)


register(SECURE, "secure-exclusive-error-normalization", (
    "function normalizedExclusiveWriteError(error: unknown): Error {",
    'const failure = new Error("command_failed") as Error & { code?: string };',
    'if (error && typeof error === "object" && Reflect.get(error, "code") === "EEXIST") failure.code = "EEXIST";',
    'if (!failure.code) throw new Error("command_failed");',
), (
    (str(code), code, secure_exclusive_step(code, "evaluate", None), "expose raw exclusive write error")
    for code in ("EEXIST", "EPERM", None)
), secure_exclusive_step, gap=600)


def link_cleanup_step(state, event, fault):
    failures, same_inode = state
    cleanup_fails = failures >= 3
    if cleanup_fails:
        rollback = same_inode
        outcome = ("command_failed", rollback, "tmp-remains")
    else:
        outcome = ("published", False, "tmp-removed")
    if fault == "skip temporary copy cleanup" and outcome[0] == "published":
        return ("published", False, "tmp-remains")
    if fault == "rollback replaced target" and outcome[0] == "command_failed":
        return ("command_failed", True, "tmp-remains")
    if fault == "lose exclusive publish failure" and outcome[0] == "command_failed":
        return ("published", outcome[1], outcome[2])
    return outcome


register(SECURE, "secure-link-publish-cleanup", (
    "for (let attempt = 0; attempt < 3; attempt += 1) {",
    "await rm(tmp, { force: true });",
    "const published = await lstat(file).catch(() => null);",
    "if (published && published.dev === tmpStat.dev && published.ino === tmpStat.ino) {",
    'throw new Error("command_failed");',
), (
    (name, state, link_cleanup_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("first-cleanup", (0, True), "skip temporary copy cleanup"),
        ("retry-cleanup", (2, True), "skip temporary copy cleanup"),
        ("cleanup-fails-same-inode", (3, True), "lose exclusive publish failure"),
        ("cleanup-fails-replaced", (3, False), "rollback replaced target"),
    )
), link_cleanup_step, gap=800)


def stale_temp_step(state, event, fault):
    prefix, suffix, file_kind, age_ms = state
    removable = prefix and suffix and file_kind in ("file", "symlink") and age_ms >= 24 * 60 * 60 * 1000
    if fault == "delete fresh temporary file" and not removable and file_kind in ("file", "symlink") and prefix and suffix:
        return "removed"
    if fault == "delete directory temporary" and file_kind == "directory":
        return "removed"
    if fault == "ignore temp name pattern" and (not prefix or not suffix) and file_kind in ("file", "symlink"):
        return "removed"
    if fault == "keep stale temporary file" and removable:
        return "kept"
    return "removed" if removable else "kept"


register(SECURE, "secure-stale-temp-cleanup", (
    'if (!name.startsWith(prefix) || !name.endsWith(".tmp")) return;',
    "if (!info || (!info.isFile() && !info.isSymbolicLink())) return;",
    "if (now - info.mtimeMs >= STALE_WRITE_TMP_MS) await rm(full, { force: true }).catch(() => {});",
), (
    (name, state, stale_temp_step(state, "evaluate", None),
     "keep stale temporary file" if stale_temp_step(state, "evaluate", None) == "removed" else "delete directory temporary" if state[2] == "directory" else "ignore temp name pattern" if not state[0] or not state[1] else "delete fresh temporary file")
    for name, state in (
        ("stale-file", (True, True, "file", 24 * 60 * 60 * 1000)),
        ("older-file", (True, True, "file", 25 * 60 * 60 * 1000)),
        ("fresh-file", (True, True, "file", 60 * 1000)),
        ("boundary-minus-one", (True, True, "file", 24 * 60 * 60 * 1000 - 1)),
        ("stale-symlink", (True, True, "symlink", 25 * 60 * 60 * 1000)),
        ("directory", (True, True, "directory", 25 * 60 * 60 * 1000)),
        ("wrong-prefix", (False, True, "file", 25 * 60 * 60 * 1000)),
        ("wrong-suffix", (True, False, "file", 25 * 60 * 60 * 1000)),
    )
), stale_temp_step, gap=700)


def read_state_step(state, event, fault):
    open_error, is_file, size, max_bytes, private_mode, require_private, growth, shrink, utf8, partial_tail = state
    if open_error == "ENOENT":
        outcome = "missing"
    elif open_error == "ELOOP":
        outcome = "symlink-error"
    elif not is_file:
        outcome = "not-file"
    elif size > max_bytes:
        outcome = "too-large"
    elif require_private and private_mode:
        outcome = "permissions"
    elif growth or shrink:
        outcome = "too-large"
    elif not utf8:
        outcome = "partial-recovered" if partial_tail else "invalid-utf8"
    else:
        outcome = "content"
    mutations = {
        "follow state symlink": ("symlink-error", "content"),
        "read non regular state file": ("not-file", "content"),
        "read oversized state file": ("too-large", "content"),
        "ignore private state permissions": ("permissions", "content"),
        "ignore state file growth": ("too-large", "content"),
        "accept invalid utf8": ("invalid-utf8", "content"),
        "drop partial line recovery": ("partial-recovered", "invalid-utf8"),
        "invent missing state content": ("missing", "content"),
        "lose state content": ("content", "missing"),
    }
    wanted = mutations.get(fault)
    if wanted and outcome == wanted[0]:
        return wanted[1]
    return outcome


read_rows = []
base = (None, True, 10, 100, False, False, False, False, True, False)
for name, changes, fault in (
    ("valid", {}, "lose state content"),
    ("missing", {0: "ENOENT"}, "invent missing state content"),
    ("symlink", {0: "ELOOP"}, "follow state symlink"),
    ("directory", {1: False}, "read non regular state file"),
    ("oversized", {2: 101}, "read oversized state file"),
    ("private-open", {4: True, 5: True}, "ignore private state permissions"),
    ("growth", {6: True}, "ignore state file growth"),
    ("shrink", {7: True}, "ignore state file growth"),
    ("invalid-utf8", {8: False}, "accept invalid utf8"),
    ("partial-tail", {8: False, 9: True}, "drop partial line recovery"),
):
    values = list(base)
    for index, value in changes.items():
        values[index] = value
    state = tuple(values)
    read_rows.append((name, state, read_state_step(state, "evaluate", None), fault))
register(SECURE, "secure-state-read-race-bounds", (
    "handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);",
    'if (code === "ENOENT") return null;',
    "if (!st.isFile())",
    "if (st.size > maxBytes)",
    "if (options.requirePrivate && (st.mode & 0o077))",
    "const bytesRead = await readHandleFully(handle, bytes);",
    "if (bytesRead > maxBytes || bytesRead > st.size) {",
    "if (bytesRead < st.size)",
    "return decodeStateFileUtf8(bytes.subarray(0, bytesRead), label, options.recoverPartialLine);",
), read_rows, read_state_step, gap=1100)


def grant_expiry_step(state, event, fault):
    start = state
    ttl = 10 * 60 * 1000
    if not math.isfinite(start):
        outcome = "invalid_grant_clock"
    else:
        expiry = start + ttl
        outcome = "grant_expiry_overflow" if not math.isfinite(expiry) or abs(expiry) > 8.64e15 else int(expiry)
    if fault == "accept invalid grant clock" and outcome == "invalid_grant_clock":
        return int(ttl)
    if fault == "ignore grant expiry overflow" and outcome == "grant_expiry_overflow":
        return int(start + ttl)
    if fault == "extend grant ttl" and isinstance(outcome, int):
        return outcome + ttl
    return outcome


register(GRANT, "grant-expiry-clock-bound", (
    "export const GRANT_TTL_MS = 10 * 60 * 1000;",
    'if (!Number.isFinite(start)) throw new Error("invalid_grant_clock");',
    'throw new Error("grant_expiry_overflow");',
    "return new Date(expiry).toISOString();",
), (
    (name, value, grant_expiry_step(value, "evaluate", None), fault)
    for name, value, fault in (
        ("epoch", 0, "extend grant ttl"),
        ("typical", 1700000000000, "extend grant ttl"),
        ("nan", math.nan, "accept invalid grant clock"),
        ("infinity", math.inf, "accept invalid grant clock"),
        ("near-max", 8.64e15 - 599999, "ignore grant expiry overflow"),
        ("overflow", 8.64e15, "ignore grant expiry overflow"),
        ("negative-safe", -1000, "extend grant ttl"),
    )
), grant_expiry_step, gap=700)


def build_grant_step(state, event, fault):
    owner_valid, audience_valid, request_len, scope_len, control, empty_range, valid_range = state
    valid = owner_valid and audience_valid and 0 < request_len <= 64 and 0 < scope_len <= 64 and not control and (empty_range or valid_range)
    if not valid:
        outcome = "invalid_grant_input"
    else:
        outcome = ("grant", "lower-owner", "lower-audience", "normalized-scope", 1, "hash")
    if fault == "accept malformed grant input" and outcome == "invalid_grant_input":
        return ("grant", "lower-owner", "lower-audience", "normalized-scope", 1, "hash")
    if fault == "allow multiple grant uses" and outcome != "invalid_grant_input":
        return ("grant", "lower-owner", "lower-audience", "normalized-scope", 2, "hash")
    if fault == "preserve mixed case grant owner" and outcome != "invalid_grant_input":
        return ("grant", "mixed-owner", "lower-audience", "normalized-scope", 1, "hash")
    return outcome


grant_input_rows = []
for index, state in enumerate((
    (True, True, 10, 10, False, True, False),
    (False, True, 10, 10, False, True, False),
    (True, False, 10, 10, False, True, False),
    (True, True, 0, 10, False, True, False),
    (True, True, 65, 10, False, True, False),
    (True, True, 10, 0, False, True, False),
    (True, True, 10, 65, False, True, False),
    (True, True, 10, 10, True, True, False),
    (True, True, 10, 10, False, False, False),
    (True, True, 10, 10, False, False, True),
)):
    grant_input_rows.append((f"input-{index}", state, build_grant_step(state, "evaluate", None), "accept malformed grant input" if build_grant_step(state, "evaluate", None) == "invalid_grant_input" else "allow multiple grant uses" if index % 2 == 0 else "preserve mixed case grant owner"))
register(GRANT, "grant-builder-shape-normalization", (
    "const owner = typeof input.owner === \"string\" ? input.owner.toLowerCase() : \"\";",
    "const audience = typeof input.audience === \"string\" ? input.audience.toLowerCase() : \"\";",
    "const scope = typeof input.scope === \"string\" ? normalizeScope(input.scope) : \"\";",
    'throw new Error("invalid_grant_input");',
    "payload_hash: hashPayload(input.payload),",
    "max_uses: 1,",
), grant_input_rows, build_grant_step, gap=900)


def verify_grant_step(state, event, fault):
    malformed, wrong_owner, wrong_audience, expired, payload_mismatch, bad_signature = state
    for key, failed, reason in (
        ("malformed", malformed, "malformed"),
        ("wrong_owner", wrong_owner, "wrong_owner"),
        ("wrong_audience", wrong_audience, "wrong_audience"),
        ("expired", expired, "expired"),
        ("payload_mismatch", payload_mismatch, "payload_mismatch"),
        ("bad_signature", bad_signature, "bad_signature"),
    ):
        if failed:
            outcome = reason
            break
    else:
        outcome = "ok"
    if fault == outcome:
        values = {
            "malformed": False, "wrong_owner": wrong_owner, "wrong_audience": wrong_audience,
            "expired": expired, "payload_mismatch": payload_mismatch, "bad_signature": bad_signature,
        }
        if fault == "wrong_owner": values["wrong_owner"] = False
        elif fault == "wrong_audience": values["wrong_audience"] = False
        elif fault == "expired": values["expired"] = False
        elif fault == "payload_mismatch": values["payload_mismatch"] = False
        elif fault == "bad_signature": values["bad_signature"] = False
        return verify_grant_step((values["malformed"], values["wrong_owner"], values["wrong_audience"], values["expired"], values["payload_mismatch"], values["bad_signature"]), event, None)
    if fault == "reject valid grant" and outcome == "ok":
        return "bad_signature"
    return outcome


verify_rows = []
for index, state in enumerate(product((False, True), repeat=6)):
    if index not in (0, 1, 2, 4, 8, 16, 32, 3, 6, 12, 24, 48, 63):
        continue
    expected = verify_grant_step(state, "evaluate", None)
    verify_rows.append((f"verify-{index}", state, expected, expected if expected != "ok" else "reject valid grant"))
register(GRANT, "grant-verify-failure-order", (
    'if (!isGrant(input.grant)) return { ok: false, reason: "malformed" };',
    'if (grant.owner !== input.expectedOwner.toLowerCase()) return { ok: false, reason: "wrong_owner" };',
    'return { ok: false, reason: "wrong_audience" };',
    'if (!Number.isFinite(nowMs) || Date.parse(grant.expires_at) <= nowMs) return { ok: false, reason: "expired" };',
    'return { ok: false, reason: "payload_mismatch" };',
    'return valid ? { ok: true } : { ok: false, reason: "bad_signature" };',
), verify_rows, verify_grant_step, gap=1000)


def pointer_build_step(state, event, fault):
    kind, message_id, glyph, seq, recipient, request_id = state
    glyphs = {"👍", "👀", "❤️"}
    if kind not in ("reaction", "room_pin", "room_unpin"):
        outcome = "pointer_beacon_bad_kind"
    elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", message_id or ""):
        outcome = "pointer_beacon_bad_message_id"
    elif not isinstance(seq, int) or not 1 <= seq <= 2 ** 31 - 1:
        outcome = "pointer_beacon_bad_conv_seq"
    elif kind == "reaction" and glyph not in glyphs:
        outcome = "pointer_beacon_bad_glyph"
    elif kind != "reaction" and glyph is not None:
        outcome = "pointer_beacon_glyph_only_for_reaction"
    elif recipient != "*" and not re.fullmatch(r"0x[0-9a-fA-F]{40}", recipient or ""):
        outcome = "pointer_beacon_bad_recipient"
    elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", request_id or ""):
        outcome = "pointer_beacon_bad_request_id"
    else:
        outcome = ("envelope", recipient.lower(), message_id, glyph if kind == "reaction" else None, seq, kind)
    if fault == "accept malformed pointer beacon" and isinstance(outcome, str):
        return ("envelope", recipient.lower() if isinstance(recipient, str) else "*", message_id, glyph, seq, kind)
    if fault == "drop pointer beacon envelope" and not isinstance(outcome, str):
        return "dropped"
    return outcome


pointer_inputs = (
    ("reaction", "m1", "👍", 1, "*", "r1"),
    ("reaction", "m1", "😂", 1, "*", "r1"),
    ("room_pin", "m1", None, 1, "*", "r1"),
    ("room_pin", "m1", "👍", 1, "*", "r1"),
    ("room_unpin", "m1", None, 1, "0x" + "a" * 40, "r1"),
    ("other", "m1", None, 1, "*", "r1"),
    ("reaction", "", "👍", 1, "*", "r1"),
    ("reaction", ".m1", "👍", 1, "*", "r1"),
    ("reaction", "m" * 129, "👍", 1, "*", "r1"),
    ("reaction", "m1", "👍", 0, "*", "r1"),
    ("reaction", "m1", "👍", 2 ** 31, "*", "r1"),
    ("reaction", "m1", "👍", 2 ** 31 - 1, "*", "r1"),
    ("reaction", "m1", "👍", 1, "room", "r1"),
    ("reaction", "m1", "👍", 1, "*", ""),
)
register(POINTER, "pointer-beacon-envelope-validation", (
    'if (!isPointerBeaconKind(input.kind)) throw new Error("pointer_beacon_bad_kind");',
    'if (!MESSAGE_ID_RE.test(input.messageId)) throw new Error("pointer_beacon_bad_message_id");',
    'throw new Error("pointer_beacon_bad_conv_seq");',
    'if (!isPointerGlyph(input.glyph)) throw new Error("pointer_beacon_bad_glyph");',
    'throw new Error("pointer_beacon_glyph_only_for_reaction");',
    'throw new Error("pointer_beacon_bad_recipient");',
    'throw new Error("pointer_beacon_bad_request_id");',
), (
    (f"input-{index}", state, pointer_build_step(state, "evaluate", None), "accept malformed pointer beacon" if isinstance(pointer_build_step(state, "evaluate", None), str) else "drop pointer beacon envelope")
    for index, state in enumerate(pointer_inputs)
), pointer_build_step, gap=1300)


def reduce_pointer_events(events, fault):
    seq_table = {}
    reactions = {}
    pinned = None
    outcomes = []
    members = {"0x" + "a" * 40, "0x" + "b" * 40}
    for sender, kind, message, glyph, seq in events:
        sender = sender.lower()
        if sender not in members:
            outcomes.append("not_member")
            continue
        sig = f"{kind}|{message}|{glyph or ''}"
        previous = seq_table.get(sender)
        if previous:
            if seq == previous[0]:
                outcome = "duplicate" if sig == previous[1] else "conflict"
                if fault == "apply duplicate pointer beacon" and outcome == "duplicate":
                    outcome = "applied"
                if fault == "apply conflicting pointer beacon" and outcome == "conflict":
                    outcome = "applied"
                outcomes.append(outcome)
                continue
            if seq < previous[0]:
                if fault == "apply stale pointer beacon":
                    pass
                else:
                    outcomes.append("stale")
                    continue
        seq_table[sender] = (seq, sig)
        if kind == "reaction":
            current = reactions.setdefault(message, {})
            if current.get(sender) == glyph:
                current.pop(sender)
            else:
                current[sender] = glyph
            if fault == "keep toggled reaction":
                current[sender] = glyph
            if fault == "drop reaction effect":
                current.pop(sender, None)
            if fault == "keep replaced reaction" and len(events) > 1:
                current[sender] = events[0][3]
            if not current:
                reactions.pop(message, None)
        elif kind == "room_pin":
            pinned = message
        elif kind == "room_unpin":
            if fault != "drop room unpin" and (pinned == message or fault == "unpin mismatched message"):
                pinned = None
        outcomes.append("applied")
    return tuple(outcomes), tuple(sorted((message, sender, glyph) for message, values in reactions.items() for sender, glyph in values.items())), pinned


def pointer_reduce_step(state, event, fault):
    return reduce_pointer_events(state, fault)


A = "0x" + "a" * 40
B = "0x" + "b" * 40
pointer_sequences = (
    ("reaction-add", ((A, "reaction", "m1", "👍", 1),), "drop reaction effect"),
    ("reaction-toggle-off", ((A, "reaction", "m1", "👍", 1), (A, "reaction", "m1", "👍", 2)), "keep toggled reaction"),
    ("reaction-replace", ((A, "reaction", "m1", "👍", 1), (A, "reaction", "m1", "❤️", 2)), "keep replaced reaction"),
    ("duplicate", ((A, "reaction", "m1", "👍", 1), (A, "reaction", "m1", "👍", 1)), "apply duplicate pointer beacon"),
    ("conflict", ((A, "reaction", "m1", "👍", 1), (A, "reaction", "m1", "❤️", 1)), "apply conflicting pointer beacon"),
    ("stale", ((A, "reaction", "m1", "👍", 2), (A, "reaction", "m1", "❤️", 1)), "apply stale pointer beacon"),
    ("pin-unpin", ((A, "room_pin", "m1", None, 1), (A, "room_unpin", "m1", None, 2)), "drop room unpin"),
    ("unpin-mismatch", ((A, "room_pin", "m1", None, 1), (A, "room_unpin", "m2", None, 2)), "unpin mismatched message"),
    ("two-members", ((A, "reaction", "m1", "👍", 1), (B, "reaction", "m1", "❤️", 1)), "drop reaction effect"),
)
register(POINTER, "pointer-reducer-seq-replay-pin", (
    'if (beacon.conv_seq === prev.conv_seq) {',
    'return sig === prev.signature ? "duplicate" : "conflict";',
    'if (beacon.conv_seq < prev.conv_seq) return "stale";',
    'if (bySender.get(sender) === beacon.glyph) {',
    'bySender.delete(sender);',
    'this.pinned = beacon.message_id;',
    'if (this.pinned === beacon.message_id) this.pinned = null;',
), (
    (name, events, pointer_reduce_step(events, "evaluate", None), fault)
    for name, events, fault in pointer_sequences
), pointer_reduce_step, gap=1400)


def checkpoint_step(state, event, fault):
    room_len, stream_len, head_seq, hash_valid, entry_count, clock_valid = state
    valid = 0 < room_len <= 36 and 0 < stream_len <= 64 and isinstance(head_seq, int) and 0 <= head_seq <= 2147483647 and hash_valid and isinstance(entry_count, int) and 0 <= entry_count <= 2147483647 and clock_valid
    outcome = ("checkpoint", head_seq, entry_count) if valid else "invalid_checkpoint_payload"
    if fault == "accept invalid checkpoint" and outcome == "invalid_checkpoint_payload":
        return ("checkpoint", head_seq, entry_count)
    if fault == "drop checkpoint signature input" and outcome != "invalid_checkpoint_payload":
        return "unsigned"
    return outcome


register(ACTIVITY, "activity-checkpoint-input-bounds", (
    "checkpointTextValid(input.room_id, 36)",
    "checkpointTextValid(input.stream_id, 64)",
    "checkpointIntegerValid(input.head_seq)",
    "/^[0-9a-f]{64}$/.test(input.head_hash)",
    "checkpointIntegerValid(input.entry_count)",
    'if (!checkpointPayloadInputValid(input)) throw new Error("invalid_checkpoint_payload");',
), (
    (name, state, checkpoint_step(state, "evaluate", None), "accept invalid checkpoint" if checkpoint_step(state, "evaluate", None) == "invalid_checkpoint_payload" else "drop checkpoint signature input")
    for name, state in (
        ("valid", (10, 10, 1, True, 1, True)),
        ("room-too-long", (37, 10, 1, True, 1, True)),
        ("stream-too-long", (10, 65, 1, True, 1, True)),
        ("negative-seq", (10, 10, -1, True, 1, True)),
        ("postgres-overflow-seq", (10, 10, 2147483648, True, 1, True)),
        ("bad-hash", (10, 10, 1, False, 1, True)),
        ("negative-count", (10, 10, 1, True, -1, True)),
        ("bad-clock", (10, 10, 1, True, 1, False)),
    )
), checkpoint_step, gap=900)


FORBIDDEN_ACTIVITY_KEYS = {
    "payload", "payload_hash", "content", "params", "params_hash", "digest", "body", "to", "from", "cc", "bcc", "subject", "text", "html", "recipients", "raw", "message",
}


def activity_event_step(state, event, fault):
    keys, actor_kind, room_len, actor_len, kind_len, status_len, subject_len, clock_valid = state
    forbidden = next((key for key in keys if key in FORBIDDEN_ACTIVITY_KEYS), None)
    if forbidden:
        outcome = ("forbidden", forbidden)
    elif actor_kind not in ("human", "agent", "helper", "system"):
        outcome = ("invalid", "actor_kind")
    elif not clock_valid:
        outcome = ("invalid", "created_at")
    else:
        for name, length, limit in (("room_id", room_len, 64), ("actor_id", actor_len, 128), ("kind", kind_len, 48), ("status", status_len, 32), ("subject_id", subject_len, 64)):
            if length is not None and (length == 0 or length > limit):
                outcome = ("invalid", name)
                break
        else:
            final_too_long = room_len > 36 or status_len > 24
            outcome = "hub-bounds-error" if final_too_long else ("event", room_len, status_len)
    if fault == "allow forbidden activity key" and outcome[0] == "forbidden":
        return ("event", 10, 10)
    if fault == "accept invalid activity actor" and outcome == ("invalid", "actor_kind"):
        return ("event", room_len, status_len)
    if fault == "skip final hub activity bounds" and outcome == "hub-bounds-error":
        return ("event", room_len, status_len)
    if fault == "accept invalid activity field" and outcome[0] == "invalid":
        return ("event", room_len, status_len)
    if fault == "drop safe activity event" and outcome[0] == "event":
        return "dropped"
    return outcome


activity_rows = []
base_keys = ("room_id", "actor_kind")
for index, spec in enumerate((
    (base_keys, "human", 10, 10, 10, 10, None, True),
    (base_keys + ("payload",), "human", 10, 10, 10, 10, None, True),
    (base_keys + ("params_hash",), "human", 10, 10, 10, 10, None, True),
    (base_keys + ("body",), "human", 10, 10, 10, 10, None, True),
    (base_keys, "owner", 10, 10, 10, 10, None, True),
    (base_keys, "human", 37, 10, 10, 10, None, True),
    (base_keys, "human", 64, 10, 10, 10, None, True),
    (base_keys, "human", 10, 10, 10, 25, None, True),
    (base_keys, "human", 10, 10, 10, 32, None, True),
    (base_keys, "human", 10, 10, 49, 10, None, True),
    (base_keys, "human", 10, 129, 10, 10, None, True),
    (base_keys, "human", 10, 10, 10, 10, 65, True),
    (base_keys, "human", 10, 10, 10, 10, None, False),
)):
    expected = activity_event_step(spec, "evaluate", None)
    fault = "allow forbidden activity key" if expected[0] == "forbidden" else "accept invalid activity actor" if expected == ("invalid", "actor_kind") else "skip final hub activity bounds" if expected == "hub-bounds-error" else "drop safe activity event" if expected[0] == "event" else "accept invalid activity field"
    activity_rows.append((f"event-{index}", spec, expected, fault))
register(ACTIVITY, "activity-safe-event-redaction-bounds", (
    "if (FORBIDDEN_ACTIVITY_KEYS.has(key)) {",
    'throw new Error(`activity event field "${key}" is forbidden by Hub metadata redlines`);',
    "if (!ACTOR_KINDS.has(input.actor_kind)) {",
    'throw new Error("activity event created_at is invalid");',
    "room_id: clampString(input.room_id, 64, \"room_id\"),",
    "status: clampString(input.status, 32, \"status\"),",
    "assertHubSafeActivityBounds(event);",
    'throw new Error("activity event exceeds Hub metadata bounds");',
), activity_rows, activity_event_step, gap=1300)


def activity_query_step(state, event, fault):
    actor_valid, array_len, kind_valid, status_valid, limit, since, until, matches = state
    if since is not None and until is not None and since > until:
        outcome = "invalid_time_range"
    elif not actor_valid:
        outcome = "invalid_actor"
    elif array_len > 32 or not kind_valid or not status_valid:
        outcome = "invalid_activity_filter"
    elif limit is not None and (not isinstance(limit, int) or limit < 0 or limit > 5000):
        outcome = "invalid_limit"
    else:
        kept = tuple(matches) if limit is None or len(matches) <= limit else tuple(matches[-limit:]) if limit else ()
        outcome = tuple(kept)
    if fault == "accept inverted activity time range" and outcome == "invalid_time_range":
        return tuple(matches)
    if fault == "accept invalid activity filter" and outcome in ("invalid_actor", "invalid_activity_filter", "invalid_limit"):
        return tuple(matches)
    if fault == "slice oldest activity instead of newest" and isinstance(outcome, tuple) and limit is not None and len(matches) > limit:
        return tuple(matches[:limit])
    if fault == "drop activity query results" and isinstance(outcome, tuple):
        return ()
    if fault == "ignore zero activity limit" and outcome == () and limit == 0:
        return tuple(matches)
    return outcome


query_rows = []
matches4 = ("e1", "e2", "e3", "e4")
for index, state in enumerate((
    (True, 1, True, True, None, None, None, matches4),
    (False, 1, True, True, None, None, None, matches4),
    (True, 33, True, True, None, None, None, matches4),
    (True, 32, True, True, None, None, None, matches4),
    (True, 1, False, True, None, None, None, matches4),
    (True, 1, True, False, None, None, None, matches4),
    (True, 1, True, True, -1, None, None, matches4),
    (True, 1, True, True, 5001, None, None, matches4),
    (True, 1, True, True, 5000, None, None, matches4),
    (True, 1, True, True, 2, None, None, matches4),
    (True, 1, True, True, 0, None, None, matches4),
    (True, 1, True, True, None, 20, 10, matches4),
    (True, 1, True, True, None, 10, 20, matches4),
)):
    expected = activity_query_step(state, "evaluate", None)
    fault = "accept inverted activity time range" if expected == "invalid_time_range" else "accept invalid activity filter" if isinstance(expected, str) else "slice oldest activity instead of newest" if state[4] == 2 else "ignore zero activity limit" if state[4] == 0 else "drop activity query results"
    query_rows.append((f"query-{index}", state, expected, fault))
register(ACTIVITY, "activity-local-query-filter-tail", (
    'if (sinceMs !== undefined && untilMs !== undefined && sinceMs > untilMs) throw new Error("invalid_time_range");',
    ') throw new Error("invalid_actor");',
    'throw new Error("invalid_activity_filter");',
    ') throw new Error("invalid_limit");',
    "const actor = filter?.actor?.toLowerCase();",
    "if (filter?.limit !== undefined && matched.length > filter.limit) {",
    "matched = matched.slice(matched.length - filter.limit);",
), query_rows, activity_query_step, gap=1300)


TRANSITIONS = {
    "pending": ("approved", "denied", "expired"),
    "approved": ("executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"),
    "executing": ("awaiting_receipt", "completed", "uncertain"),
    "awaiting_receipt": ("awaiting_receipt", "completed", "uncertain"),
    "completed": (),
    "denied": (),
    "expired": (),
    "uncertain": (),
}


def consent_transition_step(state, event, fault):
    start, target = state
    legal = target in TRANSITIONS[start]
    if fault == "allow illegal consent transition" and not legal:
        return ("transitioned", target)
    if fault == "block legal consent transition" and legal:
        return ("rejected", start)
    return ("transitioned", target) if legal else ("rejected", start)


transition_rows = []
for start, target in (
    ("pending", "approved"), ("pending", "denied"), ("pending", "expired"), ("pending", "executing"), ("pending", "completed"),
    ("approved", "executing"), ("approved", "awaiting_receipt"), ("approved", "completed"), ("approved", "pending"), ("approved", "denied"), ("approved", "expired"), ("approved", "uncertain"),
    ("executing", "awaiting_receipt"), ("executing", "completed"), ("executing", "uncertain"), ("executing", "approved"),
    ("awaiting_receipt", "awaiting_receipt"), ("awaiting_receipt", "completed"), ("awaiting_receipt", "uncertain"), ("awaiting_receipt", "executing"),
    ("completed", "pending"), ("denied", "pending"), ("expired", "approved"), ("uncertain", "executing"),
):
    expected = consent_transition_step((start, target), "evaluate", None)
    transition_rows.append((f"{start}-to-{target}", (start, target), expected, "block legal consent transition" if expected[0] == "transitioned" else "allow illegal consent transition"))
register(CONSENT, "consent-transition-closed-machine", (
    "const TRANSITIONS: Record<ConsentStatus, readonly ConsentStatus[]> = {",
    'pending: ["approved", "denied", "expired"],',
    'approved: ["executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"],',
    'executing: ["awaiting_receipt", "completed", "uncertain"],',
    'awaiting_receipt: ["awaiting_receipt", "completed", "uncertain"],',
    "completed: [],",
    'if (!found || !TRANSITIONS[found.status].includes(to)) return null;',
), transition_rows, consent_transition_step, gap=8200)


def consent_ttl_step(state, event, fault):
    kind, created, requested, finite_created = state
    if not finite_created:
        created = 0
    ttl = 24 * 60 * 60 * 1000 if kind == "action" else 10 * 60 * 1000
    latest = created + ttl
    chosen = min(requested, latest) if requested is not None else latest
    if fault == "use data ttl for action consent" and kind == "action":
        latest = created + 10 * 60 * 1000
        chosen = min(requested, latest) if requested is not None else latest
    if fault == "honor expiry beyond consent ttl":
        chosen = requested if requested is not None else chosen
    if fault == "reverse consent expiry clamp":
        chosen = max(requested, latest) if requested is not None else latest
    if fault == "omit consent expiry clamp":
        chosen = created
    return int(chosen)


BASE = 1_700_000_000_000
register(CONSENT, "consent-expiry-kind-ttl-clamp", (
    "const DATA_CONSENT_TTL_MS = 10 * 60 * 1000;",
    "const ACTION_CONSENT_TTL_MS = 24 * 60 * 60 * 1000;",
    "return kind === \"action\" ? ACTION_CONSENT_TTL_MS : DATA_CONSENT_TTL_MS;",
    "const latest = addMsClamped(createdMs, consentTtl(kind));",
    "const chosen = Number.isFinite(parsed) ? Math.min(parsed, latest) : latest;",
), (
    (name, state, consent_ttl_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("data-default", ("data", BASE, None, True), "omit consent expiry clamp"),
        ("action-default", ("action", BASE, None, True), "use data ttl for action consent"),
        ("data-earlier", ("data", BASE, BASE + 1000, True), "reverse consent expiry clamp"),
        ("data-later", ("data", BASE, BASE + 3600000, True), "honor expiry beyond consent ttl"),
        ("action-earlier", ("action", BASE, BASE + 1000, True), "reverse consent expiry clamp"),
        ("action-later", ("action", BASE, BASE + 48 * 3600000, True), "honor expiry beyond consent ttl"),
        ("bad-created", ("data", math.nan, None, False), "omit consent expiry clamp"),
    )
), consent_ttl_step, gap=800)


def consent_add_step(state, event, fault):
    valid, duplicate, pending_total, pending_requester, queue_len, terminal_available, write_fails = state
    if not valid:
        outcome = ("invalid", queue_len)
    elif duplicate:
        outcome = ("duplicate", queue_len)
    elif pending_total >= 200 or pending_requester >= 50:
        outcome = ("full", queue_len)
    elif queue_len >= 1000 and not terminal_available:
        outcome = ("full", queue_len)
    elif write_fails:
        outcome = ("write-error", queue_len)
    else:
        outcome = ("added", queue_len + 1 - (1 if queue_len >= 1000 else 0))
    if fault == "add invalid consent item" and outcome[0] == "invalid":
        return ("added", queue_len + 1)
    if fault == "add duplicate consent item" and outcome[0] == "duplicate":
        return ("added", queue_len + 1)
    if fault == "exceed pending consent caps" and outcome[0] == "full":
        return ("added", queue_len + 1)
    if fault == "lose consent add rollback" and outcome[0] == "write-error":
        return ("write-error", queue_len + 1)
    if fault == "drop consent add" and outcome[0] == "added":
        return ("added", max(0, outcome[1] - 1))
    return outcome


register(CONSENT, "consent-add-cap-atomicity", (
    'if (!validConsentShape(item)) throw new Error("invalid_consent_item");',
    'if (this.items.some((i) => i.request_id === item.request_id)) return "duplicate";',
    'if (this.pendingCount() >= MAX_PENDING_ITEMS) return "full";',
    'if (this.pendingCount(item.requester) >= MAX_PENDING_PER_REQUESTER) return "full";',
    'if (!this.makeRoom()) return "full";',
    "this.items.push(candidate);",
    "this.items = previous;",
), (
    (name, state, consent_add_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("valid-empty", (True, False, 0, 0, 0, False, False), "drop consent add"),
        ("invalid", (False, False, 0, 0, 0, False, False), "add invalid consent item"),
        ("duplicate", (True, True, 0, 0, 1, False, False), "add duplicate consent item"),
        ("pending-total-cap", (True, False, 200, 0, 200, True, False), "exceed pending consent caps"),
        ("pending-requester-cap", (True, False, 100, 50, 100, True, False), "exceed pending consent caps"),
        ("queue-cap-no-terminal", (True, False, 100, 10, 1000, False, False), "exceed pending consent caps"),
        ("queue-cap-terminal-evict", (True, False, 100, 10, 1000, True, False), "drop consent add"),
        ("write-failure", (True, False, 0, 0, 2, False, True), "lose consent add rollback"),
    )
), consent_add_step, gap=1100)


def consent_recovery_step(state, event, fault):
    statuses = state
    changed = tuple(index for index, status in enumerate(statuses) if status == "executing")
    recovered = tuple("uncertain" if status == "executing" else status for status in statuses)
    if fault == "replay executing consent after restart" and changed:
        recovered = tuple("executing" if status == "executing" else status for status in statuses)
        return (), recovered
    if fault == "mark awaiting receipt uncertain" and "awaiting_receipt" in statuses:
        recovered = tuple("uncertain" if status == "awaiting_receipt" else status for status in recovered)
    if fault == "mark pending uncertain" and "pending" in statuses:
        recovered = tuple("uncertain" if status == "pending" else status for status in recovered)
    return changed, recovered


register(CONSENT, "consent-restart-recovery-no-replay", (
    "async recoverAfterLoad(): Promise<PendingConsent[]> {",
    'if (item.status === "executing") {',
    'item.status = "uncertain";',
    "changed.push(copy(item));",
    "if (changed.length === 0) return changed;",
), (
    (name, state, consent_recovery_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("one-executing", ("pending", "executing", "completed"), "replay executing consent after restart"),
        ("awaiting-preserved", ("executing", "awaiting_receipt"), "mark awaiting receipt uncertain"),
        ("no-executing", ("pending", "approved", "uncertain"), "mark pending uncertain"),
        ("multiple", ("executing", "denied", "executing"), "replay executing consent after restart"),
    )
), consent_recovery_step, gap=700)


def consent_revoke_step(state, event, fault):
    rows, requester, conversation = state
    denied = []
    final = []
    for rid, row_requester, row_conversation, status in rows:
        cancellable = status in ("pending", "approved") and row_requester == requester and row_conversation == conversation
        if fault == "cancel executing consent on revoke":
            cancellable = status in ("pending", "approved", "executing", "awaiting_receipt") and row_requester == requester and row_conversation == conversation
        if fault == "leave approved consent revocable":
            cancellable = status == "pending" and row_requester == requester and row_conversation == conversation
        if fault == "cancel other requester consent":
            cancellable = status in ("pending", "approved") and row_conversation == conversation
        if fault == "cancel completed consent":
            cancellable = status in ("pending", "approved", "completed") and row_requester == requester and row_conversation == conversation
        if cancellable:
            denied.append(rid)
            final.append((rid, "denied"))
        else:
            final.append((rid, status))
    return tuple(denied), tuple(final)


register(CONSENT, "consent-revoke-only-unstarted", (
    "async denyAllPendingForRequester(requester: string, conversationId: string, now: Date): Promise<string[]> {",
    'if ((item.status === "pending" || item.status === "approved")',
    "&& item.requester === requester && item.conversation_id === conversationId) {",
    'item.status = "denied";',
), (
    (name, state, consent_revoke_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("pending-and-approved", (((("r1", "u", "c", "pending"), ("r2", "u", "c", "approved"), ("r3", "u", "c", "executing"))), "u", "c"), "cancel executing consent on revoke"),
        ("other-requester", (((("r1", "other", "c", "pending"), ("r2", "u", "c", "pending"))), "u", "c"), "cancel other requester consent"),
        ("other-conversation", (((("r1", "u", "other", "approved"), ("r2", "u", "c", "approved"))), "u", "c"), "leave approved consent revocable"),
        ("awaiting-preserved", (((("r1", "u", "c", "awaiting_receipt"), ("r2", "u", "c", "approved"))), "u", "c"), "cancel executing consent on revoke"),
        ("none", (((("r1", "u", "c", "completed"),)), "u", "c"), "cancel completed consent"),
    )
), consent_revoke_step, gap=900)


def exact_json_step(state, event, fault):
    kind = state
    valid = kind in ("null", "string", "boolean", "finite", "array", "object", "null-prototype")
    if fault == "accept inexact json param" and not valid:
        return True
    if fault == "reject exact json param" and valid:
        return False
    return valid


register(CONSENT, "consent-params-exact-json", (
    "function exactJsonValue(value: unknown, seen = new Set<object>()): boolean {",
    'if (typeof value === "number") return Number.isFinite(value);',
    "if (Object.keys(value).length !== value.length) return false;",
    "Object.prototype.hasOwnProperty.call(value, index)",
    "if (prototype !== Object.prototype && prototype !== null) return false;",
    "function validConsentParams(value: unknown): boolean {",
), (
    (kind, kind, exact_json_step(kind, "evaluate", None), "reject exact json param" if exact_json_step(kind, "evaluate", None) else "accept inexact json param")
    for kind in ("null", "string", "boolean", "finite", "infinity", "nan", "array", "sparse-array", "object", "class-instance", "null-prototype", "cycle")
), exact_json_step, gap=900)


def consent_load_step(state, event, fault):
    malformed, non_array, invalid_row, over_max, duplicate = state
    bad = malformed or non_array or invalid_row or over_max or duplicate
    outcome = "refuse-load" if bad else "loaded"
    if fault == "load corrupt consent queue" and outcome == "refuse-load":
        return "loaded"
    if fault == "reject valid consent queue" and outcome == "loaded":
        return "refuse-load"
    return outcome


register(CONSENT, "consent-load-fail-closed", (
    'throw new Error("Consent queue is corrupt; refusing to load");',
    "if (!Array.isArray(raw))",
    "if (items.length !== raw.length)",
    "if (items.length > MAX_QUEUE_ITEMS)",
    "if (new Set(items.map((item) => item.request_id)).size !== items.length)",
), (
    (name, state, consent_load_step(state, "evaluate", None), "load corrupt consent queue" if consent_load_step(state, "evaluate", None) == "refuse-load" else "reject valid consent queue")
    for name, state in (
        ("valid", (False, False, False, False, False)),
        ("malformed", (True, False, False, False, False)),
        ("non-array", (False, True, False, False, False)),
        ("invalid-row", (False, False, True, False, False)),
        ("over-max", (False, False, False, True, False)),
        ("duplicate-request-id", (False, False, False, False, True)),
    )
), consent_load_step, gap=900)


def consent_patch_step(state, event, fault):
    status, key_valid, count, outbox_bytes, control = state
    valid_patch = key_valid and 0 <= count <= 10 and outbox_bytes <= 64 * 1024 and not control
    if not valid_patch:
        outcome = "invalid_consent_patch"
    elif status != "uncertain":
        outcome = "null"
    else:
        outcome = ("patched", count, outbox_bytes)
    if fault == "accept invalid consent patch" and outcome == "invalid_consent_patch":
        return ("patched", count, outbox_bytes)
    if fault == "patch non uncertain consent" and outcome == "null":
        return ("patched", count, outbox_bytes)
    if fault == "drop uncertain consent patch" and isinstance(outcome, tuple):
        return "null"
    return outcome


register(CONSENT, "consent-uncertain-receipt-patch-only", (
    'if (!validConsentPatch(patch)) throw new Error("invalid_consent_patch");',
    'if (!found || found.status !== "uncertain") return null;',
    "for (const [key, value] of Object.entries(patch)) {",
    'if ((patch.resend_count ?? 0) > 0) found.receipt_retry_at = now.toISOString();',
), (
    (name, state, consent_patch_step(state, "evaluate", None), fault)
    for name, state, fault in (
        ("valid-uncertain", ("uncertain", True, 1, 10, False), "drop uncertain consent patch"),
        ("approved-not-patched", ("approved", True, 1, 10, False), "patch non uncertain consent"),
        ("bad-key", ("uncertain", False, 1, 10, False), "accept invalid consent patch"),
        ("negative-count", ("uncertain", True, -1, 10, False), "accept invalid consent patch"),
        ("too-many-resends", ("uncertain", True, 11, 10, False), "accept invalid consent patch"),
        ("outbox-too-large", ("uncertain", True, 1, 64 * 1024 + 1, False), "accept invalid consent patch"),
        ("control-outbox", ("uncertain", True, 1, 10, True), "accept invalid consent patch"),
    )
), consent_patch_step, gap=800)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
