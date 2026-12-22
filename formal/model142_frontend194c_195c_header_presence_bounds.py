"""Bounded Wave 194C & 195C frontend header trust, presence, attachments, and deck contracts (model142).

Anchors only already-merged production files from Wave 194C (ed788e0) and Wave 195C (44025e8)
on origin/main, zero overlap with open PRs (#597/#598/#600/#601/#602):

- frontend/src/components/RecoveryDrill.tsx
- frontend/src/components/ShortcutHelpModal.tsx
- frontend/src/components/room/E2eeBadge.tsx
- frontend/src/components/room/PinnedBar.tsx
- frontend/src/components/room/RoomHeader.tsx
- frontend/src/components/room/RoomMembersDrawer.tsx
- frontend/src/components/room/RoomSearch.tsx
- frontend/src/lib/domain/roomHeaderTrust.ts
- frontend/src/components/room/AssistantStatusStrip.tsx
- frontend/src/components/room/EncryptedAttachmentMessage.tsx
- frontend/src/components/room/EncryptedAttachmentPreview.tsx
- frontend/src/components/room/MobileCommandDeck.tsx
- frontend/src/components/room/ReassuranceCard.tsx
- frontend/src/components/room/RoomChecklistCard.tsx
- frontend/src/components/room/StalledRecoveryCard.tsx
- frontend/src/lib/domain/messageStreamPresence.ts

All family IDs use the unique prefix ``m142_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave205a-frontend194c-195c-header-presence-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

RECOVERY_DRILL = "frontend/src/components/RecoveryDrill.tsx"
SHORTCUT_MODAL = "frontend/src/components/ShortcutHelpModal.tsx"
E2EE_BADGE = "frontend/src/components/room/E2eeBadge.tsx"
PINNED_BAR = "frontend/src/components/room/PinnedBar.tsx"
ROOM_HEADER = "frontend/src/components/room/RoomHeader.tsx"
MEMBERS_DRAWER = "frontend/src/components/room/RoomMembersDrawer.tsx"
ROOM_SEARCH = "frontend/src/components/room/RoomSearch.tsx"
HEADER_TRUST = "frontend/src/lib/domain/roomHeaderTrust.ts"

STATUS_STRIP = "frontend/src/components/room/AssistantStatusStrip.tsx"
ATT_MESSAGE = "frontend/src/components/room/EncryptedAttachmentMessage.tsx"
ATT_PREVIEW = "frontend/src/components/room/EncryptedAttachmentPreview.tsx"
MOBILE_DECK = "frontend/src/components/room/MobileCommandDeck.tsx"
REASSURANCE = "frontend/src/components/room/ReassuranceCard.tsx"
CHECKLIST_CARD = "frontend/src/components/room/RoomChecklistCard.tsx"
STALLED_CARD = "frontend/src/components/room/StalledRecoveryCard.tsx"
STREAM_PRESENCE = "frontend/src/lib/domain/messageStreamPresence.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. frontend/src/lib/domain/roomHeaderTrust.ts (Wave 194C)
# ==============================================================================

def _rht_trust_state_model(state, fault):
    encrypted_false, needs_confirm, ready, connecting = state
    if encrypted_false and fault != "skip-plain":
        return "plain"
    if needs_confirm and fault != "skip-unverified":
        return "unverified"
    if ready and fault != "skip-ready":
        return "ready"
    if connecting and fault != "skip-connecting":
        return "connecting"
    return "locked"


RHT_TS_FAULTS = ("skip-plain", "skip-unverified", "skip-ready", "skip-connecting")
RHT_TS_ITEMS = [
    (f"ef{int(ef)}-nc{int(nc)}-rd{int(rd)}-cn{int(cn)}", (ef, nc, rd, cn))
    for ef, nc, rd, cn in product((False, True), repeat=4)
]

matrix(HEADER_TRUST, "m142_rht_encryption_trust_state", (
    "export function resolveEncryptionTrustState(input: EncryptionTrustInput): EncryptionTrustState {",
    'if (input.encrypted === false) return "plain";',
    'if (input.needsKeyConfirm) return "unverified";',
    'if (input.ready) return "ready";',
    'if (input.connecting) return "connecting";',
    'return "locked";',
), observable_rows(computed_rows(RHT_TS_ITEMS, _rht_trust_state_model), _rht_trust_state_model, RHT_TS_FAULTS),
    _rht_trust_state_model, RHT_TS_FAULTS, gap=600)


def _rht_search_empty_model(state, fault):
    has_preview, encrypted, has_sender_filter, total_pos, in_range = state
    if not has_preview:
        empty_kind = "idle_encrypted" if (encrypted and fault != "skip-enc-idle") else "idle_plain"
    elif encrypted:
        empty_kind = "enc_with_filter" if (has_sender_filter and fault != "skip-sender-hint") else "enc_no_filter"
    else:
        empty_kind = "plain_empty"
    wrap_kind = "none" if (not total_pos and fault != "skip-total-zero") else ("from_idx" if in_range else "from_edge")
    return f"{empty_kind}:{wrap_kind}"


RHT_SE_FAULTS = ("skip-enc-idle", "skip-sender-hint", "skip-total-zero")
RHT_SE_ITEMS = [
    (f"hp{int(hp)}-en{int(en)}-sf{int(sf)}-tp{int(tp)}-ir{int(ir)}", (hp, en, sf, tp, ir))
    for hp, en, sf, tp, ir in product((False, True), repeat=5)
]

matrix(HEADER_TRUST, "m142_rht_search_empty_and_wrap", (
    'export const LOCAL_SEARCH_PRIVACY_NOTE =',
    "export function roomSearchEmptyHint(query: string, encrypted: boolean, hasSenderFilter = false): string {",
    "if (!preview) {",
    'const filterHint = hasSenderFilter ? "，或切换回全部发送者" : "";',
    "export function wrapSearchResultIndex(currentIndex: number, delta: -1 | 1, total: number): number {",
    "if (!Number.isFinite(total) || total <= 0) return -1;",
), observable_rows(computed_rows(RHT_SE_ITEMS, _rht_search_empty_model), _rht_search_empty_model, RHT_SE_FAULTS),
    _rht_search_empty_model, RHT_SE_FAULTS, gap=1400)


def _rht_shortcut_filter_model(state, fault):
    has_needle, group_match, desc_match, raw_match, fmt_match, platform = state
    if not has_needle and fault != "skip-empty-needle":
        return f"all_{platform}"
    matched = (
        (group_match and fault != "skip-group-match")
        or (desc_match and fault != "skip-desc-match")
        or (raw_match and fault != "skip-raw-match")
        or (fmt_match and fault != "skip-fmt-match")
    )
    return f"hit_{platform}" if matched else "empty"


RHT_SF_FAULTS = ("skip-empty-needle", "skip-group-match", "skip-desc-match", "skip-raw-match", "skip-fmt-match")
RHT_SF_ITEMS = [
    (f"hn{int(hn)}-gm{int(gm)}-dm{int(dm)}-rm{int(rm)}-fm{int(fm)}-{pl}", (hn, gm, dm, rm, fm, pl))
    for pl in ("mac", "other")
    for hn, gm, dm, rm, fm in product((False, True), repeat=5)
    if (hn and (int(gm) + int(dm) + int(rm) + int(fm)) == 1)
    or (not hn and not gm and not dm and not rm and not fm)
]

matrix(HEADER_TRUST, "m142_rht_shortcut_filter", (
    "export function formatShortcutKeys(keys: string, platform: ShortcutPlatform): string {",
    "export function filterShortcutGroups(",
    "if (!needle) {",
    "const groupMatched = normalizeFilterText(group.title).includes(needle);",
    "|| normalizeFilterText(item.description).includes(needle)",
    "|| normalizeFilterText(item.rawKeys).includes(needle)",
    "|| normalizeFilterText(item.keys).includes(needle)",
), observable_rows(computed_rows(RHT_SF_ITEMS, _rht_shortcut_filter_model), _rht_shortcut_filter_model, RHT_SF_FAULTS),
    _rht_shortcut_filter_model, RHT_SF_FAULTS, gap=1400)


def _rht_recovery_drill_model(state, fault):
    saved, tried, family, has_persisted, has_prop, ts_finite = state
    eff_saved = saved
    eff_tried = (eff_saved or fault == "skip-tried-gate") and tried
    eff_family = (eff_tried or fault == "skip-family-gate") and family
    if eff_family:
        step = "passed"
    elif eff_tried:
        step = "family"
    elif eff_saved:
        step = "try"
    else:
        step = "write"
    has_ts = has_persisted or has_prop or eff_family
    badge = "date" if (step == "passed" and has_ts and ts_finite and fault != "skip-ts-finite") else "pending"
    return f"{step}:{badge}"


RHT_RD_FAULTS = ("skip-tried-gate", "skip-family-gate", "skip-ts-finite")
RHT_RD_ITEMS = [
    (f"s{int(s)}-t{int(t)}-f{int(f)}-hp{int(hp)}-pr{int(pr)}-tf{int(tf)}", (s, t, f, hp, pr, tf))
    for s, t, f, hp, pr, tf in product((False, True), repeat=6)
    if (s or t or f)
    and (hp == pr or (not hp and pr))
]

matrix(HEADER_TRUST, "m142_rht_recovery_drill_fsm", (
    "export function resolveRecoveryDrillState(flags: RecoveryDrillFlags, nowMs = Date.now()): RecoveryDrillStateView {",
    "const effectiveSaved = Boolean(flags.saved);",
    "const effectiveTried = effectiveSaved && Boolean(flags.tried);",
    "const effectiveFamily = effectiveTried && Boolean(flags.family);",
    'const badgeText = passed && passedTimestamp !== null && Number.isFinite(passedTimestamp)',
    '? recoveryPassedDateLabel(passedTimestamp)',
    ': "就差一步";',
), observable_rows(computed_rows(RHT_RD_ITEMS, _rht_recovery_drill_model), _rht_recovery_drill_model, RHT_RD_FAULTS),
    _rht_recovery_drill_model, RHT_RD_FAULTS, gap=900)


def _rht_pinned_summary_model(state, fault):
    sender_ok, excerpt_ok, limit_valid, over_limit = state
    s = "sender" if (sender_ok or fault == "skip-sender-fb") else "default_sender"
    if not excerpt_ok and fault != "skip-excerpt-fb":
        return f"{s}:default_excerpt:no_trunc"
    trunc = "trunc" if (over_limit and fault != "skip-trunc") else "full"
    lim = "clamped" if (limit_valid or fault == "skip-limit-clamp") else "default88"
    return f"{s}:{trunc}:{lim}"


RHT_PS_FAULTS = ("skip-sender-fb", "skip-excerpt-fb", "skip-trunc", "skip-limit-clamp")
RHT_PS_ITEMS = [
    (f"so{int(so)}-eo{int(eo)}-lv{int(lv)}-ol{int(ol)}", (so, eo, lv, ol))
    for so, eo, lv, ol in product((False, True), repeat=4)
]

matrix(HEADER_TRUST, "m142_rht_pinned_summary_bounds", (
    "export function formatPinnedSummary(",
    'const safeSender = sender.replace(/\\s+/gu, " ").trim() || "房间成员";',
    "if (!normalizedExcerpt) {",
    'return { sender: safeSender, excerpt: "已钉住的消息", truncated: false };',
    "const limit = Number.isFinite(maxExcerptLength) ? Math.max(8, Math.floor(maxExcerptLength)) : 88;",
    "if (normalizedExcerpt.length <= limit) {",
), observable_rows(computed_rows(RHT_PS_ITEMS, _rht_pinned_summary_model), _rht_pinned_summary_model, RHT_PS_FAULTS),
    _rht_pinned_summary_model, RHT_PS_FAULTS, gap=700)


# ==============================================================================
# 2. frontend/src/components/RecoveryDrill.tsx
# ==============================================================================

def _rd_comp_model(state, fault):
    saved, tried, family, has_id, has_ts = state
    try_ok = (saved or fault == "skip-mark-tried-guard") and tried
    fam_ok = (try_ok or fault == "skip-mark-family-guard") and family
    persist = "persist" if (fam_ok and has_id and fault != "skip-id-check") else "callback_only" if fam_ok else "none"
    badge = "date" if (fam_ok and has_ts and fault != "skip-badge-date") else "pending"
    return f"{persist}:{badge}"


RD_FAULTS = ("skip-mark-tried-guard", "skip-mark-family-guard", "skip-id-check", "skip-badge-date")
RD_ITEMS = [
    (f"s{int(s)}-t{int(t)}-f{int(f)}-id{int(i)}-ts{int(ts)}", (s, t, f, i, ts))
    for s, t, f, i, ts in product((False, True), repeat=5)
]

matrix(RECOVERY_DRILL, "m142_rd_step_guards_and_badge", (
    'if (step === "passed" && passedAtMs) return recoveryPassedDateLabel(passedAtMs);',
    "if (!identityAddress) { onFamilyConfirmed(); return; }",
    "function markTried() {",
    "if (!saved) return;",
    "function markFamily() {",
    "if (!tried) return;",
), observable_rows(computed_rows(RD_ITEMS, _rd_comp_model), _rd_comp_model, RD_FAULTS),
    _rd_comp_model, RD_FAULTS, gap=2500)


# ==============================================================================
# 3. frontend/src/components/ShortcutHelpModal.tsx
# ==============================================================================

def _shm_model(state, fault):
    is_open, has_query, matched_gt0, target_connected = state
    if is_open:
        body = "groups" if (matched_gt0 and fault != "skip-matched-branch") else "empty"
        cnt = "ratio" if (has_query and fault != "skip-query-count") else "total"
        return f"open:{body}:{cnt}"
    restore = "focus_prev" if (target_connected and fault != "skip-connected-check") else "no_focus"
    return f"closed:{restore}"


SHM_FAULTS = ("skip-matched-branch", "skip-query-count", "skip-connected-check")
SHM_ITEMS = [
    (f"op{int(op)}-hq{int(hq)}-mg{int(mg)}-tc{int(tc)}", (op, hq, mg, tc))
    for op, hq, mg, tc in product((False, True), repeat=4)
]

matrix(SHORTCUT_MODAL, "m142_shm_open_filter_focus", (
    "query.trim() ? `${matched} / ${TOTAL}` : `共 ${TOTAL} 项`",
    "{matched > 0 ? <div className=\"shortcut-help__groups\">",
    ": <ShortcutEmpty onReset={() => setQuery(\"\")} />}",
    "if (target?.isConnected) target.focus({ preventScroll: true });",
), observable_rows(computed_rows(SHM_ITEMS, _shm_model), _shm_model, SHM_FAULTS),
    _shm_model, SHM_FAULTS, gap=1200)


# ==============================================================================
# 4. frontend/src/components/room/E2eeBadge.tsx
# ==============================================================================

def _e2ee_lock_model(state, fault):
    ready, connecting, has_onlock, sealing, reduced_motion, has_draft = state
    label = "ready" if (ready and fault != "skip-ready") else ("connecting" if connecting else "locked")
    if not has_onlock or sealing:
        lock = "blocked"
    elif reduced_motion and fault != "skip-reduced":
        lock = "instant_draft" if has_draft else "instant"
    else:
        lock = "timed_draft" if has_draft else "timed"
    return f"{label}:{lock}"


E2EE_LK_FAULTS = ("skip-ready", "skip-reduced")
E2EE_LK_ITEMS = [
    (f"rd{int(rd)}-cn{int(cn)}-ol{int(ol)}-sl{int(sl)}-rm{int(rm)}-hd{int(hd)}", (rd, cn, ol, sl, rm, hd))
    for rd, cn, ol, sl, rm, hd in product((False, True), repeat=6)
    if (ol and not sl) or (not rd and not cn and not rm and not hd)
]

matrix(E2EE_BADGE, "m142_e2ee_badge_state_and_lock", (
    'if (ready) return "已端到端加密";',
    'if (connecting) return "正在连接加密…";',
    "if (!onLock || sealingRef.current) return;",
    "if (prefersReducedMotion()) {",
    "finishLock();",
    "timerRef.current = window.setTimeout(finishLock, LOCK_EXIT_MS);",
), observable_rows(computed_rows(E2EE_LK_ITEMS, _e2ee_lock_model), _e2ee_lock_model, E2EE_LK_FAULTS),
    _e2ee_lock_model, E2EE_LK_FAULTS, gap=2500)


def _e2ee_cmd_esc_model(state, fault):
    is_open, composing, key229, is_escape, is_room_lock, can_lock = state
    cmd = "begin_lock" if (is_room_lock and can_lock and fault != "skip-can-lock") else "ignore_cmd"
    if not is_open:
        esc = "unbound"
    elif (composing or key229) and fault != "skip-ime":
        esc = "ignore_ime"
    elif is_escape and fault != "skip-esc":
        esc = "close_focus"
    else:
        esc = "stay_open"
    return f"{cmd}:{esc}"


E2EE_CE_FAULTS = ("skip-can-lock", "skip-ime", "skip-esc")
E2EE_CE_ITEMS = [
    (f"op{int(op)}-cm{int(cm)}-k{int(k)}-es{int(es)}-rl{int(rl)}-cl{int(cl)}", (op, cm, k, es, rl, cl))
    for op, cm, k, es, rl, cl in product((False, True), repeat=6)
    if (op or (not cm and not k and not es))
    and (not (cm and k))
]

matrix(E2EE_BADGE, "m142_e2ee_escape_and_command", (
    'if ((detail as { type?: unknown }).type !== "room.lock" || !canLockRef.current) return;',
    "event.preventDefault();",
    "event.stopImmediatePropagation();",
    "beginLockRef.current();",
    'if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;',
    "setOpen(false);",
), observable_rows(computed_rows(E2EE_CE_ITEMS, _e2ee_cmd_esc_model), _e2ee_cmd_esc_model, E2EE_CE_FAULTS),
    _e2ee_cmd_esc_model, E2EE_CE_FAULTS, gap=900)


# ==============================================================================
# 5. frontend/src/components/room/PinnedBar.tsx
# ==============================================================================

def _pb_model(state, fault):
    blank_sender, blank_excerpt, over_limit = state
    s = "fallback_sender" if (blank_sender and fault != "skip-sender-fb") else "raw_sender"
    if blank_excerpt and fault != "skip-excerpt-fb":
        return f"{s}:default_excerpt"
    return f"{s}:trunc" if (over_limit and fault != "skip-trunc") else f"{s}:full"


PB_FAULTS = ("skip-sender-fb", "skip-excerpt-fb", "skip-trunc")
PB_ITEMS = [
    (f"bs{int(bs)}-be{int(be)}-ol{int(ol)}", (bs, be, ol))
    for bs, be, ol in product((False, True), repeat=3)
    if not (be and ol)
]

matrix(PINNED_BAR, "m142_pb_summary_dispatch", (
    "export function PinnedBar({ sender, excerpt, onJump, onUnpin }: {",
    "const summary = formatPinnedSummary(sender, excerpt);",
    "role=\"region\"",
    "PINNED_BAR_TAG",
    "onClick={onUnpin}",
), observable_rows(computed_rows(PB_ITEMS, _pb_model), _pb_model, PB_FAULTS),
    _pb_model, PB_FAULTS, gap=700)


# ==============================================================================
# 6. frontend/src/components/room/RoomHeader.tsx
# ==============================================================================

def _rh_quiet_model(state, fault):
    quiet_active, is_sentinel, composing, key229, is_escape, pending_gt0 = state
    if (composing or key229) and fault != "skip-ime":
        key_res = "ignore_ime"
    elif is_escape and fault != "skip-esc":
        key_res = "close_menu"
    else:
        key_res = "noop"
    mode = "none" if not quiet_active else ("until_open" if (is_sentinel and fault != "skip-sentinel") else "timed")
    dot = "dot" if (pending_gt0 and fault != "skip-pending-dot") else "clean"
    return f"{key_res}:{mode}:{dot}"


RH_FAULTS = ("skip-ime", "skip-esc", "skip-sentinel", "skip-pending-dot")
RH_ITEMS = [
    (f"qa{int(qa)}-sn{int(sn)}-cm{int(cm)}-k{int(k)}-es{int(es)}-pg{int(pg)}", (qa, sn, cm, k, es, pg))
    for qa, sn, cm, k, es, pg in product((False, True), repeat=6)
    if (qa or not sn) and not (cm and k)
]

matrix(ROOM_HEADER, "m142_rh_quiet_menu_and_actions", (
    "const quietActive = isRoomQuietActive(quietUntil, Date.now());",
    "if (event.isComposing || event.keyCode === 229) return;",
    'if (event.key === "Escape") setQuietMenuOpen(false);',
    "quietActive && quietUntil !== ROOM_QUIET_UNTIL_OPEN_SENTINEL",
    "quietActive && quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL",
    "{pending > 0 && <span className=\"wb-room-more__dot\"",
), observable_rows(computed_rows(RH_ITEMS, _rh_quiet_model), _rh_quiet_model, RH_FAULTS),
    _rh_quiet_model, RH_FAULTS, gap=3200)


# ==============================================================================
# 7. frontend/src/components/room/RoomMembersDrawer.tsx
# ==============================================================================

def _rmd_assistant_model(state, fault):
    paused, pending, work_state, has_on_mention = state
    if paused and fault != "skip-paused":
        tone = "paused"
    elif work_state == "needs_review":
        tone = "ok"
    elif work_state == "blocked":
        tone = "warn"
    else:
        tone = "neutral"
    can_mention = (not paused and not pending and has_on_mention) and fault != "skip-mention-gate"
    return f"{tone}:m{int(can_mention)}"


RMD_A_FAULTS = ("skip-paused", "skip-mention-gate")
RMD_A_ITEMS = [
    (f"pa{int(pa)}-pe{int(pe)}-{ws}-om{int(om)}", (pa, pe, ws, om))
    for pa, pe, om in product((False, True), repeat=3)
    for ws in ("working", "blocked", "needs_review", "idle")
]

matrix(MEMBERS_DRAWER, "m142_rmd_assistant_work_view", (
    "export function assistantWorkTone(workState: SeatWorkState, paused: boolean): AssistantWorkTone {",
    'if (paused) return "paused";',
    'if (workState === "needs_review") return "ok";',
    'if (workState === "blocked") return "warn";',
    "export function canMentionAssistant(assistant: Pick<RoomDrawerAssistant, \"paused\" | \"pending\">): boolean {",
    "return !assistant.paused && !assistant.pending;",
), observable_rows(computed_rows(RMD_A_ITEMS, _rmd_assistant_model), _rmd_assistant_model, RMD_A_FAULTS),
    _rmd_assistant_model, RMD_A_FAULTS, gap=700)


def _rmd_drawer_model(state, fault):
    is_open, online_gt0, attn_gt0, pending_gt0, paused_gt0, confirming = state
    if not is_open and fault != "skip-open-gate":
        return "hidden"
    has_pills = (online_gt0 or attn_gt0 or pending_gt0 or paused_gt0) and fault != "skip-pills-gate"
    view = "confirm" if confirming else "actions"
    return f"p{int(has_pills)}:{view}"


RMD_D_FAULTS = ("skip-open-gate", "skip-pills-gate")
RMD_D_ITEMS = [
    (f"op{int(op)}-on{int(on)}-at{int(at)}-pe{int(pe)}-pa{int(pa)}-cf{int(cf)}", (op, on, at, pe, pa, cf))
    for op, on, at, pe, pa, cf in product((False, True), repeat=6)
    if (op and (int(on) + int(at) + int(pe) + int(pa)) <= 1)
    or (not op and not on and not at and not pe and not pa)
]

matrix(MEMBERS_DRAWER, "m142_rmd_drawer_pills_and_confirm", (
    "if (!open) return null;",
    "const confirming = confirmingId === assistant.id;",
    "if (!(counts.onlineHumans > 0 || counts.needsAttention > 0 || counts.pendingEntry > 0 || counts.paused > 0)) {",
    "return null;",
), observable_rows(computed_rows(RMD_D_ITEMS, _rmd_drawer_model), _rmd_drawer_model, RMD_D_FAULTS),
    _rmd_drawer_model, RMD_D_FAULTS, gap=5200)


# ==============================================================================
# 8. frontend/src/components/room/RoomSearch.tsx
# ==============================================================================

def _rs_empty_model(state, fault):
    show, encrypted, has_query, submitted_match, searching, has_err, empty = state
    if not show and fault != "skip-show-gate":
        return "hidden"
    ran = (has_query if encrypted else (submitted_match and has_query)) or fault == "skip-ran-gate"
    show_empty = ran and not searching and not has_err and empty
    return "empty" if show_empty else "non_empty"


RS_E_FAULTS = ("skip-show-gate", "skip-ran-gate")
RS_E_ITEMS = [
    (f"sh{int(sh)}-en{int(en)}-hq{int(hq)}-sm{int(sm)}-sr{int(sr)}-er{int(er)}-em{int(em)}", (sh, en, hq, sm, sr, er, em))
    for sh, en, hq, sm, sr, er, em in product((False, True), repeat=7)
    if (sh or (not en and not hq and not sm and not sr and not er and not em))
    and (not encrypted_skip if False else True)
    and (not sr and not er and em or (sh and en and hq and sm))
]

matrix(ROOM_SEARCH, "m142_rs_search_ran_and_empty", (
    "if (!search.showSearch) return null;",
    "const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);",
    "const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;",
    'data-search-scope={encrypted ? "local-only" : "room"}',
), observable_rows(computed_rows(RS_E_ITEMS, _rs_empty_model), _rs_empty_model, RS_E_FAULTS),
    _rs_empty_model, RS_E_FAULTS, gap=3200)


def _rs_key_nav_model(state, fault):
    composing, key229, key, has_results, shift = state
    if (composing or key229) and fault != "skip-ime":
        return "ignore_ime"
    if key == "Escape":
        return "close"
    if key == "Enter" and has_results:
        return "prev_result" if (shift and fault != "skip-shift") else "next_result"
    if key == "ArrowDown" and has_results:
        return "focus_first"
    if key == "ArrowUp" and has_results:
        return "focus_last"
    return "noop"


RS_K_FAULTS = ("skip-ime", "skip-shift")
RS_K_ITEMS = [
    (f"cm{int(cm)}-k{int(k)}-{key}-hr{int(hr)}-sh{int(sh)}", (cm, k, key, hr, sh))
    for cm, k, hr, sh in product((False, True), repeat=4)
    for key in ("Escape", "Enter", "ArrowDown", "ArrowUp")
    if not (cm and k)
    and (key == "Enter" or not sh)
]

matrix(ROOM_SEARCH, "m142_rs_key_navigation", (
    "function onInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {",
    "if (event.nativeEvent.isComposing || event.keyCode === 229) return;",
    'if (event.key === "Escape") {',
    'if (event.key === "Enter" && search.searchResults.length > 0) {',
    "stepResult(event.shiftKey ? -1 : 1);",
    'if (event.key === "ArrowDown" && search.searchResults.length > 0) {',
    '} else if (event.key === "ArrowUp" && search.searchResults.length > 0) {',
), observable_rows(computed_rows(RS_K_ITEMS, _rs_key_nav_model), _rs_key_nav_model, RS_K_FAULTS),
    _rs_key_nav_model, RS_K_FAULTS, gap=600)


# ==============================================================================
# 9. frontend/src/lib/domain/messageStreamPresence.ts (Wave 195C)
# ==============================================================================

def _msp_dedupe_model(state, fault):
    cand_has_id, prio_cmp, time_newer, is_idle = state
    if not cand_has_id and fault != "skip-empty-id":
        return "skip"
    if prio_cmp == "higher" and fault != "skip-prio-higher":
        replace = True
    elif prio_cmp == "lower" and fault != "skip-prio-lower":
        replace = False
    else:
        replace = time_newer
    vis = "hidden_idle" if (is_idle and fault != "skip-hide-idle") else "active"
    return f"r{int(replace)}:{vis}"


MSP_DD_FAULTS = ("skip-empty-id", "skip-prio-higher", "skip-prio-lower", "skip-hide-idle")
MSP_DD_ITEMS = [
    (f"id{int(i)}-{pc}-tn{int(tn)}-il{int(il)}", (i, pc, tn, il))
    for i, tn, il in product((False, True), repeat=3)
    for pc in ("higher", "equal", "lower")
    if (i or (pc == "equal" and not tn and not il))
]

matrix(STREAM_PRESENCE, "m142_msp_presence_dedupe_rank", (
    "function shouldReplaceDuplicate(existing: NormalizedPresenceEntry, candidate: NormalizedPresenceEntry): boolean {",
    "if (priorityDiff < 0) return true;",
    "if (priorityDiff > 0) return false;",
    "return candidate.updatedAtMs > existing.updatedAtMs;",
    "if (!seatId) continue;",
    'if (entry.phase !== "idle") active.push(entry);',
), observable_rows(computed_rows(MSP_DD_ITEMS, _msp_dedupe_model), _msp_dedupe_model, MSP_DD_FAULTS),
    _msp_dedupe_model, MSP_DD_FAULTS, gap=1400)


def _msp_attachment_model(state, fault):
    is_patch, is_image, is_pdf, is_doc, size_valid, ge_threshold = state
    if is_patch and fault != "skip-patch":
        kind = "code_patch"
    elif is_image and fault != "skip-image":
        kind = "image"
    elif is_pdf and fault != "skip-pdf":
        kind = "pdf"
    elif is_doc and fault != "skip-doc":
        kind = "document"
    else:
        kind = "file"
    hint = "chunked" if (size_valid and ge_threshold and fault != "skip-chunk-hint") else "none"
    return f"{kind}:{hint}"


MSP_AT_FAULTS = ("skip-patch", "skip-image", "skip-pdf", "skip-doc", "skip-chunk-hint")
MSP_AT_ITEMS = [
    (f"p{int(p)}-i{int(i)}-df{int(df)}-dc{int(dc)}-sv{int(sv)}-gt{int(gt)}", (p, i, df, dc, sv, gt))
    for p, i, df, dc, sv, gt in product((False, True), repeat=6)
    if (int(p) + int(i) + int(df) + int(dc)) <= 1
    and (sv or not gt)
]

matrix(STREAM_PRESENCE, "m142_msp_attachment_classify", (
    "export function classifySafeAttachmentType(fileName: unknown, mimeType: unknown): {",
    'if (safeName.endsWith(".diff") || safeName.endsWith(".patch")) {',
    'if (safeMime.startsWith("image/") || /\\.(?:png|jpe?g|gif|webp|avif)$/u.test(safeName)) {',
    'if (safeMime === "application/pdf" || safeName.endsWith(".pdf")) {',
    'if (safeMime.startsWith("text/") || /\\.(?:md|txt|json|csv|log)$/u.test(safeName)) {',
    "export function formatChunkedAttachmentHint(",
    "return byteSize >= threshold ? ATTACHMENT_CHUNKED_HINT : null;",
), observable_rows(computed_rows(MSP_AT_ITEMS, _msp_attachment_model), _msp_attachment_model, MSP_AT_FAULTS),
    _msp_attachment_model, MSP_AT_FAULTS, gap=900)


def _msp_stall_model(state, fault):
    elapsed_valid, tier, has_hint = state
    if not elapsed_valid and fault != "skip-invalid-elapsed":
        eff = "brief"
    else:
        eff = tier
    if eff == "extended":
        return f"switch:{int(has_hint)}" if fault != "skip-extended" else f"retry:{int(has_hint)}"
    if eff == "moderate":
        return f"retry:{int(has_hint)}" if fault != "skip-moderate" else f"continue:{int(has_hint)}"
    return f"continue:{int(has_hint)}"


MSP_ST_FAULTS = ("skip-invalid-elapsed", "skip-extended", "skip-moderate")
MSP_ST_ITEMS = [
    (f"ev{int(ev)}-{tr}-hh{int(hh)}", (ev, tr, hh))
    for ev, hh in product((False, True), repeat=2)
    for tr in ("brief", "moderate", "extended")
]

matrix(STREAM_PRESENCE, "m142_msp_stall_recovery_tiers", (
    "export const STALL_RECOVERY_THRESHOLDS_MS = {",
    "export function classifyStallRecovery(elapsedMs: unknown, blockerHint?: unknown): StallRecoveryAdvice {",
    "if (duration >= STALL_RECOVERY_THRESHOLDS_MS.extended) {",
    'primaryAction: "switch",',
    "if (duration >= STALL_RECOVERY_THRESHOLDS_MS.moderate) {",
    'primaryAction: "retry",',
    'primaryAction: "continue",',
), observable_rows(computed_rows(MSP_ST_ITEMS, _msp_stall_model), _msp_stall_model, MSP_ST_FAULTS),
    _msp_stall_model, MSP_ST_FAULTS, gap=1200)


def _msp_checklist_reassurance_model(state, fault):
    ready, count_one, total_zero, status = state
    title = "ok" if (ready and fault != "skip-ready") else "pending"
    unit = "one" if (count_one and fault != "skip-one-unit") else "many"
    pct = "zero" if (total_zero and fault != "skip-zero-guard") else ("full" if status == "done" else "zero")
    bucket = status if (status in ("done", "needs_review") or fault != "skip-doing-default") else "done"
    return f"{title}:{unit}:{pct}:{bucket}"


MSP_CR_FAULTS = ("skip-ready", "skip-one-unit", "skip-zero-guard", "skip-doing-default")
MSP_CR_ITEMS = [
    (f"rd{int(rd)}-co{int(co)}-tz{int(tz)}-{st}", (rd, co, tz, st))
    for rd, co, tz in product((False, True), repeat=3)
    for st in ("done", "needs_review", "doing")
]

matrix(STREAM_PRESENCE, "m142_msp_reassurance_and_checklist", (
    'const title = ready ? "已加密核对通过" : "还没核对完";',
    'const countLabel = `这间房只有 ${count} ${count === 1 ? "个人" : "个人/助手"}能解开。`;',
    'if (item.status === "done") done += 1;',
    'else if (item.status === "needs_review") needsReview += 1;',
    "else doing += 1;",
    "const percent = total === 0 ? 0 : Math.min(100, Math.max(0, Math.round((done / total) * 100)));",
), observable_rows(computed_rows(MSP_CR_ITEMS, _msp_checklist_reassurance_model), _msp_checklist_reassurance_model, MSP_CR_FAULTS),
    _msp_checklist_reassurance_model, MSP_CR_FAULTS, gap=1400)


def _msp_mobile_cycle_model(state, fault):
    has_id, completed, duplicate, all_deferred, next_fills = state
    if (not has_id or completed or duplicate) and fault != "skip-filter":
        return "filtered_out"
    if all_deferred and fault != "skip-cycle-reset":
        return "reset_to_first"
    return "clear_next" if (next_fills and fault != "skip-next-clear") else "append_deferred"


MSP_MC_FAULTS = ("skip-filter", "skip-cycle-reset", "skip-next-clear")
MSP_MC_ITEMS = [
    (f"hi{int(hi)}-cp{int(cp)}-dp{int(dp)}-ad{int(ad)}-nf{int(nf)}", (hi, cp, dp, ad, nf))
    for hi, cp, dp, ad, nf in product((False, True), repeat=5)
]

matrix(STREAM_PRESENCE, "m142_msp_mobile_command_cycle", (
    "if (!action || typeof action.id !== \"string\" || !action.id) continue;",
    "if (completedSet.has(action.id) || seen.has(action.id)) continue;",
    "const cycleResetNeeded = !firstOpen;",
    "const active = firstOpen ?? visible[0];",
    "nextDeferredIds: nextDeferredIds.length >= visible.length ? [] : nextDeferredIds,",
), observable_rows(computed_rows(MSP_MC_ITEMS, _msp_mobile_cycle_model), _msp_mobile_cycle_model, MSP_MC_FAULTS),
    _msp_mobile_cycle_model, MSP_MC_FAULTS, gap=1200)


# ==============================================================================
# 10. frontend/src/components/room/AssistantStatusStrip.tsx
# ==============================================================================

def _ass_model(state, fault):
    has_badge, is_locking, badge_ready, lanes_gt0, review_artifact = state
    locked = has_badge and (is_locking or not badge_ready)
    if lanes_gt0 and fault != "skip-lanes":
        return "lanes_focus" if review_artifact else "lanes_plain"
    if locked and fault != "skip-locked-strip":
        return "strip_locked"
    return "strip_open"


ASS_FAULTS = ("skip-lanes", "skip-locked-strip")
ASS_ITEMS = [
    (f"hb{int(hb)}-lk{int(lk)}-br{int(br)}-lg{int(lg)}-ra{int(ra)}", (hb, lk, br, lg, ra))
    for hb, lk, br, lg, ra in product((False, True), repeat=5)
    if (hb or (not lk and not br))
    and (lg or not ra)
]

matrix(STATUS_STRIP, "m142_ass_access_and_lanes", (
    "function encryptedSummariesLocked(doc: Document): boolean {",
    "if (!badge) return false;",
    'return doc.body.classList.contains("parlor-room-locking") || badge.getAttribute("data-state") !== "ready";',
    "if (lanes.length > 0) {",
    'if (!roomId || lane.workState !== "review" || !lane.artifactRef) return;',
), observable_rows(computed_rows(ASS_ITEMS, _ass_model), _ass_model, ASS_FAULTS),
    _ass_model, ASS_FAULTS, gap=6100)


# ==============================================================================
# 11. frontend/src/components/room/EncryptedAttachmentMessage.tsx
# ==============================================================================

def _eam_model(state, fault):
    has_stored, parsed_ok, in_file_list, room_match, id_match, has_chunk_hint = state
    if not has_stored and not parsed_ok and fault != "skip-null-gate":
        return "render_null"
    focus_ok = (not in_file_list and room_match and id_match) and fault != "skip-focus-guard"
    return f"card:f{int(focus_ok)}:c{int(has_chunk_hint)}"


EAM_FAULTS = ("skip-null-gate", "skip-focus-guard")
EAM_ITEMS = [
    (f"hs{int(hs)}-po{int(po)}-fl{int(fl)}-rm{int(rm)}-im{int(im)}-ch{int(ch)}", (hs, po, fl, rm, im, ch))
    for hs, po, fl, rm, im, ch in product((False, True), repeat=6)
    if (hs or not po)
    and ((hs or po) or (not fl and not rm and not im and not ch))
]

matrix(ATT_MESSAGE, "m142_eam_resolve_and_focus", (
    "export function resolveAttachment(message: DisplayMessage): XmtpAttachmentTransfer | null {",
    "if (stored) return stored;",
    'return parsed.kind === "attachment" ? parsed.message.attachment : null;',
    "if (!attachment || inFileList) return undefined;",
    "if (detail?.roomId !== message.room_id || detail.attachmentId !== attachment.id) return;",
    "if (!attachment) return null;",
), observable_rows(computed_rows(EAM_ITEMS, _eam_model), _eam_model, EAM_FAULTS),
    _eam_model, EAM_FAULTS, gap=1000)


# ==============================================================================
# 12. frontend/src/components/room/EncryptedAttachmentPreview.tsx
# ==============================================================================

def _eap_chunk_model(state, fault):
    is_open, has_manifest, conflicted, rec_ge_total, aborted = state
    if not is_open and fault != "skip-open-reset":
        return "idle"
    if has_manifest:
        if conflicted and fault != "skip-conflict":
            return "error_incomplete"
        if rec_ge_total and fault != "skip-assemble-gate":
            return "decrypt_chunks"
        return "receiving"
    return "cancelled" if (aborted and fault != "skip-abort") else "decrypt_single"


EAP_CH_FAULTS = ("skip-open-reset", "skip-conflict", "skip-assemble-gate", "skip-abort")
EAP_CH_ITEMS = [
    (f"op{int(op)}-hm{int(hm)}-cf{int(cf)}-rg{int(rg)}-ab{int(ab)}", (op, hm, cf, rg, ab))
    for op, hm, cf, rg, ab in product((False, True), repeat=5)
]

matrix(ATT_PREVIEW, "m142_eap_chunk_reception_fsm", (
    "if (!open) {",
    'setState({ kind: "idle" });',
    'error.code === "aborted"',
    "if (reception.conflicted) {",
    "if (reception.receivedCount >= manifest.chunkCount) {",
    "assembleChunked(manifest);",
), observable_rows(computed_rows(EAP_CH_ITEMS, _eap_chunk_model), _eap_chunk_model, EAP_CH_FAULTS),
    _eap_chunk_model, EAP_CH_FAULTS, gap=1600)


def _eap_layout_add_model(state, fault):
    layout, narrow, add_result = state
    use_sheet = (layout == "sheet") or (layout == "auto" and narrow and fault != "skip-auto-narrow")
    if add_result == "false" and fault != "skip-add-false":
        st = "failed"
    elif add_result == "existing":
        st = "existing"
    elif add_result == "added":
        st = "added"
    else:
        st = "failed"
    return f"{'sheet' if use_sheet else 'modal'}:{st}"


EAP_LA_FAULTS = ("skip-auto-narrow", "skip-add-false")
EAP_LA_ITEMS = [
    (f"{ly}-n{int(n)}-{ar}", (ly, n, ar))
    for ly in ("auto", "modal", "sheet")
    for n in (False, True)
    for ar in ("false", "existing", "added", "throw")
]

matrix(ATT_PREVIEW, "m142_eap_layout_and_generic_add", (
    "const result = await onAddToChecklist(draft);",
    "if (result === false) {",
    'setState("failed");',
    "setState(result.state);",
    'const useSheet = layout === "sheet" || (layout === "auto" && narrow);',
), observable_rows(computed_rows(EAP_LA_ITEMS, _eap_layout_add_model), _eap_layout_add_model, EAP_LA_FAULTS),
    _eap_layout_add_model, EAP_LA_FAULTS, gap=5200)


# ==============================================================================
# 13. frontend/src/components/room/MobileCommandDeck.tsx
# ==============================================================================

def _mcd_model(state, fault):
    visible_gt0, total_gt1, has_secondary, all_deferred = state
    if not visible_gt0 and fault != "skip-empty-null":
        return "null"
    footer = (has_secondary or total_gt1) and fault != "skip-footer-cond"
    cyc = "reset_deferred" if (all_deferred and fault != "skip-cycle-reset") else "keep_deferred"
    return f"f{int(footer)}:{cyc}"


MCD_FAULTS = ("skip-empty-null", "skip-footer-cond", "skip-cycle-reset")
MCD_ITEMS = [
    (f"v{int(v)}-t{int(t)}-s{int(s)}-ad{int(ad)}", (v, t, s, ad))
    for v, t, s, ad in product((False, True), repeat=4)
    if (v or (not t and not s and not ad))
]

matrix(MOBILE_DECK, "m142_mcd_deck_visibility", (
    "const completedCycle = visibleActions.length > 0 && !firstOpen;",
    "if (visibleActions.length === 0) return null;",
    "const queued = total > 1;",
    "const hasFooter = Boolean(active.secondary) || queued;",
), observable_rows(computed_rows(MCD_ITEMS, _mcd_model), _mcd_model, MCD_FAULTS),
    _mcd_model, MCD_FAULTS, gap=600)


# ==============================================================================
# 14. frontend/src/components/room/ReassuranceCard.tsx
# ==============================================================================

def _rc_model(state, fault):
    ready, has_value, len_gt4 = state
    if not has_value and fault != "skip-empty":
        preview = "empty_text"
    elif not len_gt4 and fault != "skip-short-hide":
        preview = "hidden_short"
    else:
        preview = "truncated_4_4"
    tone = "ready" if (ready and fault != "skip-ready-class") else "pending"
    return f"{tone}:{preview}"


RC_FAULTS = ("skip-empty", "skip-short-hide", "skip-ready-class")
RC_ITEMS = [
    (f"rd{int(rd)}-hv{int(hv)}-lg{int(lg)}", (rd, hv, lg))
    for rd, hv, lg in product((False, True), repeat=3)
    if hv or not lg
]

matrix(REASSURANCE, "m142_rc_card_and_id_preview", (
    "const summary = formatReassuranceSummary(ready, members.length);",
    'className={`wb-reassurance${ready ? " wb-reassurance--ready" : " wb-reassurance--pending"}`}',
    "export function identifierPreview(value: string | null | undefined, emptyText: string): string {",
    "if (!compact) return emptyText;",
    'if (chars.length <= 4) return "已生成，完整值不展示";',
), observable_rows(computed_rows(RC_ITEMS, _rc_model), _rc_model, RC_FAULTS),
    _rc_model, RC_FAULTS, gap=2200)


# ==============================================================================
# 15. frontend/src/components/room/RoomChecklistCard.tsx
# ==============================================================================

def _rcc_model(state, fault):
    card_state, legacy_gt0, sync_failed, composing, key229 = state
    if card_state in ("unavailable", "loading") and fault != "skip-unavail-gate":
        return "null"
    if card_state == "locked":
        return "locked_view"
    sync = "legacy_sync" if (legacy_gt0 and fault != "skip-legacy-banner") else ("failed_banner" if sync_failed else "clean")
    ime = "ignore_ime" if ((composing or key229) and fault != "skip-ime") else "submit_ok"
    return f"{sync}:{ime}"


RCC_FAULTS = ("skip-unavail-gate", "skip-legacy-banner", "skip-ime")
RCC_ITEMS = [
    (f"{cs}-lg{int(lg)}-sf{int(sf)}-cm{int(cm)}-k{int(k)}", (cs, lg, sf, cm, k))
    for cs in ("unavailable", "loading", "locked", "ready")
    for lg, sf, cm, k in product((False, True), repeat=4)
    if not (cm and k)
    and (cs == "ready" or (not lg and not sf and not cm and not k))
]

matrix(CHECKLIST_CARD, "m142_rcc_state_and_ime_guard", (
    "if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {",
    'if (checklist.state === "unavailable" || checklist.state === "loading") return null;',
    'const locked = checklist.state === "locked";',
    '(checklist.legacyCount > 0 || checklist.syncState === "failed")',
), observable_rows(computed_rows(RCC_ITEMS, _rcc_model), _rcc_model, RCC_FAULTS),
    _rcc_model, RCC_FAULTS, gap=3000)


# ==============================================================================
# 16. frontend/src/components/room/StalledRecoveryCard.tsx
# ==============================================================================

def _src_model(state, fault):
    primary, has_error = state
    err = "alert" if (has_error and fault != "skip-error-alert") else "none"
    btn = primary if fault != "skip-primary-variant" else "secondary"
    return f"{btn}:{err}"


SRC_FAULTS = ("skip-error-alert", "skip-primary-variant")
SRC_ITEMS = [
    (f"{pr}-he{int(he)}", (pr, he))
    for pr in ("continue", "retry", "switch")
    for he in (False, True)
]

matrix(STALLED_CARD, "m142_src_advice_and_error", (
    "const advice = classifyStallRecovery(elapsedMs ?? 0, lane.blockerHint);",
    "{error ? (",
    'role="alert"',
    'variant={advice.primaryAction === "continue" ? "primary" : "secondary"}',
    'variant={advice.primaryAction === "retry" ? "primary" : "secondary"}',
    'variant={advice.primaryAction === "switch" ? "primary" : "secondary"}',
), observable_rows(computed_rows(SRC_ITEMS, _src_model), _src_model, SRC_FAULTS),
    _src_model, SRC_FAULTS, gap=1200)


# ==============================================================================
# 17. Extended Wave 194C & 195C domain/component contracts
# ==============================================================================

def _rht_sort_rank_model(state, fault):
    paused, pending, work_state = state
    if paused and fault != "skip-paused":
        return "rank_5_paused"
    if pending and fault != "skip-pending":
        return "rank_4_pending"
    if work_state == "blocked" and fault != "skip-blocked":
        return "rank_0_blocked"
    if work_state == "needs_review" and fault != "skip-review":
        return "rank_1_review"
    if work_state == "working" and fault != "skip-working":
        return "rank_2_working"
    return "rank_3_idle"


RHT_SR_FAULTS = ("skip-paused", "skip-pending", "skip-blocked", "skip-review", "skip-working")
RHT_SR_ITEMS = [
    (f"pa{int(pa)}-pe{int(pe)}-{ws}", (pa, pe, ws))
    for pa, pe in product((False, True), repeat=2)
    for ws in ("blocked", "needs_review", "working", "idle")
]

matrix(HEADER_TRUST, "m142_rht_assistant_sort_rank", (
    "function assistantSortRank(a: MemberAssistantLike): number {",
    "if (a.paused) return 5;",
    "if (a.pending) return 4;",
    'case "blocked": return 0;',
    'case "needs_review": return 1;',
    'case "working": return 2;',
    'case "idle":',
    "return 3;",
), observable_rows(computed_rows(RHT_SR_ITEMS, _rht_sort_rank_model), _rht_sort_rank_model, RHT_SR_FAULTS),
    _rht_sort_rank_model, RHT_SR_FAULTS, gap=600)


def _rht_member_summary_model(state, fault):
    has_working, has_attn, has_pending = state
    parts = ["base"]
    if has_working and fault != "skip-working":
        parts.append("work")
    if has_attn and fault != "skip-attn":
        parts.append("attn")
    if has_pending and fault != "skip-pending":
        parts.append("pend")
    return ":".join(parts)


RHT_MS_FAULTS = ("skip-working", "skip-attn", "skip-pending")
RHT_MS_ITEMS = [
    (f"w{int(w)}-a{int(a)}-p{int(p)}", (w, a, p))
    for w, a, p in product((False, True), repeat=3)
]

matrix(HEADER_TRUST, "m142_rht_member_summary_line", (
    "export function formatMembersSummaryLine(counts: Pick<",
    "if (counts.working > 0) parts.push(`${counts.working} 位正在干活`);",
    "if (counts.needsAttention > 0) parts.push(`${counts.needsAttention} 件等你处理`);",
    "if (counts.pendingEntry > 0) parts.push(`${counts.pendingEntry} 位待入房`);",
    'return parts.join(" · ");',
), observable_rows(computed_rows(RHT_MS_ITEMS, _rht_member_summary_model), _rht_member_summary_model, RHT_MS_FAULTS),
    _rht_member_summary_model, RHT_MS_FAULTS, gap=600)


def _rht_coverage_text_model(state, fault):
    has_range, count_gt0, same_day = state
    if (not has_range or not count_gt0) and fault != "skip-empty":
        return "empty_coverage"
    return "single_day" if (same_day and fault != "skip-same-day") else "date_span"


RHT_CT_FAULTS = ("skip-empty", "skip-same-day")
RHT_CT_ITEMS = [
    (f"hr{int(hr)}-cg{int(cg)}-sd{int(sd)}", (hr, cg, sd))
    for hr, cg, sd in product((False, True), repeat=3)
    if (hr and cg) or not sd
]

matrix(HEADER_TRUST, "m142_rht_search_coverage_text", (
    "export function roomSearchCoverageText(",
    "if (!range || range.count <= 0) {",
    "const dates = oldest === newest ? oldest : `${oldest} 至 ${newest}`;",
    "LOCAL_SEARCH_PRIVACY_NOTE",
), observable_rows(computed_rows(RHT_CT_ITEMS, _rht_coverage_text_model), _rht_coverage_text_model, RHT_CT_FAULTS),
    _rht_coverage_text_model, RHT_CT_FAULTS, gap=600)


def _rht_platform_redact_model(state, fault):
    hint_is_mac, val_empty, len_gt12 = state
    plat = "mac" if (hint_is_mac and fault != "skip-mac-re") else "other"
    if val_empty and fault != "skip-empty-val":
        red = "fallback"
    elif len_gt12 and fault != "skip-truncate":
        red = "truncated_6_4"
    else:
        red = "raw"
    return f"{plat}:{red}"


RHT_PR_FAULTS = ("skip-mac-re", "skip-empty-val", "skip-truncate")
RHT_PR_ITEMS = [
    (f"hm{int(hm)}-ve{int(ve)}-lg{int(lg)}", (hm, ve, lg))
    for hm, ve, lg in product((False, True), repeat=3)
    if not (ve and lg)
]

matrix(HEADER_TRUST, "m142_rht_shortcut_platform_and_redact", (
    "export function redactIdentifierPreview(value: string | null | undefined, emptyFallback = \"尚未生成\"): string {",
    "if (!trimmed) return emptyFallback;",
    "if (trimmed.length <= 12) return trimmed;",
    "return `${trimmed.slice(0, 6)}…${trimmed.slice(-4)}`;",
    "export function detectShortcutPlatform(hint?: string | null): \"mac\" | \"other\" {",
    "if (/(mac|iphone|ipad|ipod|darwin)/u.test(source)) return \"mac\";",
), observable_rows(computed_rows(RHT_PR_ITEMS, _rht_platform_redact_model), _rht_platform_redact_model, RHT_PR_FAULTS),
    _rht_platform_redact_model, RHT_PR_FAULTS, gap=5500)


def _msp_sanitize_phase_model(state, fault):
    is_str, has_content, stalled, alias_known = state
    txt = "cleaned" if (is_str and has_content and fault != "skip-clean") else "fallback"
    if stalled and fault != "skip-stalled":
        ph = "stalled"
    elif alias_known and fault != "skip-alias":
        ph = "mapped"
    else:
        ph = "idle"
    return f"{txt}:{ph}"


MSP_SP_FAULTS = ("skip-clean", "skip-stalled", "skip-alias")
MSP_SP_ITEMS = [
    (f"is{int(i)}-hc{int(hc)}-st{int(st)}-ak{int(ak)}", (i, hc, st, ak))
    for i, hc, st, ak in product((False, True), repeat=4)
    if i or not hc
]

matrix(STREAM_PRESENCE, "m142_msp_sanitize_and_phase", (
    "export function sanitizePresenceText(input: unknown, fallback = \"\", maxLength = 120): string {",
    "if (typeof input !== \"string\") return fallback;",
    "if (!cleaned) return fallback;",
    "export function normalizePresencePhase(raw: unknown): PresencePhase {",
    "if (Object.prototype.hasOwnProperty.call(INTERNAL_CODE_ALIAS_MAP, key)) {",
    "export function mapWorkstreamStateToPresencePhase(workState: string, stalled = false): PresencePhase {",
    'if (stalled) return "stalled";',
), observable_rows(computed_rows(MSP_SP_ITEMS, _msp_sanitize_phase_model), _msp_sanitize_phase_model, MSP_SP_FAULTS),
    _msp_sanitize_phase_model, MSP_SP_FAULTS, gap=900)


def _msp_size_filename_model(state, fault):
    size_valid, size_unit, name_is_str, name_dot_only = state
    if not size_valid and fault != "skip-size-invalid":
        sz = "unknown"
    else:
        sz = size_unit
    if (not name_is_str or name_dot_only) and fault != "skip-name-fb":
        fn = "fallback"
    else:
        fn = "sanitized"
    return f"{sz}:{fn}"


MSP_SF_FAULTS = ("skip-size-invalid", "skip-name-fb")
MSP_SF_ITEMS = [
    (f"sv{int(sv)}-{su}-ns{int(ns)}-nd{int(nd)}", (sv, su, ns, nd))
    for sv, ns, nd in product((False, True), repeat=3)
    for su in ("B", "KB", "MB", "GB")
    if (sv or su == "B")
    and (ns or not nd)
]

matrix(STREAM_PRESENCE, "m142_msp_format_size_and_filename", (
    "export function formatSafeAttachmentSize(byteSize: unknown): string {",
    'return "大小未知";',
    "if (bytes < 1024) return `${bytes} B`;",
    "if (bytes < 1024 * 1024) {",
    "if (bytes < 1024 * 1024 * 1024) {",
    "export function sanitizeSafeFileName(fileName: unknown, fallback = \"附件\", maxLength = 120): string {",
    'return truncated && truncated !== "." && truncated !== ".." ? truncated : fallback;',
), observable_rows(computed_rows(MSP_SF_ITEMS, _msp_size_filename_model), _msp_size_filename_model, MSP_SF_FAULTS),
    _msp_size_filename_model, MSP_SF_FAULTS, gap=600)


def _msp_stall_dur_model(state, fault):
    valid, bucket = state
    if not valid and fault != "skip-invalid":
        return "just_now"
    if bucket == "lt10" and fault != "skip-lt10":
        return "just_now"
    if bucket == "sec":
        return "seconds"
    if bucket == "min":
        return "minutes"
    if bucket == "hr":
        return "hours"
    if bucket == "day" and fault != "skip-day":
        return "day_plus"
    return "hours"


MSP_SD_FAULTS = ("skip-invalid", "skip-lt10", "skip-day")
MSP_SD_ITEMS = [
    (f"v{int(v)}-{bk}", (v, bk))
    for v in (False, True)
    for bk in ("lt10", "sec", "min", "hr", "day")
    if v or bk == "lt10"
]

matrix(STREAM_PRESENCE, "m142_msp_stall_duration_label", (
    "export function formatStallDurationLabel(elapsedMs: unknown): string {",
    'return "刚刚";',
    'if (seconds < 10) return "刚刚";',
    "if (seconds < 60) return `已停 ${seconds} 秒`;",
    "if (minutes < 60) return `已停 ${minutes} 分钟`;",
    'return hours >= 24 ? "已停 1 天以上" : `已停 ${hours} 小时`;',
), observable_rows(computed_rows(MSP_SD_ITEMS, _msp_stall_dur_model), _msp_stall_dur_model, MSP_SD_FAULTS),
    _msp_stall_dur_model, MSP_SD_FAULTS, gap=600)


def _rs_result_key_model(state, fault):
    composing, key229, key, shift, at_edge = state
    if (composing or key229) and fault != "skip-ime":
        return "ignore_ime"
    if key == "Escape":
        return "close"
    if key == "Enter":
        return "prev_wrap" if (shift and fault != "skip-shift") else "select_idx"
    if key == "ArrowDown":
        return "focus_input" if (at_edge and fault != "skip-edge") else "focus_next"
    if key == "ArrowUp":
        return "focus_input" if (at_edge and fault != "skip-edge") else "focus_prev"
    if key == "Home":
        return "focus_first"
    return "focus_last"


RS_RK_FAULTS = ("skip-ime", "skip-shift", "skip-edge")
RS_RK_ITEMS = [
    (f"cm{int(cm)}-k{int(k)}-{key}-sh{int(sh)}-ae{int(ae)}", (cm, k, key, sh, ae))
    for cm, k, sh, ae in product((False, True), repeat=4)
    for key in ("Escape", "Enter", "ArrowDown", "ArrowUp", "Home", "End")
    if not (cm and k)
    and (key == "Enter" or not sh)
    and (key in ("ArrowDown", "ArrowUp") or not ae)
]

matrix(ROOM_SEARCH, "m142_rs_result_key_nav", (
    "function onResultKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {",
    "if (event.nativeEvent.isComposing || event.keyCode === 229) return;",
    'if (event.key === "Escape") {',
    'if (event.key === "Enter") {',
    "if (event.shiftKey) selectResult((index - 1 + search.searchResults.length) % search.searchResults.length);",
    'if (event.key === "ArrowDown") {',
    '} else if (event.key === "ArrowUp") {',
    '} else if (event.key === "Home") {',
    '} else if (event.key === "End") {',
), observable_rows(computed_rows(RS_RK_ITEMS, _rs_result_key_model), _rs_result_key_model, RS_RK_FAULTS),
    _rs_result_key_model, RS_RK_FAULTS, gap=600)


def _eap_prepare_model(state, fault):
    kind, byte_pos, within_limit, can_preview, has_url_api = state
    if kind != "image" and kind != "pdf" and byte_pos:
        sample_mode = "full" if (within_limit and fault != "skip-limit") else "sampled"
    else:
        sample_mode = "binary"
    if kind == "code_patch" and can_preview and fault != "skip-patch":
        out = "parse_patch"
    elif (kind == "image" or kind == "pdf") and can_preview and has_url_api and fault != "skip-object-url":
        out = "blob_url"
    else:
        out = "fallback_or_doc"
    return f"{sample_mode}:{out}"


EAP_PP_FAULTS = ("skip-limit", "skip-patch", "skip-object-url")
EAP_PP_ITEMS = [
    (f"{kd}-bp{int(bp)}-wl{int(wl)}-cp{int(cp)}-ua{int(ua)}", (kd, bp, wl, cp, ua))
    for kd in ("image", "pdf", "code_patch", "document", "other")
    for bp, wl, cp, ua in product((False, True), repeat=4)
    if (bp or (not wl and cp))
]

matrix(ATT_PREVIEW, "m142_eap_prepare_preview_branch", (
    "function preparePreview(plaintext: XmtpAttachmentPlaintext): PreparedPreview {",
    'if (firstClassification.kind !== "image" && !pdf && byteSize > 0) {',
    'if (sampled.status !== "unsupported_type" && byteSize <= sampled.previewLimitBytes) {',
    'const patchResult = classification.kind === "code_patch" && classification.canPreview && textContent',
    'if (\n    (classification.kind === "image" || pdf)\n    && classification.canPreview',
    'objectUrl = URL.createObjectURL(',
), observable_rows(computed_rows(EAP_PP_ITEMS, _eap_prepare_model), _eap_prepare_model, EAP_PP_FAULTS),
    _eap_prepare_model, EAP_PP_FAULTS, gap=900)


def _rht_count_roles_model(state, fault):
    is_owner, is_me, online, is_cloud, paused, pending = state
    human_online = (online or is_me) and fault != "skip-me-online"
    assistant_ready = (not paused and not pending) and fault != "skip-ready-gate"
    role = "owner" if (is_owner and fault != "skip-owner") else "collab"
    origin = "cloud" if (is_cloud and fault != "skip-cloud") else "local"
    return f"{role}:o{int(human_online)}:{origin}:r{int(assistant_ready)}"


RHT_CR_FAULTS = ("skip-me-online", "skip-ready-gate", "skip-owner", "skip-cloud")
RHT_CR_ITEMS = [
    (f"ow{int(ow)}-me{int(me)}-on{int(on)}-cl{int(cl)}-pa{int(pa)}-pe{int(pe)}", (ow, me, on, cl, pa, pe))
    for ow, me, on, cl, pa, pe in product((False, True), repeat=6)
]

matrix(HEADER_TRUST, "m142_rht_count_members_by_role", (
    "export function countRoomMembersByRole(",
    "const owners = humans.filter((h) => Boolean(h.isOwner)).length;",
    "const onlineHumans = humans.filter((h) => Boolean(h.online || h.isMe)).length;",
    'const cloudAssistants = assistants.filter((a) => a.origin === "cloud").length;',
    "const readyAssistants = assistants.filter((a) => !a.paused && !a.pending).length;",
), observable_rows(computed_rows(RHT_CR_ITEMS, _rht_count_roles_model), _rht_count_roles_model, RHT_CR_FAULTS),
    _rht_count_roles_model, RHT_CR_FAULTS, gap=600)


def _eap_ready_branch_model(state, fault):
    kind, can_preview, has_url, has_text, long_doc = state
    if kind == "code_patch" and can_preview and has_text and fault != "skip-patch":
        return "code_change_review"
    if (kind == "image" or kind == "pdf") and can_preview and has_url and fault != "skip-media":
        return f"media_{kind}"
    if kind == "document" and can_preview and has_text and fault != "skip-doc":
        return "doc_truncated" if long_doc else "doc_full"
    return "unsupported_note"


EAP_RB_FAULTS = ("skip-patch", "skip-media", "skip-doc")
EAP_RB_ITEMS = [
    (f"{kd}-cp{int(cp)}-hu{int(hu)}-ht{int(ht)}-ld{int(ld)}", (kd, cp, hu, ht, ld))
    for kd in ("code_patch", "image", "pdf", "document", "other")
    for cp, hu, ht, ld in product((False, True), repeat=4)
    if (kd == "document" or not ld)
    and (kd in ("image", "pdf") or not hu)
]

matrix(ATT_PREVIEW, "m142_eap_ready_preview_branch", (
    "function ReadyPreview({",
    'if (classification.kind === "code_patch" && classification.canPreview && patchResult && textContent) {',
    'classification.kind === "image" && classification.canPreview && objectUrl ?',
    "isPdfAttachment(plaintext.fileName, plaintext.mimeType) && classification.canPreview && objectUrl ?",
    'classification.kind === "document" && classification.canPreview && textContent ?',
    "textContent.length > DOCUMENT_PREVIEW_CHARS &&",
), observable_rows(computed_rows(EAP_RB_ITEMS, _eap_ready_branch_model), _eap_ready_branch_model, EAP_RB_FAULTS),
    _eap_ready_branch_model, EAP_RB_FAULTS, gap=2200)


def _rmd_label_mention_model(state, fault):
    paused, work_state, blank_name = state
    if paused and fault != "skip-paused":
        lbl = "paused"
    else:
        lbl = work_state
    mn = "default_cn" if (blank_name and fault != "skip-blank-mention") else "named"
    return f"{lbl}:{mn}"


RMD_LM_FAULTS = ("skip-paused", "skip-blank-mention")
RMD_LM_ITEMS = [
    (f"pa{int(pa)}-{ws}-bn{int(bn)}", (pa, ws, bn))
    for pa, bn in product((False, True), repeat=2)
    for ws in ("working", "blocked", "needs_review", "idle")
]

matrix(MEMBERS_DRAWER, "m142_rmd_label_and_mention", (
    "export function assistantWorkLabel(workState: SeatWorkState, paused: boolean): string {",
    'if (paused) return "已暂停";',
    'case "working": return "正在干活";',
    'case "blocked": return "等你拍板";',
    'case "needs_review": return "等你验收";',
    "export function mentionText(name: string): string {",
    'return `@${trimmed || "助手"} `;',
), observable_rows(computed_rows(RMD_LM_ITEMS, _rmd_label_mention_model), _rmd_label_mention_model, RMD_LM_FAULTS),
    _rmd_label_mention_model, RMD_LM_FAULTS, gap=1400)


def _msp_summary_model(state, fault):
    max_vis_valid, active_gt_vis, w_app, stalled, completed, running = state
    mv = "custom" if (max_vis_valid or fault == "skip-mv-default") else "default2"
    ov = "overflow" if (active_gt_vis and fault != "skip-overflow") else "fit"
    cnt = int(w_app) + int(stalled) + int(completed) + int(running)
    return f"{mv}:{ov}:p{cnt}"


MSP_SM_FAULTS = ("skip-mv-default", "skip-overflow")
MSP_SM_ITEMS = [
    (f"mv{int(mv)}-ov{int(ov)}-wa{int(wa)}-st{int(st)}-cp{int(cp)}-rn{int(rn)}", (mv, ov, wa, st, cp, rn))
    for mv, ov, wa, st, cp, rn in product((False, True), repeat=6)
    if (wa or st or cp or rn) or not ov
]

matrix(STREAM_PRESENCE, "m142_msp_summarize_presence", (
    "export function summarizeAssistantPresence(",
    "const maxVisible = typeof options.maxVisible === \"number\" && Number.isFinite(options.maxVisible) && options.maxVisible >= 0",
    "const overflowCount = Math.max(0, active.length - visible.length);",
    "if (counts.waiting_approval > 0) parts.push(",
    "if (counts.stalled > 0) parts.push(",
    "if (counts.completed > 0) parts.push(",
    "if (counts.running > 0) parts.push(",
), observable_rows(computed_rows(MSP_SM_ITEMS, _msp_summary_model), _msp_summary_model, MSP_SM_FAULTS),
    _msp_summary_model, MSP_SM_FAULTS, gap=1800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
