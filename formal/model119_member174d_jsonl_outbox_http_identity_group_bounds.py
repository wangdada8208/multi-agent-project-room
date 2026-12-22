"""Wave 182A bounded XMTP-member JSONL, retry, HTTP, identity and group contracts.

Inputs are compact classifications of untrusted files, network frames, clocks,
and process state.  The models do not perform I/O and do not use credentials.
"""

from collections import defaultdict
import math
import re

from model67util import SourceCase, TransitionCase

MODEL = "wave182a-member174d-jsonl-outbox-http-identity-group"
BOUNDED_JSONL = "workers/xmtp-member/src/boundedJsonl.ts"
OUTBOX_RETRY = "workers/xmtp-member/src/outboxRetry.ts"
HUB_HTTP = "workers/xmtp-member/src/hubHttp.ts"
OWNER_NOTES = "workers/xmtp-member/src/ownerNotesHttp.ts"
IDENTITY_CACHE = "workers/xmtp-member/src/identityCache.ts"
GROUP_PLAN = "workers/xmtp-member/src/groupPlan.ts"
GROUP_UPDATES = "workers/xmtp-member/src/groupUpdates.ts"
CANONICAL = "workers/xmtp-member/src/canonical.ts"
DIAGNOSTICS = "workers/xmtp-member/src/diagnostics.ts"
BOT_BRIDGE = "workers/xmtp-member/src/bot-bridge.ts"


def cases(path, family, fragments, step, rows, *, gap=550):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def samples(action, rows):
    for name, initial, expected, fault in rows:
        yield name, initial, (action,), expected, fault


def jsonl_line_shape(state, action, fault):
    shape = state
    if shape == "object":
        return fault != "reject object jsonl records"
    if shape == "null":
        return fault == "accept null jsonl records"
    if shape == "array":
        return fault == "accept array jsonl records"
    if shape == "scalar":
        return fault == "accept scalar jsonl records"
    if shape == "malformed":
        return fault == "accept malformed jsonl records"
    return fault == "accept empty jsonl records"


def fit_tail(state, action, fault):
    lines, max_lines, max_bytes = state
    if fault == "off-by-one jsonl byte budget":
        max_bytes += 1
    if fault == "off-by-one jsonl line budget":
        max_lines += 1
    if fault == "ignore jsonl byte budget":
        max_bytes = 10 ** 9
    kept = []
    used = 0
    for line, size in reversed(lines):
        if len(kept) >= max_lines:
            break
        width = (len(line) if fault == "count jsonl unicode as chars" else size) + 1
        if used + width > max_bytes:
            break
        kept.insert(0, line)
        used += width
    if fault == "drop newest tail line" and kept:
        kept = kept[:-1]
        used = sum(size + 1 for _line, size in lines if _line in kept)
    if fault == "invent phantom tail line" and not lines:
        kept = ["phantom"]
        used = 8
    return tuple(kept), used


def jsonl_append_decision(state, action, fault):
    lines, byte_size, record_bytes, max_lines, max_bytes = state
    if not isinstance(max_lines, int) or max_lines <= 0:
        return "append" if fault == "accept invalid jsonl line bound" else "error:invalid_bounded_jsonl_max_lines"
    if not isinstance(max_bytes, int) or max_bytes <= 0 or max_bytes > 1024 * 1024:
        return "append" if fault == "accept invalid jsonl byte bound" else "error:invalid_bounded_jsonl_max_bytes"
    if record_bytes > max_bytes:
        return "append" if fault == "append oversized jsonl record" else "error:bounded_jsonl_record_too_large"
    if fault == "rewrite clean append" and lines < max_lines and byte_size + record_bytes <= max_bytes:
        return "rewrite", max(1, max_lines // 2), max(1, max_bytes // 2)
    if lines < max_lines and byte_size + record_bytes <= max_bytes:
        return "append", lines + 1, byte_size + record_bytes
    if fault == "append beyond jsonl bounds":
        return "append", lines + 1, byte_size + record_bytes
    return "rewrite", max(1, max_lines // 2), max(1, max_bytes // 2)


def jsonl_scan_cache(state, action, fault):
    shape = state
    if shape == "dirty-partial":
        return "keep dirty bytes" if fault == "keep malformed jsonl bytes" else "rewrite-valid-tail"
    if shape == "clean-cache":
        return "rescan clean cache" if fault == "rescan clean jsonl cache" else "use-cache"
    return "trust replaced inode" if fault == "trust replaced jsonl inode" else "rescan"


def bounded_jsonl_cases():
    line_anchors = (
        'function isValidJsonLine(line: string): boolean {',
        'const value = JSON.parse(line);',
        'return value !== null && typeof value === "object" && !Array.isArray(value);',
        'function validJsonLines(text: string): string[] {',
    )
    yield from cases(BOUNDED_JSONL, "jsonl-line-object-shape", line_anchors, jsonl_line_shape, samples("validate", (
        ("object", "object", True, "reject object jsonl records"),
        ("null", "null", False, "accept null jsonl records"),
        ("array", "array", False, "accept array jsonl records"),
        ("scalar", "scalar", False, "accept scalar jsonl records"),
        ("malformed", "malformed", False, "accept malformed jsonl records"),
        ("empty", "empty", False, "accept empty jsonl records"),
    )))
    tail_anchors = (
        'function fitTail(lines: string[], maxLines: number, maxBytes: number): string[] {',
        'for (let i = lines.length - 1; i >= 0 && kept.length < maxLines; i -= 1) {',
        'const lineBytes = Buffer.byteLength(lines[i], "utf8") + 1;',
        'if (bytes + lineBytes > maxBytes) break;',
        'kept.unshift(lines[i]);',
    )
    yield from cases(BOUNDED_JSONL, "jsonl-fit-tail-newest-byte-order", tail_anchors, fit_tail, samples("fit", (
        ("all-fit", ((("a", 1), ("b", 1), ("c", 1)), 3, 6), (("a", "b", "c"), 6), "drop newest tail line"),
        ("line-cap-keeps-newest", ((("a", 1), ("b", 1), ("c", 1)), 2, 99), (("b", "c"), 4), "off-by-one jsonl line budget"),
        ("exact-byte-boundary", ((("a", 2), ("b", 2)), 2, 6), (("a", "b"), 6), "drop newest tail line"),
        ("byte-overflow-drops-oldest", ((("a", 5), ("b", 2)), 2, 8), (("b",), 3), "off-by-one jsonl byte budget"),
        ("first-oversized-empty", ((("a", 9),), 2, 4), ((), 0), "ignore jsonl byte budget"),
        ("unicode-counts-utf8", ((("界", 3), ("b", 1)), 2, 5), (("b",), 2), "count jsonl unicode as chars"),
        ("empty-input", ((), 3, 8), ((), 0), "invent phantom tail line"),
    )))
    append_anchors = (
        'positiveInt(maxLines, "max_lines");', 'positiveInt(maxBytes, "max_bytes");',
        'if (maxBytes > DEFAULT_STATE_FILE_MAX_BYTES) throw new Error("invalid_bounded_jsonl_max_bytes");',
        'if (recordBytes > maxBytes) throw new Error("bounded_jsonl_record_too_large");',
        'if (state.lines < maxLines && state.bytes + recordBytes <= maxBytes) {',
        'const targetLines = Math.max(1, Math.floor(maxLines / 2));',
        'const targetBytes = Math.max(1, Math.floor(maxBytes / 2));',
    )
    yield from cases(BOUNDED_JSONL, "jsonl-append-or-half-rotation", append_anchors, jsonl_append_decision, samples("append", (
        ("invalid-lines", (0, 0, 2, 0, 100), "error:invalid_bounded_jsonl_max_lines", "accept invalid jsonl line bound"),
        ("oversized-byte-bound", (0, 0, 2, 10, 1024 * 1024 + 1), "error:invalid_bounded_jsonl_max_bytes", "accept invalid jsonl byte bound"),
        ("record-too-large", (0, 0, 101, 10, 100), "error:bounded_jsonl_record_too_large", "append oversized jsonl record"),
        ("simple-append", (2, 20, 10, 10, 100), ("append", 3, 30), "rewrite clean append"),
        ("line-cap-rotates", (10, 20, 10, 10, 100), ("rewrite", 5, 50), "append beyond jsonl bounds"),
        ("byte-cap-rotates", (2, 95, 10, 10, 100), ("rewrite", 5, 50), "append beyond jsonl bounds"),
        ("tiny-bounds-floor-one", (1, 2, 2, 1, 3), ("rewrite", 1, 1), "append beyond jsonl bounds"),
        ("empty-file-appends", (0, 0, 2, 10, 100), ("append", 1, 2), "rewrite clean append"),
    )), gap=1400)
    scan_anchors = (
        'async function scanFile(file: string): Promise<ScannedJsonlState> {',
        'if (!previous || !current?.isFile() || current.dev !== previous.dev ||',
        'current.ino !== previous.ino || current.ctimeMs !== previous.ctimeMs) state = undefined;',
        'if (scanned.dirty) await writeTextSecure(key, scanned.text);',
    )
    yield from cases(BOUNDED_JSONL, "jsonl-scan-cache-revalidation", scan_anchors, jsonl_scan_cache, samples("scan", (
        ("dirty-partial-rewritten", "dirty-partial", "rewrite-valid-tail", "keep malformed jsonl bytes"),
        ("clean-cache-hit", "clean-cache", "use-cache", "rescan clean jsonl cache"),
        ("inode-change-rescans", "inode-change", "rescan", "trust replaced jsonl inode"),
    )), gap=1500)


def restart_delay(failure, random_unit, base, cap, fault=None):
    if fault == "use zero base delay":
        base = 0
    if not math.isfinite(base) or base <= 0:
        base = 1
    if not math.isfinite(cap) or cap < 1:
        cap = max(1, base)
    if fault == "drop exponential growth":
        exponential = min(cap, base)
    else:
        exponential = min(cap, base * 2 ** max(0, failure - 1))
    if not math.isfinite(random_unit):
        random_unit = 0.5
    random_unit = min(0.999999, max(0, random_unit))
    jitter = 0.5 + random_unit * 0.5
    if fault == "drop jitter floor":
        jitter = random_unit
    if fault == "exceed jitter ceiling":
        jitter += 0.5
    return max(1, math.floor(exponential * jitter))


def outbox_delay_model(state, action, fault):
    return restart_delay(*state, fault=fault)


def retry_policy(state, action, fault):
    failures, retry_at, times, highwater = state[:4]
    clock = list(times)

    def now():
        value = clock.pop(0) if clock else highwater
        if fault == "allow clock regression":
            return value
        return max(highwater, value)

    if action == "can-run":
        current = now()
        highwater = max(highwater, current)
        result = current >= retry_at
        if fault == "invert retry gate":
            result = not result
        return failures, retry_at, tuple(clock), highwater, result
    if action == "success":
        if fault == "success keeps failure backoff":
            return failures, retry_at, tuple(clock), highwater, False
        return 0, 0, tuple(clock), highwater, True
    current = now()
    highwater = max(highwater, current)
    failures = failures + 1
    delay = restart_delay(failures, 0.5, 100, 30000, fault=fault)
    new_retry = current + delay
    if fault != "allow retry time regression":
        new_retry = max(retry_at, new_retry)
    return failures, new_retry, tuple(clock), highwater, False


def outbox_retry_cases():
    delay_anchors = (
        'failure(): void {',
        'this.failures += 1;',
        'this.retryAt = this.now() + streamRestartDelayMs(this.failures, this.random, this.options);',
        'this.retryAt = Math.max(previous, this.retryAt);',
    )
    yield from cases(OUTBOX_RETRY, "outbox-retry-delay-shape", delay_anchors, outbox_delay_model, samples("delay", (
        ("first-min-jitter", (1, 0.0, 1000, 30000), 500, "drop jitter floor"),
        ("first-max-jitter", (1, 0.999999, 1000, 30000), 999, "exceed jitter ceiling"),
        ("third-exponential", (3, 0.5, 1000, 30000), 3000, "drop exponential growth"),
        ("cap-bounds-exponential", (9, 0.5, 1000, 3000), 2250, "drop exponential growth"),
        ("nonfinite-random-half", (1, float("nan"), 1000, 30000), 750, "drop jitter floor"),
    )))
    policy_anchors = (
        'function monotonicNow(raw: () => number): number {',
        'if (current > highWater) highWater = current;',
        'return highWater;',
        'canRun(): boolean {', 'return this.now() >= this.retryAt;',
        'success(): void {', 'this.failures = 0;', 'this.retryAt = 0;',
    )
    yield from cases(OUTBOX_RETRY, "outbox-retry-monotonic-gate", policy_anchors, retry_policy, (
        ("can-run-at-deadline", (0, 100, (100,), 0), ("can-run",), (0, 100, (), 100, True), "invert retry gate"),
        ("can-run-before-deadline", (0, 100, (99,), 0), ("can-run",), (0, 100, (), 99, False), "invert retry gate"),
        ("success-clears", (3, 900, (100,), 0), ("success",), (0, 0, (100,), 0, True), "success keeps failure backoff"),
        ("clock-regression-held", (0, 0, (100, 0), 0), ("failure", "failure"), (2, 250, (), 100, False), "allow clock regression"),
        ("retry-never-regresses", (0, 200, (100,), 0), ("failure",), (1, 200, (), 100, False), "allow retry time regression"),
        ("failure-increments", (0, 0, (10,), 0), ("failure",), (1, 85, (), 10, False), "use zero base delay"),
        ("failure-cap", (8, 0, (0,), 0), ("failure",), (9, 19200, (), 0, False), "drop exponential growth"),
    ), gap=1200)


def http_origin_model(state, action, fault):
    value = state
    if fault == "reject valid http origin" and value == "https://hub.example":
        return False
    if fault == "reject loopback http origin" and value.startswith("http://127.0.0.1"):
        return False
    if len(value) > 2048:
        return fault == "accept long http origin"
    if re.search(r"[\x00-\x20\u200b\u200e\u200f]", value):
        return fault == "accept hidden http origin"
    match = re.fullmatch(r"(https?)://([^/\\@?#%\s]+)/?", value, re.I)
    if not match:
        if value.startswith("ftp://"):
            return fault == "accept non-http origin"
        if "@" in value:
            return fault == "accept userinfo http origin"
        if "?" in value or "#" in value:
            return fault == "accept query fragment origin"
        return fault == "accept path http origin" and value.startswith("https://hub.example/path")
    return True


def hub_request_bounds(state, action, fault):
    shape, value = state
    if shape == "timeout-invalid":
        return 1 if fault == "zero timeout for invalid input" else 15000
    if shape == "timeout-cap":
        return value if fault == "bypass hub timeout cap" else min(value, 15000)
    if shape == "timeout-floor":
        return 0 if fault == "accept fractional zero timeout" else max(1, math.floor(value))
    if shape == "bytes-cap":
        return value if fault == "bypass hub response byte cap" else min(value, 1024 * 1024)
    return "follow" if fault == "follow hub redirects" else "error"


def read_text_bounded(state, action, fault):
    declared, chunks, max_bytes, utf8_valid = state
    if declared == math.inf:
        return "ok" if fault == "accept infinite declared length" else "too-large"
    if declared is not None and declared > max_bytes:
        return "ok" if fault == "trust excessive declared length" else "too-large"
    total = sum(chunks)
    if fault == "reject exact byte boundary" and total == max_bytes:
        return "too-large"
    if total > max_bytes:
        return "ok" if fault == "accept streaming body overflow" else "too-large"
    if not utf8_valid:
        return "ok" if fault == "accept invalid utf8 hub body" else "decode-error"
    return "ok", total


def hub_http_cases():
    origin_anchors = (
        'export function isHttpOrigin(value: string): boolean {',
        'if (value.length > 2048 || HIDDEN_IDENTIFIER_RE.test(value)',
        'try {', 'return new URL(value).pathname === "/";',
    )
    yield from cases(HUB_HTTP, "hub-http-origin-closed-shape", origin_anchors, http_origin_model, samples("validate", (
        ("https-root", "https://hub.example", True, "reject valid http origin"),
        ("loopback-http", "http://127.0.0.1:8080", True, "reject loopback http origin"),
        ("ftp-rejected", "ftp://hub.example", False, "accept non-http origin"),
        ("path-rejected", "https://hub.example/path", False, "accept path http origin"),
        ("userinfo-rejected", "https://user@hub.example", False, "accept userinfo http origin"),
        ("query-rejected", "https://hub.example?x=1", False, "accept query fragment origin"),
        ("hidden-rejected", "https://hub.example\u200b", False, "accept hidden http origin"),
        ("long-rejected", "https://" + "a" * 2050, False, "accept long http origin"),
    )))
    request_anchors = (
        'function safeTimeoutMs(timeoutMs: number): number {',
        'if (typeof timeoutMs !== "number" || !Number.isFinite(timeoutMs) || timeoutMs <= 0) return HUB_REQUEST_TIMEOUT_MS;',
        'return Math.min(Math.floor(timeoutMs), HUB_REQUEST_TIMEOUT_MS);',
        'function safeMaxBytes(maxBytes: number): number {',
        'return { ...init, signal, redirect: "error" };',
    )
    yield from cases(HUB_HTTP, "hub-request-timeout-byte-redirect-bounds", request_anchors, hub_request_bounds, samples("build", (
        ("invalid-timeout-default", ("timeout-invalid", -1), 15000, "zero timeout for invalid input"),
        ("timeout-capped", ("timeout-cap", 20000), 15000, "bypass hub timeout cap"),
        ("fractional-timeout-floor", ("timeout-floor", 0.2), 1, "accept fractional zero timeout"),
        ("bytes-capped", ("bytes-cap", 2 * 1024 * 1024), 1024 * 1024, "bypass hub response byte cap"),
        ("redirect-error", ("redirect", 0), "error", "follow hub redirects"),
    )), gap=1000)
    body_anchors = (
        'async function readTextBounded(response: Response, maxBytes: number): Promise<string> {',
        'if (Number.isFinite(declared) && declared > maxBytes) {',
        'if (declared === Infinity) {',
        'total += value.byteLength;',
        'if (total > maxBytes) {',
        'return new TextDecoder("utf-8", { fatal: true }).decode(bytes);',
    )
    yield from cases(HUB_HTTP, "hub-response-stream-byte-budget", body_anchors, read_text_bounded, samples("read", (
        ("declared-too-large", (200, (), 100, True), "too-large", "trust excessive declared length"),
        ("infinite-declared-too-large", (math.inf, (), 100, True), "too-large", "accept infinite declared length"),
        ("exact-chunk-boundary", (None, (60, 40), 100, True), ("ok", 100), "reject exact byte boundary"),
        ("chunk-overflow", (None, (60, 41), 100, True), "too-large", "accept streaming body overflow"),
        ("invalid-utf8", (None, (2,), 100, False), "decode-error", "accept invalid utf8 hub body"),
    )), gap=1100)


def owner_origin_model(state, action, fault):
    value = state
    valid_exact = value in {"http://127.0.0.1", "https://localhost", "http://[::1]"}
    if valid_exact:
        return None if fault == "reject loopback owner origin" else value
    if value in {"http://127.0.0.1/", "https://localhost/"}:
        return value[:-1] if fault == "accept nonexact owner origin slash" else None
    if value.startswith("http://user@127.0.0.1"):
        return value if fault == "accept owner origin userinfo" else None
    if value.startswith("http://127.0.0.1/path"):
        return value if fault == "accept owner origin path" else None
    if value.startswith("https://example.com"):
        return value if fault == "accept remote owner origin" else None
    return None


def owner_note_model(state, action, fault):
    shape = state
    if shape == "valid-sent":
        return fault != "reject valid owner note"
    if shape == "valid-blocked":
        return fault != "drop blocked owner reason"
    if shape == "reason-on-sent":
        return fault == "allow reason on nonblocked owner note"
    if shape == "unknown-action":
        return fault == "accept unknown owner note action"
    if shape == "negative-turns":
        return fault == "accept negative owner note turns"
    return fault == "accept long owner note name"


def owner_notes_cases():
    origin_anchors = (
        'export function allowOwnerNotesOrigin(origin: string | undefined | null): string | null {',
        'if (url.origin !== origin) return null;',
        'const canonical = url.protocol === "http:" || url.protocol === "https:";',
        'isLoopbackHostname(hostname) && !url.username && !url.password &&',
        'url.pathname === "/" && !url.search && !url.hash',
    )
    yield from cases(OWNER_NOTES, "owner-notes-loopback-origin-exact", origin_anchors, owner_origin_model, samples("origin", (
        ("exact-loopback", "http://127.0.0.1", "http://127.0.0.1", "reject loopback owner origin"),
        ("slash-not-exact", "http://127.0.0.1/", None, "accept nonexact owner origin slash"),
        ("https-localhost", "https://localhost", "https://localhost", "reject loopback owner origin"),
        ("userinfo-rejected", "http://user@127.0.0.1", None, "accept owner origin userinfo"),
        ("path-rejected", "http://127.0.0.1/path", None, "accept owner origin path"),
        ("remote-rejected", "https://example.com", None, "accept remote owner origin"),
    )))
    note_anchors = (
        'function boundedVisibleText(value: unknown, maxChars: number): value is string {',
        'if (!boundedVisibleText(note.self_name, OWNER_NOTE_NAME_MAX_CHARS)) return false;',
        'if (!Number.isSafeInteger(note.turns_seen) || (note.turns_seen as number) < 0) return false;',
        'if (typeof note.action !== "string" || !OWNER_NOTE_ACTIONS.has(note.action)) return false;',
        'return note.block_reason === null || boundedVisibleText(note.block_reason, OWNER_NOTE_REASON_MAX_CHARS);',
        'return note.block_reason === null;',
    )
    yield from cases(OWNER_NOTES, "owner-note-closed-projection-shape", note_anchors, owner_note_model, samples("validate", (
        ("valid-sent", "valid-sent", True, "reject valid owner note"),
        ("valid-blocked-reason", "valid-blocked", True, "drop blocked owner reason"),
        ("reason-on-sent-rejected", "reason-on-sent", False, "allow reason on nonblocked owner note"),
        ("unknown-action", "unknown-action", False, "accept unknown owner note action"),
        ("negative-turns", "negative-turns", False, "accept negative owner note turns"),
        ("long-name", "long-name", False, "accept long owner note name"),
    )), gap=900)


def identity_constructor(state, action, fault):
    limit = state
    valid = isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 4096
    if fault == "accept invalid identity cache limit":
        valid = True
    if fault == "reject valid identity cache limit" and limit == 512:
        valid = False
    return valid


def identity_resolve(state, action, fault):
    shape = state
    if shape == "control-key":
        return ("cached", "x") if fault == "cache control identity key" else ("", False)
    if shape == "empty-value":
        return ("", True) if fault == "cache empty identity lookup" else ("", False)
    if shape == "control-value":
        return ("cached", "x") if fault == "cache control identity value" else ("", False)
    if shape == "oversize-key":
        return ("uncached-return", False) if fault != "cache oversized identity key" else ("cached", True)
    if shape == "valid":
        if fault == "bypass identity cache":
            return ("lookup-again", False)
        return ("cached", True)
    return ("", False)


def identity_eviction(state, action, fault):
    entries, bytes_used, limit = state
    evict_count = 0
    if entries > limit and fault != "keep overlimit identity entries":
        evict_count += entries - limit
    if bytes_used > 256 * 1024 and fault != "keep overbudget identity bytes":
        evict_count += 1
    return max(0, entries - evict_count), evict_count


def identity_address(state, action, fault):
    shape = state
    if shape == "valid-lowercase":
        return "" if fault == "reject valid xmtp identity address" else "0xabc"
    if shape == "uppercase-normalized":
        return "0XABC" if fault == "skip xmtp address lowercase" else "0xabc"
    if shape == "ttl-crossed":
        return "stale" if fault == "cache identity across ttl window" else ""
    return ""


def identity_cache_cases():
    constructor_anchors = (
        'constructor(limit = 512) {',
        'if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("invalid_identity_cache_limit");',
        'if (limit > IDENTITY_CACHE_MAX_ENTRIES) throw new Error("invalid_identity_cache_limit");',
    )
    yield from cases(IDENTITY_CACHE, "identity-cache-constructor-bound", constructor_anchors, identity_constructor, samples("construct", (
        ("default-valid", 512, True, "reject valid identity cache limit"),
        ("zero-invalid", 0, False, "accept invalid identity cache limit"),
        ("above-hard-cap", 4097, False, "accept invalid identity cache limit"),
    )))
    resolve_anchors = (
        'async resolve(inboxId: string, lookup: (inboxId: string) => Promise<string>): Promise<string> {',
        'if (typeof inboxId !== "string" || !inboxId || hasIdentityControlText(inboxId)) return "";',
        'if (!value) return "";',
        'if (typeof value !== "string" || hasIdentityControlText(value)) return "";',
        'if (keyBytes > IDENTITY_CACHE_MAX_KEY_BYTES || valueBytes > IDENTITY_CACHE_MAX_VALUE_BYTES) return value;',
    )
    yield from cases(IDENTITY_CACHE, "identity-cache-success-only-storage", resolve_anchors, identity_resolve, samples("resolve", (
        ("control-key-not-cached", "control-key", ("", False), "cache control identity key"),
        ("empty-value-not-cached", "empty-value", ("", False), "cache empty identity lookup"),
        ("control-value-not-cached", "control-value", ("", False), "cache control identity value"),
        ("oversize-key-returned-uncached", "oversize-key", ("uncached-return", False), "cache oversized identity key"),
        ("valid-hit-cached", "valid", ("cached", True), "bypass identity cache"),
    )), gap=900)
    eviction_anchors = (
        'while (this.values.size > this.limit) {',
        'while (this.byteSize > IDENTITY_CACHE_MAX_TOTAL_BYTES) {',
        'this.remove(oldest.value);',
    )
    yield from cases(IDENTITY_CACHE, "identity-cache-entry-byte-eviction", eviction_anchors, identity_eviction, samples("evict", (
        ("entry-limit-evicts-oldest", (513, 1000, 512), (512, 1), "keep overlimit identity entries"),
        ("byte-limit-evicts-oldest", (10, 257 * 1024, 512), (9, 1), "keep overbudget identity bytes"),
    )))
    address_anchors = (
        'async resolveXmtpAddress(inboxId: string, lookup: (inboxId: string) => Promise<unknown>): Promise<string> {',
        'const window = this.currentWindow();',
        'if (window !== this.currentWindow()) return "";',
        'const address = typeof value === "string" ? value.toLowerCase() : "";',
        'return isXmtpPeerAddress(address) ? address : "";',
    )
    yield from cases(IDENTITY_CACHE, "identity-cache-xmtp-address-ttl", address_anchors, identity_address, samples("resolve", (
        ("valid-lowercase", "valid-lowercase", "0xabc", "reject valid xmtp identity address"),
        ("ttl-crossed-empty", "ttl-crossed", "", "cache identity across ttl window"),
    )))


def xmtp_group_id_model(state, action, fault):
    value = state
    if fault == "allow leading group punctuation" and value.startswith("_"):
        value = value[1:]
    if fault == "extend group id length" and len(value) == 129:
        value = value[:-1]
    if fault == "accept empty group id" and value == "":
        return True
    if fault == "accept unicode group id" and value == "群abc":
        return True
    if fault == "reject valid group id" and value == "abc":
        return False
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}", value) is not None


def group_plan_model(state, action, fault):
    peers_valid, env_id, hub_id, peer_count = state
    if not peers_valid:
        return "plan" if fault == "accept invalid peer address" else "error:invalid_xmtp_peer_address"
    for source, value in (("env", env_id), ("hub", hub_id)):
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}", value):
            return "use" if fault == f"accept invalid {source} group id" else "error:invalid_xmtp_group_id"
    if env_id:
        if fault == "prefer hub over env group":
            return ("use", hub_id, "hub") if hub_id else ("use", env_id, "env")
        return "use", env_id, "env"
    if hub_id and fault != "ignore hub group id":
        return "use", hub_id, "hub"
    if peer_count:
        return ("none",) if fault == "skip group creation with peers" else ("create",)
    return ("create",) if fault == "create group without peers" else ("none",)


def hub_room_segment_model(state, action, fault):
    value = state
    invalid = value in {"", ".", ".."} or len(value) > 128 or bool(re.search(r"[\x00-\x1f\u200e\u2028]", value))
    if invalid:
        return value if fault == "accept invalid hub room id" else "error:invalid_hub_room_id"
    if fault == "skip hub room id encoding":
        return value
    return value.replace(" ", "%20").replace("/", "%2F")


def seat_peers_model(state, action, fault):
    entries = state
    seen = {}
    for address, name in entries:
        valid_name = bool(name.strip()) and len(name) <= 128 and not re.search(r"[\x00-\x1f\u200e\u2028]", name)
        valid_address = address.startswith("0x") and len(address) == 42
        if not valid_name or not valid_address:
            return "accept" if fault == "accept invalid hub seat peer" else "null"
        if address in seen and seen[address] != name:
            return "accept" if fault == "accept conflicting duplicate seat peer" else "null"
        seen.setdefault(address, name)
    if fault == "keep duplicate seat peers":
        return tuple(entries)
    return tuple((address, name) for address, name in seen.items())


def group_plan_cases():
    id_anchors = (
        'const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;',
        'export function isXmtpGroupId(value: string): boolean {',
        'return XMTP_GROUP_ID_RE.test(value);',
    )
    yield from cases(GROUP_PLAN, "group-plan-xmtp-id-regex", id_anchors, xmtp_group_id_model, samples("validate", (
        ("valid", "abc", True, "reject valid group id"),
        ("leading-punctuation", "_abc", False, "allow leading group punctuation"),
        ("too-long-129", "a" * 129, False, "extend group id length"),
        ("empty", "", False, "accept empty group id"),
        ("unicode", "群abc", False, "accept unicode group id"),
    )))
    plan_anchors = (
        'export function resolveGroupPlan(input: {',
        'if (!Array.isArray(input.peerAddresses)) throw new Error("invalid_xmtp_peer_address");',
        'if (!isXmtpPeerAddress(peer)) throw new Error("invalid_xmtp_peer_address");',
        'if (envId) return { action: "use", groupId: envId, source: "env" };',
        'if (hubId) return { action: "use", groupId: hubId, source: "hub" };',
        'if (input.peerAddresses.length > 0) return { action: "create" };',
        'return { action: "none" };',
    )
    yield from cases(GROUP_PLAN, "group-plan-env-hub-create-precedence", plan_anchors, group_plan_model, samples("plan", (
        ("invalid-peer", (False, None, None, 1), "error:invalid_xmtp_peer_address", "accept invalid peer address"),
        ("invalid-env", (True, "_bad", None, 1), "error:invalid_xmtp_group_id", "accept invalid env group id"),
        ("env-beats-hub", (True, "env1", "hub1", 1), ("use", "env1", "env"), "prefer hub over env group"),
        ("hub-fallback", (True, None, "hub1", 1), ("use", "hub1", "hub"), "ignore hub group id"),
        ("create-with-peers", (True, None, None, 2), ("create",), "skip group creation with peers"),
        ("none-without-peers", (True, None, None, 0), ("none",), "create group without peers"),
    )), gap=1100)
    room_anchors = (
        'function hubRoomIdPathSegment(hubRoomId: string): string {',
        'if (typeof hubRoomId !== "string" || hubRoomId.length === 0 || /^\\.{1,2}$/.test(hubRoomId) ||',
        'throw new Error("invalid_hub_room_id");',
        'return encodeURIComponent(hubRoomId);',
    )
    yield from cases(GROUP_PLAN, "group-plan-hub-room-path-boundary", room_anchors, hub_room_segment_model, samples("encode", (
        ("space-encoded", "room 1", "room%201", "skip hub room id encoding"),
        ("dot-rejected", ".", "error:invalid_hub_room_id", "accept invalid hub room id"),
        ("control-rejected", "room\u200e", "error:invalid_hub_room_id", "accept invalid hub room id"),
    )))
    peer_anchors = (
        'if (data.length > MAX_HUB_SEAT_PEERS) return null;',
        'isXmtpPeerAddress(p.xmtp_address) && validHubSeatPeerName(p.agent_display_name)',
        'const previous = peers.get(peer.xmtp_address);',
        'if (previous && previous.agent_display_name !== peer.agent_display_name) return null;',
        'if (!previous) peers.set(peer.xmtp_address, peer);',
    )
    valid_address = "0x" + "a" * 40
    yield from cases(GROUP_PLAN, "group-plan-seat-peer-dedupe-conflict", peer_anchors, seat_peers_model, samples("validate", (
        ("identical-duplicates-dedupe", ((valid_address, "bot"), (valid_address, "bot")), ((valid_address, "bot"),), "keep duplicate seat peers"),
        ("conflicting-duplicates-null", ((valid_address, "bot"), (valid_address, "other")), "null", "accept conflicting duplicate seat peer"),
    )), gap=1100)


def group_update_model(state, action, fault):
    shape, same_group, mutation = state
    if shape == "self-removal":
        return fault != "ignore exact self removal"
    if shape == "other-removal":
        return fault == "treat other removal as self"
    if shape == "nonentry-removal":
        return fault == "accept removal entries without inbox id"
    if not same_group:
        return fault == "invalidate foreign group membership cache"
    if not mutation:
        return fault == "invalidate empty membership update"
    return fault != "skip membership cache invalidation"


def group_update_cases():
    anchors = (
        'export function isSelfRemovalUpdate(content: unknown, selfInboxId: string): boolean {',
        'if (!Array.isArray(removed)) return false;',
        'entry as { inboxId?: unknown }).inboxId === selfInboxId',
        'if (!activeGroupId || ctx.conversation.id !== activeGroupId) return;',
        'if (hasMembershipListMutation(ctx.message.content)) deps.invalidateGroupMembers(activeGroupId);',
    )
    yield from cases(GROUP_UPDATES, "group-update-exact-self-cache-invalidation", anchors, group_update_model, samples("update", (
        ("exact-self-removal", ("self-removal", True, True), True, "ignore exact self removal"),
        ("other-removal-not-self", ("other-removal", True, True), False, "treat other removal as self"),
        ("entry-without-inbox-id", ("nonentry-removal", True, True), False, "accept removal entries without inbox id"),
        ("same-group-added-invalidates", ("cache", True, True), True, "skip membership cache invalidation"),
        ("foreign-group-ignored", ("cache", False, True), False, "invalidate foreign group membership cache"),
        ("empty-arrays-ignored", ("cache", True, False), False, "invalidate empty membership update"),
    )), gap=1150)


def canonical_model(state, action, fault):
    shape = state
    if shape == "sorted-keys":
        return '{"a":1,"b":2}' if fault != "preserve insertion key order" else '{"b":2,"a":1}'
    if shape == "undefined-object-field":
        return '{"a":1}' if fault != "serialize undefined object fields" else '{"a":1,"b":undefined}'
    if shape == "array-hole-null":
        return '[null,1]' if fault != "omit sparse array holes" else '[,1]'
    if shape == "deep":
        return "serialized" if fault == "accept excessive canonical depth" else "error:canonical_json_unsupported"
    if shape == "cycle":
        return "serialized" if fault == "accept cyclic canonical json" else "error:canonical_json_unsupported"
    if shape == "wide-array":
        return "serialized" if fault == "accept oversized canonical array" else "error:canonical_json_unsupported"
    return "serialized" if fault == "accept undefined canonical root" else "error:canonical_json_unsupported"


def json_bytes_scope_model(state, action, fault):
    shape = state
    if shape == "utf8":
        return len('{"x":"界"}'.encode()) if fault != "count unicode bytes as chars" else len('{"x":"界"}')
    if shape == "undefined":
        return 0 if fault == "zero bytes for undefined json" else None
    if shape == "scope":
        return " payment.send " if fault == "skip scope normalization" else "payment.send"
    return None


def params_shape_model(state, action, fault):
    shape = state
    if shape == "valid":
        return fault != "reject valid params shape"
    if shape == "deep":
        return fault == "accept excessive params depth"
    if shape == "keys":
        return fault == "accept excessive params keys"
    return fault == "accept oversized params array"


def canonical_cases():
    canonical_anchors = (
        'export function canonicalStringify(value: unknown): string {',
        'if (depth >= MAX_CANONICAL_DEPTH) unsupportedCanonicalValue();',
        'if (ancestry.has(container)) unsupportedCanonicalValue();',
        'if (value.length > MAX_CANONICAL_ARRAY_ITEMS) unsupportedCanonicalValue();',
        'items.push(Object.hasOwn(value, index) ? serializeCanonicalValue(value[index]) ?? "null" : "null");',
        'for (const key of Object.keys(value).sort()) {',
    )
    yield from cases(CANONICAL, "canonical-json-stable-bounded-serialization", canonical_anchors, canonical_model, samples("serialize", (
        ("sorted-keys", "sorted-keys", '{"a":1,"b":2}', "preserve insertion key order"),
        ("undefined-object-field", "undefined-object-field", '{"a":1}', "serialize undefined object fields"),
        ("array-hole-null", "array-hole-null", '[null,1]', "omit sparse array holes"),
        ("deep-rejected", "deep", "error:canonical_json_unsupported", "accept excessive canonical depth"),
        ("cycle-rejected", "cycle", "error:canonical_json_unsupported", "accept cyclic canonical json"),
        ("wide-array-rejected", "wide-array", "error:canonical_json_unsupported", "accept oversized canonical array"),
        ("undefined-root-rejected", "undefined-root", "error:canonical_json_unsupported", "accept undefined canonical root"),
    )), gap=1200)
    bytes_anchors = (
        'export function jsonUtf8Bytes(value: unknown): number | null {',
        'if (serialized === undefined) return null;',
        'return Buffer.byteLength(serialized, "utf8");',
        'export function normalizeScope(scope: string): string {',
        'return scope.trim().toLowerCase();',
    )
    yield from cases(CANONICAL, "canonical-json-utf8-scope-normalization", bytes_anchors, json_bytes_scope_model, samples("measure", (
        ("utf8-bytes", "utf8", len('{"x":"界"}'.encode()), "count unicode bytes as chars"),
        ("undefined-null", "undefined", None, "zero bytes for undefined json"),
        ("scope-normalized", "scope", "payment.send", "skip scope normalization"),
    )))
    shape_anchors = (
        'export function paramsShapeOk(value: unknown): boolean {',
        'if (!value || typeof value !== "object" || Array.isArray(value)) return false;',
        'if (depth > MAX_PARAM_DEPTH) return false;',
        'if (value.length > MAX_PARAM_ARRAY) return false;',
        'if (budget.keys < 0) return false;',
    )
    yield from cases(CANONICAL, "canonical-params-depth-key-array-budget", shape_anchors, params_shape_model, samples("validate", (
        ("valid", "valid", True, "reject valid params shape"),
        ("too-deep", "deep", False, "accept excessive params depth"),
        ("too-many-keys", "keys", False, "accept excessive params keys"),
        ("too-wide-array", "array", False, "accept oversized params array"),
    )))


def redact_sensitive_model(state, action, fault):
    shape = state
    outputs = {
        "pem": "[redacted-private-key-pem]",
        "url": "https://[redacted-userinfo]@example/?q=[redacted-query]",
        "env": "token [redacted-env] home ~",
        "bearer": "Bearer [redacted]",
        "jwt": "[redacted-jwt]",
        "hex": "0x[redacted-private-key]",
        "github": "[redacted-github-token]",
        "cookie": "cookie: [redacted-cookie]",
        "basic": "Basic [redacted]",
        "control": "clean text",
    }
    if fault == f"leave {shape} unredacted":
        return "raw-secret"
    if fault == "overredact visible diagnostic text" and shape == "control":
        return "[redacted]"
    return outputs[shape]


def diagnostics_cases():
    anchors = (
        'export function redactSensitiveText(input: string, env: NodeJS.ProcessEnv = process.env): string {',
        'out = out.replace(/-----BEGIN [A-Z0-9_ -]*PRIVATE KEY-----',
        'out = out.replace(URL_TEXT_RE, (url) => url.replace(/([?&][^&#=]+=)[^&#]*/g, "$1[redacted-query]")',
        'for (const secret of secretValues(env)) out = out.split(secret).join("[redacted-env]");',
        'out = out.replace(/Bearer\\s+[A-Za-z0-9._~+/=-]{6,}/gi, "Bearer [redacted]");',
        'out = out.replace(/\\beyJ[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+/g, "[redacted-jwt]");',
        'out = out.replace(/\\b0x[0-9a-fA-F]{64}\\b/g, "0x[redacted-private-key]");',
        'out = out.replace(/\\bgithub_pat_[A-Za-z0-9_]{16,}\\b/g, "[redacted-github-token]");',
        'out = out.replace(/^([ \\t]*(?:set-)?cookie[ \\t]*:[ \\t]*)[^\\r\\n]*/gim, "$1[redacted-cookie]");',
        'out = out.replace(/\\bBasic\\s+[A-Za-z0-9+/=_\\-]{4,}/gi, "Basic [redacted]");',
        'return cleanDiagnosticControlText(out);',
    )
    yield from cases(DIAGNOSTICS, "diagnostics-redaction-secret-shapes", anchors, redact_sensitive_model, samples("redact", (
        ("pem", "pem", "[redacted-private-key-pem]", "leave pem unredacted"),
        ("url", "url", "https://[redacted-userinfo]@example/?q=[redacted-query]", "leave url unredacted"),
        ("env", "env", "token [redacted-env] home ~", "leave env unredacted"),
        ("bearer", "bearer", "Bearer [redacted]", "leave bearer unredacted"),
        ("jwt", "jwt", "[redacted-jwt]", "leave jwt unredacted"),
        ("hex", "hex", "0x[redacted-private-key]", "leave hex unredacted"),
        ("github", "github", "[redacted-github-token]", "leave github unredacted"),
        ("cookie", "cookie", "cookie: [redacted-cookie]", "leave cookie unredacted"),
        ("basic", "basic", "Basic [redacted]", "leave basic unredacted"),
        ("control", "control", "clean text", "overredact visible diagnostic text"),
    )), gap=4200)


def outbox_read_model(state, action, fault):
    is_file, size, max_bytes = state
    if not is_file:
        return "ok" if fault == "accept nonfile outbox artifact" else "error:unsafe_outbox_file"
    if size > max_bytes:
        return "ok" if fault == "accept oversized outbox text" else "too_large"
    return "error:unsafe_outbox_file" if fault == "reject regular outbox file" else "ok"


def utf8_prefix_model(state, action, fault):
    value, max_bytes = state
    if fault == "slice utf8 by code units":
        return value[:max_bytes]
    used = 0
    end = 0
    for ch in value:
        width = len(ch.encode("utf8"))
        if used + width > max_bytes:
            break
        used += width
        end += len(ch)
    return value[:end]


def exec_env_model(state, action, fault):
    entries = state
    base = {key: value for key, value in entries if key in {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"} and value}
    requested = ("CUSTOM_OK", "WAKE_SECRET", "XMTP_KEY", "MAPR_TOKEN")
    for key in requested:
        value = dict(entries).get(key)
        if not value:
            continue
        denied = key == "WAKE_SECRET" or key.startswith("XMTP_") or key.startswith("HUB_") or "TOKEN" in key or "PRIVATE_KEY" in key
        if denied and fault != "pass denied exec environment key":
            continue
        base[key] = value
    return tuple(sorted(base))


def inbound_dedupe_model(state, action, fault):
    ids, capacity = state
    seen = []
    results = []
    for item in ids:
        if not item:
            results.append(True)
            continue
        if item in seen and fault != "accept duplicate inbound id":
            results.append(False)
            continue
        results.append(True)
        seen.append(item)
        if len(seen) > capacity and fault != "keep inbound dedupe overflow":
            seen.pop(0)
    return tuple(results), tuple(seen)


def prune_retention_model(state, action, fault):
    files, max_files = state
    ordered = sorted(files, key=lambda item: (item[1], item[0]))
    retained = ordered[-max_files:]
    cutoff = retained[0]
    removed = tuple(name for name, mtime in ordered if (mtime, name) < (cutoff[1], cutoff[0]))
    if fault == "retain files before cutoff":
        removed = ()
    if fault == "reverse retention keeps oldest":
        retained = ordered[:max_files]
    return tuple(name for name, _mtime in retained), removed


def bot_bridge_cases():
    outbox_anchors = (
        'export async function readOpenedOutboxTextBounded(handle: OpenedOutboxFile, maxBytes: number): Promise<OutboxTextRead> {',
        'if (!fileInfo.isFile()) {',
        'const bytes = Buffer.alloc(maxBytes + 1);',
        'if (bytesRead > maxBytes) return { status: "too_large" };',
    )
    yield from cases(BOT_BRIDGE, "bridge-outbox-opened-file-byte-cap", outbox_anchors, outbox_read_model, samples("read", (
        ("regular-in-budget", (True, 10, 64), "ok", "reject regular outbox file"),
        ("regular-over-budget", (True, 65, 64), "too_large", "accept oversized outbox text"),
    )))
    utf8_anchors = (
        'function utf8PrefixByBytes(value: string, maxBytes: number): string {',
        'const width = Buffer.byteLength(char, "utf8");',
        'if (used + width > maxBytes) break;',
        'return value.slice(0, end);',
    )
    yield from cases(BOT_BRIDGE, "bridge-reply-utf8-prefix-never-split", utf8_anchors, utf8_prefix_model, samples("prefix", (
        ("multibyte-boundary", ("a界b", 2), "a", "slice utf8 by code units"),
    )))
    env_anchors = (
        'const BRIDGE_EXEC_BASE_ENV_KEYS = ["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"] as const;',
        'function bridgeExecKeyDenied(name: string, wakeKeyEnv?: string): boolean {',
        'return name === wakeKeyEnv || BRIDGE_EXEC_DENIED_RE.test(name);',
        'if (!bridgeExecKeyDenied(key, wakeKeyEnv) && typeof value === "string" && value) out[key] = value;',
    )
    env_entries = (("PATH", "/bin"), ("CUSTOM_OK", "yes"), ("WAKE_SECRET", "secret"), ("XMTP_KEY", "secret"), ("MAPR_TOKEN", "secret"))
    yield from cases(BOT_BRIDGE, "bridge-exec-environment-denylist", env_anchors, exec_env_model, samples("env", (
        ("denies-secret-passthrough", env_entries, ("CUSTOM_OK", "PATH"), "pass denied exec environment key"),
    )), gap=900)
    dedupe_anchors = (
        'export class InboundMessageDedupe {',
        'if (typeof id !== "string" || !id) return true;',
        'if (this.seen.has(id)) return false;',
        'if (this.seen.size > this.maxEntries) {',
        'if (oldest !== undefined) this.seen.delete(oldest);',
    )
    yield from cases(BOT_BRIDGE, "bridge-inbound-idempotent-dedupe", dedupe_anchors, inbound_dedupe_model, samples("dedupe", (
        ("repeat-and-capacity", (("a", "a", "", "b", "c", "a"), 2), ((True, False, True, True, True, True), ("c", "a")), "accept duplicate inbound id"),
    )))
    prune_anchors = (
        'async function pruneFilesBySuffix(dir: string, maxFiles: number, suffix: string, invalidError: string): Promise<void> {',
        'retained.sort((a, b) => a.mtimeMs - b.mtimeMs || a.name.localeCompare(b.name));',
        'if (retained.length > maxFiles) retained.shift();',
        'candidate.mtimeMs < cutoff.mtimeMs || (candidate.mtimeMs === cutoff.mtimeMs && candidate.name.localeCompare(cutoff.name) < 0)',
    )
    files = (("a.txt", 1), ("b.txt", 2), ("c.txt", 2), ("d.txt", 3))
    yield from cases(BOT_BRIDGE, "bridge-retention-deterministic-cutoff", prune_anchors, prune_retention_model, samples("prune", (
        ("mtime-name-tie", (files, 2), (("c.txt", "d.txt"), ("a.txt", "b.txt")), "retain files before cutoff"),
    )), gap=900)


TRANSITIONS = (
    *bounded_jsonl_cases(),
    *outbox_retry_cases(),
    *hub_http_cases(),
    *owner_notes_cases(),
    *identity_cache_cases(),
    *group_plan_cases(),
    *group_update_cases(),
    *canonical_cases(),
    *diagnostics_cases(),
    *bot_bridge_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
