"""Bounded Wave 184C frontend contracts: E2EE lock audience, members drawer, room header (model129).

Anchors only already-merged Wave 184C production files on main (676dd5f, #554):
- frontend/src/components/room/E2eeBadge.tsx
- frontend/src/components/room/RoomMembersDrawer.tsx
- frontend/src/components/room/RoomMembersDrawer.css
- frontend/src/components/room/RoomHeader.tsx
- frontend/src/components/room/RoomShell.css
- frontend/src/pages/RoomPage.tsx

Deliberately excludes every concurrent Wave 180B / Wave 183D / Wave 185C target file
(no CommandPalette*, QuickSwitcher*, global or in-room search modal files).
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave192a-frontend184c-lock-members-drawer-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

E2EE = "frontend/src/components/room/E2eeBadge.tsx"
DRAWER = "frontend/src/components/room/RoomMembersDrawer.tsx"
DRAWER_CSS = "frontend/src/components/room/RoomMembersDrawer.css"
HEADER = "frontend/src/components/room/RoomHeader.tsx"
SHELL_CSS = "frontend/src/components/room/RoomShell.css"
ROOM_PAGE = "frontend/src/pages/RoomPage.tsx"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# --- E2eeBadge.tsx: status/short/audience/trust/session labels ----------------

def encryption_labels(state, fault):
    ready, connecting = state
    if fault == "ignore-ready-branch":
        ready = False
    if fault == "ignore-connecting-branch":
        connecting = False
    if fault == "ready-falls-into-connecting" and ready:
        return (
            "正在连接加密…",
            "连接中",
            "正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
            "正在连接加密",
            "正在准备；准备好前不会解开聊天",
        )
    if ready:
        return (
            "已端到端加密",
            "已加密",
            "端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
            "这间房已端到端加密",
            "已在这台设备解锁；只保存在本机加密保管箱",
        )
    if connecting:
        return (
            "正在连接加密…",
            "连接中",
            "正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
            "正在连接加密",
            "正在准备；准备好前不会解开聊天",
        )
    return (
        "加密未解锁",
        "未解锁",
        "解锁后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
        "加密还未解锁",
        "已收起；重新解锁后才能阅读",
    )


ENCRYPTION_LABEL_FAULTS = (
    "ignore-ready-branch",
    "ignore-connecting-branch",
    "ready-falls-into-connecting",
)


def encryption_label_rows():
    items = [
        (f"ready-{ready}-connecting-{connecting}", (ready, connecting))
        for ready, connecting in product((True, False), (True, False))
    ]
    return observable_rows(
        computed_rows(items, encryption_labels), encryption_labels, ENCRYPTION_LABEL_FAULTS
    )


matrix(E2EE, "encryption-audience-and-status-labels", (
    'export function encryptionStatusLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {',
    'if (ready) return "已端到端加密";',
    'if (connecting) return "正在连接加密…";',
    'return "加密未解锁";',
    'export function encryptionShortLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {',
    'if (ready) return "已加密";',
    'if (connecting) return "连接中";',
    'return "未解锁";',
    'export function encryptionAudienceLine({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {',
    'if (ready) return "端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";',
    'if (connecting) return "正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";',
    'return "解锁后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";',
), encryption_label_rows(), encryption_labels, ENCRYPTION_LABEL_FAULTS, gap=1200)


# --- E2eeBadge.tsx: fullIdentifier & trust/session projection -----------------

def full_identifier(state, fault):
    value, empty_text = state
    if fault == "skip-trim":
        return value or empty_text
    if fault == "always-empty":
        return empty_text
    trimmed = value.strip() if value is not None else ""
    return trimmed or empty_text


FULL_ID_FAULTS = ("skip-trim", "always-empty")


def full_id_rows():
    items = [
        ("none-group", (None, "尚未生成")),
        ("empty-group", ("", "尚未生成")),
        ("spaces-group", ("   ", "尚未生成")),
        ("valid-group", ("grp-123", "尚未生成")),
        ("padded-group", ("  grp-123  ", "尚未生成")),
        ("none-addr", (None, "尚未解锁")),
        ("spaces-addr", ("\t\n", "尚未解锁")),
        ("valid-addr", ("0xabc", "尚未解锁")),
    ]
    return observable_rows(
        computed_rows(items, full_identifier), full_identifier, FULL_ID_FAULTS
    )


matrix(E2EE, "encryption-full-identifier-fallback", (
    "function fullIdentifier(value: string | null | undefined, emptyText: string): string {",
    "return value?.trim() || emptyText;",
    'function sessionKeyState({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {',
    'if (ready) return "已在这台设备解锁；只保存在本机加密保管箱";',
    'if (connecting) return "正在准备；准备好前不会解开聊天";',
    'return "已收起；重新解锁后才能阅读";',
), full_id_rows(), full_identifier, FULL_ID_FAULTS, gap=700)


# --- E2eeBadge.tsx: draft-preserving lock toast -------------------------------

def draft_match(state, fault):
    # state: (address, keys)
    address, keys = state
    if not address:
        return fault == "match-without-address"
    suffix = f":{address.lower()}" if fault != "case-sensitive-suffix" else f":{address}"
    for key in keys:
        if not key:
            continue
        if fault == "ignore-prefix" or key.startswith("mapr-draft-v1:"):
            head = key if fault == "ignore-revision-split" else key.split(":revision:")[0]
            if head.endswith(suffix):
                return True
    return False


DRAFT_FAULTS = (
    "match-without-address",
    "case-sensitive-suffix",
    "ignore-prefix",
    "ignore-revision-split",
)


def draft_rows():
    items = [
        ("no-address", (None, ("mapr-draft-v1:r1:0xabc",))),
        ("empty-address", ("", ("mapr-draft-v1:r1:0xabc",))),
        ("exact-hit", ("0xabc", ("mapr-draft-v1:r1:0xabc",))),
        ("upper-address-hit", ("0xABC", ("mapr-draft-v1:r1:0xabc",))),
        ("revision-hit", ("0xabc", ("mapr-draft-v1:r1:0xabc:revision:7",))),
        ("wrong-prefix-miss", ("0xabc", ("other-prefix:r1:0xabc",))),
        ("wrong-suffix-miss", ("0xabc", ("mapr-draft-v1:r1:0xdef",))),
        ("empty-keys", ("0xabc", ())),
        ("empty-key-entry", ("0xabc", ("", "mapr-draft-v1:r1:0xabc"))),
        ("mixed-keys-revision", ("0xAbC", ("foo:0xabc", "mapr-draft-v1:r2:0xabc:revision:12"))),
    ]
    return observable_rows(computed_rows(items, draft_match), draft_match, DRAFT_FAULTS)


matrix(E2EE, "lock-draft-key-matching", (
    'const DRAFT_KEY_PREFIX = "mapr-draft-v1:";',
    "function hasEncryptedDraftForIdentity(address: string | undefined): boolean {",
    "const suffix = `:${address.toLowerCase()}`;",
    'if (key?.startsWith(DRAFT_KEY_PREFIX) && key.split(":revision:")[0].endsWith(suffix)) return true;',
    "function lockToastMessage(address: string | undefined): string {",
    'const base = "已上锁，同一浏览器中的聊天内容已收起";',
    'return hasEncryptedDraftForIdentity(address) ? `${base}。草稿已安全保留` : base;',
), draft_rows(), draft_match, DRAFT_FAULTS, gap=2500)


# --- E2eeBadge.tsx: tactile lock state & room command gate --------------------

def lock_command_guard(state, fault):
    # state: (has_detail, is_object, cmd_type, has_on_lock, sealing)
    has_detail, is_object, cmd_type, has_on_lock, sealing = state
    if not has_detail or (not is_object and fault != "accept-non-object"):
        return ("ignored",)
    if cmd_type != "room.lock" and fault != "accept-any-command":
        return ("ignored",)
    if not has_on_lock and fault != "run-without-onlock":
        return ("ignored",)
    if sealing and fault != "allow-reentrant-lock":
        return ("suppressed-reentrant",)
    return ("locked", "prevent-default", "stop-immediate")


LOCK_CMD_FAULTS = (
    "accept-non-object",
    "accept-any-command",
    "run-without-onlock",
    "allow-reentrant-lock",
)


def lock_command_rows():
    items = [
        (f"d-{d}-o-{o}-t-{t}-l-{l}-s-{s}", (d, o, t, l, s))
        for d, o, t, l, s in product(
            (True, False), (True, False), ("room.lock", "room.open"), (True, False), (True, False)
        )
    ]
    return observable_rows(
        computed_rows(items, lock_command_guard), lock_command_guard, LOCK_CMD_FAULTS
    )


matrix(E2EE, "tactile-lock-command-and-reentrancy", (
    "if (!onLock || sealingRef.current) return;",
    "sealingRef.current = true;",
    "onLock();",
    'if (!detail || typeof detail !== "object") return;',
    'if ((detail as { type?: unknown }).type !== "room.lock" || !canLockRef.current) return;',
    "event.preventDefault();",
    "event.stopImmediatePropagation();",
    "beginLockRef.current();",
), lock_command_rows(), lock_command_guard, LOCK_CMD_FAULTS, gap=3500)


# --- E2eeBadge.tsx: badge header projection, session action, IME escape -------

def badge_view(state, fault):
    # state: (room_header, ready, connecting, open_state, address_present, on_lock_present)
    room_header, ready, connecting, open_state, address_present, on_lock_present = state
    if ready:
        data_state = "ready"
        label = "已端到端加密"
    elif connecting:
        data_state = "connecting"
        label = "正在连接加密…"
    else:
        data_state = "locked"
        label = "加密未解锁"
    use_plain = (room_header and ready) if fault != "always-plain-header" else room_header
    full_label = "只有房间里的人能看到" if use_plain else label
    show_session = (address_present and on_lock_present) if fault != "show-lock-without-address" else on_lock_present
    if fault == "always-expand-controls":
        controls = True
    else:
        controls = open_state
    return (data_state, full_label, show_session, controls)


BADGE_VIEW_FAULTS = (
    "always-plain-header",
    "show-lock-without-address",
    "always-expand-controls",
)


def badge_view_rows():
    items = [
        (f"hdr-{h}-r-{r}-c-{c}-o-{o}-a-{a}-l-{l}", (h, r, c, o, a, l))
        for h, r, c, o, a, l in product(
            (True, False), (True, False), (True, False), (True, False), (True, False), (True, False)
        )
    ]
    return observable_rows(computed_rows(items, badge_view), badge_view, BADGE_VIEW_FAULTS)


matrix(E2EE, "encryption-badge-header-and-session-gate", (
    '{address && onLock && <div className="wb-privacy__session">',
    'aria-expanded={open}',
    'aria-controls={open ? id : undefined}',
    'data-state={details.ready ? "ready" : details.connecting ? "connecting" : "locked"}',
    '<span className="wb-encryption__label-full">{roomHeader && details.ready ? "只有房间里的人能看到" : label}</span>',
    '<span className="wb-encryption__label-short">{shortLabel}</span>',
), badge_view_rows(), badge_view, BADGE_VIEW_FAULTS, gap=3800)


def ime_escape(state, fault):
    # state: (key, is_composing, key_code)
    key, is_composing, key_code = state
    if key != "Escape" and fault != "close-on-any-key":
        return False
    if is_composing and fault != "ignore-is-composing":
        return False
    if key_code == 229 and fault != "ignore-keycode-229":
        return False
    return True


IME_FAULTS = ("close-on-any-key", "ignore-is-composing", "ignore-keycode-229")


def ime_rows():
    items = [
        (f"{k}-comp-{c}-code-{code}", (k, c, code))
        for k, c, code in product(("Escape", "Enter"), (True, False), (27, 229))
    ]
    return observable_rows(computed_rows(items, ime_escape), ime_escape, IME_FAULTS)


matrix(E2EE, "encryption-popover-ime-escape-guard", (
    "const closeOnEscape = (event: KeyboardEvent) => {",
    'if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;',
    "event.preventDefault();",
    "setOpen(false);",
    'rootRef.current?.querySelector<HTMLButtonElement>(".wb-encryption__badge")?.focus();',
), ime_rows(), ime_escape, IME_FAULTS, gap=500)


# --- RoomMembersDrawer.tsx: assistant work label/hint/tone --------------------

WORK_STATES = ("working", "blocked", "needs_review", "idle", "unknown")


def assistant_work_projection(state, fault):
    work_state, paused = state
    if paused and fault != "ignore-paused-override":
        return ("已暂停", "已经停下，不会再发言；点恢复后才会继续。", "paused")
    if work_state == "working":
        return ("正在干活", "正在处理你交代的事，好了会回到房间。", "neutral")
    if work_state == "blocked":
        tone = "neutral" if fault == "drop-blocked-warn-tone" else "warn"
        return ("等你拍板", "遇到需要你决定的事，先停在这里等你。", tone)
    if work_state == "needs_review":
        tone = "neutral" if fault == "drop-review-ok-tone" else "ok"
        return ("等你验收", "已经交回结果，等你看一眼验收。", tone)
    return ("空闲", "现在没在忙，点名后就会回应。", "neutral")


WORK_PROJ_FAULTS = (
    "ignore-paused-override",
    "drop-blocked-warn-tone",
    "drop-review-ok-tone",
)


def work_proj_rows():
    items = [
        (f"{ws}-paused-{p}", (ws, p))
        for ws, p in product(WORK_STATES, (True, False))
    ]
    return observable_rows(
        computed_rows(items, assistant_work_projection),
        assistant_work_projection,
        WORK_PROJ_FAULTS,
    )


matrix(DRAWER, "assistant-work-label-hint-tone", (
    "export function assistantWorkLabel(workState: SeatWorkState, paused: boolean): string {",
    'if (paused) return "已暂停";',
    'case "working": return "正在干活";',
    'case "blocked": return "等你拍板";',
    'case "needs_review": return "等你验收";',
    'case "idle": return "空闲";',
    "export function assistantWorkTone(workState: SeatWorkState, paused: boolean): AssistantWorkTone {",
    'if (paused) return "paused";',
    'if (workState === "needs_review") return "ok";',
    'if (workState === "blocked") return "warn";',
    'return "neutral";',
), work_proj_rows(), assistant_work_projection, WORK_PROJ_FAULTS, gap=1400)


# --- RoomMembersDrawer.tsx: mentionText & canMentionAssistant -----------------

def mention_text(state, fault):
    name = state
    if fault == "no-trim":
        return f"@{name or '助手'} "
    if fault == "no-trailing-space":
        collapsed = " ".join(name.strip().split())
        return f"@{collapsed or '助手'}"
    if fault == "no-collapse":
        trimmed = name.strip()
        return f"@{trimmed or '助手'} "
    collapsed = " ".join(name.strip().split())
    return f"@{collapsed or '助手'} "


MENTION_TEXT_FAULTS = ("no-trim", "no-trailing-space", "no-collapse")


def mention_text_rows():
    items = [
        ("empty", ""),
        ("spaces", "   "),
        ("tabs-newlines", "\t  \n"),
        ("simple", "Alice"),
        ("padded", "  Bob  "),
        ("multi-space", "  Code   Reviewer  "),
        ("chinese", "写作助手"),
        ("chinese-padded", "  项目  管家 "),
    ]
    return observable_rows(
        computed_rows(items, mention_text), mention_text, MENTION_TEXT_FAULTS
    )


matrix(DRAWER, "assistant-mention-text-normalisation", (
    "export function mentionText(name: string): string {",
    'const trimmed = name.trim().replace(/\\s+/gu, " ");',
    'return `@${trimmed || "助手"} `;',
), mention_text_rows(), mention_text, MENTION_TEXT_FAULTS, gap=400)


def can_mention(state, fault):
    paused, pending, has_handler = state
    base = (
        (not paused or fault == "allow-paused-mention")
        and (not pending or fault == "allow-pending-mention")
    )
    return base and (has_handler or fault == "ignore-missing-handler")


CAN_MENTION_FAULTS = (
    "allow-paused-mention",
    "allow-pending-mention",
    "ignore-missing-handler",
)


def can_mention_rows():
    items = [
        (f"paused-{p}-pending-{q}-handler-{h}", (p, q, h))
        for p, q, h in product((True, False), (True, False), (True, False))
    ]
    return observable_rows(
        computed_rows(items, can_mention), can_mention, CAN_MENTION_FAULTS
    )


matrix(DRAWER, "assistant-mention-eligibility", (
    'export function canMentionAssistant(assistant: Pick<RoomDrawerAssistant, "paused" | "pending">): boolean {',
    "return !assistant.paused && !assistant.pending;",
    "const mentionable = canMentionAssistant(assistant) && Boolean(onMention);",
), can_mention_rows(), can_mention, CAN_MENTION_FAULTS, gap=5500)


# --- RoomMembersDrawer.tsx: summary counts & text -----------------------------

def members_summary(state, fault):
    # state: (human_count, assistants: tuple of (work_state, paused))
    human_count, assistants = state
    working = sum(1 for ws, p in assistants if (not p or fault == "count-paused-working") and ws == "working")
    needs_attention = sum(
        1 for ws, p in assistants
        if (not p or fault == "count-paused-attention") and ws in ("blocked", "needs_review")
    )
    paused = sum(1 for _, p in assistants if p)
    text = f"{human_count} 位真人 · {len(assistants)} 位助手"
    if working > 0 and fault != "omit-working-clause":
        text += f" · {working} 位正在干活"
    if needs_attention > 0 and fault != "omit-attention-clause":
        text += f" · {needs_attention} 件等你处理"
    return (human_count, len(assistants), working, needs_attention, paused, text)


SUMMARY_FAULTS = (
    "count-paused-working",
    "count-paused-attention",
    "omit-working-clause",
    "omit-attention-clause",
)


def summary_rows():
    combos = (
        ("empty", (0, ())),
        ("humans-only", (2, ())),
        ("one-idle", (1, (("idle", False),))),
        ("one-working", (1, (("working", False),))),
        ("paused-working", (1, (("working", True),))),
        ("one-blocked", (1, (("blocked", False),))),
        ("one-review", (1, (("needs_review", False),))),
        ("paused-blocked", (1, (("blocked", True),))),
        ("paused-review", (1, (("needs_review", True),))),
        ("mixed-all", (3, (("working", False), ("blocked", False), ("needs_review", False), ("idle", True)))),
        ("two-working-one-paused", (2, (("working", False), ("working", True), ("needs_review", False)))),
        ("blocked-and-working", (2, (("working", False), ("blocked", False)))),
        ("double-attention", (1, (("blocked", False), ("needs_review", False)))),
        ("all-paused", (2, (("working", True), ("blocked", True), ("needs_review", True)))),
    )
    return observable_rows(
        computed_rows(combos, members_summary), members_summary, SUMMARY_FAULTS
    )


matrix(DRAWER, "room-members-summary-counts-and-text", (
    "export function roomMembersSummary(humans: readonly RoomDrawerHuman[], assistants: readonly RoomDrawerAssistant[]): RoomMembersSummary {",
    'working: assistants.filter((a) => !a.paused && a.workState === "working").length,',
    'needsAttention: assistants.filter((a) => !a.paused && (a.workState === "blocked" || a.workState === "needs_review")).length,',
    "paused: assistants.filter((a) => a.paused).length,",
    '+ (summary.working > 0 ? ` · ${summary.working} 位正在干活` : "")',
    '+ (summary.needsAttention > 0 ? ` · ${summary.needsAttention} 件等你处理` : "");',
), summary_rows(), members_summary, SUMMARY_FAULTS, gap=2400)


# --- RoomMembersDrawer.tsx: row presence, activity, controls, escape ----------

def drawer_row_model(state, fault):
    # state: (activity_locked, has_summary, loop_guard_paused, confirming, editable, has_pause, has_remove, busy)
    activity_locked, has_summary, loop_guard, confirming, editable, has_pause, has_remove, busy = state
    if activity_locked and fault != "leak-activity-when-locked":
        activity_text = "解锁后查看最近摘要"
    elif has_summary:
        activity_text = "summary"
    else:
        activity_text = "还没有看到回复"
    show_pause = (not confirming or fault == "show-actions-while-confirming") and editable and has_pause
    show_remove = (not confirming or fault == "show-actions-while-confirming") and editable and has_remove
    if fault == "ignore-editable-gate" and not confirming:
        show_pause = has_pause
        show_remove = has_remove
    show_confirm_box = confirming
    danger_disabled = busy if fault != "allow-confirm-while-busy" else False
    return (activity_text, loop_guard, show_confirm_box, show_pause, show_remove, danger_disabled)


DRAWER_ROW_FAULTS = (
    "leak-activity-when-locked",
    "show-actions-while-confirming",
    "ignore-editable-gate",
    "allow-confirm-while-busy",
)


def drawer_row_rows():
    items = []
    for activity_locked, has_summary, confirming, editable, busy in product(
        (True, False), (True, False), (True, False), (True, False), (True, False)
    ):
        state = (activity_locked, has_summary, False, confirming, editable, True, True, busy)
        items.append((
            f"lock-{activity_locked}-sum-{has_summary}-cfg-{confirming}-ed-{editable}-busy-{busy}",
            state,
        ))
    return observable_rows(
        computed_rows(items, drawer_row_model), drawer_row_model, DRAWER_ROW_FAULTS
    )


matrix(DRAWER, "assistant-row-privacy-confirm-and-edit-gates", (
    "const activityText = assistant.activityLocked",
    '? "解锁后查看最近摘要"',
    ': assistant.activitySummary ?? "还没有看到回复";',
    "{confirming ? (",
    "disabled={busy} onClick={() => { onRemove?.(assistant); setConfirmingId(null); }}>",
    "{assistant.editable && onTogglePause && (",
    "{assistant.editable && onRemove && (",
), drawer_row_rows(), drawer_row_model, DRAWER_ROW_FAULTS, gap=3000)


def drawer_close_guard(state, fault):
    # state: (kind, target_is_overlay, key, is_composing)
    kind, target_is_overlay, key, is_composing = state
    if kind == "pointer":
        if target_is_overlay or fault == "close-on-inner-pointerdown":
            return True
        return False
    if key != "Escape" and fault != "close-on-any-key":
        return False
    if is_composing and fault != "close-during-ime-compose":
        return False
    return True


DRAWER_CLOSE_FAULTS = (
    "close-on-inner-pointerdown",
    "close-on-any-key",
    "close-during-ime-compose",
)


def drawer_close_rows():
    items = [
        ("ptr-overlay", ("pointer", True, "", False)),
        ("ptr-inside", ("pointer", False, "", False)),
        ("key-esc-plain", ("key", False, "Escape", False)),
        ("key-esc-ime", ("key", False, "Escape", True)),
        ("key-enter-plain", ("key", False, "Enter", False)),
        ("key-enter-ime", ("key", False, "Enter", True)),
    ]
    return observable_rows(
        computed_rows(items, drawer_close_guard), drawer_close_guard, DRAWER_CLOSE_FAULTS
    )


matrix(DRAWER, "drawer-dismiss-overlay-and-ime-guard", (
    'if (event.key === "Escape" && !event.isComposing) {',
    "event.preventDefault();",
    "onCloseRef.current();",
    "onPointerDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>",
), drawer_close_rows(), drawer_close_guard, DRAWER_CLOSE_FAULTS, gap=1400)


def human_presence_model(state, fault):
    # state: (online, is_me, is_owner, role_label)
    online, is_me, is_owner, role_label = state
    effective_online = (online or is_me) if fault != "me-uses-only-online" else online
    status = "在线" if effective_online else "离线"
    role_suffix = f" · {role_label}" if (role_label and fault != "drop-role-suffix") else ""
    owner_tag = is_owner if fault != "hide-owner-tag" else False
    return (effective_online, status, owner_tag, role_suffix)


HUMAN_FAULTS = ("me-uses-only-online", "drop-role-suffix", "hide-owner-tag")


def human_rows():
    items = [
        (f"on-{on}-me-{me}-own-{own}-role-{r or 'none'}", (on, me, own, r))
        for on, me, own, r in product(
            (True, False), (True, False), (True, False), (None, "协作者", "观察者")
        )
    ]
    return observable_rows(
        computed_rows(items, human_presence_model), human_presence_model, HUMAN_FAULTS
    )


matrix(DRAWER, "human-member-presence-and-tags", (
    'presence={human.online || human.isMe ? "online" : undefined} />',
    '{human.isOwner && <Tag tone="owner">房主</Tag>}',
    '{human.isMe && <small className="wb-members-drawer__me">你</small>}',
    '{human.online || human.isMe ? "在线" : "离线"}',
    '{human.roleLabel ? ` · ${human.roleLabel}` : ""}',
), human_rows(), human_presence_model, HUMAN_FAULTS, gap=800)


# --- RoomHeader.tsx: members dialog trigger, search, quiet, checklist, pending -

def header_controls_model(state, fault):
    # state: (avatar_count, encryption_present, search_enabled, quiet_active, pending, has_checklist, total)
    avatar_count, enc, search_enabled, quiet_active, pending, has_checklist, total = state
    members_display = "stack" if (avatar_count > 0 or fault == "always-stack") else "users-icon"
    search_label = ("本机搜索加密消息" if enc else "搜索消息") if fault != "ignore-encryption-label" else "搜索消息"
    search_disabled = (not search_enabled) if fault != "never-disable-search" else False
    search_trigger = search_enabled if fault != "always-trigger-attr" else True
    show_pending_dot = (pending > 0) if fault != "hide-pending-dot" else False
    show_checklist_count = (has_checklist and total is not None and total > 0) if fault != "show-zero-checklist" else (has_checklist and total is not None)
    show_restore_quiet = quiet_active if fault != "always-show-restore" else True
    return (members_display, search_label, search_disabled, search_trigger, show_pending_dot, show_checklist_count, show_restore_quiet)


HEADER_FAULTS = (
    "always-stack",
    "ignore-encryption-label",
    "never-disable-search",
    "always-trigger-attr",
    "hide-pending-dot",
    "show-zero-checklist",
    "always-show-restore",
)


def header_rows():
    items = [
        ("empty-hub-enabled", (0, False, True, False, 0, False, None)),
        ("stack-enc-disabled", (2, True, False, True, 3, True, 0)),
        ("stack-enc-enabled", (1, True, True, True, 1, True, 4)),
        ("empty-enc-disabled", (0, True, False, False, 2, True, 2)),
        ("stack-hub-quiet", (3, False, True, True, 0, True, 0)),
        ("empty-hub-pending", (0, False, True, False, 5, True, 3)),
        ("stack-hub-enabled-zero", (2, False, True, False, 0, True, 0)),
        ("empty-enc-enabled-quiet", (0, True, True, True, 0, False, None)),
        ("stack-enc-enabled-pending", (4, True, True, False, 1, True, 1)),
        ("empty-hub-disabled", (0, False, False, False, 0, True, 5)),
    ]
    return observable_rows(
        computed_rows(items, header_controls_model), header_controls_model, HEADER_FAULTS
    )


matrix(HEADER, "room-header-members-search-quiet-and-badges", (
    'aria-haspopup="dialog" aria-expanded={membersOpen} onClick={onMembers}>',
    '{avatars.length ? <AvatarStack avatars={avatars} max={3} /> : <Users size={17} aria-hidden="true" />}',
    '<IconButton label={encryption ? "本机搜索加密消息" : "搜索消息"} pressed={searchOpen} disabled={!searchEnabled}',
    'data-room-search-trigger={searchEnabled ? "" : undefined} onClick={onSearch}>',
    '{checklist.total !== undefined && checklist.total > 0 && <span>{checklist.done}/{checklist.total}</span>}',
    '{quietActive && (',
    '{pending > 0 && <span className="wb-room-more__dot" role="img" aria-label={`${pending} 个待审批`} />}',
), header_rows(), header_controls_model, HEADER_FAULTS, gap=3000)


# --- RoomMembersDrawer.css & RoomShell.css: responsive 44px & reduced motion --

def touch_layout_model(state, fault):
    # state: (viewport_width, reduced_motion)
    width, reduced = state
    if width <= 767:
        mode = "mobile-sheet" if fault != "desktop-on-mobile" else "side-drawer"
        touch_px = 44 if fault != "drop-mobile-touch-target" else 40
        hide_extra_avatars = fault != "show-overflow-avatars-mobile"
    elif width <= 1023:
        mode = "side-drawer"
        touch_px = 44 if fault != "drop-tablet-touch-target" else 40
        hide_extra_avatars = False
    else:
        mode = "side-drawer"
        touch_px = 40
        hide_extra_avatars = False
    anim_enabled = (not reduced) if fault != "ignore-reduced-motion" else True
    return (mode, touch_px, hide_extra_avatars, anim_enabled)


TOUCH_FAULTS = (
    "desktop-on-mobile",
    "drop-mobile-touch-target",
    "show-overflow-avatars-mobile",
    "drop-tablet-touch-target",
    "ignore-reduced-motion",
)


def touch_rows():
    items = [
        (f"w-{w}-rm-{rm}", (w, rm))
        for w, rm in product((390, 767, 768, 1023, 1024, 1440), (True, False))
    ]
    return observable_rows(
        computed_rows(items, touch_layout_model), touch_layout_model, TOUCH_FAULTS
    )


matrix(DRAWER_CSS, "drawer-responsive-touch-and-motion", (
    "@media (prefers-reduced-motion: reduce) {",
    ".wb-members-drawer { animation: none; }",
    "@media (max-width: 1023px) {",
    ".wb-members-drawer__close { width: 44px; min-height: 44px; }",
    ".wb-members-drawer__action { min-height: 44px; }",
    "@media (max-width: 767px) {",
    "max-height: 92dvh;",
), touch_rows(), touch_layout_model, TOUCH_FAULTS, gap=8500)


def lockmark_style_model(state, fault):
    width, _reduced = state
    mark = "jade-lockmark" if fault != "drop-jade-lockmark" else "plain"
    return (mark, width <= 767)


matrix(SHELL_CSS, "header-lock-audience-styles", (
    ".wb-privacy__lockmark {",
    "width: 28px; height: 28px;",
    "border: 1px solid var(--jade-border);",
    "background: var(--jade-bg); color: var(--jade);",
    ".wb-privacy__audience {",
    "margin-top: 8px; font-size: 13px;",
), computed_rows((
    ("desktop-lockmark", (1440, False)),
    ("tablet-lockmark", (1023, False)),
    ("mobile-lockmark", (390, True)),
), lockmark_style_model), lockmark_style_model, ("drop-jade-lockmark",), gap=300)


matrix(SHELL_CSS, "header-mobile-members-touch-target", (
    "/* Wave 184C: 移动单层顶栏的成员入口保持 44px 触控",
    "@media (max-width: 1023px) {",
    ".wb-head-members { min-width: 44px; height: 44px; }",
    "@media (max-width: 767px) {",
    ".wb-head-members { min-width: 44px; height: 44px; margin-right: 0; }",
    ".wb-head-members .ui-avatar-stack .ui-avatar ~ .ui-avatar,",
    ".wb-head-members .ui-avatar-stack__overflow { display: none; }",
), touch_rows(), touch_layout_model, TOUCH_FAULTS, gap=300)


# --- RoomPage.tsx: Wave 184C drawer projection & wiring -----------------------

def room_page_human_map(state, fault):
    role, is_self, in_participants = state
    if role == "owner":
        role_label = None if fault != "label-owner-as-collab" else "协作者"
    elif role == "viewer":
        role_label = "观察者"
    else:
        role_label = "协作者"
    is_owner = (role == "owner") if fault != "clear-owner-flag" else False
    online = in_participants if fault != "always-online" else True
    return (role_label, is_owner, is_self, online)


PAGE_HUMAN_FAULTS = ("label-owner-as-collab", "clear-owner-flag", "always-online")


def page_human_rows():
    items = [
        (f"{role}-me-{me}-on-{on}", (role, me, on))
        for role, me, on in product(("owner", "member", "viewer"), (True, False), (True, False))
    ]
    return observable_rows(
        computed_rows(items, room_page_human_map), room_page_human_map, PAGE_HUMAN_FAULTS
    )


matrix(ROOM_PAGE, "room-page-drawer-humans-projection", (
    "const drawerOnline = new Set(workspace.participants.map((participant) => participant.sender_id));",
    "const drawerHumans: RoomDrawerHuman[] = humans.map((member) => ({",
    'roleLabel: member.role === "owner" ? undefined : member.role === "viewer" ? "观察者" : "协作者",',
    'isOwner: member.role === "owner",',
    "isMe: member.user_id === user?.id,",
    "online: drawerOnline.has(member.user_id),",
), page_human_rows(), room_page_human_map, PAGE_HUMAN_FAULTS, gap=600)


def room_page_assistant_map(state, fault):
    # state: (source, kind, server_paused, local_paused, group_status, is_owner, seat_owner_is_me)
    source, kind, server_paused, local_paused, group_status, is_owner, seat_owner_is_me = state
    cloud_cond = (source == "invite" or kind == "cloud-agent")
    if fault == "ignore-cloud-kind":
        cloud_cond = (source == "invite")
    origin = "cloud" if cloud_cond else "local"
    origin_label = "云端助手" if cloud_cond else "电脑端助手"
    paused = (server_paused or local_paused) if fault != "ignore-local-paused" else server_paused
    pending = (group_status == "pending") if fault != "ignore-pending-status" else False
    editable = (is_owner or seat_owner_is_me) if fault != "only-room-owner-editable" else is_owner
    return (origin, origin_label, paused, pending, editable)


PAGE_AST_FAULTS = (
    "ignore-cloud-kind",
    "ignore-local-paused",
    "ignore-pending-status",
    "only-room-owner-editable",
)


def page_assistant_rows():
    items = [
        (f"src-{src}-k-{k}-sp-{sp}-lp-{lp}-gs-{gs}-own-{own}-me-{me}", (src, k, sp, lp, gs, own, me))
        for src, k, sp, lp, gs, own, me in product(
            ("invite", "local"),
            ("cloud-agent", "local-agent"),
            (True, False),
            (True, False),
            ("pending", "active"),
            (True, False),
            (True, False),
        )
    ]
    return observable_rows(
        computed_rows(items, room_page_assistant_map),
        room_page_assistant_map,
        PAGE_AST_FAULTS,
    )


matrix(ROOM_PAGE, "room-page-drawer-assistants-projection", (
    'origin: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" : "local",',
    'originLabel: seat.source === "invite" || seat.kind === "cloud-agent" ? "云端助手" : "电脑端助手",',
    'workState: workStates.bySeatId.get(seat.seat_id)?.workState ?? "idle",',
    "paused: Boolean(seat.paused_at || localSeat?.pausedAt),",
    'pending: seat.group_status === "pending",',
    "editable: Boolean(isOwner || seat.owner_user_id === user?.id),",
), page_assistant_rows(), room_page_assistant_map, PAGE_AST_FAULTS, gap=800)


def room_page_drawer_wiring(state, fault):
    # state: (is_encrypted, plaintext_visible, has_prefill, has_seat, assistant_paused)
    is_encrypted, plaintext_visible, has_prefill, has_seat, paused = state
    search_enabled = (not is_encrypted or plaintext_visible) if fault != "allow-enc-search-locked" else True
    mention_cb = has_prefill if fault != "always-pass-mention" else True
    mention_closes_drawer = has_prefill and fault != "keep-drawer-open-on-mention"
    toggle_target = (not paused) if (has_seat and fault != "invert-pause-noop") else (paused if has_seat else None)
    if not has_seat:
        toggle_target = None
    return (search_enabled, mention_cb, mention_closes_drawer, toggle_target)


PAGE_WIRING_FAULTS = (
    "allow-enc-search-locked",
    "always-pass-mention",
    "keep-drawer-open-on-mention",
    "invert-pause-noop",
)


def page_wiring_rows():
    items = [
        (f"enc-{e}-vis-{v}-pre-{p}-seat-{s}-pau-{u}", (e, v, p, s, u))
        for e, v, p, s, u in product((True, False), (True, False), (True, False), (True, False), (True, False))
    ]
    return observable_rows(
        computed_rows(items, room_page_drawer_wiring), room_page_drawer_wiring, PAGE_WIRING_FAULTS
    )


matrix(ROOM_PAGE, "room-page-drawer-wiring-and-search-gate", (
    "searchEnabled={!isEncrypted || workspace.xmtpPlaintextVisible}",
    "onMembers={() => setMembersDrawerOpen(true)} membersOpen={membersDrawerOpen}",
    "<RoomMembersDrawer open={membersDrawerOpen} humans={drawerHumans} assistants={drawerAssistants}",
    "onMention={onPrefill ? (text) => { setMembersDrawerOpen(false); onPrefill(text); } : undefined}",
    "onTogglePause={(assistant) => { const seat = drawerSeatById.get(assistant.id); if (seat) void workspace.seatActions.handleSetPaused(seat, !assistant.paused); }}",
    "onRemove={(assistant) => { const seat = drawerSeatById.get(assistant.id); if (seat) void workspace.seatActions.handleRemoveSeat(seat); }} />",
), page_wiring_rows(), room_page_drawer_wiring, PAGE_WIRING_FAULTS, gap=1400)


# --- frontend/src/lib/domain/roomQuiet.ts: quiet semantics used by RoomHeader -

ROOM_QUIET = "frontend/src/lib/domain/roomQuiet.ts"
QUIET_SENTINEL = 2**53 - 1


def quiet_state_model(state, fault):
    # state: (quiet_until, quiet_record_at, mounted_at, now_ms)
    quiet_until, record_at, mounted_at, now_ms = state
    active = (quiet_until is not None and quiet_until > now_ms) if fault != "treat-equal-now-active" else (quiet_until is not None and quiet_until >= now_ms)
    if quiet_until == QUIET_SENTINEL:
        label = "安静到我打开它"
    elif quiet_until is not None:
        label = "安静 1 小时" if fault != "wrong-timed-label" else ""
    else:
        label = ""
    clear_on_open = (
        quiet_until == QUIET_SENTINEL
        and record_at is not None
        and ((record_at < mounted_at) if fault != "clear-just-set-sentinel" else (record_at <= mounted_at))
    )
    if fault == "clear-timed-on-open" and quiet_until is not None and record_at is not None and record_at < mounted_at:
        clear_on_open = True
    return (active, label, clear_on_open)


QUIET_FAULTS = (
    "treat-equal-now-active",
    "wrong-timed-label",
    "clear-just-set-sentinel",
    "clear-timed-on-open",
)


def quiet_rows():
    items = []
    for until_tag, until in (("none", None), ("expired", 100), ("eq-now", 200), ("hour", 300), ("sentinel", QUIET_SENTINEL)):
        for rec_tag, rec in (("none", None), ("before", 150), ("eq-mount", 200), ("after", 250)):
            items.append((f"u-{until_tag}-r-{rec_tag}", (until, rec, 200, 200)))
    return observable_rows(computed_rows(items, quiet_state_model), quiet_state_model, QUIET_FAULTS)


matrix(ROOM_QUIET, "room-quiet-expiry-label-and-clear-on-open", (
    "export const ROOM_QUIET_UNTIL_OPEN_SENTINEL = Number.MAX_SAFE_INTEGER;",
    "export function isRoomQuietActive(quietUntil: number | null, nowMs: number): boolean {",
    "return quietUntil !== null && quietUntil > nowMs;",
    "if (quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL) return \"安静到我打开它\";",
    "if (quietUntil !== null) return \"安静 1 小时\";",
    "export function shouldClearRoomQuietOnOpen(input: {",
    "return input.quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL",
    "&& input.quietRecordAt !== null",
    "&& input.quietRecordAt < input.mountedAtMs;",
), quiet_rows(), quiet_state_model, QUIET_FAULTS, gap=900)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
