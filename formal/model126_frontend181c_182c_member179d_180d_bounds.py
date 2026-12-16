"""Bounded UI and desktop-helper contracts for Waves 181C, 182C, 179D and 180D."""

from collections import defaultdict
from itertools import product
from math import ceil, floor, isfinite
from urllib.parse import quote

from model126_backend178b_delivery_routine_share_bounds import register_cases, register_matrix

MODEL = "wave189a-frontend181c-182c-member179d-180d-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

FRONTEND = "frontend/src/"
MEMBER = "workers/xmtp-member/src/"
MENTION = FRONTEND + "components/room/MentionPicker.tsx"
ACTIVITY = FRONTEND + "components/panels/ActivityPanel.tsx"
SYNC = MEMBER + "helper/activitySync.ts"
UP = MEMBER + "helper/up.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=360):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def home(state, fault):
    waiting = [(index, item) for index, item in enumerate(state) if item != "needsReview"]
    if fault == "count needs-review items as waiting":
        waiting = list(enumerate(state))
    if fault == "reverse waiting priority":
        waiting.reverse()
    if fault == "drop waiting title":
        return len(waiting), None
    if fault == "count sentinel as waiting":
        return len(waiting) + 1, waiting[0] if waiting else None
    return len(waiting), waiting[0] if waiting else None


def home_rows():
    kinds = ("needsReview", "approval", "blocked")
    yield "empty", (), (0, None)
    for count in (1, 2, 3):
        for items in product(kinds, repeat=count):
            reviews = items.count("needsReview")
            first = next(((index, item) for index, item in enumerate(items) if item != "needsReview"), None)
            yield "-".join(items), items, (count - reviews, first)


matrix(FRONTEND + "pages/HomePage.tsx", "triage-excludes-approvals", (
    'const activeAttentionItems = attentionTriage.activeItems;',
    'const waitingAttentionItems = activeAttentionItems.filter((item) => item.kind !== "needsReview");',
    'waitingCount={waitingAttentionItems.length}',
    'waitingTitle={waitingAttentionItems[0]?.title ?? null}',
), home_rows(), home, (
    "count needs-review items as waiting", "reverse waiting priority", "drop waiting title", "count sentinel as waiting",
), gap=30000)


def sidebar(state, fault):
    create, ready, count = state
    return (
        create,
        (not create or fault == "duplicate create entry") and fault != "drop setup fallback",
        count == 0 and (ready or fault == "show empty while loading"),
        count if fault != "drop room rows" else 0,
    )


matrix(FRONTEND + "components/layout/ShellSidebar.tsx", "sidebar-create-and-empty-room-state", (
    '{onCreateRoom && (',
    'aria-keyshortcuts="N" onClick={onCreateRoom}',
    '{!onCreateRoom && <span className="pd-row__actions">',
    '<Link to="/setup" aria-label="新建房间"',
    '{rooms.length === 0 && roomsReady && <p',
    '{rooms.map(({ room, status, pinned, unread })',
), (
    (f"{create}-{ready}-{count}", (create, ready, count), (create, not create, ready and not count, count))
    for create, ready, count in product((False, True), (False, True), (0, 1, 2))
), sidebar, ("duplicate create entry", "show empty while loading", "drop room rows", "drop setup fallback"), gap=1250)


def mention_option(state, fault):
    actor, disabled, pending, work = state
    label = {"idle": "空闲", "working": "正在干活", "blocked": "等你拍板", "needs_review": "等你验收"}.get(work)
    if disabled and fault != "ignore disabled status":
        label = "已暂停"
    elif pending and fault != "ignore pending status":
        label = "待入群"
    tone = "neutral" if disabled or pending else "attention" if work in ("working", "blocked", "needs_review") else "ready"
    if fault == "drop attention tone":
        tone = "ready"
    local = actor == "local"
    if fault == "swap location label":
        local = not local
    return "本机助手" if local else "远程助手", label or "可呼叫", tone, disabled and fault != "enable disabled option"


WORK_LABELS = (
    (None, "可呼叫", "ready"), ("idle", "空闲", "ready"), ("working", "正在干活", "attention"),
    ("blocked", "等你拍板", "attention"), ("needs_review", "等你验收", "attention"),
)
matrix(MENTION, "mention-option-status-precedence", (
    'if (state === "idle") return "空闲";',
    'if (state === "working") return "正在干活";',
    'if (state === "blocked") return "等你拍板";',
    'if (state === "needs_review") return "等你验收";',
    'const status = item.disabled ? "已暂停" : item.status === "待入群" ? "待入群" : mentionWorkLabel(state) ?? "可呼叫";',
    'const tone = item.disabled || item.status === "待入群" ? "neutral" : isBusyWorkState(state) || state === "needs_review" ? "attention" : "ready";',
    'aria-selected={activeId === item.id} disabled={item.disabled}',
    '{isAssistant && <small>{item.actor === "local" ? "本机助手" : "远程助手"}</small>}',
), (
    (f"{actor}-{availability}-{work}", (actor, disabled, pending, work), (location, label, tone, disabled))
    for ((actor, location), (work, idle_label, idle_tone), (availability, disabled, pending)) in product(
        (("local", "本机助手"), ("cloud", "远程助手")), WORK_LABELS,
        (("ready", False, False), ("pending", False, True), ("paused", True, False), ("paused-pending", True, True)),
    )
    for label, tone in [("已暂停", "neutral") if disabled else ("待入群", "neutral") if pending else (idle_label, idle_tone)]
), mention_option, ("ignore disabled status", "ignore pending status", "enable disabled option", "drop attention tone",
                     "swap location label"), gap=3400)


def mention_busy(state, fault):
    active, alternatives = state
    active_id, actor, work, disabled, pending = active
    if (actor in ("shortcut", "human") or disabled or pending) and fault != "hint for unavailable active":
        return None
    if work not in ("working", "blocked") and fault != "hint for idle active":
        return None
    for candidate_id, candidate_actor, candidate_work, paused, awaiting in alternatives:
        if candidate_id == active_id and fault != "allow same candidate":
            continue
        if candidate_actor in ("human", "shortcut") and fault != "allow non-assistant":
            continue
        if paused and fault != "allow paused substitute":
            continue
        if awaiting and fault != "allow pending substitute":
            continue
        if candidate_work in ("working", "blocked") and fault != "allow busy substitute":
            continue
        return work, candidate_id if fault != "drop eligible substitute" else None
    return work, None


def mention_busy_rows():
    ready = ("fallback", "local", "idle", False, False)
    alternatives = (
        ("self", ("current", "cloud", "idle", False, False)),
        ("human", ("first", "human", "idle", False, False)),
        ("shortcut", ("first", "shortcut", "idle", False, False)),
        ("paused", ("first", "cloud", "idle", True, False)),
        ("pending", ("first", "local", "idle", False, True)),
        ("working", ("first", "local", "working", False, False)),
        ("blocked", ("first", "cloud", "blocked", False, False)),
    )
    for actor, work in product(("local", "cloud"), ("working", "blocked")):
        active = ("current", actor, work, False, False)
        for label, candidate in alternatives:
            yield f"{actor}-{work}-{label}-only", (active, (candidate,)), (work, None)
            yield f"{actor}-{work}-{label}-then-ready", (active, (candidate, ready)), (work, "fallback")
    for work, actor, disabled, pending in product(("working", "blocked", "idle"), ("local", "human", "shortcut"),
                                                   (False, True), (False, True)):
        if work == "idle" and (actor != "local" or disabled or pending):
            continue
        if work != "idle" and actor == "local" and not disabled and not pending:
            continue
        active = ("current", actor, work, disabled, pending)
        yield f"no-hint-{work}-{actor}-{disabled}-{pending}", (active, (ready,)), None


matrix(MENTION, "mention-busy-substitute", (
    'if (!active || active.status === "待入群" || active.actor === "shortcut" || active.actor === "human" || active.disabled) return null;',
    'if (!isBusyWorkState(state)) return null;',
    'item.id !== active.id',
    '&& item.actor !== "shortcut"',
    '&& item.actor !== "human"',
    '&& !item.disabled',
    '&& item.status !== "待入群"',
    '&& !isBusyWorkState(workStateOf(workStates, item))',
    '...(substitute ? { substitute } : {}),',
), mention_busy_rows(), mention_busy, (
    "hint for unavailable active", "hint for idle active", "allow same candidate", "allow non-assistant",
    "allow paused substitute", "allow pending substitute", "allow busy substitute", "drop eligible substitute",
))


def option_id(state, fault):
    menu, action = state
    return f"{menu}-{action if fault == 'omit URI encoding' else quote(action, safe=chr(39) + '!~*()-._')}"


matrix(FRONTEND + "components/room/ComposerCommandMenu.tsx", "slash-menu-dom-option-identity", (
    'export function composerCommandOptionId(menuId: string, actionId: string)',
    '${menuId}-${encodeURIComponent(actionId)}',
    'document.getElementById(composerCommandOptionId(id, activeId))',
    'id={composerCommandOptionId(id, action.id)}',
    'aria-selected={activeId === action.id}',
), (
    (f"{menu}-{index}", (menu, action), f"{menu}-{encoded}")
    for menu, (index, (action, encoded)) in product(
        ("composer-a", "composer-b"), enumerate((("review / next", "review%20%2F%20next"), ("%", "%25"),
                                                ("交接", "%E4%BA%A4%E6%8E%A5"), ("a#b", "a%23b"),
                                                ("a?b", "a%3Fb"), ("a+b", "a%2Bb"))),
    )
), option_id, ("omit URI encoding",), gap=1000)


def timeline(state, fault):
    status, source, stamp = state
    sources = {"local_ledger": "本机记录", "task_event": "房间任务", "approval": "房间审批"}
    if status in ("ok", "completed", "approved"):
        tone = "ok"
    elif status in ("denied", "failed", "rejected", "uncertain"):
        tone = "danger"
    else:
        tone = "warn"
    source_label = sources.get(source, "房间记录") if fault != "expose raw source" else source
    timestamp = stamp if stamp and stamp != "invalid" else None
    if fault == "discard timestamp":
        timestamp = None
    return tone if status and fault != "discard status tone" else None, source_label, timestamp


matrix(ACTIVITY, "activity-row-display-projection", (
    'const SOURCE_LABEL: Record<string, string> = {',
    'local_ledger: "本机记录",',
    'task_event: "房间任务",',
    'approval: "房间审批",',
    'const date = Number.isFinite(timestamp) ? new Date(timestamp) : null;',
    'item.status === "ok" || item.status === "completed" || item.status === "approved"',
    'item.status === "denied" || item.status === "failed" || item.status === "rejected" || item.status === "uncertain"',
    'Object.hasOwn(SOURCE_LABEL, item.source) ? SOURCE_LABEL[item.source] : "房间记录"',
    'tone: item.status ? tone : null,',
    'dateTime: date?.toISOString() ?? null,',
), (
    (f"{status}-{source}-{stamp or 'absent'}", (status, source, stamp), (tone, label, time))
    for (status, tone), (source, label), (stamp, time) in product(
        tuple((status, "ok") for status in ("ok", "completed", "approved"))
        + tuple((status, "danger") for status in ("denied", "failed", "rejected", "uncertain"))
        + (("pending", "warn"), ("future-status", "warn"), (None, None)),
        (("local_ledger", "本机记录"), ("task_event", "房间任务"), ("approval", "房间审批"), ("toString", "房间记录")),
        (("2026-12-17T00:00:00.000Z", "2026-12-17T00:00:00.000Z"), ("invalid", None), (None, None)),
    )
), timeline, ("discard status tone", "discard timestamp", "expose raw source"), gap=3500)


def toast_step(state, action, fault):
    clock, armed, messages = state
    if action.startswith("show-"):
        _, tone, identifier = action.split("-")
        lifetime = 8000 if tone == "danger" and fault != "shorten danger timer" else 5000
        messages = (*messages, (identifier, clock + lifetime))
        armed = True
    elif action.startswith("dismiss-"):
        identifier = action.removeprefix("dismiss-")
        if fault != "ignore dismiss":
            messages = tuple(item for item in messages if item[0] != identifier)
    else:
        clock += int(action)
        messages = tuple(item for item in messages if item[1] > clock or fault == "ignore timeout")
    if fault == "unmount after final dismissal" and not messages:
        armed = False
    return clock, armed, messages


def toast_cases():
    for tone, deadline in (("info", 5000), ("ok", 5000), ("danger", 8000)):
        for age in (0, 4999, 5000, 7999, 8000):
            visible = (("a", deadline),) if age < deadline else ()
            fault = "shorten danger timer" if tone == "danger" and 5000 <= age < 8000 else "ignore timeout"
            if age < deadline and fault == "ignore timeout":
                actions = (f"show-{tone}-a", str(age), "dismiss-a", "dismiss-a")
                yield f"{tone}-{age}-idempotent-dismiss", (0, False, ()), actions, (age, True, ()), "ignore dismiss"
            else:
                yield f"{tone}-{age}-timer", (0, False, ()), (f"show-{tone}-a", str(age)), (age, True, visible), fault
        actions = (f"show-{tone}-a", "show-ok-b", "dismiss-a", "5000")
        yield f"{tone}-overlap", (0, False, ()), actions, (5000, True, ()), "unmount after final dismissal"


register_cases(CHECKS, SOURCE_ANCHORS, FRONTEND + "components/ui/Toast.tsx", "toast-timers-and-armed-container", (
    'if (timer === undefined) return;',
    'clearTimeout(timer);',
    'timers.delete(id);',
    'publish(messages.filter((item) => item.id !== id));',
    'tone === "danger" ? 8e3 : 5e3',
    'return () => dismiss(id);',
    'const [armed, setArmed] = useState(false);',
    'if (items.length > 0) setArmed(true);',
    'return armed ? <Suspense fallback={null}><SonnerToaster items={items} onDismiss={dismiss}',
), toast_cases(), toast_step, gap=750)


TIMER_MAX = 2_147_483_647


def timeout(state, fault):
    value, fallback = state
    if value is None or not isfinite(value) or value <= 0:
        return 0 if fault == "discard configured fallback" else fallback
    if fault == "omit clamp":
        return floor(value)
    if fault == "round upward" and value < TIMER_MAX:
        return ceil(value)
    if fault == "substitute default for positive override":
        return fallback
    return floor(max(1, min(value, TIMER_MAX)))


matrix(MEMBER + "helper/discoverAssistants.ts", "discovery-timeout-node-range", (
    'if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return fallback;',
    'value = Math.max(1, Math.min(value, 2_147_483_647));',
    'return Math.floor(value);',
), (
    (f"{label}-{value}", (value, fallback), fallback if expected is None else expected)
    for (label, fallback), (value, expected) in product(
        (("probe", 1500), ("total", 2500)),
        ((None, None), (0, None), (-1, None), (float("inf"), None), (float("nan"), None),
         (0.5, 1), (1, 1), (1.9, 1), (1500.5, 1500), (2500.5, 2500),
         (TIMER_MAX - 1, TIMER_MAX - 1), (TIMER_MAX, TIMER_MAX), (TIMER_MAX + 1, TIMER_MAX)),
    )
), timeout, ("discard configured fallback", "omit clamp", "substitute default for positive override", "round upward"))


def config(state, fault):
    raw, flag = state
    participants = tuple(part.strip() for part in (raw or "").split(",") if part.strip())
    if fault == "retain blank entries":
        participants = tuple(part.strip() for part in (raw or "").split(","))
    mention_only = flag == "1"
    if fault == "let participant presence override mention-only":
        mention_only = mention_only and not (raw or "").strip()
    if fault == "enable mention-only for any truthy flag":
        mention_only = bool(flag)
    if fault == "discard participant list":
        participants = ()
    return participants, mention_only


matrix(MEMBER + "runtime/config.ts", "explicit-mention-only-with-participants", (
    'function splitList(raw: string | undefined): string[] {',
    '.split(",")',
    '.map((s) => s.trim())',
    '.filter(Boolean);',
    'const participants = splitList(env.XMTP_PARTICIPANTS);',
    'const mentionOnly = env.XMTP_MENTION_ONLY === "1";',
), (
    (f"{label}-{flag}", (raw, flag), (participants, enabled))
    for (label, raw, participants), (flag, enabled) in product(
        (("unset", None, ()), ("blank", " ", ()), ("separators", ", ,", ()), ("single", "Ada", ("Ada",)),
         ("pair", "Ada,Bo", ("Ada", "Bo")), ("trimmed", " Ada , , Bo ", ("Ada", "Bo"))),
        ((None, False), ("0", False), ("true", False), ("1", True)),
    )
), config, ("let participant presence override mention-only", "enable mention-only for any truthy flag",
            "retain blank entries", "discard participant list"))


PAIRING_LIMIT = 64 * 1024


def pairing(state, fault):
    ascii_bytes, multibyte_count, same_content = state
    byte_size = ascii_bytes + multibyte_count * (1 if fault == "count characters instead of UTF-8 bytes" else 3)
    if byte_size > PAIRING_LIMIT and fault != "drop maximum output size":
        return "too-large"
    if not same_content and fault != "replace externally modified file":
        return "changed"
    return "retained" if fault == "skip rename" else "replaced"


matrix(MEMBER + "pairingCredentials.ts", "pairing-replacement-byte-limit-and-ownership", (
    'const MAX_PAIRING_ENV_BYTES = 64 * 1024;',
    'async function replaceEnvFileAtomic(',
    'if (Buffer.byteLength(contents, "utf8") > MAX_PAIRING_ENV_BYTES) throw new Error("pairing_file_too_large");',
    'const handle = await open(tmp, "wx", 0o600);',
    'if (await readFile(envFile, "utf8") !== original) throw new Error("pairing_changed");',
    'await rename(tmp, envFile);',
), (
    (f"{multibyte}-{offset}-{same}", (PAIRING_LIMIT + offset - 3 * multibyte, multibyte, same),
     "too-large" if offset > 0 else "replaced" if same else "changed")
    for multibyte, offset, same in product((0, 1, 64), (-1, 0, 1, 2), (False, True))
), pairing, ("count characters instead of UTF-8 bytes", "drop maximum output size", "replace externally modified file", "skip rename"),
       gap=2500)


def ledger_snapshot(state, fault):
    first_read, parsed_issues, sequence_issues = state
    valid = not parsed_issues and not sequence_issues
    if fault == "ignore parse integrity issues":
        valid = not sequence_issues
    if fault == "ignore sequence integrity issues":
        valid = not parsed_issues
    if valid:
        return True, first_read if fault != "discard verified entries" else ()
    return False, first_read if fault == "expose entries with issues" else ()


matrix(MEMBER + "ledger.ts", "ledger-snapshot-releases-only-verified-entries", (
    'export async function verifyLedgerSnapshot(',
    'const content = await readStateFileNoFollow(file, "Ledger");',
    'if (content === null) {',
    'entries: [],',
    'const out = verifySequence(entries,',
    'issues.push(...out.issues);',
    'entries: issues.length === 0 ? entries : [],',
    'ok: issues.length === 0,',
), (
    (f"{len(entries)}-{parse}-{sequence}", (entries, parse, sequence),
     (False, ()) if parse or sequence else (True, entries))
    for entries, parse, sequence in product(
        ((1,), (1, 2), (8, 9, 10)), (None, "malformed_line", "invalid_base"), (None, "hash_mismatch", "truncation"),
    )
), ledger_snapshot, ("ignore parse integrity issues", "ignore sequence integrity issues", "expose entries with issues",
                     "discard verified entries"), gap=2800)


def sync_snapshot(state, event, fault):
    verified, new_tail, cursor, upload_ok, _reported = state
    if event == "checkpoint-upload":
        return verified, new_tail, cursor, upload_ok, ()
    source = verified + new_tail if fault == "reread after verification" else verified
    fresh = tuple(seq for seq in source if seq > cursor)
    if upload_ok or fault == "advance cursor on upload failure":
        cursor = fresh[-1] if fresh else cursor
    if fault == "skip verified upload":
        fresh = ()
    return verified, new_tail, cursor, upload_ok, fresh


def sync_cases():
    for head, tail_size, cursor_offset, ok in product((1, 7), (0, 1, 2), (-1, 0), (False, True)):
        if not tail_size and cursor_offset == 0:
            continue
        verified = tuple(range(1, head + 1))
        tail = tuple(range(head + 1, head + 1 + tail_size))
        cursor = head + cursor_offset
        fresh = (head,) if cursor_offset == -1 else ()
        observed = (verified, tail, head if ok else cursor, ok, fresh)
        fault = "reread after verification" if tail_size else "skip verified upload" if ok else "advance cursor on upload failure"
        yield f"{head}-{tail_size}-{cursor_offset}-{ok}", (verified, tail, cursor, ok, ()), (
            "checkpoint-upload", "report-activity",
        ), observed, fault


register_cases(CHECKS, SOURCE_ANCHORS, SYNC, "activity-sync-uses-verified-snapshot", (
    'import { verifyLedgerSnapshot as verifyLedger, type LedgerEntry }',
    'ledgerVerification = await verifyAnchoredCheckpointLedger(ledgerFile, ledgerSigner, rawCp);',
    'await client.reportCheckpoints([rawCp]);',
    'const verification = ledgerVerification ?? await verifyLedger(ledgerFile, { baseSigner: ledgerSigner });',
    'const entries = verification.entries;',
    'const fresh = freshLedgerActivityEntries(entries, lastSeq);',
    'await client.reportActivity(batch);',
    'progress.activitySeq.set(rec.seatId, fresh[fresh.length - 1].seq);',
), sync_cases(), sync_snapshot, gap=4200)


def reconcile(state, fault):
    aborted, expiries, receipts, before, after = state
    if aborted == "before" and fault != "ignore abort before expiry":
        return False, False, False
    if aborted == "expiry" and fault != "ignore abort after expiry":
        return True, False, False
    settled = (expiries + receipts > 0) and (before != after)
    if aborted == "receipts" and fault != "ignore abort after receipts":
        settled = False
    if fault == "ignore change count":
        settled = before != after
    if fault == "ignore unchanged work state":
        settled = expiries + receipts > 0
    if fault == "never emit settled state":
        settled = False
    return True, True, settled


matrix(MEMBER + "runtime/maintenance.ts", "consent-maintenance-live-authorization", (
    'const signal = deps.authorizationSignal?.();',
    'if (signal?.aborted) return;',
    'changed += await expireDue(deps.actionDeps);',
    'if (signal?.aborted) return;',
    'changed += await resendPendingReceipts(deps.actionDeps);',
    'if (signal?.aborted) return;',
    'if (changed > 0 && before !== deps.consentWorkState()) deps.emitConsentSettledWorkState();',
), (
    (f"{phase}-{counts}-{before}-{after}", (phase, *counts, before, after), expected)
    for (phase, expected), counts, (before, after) in product(
        (("receipts", (True, True, False)), ("live", (True, True, True))),
        ((1, 0), (0, 1), (1, 1)), (("needs_review", None), ("working", "idle")),
    )
), reconcile, ("ignore abort after receipts", "never emit settled state"))


def settings_payload(state, fault):
    version, current, in_room, valid_seat, raw_fits, projected_fits = state
    if current >= version and fault != "write stale settings":
        return "skip"
    if not in_room and fault != "allow cross-room write":
        return "skip"
    if not valid_seat and fault != "allow invalid seat path":
        return "skip"
    if raw_fits or fault == "persist verbatim overflow":
        return "null" if fault == "discard fitting verbatim" else "verbatim"
    if projected_fits and fault != "discard bounded projection":
        return "projected"
    return "projected" if fault == "persist oversized projection" else "null"


def settings_rows():
    for version, fits in product((1, 2, TIMER_MAX), ((True, True), (False, True), (False, False))):
        expected = "verbatim" if fits[0] else "projected" if fits[1] else "null"
        yield f"{version}-advance-{fits}", (version, version - 1, True, True, *fits), expected
        yield f"{version}-equal-{fits}", (version, version, True, True, *fits), "skip"
        yield f"{version}-wrong-room-{fits}", (version, version - 1, False, True, *fits), "skip"
        yield f"{version}-invalid-seat-{fits}", (version, version - 1, True, False, *fits), "skip"


matrix(UP, "room-settings-seat-and-byte-bounds", (
    'if (seat.roomId !== room.id || !SEAT_ID_RE.test(seat.seatId)) continue;',
    'if (currentVersion >= room.settings_version) continue;',
    'await writeJsonSecure(file, boundedRoomSettingsPayload(room.settings_version, room.settings_json));',
    'if (roomSettingsStorageBytes(verbatim) <= MAX_HUB_ROOM_SETTINGS_BYTES) return verbatim;',
    'const projected = normalizedRoomSettingsProjection(settingsVersion, settingsJson);',
    'if (roomSettingsStorageBytes(bounded) <= MAX_HUB_ROOM_SETTINGS_BYTES) return bounded;',
    'return { settings_version: settingsVersion, settings_json: null };',
), settings_rows(), settings_payload, (
    "write stale settings", "allow cross-room write", "allow invalid seat path", "persist verbatim overflow",
    "discard bounded projection", "persist oversized projection", "discard fitting verbatim",
), gap=6500)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
