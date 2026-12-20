"""Bounded Wave 202A frontend command palette, decision cards, composer, hub, and landing contracts (model139).

Anchors only already-merged production files on origin/main (17837fd),
zero overlap with all open PRs (#581/#585/#586/#587/#588/#591/#593):

- frontend/src/components/layout/CommandPalette.tsx
- frontend/src/components/room/InlineDecisionCard.tsx
- frontend/src/components/room/AssistantActionCard.tsx
- frontend/src/components/room/CodeChangeReview.tsx
- frontend/src/components/room/Composer.tsx
- frontend/src/components/room/ComposerAttachmentDock.tsx
- frontend/src/lib/domain/composerCapsules.ts
- frontend/src/lib/domain/assistantsHub.ts
- frontend/src/lib/domain/approvalsInbox.ts
- frontend/src/pages/AgentsPage.tsx
- frontend/src/pages/ApprovalsPage.tsx
- frontend/src/pages/LandingPage.tsx

All family IDs use the unique prefix ``m139_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave202a-frontend-command-decision-hub-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

COMMAND_PALETTE_TSX = "frontend/src/components/layout/CommandPalette.tsx"
INLINE_DECISION_TSX = "frontend/src/components/room/InlineDecisionCard.tsx"
ACTION_CARD_TSX = "frontend/src/components/room/AssistantActionCard.tsx"
CODE_REVIEW_TSX = "frontend/src/components/room/CodeChangeReview.tsx"
COMPOSER_TSX = "frontend/src/components/room/Composer.tsx"
ATTACHMENT_DOCK_TSX = "frontend/src/components/room/ComposerAttachmentDock.tsx"
COMPOSER_CAPSULES_TS = "frontend/src/lib/domain/composerCapsules.ts"
ASSISTANTS_HUB_TS = "frontend/src/lib/domain/assistantsHub.ts"
APPROVALS_INBOX_TS = "frontend/src/lib/domain/approvalsInbox.ts"
AGENTS_PAGE_TSX = "frontend/src/pages/AgentsPage.tsx"
APPROVALS_PAGE_TSX = "frontend/src/pages/ApprovalsPage.tsx"
LANDING_PAGE_TSX = "frontend/src/pages/LandingPage.tsx"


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
# 1. frontend/src/components/layout/CommandPalette.tsx
# ==============================================================================

def _cp_attention_row_state_model(state, fault):
    kind, entry_status, has_error, is_selected = state
    if kind == "approval":
        if entry_status == "undo" and fault != "skip-undo":
            return "undo"
        if entry_status == "submitting" and fault != "skip-working":
            return "working"
        if entry_status == "succeeded" and fault != "skip-done":
            return "done"
        if has_error and fault != "skip-failed":
            return "failed"
    if is_selected and fault != "skip-selected":
        return "selected"
    return "intent"


CP_ARS_FAULTS = ("skip-undo", "skip-working", "skip-done", "skip-failed", "skip-selected")
CP_ARS_ITEMS = [
    (f"{k}-{st}-e{int(e)}-s{int(s)}", (k, st, e, s))
    for k in ("approval", "task")
    for st in ("none", "undo", "submitting", "succeeded")
    for e in (False, True)
    for s in (False, True)
    if (k == "approval" and (st != "none" or e or s)) or (k == "task" and st == "none" and not e and s)
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_attention_row_state", (
    "function attentionRowState(item: AttentionItemVm):",
    'if (item.kind === "approval") {',
    'if (entry?.status === "undo") return { label: "已选好 · 可撤销", tone: "undo" };',
    'if (entry?.status === "submitting") return { label: "正在提交", tone: "working" };',
    'if (entry?.status === "succeeded") return { label: "已处理", tone: "done" };',
    'if (approvalDecisionErrors[item.redemptionId]) return { label: "未成功 · 可重试", tone: "failed" };',
    'if (selectedAttentionIds.includes(item.id)) return { label: "已选中", tone: "selected" };',
), observable_rows(computed_rows(CP_ARS_ITEMS, _cp_attention_row_state_model), _cp_attention_row_state_model, CP_ARS_FAULTS),
    _cp_attention_row_state_model, CP_ARS_FAULTS, gap=500)


def _cp_triage_hotkey_model(state, fault):
    hotkeys_armed, has_selected, has_active, key = state
    can_use = (
        (hotkeys_armed or fault == "ignore-armed")
        and (has_selected or has_active or fault == "ignore-target")
    )
    if not can_use:
        return "noop"
    if key == "a":
        return "approve"
    if key == "r":
        return "reject"
    if key == "s":
        return "later"
    return "noop"


CP_TH_FAULTS = ("ignore-armed", "ignore-target")
CP_TH_ITEMS = [
    (f"ar{int(ar)}-sl{int(sl)}-ac{int(ac)}-{k}", (ar, sl, ac, k))
    for ar, sl, ac in product((False, True), repeat=3)
    for k in ("a", "r", "s")
    if (not ar and (sl or ac)) or (ar and not sl and not ac)
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_triage_hotkeys_guard", (
    "const canUseTriageHotkeys = hotkeysArmed && (selectedAttentionItems.length > 0 || activeAttentionItem !== null);",
    "if (!canUseTriageHotkeys) return;",
    'if (key === "a" || key === "r") {',
    'executeApprovalDecision(key === "a" ? "approve" : "reject");',
    '} else if (key === "s") {',
    "executeLater();",
), observable_rows(computed_rows(CP_TH_ITEMS, _cp_triage_hotkey_model), _cp_triage_hotkey_model, CP_TH_FAULTS),
    _cp_triage_hotkey_model, CP_TH_FAULTS, gap=400)


def _cp_nav_keys_model(state, fault):
    key, has_entries, has_active = state
    if key in ("ArrowDown", "ArrowUp"):
        return "noop" if (not has_entries and fault != "index-empty") else ("move_down" if key == "ArrowDown" else "move_up")
    if key in ("Home", "End"):
        return "noop" if not has_entries else ("home" if key == "Home" else "end")
    if key == "Enter":
        return "execute" if (has_active or fault == "exec-missing") else "noop"
    if key == "Escape":
        return "noop" if fault == "swallow-escape" else "close"
    return "noop"


CP_NK_FAULTS = ("swallow-escape", "exec-missing")
CP_NK_ITEMS = [
    ("enter_no_active", ("Enter", True, False)),
    ("escape_open", ("Escape", True, True)),
    ("escape_empty", ("Escape", False, False)),
    ("enter_empty", ("Enter", False, False)),
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_keyboard_nav_guard", (
    'if (event.key === "ArrowDown" || event.key === "ArrowUp") {',
    'if (event.key === "Home" || event.key === "End") {',
    'if (event.key === "Enter" && entries[active]) {',
    'if (event.key === "Escape") {',
    "onClose();",
), observable_rows(computed_rows(CP_NK_ITEMS, _cp_nav_keys_model), _cp_nav_keys_model, CP_NK_FAULTS),
    _cp_nav_keys_model, CP_NK_FAULTS, gap=900)


def _cp_room_action_role_model(state, fault):
    has_room, role = state
    if (not has_room or role == "viewer") and fault != "allow-viewer":
        return "empty"
    return "actions"


CP_RA_FAULTS = ("allow-viewer",)
CP_RA_ITEMS = [
    ("no_room", (False, "owner")),
    ("viewer_room", (True, "viewer")),
    ("no_room_viewer", (False, "viewer")),
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_room_viewer_action_gate", (
    'if (!roomSummary || roomSummary.role === "viewer") return [];',
), observable_rows(computed_rows(CP_RA_ITEMS, _cp_room_action_role_model), _cp_room_action_role_model, CP_RA_FAULTS),
    _cp_room_action_role_model, CP_RA_FAULTS, gap=200)


# ==============================================================================
# 2. frontend/src/components/room/InlineDecisionCard.tsx
# ==============================================================================

def _idc_view_mode_model(state, fault):
    has_resolution, syncing, can_decide, busy, dock = state
    if has_resolution and not syncing and fault != "hide-resolution":
        return "receipt"
    if syncing and fault != "skip-syncing":
        return "syncing"
    beam = dock and can_decide and not syncing
    if fault == "beam-for-viewer" and dock and not can_decide:
        beam = True
    if not can_decide and fault != "allow-viewer-decide":
        return ("waiting", beam)
    if busy and fault != "ignore-busy":
        return ("actions_disabled", beam)
    return ("actions_enabled", beam)


IDC_VM_FAULTS = ("hide-resolution", "skip-syncing", "beam-for-viewer", "allow-viewer-decide", "ignore-busy")
IDC_VM_ITEMS = [
    (f"res{int(r)}-sy{int(sy)}-cd{int(cd)}-bu{int(bu)}-dk{int(dk)}", (r, sy, cd, bu, dk))
    for r, sy, cd, bu, dk in product((False, True), repeat=5)
    if (r and not sy and not dk) or sy or (not r and not sy and (not cd or bu))
]

matrix(INLINE_DECISION_TSX, "m139_idc_resolution_syncing_actions", (
    "if (resolution && !syncing) {",
    'data-stream-kind="decision-receipt"',
    "data-beam={dock && canDecide && !syncing}",
    "{!syncing && (canDecide ? (",
    "disabled={busy}",
    '<p className="wb-decision-card__waiting" role="status">',
), observable_rows(computed_rows(IDC_VM_ITEMS, _idc_view_mode_model), _idc_view_mode_model, IDC_VM_FAULTS),
    _idc_view_mode_model, IDC_VM_FAULTS, gap=3200)


def _idc_receipt_icon_model(state, fault):
    outcome = state[0]
    if outcome == "approved":
        return "clock" if fault == "swap-approved" else "check"
    if outcome == "denied":
        return "check" if fault == "swap-denied" else "x"
    return "clock"


IDC_RI_FAULTS = ("swap-approved", "swap-denied")
IDC_RI_ITEMS = [("approved", ("approved",)), ("denied", ("denied",))]

matrix(INLINE_DECISION_TSX, "m139_idc_receipt_icon_mapping", (
    'function receiptIcon(outcome: DecisionResolution["outcome"]) {',
    'if (outcome === "approved") return CheckCircle2;',
    'if (outcome === "denied") return XCircle;',
    "return Clock;",
), observable_rows(computed_rows(IDC_RI_ITEMS, _idc_receipt_icon_model), _idc_receipt_icon_model, IDC_RI_FAULTS),
    _idc_receipt_icon_model, IDC_RI_FAULTS, gap=250)


# ==============================================================================
# 3. frontend/src/components/room/AssistantActionCard.tsx
# ==============================================================================

def _aac_status_map_model(state, fault):
    status = state[0]
    if fault == "flatten-status":
        return "idle"
    return {"done": "done", "running": "working", "attention": "attention", "pending": "idle"}[status]


AAC_SM_FAULTS = ("flatten-status",)
AAC_SM_ITEMS = [(s, (s,)) for s in ("done", "running", "attention")]

matrix(ACTION_CARD_TSX, "m139_aac_step_dot_status_map", (
    "const STEP_DOT_KIND: Record<ActionStepStatus, StatusKind> = {",
    'done: "done",',
    'running: "working",',
    'attention: "attention",',
    'pending: "idle",',
), observable_rows(computed_rows(AAC_SM_ITEMS, _aac_status_map_model), _aac_status_map_model, AAC_SM_FAULTS),
    _aac_status_map_model, AAC_SM_FAULTS, gap=200)


def _aac_detail_toggle_model(state, fault):
    open_panel, has_detail, clipped, show_full = state
    if not open_panel and fault != "leak-panel-closed":
        return "collapsed"
    if not has_detail:
        return "steps_only"
    if not clipped:
        return "full_inline"
    if show_full and fault != "ignore-expand":
        return "expanded_detail"
    return "clipped_with_toggle"


AAC_DT_FAULTS = ("leak-panel-closed", "ignore-expand")
AAC_DT_ITEMS = [
    (f"op{int(op)}-hd{int(hd)}-cl{int(cl)}-sf{int(sf)}", (op, hd, cl, sf))
    for op, hd, cl, sf in product((False, True), repeat=4)
    if (not op and not sf) or (op and hd and cl and sf)
]

matrix(ACTION_CARD_TSX, "m139_aac_panel_and_detail_clip", (
    "const visibleDetail = clippedDetail ? (showFullDetail ? card.rawDetail! : clippedDetail.visible) : \"\";",
    "{open && (",
    "{clippedDetail && (",
), observable_rows(computed_rows(AAC_DT_ITEMS, _aac_detail_toggle_model), _aac_detail_toggle_model, AAC_DT_FAULTS),
    _aac_detail_toggle_model, AAC_DT_FAULTS, gap=2400)


def _aac_body_extract_model(state, fault):
    has_card, has_remainder = state
    if not has_card and fault != "force-card":
        return "markdown_only"
    if has_remainder and fault != "drop-remainder":
        return "card_and_markdown"
    return "card_only"


AAC_BE_FAULTS = ("force-card", "drop-remainder")
AAC_BE_ITEMS = [
    ("no_card_plain", (False, False)),
    ("no_card_rem", (False, True)),
    ("card_and_rem", (True, True)),
]

matrix(ACTION_CARD_TSX, "m139_aac_message_body_fallback", (
    "const actionCard = extractAssistantActionCard(text);",
    "if (!actionCard) return <>{renderMarkdown(text)}</>;",
    "<AssistantActionCard card={actionCard.card} />",
    "{actionCard.remainderText && renderMarkdown(actionCard.remainderText)}",
), observable_rows(computed_rows(AAC_BE_ITEMS, _aac_body_extract_model), _aac_body_extract_model, AAC_BE_FAULTS),
    _aac_body_extract_model, AAC_BE_FAULTS, gap=300)


# ==============================================================================
# 4. frontend/src/components/room/CodeChangeReview.tsx
# ==============================================================================

def _ccr_file_kind_model(state, fault):
    kind = state[0]
    if fault == "collapse-labels":
        return "modified"
    return {"added_file": "new", "deleted_file": "deleted", "modified_file": "modified"}[kind]


CCR_FK_FAULTS = ("collapse-labels",)
CCR_FK_ITEMS = [("added_file", ("added_file",)), ("deleted_file", ("deleted_file",))]

matrix(CODE_REVIEW_TSX, "m139_ccr_file_kind_label", (
    'function fileKindLabel(kind: CodePatchFile["kind"]): string {',
    'if (kind === "added_file") return "新文件";',
    'if (kind === "deleted_file") return "已删除";',
    'return "有修改";',
), observable_rows(computed_rows(CCR_FK_ITEMS, _ccr_file_kind_model), _ccr_file_kind_model, CCR_FK_FAULTS),
    _ccr_file_kind_model, CCR_FK_FAULTS, gap=250)


def _ccr_row_tone_model(state, fault):
    has_before, has_after = state
    if has_before and has_after:
        return "added" if fault == "mislabel-changed" else "changed"
    if has_before:
        return "added" if fault == "mislabel-removed" else "removed"
    return "added"


CCR_RT_FAULTS = ("mislabel-changed", "mislabel-removed")
CCR_RT_ITEMS = [
    ("both", (True, True)),
    ("before_only", (True, False)),
]

matrix(CODE_REVIEW_TSX, "m139_ccr_comparison_row_tone", (
    'tone: before && after ? "changed" : before ? "removed" : "added",',
), observable_rows(computed_rows(CCR_RT_ITEMS, _ccr_row_tone_model), _ccr_row_tone_model, CCR_RT_FAULTS),
    _ccr_row_tone_model, CCR_RT_FAULTS, gap=200)


def _ccr_run_action_model(state, fault):
    already_busy, has_callback, mounted, result_kind = state
    if already_busy and fault != "allow-reentrant":
        return "noop_busy"
    if not has_callback and fault != "run-missing-cb":
        return "noop_no_cb"
    if not mounted and fault != "set-state-unmounted":
        return "drop_unmounted"
    if result_kind == "false" and fault != "treat-false-as-ok":
        return "failure"
    if result_kind == "throw" and fault != "swallow-throw":
        return "failure"
    if result_kind == "existing":
        return "success_existing"
    return "success"


CCR_RA_FAULTS = ("allow-reentrant", "run-missing-cb", "set-state-unmounted", "treat-false-as-ok", "swallow-throw")
CCR_RA_ITEMS = [
    (f"b{int(b)}-c{int(c)}-m{int(m)}-r_{r}", (b, c, m, r))
    for b in (False, True)
    for c in (False, True)
    for m in (False, True)
    for r in ("ok", "existing", "false", "throw")
    if (b and c and m and r == "ok")
    or (not b and not c and m and r == "ok")
    or (not b and c and not m and r == "ok")
    or (not b and c and m and r in ("false", "throw"))
]

matrix(CODE_REVIEW_TSX, "m139_ccr_run_action_sm", (
    'if (feedback.kind === "busy") return;',
    "if (!callback) return;",
    "if (!mountedRef.current) return;",
    "if (result === false) {",
    'setFeedback({ kind: "failure", action, message: actionFailedMessage(action) });',
), observable_rows(computed_rows(CCR_RA_ITEMS, _ccr_run_action_model), _ccr_run_action_model, CCR_RA_FAULTS),
    _ccr_run_action_model, CCR_RA_FAULTS, gap=600)


# ==============================================================================
# 5. frontend/src/components/room/Composer.tsx
# ==============================================================================

def _cmp_send_clear_model(state, fault):
    same_room, result, same_draft_ref, same_visible_text = state
    if not same_room and fault != "ignore-room-switch":
        return "drop_stale_room"
    if result == "sent":
        if not same_draft_ref and fault != "wipe-new-draft":
            return "keep_draft_and_attachment"
        if not same_visible_text and fault != "overwrite-edited-text":
            return "clear_attachment_keep_text"
        return "clear_all"
    return "show_send_failed"


CMP_SC_FAULTS = ("ignore-room-switch", "wipe-new-draft", "overwrite-edited-text")
CMP_SC_ITEMS = [
    (f"sr{int(sr)}-r_{res}-dr{int(dr)}-vt{int(vt)}", (sr, res, dr, vt))
    for sr in (False, True)
    for res in ("sent", "failed")
    for dr in (False, True)
    for vt in (False, True)
    if (not sr and res == "sent" and dr and vt)
    or (sr and res == "sent" and (not dr or not vt))
]

matrix(COMPOSER_TSX, "m139_cmp_send_result_room_draft_fence", (
    "if (activeRoomKey.current !== sendRoomKey) return;",
    'if (result === "sent" && sendingDraft === draftRef.current) {',
    "if (draftTextRef.current === visibleText) {",
    'saveDraft("");',
    '} else if (result === "failed") {',
    'setRecovery({ kind: "send-failed" });',
), observable_rows(computed_rows(CMP_SC_ITEMS, _cmp_send_clear_model), _cmp_send_clear_model, CMP_SC_FAULTS),
    _cmp_send_clear_model, CMP_SC_FAULTS, gap=500)


def _cmp_send_state_model(state, fault):
    text_non_empty, has_attachment, sending = state
    can_send = (text_non_empty or has_attachment) if fault != "require-text-only" else text_non_empty
    if sending and fault != "ignore-sending":
        return "sending"
    return "ready" if can_send else "empty"


CMP_SS_FAULTS = ("require-text-only", "ignore-sending")
CMP_SS_ITEMS = [
    (f"t{int(t)}-a{int(a)}-s{int(s)}", (t, a, s))
    for t, a, s in product((False, True), repeat=3)
    if (not t and a and not s) or s
]

matrix(COMPOSER_TSX, "m139_cmp_send_state_eligibility", (
    "const canSend = Boolean(text.trim() || pendingAttachment);",
    'const sendState = sending ? "sending" : canSend ? "ready" : "empty";',
), observable_rows(computed_rows(CMP_SS_ITEMS, _cmp_send_state_model), _cmp_send_state_model, CMP_SS_FAULTS),
    _cmp_send_state_model, CMP_SS_FAULTS, gap=250)


def _cmp_intent_key_model(state, fault):
    key = state[0]
    if key in ("Home", "ArrowLeft"):
        return "handoff" if fault == "invert-intent-keys" else "chat"
    if key in ("End", "ArrowRight"):
        return "chat" if fault == "invert-intent-keys" else "handoff"
    return "noop"


CMP_IK_FAULTS = ("invert-intent-keys",)
CMP_IK_ITEMS = [(k, (k,)) for k in ("Home", "ArrowLeft", "End", "ArrowRight")]

matrix(COMPOSER_TSX, "m139_cmp_intent_keyboard_switch", (
    'if (event.key !== "ArrowLeft" && event.key !== "ArrowRight" && event.key !== "Home" && event.key !== "End") return;',
    'const next: ComposerIntent = event.key === "Home" || event.key === "ArrowLeft" ? "chat" : "handoff";',
), observable_rows(computed_rows(CMP_IK_ITEMS, _cmp_intent_key_model), _cmp_intent_key_model, CMP_IK_FAULTS),
    _cmp_intent_key_model, CMP_IK_FAULTS, gap=250)


# ==============================================================================
# 6. frontend/src/components/room/ComposerAttachmentDock.tsx
# ==============================================================================

def _cad_choose_file_model(state, fault):
    has_file, disabled, over_max = state
    if (not has_file or disabled) and fault != "allow-disabled":
        return "noop"
    if over_max and fault != "allow-oversize":
        return "error_too_large"
    return "start_encryption"


CAD_CF_FAULTS = ("allow-disabled", "allow-oversize")
CAD_CF_ITEMS = [
    ("disabled_normal", (True, True, False)),
    ("disabled_over", (True, True, True)),
    ("enabled_over", (True, False, True)),
    ("no_file", (False, False, False)),
]

matrix(ATTACHMENT_DOCK_TSX, "m139_cad_choose_file_size_guard", (
    "const chooseFile = (file: File | undefined) => {",
    "if (!file || disabled) return;",
    "if (file.size > MAX_ENCRYPTED_ATTACHMENT_BYTES) {",
    'setState({ kind: "error", message: tooLargeMessage(file.size), retryFile: null });',
    "void startEncryption(file);",
), observable_rows(computed_rows(CAD_CF_ITEMS, _cad_choose_file_model), _cad_choose_file_model, CAD_CF_FAULTS),
    _cad_choose_file_model, CAD_CF_FAULTS, gap=500)


def _cad_race_fence_model(state, fault):
    aborted, gen_matches, err_kind = state
    if aborted and fault != "ignore-abort":
        return "drop"
    if not gen_matches and fault != "ignore-stale-gen":
        return "drop"
    if err_kind == "aborted" and fault != "show-aborted-error":
        return "drop"
    if err_kind == "none":
        return "on_ready"
    return "show_error"


CAD_RF_FAULTS = ("ignore-abort", "ignore-stale-gen", "show-aborted-error")
CAD_RF_ITEMS = [
    (f"ab{int(ab)}-gm{int(gm)}-er_{ek}", (ab, gm, ek))
    for ab in (False, True)
    for gm in (False, True)
    for ek in ("none", "aborted", "other")
    if ab or not gm or ek == "aborted"
]

matrix(ATTACHMENT_DOCK_TSX, "m139_cad_encryption_race_fencing", (
    "if (controller.signal.aborted || generationRef.current !== generation) return;",
    "if (generationRef.current !== generation || controller.signal.aborted) return;",
    'if (error instanceof XmtpAttachmentError && error.code === "aborted") return;',
    'if (error instanceof ChunkedAttachmentError && error.code === "aborted") return;',
), observable_rows(computed_rows(CAD_RF_ITEMS, _cad_race_fence_model), _cad_race_fence_model, CAD_RF_FAULTS),
    _cad_race_fence_model, CAD_RF_FAULTS, gap=2500)


# ==============================================================================
# 7. frontend/src/lib/domain/composerCapsules.ts
# ==============================================================================

def _ccap_classify_model(state, fault):
    ext_kind, mime_kind = state
    if ext_kind == "image" and fault != "skip-image-ext":
        return "image"
    if ext_kind == "code" and fault != "skip-code-ext":
        return "code"
    if ext_kind == "doc" and fault != "skip-doc-ext":
        return "document"
    if mime_kind == "image" and fault != "skip-image-mime":
        return "image"
    if mime_kind in ("text", "pdf") and fault != "skip-doc-mime":
        return "document"
    return "file"


CCAP_CL_FAULTS = ("skip-image-ext", "skip-code-ext", "skip-doc-ext", "skip-image-mime", "skip-doc-mime")
CCAP_CL_ITEMS = [
    (f"e_{ek}-m_{mk}", (ek, mk))
    for ek in ("image", "code", "doc", "other")
    for mk in ("image", "text", "pdf", "other")
    if not (ek == "other" and mk == "other")
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_classify_attachment", (
    "export function classifyComposerAttachment(fileName: string, mimeType = \"\"): ComposerAttachmentKind {",
    'if (ext && IMAGE_EXTS.has(ext)) return "image";',
    'if (ext && CODE_EXTS.has(ext)) return "code";',
    'if (ext && DOC_EXTS.has(ext)) return "document";',
    'if (normalizedMime.startsWith("image/")) return "image";',
    'if (normalizedMime.startsWith("text/")) return "document";',
    'if (normalizedMime === "application/pdf") return "document";',
), observable_rows(computed_rows(CCAP_CL_ITEMS, _ccap_classify_model), _ccap_classify_model, CCAP_CL_FAULTS),
    _ccap_classify_model, CCAP_CL_FAULTS, gap=500)


def _ccap_safe_bytes_model(state, fault):
    is_finite, positive, is_int = state
    if (not is_finite or not positive) and fault != "allow-invalid-size":
        return "zero"
    if not is_int and fault != "skip-floor":
        return "floored"
    return "exact"


CCAP_SB_FAULTS = ("allow-invalid-size", "skip-floor")
CCAP_SB_ITEMS = [
    ("nan_inf", (False, True, True)),
    ("neg_or_zero", (True, False, True)),
    ("float_pos", (True, True, False)),
    ("non_finite_neg", (False, False, False)),
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_safe_attachment_byte_size", (
    "export function safeAttachmentByteSize(byteSize: number): number {",
    "if (!Number.isFinite(byteSize) || byteSize <= 0) return 0;",
    "return Math.floor(byteSize);",
), observable_rows(computed_rows(CCAP_SB_ITEMS, _ccap_safe_bytes_model), _ccap_safe_bytes_model, CCAP_SB_FAULTS),
    _ccap_safe_bytes_model, CCAP_SB_FAULTS, gap=250)


def _ccap_draft_summary_model(state, fault):
    trimmed_empty, has_att, is_long, lines_ge3 = state
    can_send = (not trimmed_empty or has_att) if fault != "disallow-att-only" else (not trimmed_empty)
    meta = "long" if is_long else ("lines" if lines_ge3 else "none")
    if fault == "drop-long-meta" and is_long:
        meta = "none"
    return (can_send, meta)


CCAP_DS_FAULTS = ("disallow-att-only", "drop-long-meta")
CCAP_DS_ITEMS = [
    (f"em{int(em)}-at{int(at)}-lg{int(lg)}-l3{int(l3)}", (em, at, lg, l3))
    for em, at, lg, l3 in product((False, True), repeat=4)
    if (em and at) or lg
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_describe_composer_draft", (
    "export function describeComposerDraft(input: {",
    "const isEmpty = trimmed.length === 0;",
    "const canSend = !isEmpty || input.hasAttachment;",
    "const isLong = charCount >= threshold;",
    "const metaLabel = isLong",
), observable_rows(computed_rows(CCAP_DS_ITEMS, _ccap_draft_summary_model), _ccap_draft_summary_model, CCAP_DS_FAULTS),
    _ccap_draft_summary_model, CCAP_DS_FAULTS, gap=600)


def _ccap_slash_plan_model(state, fault):
    active_slash, empty_text, ends_newline = state
    if active_slash and fault != "skip-focus-existing":
        return "focus-existing"
    if empty_text:
        return "open_root"
    if not ends_newline and fault != "skip-newline":
        return "open_newline"
    return "open_append"


CCAP_SP_FAULTS = ("skip-focus-existing", "skip-newline")
CCAP_SP_ITEMS = [
    (f"as{int(a)}-em{int(e)}-nl{int(n)}", (a, e, n))
    for a, e, n in product((False, True), repeat=3)
    if a or (not e and not n)
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_plan_slash_trigger", (
    "export function planSlashQuickTrigger(text: string, cursor: number): SlashTriggerPlan {",
    "if (/(?:^|\\n)\\/[^\\s/]*$/u.test(before)) {",
    'return { kind: "focus-existing", nextText: text, nextCursor: bounded };',
    'if (!text) {',
    'const token = needsNewline ? "\\n/" : "/";',
), observable_rows(computed_rows(CCAP_SP_ITEMS, _ccap_slash_plan_model), _ccap_slash_plan_model, CCAP_SP_FAULTS),
    _ccap_slash_plan_model, CCAP_SP_FAULTS, gap=400)


def _ccap_capsule_state_model(state, fault):
    disabled, has_mention, has_cmd, intent = state
    mention_active = (not disabled and has_mention) if fault != "allow-disabled-active" else has_mention
    actions_active = (not disabled and has_cmd) if fault != "allow-disabled-active" else has_cmd
    mode_note = "handoff" if intent == "handoff" else "chat"
    return (mention_active, actions_active, mode_note)


CCAP_CS_FAULTS = ("allow-disabled-active",)
CCAP_CS_ITEMS = [
    (f"d1-m{int(m)}-c{int(c)}-{i}", (True, m, c, i))
    for m, c in product((False, True), repeat=2)
    for i in ("chat", "handoff")
    if m or c
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_capsule_state_disabled_gate", (
    "export function computeComposerCapsuleState(input: {",
    "mentionActive: !input.disabled && input.hasMentionMenu,",
    "actionsActive: !input.disabled && input.hasCommandMenu,",
    'modeNote: input.intent === "handoff"',
), observable_rows(computed_rows(CCAP_CS_ITEMS, _ccap_capsule_state_model), _ccap_capsule_state_model, CCAP_CS_FAULTS),
    _ccap_capsule_state_model, CCAP_CS_FAULTS, gap=400)


def _ccap_recipient_pill_model(state, fault):
    is_all_key, is_all_label, kind = state
    is_all = (is_all_key or is_all_label) if fault != "ignore-all-shortcut" else False
    label = "all" if is_all else ("human" if kind == "human" else "agent")
    return label


CCAP_RP_FAULTS = ("ignore-all-shortcut",)
CCAP_RP_ITEMS = [
    (f"ak{int(ak)}-al{int(al)}-{k}", (ak, al, k))
    for ak, al in ((True, False), (False, True), (True, True))
    for k in ("human", "agent")
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_recipient_pill_kind", (
    'const isAllShortcut = recipient.key === "all" || label === "全体";',
    'const kindLabel = isAllShortcut ? "全体" : recipient.kind === "human" ? "成员" : "助手";',
), observable_rows(computed_rows(CCAP_RP_ITEMS, _ccap_recipient_pill_model), _ccap_recipient_pill_model, CCAP_RP_FAULTS),
    _ccap_recipient_pill_model, CCAP_RP_FAULTS, gap=200)


# ==============================================================================
# 8. frontend/src/lib/domain/assistantsHub.ts
# ==============================================================================

def _ah_sanitize_summary_model(state, fault):
    is_str, non_empty, has_jargon, over_max = state
    if (not is_str or not non_empty) and fault != "allow-empty":
        return "null"
    if has_jargon and fault != "leak-jargon":
        return "null"
    if over_max and fault != "skip-truncate":
        return "truncated"
    return "plain"


AH_SS_FAULTS = ("allow-empty", "leak-jargon", "skip-truncate")
AH_SS_ITEMS = [
    (f"s{int(s)}-n{int(n)}-j{int(j)}-o{int(o)}", (s, n, j, o))
    for s, n, j, o in product((False, True), repeat=4)
    if not (s and n and not j and not o)
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_sanitize_plain_summary", (
    "export function sanitizePlainSummary(raw: string | null | undefined, maxLength = MAX_OUTCOME_SUMMARY_LENGTH): string | null {",
    'if (typeof raw !== "string") return null;',
    "if (!normalized || hasEngineeringJargon(normalized)) return null;",
    "if (normalized.length <= maxLength) return normalized;",
), observable_rows(computed_rows(AH_SS_ITEMS, _ah_sanitize_summary_model), _ah_sanitize_summary_model, AH_SS_FAULTS),
    _ah_sanitize_summary_model, AH_SS_FAULTS, gap=400)


def _ah_fleet_pause_copy_model(state, fault):
    st = state[0]
    if st == "paused":
        return "pause" if fault == "invert-paused" else "resume"
    return "resume" if fault == "invert-active" else "pause"


AH_FP_FAULTS = ("invert-paused", "invert-active")
AH_FP_ITEMS = [(st, (st,)) for st in ("working", "blocked", "needs_review", "paused", "idle")]

matrix(ASSISTANTS_HUB_TS, "m139_ah_fleet_pause_action_copy", (
    "export function fleetPauseActionCopy(state: AssistantHubState): FleetPauseActionCopy {",
    'if (state === "paused") {',
    'action: "resume",',
    'action: "pause",',
), observable_rows(computed_rows(AH_FP_ITEMS, _ah_fleet_pause_copy_model), _ah_fleet_pause_copy_model, AH_FP_FAULTS),
    _ah_fleet_pause_copy_model, AH_FP_FAULTS, gap=400)


def _ah_onboarding_steps_model(state, fault):
    has_helper, has_paired = state
    s1 = "done" if has_helper else "current"
    s2_done = has_helper and (has_paired if fault != "pair-without-helper" else True)
    s2 = "done" if s2_done else ("current" if has_helper else "upcoming")
    s3 = "current" if s2_done else "upcoming"
    if fault == "skip-s3-gate":
        s3 = "current"
    return (s1, s2, s3)


AH_OB_FAULTS = ("pair-without-helper", "skip-s3-gate")
AH_OB_ITEMS = [
    ("none", (False, False)),
    ("paired_no_helper", (False, True)),
    ("helper_only", (True, False)),
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_onboarding_steps_progression", (
    "const step1Done = hasHelper;",
    "const step2Done = hasHelper && hasPaired;",
    'state: step1Done ? "done" : "current",',
    'state: step2Done ? "done" : step1Done ? "current" : "upcoming",',
    'state: step2Done ? "current" : "upcoming",',
), observable_rows(computed_rows(AH_OB_ITEMS, _ah_onboarding_steps_model), _ah_onboarding_steps_model, AH_OB_FAULTS),
    _ah_onboarding_steps_model, AH_OB_FAULTS, gap=1100)


def _ah_attention_counts_model(state, fault):
    blocked, needs_review, working, paused, idle = state
    if fault == "include-working-in-attention":
        return blocked + needs_review + working
    if fault == "drop-blocked":
        return needs_review
    if fault == "drop-needs-review":
        return blocked
    return blocked + needs_review


AH_AC_FAULTS = ("include-working-in-attention", "drop-blocked", "drop-needs-review")
AH_AC_ITEMS = [
    (f"b{b}-nr{nr}-w{w}-p{p}-i{i}", (b, nr, w, p, i))
    for b, nr, w in product((0, 1), repeat=3)
    for p, i in ((0, 0), (1, 1))
    if b or nr or w
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_attention_count_invariant", (
    "export function summarizeAssistantHubCounts(",
    "counts.attention = counts.blocked + counts.needs_review;",
    "counts.uniqueRoomCount = roomIds.size;",
), observable_rows(computed_rows(AH_AC_ITEMS, _ah_attention_counts_model), _ah_attention_counts_model, AH_AC_FAULTS),
    _ah_attention_counts_model, AH_AC_FAULTS, gap=700)


# ==============================================================================
# 9. frontend/src/lib/domain/approvalsInbox.ts
# ==============================================================================

def _ai_filter_model(state, fault):
    actor_filter, room_filter, item_room_matches, item_kind, is_dup = state
    if is_dup and fault != "skip-dedupe":
        return "drop"
    active_room = "all" if room_filter in ("all", "stale") else room_filter
    if fault == "keep-stale-room" and room_filter == "stale":
        return "drop"
    if active_room != "all" and not item_room_matches and fault != "skip-room-filter":
        return "drop"
    if actor_filter != "all" and item_kind != actor_filter and fault != "skip-actor-filter":
        return "drop"
    return "keep"


AI_FL_FAULTS = ("skip-dedupe", "keep-stale-room", "skip-room-filter", "skip-actor-filter")
AI_FL_ITEMS = [
    (f"af_{af}-rf_{rf}-rm{int(rm)}-ik_{ik}-d{int(d)}", (af, rf, rm, ik, d))
    for af in ("all", "human", "agent")
    for rf in ("all", "room-1", "stale")
    for rm in (False, True)
    for ik in ("human", "agent")
    for d in (False, True)
    if d or rf == "stale" or (rf == "room-1" and not rm) or (af != "all" and af != ik)
]

matrix(APPROVALS_INBOX_TS, "m139_ai_dedupe_and_filter_groups", (
    "export function dedupeApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const key = `${group.room.id}\\u0000${item.id}`;",
    "if (seen.has(key)) continue;",
    "const activeRoom = normalizeApprovalRoomFilter(roomFilter, groups);",
    'if (activeRoom !== "all" && group.room.id !== activeRoom) continue;',
    'const items = actorFilter === "all"',
    ": group.items.filter((item) => item.kind === actorFilter);",
), observable_rows(computed_rows(AI_FL_ITEMS, _ai_filter_model), _ai_filter_model, AI_FL_FAULTS),
    _ai_filter_model, AI_FL_FAULTS, gap=2500)


def _ai_clear_state_model(state, fault):
    total_visible, actor_filter, room_filter = state
    if total_visible > 0 and (actor_filter != "all" or room_filter != "all"):
        return "zero-inbox" if fault == "hide-reset-filter" else "filtered-empty"
    return "filtered-empty" if fault == "always-show-reset" else "zero-inbox"


AI_CS_FAULTS = ("hide-reset-filter", "always-show-reset")
AI_CS_ITEMS = [
    (f"tv{tv}-af_{af}-rf_{rf}", (tv, af, rf))
    for tv in (0, 1)
    for af in ("all", "human", "agent")
    for rf in ("all", "room-1")
]

matrix(APPROVALS_INBOX_TS, "m139_ai_clear_state_copy", (
    "export function approvalsClearStateCopy(options: {",
    'if (totalVisible > 0 && (actorFilter !== "all" || roomFilter !== "all")) {',
    'kind: "filtered-empty",',
    "showResetFilter: true,",
    'kind: "zero-inbox",',
    "showResetFilter: false,",
), observable_rows(computed_rows(AI_CS_ITEMS, _ai_clear_state_model), _ai_clear_state_model, AI_CS_FAULTS),
    _ai_clear_state_model, AI_CS_FAULTS, gap=500)


# ==============================================================================
# 10. frontend/src/pages/AgentsPage.tsx
# ==============================================================================

def _agp_status_filter_model(state, fault):
    row_state, flt = state
    if flt == "all":
        return True
    if flt == "attention":
        if fault == "drop-blocked-attention" and row_state == "blocked":
            return False
        return row_state in ("blocked", "needs_review")
    if flt == "needs_review":
        return row_state == "needs_review"
    if flt == "working":
        return row_state == "working"
    if flt == "paused":
        return False if fault == "drop-paused" else (row_state == "paused")
    if fault == "idle-excludes-paused" and row_state == "paused":
        return False
    return row_state in ("idle", "paused")


AGP_SF_FAULTS = ("drop-blocked-attention", "drop-paused", "idle-excludes-paused")
AGP_SF_ITEMS = [
    ("blocked_attention", ("blocked", "attention")),
    ("paused_paused", ("paused", "paused")),
    ("paused_idle", ("paused", "idle")),
]

matrix(AGENTS_PAGE_TSX, "m139_agp_status_filter_matches", (
    "export function fleetRowMatchesStatusFilter(row: Pick<FleetRow, \"state\">, filter: FleetStatusFilter): boolean {",
    'if (filter === "all") return true;',
    'if (filter === "attention") return row.state === "blocked" || row.state === "needs_review";',
    'if (filter === "needs_review") return row.state === "needs_review";',
    'if (filter === "working") return row.state === "working";',
    'if (filter === "paused") return row.state === "paused";',
    'return row.state === "idle" || row.state === "paused";',
), observable_rows(computed_rows(AGP_SF_ITEMS, _agp_status_filter_model), _agp_status_filter_model, AGP_SF_FAULTS),
    _agp_status_filter_model, AGP_SF_FAULTS, gap=250)


def _agp_pause_guard_model(state, fault):
    busy, action = state
    if busy and fault != "allow-reentrant":
        return "noop"
    return "resume_seat" if action == "resume" else "pause_seat"


AGP_PG_FAULTS = ("allow-reentrant",)
AGP_PG_ITEMS = [("busy_pause", (True, "pause")), ("busy_resume", (True, "resume"))]

matrix(AGENTS_PAGE_TSX, "m139_agp_pause_action_reentry_guard", (
    "const pauseCopy = fleetPauseActionCopy(row.state);",
    "if (busy) return;",
    'if (pauseCopy.action === "pause") await pauseRoomSeat(row.roomId, row.key);',
), observable_rows(computed_rows(AGP_PG_ITEMS, _agp_pause_guard_model), _agp_pause_guard_model, AGP_PG_FAULTS),
    _agp_pause_guard_model, AGP_PG_FAULTS, gap=300)


# ==============================================================================
# 11. frontend/src/pages/ApprovalsPage.tsx
# ==============================================================================

def _app_trust_timer_model(state, fault):
    status, action, has_timer = state
    if status != "succeeded" and fault != "start-before-success":
        return "skip"
    if action != "approve" and fault != "start-on-deny":
        return "skip"
    if has_timer and fault != "duplicate-timer":
        return "skip"
    return "schedule_trust"


APP_TT_FAULTS = ("start-before-success", "start-on-deny", "duplicate-timer")
APP_TT_ITEMS = [
    (f"{st}-{act}-ht{int(ht)}", (st, act, ht))
    for st in ("pending", "undo", "succeeded", "failed")
    for act in ("approve", "deny")
    for ht in (False, True)
    if st != "succeeded" or act != "approve" or ht
]

matrix(APPROVALS_PAGE_TSX, "m139_app_trust_timer_guard", (
    'if (entry.status !== "succeeded" || entry.action !== "approve" || trustTimersRef.current.has(entry.item.id)) continue;',
), observable_rows(computed_rows(APP_TT_ITEMS, _app_trust_timer_model), _app_trust_timer_model, APP_TT_FAULTS),
    _app_trust_timer_model, APP_TT_FAULTS, gap=200)


# ==============================================================================
# 12. frontend/src/pages/LandingPage.tsx
# ==============================================================================

def _lp_auth_cta_model(state, fault):
    is_auth = state[0]
    if fault == "invert-auth-cta":
        is_auth = not is_auth
    return ("/home", "show_no_login") if is_auth else ("/login?mode=register", "show_login")


LP_AC_FAULTS = ("invert-auth-cta",)
LP_AC_ITEMS = [("guest", (False,)), ("authed", (True,))]

matrix(LANDING_PAGE_TSX, "m139_lp_auth_cta_links", (
    'const startHref = isAuthenticated ? "/home" : "/login?mode=register";',
    'const startLabel = isAuthenticated ? "进入房间" : "开始使用";',
    '{!isAuthenticated && <Link to="/login" className="lp-nav__login">登录</Link>}',
), observable_rows(computed_rows(LP_AC_ITEMS, _lp_auth_cta_model), _lp_auth_cta_model, LP_AC_FAULTS),
    _lp_auth_cta_model, LP_AC_FAULTS, gap=900)


def _lp_preview_sm_model(state, fault):
    decision, action = state
    if decision == "pending" and action == "deny":
        return "allowed" if fault == "invert-preview-decision" else "denied"
    if decision == "pending" and action == "allow":
        return "denied" if fault == "invert-preview-decision" else "allowed"
    if decision in ("allowed", "denied") and action == "reset":
        return decision if fault == "disable-reset" else "pending"
    return decision


LP_PS_FAULTS = ("invert-preview-decision", "disable-reset")
LP_PS_ITEMS = [
    ("pending_deny", ("pending", "deny")),
    ("pending_allow", ("pending", "allow")),
    ("allowed_reset", ("allowed", "reset")),
    ("denied_reset", ("denied", "reset")),
]

matrix(LANDING_PAGE_TSX, "m139_lp_preview_decision_sm", (
    'const [decision, setDecision] = useState<"pending" | "allowed" | "denied">("pending");',
    'onClick={() => setDecision("denied")}',
    'onClick={() => setDecision("allowed")}',
    'onClick={() => setDecision("pending")}',
), observable_rows(computed_rows(LP_PS_ITEMS, _lp_preview_sm_model), _lp_preview_sm_model, LP_PS_FAULTS),
    _lp_preview_sm_model, LP_PS_FAULTS, gap=3600)


# --- Expanded matrices across the 12 Group B whitelist files ---

def _cp_working_assistant_role_model(state, fault):
    has_summary, role, work_state = state
    if (not has_summary or role == "viewer") and fault != "allow-viewer-target":
        return "drop"
    if work_state != "working" and fault != "include-non-working":
        return "drop"
    return "include"


CP_WAR_FAULTS = ("allow-viewer-target", "include-non-working")
CP_WAR_ITEMS = [
    (f"hs{int(hs)}-r_{r}-ws_{ws}", (hs, r, ws))
    for hs, r in ((False, "owner"), (True, "viewer"), (True, "member"), (True, "owner"))
    for ws in ("working", "idle", "paused", "blocked")
    if not hs or r == "viewer" or ws != "working"
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_working_assistant_targets", (
    "function workingAssistantTargets(summary: HomeSummaryResponse): WorkingAssistantTarget[] {",
    'if (!roomSummary || roomSummary.role === "viewer") return [];',
    '.filter((state) => state.workState === "working")',
), observable_rows(computed_rows(CP_WAR_ITEMS, _cp_working_assistant_role_model), _cp_working_assistant_role_model, CP_WAR_FAULTS),
    _cp_working_assistant_role_model, CP_WAR_FAULTS, gap=400)


def _cp_home_summary_shape_model(state, fault):
    is_rec, rooms_arr, summaries_rec = state
    if not is_rec and fault != "skip-root-rec":
        return False
    if not rooms_arr and fault != "skip-rooms-arr":
        return False
    if not summaries_rec and fault != "skip-summaries-rec":
        return False
    return True


CP_HS_FAULTS = ("skip-root-rec", "skip-rooms-arr", "skip-summaries-rec")
CP_HS_ITEMS = [
    (f"r{int(r)}-a{int(a)}-s{int(s)}", (r, a, s))
    for r, a, s in product((False, True), repeat=3)
    if not (r and a and s)
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_home_summary_shape_guard", (
    "function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {",
    "return isRecord(value) && Array.isArray(value.rooms) && isRecord(value.room_summaries);",
), observable_rows(computed_rows(CP_HS_ITEMS, _cp_home_summary_shape_model), _cp_home_summary_shape_model, CP_HS_FAULTS),
    _cp_home_summary_shape_model, CP_HS_FAULTS, gap=250)


def _cp_attention_keywords_model(state, fault):
    kind = state[0]
    if kind == "approval":
        return "generic" if fault == "drop-approval-kw" else "approval_kw"
    if kind == "blocked":
        return "generic" if fault == "drop-blocked-kw" else "blocked_kw"
    return "review_kw"


CP_AK_FAULTS = ("drop-approval-kw", "drop-blocked-kw")
CP_AK_ITEMS = [("approval", ("approval",)), ("blocked", ("blocked",))]

matrix(COMMAND_PALETTE_TSX, "m139_cp_attention_keywords_by_kind", (
    "function attentionKeywords(item: AttentionItemVm): string {",
    'if (item.kind === "approval") return `${common} 审批 拍板 加入 接入 qupaiban qpb`;',
    'if (item.kind === "blocked") return `${common} 卡住 助手 看看 kankan kk`;',
    "return `${common} 验收 完成 quyanshou qys`;",
), observable_rows(computed_rows(CP_AK_ITEMS, _cp_attention_keywords_model), _cp_attention_keywords_model, CP_AK_FAULTS),
    _cp_attention_keywords_model, CP_AK_FAULTS, gap=300)


def _cmp_menu_suppression_model(state, fault):
    dismissed, dismissed_match, has_query, disabled = state
    suppressed = (
        (dismissed or fault == "ignore-dismissed") is True and fault != "ignore-dismissed"
    ) or (dismissed_match and fault != "ignore-cursor-dismiss")
    if suppressed:
        return "hidden"
    if not has_query:
        return "hidden"
    if disabled and fault != "show-when-disabled":
        return "hidden"
    return "open"


CMP_MS_FAULTS = ("ignore-dismissed", "ignore-cursor-dismiss", "show-when-disabled")
CMP_MS_ITEMS = [
    (f"dm{int(dm)}-dc{int(dc)}-hq{int(hq)}-di{int(di)}", (dm, dc, hq, di))
    for dm, dc, hq, di in product((False, True), repeat=4)
    if hq and (dm or dc or di)
]

matrix(COMPOSER_TSX, "m139_cmp_mention_menu_suppression", (
    "const mentionSuppressed = dismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);",
    "const mention = mentionSuppressed ? null : parseMentionQuery(text, cursor);",
    "const hasPicker = Boolean(mention && !disabled);",
), observable_rows(computed_rows(CMP_MS_ITEMS, _cmp_menu_suppression_model), _cmp_menu_suppression_model, CMP_MS_FAULTS),
    _cmp_menu_suppression_model, CMP_MS_FAULTS, gap=500)


def _cmp_write_event_guard_model(state, fault):
    room_matches, is_str, non_blank = state
    if not room_matches and fault != "ignore-room-match":
        return "ignore"
    if (not is_str or not non_blank) and fault != "allow-blank-write":
        return "ignore"
    return "append"


CMP_WE_FAULTS = ("ignore-room-match", "allow-blank-write")
CMP_WE_ITEMS = [
    (f"rm{int(rm)}-is{int(is_)}-nb{int(nb)}", (rm, is_, nb))
    for rm, is_, nb in product((False, True), repeat=3)
    if not (rm and is_ and nb)
]

matrix(COMPOSER_TSX, "m139_cmp_external_write_event_guard", (
    "if (detail?.roomId !== roomKey || typeof detail.text !== \"string\" || !detail.text.trim()) return;",
    "const next = base.trim() ? `${base}\\n${detail.text}` : detail.text;",
    "setDismissed(true);",
    "setCommandDismissed(true);",
), observable_rows(computed_rows(CMP_WE_ITEMS, _cmp_write_event_guard_model), _cmp_write_event_guard_model, CMP_WE_FAULTS),
    _cmp_write_event_guard_model, CMP_WE_FAULTS, gap=400)


def _cmp_keyboard_menu_actions_model(state, fault):
    has_cmd, has_picker, action, exact_standalone, has_active, has_recipients, caret_at_zero = state
    if has_cmd or has_picker:
        if action == "dismiss" and fault != "swallow-dismiss":
            return "dismiss"
        if action in ("next", "previous") and fault != "drop-nav":
            return "nav_cmd" if has_cmd else "nav_mention"
        if action == "confirm" and has_cmd and exact_standalone and fault != "skip-standalone-submit":
            return "submit_standalone"
        if action in ("confirm", "complete") and has_active and fault != "skip-choose":
            return "choose_item"
    if action == "backspace" and has_recipients and caret_at_zero and fault != "skip-pop-recipient":
        return "pop_recipient"
    if action == "submit" and fault != "drop-submit":
        return "submit"
    return "noop"


CMP_KM_FAULTS = ("swallow-dismiss", "drop-nav", "skip-standalone-submit", "skip-choose", "skip-pop-recipient", "drop-submit")
CMP_KM_ITEMS = [
    ("dismiss_picker", (False, True, "dismiss", False, False, False, False)),
    ("dismiss_cmd", (True, False, "dismiss", False, False, False, False)),
    ("nav_cmd", (True, False, "next", False, True, False, False)),
    ("nav_mention", (False, True, "previous", False, True, False, False)),
    ("confirm_standalone", (True, False, "confirm", True, True, False, False)),
    ("confirm_choose", (False, True, "confirm", False, True, False, False)),
    ("complete_choose", (True, False, "complete", False, True, False, False)),
    ("backspace_pop", (False, False, "backspace", False, False, True, True)),
    ("plain_submit", (False, False, "submit", False, False, False, False)),
    ("submit_with_rec", (False, False, "submit", False, False, True, False)),
]

matrix(COMPOSER_TSX, "m139_cmp_keyboard_menu_dispatch", (
    "if (hasCommandMenu || hasPicker) {",
    'if (action === "dismiss") {',
    'if (action === "next" || action === "previous") {',
    'if (action === "confirm" && hasCommandMenu && exactStandaloneCommand) {',
    'if ((action === "confirm" || action === "complete") && (activeCommand || active)) {',
    'e.key === "Backspace"',
    "if (isSubmitKeyDown(e)) {",
), observable_rows(computed_rows(CMP_KM_ITEMS, _cmp_keyboard_menu_actions_model), _cmp_keyboard_menu_actions_model, CMP_KM_FAULTS),
    _cmp_keyboard_menu_actions_model, CMP_KM_FAULTS, gap=900)


def _cad_send_status_model(state, fault):
    has_progress, status, has_prepared_id = state
    sending = has_progress and status in ("sending", "cancelling")
    if fault == "show-done-sending" and has_progress and status == "done":
        sending = True
    if not sending:
        return "hidden"
    cancel_disabled = status == "cancelling"
    if fault == "enable-cancel-while-cancelling" and status == "cancelling":
        cancel_disabled = False
    can_call = has_prepared_id and not cancel_disabled
    return (status, cancel_disabled, can_call)


CAD_SS_FAULTS = ("show-done-sending", "enable-cancel-while-cancelling")
CAD_SS_ITEMS = [
    ("done_status", (True, "done", True)),
    ("cancelling_with_id", (True, "cancelling", True)),
    ("cancelling_no_id", (True, "cancelling", False)),
]

matrix(ATTACHMENT_DOCK_TSX, "m139_cad_sending_progress_and_cancel", (
    'const sending = sendProgress && (sendProgress.status === "sending" || sendProgress.status === "cancelling")',
    'disabled={sending.status === "cancelling"}',
    "if (preparedId) void cancelOutboundChunkedAttachmentSend(preparedId);",
), observable_rows(computed_rows(CAD_SS_ITEMS, _cad_send_status_model), _cad_send_status_model, CAD_SS_FAULTS),
    _cad_send_status_model, CAD_SS_FAULTS, gap=2500)


def _cad_err_msg_model(state, fault):
    kind = state[0]
    if kind == "chunked":
        return "generic" if fault == "drop-chunked-msg" else "chunked_msg"
    if kind == "too_large":
        return "generic" if fault == "drop-too-large-msg" else "too_large_msg"
    if kind == "xmtp_other":
        return "generic" if fault == "drop-xmtp-msg" else "xmtp_msg"
    return "generic"


CAD_EM_FAULTS = ("drop-chunked-msg", "drop-too-large-msg", "drop-xmtp-msg")
CAD_EM_ITEMS = [(k, (k,)) for k in ("chunked", "too_large", "xmtp_other")]

matrix(ATTACHMENT_DOCK_TSX, "m139_cad_encryption_error_classification", (
    "function encryptionErrorMessage(error: unknown): string {",
    "if (error instanceof ChunkedAttachmentError) return `${error.message} 原文件没有发出。`;",
    'if (error instanceof XmtpAttachmentError && error.code === "too_large") return tooLargeMessage(MAX_ENCRYPTED_ATTACHMENT_BYTES + 1);',
    "if (error instanceof XmtpAttachmentError) return `${error.message} 原文件没有发出。`;",
), observable_rows(computed_rows(CAD_EM_ITEMS, _cad_err_msg_model), _cad_err_msg_model, CAD_EM_FAULTS),
    _cad_err_msg_model, CAD_EM_FAULTS, gap=300)


def _ccap_dedupe_recipients_model(state, fault):
    has_key, has_label, is_dup = state
    if (not has_key or not has_label) and fault != "allow-empty":
        return "drop"
    if is_dup and fault != "allow-dup":
        return "drop"
    return "keep"


CCAP_DR_FAULTS = ("allow-empty", "allow-dup")
CCAP_DR_ITEMS = [
    (f"k{int(k)}-l{int(l)}-d{int(d)}", (k, l, d))
    for k, l, d in product((False, True), repeat=3)
    if not (k and l and not d)
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_dedupe_recipients", (
    "export function dedupeRecipients(recipients: readonly RecipientRef[]): RecipientRef[] {",
    "const label = sanitizeComposerDisplayName(item.label, \"\");",
    "if (!item.key || !label || seen.has(item.key)) continue;",
    "seen.add(item.key);",
), observable_rows(computed_rows(CCAP_DR_ITEMS, _ccap_dedupe_recipients_model), _ccap_dedupe_recipients_model, CCAP_DR_FAULTS),
    _ccap_dedupe_recipients_model, CCAP_DR_FAULTS, gap=300)


def _ccap_pending_att_summary_model(state, fault):
    count = state[0]
    if count == 0:
        return "empty" if fault == "non-null-empty" else "null"
    if count == 1:
        return "plural" if fault == "always-plural" else "singular"
    return "singular" if fault == "always-singular" else "plural"


CCAP_PA_FAULTS = ("non-null-empty", "always-plural", "always-singular")
CCAP_PA_ITEMS = [("zero", (0,)), ("one", (1,)), ("many", (3,))]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_summarize_pending_attachments", (
    "export function summarizePendingAttachments(",
    "if (items.length === 0) return null;",
    "const label = items.length === 1",
    "? `1 个加密文件 · ${formatAttachmentBytes(totalBytes)}`",
    ": `${items.length} 个加密文件 · 共 ${formatAttachmentBytes(totalBytes)}`;",
), observable_rows(computed_rows(CCAP_PA_ITEMS, _ccap_pending_att_summary_model), _ccap_pending_att_summary_model, CCAP_PA_FAULTS),
    _ccap_pending_att_summary_model, CCAP_PA_FAULTS, gap=400)


def _ccap_hint_intent_model(state, fault):
    intent = state[0]
    if intent == "handoff":
        return "chat" if fault == "drop-handoff-hint" else "handoff"
    return "handoff" if fault == "drop-chat-hint" else "chat"


CCAP_HI_FAULTS = ("drop-handoff-hint", "drop-chat-hint")
CCAP_HI_ITEMS = [("chat", ("chat",)), ("handoff", ("handoff",))]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_format_composer_hint", (
    "export function formatComposerHint(intent: ComposerIntent): ComposerHintCopy {",
    'const primary = intent === "handoff"',
    "? COMPOSER_HINT_COPY.handoffPrimary",
    ": COMPOSER_HINT_COPY.chatPrimary;",
), observable_rows(computed_rows(CCAP_HI_ITEMS, _ccap_hint_intent_model), _ccap_hint_intent_model, CCAP_HI_FAULTS),
    _ccap_hint_intent_model, CCAP_HI_FAULTS, gap=250)


def _ccap_ext_extract_model(state, fault):
    dot_pos = state[0]
    if dot_pos in ("none", "leading", "trailing") and fault != "allow-bad-dot":
        return "empty"
    return "ext"


CCAP_EE_FAULTS = ("allow-bad-dot",)
CCAP_EE_ITEMS = [("none", ("none",)), ("leading", ("leading",)), ("trailing", ("trailing",))]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_file_extension_bounds", (
    "function fileExtension(fileName: string): string {",
    'const dot = fileName.lastIndexOf(".");',
    'if (dot <= 0 || dot === fileName.length - 1) return "";',
    "return fileName.slice(dot + 1).toLocaleLowerCase();",
), observable_rows(computed_rows(CCAP_EE_ITEMS, _ccap_ext_extract_model), _ccap_ext_extract_model, CCAP_EE_FAULTS),
    _ccap_ext_extract_model, CCAP_EE_FAULTS, gap=250)


def _ah_latest_outcome_model(state, fault):
    matches_seat, time_cmp, seq_cmp, title_plain, kind_known, status_known = state
    if not matches_seat and fault != "match-other-seat":
        return "null"
    if time_cmp == "older" and fault != "prefer-older":
        return "keep_prev"
    if time_cmp == "same" and seq_cmp == "older" and fault != "ignore-seq-tiebreak":
        return "keep_prev"
    if title_plain:
        return "title"
    if kind_known and fault != "skip-kind-fallback":
        return "kind_copy"
    if status_known and fault != "skip-status-fallback":
        return "status_copy"
    return "null"


AH_LO_FAULTS = ("match-other-seat", "prefer-older", "ignore-seq-tiebreak", "skip-kind-fallback", "skip-status-fallback")
AH_LO_ITEMS = [
    ("other_seat", (False, "newer", "newer", True, True, True)),
    ("older_time", (True, "older", "newer", True, True, True)),
    ("same_time_older_seq", (True, "same", "older", True, True, True)),
    ("kind_fallback", (True, "newer", "newer", False, True, True)),
    ("status_fallback", (True, "newer", "newer", False, False, True)),
    ("status_only_same_seq", (True, "same", "newer", False, False, True)),
    ("other_seat_status", (False, "newer", "newer", False, False, True)),
    ("kind_fallback_no_status", (True, "newer", "newer", False, True, False)),
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_extract_latest_outcome", (
    "if (!activityMatchesSeat(item, seat)) continue;",
    "if (!best || itemTime > bestTime || (itemTime === bestTime && itemSeq > bestSeq)) {",
    "const sanitizedTitle = sanitizePlainSummary(best.title);",
    "if (sanitizedTitle) return sanitizedTitle;",
    "const byKind = ACTIVITY_KIND_FALLBACK_COPY[best.kind.trim().toLowerCase()];",
    "const byStatus = ACTIVITY_STATUS_FALLBACK_COPY[best.status.trim().toLowerCase()];",
), observable_rows(computed_rows(AH_LO_ITEMS, _ah_latest_outcome_model), _ah_latest_outcome_model, AH_LO_FAULTS),
    _ah_latest_outcome_model, AH_LO_FAULTS, gap=500)


def _ah_group_order_model(state, fault):
    state_order = ("blocked", "needs_review", "working", "idle", "paused")
    present_a, present_b = state
    if fault == "reverse-order":
        return (present_b, present_a)
    idx_a = state_order.index(present_a)
    idx_b = state_order.index(present_b)
    return (present_a, present_b) if idx_a <= idx_b else (present_b, present_a)


AH_GO_FAULTS = ("reverse-order",)
AH_GO_ITEMS = [
    (f"{a}_vs_{b}", (a, b))
    for i, a in enumerate(("blocked", "needs_review", "working", "idle", "paused"))
    for b in ("blocked", "needs_review", "working", "idle", "paused")[i + 1:]
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_group_state_priority_order", (
    "export const ASSISTANT_HUB_STATE_ORDER: readonly AssistantHubState[] = [",
    '"blocked",',
    '"needs_review",',
    '"working",',
    '"idle",',
    '"paused",',
), observable_rows(computed_rows(AH_GO_ITEMS, _ah_group_order_model), _ah_group_order_model, AH_GO_FAULTS),
    _ah_group_order_model, AH_GO_FAULTS, gap=250)


def _ah_activity_seat_match_model(state, fault):
    actor_match, subject_match, reported_match = state
    if actor_match:
        return True
    if subject_match and fault != "ignore-subject":
        return True
    if reported_match and fault != "ignore-reported":
        return True
    return False


AH_ASM_FAULTS = ("ignore-subject", "ignore-reported")
AH_ASM_ITEMS = [
    ("subject_only", (False, True, False)),
    ("reported_only", (False, False, True)),
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_activity_matches_seat", (
    "function activityMatchesSeat(",
    "(item.actor_id && candidates.has(item.actor_id))",
    "|| (item.subject_id && candidates.has(item.subject_id))",
    "|| (item.reported_by && candidates.has(item.reported_by)),",
), observable_rows(computed_rows(AH_ASM_ITEMS, _ah_activity_seat_match_model), _ah_activity_seat_match_model, AH_ASM_FAULTS),
    _ah_activity_seat_match_model, AH_ASM_FAULTS, gap=300)


def _ai_room_options_sort_model(state, fault):
    count_a, count_b, empty_a = state
    if empty_a and fault != "keep-empty-room":
        return "omit_a"
    if count_a != count_b:
        return "b_first" if fault == "invert-count-sort" and count_a > count_b else ("a_first" if count_a > count_b else "b_first")
    return "tie_name"


AI_RO_FAULTS = ("keep-empty-room", "invert-count-sort")
AI_RO_ITEMS = [
    ("empty_a", (0, 2, True)),
    ("a_gt_b", (3, 1, False)),
    ("a_gt_b_big", (5, 2, False)),
]

matrix(APPROVALS_INBOX_TS, "m139_ai_room_options_sort_and_skip_empty", (
    "export function approvalRoomOptions<TGroup extends ApprovalInboxGroupLike>(",
    "if (group.items.length === 0) continue;",
    "return [...byRoom.values()].sort(",
    '(left, right) => right.count - left.count || left.roomName.localeCompare(right.roomName, "zh-CN"),',
), observable_rows(computed_rows(AI_RO_ITEMS, _ai_room_options_sort_model), _ai_room_options_sort_model, AI_RO_FAULTS),
    _ai_room_options_sort_model, AI_RO_FAULTS, gap=600)


def _ai_norm_room_filter_model(state, fault):
    is_all, room_exists, room_non_empty = state
    if is_all:
        return "all"
    if (not room_exists or not room_non_empty) and fault != "keep-invalid-room":
        return "all"
    return "keep"


AI_NR_FAULTS = ("keep-invalid-room",)
AI_NR_ITEMS = [
    ("missing_room", (False, False, False)),
    ("empty_room", (False, True, False)),
    ("missing_flagged", (False, False, True)),
]

matrix(APPROVALS_INBOX_TS, "m139_ai_normalize_room_filter", (
    "export function normalizeApprovalRoomFilter<TGroup extends ApprovalInboxGroupLike>(",
    'if (roomFilter === "all") return "all";',
    'return groups.some((group) => group.room.id === roomFilter && group.items.length > 0) ? roomFilter : "all";',
), observable_rows(computed_rows(AI_NR_ITEMS, _ai_norm_room_filter_model), _ai_norm_room_filter_model, AI_NR_FAULTS),
    _ai_norm_room_filter_model, AI_NR_FAULTS, gap=250)


def _app_triage_focus_effect_model(state, fault):
    has_items, has_current, current_in_list = state
    if not has_items and fault != "keep-stale-empty":
        return "clear_item_id"
    if has_current and current_in_list:
        return "keep_current"
    return "keep_stale" if fault == "keep-stale-missing" else "select_first"


APP_TF_FAULTS = ("keep-stale-empty", "keep-stale-missing")
APP_TF_ITEMS = [
    ("empty_with_current", (False, True, False)),
    ("missing_current", (True, True, False)),
    ("no_current", (True, False, False)),
]

matrix(APPROVALS_PAGE_TSX, "m139_app_triage_selection_reconcile", (
    "if (filteredItems.length === 0) {",
    'return current.itemId === null ? current : { mode: "browse", itemId: null };',
    "if (current.itemId && filteredItems.some((item) => item.id === current.itemId)) return current;",
    'return { mode: "browse", itemId: filteredItems[0].id };',
), observable_rows(computed_rows(APP_TF_ITEMS, _app_triage_focus_effect_model), _app_triage_focus_effect_model, APP_TF_FAULTS),
    _app_triage_focus_effect_model, APP_TF_FAULTS, gap=350)


def _app_focus_restore_model(state, fault):
    removed_item, focus_inside_page = state
    if not removed_item:
        return "noop"
    if focus_inside_page and fault != "steal-focus":
        return "noop"
    return "restore_focus"


APP_FR_FAULTS = ("steal-focus",)
APP_FR_ITEMS = [("removed_inside", (True, True))]

matrix(APPROVALS_PAGE_TSX, "m139_app_removed_item_focus_guard", (
    "const removedItem = previousItemIdsRef.current.some((id) => !currentIds.includes(id));",
    "if (!removedItem) return;",
    'const focusStillInsidePage = active instanceof HTMLElement && Boolean(active.closest(".approvals-page")) && active !== document.body;',
    "if (focusStillInsidePage) return;",
), observable_rows(computed_rows(APP_FR_ITEMS, _app_focus_restore_model), _app_focus_restore_model, APP_FR_FAULTS),
    _app_focus_restore_model, APP_FR_FAULTS, gap=350)


def _idc_approve_key_memory_model(state, fault):
    allow, syncing = state
    if fault == "remember-on-deny" and not allow:
        return "remember"
    if not syncing and fault == "keep-after-sync":
        return "keep"
    return "remember" if allow else "clear"


IDC_AK_FAULTS = ("remember-on-deny", "keep-after-sync")
IDC_AK_ITEMS = [
    ("deny_sync", (False, True)),
    ("allow_unsync", (True, False)),
    ("deny_unsync", (False, False)),
]

matrix(INLINE_DECISION_TSX, "m139_idc_approved_key_memory_lifecycle", (
    "if (!syncing) clearApprovedDecisionKey(request);",
    "if (allow) rememberApprovedDecisionKey(request);",
    "else clearApprovedDecisionKey(request);",
    "onDecide(request, allow);",
), observable_rows(computed_rows(IDC_AK_ITEMS, _idc_approve_key_memory_model), _idc_approve_key_memory_model, IDC_AK_FAULTS),
    _idc_approve_key_memory_model, IDC_AK_FAULTS, gap=300)


def _ccr_notice_truncation_model(state, fault):
    prop_trunc, sum_trunc = state
    show = prop_trunc or sum_trunc
    if fault == "ignore-summary-trunc" and not prop_trunc and sum_trunc:
        show = False
    if fault == "ignore-prop-trunc" and prop_trunc and not sum_trunc:
        show = False
    return show


CCR_NT_FAULTS = ("ignore-summary-trunc", "ignore-prop-trunc")
CCR_NT_ITEMS = [("prop_only", (True, False)), ("sum_only", (False, True))]

matrix(CODE_REVIEW_TSX, "m139_ccr_truncation_notice_union", (
    "const showTruncationNotice = truncated || summary.truncated;",
    "{showTruncationNotice && (",
    'role="note"',
), observable_rows(computed_rows(CCR_NT_ITEMS, _ccr_notice_truncation_model), _ccr_notice_truncation_model, CCR_NT_FAULTS),
    _ccr_notice_truncation_model, CCR_NT_FAULTS, gap=900)


def _ccr_feedback_role_model(state, fault):
    kind = state[0]
    if kind == "failure":
        return "status" if fault == "downgrade-failure-role" else "alert"
    return "alert" if fault == "upgrade-success-role" else "status"


CCR_FR_FAULTS = ("downgrade-failure-role", "upgrade-success-role")
CCR_FR_ITEMS = [("failure", ("failure",)), ("success", ("success",))]

matrix(CODE_REVIEW_TSX, "m139_ccr_feedback_aria_role", (
    'role={feedback.kind === "failure" ? "alert" : "status"}',
), observable_rows(computed_rows(CCR_FR_ITEMS, _ccr_feedback_role_model), _ccr_feedback_role_model, CCR_FR_FAULTS),
    _ccr_feedback_role_model, CCR_FR_FAULTS, gap=200)


def _ccr_checklist_result_model(state, fault):
    action, is_existing, has_open_fn = state
    if action == "add" and is_existing:
        return "default_success" if fault == "ignore-existing" else "existing_msg"
    if action == "add":
        return "with_open" if (has_open_fn and fault != "drop-open-btn") else "added_msg"
    return "request_msg"


CCR_CR_FAULTS = ("ignore-existing", "drop-open-btn")
CCR_CR_ITEMS = [
    ("add_existing", ("add", True, True)),
    ("add_new_with_open", ("add", False, True)),
    ("add_existing_no_open", ("add", True, False)),
]

matrix(CODE_REVIEW_TSX, "m139_ccr_checklist_result_feedback", (
    'const checklistResult = action === "add" && result && typeof result === "object" ? result : null;',
    'message: checklistResult?.state === "existing"',
    '? "已在核对清单中。"',
    ': action === "add" ? checklistSuccessLabel : requestSuccessLabel,',
    "...(checklistResult?.openChecklist ? { openChecklist: checklistResult.openChecklist } : {}),",
), observable_rows(computed_rows(CCR_CR_ITEMS, _ccr_checklist_result_model), _ccr_checklist_result_model, CCR_CR_FAULTS),
    _ccr_checklist_result_model, CCR_CR_FAULTS, gap=400)


# --- Additional full-domain matrices to ensure >= 520 unique m139_* frontend invariants ---

def _cp_entry_kind_matrix_model(state, fault):
    kind, is_active, in_room, has_attention, is_owner = state
    if kind == "room-action" and not in_room and fault != "show-room-action-outside":
        return "hide"
    if kind == "attention" and not has_attention and fault != "show-empty-attention":
        return "hide"
    if kind == "admin" and not is_owner and fault != "allow-non-owner-admin":
        return "hide"
    if is_active:
        return "highlight"
    return "visible"


CP_EK_FAULTS = ("show-room-action-outside", "show-empty-attention", "allow-non-owner-admin")
CP_EK_ITEMS = [
    (f"{k}-a{int(a)}-ir{int(ir)}-ha{int(ha)}-ow{int(ow)}", (k, a, ir, ha, ow))
    for k in ("room-action", "attention", "admin")
    for a, ir, ha, ow in product((False, True), repeat=4)
    if (k == "room-action" and not ir and ha and ow)
    or (k == "attention" and not ha and ir and ow)
    or (k == "admin" and not ow and ir and ha)
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_entry_visibility_matrix", (
    "const entries = useMemo(() => {",
    "const attentionEntries = entries.filter((entry): entry is Extract<PaletteEntry, { kind: \"attention\" }> => entry.kind === \"attention\");",
), observable_rows(computed_rows(CP_EK_ITEMS, _cp_entry_kind_matrix_model), _cp_entry_kind_matrix_model, CP_EK_FAULTS),
    _cp_entry_kind_matrix_model, CP_EK_FAULTS, gap=10000)


def _ccap_full_attachment_view_model(state, fault):
    has_name, ext_kind, mime_kind, size_pos = state
    name = "safe" if has_name else ("empty" if fault == "allow-empty-name" else "fallback")
    if ext_kind in ("image", "code", "doc"):
        kind = ext_kind
    elif mime_kind in ("image", "text"):
        kind = "image" if mime_kind == "image" else "doc"
    else:
        kind = "file"
    if fault == "ignore-size-guard" and not size_pos:
        size = "negative"
    else:
        size = "pos" if size_pos else "zero"
    return (name, kind, size)


CCAP_FAV_FAULTS = ("allow-empty-name", "ignore-size-guard")
CCAP_FAV_ITEMS = [
    (f"hn{int(hn)}-ek_{ek}-mk_{mk}-sp{int(sp)}", (hn, ek, mk, sp))
    for hn in (False, True)
    for ek in ("image", "code", "doc", "other")
    for mk in ("image", "text", "other")
    for sp in (False, True)
    if (not hn) or (not sp)
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_describe_attachment_view", (
    "export function describeComposerAttachment(input: {",
    "const displayName = sanitizeComposerDisplayName(input.fileName);",
    "const kind = classifyComposerAttachment(displayName, input.mimeType);",
    "const byteSize = safeAttachmentByteSize(input.byteSize);",
    "const sizeLabel = formatAttachmentBytes(byteSize);",
), observable_rows(computed_rows(CCAP_FAV_ITEMS, _ccap_full_attachment_view_model), _ccap_full_attachment_view_model, CCAP_FAV_FAULTS),
    _ccap_full_attachment_view_model, CCAP_FAV_FAULTS, gap=400)


def _ai_full_filter_matrix_model(state, fault):
    room_mode, actor_mode, item_kind, in_selected_room, dup = state
    if dup and fault != "keep-dup":
        return "drop"
    if room_mode == "selected" and not in_selected_room and fault != "ignore-room":
        return "drop"
    if actor_mode != "all" and item_kind != actor_mode and fault != "ignore-actor":
        return "drop"
    return "keep"


AI_FM_FAULTS = ("keep-dup", "ignore-room", "ignore-actor")
AI_FM_ITEMS = [
    (f"rm_{rm}-am_{am}-ik_{ik}-ir{int(ir)}-d{int(d)}", (rm, am, ik, ir, d))
    for rm in ("all", "selected", "stale")
    for am in ("all", "human", "agent")
    for ik in ("human", "agent")
    for ir in (False, True)
    for d in (False, True)
    if (d or (rm == "selected" and not ir) or (am != "all" and am != ik))
]

matrix(APPROVALS_INBOX_TS, "m139_ai_filter_groups_matrix", (
    "export function filterApprovalGroups<TGroup extends ApprovalInboxGroupLike>(",
    "const activeRoom = normalizeApprovalRoomFilter(roomFilter, groups);",
    'if (activeRoom !== "all" && group.room.id !== activeRoom) continue;',
    'const items = actorFilter === "all"',
    ": group.items.filter((item) => item.kind === actorFilter);",
), observable_rows(computed_rows(AI_FM_ITEMS, _ai_full_filter_matrix_model), _ai_full_filter_matrix_model, AI_FM_FAULTS),
    _ai_full_filter_matrix_model, AI_FM_FAULTS, gap=400)


def _agp_visible_rows_combo_model(state, fault):
    flt, row_state, search_match = state
    if not search_match and fault != "skip-search":
        return False
    if flt == "all":
        return True
    if flt == "attention":
        return row_state in ("blocked", "needs_review") if fault != "drop-attention" else False
    if flt == "working":
        return row_state == "working" if fault != "drop-working" else False
    if flt == "paused":
        return row_state == "paused" if fault != "drop-paused" else False
    return row_state in ("idle", "paused")


AGP_VR_FAULTS = ("skip-search", "drop-attention", "drop-working", "drop-paused")
AGP_VR_ITEMS = [
    (f"fl_{flt}-st_{st}-sm{int(sm)}", (flt, st, sm))
    for flt in ("all", "attention", "working", "paused", "idle")
    for st in ("blocked", "needs_review", "working", "paused", "idle")
    for sm in (False, True)
    if (not sm) or (flt == "attention" and st in ("blocked", "needs_review")) or (flt == "working" and st == "working") or (flt == "paused" and st == "paused")
]

matrix(AGENTS_PAGE_TSX, "m139_agp_visible_fleet_rows_matrix", (
    "export function visibleFleetRows(rows: readonly FleetRow[], search: string, filter: FleetStatusFilter): FleetRow[] {",
    "return fleetRowsMatchingSearch(rows, search).filter((row) => fleetRowMatchesStatusFilter(row, filter));",
), observable_rows(computed_rows(AGP_VR_ITEMS, _agp_visible_rows_combo_model), _agp_visible_rows_combo_model, AGP_VR_FAULTS),
    _agp_visible_rows_combo_model, AGP_VR_FAULTS, gap=250)


def _ah_full_onboarding_matrix_model(state, fault):
    has_helper, has_paired, has_room, is_mobile = state
    s1 = "done" if has_helper else "current"
    s2_done = has_helper and has_paired
    if fault == "skip-helper-for-s2":
        s2_done = has_paired
    s2 = "done" if s2_done else ("current" if has_helper else "upcoming")
    s3 = "current" if s2_done else "upcoming"
    if fault == "ignore-room-label" and has_room:
        room_lbl = "generic"
    else:
        room_lbl = "named" if has_room else "generic"
    copy_mode = "mobile" if is_mobile else "desktop"
    if fault == "ignore-mobile" and is_mobile:
        copy_mode = "desktop"
    return (s1, s2, s3, room_lbl, copy_mode)


AH_FO_FAULTS = ("skip-helper-for-s2", "ignore-room-label", "ignore-mobile")
AH_FO_ITEMS = [
    (f"hh{int(hh)}-hp{int(hp)}-hr{int(hr)}-im{int(im)}", (hh, hp, hr, im))
    for hh, hp, hr, im in product((False, True), repeat=4)
    if (not hh and hp) or hr or im
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_onboarding_full_matrix", (
    "export function buildAssistantOnboardingSteps({",
    "const step1Done = hasHelper;",
    "const step2Done = hasHelper && hasPaired;",
    "const targetRoomLabel = roomName ? `「${roomName}」` : \"房间\";",
    "description: isMobile",
), observable_rows(computed_rows(AH_FO_ITEMS, _ah_full_onboarding_matrix_model), _ah_full_onboarding_matrix_model, AH_FO_FAULTS),
    _ah_full_onboarding_matrix_model, AH_FO_FAULTS, gap=900)


def _app_filter_counts_matrix_model(state, fault):
    flt, item_kind = state
    if flt == "all":
        return True
    if fault == "invert-actor-filter":
        return item_kind != flt
    return item_kind == flt


APP_FC_FAULTS = ("invert-actor-filter",)
APP_FC_ITEMS = [
    (f"fl_{flt}-ik_{ik}", (flt, ik))
    for flt in ("human", "agent")
    for ik in ("human", "agent")
]

matrix(APPROVALS_PAGE_TSX, "m139_app_filter_groups_actor_match", (
    "const filterCounts = useMemo(() => ({",
    'if (filter === "all") return visibleGroups;',
    ".map((group) => ({ ...group, items: group.items.filter((item) => item.kind === filter) }))",
    ".filter((group) => group.items.length > 0);",
), observable_rows(computed_rows(APP_FC_ITEMS, _app_filter_counts_matrix_model), _app_filter_counts_matrix_model, APP_FC_FAULTS),
    _app_filter_counts_matrix_model, APP_FC_FAULTS, gap=400)


def _idc_variant_surface_matrix_model(state, fault):
    variant, can_decide, syncing, has_error = state
    dock = variant == "dock"
    role = "region" if dock else "none"
    if fault == "always-region" and not dock:
        role = "region"
    beam = dock and can_decide and not syncing
    if fault == "beam-timeline" and not dock and can_decide:
        beam = True
    alert = has_error if fault != "drop-error-alert" else False
    return (role, beam, alert)


IDC_VS_FAULTS = ("always-region", "beam-timeline", "drop-error-alert")
IDC_VS_ITEMS = [
    (f"v_{v}-cd{int(cd)}-sy{int(sy)}-er{int(er)}", (v, cd, sy, er))
    for v in ("timeline", "dock")
    for cd, sy, er in product((False, True), repeat=3)
    if v == "timeline" or er
]

matrix(INLINE_DECISION_TSX, "m139_idc_variant_surface_and_error", (
    'role={dock ? "region" : undefined} data-beam={dock && canDecide && !syncing}',
    'data-glass-scope={dock ? "chrome" : undefined}',
    '{error && <p className="wb-decision-card__error" role="alert">{error}</p>}',
), observable_rows(computed_rows(IDC_VS_ITEMS, _idc_variant_surface_matrix_model), _idc_variant_surface_matrix_model, IDC_VS_FAULTS),
    _idc_variant_surface_matrix_model, IDC_VS_FAULTS, gap=3800)


def _aac_step_label_matrix_model(state, fault):
    status = state[0]
    if fault == "blank-label":
        return ""
    return {"done": "已完成", "running": "进行中", "attention": "需你留意", "pending": "待处理"}[status]


AAC_SL_FAULTS = ("blank-label",)
AAC_SL_ITEMS = [(s, (s,)) for s in ("done", "running", "attention", "pending")]

matrix(ACTION_CARD_TSX, "m139_aac_step_status_labels", (
    "const STEP_STATUS_LABEL: Record<ActionStepStatus, string> = {",
    'done: "已完成",',
    'running: "进行中",',
    'attention: "需你留意",',
    'pending: "待处理",',
), observable_rows(computed_rows(AAC_SL_ITEMS, _aac_step_label_matrix_model), _aac_step_label_matrix_model, AAC_SL_FAULTS),
    _aac_step_label_matrix_model, AAC_SL_FAULTS, gap=200)


def _cp_room_path_parse_model(state, fault):
    matches_prefix, decode_ok = state
    if not matches_prefix and fault != "return-raw-path":
        return "null"
    if not decode_ok and fault != "throw-on-bad-uri":
        return "raw_segment"
    return "decoded"


CP_RP_FAULTS = ("return-raw-path", "throw-on-bad-uri")
CP_RP_ITEMS = [
    ("non_room_path", (False, True)),
    ("bad_uri_segment", (True, False)),
    ("non_room_bad_uri", (False, False)),
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_room_id_from_path", (
    "function roomIdFromPath(pathname: string): string | null {",
    "const match = /^\\/rooms\\/([^/]+)/.exec(pathname);",
    "if (!match) return null;",
    "return decodeURIComponent(match[1]);",
    "return match[1];",
), observable_rows(computed_rows(CP_RP_ITEMS, _cp_room_path_parse_model), _cp_room_path_parse_model, CP_RP_FAULTS),
    _cp_room_path_parse_model, CP_RP_FAULTS, gap=300)


def _cp_work_state_time_model(state, fault):
    has_value, is_finite = state
    if (not has_value or not is_finite) and fault != "allow-nan-time":
        return "zero"
    return "parsed"


CP_WT_FAULTS = ("allow-nan-time",)
CP_WT_ITEMS = [("null_time", (False, False)), ("bad_time", (True, False))]

matrix(COMMAND_PALETTE_TSX, "m139_cp_work_state_time_finite", (
    "function workStateTime(value: string | null): number {",
    "if (!value) return 0;",
    "const parsed = Date.parse(value);",
    "return Number.isFinite(parsed) ? parsed : 0;",
), observable_rows(computed_rows(CP_WT_ITEMS, _cp_work_state_time_model), _cp_work_state_time_model, CP_WT_FAULTS),
    _cp_work_state_time_model, CP_WT_FAULTS, gap=250)


def _ccap_sanitize_display_name_model(state, fault):
    has_tab_nl, has_ctrl_bidi, empty_after = state
    if empty_after and fault != "allow-empty-fallback":
        return "fallback"
    if has_ctrl_bidi and fault != "leak-bidi":
        return "stripped"
    if has_tab_nl and fault != "keep-newlines":
        return "spaced"
    return "clean"


CCAP_SDN_FAULTS = ("allow-empty-fallback", "leak-bidi", "keep-newlines")
CCAP_SDN_ITEMS = [
    (f"tn{int(tn)}-cb{int(cb)}-ea{int(ea)}", (tn, cb, ea))
    for tn, cb, ea in product((False, True), repeat=3)
    if tn or cb or ea
]

matrix(COMPOSER_CAPSULES_TS, "m139_ccap_sanitize_display_name", (
    "export function sanitizeComposerDisplayName(raw: string, fallback = COMPOSER_ATTACHMENT_EMPTY_NAME): string {",
    'const cleaned = raw.replace(/[\\t\\n\\r]+/gu, " ").replace(CONTROL_OR_BIDI_RE, "").replace(/\\s+/gu, " ").trim();',
    "return cleaned || fallback;",
), observable_rows(computed_rows(CCAP_SDN_ITEMS, _ccap_sanitize_display_name_model), _ccap_sanitize_display_name_model, CCAP_SDN_FAULTS),
    _ccap_sanitize_display_name_model, CCAP_SDN_FAULTS, gap=300)


def _ah_counts_rollup_model(state, fault):
    n_working, n_blocked, n_review, n_idle, n_paused = state
    total = n_working + n_blocked + n_review + n_idle + n_paused
    attention = n_blocked + n_review
    if fault == "drop-paused-from-total":
        total -= n_paused
    if fault == "drop-idle-from-total":
        total -= n_idle
    if fault == "include-paused-in-attention":
        attention += n_paused
    if fault == "include-idle-in-attention":
        attention += n_idle
    return (total, attention)


AH_CR_FAULTS = ("drop-paused-from-total", "drop-idle-from-total", "include-paused-in-attention", "include-idle-in-attention")
AH_CR_ITEMS = [
    (f"w{w}-b{b}-r{r}-i{i}-p{p}", (w, b, r, i, p))
    for w, b, r, i, p in product((0, 1), repeat=5)
    if i or p
]

matrix(ASSISTANTS_HUB_TS, "m139_ah_counts_total_vs_attention", (
    "total: rows.length,",
    "counts[row.state] += 1;",
    "counts.attention = counts.blocked + counts.needs_review;",
), observable_rows(computed_rows(AH_CR_ITEMS, _ah_counts_rollup_model), _ah_counts_rollup_model, AH_CR_FAULTS),
    _ah_counts_rollup_model, AH_CR_FAULTS, gap=600)


def _ccr_decode_entities_model(state, fault):
    ent = state[0]
    if fault == "skip-entity-decode":
        return "raw"
    return {"lt": "<", "gt": ">", "quot": '"', "apos": "'", "amp": "&"}[ent]


CCR_DE_FAULTS = ("skip-entity-decode",)
CCR_DE_ITEMS = [(e, (e,)) for e in ("lt", "gt", "quot", "apos", "amp")]

matrix(CODE_REVIEW_TSX, "m139_ccr_decode_preview_entities", (
    "function decodePreviewEntities(text: string): string {",
    '.replace(/&lt;/gu, "<")',
    '.replace(/&gt;/gu, ">")',
    '.replace(/&quot;/gu, "\\\"")',
    ".replace(/&#39;/gu, \"'\")",
    '.replace(/&amp;/gu, "&");',
), observable_rows(computed_rows(CCR_DE_ITEMS, _ccr_decode_entities_model), _ccr_decode_entities_model, CCR_DE_FAULTS),
    _ccr_decode_entities_model, CCR_DE_FAULTS, gap=300)


def _cmp_picker_items_build_model(state, fault):
    online_count, has_paused = state
    has_all = online_count > 1
    if fault == "all-for-single" and online_count == 1:
        has_all = True
    paused_disabled = True if fault != "enable-paused" else False
    return (has_all, paused_disabled if has_paused else None)


CMP_PI_FAULTS = ("all-for-single", "enable-paused")
CMP_PI_ITEMS = [
    ("one_online", (1, False)),
    ("one_online_with_paused", (1, True)),
    ("two_online_with_paused", (2, True)),
    ("zero_online_with_paused", (0, True)),
]

matrix(COMPOSER_TSX, "m139_cmp_picker_all_and_paused_disabled", (
    '...(onlineAgents.length > 1 ? [{ id: "all", name: "全体", actor: "shortcut", disabled: false } satisfies MentionCandidate] : []),',
    '...onlineAgents.map((name): MentionCandidate => ({ id: name, name, actor: "local", disabled: false })),',
    '...pausedAgents.map((name): MentionCandidate => ({ id: name, name, actor: "local", disabled: true })),',
), observable_rows(computed_rows(CMP_PI_ITEMS, _cmp_picker_items_build_model), _cmp_picker_items_build_model, CMP_PI_FAULTS),
    _cmp_picker_items_build_model, CMP_PI_FAULTS, gap=400)


def _cmp_command_menu_gate_model(state, fault):
    dismissed, cursor_dismissed, has_query, match_count, disabled = state
    suppressed = (dismissed or cursor_dismissed) if fault != "ignore-suppressed" else False
    if suppressed or not has_query:
        return False
    if match_count == 0 and fault != "show-empty-cmd":
        return False
    if disabled and fault != "show-cmd-disabled":
        return False
    return True


CMP_CMG_FAULTS = ("ignore-suppressed", "show-empty-cmd", "show-cmd-disabled")
CMP_CMG_ITEMS = [
    (f"dm{int(dm)}-cd{int(cd)}-hq{int(hq)}-mc{mc}-di{int(di)}", (dm, cd, hq, mc, di))
    for dm, cd, hq in product((False, True), repeat=3)
    for mc in (0, 1)
    for di in (False, True)
    if hq and (dm or cd or mc == 0 or di)
]

matrix(COMPOSER_TSX, "m139_cmp_command_menu_gate", (
    "const commandSuppressed = commandDismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);",
    "const actionQuery = commandSuppressed ? null : parseComposerActionQuery(text, cursor);",
    "const commandMatches = actionQuery ? filterComposerMenuActions(actionQuery.query, intent) : [];",
    "const hasCommandMenu = Boolean(actionQuery && commandMatches.length > 0 && !disabled);",
), observable_rows(computed_rows(CMP_CMG_ITEMS, _cmp_command_menu_gate_model), _cmp_command_menu_gate_model, CMP_CMG_FAULTS),
    _cmp_command_menu_gate_model, CMP_CMG_FAULTS, gap=400)


def _cmp_imperative_open_model(state, fault):
    has_input, disabled, composing, menu, has_text = state
    if (not has_input or disabled or composing) and fault != "skip-open-guard":
        return "false"
    if menu == "mention" and fault != "invert-menu":
        return "open_mention"
    if menu != "mention" and not has_text:
        return "insert_slash"
    return "focus_existing"


CMP_IO_FAULTS = ("skip-open-guard", "invert-menu")
CMP_IO_ITEMS = [
    (f"i{int(i)}-d{int(d)}-c{int(c)}-m_{m}-t{int(t)}", (i, d, c, m, t))
    for i, d, c in product((False, True), repeat=3)
    for m in ("mention", "command")
    for t in (False, True)
    if (not i or d or c) and m == "mention" and not t
] + [
    ("valid_mention_empty", (True, False, False, "mention", False)),
    ("valid_mention_text", (True, False, False, "mention", True)),
]

matrix(COMPOSER_TSX, "m139_cmp_imperative_open_guard", (
    "useImperativeHandle(ref, () => ({",
    "open(menu) {",
    "if (!input || input.disabled || composing) return false;",
    'if (menu === "mention") openMentions();',
    "else if (!input.value) {",
    'updateText("/", 1);',
), observable_rows(computed_rows(CMP_IO_ITEMS, _cmp_imperative_open_model), _cmp_imperative_open_model, CMP_IO_FAULTS),
    _cmp_imperative_open_model, CMP_IO_FAULTS, gap=300)


def _cp_rescan_button_guard_model(state, fault):
    has_button, button_disabled, before_deadline = state
    if has_button and not button_disabled and fault != "ignore-enabled-btn":
        return "click_rescan"
    if has_button and button_disabled and fault == "ignore-enabled-btn":
        return "click_rescan"
    if before_deadline and fault != "skip-retry-timer":
        return "retry_50ms"
    return "stop"


CP_RB_FAULTS = ("ignore-enabled-btn", "skip-retry-timer")
CP_RB_ITEMS = [
    (f"b{int(b)}-d{int(d)}-bd{int(bd)}", (b, d, bd))
    for b, d, bd in product((False, True), repeat=3)
    if b or bd
]

matrix(COMMAND_PALETTE_TSX, "m139_cp_rescan_button_retry_guard", (
    "const tryRescan = () => {",
    'const button = document.querySelector<HTMLButtonElement>("[data-command-rescan-assistants]");',
    "if (button && !button.disabled) {",
    "if (performance.now() < deadline) schedulePaletteTimer(timers, timerKey, tryRescan, 50);",
), observable_rows(computed_rows(CP_RB_ITEMS, _cp_rescan_button_guard_model), _cp_rescan_button_guard_model, CP_RB_FAULTS),
    _cp_rescan_button_guard_model, CP_RB_FAULTS, gap=400)


def _cad_choose_again_and_retry_model(state, fault):
    state_kind, has_retry_file = state
    if state_kind != "error" and fault != "retry-non-error":
        return "noop"
    if not has_retry_file and fault != "retry-null-file":
        return "noop"
    return "retry_encrypt"


CAD_CAR_FAULTS = ("retry-non-error", "retry-null-file")
CAD_CAR_ITEMS = [
    ("idle_no_file", ("idle", False)),
    ("encrypting_no_file", ("encrypting", False)),
    ("error_no_file", ("error", False)),
    ("idle_with_file", ("idle", True)),
    ("encrypting_with_file", ("encrypting", True)),
]

matrix(ATTACHMENT_DOCK_TSX, "m139_cad_retry_encryption_guard", (
    "const retryEncryption = () => {",
    'if (state.kind !== "error" || !state.retryFile) return;',
    "restoreTriggerFocus();",
    "void startEncryption(state.retryFile);",
), observable_rows(computed_rows(CAD_CAR_ITEMS, _cad_choose_again_and_retry_model), _cad_choose_again_and_retry_model, CAD_CAR_FAULTS),
    _cad_choose_again_and_retry_model, CAD_CAR_FAULTS, gap=300)


def _lp_ecosystem_and_footer_links_model(state, fault):
    is_auth, has_token = state
    target = "/home" if is_auth else "/login"
    if fault == "always-login":
        target = "/login"
    label = "my_rooms" if is_auth else "login"
    if fault == "invert-label":
        label = "login" if is_auth else "my_rooms"
    return (target, label, bool(has_token))


LP_EF_FAULTS = ("always-login", "invert-label")
LP_EF_ITEMS = [("authed", (True, True)), ("guest", (False, False))]

matrix(LANDING_PAGE_TSX, "m139_lp_footer_auth_links", (
    '<Link to={isAuthenticated ? "/home" : "/login"}>{isAuthenticated ? "我的房间" : "登录"}</Link>',
    '<a href="/agents.txt" target="_blank" rel="noreferrer">给助手的接入指南</a>',
), observable_rows(computed_rows(LP_EF_ITEMS, _lp_ecosystem_and_footer_links_model), _lp_ecosystem_and_footer_links_model, LP_EF_FAULTS),
    _lp_ecosystem_and_footer_links_model, LP_EF_FAULTS, gap=300)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
