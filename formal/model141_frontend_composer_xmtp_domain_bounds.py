"""Bounded Wave 204A frontend composer, XMTP, and pure domain contracts (model141).

Anchors only already-merged production files on origin/main,
zero overlap with all open PRs (#585/#588/#591/#596/#597/#598):

- frontend/src/lib/domain/composerCapsules.ts
- frontend/src/lib/domain/composerCommands.ts
- frontend/src/lib/domain/xmtpSession.ts
- frontend/src/lib/xmtp/attachmentMessages.ts
- frontend/src/lib/domain/riskTier.ts
- frontend/src/lib/domain/mentions.ts
- frontend/src/lib/domain/pendingRequests.ts
- frontend/src/lib/domain/roomQuiet.ts
- frontend/src/lib/domain/roomShortcuts.ts
- frontend/src/lib/domain/systemMessageText.ts
- frontend/src/lib/domain/triageActions.ts
- frontend/src/lib/domain/codeBlockSummary.ts
- frontend/src/lib/domain/cloudInvite.ts
- frontend/src/lib/domain/roomChecklist.ts

All family IDs use the unique prefix ``m141_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave204a-frontend-composer-xmtp-domain-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

CAPSULES_TS = "frontend/src/lib/domain/composerCapsules.ts"
COMMANDS_TS = "frontend/src/lib/domain/composerCommands.ts"
XMTP_SESSION_TS = "frontend/src/lib/domain/xmtpSession.ts"
ATTACH_MSG_TS = "frontend/src/lib/xmtp/attachmentMessages.ts"
RISK_TIER_TS = "frontend/src/lib/domain/riskTier.ts"
MENTIONS_TS = "frontend/src/lib/domain/mentions.ts"
PENDING_REQ_TS = "frontend/src/lib/domain/pendingRequests.ts"
ROOM_QUIET_TS = "frontend/src/lib/domain/roomQuiet.ts"
ROOM_SHORTCUTS_TS = "frontend/src/lib/domain/roomShortcuts.ts"
SYS_MSG_TS = "frontend/src/lib/domain/systemMessageText.ts"
TRIAGE_TS = "frontend/src/lib/domain/triageActions.ts"
CODE_BLOCK_TS = "frontend/src/lib/domain/codeBlockSummary.ts"
CLOUD_INVITE_TS = "frontend/src/lib/domain/cloudInvite.ts"
CHECKLIST_TS = "frontend/src/lib/domain/roomChecklist.ts"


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
# 1. frontend/src/lib/domain/composerCapsules.ts
# ==============================================================================

def _cc_classify_model(state, fault):
    ext_kind, mime_kind = state
    if ext_kind == "image" and fault != "skip-ext-img":
        return "image"
    if ext_kind == "code" and fault != "skip-ext-code":
        return "code"
    if ext_kind == "doc" and fault != "skip-ext-doc":
        return "document"
    if mime_kind == "image/" and fault != "skip-mime-img":
        return "image"
    if mime_kind == "text/" and fault != "skip-mime-text":
        return "document"
    if mime_kind == "pdf" and fault != "skip-mime-pdf":
        return "document"
    return "file"


CC_CL_FAULTS = ("skip-ext-img", "skip-ext-code", "skip-ext-doc", "skip-mime-img", "skip-mime-text", "skip-mime-pdf")
CC_CL_ITEMS = [
    (f"ext_{e}-mime_{m}", (e, m))
    for e in ("image", "code", "doc", "other")
    for m in ("image/", "text/", "pdf", "other")
]

matrix(CAPSULES_TS, "m141_cc_classify_attachment", (
    "export function classifyComposerAttachment(fileName: string, mimeType = \"\"): ComposerAttachmentKind {",
    'if (ext && IMAGE_EXTS.has(ext)) return "image";',
    'if (ext && CODE_EXTS.has(ext)) return "code";',
    'if (ext && DOC_EXTS.has(ext)) return "document";',
    'if (normalizedMime.startsWith("image/")) return "image";',
    'if (normalizedMime.startsWith("text/")) return "document";',
    'if (normalizedMime === "application/pdf") return "document";',
), observable_rows(computed_rows(CC_CL_ITEMS, _cc_classify_model), _cc_classify_model, CC_CL_FAULTS),
    _cc_classify_model, CC_CL_FAULTS, gap=800)


def _cc_draft_summary_model(state, fault):
    is_empty, has_att, lines_bucket, is_long = state
    can_send = (not is_empty or has_att) and fault != "skip-send-gate"
    if is_long and fault != "skip-long-meta":
        meta = "lines_and_chars"
    elif lines_bucket == "ge3" and fault != "skip-multiline-meta":
        meta = "lines_only"
    else:
        meta = "none"
    return f"cs{int(can_send)}-{meta}"


CC_DS_FAULTS = ("skip-send-gate", "skip-long-meta", "skip-multiline-meta")
CC_DS_ITEMS = [
    (f"e{int(e)}-a{int(a)}-{lb}-lg{int(lg)}", (e, a, lb, lg))
    for e, a in product((False, True), repeat=2)
    for lb in ("0", "1", "ge3")
    for lg in (False, True)
    if not (e and (lb != "0" or lg))
]

matrix(CAPSULES_TS, "m141_cc_draft_summary", (
    "const isEmpty = trimmed.length === 0;",
    "const canSend = !isEmpty || input.hasAttachment;",
    "const isLong = charCount >= threshold;",
    ": lineCount >= 3",
), observable_rows(computed_rows(CC_DS_ITEMS, _cc_draft_summary_model), _cc_draft_summary_model, CC_DS_FAULTS),
    _cc_draft_summary_model, CC_DS_FAULTS, gap=500)


def _cc_slash_trigger_model(state, fault):
    existing_slash, empty_text, ends_newline = state
    if existing_slash and fault != "skip-focus-existing":
        return "focus-existing"
    if empty_text and fault != "skip-empty-open":
        return "open_bare"
    if ends_newline and fault != "skip-ends-nl":
        return "open_append_slash"
    return "open_newline_slash"


CC_ST_FAULTS = ("skip-focus-existing", "skip-empty-open", "skip-ends-nl")
CC_ST_ITEMS = [
    (f"ex{int(ex)}-em{int(em)}-nl{int(nl)}", (ex, em, nl))
    for ex, em, nl in product((False, True), repeat=3)
    if not (em and (ex or nl))
]

matrix(CAPSULES_TS, "m141_cc_slash_quick_trigger", (
    "if (/(?:^|\\n)\\/[^\\s/]*$/u.test(before)) {",
    'return { kind: "focus-existing", nextText: text, nextCursor: bounded };',
    "if (!text) {",
    'const needsNewline = text.length > 0 && !text.endsWith("\\n");',
), observable_rows(computed_rows(CC_ST_ITEMS, _cc_slash_trigger_model), _cc_slash_trigger_model, CC_ST_FAULTS),
    _cc_slash_trigger_model, CC_ST_FAULTS, gap=600)


def _cc_capsule_state_model(state, fault):
    disabled, has_mention, has_cmd, intent = state
    m_active = (not disabled and has_mention) and fault != "skip-mention-disable"
    c_active = (not disabled and has_cmd) and fault != "skip-cmd-disable"
    note = "handoff" if (intent == "handoff" and fault != "skip-intent-note") else "chat"
    return f"m{int(m_active)}-c{int(c_active)}-{note}"


CC_CS_FAULTS = ("skip-mention-disable", "skip-cmd-disable", "skip-intent-note")
CC_CS_ITEMS = [
    (f"d{int(d)}-m{int(m)}-c{int(c)}-{i}", (d, m, c, i))
    for d, m, c in product((False, True), repeat=3)
    for i in ("chat", "handoff")
]

matrix(CAPSULES_TS, "m141_cc_capsule_state", (
    "export function computeComposerCapsuleState(input: {",
    "mentionActive: !input.disabled && input.hasMentionMenu,",
    "actionsActive: !input.disabled && input.hasCommandMenu,",
    'modeNote: input.intent === "handoff"',
), observable_rows(computed_rows(CC_CS_ITEMS, _cc_capsule_state_model), _cc_capsule_state_model, CC_CS_FAULTS),
    _cc_capsule_state_model, CC_CS_FAULTS, gap=600)


# ==============================================================================
# 2. frontend/src/lib/domain/composerCommands.ts
# ==============================================================================

def _cmd_parse_line_model(state, fault):
    token, has_ws_sep, has_assignee, has_arg = state
    if not has_ws_sep and has_arg and fault != "skip-ws-sep":
        return "none"
    if token == "todo" and fault != "skip-todo":
        return "checklist_assignee" if (has_assignee and fault != "skip-assignee") else "checklist_plain"
    if token == "search" and fault != "skip-search":
        return "search_query" if (has_arg and fault != "skip-query") else "search_empty"
    if token in ("invite", "lock", "handoff"):
        if has_arg and fault != "skip-noarg-gate":
            return "none"
        return f"cmd_{token}"
    return "none"


CMD_PL_FAULTS = ("skip-ws-sep", "skip-todo", "skip-assignee", "skip-search", "skip-query", "skip-noarg-gate")
CMD_PL_ITEMS = [
    (f"{tk}-ws{int(ws)}-as{int(a)}-arg{int(arg)}", (tk, ws, a, arg))
    for tk in ("todo", "search", "invite", "lock", "handoff", "unknown")
    for ws, a, arg in product((False, True), repeat=3)
    if (tk == "todo" or not a) and (ws or arg)
]

matrix(COMMANDS_TS, "m141_cmd_parse_line_command", (
    "const rest = line.slice(token.length);",
    "if (rest && !/^\\s/u.test(rest)) return null;",
    'const todo = commandRest(line, "/待办");',
    'const search = commandRest(line, "/搜索");',
    "if (rest !== null && !rest.trim()) return command;",
), observable_rows(computed_rows(CMD_PL_ITEMS, _cmd_parse_line_model), _cmd_parse_line_model, CMD_PL_FAULTS),
    _cmd_parse_line_model, CMD_PL_FAULTS, gap=1400)


def _cmd_standalone_remove_model(state, fault):
    has_before, has_after, trailing_eol = state
    standalone = (not has_before and not has_after) and fault != "skip-standalone"
    if trailing_eol == "crlf" and fault != "skip-crlf":
        rm = "drop_crlf"
    elif trailing_eol == "lf" and fault != "skip-lf":
        rm = "drop_lf"
    elif has_before and fault != "skip-prev-lf":
        rm = "drop_prev_lf"
    else:
        rm = "drop_slice"
    return f"st{int(standalone)}-{rm}"


CMD_SR_FAULTS = ("skip-standalone", "skip-crlf", "skip-lf", "skip-prev-lf")
CMD_SR_ITEMS = [
    (f"b{int(b)}-a{int(a)}-{e}", (b, a, e))
    for b, a in product((False, True), repeat=2)
    for e in ("crlf", "lf", "none")
]

matrix(COMMANDS_TS, "m141_cmd_standalone_and_remove", (
    "export function isStandaloneComposerCommand(input: string, match: ComposerCommandMatch): boolean {",
    "return !input.slice(0, match.start).trim() && !input.slice(match.end).trim();",
    'if (input[end] === "\\r" && input[end + 1] === "\\n") end += 2;',
    'else if (input[end] === "\\n") end += 1;',
    'else if (start > 0 && input[start - 1] === "\\n") {',
), observable_rows(computed_rows(CMD_SR_ITEMS, _cmd_standalone_remove_model), _cmd_standalone_remove_model, CMD_SR_FAULTS),
    _cmd_standalone_remove_model, CMD_SR_FAULTS, gap=600)


def _cmd_serialize_model(state, fault):
    blank_label, dup_key, intent, ends_punct = state
    prefix = "emit_recipient" if (not blank_label and not dup_key and fault != "skip-dedupe") else "skip_recipient"
    if intent == "handoff" and fault != "skip-handoff":
        suffix = "keep_punct" if (ends_punct and fault != "skip-punct") else "add_period"
        return f"{prefix}-handoff-{suffix}"
    return f"{prefix}-chat"


CMD_SZ_FAULTS = ("skip-dedupe", "skip-handoff", "skip-punct")
CMD_SZ_ITEMS = [
    (f"bl{int(bl)}-dk{int(dk)}-{i}-ep{int(ep)}", (bl, dk, i, ep))
    for bl, dk in product((False, True), repeat=2)
    for i in ("chat", "handoff")
    for ep in (False, True)
    if i == "handoff" or not ep
]

matrix(COMMANDS_TS, "m141_cmd_serialize_submission", (
    "const sentence = /[。！？!?]$/u.test(body) ? body : `${body}。`;",
    "if (!recipient.label.trim() || seen.has(recipient.key)) return false;",
    'const body = submission.intent === "handoff" ? handoffText(submission.text) : submission.text;',
), observable_rows(computed_rows(CMD_SZ_ITEMS, _cmd_serialize_model), _cmd_serialize_model, CMD_SZ_FAULTS),
    _cmd_serialize_model, CMD_SZ_FAULTS, gap=800)


# ==============================================================================
# 3. frontend/src/lib/domain/xmtpSession.ts
# ==============================================================================

def _xs_reducer_model(state, fault):
    kind, event_type, has_reason = state
    if event_type == "lock" and fault != "skip-lock":
        return "locked"
    if event_type == "connect" and fault != "skip-connect":
        return "connecting"
    if kind == "locked" and fault != "skip-locked-absorb":
        return "locked"
    if event_type == "groupMissing" and fault != "skip-missing":
        return "noGroup"
    if event_type == "notInGroup" and fault != "skip-not-in-group":
        return "notInGroup"
    if event_type == "ready" and fault != "skip-ready":
        return "ready"
    if event_type == "failed" and fault != "skip-failed":
        return "error_reason" if (has_reason and fault != "drop-reason") else "error_plain"
    return kind


XS_FAULTS = ("skip-lock", "skip-connect", "skip-locked-absorb", "skip-missing", "skip-not-in-group", "skip-ready", "skip-failed", "drop-reason")
XS_ITEMS = [
    (f"{k}-{ev}-r{int(r)}", (k, ev, r))
    for k in ("locked", "connecting", "noGroup", "notInGroup", "ready", "error")
    for ev in ("lock", "connect", "groupMissing", "notInGroup", "ready", "failed")
    for r in (False, True)
    if ev == "failed" or not r
]

matrix(XMTP_SESSION_TS, "m141_xs_session_reducer", (
    'if (event.type === "lock") return lockedXmtpSession;',
    'if (event.type === "connect") return { kind: "connecting" };',
    'if (state.kind === "locked") return state;',
    'case "groupMissing": return { kind: "noGroup" };',
    'case "notInGroup": return { kind: "notInGroup", groupId: event.groupId };',
    'case "ready": return { kind: "ready", groupId: event.groupId };',
    'case "failed": return {',
), observable_rows(computed_rows(XS_ITEMS, _xs_reducer_model), _xs_reducer_model, XS_FAULTS),
    _xs_reducer_model, XS_FAULTS, gap=500)


# ==============================================================================
# 4. frontend/src/lib/xmtp/attachmentMessages.ts
# ==============================================================================

def _xam_validate_transfer_model(state, fault):
    is_record, id_ok, name_ok, mime_ok, size_ok, created_ok, crypto_ok = state
    if not is_record and fault != "skip-record":
        return "invalid"
    if not id_ok and fault != "skip-id":
        return "invalid"
    if not name_ok and fault != "skip-name":
        return "invalid"
    if not mime_ok and fault != "skip-mime":
        return "invalid"
    if not size_ok and fault != "skip-size":
        return "invalid"
    if not created_ok and fault != "skip-created":
        return "invalid"
    if not crypto_ok and fault != "skip-crypto":
        return "invalid"
    return "valid_frozen"


XAM_VT_FAULTS = ("skip-record", "skip-id", "skip-name", "skip-mime", "skip-size", "skip-created", "skip-crypto")
XAM_VT_ITEMS = [
    (f"r{int(r)}-i{int(i)}-n{int(n)}-m{int(m)}-s{int(s)}-c{int(c)}-k{int(k)}", (r, i, n, m, s, c, k))
    for r, i, n, m, s, c, k in product((False, True), repeat=7)
    if (int(not r) + int(not i) + int(not n) + int(not m) + int(not s) + int(not c) + int(not k)) <= 1
]

matrix(ATTACH_MSG_TS, "m141_xam_validate_transfer", (
    "if (!record) throw invalidAttachment();",
    'if (typeof id !== "string" || !id.trim() || id.length > 96) throw invalidAttachment();',
    'if (typeof fileName !== "string" || !fileName.trim() || fileName.length > 512) throw invalidAttachment();',
    'if (typeof mimeType !== "string" || mimeType.length > 200) throw invalidAttachment();',
    'if (typeof byteSize !== "number" || !Number.isSafeInteger(byteSize) || byteSize < 0 || byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) {',
    'if (createdAt !== undefined && (typeof createdAt !== "string" || Number.isNaN(Date.parse(createdAt)))) throw invalidAttachment();',
    "envelope = parseXmtpAttachmentEnvelope(record.envelope);",
), observable_rows(computed_rows(XAM_VT_ITEMS, _xam_validate_transfer_model), _xam_validate_transfer_model, XAM_VT_FAULTS),
    _xam_validate_transfer_model, XAM_VT_FAULTS, gap=900)


def _xam_parse_model(state, fault):
    has_prefix, size_ok, json_ok, v_and_kind_ok, text_is_str, transfer_ok = state
    if not has_prefix and fault != "skip-prefix":
        return "none"
    if not size_ok and fault != "skip-size-cap":
        return "invalid"
    if not json_ok and fault != "skip-json":
        return "invalid"
    if not v_and_kind_ok and fault != "skip-v-kind":
        return "invalid"
    if not text_is_str and fault != "skip-text-str":
        return "invalid"
    if not transfer_ok and fault != "skip-transfer":
        return "invalid"
    return "attachment"


XAM_PM_FAULTS = ("skip-prefix", "skip-size-cap", "skip-json", "skip-v-kind", "skip-text-str", "skip-transfer")
XAM_PM_ITEMS = [
    (f"p{int(p)}-s{int(s)}-j{int(j)}-vk{int(vk)}-t{int(t)}-tr{int(tr)}", (p, s, j, vk, t, tr))
    for p, s, j, vk, t, tr in product((False, True), repeat=6)
    if (int(not p) + int(not s) + int(not j) + int(not vk) + int(not t) + int(not tr)) <= 1
]

matrix(ATTACH_MSG_TS, "m141_xam_parse_message", (
    "if (!content.startsWith(MESSAGE_PREFIX)) return { kind: \"none\" };",
    "if (byteLength(content) > MAX_INLINE_ATTACHMENT_MESSAGE_BYTES) return { kind: \"invalid\" };",
    'if (!record || record.v !== 1 || record.kind !== "encrypted-attachment") return { kind: "invalid" };',
    'if (typeof record.text !== "string") return { kind: "invalid" };',
    "attachment: validateTransfer(record.attachment),",
), observable_rows(computed_rows(XAM_PM_ITEMS, _xam_parse_model), _xam_parse_model, XAM_PM_FAULTS),
    _xam_parse_model, XAM_PM_FAULTS, gap=800)


def _xam_prepare_model(state, fault):
    cached, parsed_kind = state
    if cached and fault != "skip-cache":
        return "cached_text"
    if parsed_kind == "none" and fault != "skip-none":
        return "raw_content"
    if parsed_kind == "invalid" and fault != "skip-invalid":
        return "placeholder"
    return "cache_and_text"


XAM_PR_FAULTS = ("skip-cache", "skip-none", "skip-invalid")
XAM_PR_ITEMS = [
    (f"c{int(c)}-{pk}", (c, pk))
    for c in (False, True)
    for pk in ("none", "invalid", "attachment")
]

matrix(ATTACH_MSG_TS, "m141_xam_prepare_incoming", (
    "const cached = payloadByMessageId.get(messageId);",
    "if (cached) return cached.text;",
    'if (parsed.kind === "none") return content;',
    'if (parsed.kind === "invalid") return "【无法打开的附件】";',
    "payloadByMessageId.set(messageId, parsed.message);",
), observable_rows(computed_rows(XAM_PR_ITEMS, _xam_prepare_model), _xam_prepare_model, XAM_PR_FAULTS),
    _xam_prepare_model, XAM_PR_FAULTS, gap=500)


# ==============================================================================
# 5. frontend/src/lib/domain/riskTier.ts
# ==============================================================================

def _rt_risk_split_model(state, fault):
    raw_value = state
    if raw_value == "high" and fault != "skip-high":
        return "high:solo"
    if raw_value == "medium" and fault != "skip-medium":
        return "medium:batchable"
    return "low:batchable"


RT_FAULTS = ("skip-high", "skip-medium")
RT_ITEMS = [("high", "high"), ("medium", "medium"), ("low", "low"), ("unknown", "unknown"), ("null", "null")]

matrix(RISK_TIER_TS, "m141_rt_risk_tier_and_split", (
    'return value === "high" || value === "medium" ? value : "low";',
    'if (tier === "high") return "发送/发布类 · 请单独看";',
    'if (tier === "medium") return "起草等你看";',
    'if (riskTierOf(item.riskLevel) === "high") solo.push(item);',
), observable_rows(computed_rows(RT_ITEMS, _rt_risk_split_model), _rt_risk_split_model, RT_FAULTS),
    _rt_risk_split_model, RT_FAULTS, gap=600)


# ==============================================================================
# 6. frontend/src/lib/domain/mentions.ts
# ==============================================================================

def _mn_candidates_model(state, fault):
    source_kind, is_removed, is_paused, dup_name, has_active_agent = state
    if source_kind == "seat" and is_removed and fault != "skip-removed-seat":
        return "excluded"
    if source_kind == "system" and fault != "skip-system-excl":
        return "excluded"
    if dup_name and fault != "skip-dup":
        return "excluded"
    dis = (source_kind == "seat" and is_paused) and fault != "skip-paused-flag"
    add_all = has_active_agent and fault != "skip-all-shortcut"
    return f"emit-d{int(dis)}-all{int(add_all)}"


MN_FAULTS = ("skip-removed-seat", "skip-system-excl", "skip-dup", "skip-paused-flag", "skip-all-shortcut")
MN_ITEMS = [
    (f"{sk}-rm{int(rm)}-ps{int(ps)}-dp{int(dp)}-aa{int(aa)}", (sk, rm, ps, dp, aa))
    for sk in ("seat", "human", "system")
    for rm, ps, dp, aa in product((False, True), repeat=4)
    if (sk == "seat" or (not rm and not ps))
    and (not rm or (not ps and not dp))
]

matrix(MENTIONS_TS, "m141_mn_candidates_build", (
    "if (!candidate.name || seen.has(candidate.name)) return;",
    'if (seat.group_status === "removed") continue;',
    "disabled: Boolean(seat.paused_at),",
    'if (participant.sender_type === "system") continue;',
    'if (candidates.some(({ actor, disabled }) => !disabled && (actor === "local" || actor === "cloud"))) {',
), observable_rows(computed_rows(MN_ITEMS, _mn_candidates_model), _mn_candidates_model, MN_FAULTS),
    _mn_candidates_model, MN_FAULTS, gap=900)


# ==============================================================================
# 7. frontend/src/lib/domain/pendingRequests.ts
# ==============================================================================

def _pr_pending_model(state, fault):
    status, kind, name_source, encrypted = state
    if (status != "pending" or kind not in ("human", "agent")) and fault != "skip-pending-filter":
        return "excluded"
    if kind == "agent":
        label = "lookup" if (name_source == "primary" and fault != "skip-agent-lookup") else "fallback_cloud"
        return f"agent:{label}"
    label = name_source if fault != "skip-human-name" else "fallback_collab"
    enc = "enc_copy" if (encrypted and fault != "skip-enc-copy") else "plain_copy"
    return f"human:{label}:{enc}"


PR_FAULTS = ("skip-pending-filter", "skip-agent-lookup", "skip-human-name", "skip-enc-copy")
PR_ITEMS = [
    (f"{st}-{k}-{ns}-e{int(e)}", (st, k, ns, e))
    for st in ("pending", "approved")
    for k in ("human", "agent", "other")
    for ns in ("primary", "secondary", "none")
    for e in (False, True)
    if (st == "pending" or (k == "human" and ns == "primary" and not e))
    and (k != "agent" or (ns != "secondary" and not e))
    and (k != "other" or (ns == "primary" and not e))
]

matrix(PENDING_REQ_TS, "m141_pr_pending_and_decision_answers", (
    'if (kind === "agent") {',
    "approve: encrypted",
    '.filter((row) => row.status === "pending" && (row.kind === "human" || row.kind === "agent"))',
    'displayName: row.kind === "agent" ? lookupName(row.token) || "云端助手" : humanApplicantName(row) || "协作者",',
), observable_rows(computed_rows(PR_ITEMS, _pr_pending_model), _pr_pending_model, PR_FAULTS),
    _pr_pending_model, PR_FAULTS, gap=1400)


# ==============================================================================
# 8. frontend/src/lib/domain/roomQuiet.ts
# ==============================================================================

def _rq_quiet_model(state, fault):
    quiet_until, record_at, mounted_cmp = state
    active = quiet_until in ("future", "sentinel") and fault != "skip-active-cmp"
    if quiet_until == "sentinel" and fault != "skip-sentinel-label":
        label = "until_open"
    elif quiet_until != "null" and fault != "skip-hour-label":
        label = "one_hour"
    else:
        label = "empty"
    clear_on_open = (
        quiet_until == "sentinel"
        and record_at
        and mounted_cmp == "before"
        and fault != "skip-clear-guard"
    )
    return f"a{int(active)}-{label}-c{int(clear_on_open)}"


RQ_FAULTS = ("skip-active-cmp", "skip-sentinel-label", "skip-hour-label", "skip-clear-guard")
RQ_ITEMS = [
    (f"{qu}-ra{int(ra)}-{mc}", (qu, ra, mc))
    for qu in ("null", "past", "future", "sentinel")
    for ra in (False, True)
    for mc in ("before", "after")
]

matrix(ROOM_QUIET_TS, "m141_rq_quiet_active_and_clear", (
    "export function isRoomQuietActive(quietUntil: number | null, nowMs: number): boolean {",
    "return quietUntil !== null && quietUntil > nowMs;",
    'if (quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL) return "安静到我打开它";',
    "return input.quietUntil === ROOM_QUIET_UNTIL_OPEN_SENTINEL",
    "&& input.quietRecordAt !== null",
    "&& input.quietRecordAt < input.mountedAtMs;",
), observable_rows(computed_rows(RQ_ITEMS, _rq_quiet_model), _rq_quiet_model, RQ_FAULTS),
    _rq_quiet_model, RQ_FAULTS, gap=900)


# ==============================================================================
# 9. frontend/src/lib/domain/roomShortcuts.ts
# ==============================================================================

def _rs_shortcut_model(state, fault):
    blocked, ctrl, meta, shift, can_compose, key = state
    if blocked and fault != "skip-block-guard":
        return "none"
    if ctrl or meta:
        if key == "." and not shift and (ctrl != meta) and fault != "skip-inspector":
            return "inspector"
        return "none"
    if not can_compose and fault != "skip-compose-gate":
        return "none"
    if key == "/" and not shift and fault != "skip-slash":
        return "slash"
    if key == "@" and fault != "skip-mention":
        return "mention"
    return "none"


RS_FAULTS = ("skip-block-guard", "skip-inspector", "skip-compose-gate", "skip-slash", "skip-mention")
RS_ITEMS = [
    (f"bl{int(bl)}-c{int(c)}-m{int(m)}-s{int(s)}-cc{int(cc)}-k{k}", (bl, c, m, s, cc, k))
    for bl, c, m, s, cc in product((False, True), repeat=5)
    for k in (".", "/", "@", "x")
    if (not bl or (not c and not m and not s and cc and k in (".", "/")))
    and (k != "x" or (not bl and not c and not m and not s and cc))
]

matrix(ROOM_SHORTCUTS_TS, "m141_rs_shortcut_dispatch", (
    "if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat",
    "|| event.altKey || context.editing || context.overlayOpen) return null;",
    "if (event.ctrlKey || event.metaKey) {",
    'return event.key === "." && !event.shiftKey && event.ctrlKey !== event.metaKey ? "inspector" : null;',
    "if (!context.canCompose) return null;",
    'if (event.key === "/" && !event.shiftKey) return "slash";',
    'if (event.key === "@") return "mention";',
), observable_rows(computed_rows(RS_ITEMS, _rs_shortcut_model), _rs_shortcut_model, RS_FAULTS),
    _rs_shortcut_model, RS_FAULTS, gap=500)


# ==============================================================================
# 10. frontend/src/lib/domain/systemMessageText.ts
# ==============================================================================

def _smt_localize_model(state, fault):
    key = state
    if key == "joined" and fault != "skip-joined":
        return "zh_joined"
    if key == "left" and fault != "skip-left":
        return "zh_left"
    if key == "conn_err" and fault != "skip-conn-err":
        return "zh_conn_err"
    return "passthrough"


SMT_FAULTS = ("skip-joined", "skip-left", "skip-conn-err")
SMT_ITEMS = [("joined", "joined"), ("left", "left"), ("conn_err", "conn_err"), ("other", "other")]

matrix(SYS_MSG_TS, "m141_smt_localize_exact", (
    '"A participant joined the room.": "有新成员加入了房间。可以发消息欢迎他。",',
    '"A participant left the room.": "有成员离开了房间。",',
    '"Connection error": "连接出现异常，请稍后重试。",',
    "return SYSTEM_MESSAGE_ZH[content.trim()] ?? content;",
), observable_rows(computed_rows(SMT_ITEMS, _smt_localize_model), _smt_localize_model, SMT_FAULTS),
    _smt_localize_model, SMT_FAULTS, gap=500)


# ==============================================================================
# 11. frontend/src/lib/domain/triageActions.ts
# ==============================================================================

def _ta_batch_plan_model(state, fault):
    action, has_approval, has_deferrable = state
    if action == "snooze":
        eligible = has_deferrable and fault != "skip-snooze-filter"
    else:
        eligible = has_approval and fault != "skip-approval-filter"
    if not eligible:
        return "empty"
    if has_approval and has_deferrable and fault != "skip-mixed-skip":
        return "ready_partial"
    return "ready_all"


TA_FAULTS = ("skip-snooze-filter", "skip-approval-filter", "skip-mixed-skip")
TA_ITEMS = [
    (f"{act}-ap{int(ap)}-df{int(df)}", (act, ap, df))
    for act in ("approve", "deny", "snooze")
    for ap, df in product((False, True), repeat=2)
]

matrix(TRIAGE_TS, "m141_ta_supports_and_batch_plan", (
    'if (action === "snooze") return item.kind !== "approval";',
    'return item.kind === "approval";',
    "const eligible = selected.filter((item) => triageActionSupportsItem(action, item));",
    "const skippedCount = selected.length - eligible.length;",
    "if (eligible.length === 0) {",
), observable_rows(computed_rows(TA_ITEMS, _ta_batch_plan_model), _ta_batch_plan_model, TA_FAULTS),
    _ta_batch_plan_model, TA_FAULTS, gap=1400)


def _ta_copy_model(state, fault):
    approval_cnt, deferrable_cnt = state
    if approval_cnt == 0 and deferrable_cnt == 0:
        return "none_selected"
    if approval_cnt > 0 and deferrable_cnt > 0 and fault != "skip-mixed":
        return "mixed_note"
    if approval_cnt > 0 and fault != "skip-approval-only":
        return "approval_note"
    return "defer_note"


TA_CP_FAULTS = ("skip-mixed", "skip-approval-only")
TA_CP_ITEMS = [
    (f"ap{a}-df{d}", (a, d))
    for a in (0, 1, 2)
    for d in (0, 1, 2)
    if a > 0 or d > 0
]

matrix(TRIAGE_TS, "m141_ta_selection_consequence_copy", (
    "if (summary.approvalCount > 0 && summary.deferrableCount > 0) {",
    "if (summary.approvalCount > 0) {",
    'return "稍后会先从首页收起，约 30 分钟后回来。5 秒内可撤销。";',
), observable_rows(computed_rows(TA_CP_ITEMS, _ta_copy_model), _ta_copy_model, TA_CP_FAULTS),
    _ta_copy_model, TA_CP_FAULTS, gap=500)


# ==============================================================================
# 12. frontend/src/lib/domain/codeBlockSummary.ts
# ==============================================================================

def _cbs_is_diff_model(state, fault):
    lang_diff, has_marker, has_changed, file_bucket, is_large = state
    is_diff = (
        (lang_diff and fault != "skip-lang-diff")
        or ((has_changed and has_marker) and fault != "skip-heuristic-diff")
    )
    if not is_diff:
        return f"code-lg{int(is_large)}"
    if file_bucket == "one" and fault != "skip-one-file":
        hdr = "one"
    elif file_bucket == "multi" and fault != "skip-multi-file":
        hdr = "multi"
    else:
        hdr = "plain"
    return f"diff-{hdr}-lg{int(is_large)}"


CBS_FAULTS = ("skip-lang-diff", "skip-heuristic-diff", "skip-one-file", "skip-multi-file")
CBS_ITEMS = [
    (f"ld{int(ld)}-hm{int(hm)}-hc{int(hc)}-fb_{fb}-lg{int(lg)}", (ld, hm, hc, fb, lg))
    for ld, hm, hc in product((False, True), repeat=3)
    for fb in ("zero", "one", "multi")
    for lg in (False, True)
    if (ld or (hm and hc)) or (fb == "zero")
]

matrix(CODE_BLOCK_TS, "m141_cbs_is_diff_and_header", (
    'if (normalized === "diff" || normalized === "patch") return true;',
    "return hasChangedLine && (hasHunk || hasFilePair || hasGitHeader);",
    "const isLarge = safeLineCount > LARGE_BLOCK_LINE_THRESHOLD;",
    "files.length === 1",
    ": files.length > 1",
), observable_rows(computed_rows(CBS_ITEMS, _cbs_is_diff_model), _cbs_is_diff_model, CBS_FAULTS),
    _cbs_is_diff_model, CBS_FAULTS, gap=3000)


# ==============================================================================
# 13. frontend/src/lib/domain/cloudInvite.ts
# ==============================================================================

def _ci_reducer_model(state, fault):
    kind, event_type, token_match = state
    if event_type == "reset" and fault != "skip-reset":
        return "idle"
    if event_type == "generate":
        return "generating" if (kind == "idle" and fault != "skip-gen-idle") else kind
    if event_type == "generationFailed":
        return "idle" if (kind == "generating" and fault != "skip-gen-fail") else kind
    if event_type == "generated":
        return "ready" if (kind == "generating" and fault != "skip-gen-ready") else kind
    if kind in ("idle", "generating"):
        return kind
    if not token_match and fault != "skip-token-match":
        return kind
    if kind in ("approved", "denied", "expired") and fault != "skip-terminal-absorb":
        return kind
    if event_type == "copied" and kind != "ready" and fault != "skip-copied-ready":
        return kind
    return event_type


CI_FAULTS = ("skip-reset", "skip-gen-idle", "skip-gen-fail", "skip-gen-ready", "skip-token-match", "skip-terminal-absorb", "skip-copied-ready")
CI_ITEMS = [
    (f"{k}-{ev}-tm{int(tm)}", (k, ev, tm))
    for k in ("idle", "generating", "ready", "copied", "pending", "approved", "denied", "expired")
    for ev in ("reset", "generate", "generationFailed", "generated", "copied", "pending", "approved", "denied", "expired")
    for tm in (False, True)
    if (ev in ("copied", "pending", "approved", "denied", "expired") and k not in ("idle", "generating"))
    or tm
]

matrix(CLOUD_INVITE_TS, "m141_ci_reducer_transitions", (
    'if (event.type === "reset") return { kind: "idle" };',
    'if (event.type === "generate") return state.kind === "idle" ? { kind: "generating" } : state;',
    'if (event.type === "generationFailed") return state.kind === "generating" ? { kind: "idle" } : state;',
    'if (event.type === "generated") {',
    'if (!("token" in state) || !("token" in event) || state.token !== event.token) return state;',
    'if (state.kind === "approved" || state.kind === "denied" || state.kind === "expired") return state;',
    'if (event.type === "copied" && state.kind !== "ready") return state;',
), observable_rows(computed_rows(CI_ITEMS, _ci_reducer_model), _ci_reducer_model, CI_FAULTS),
    _ci_reducer_model, CI_FAULTS, gap=500)


# ==============================================================================
# 14. frontend/src/lib/domain/roomChecklist.ts
# ==============================================================================

def _rcl_status_cycle_model(state, fault):
    status = state
    if status == "doing" and fault != "skip-doing":
        return "needs_review:open"
    if status == "needs_review" and fault != "skip-review":
        return "done:review"
    if status == "done" and fault != "skip-done":
        return "doing:done"
    return "invalid"


RCL_SC_FAULTS = ("skip-doing", "skip-review", "skip-done")
RCL_SC_ITEMS = [("doing", "doing"), ("needs_review", "needs_review"), ("done", "done")]

matrix(CHECKLIST_TS, "m141_rcl_status_cycle_and_mapping", (
    'case "doing": return "needs_review";',
    'case "needs_review": return "done";',
    'case "done": return "doing";',
    'case "doing": return "open";',
    'case "needs_review": return "review";',
    'case "done": return "done";',
), observable_rows(computed_rows(RCL_SC_ITEMS, _rcl_status_cycle_model), _rcl_status_cycle_model, RCL_SC_FAULTS),
    _rcl_status_cycle_model, RCL_SC_FAULTS, gap=2500)


def _rcl_parse_event_model(state, fault):
    header_ok, ids_ok, status_ok, version_ok, dates_ok, del_bool = state
    if not header_ok and fault != "skip-header":
        return "null"
    if not ids_ok and fault != "skip-ids":
        return "null"
    if not status_ok and fault != "skip-status":
        return "null"
    if not version_ok and fault != "skip-version":
        return "null"
    if not dates_ok and fault != "skip-dates":
        return "null"
    if not del_bool and fault != "skip-deleted-bool":
        return "null"
    return "event"


RCL_PE_FAULTS = ("skip-header", "skip-ids", "skip-status", "skip-version", "skip-dates", "skip-deleted-bool")
RCL_PE_ITEMS = [
    (f"h{int(h)}-i{int(i)}-s{int(s)}-v{int(v)}-d{int(d)}-db{int(db)}", (h, i, s, v, d, db))
    for h, i, s, v, d, db in product((False, True), repeat=6)
    if (int(not h) + int(not i) + int(not s) + int(not v) + int(not d) + int(not db)) <= 1
]

matrix(CHECKLIST_TS, "m141_rcl_parse_event", (
    'if (record.v !== 1 || record.kind !== "room-checklist-item") return null;',
    "if (!boundedText(record.roomId, 128)) return null;",
    'if (record.status !== "open" && record.status !== "review" && record.status !== "done") return null;',
    "if (typeof record.version !== \"number\" || !Number.isSafeInteger(record.version) || record.version < 1 || record.version > 1_000_000) return null;",
    "if (!validIso(record.createdAt) || !validIso(record.updatedAt)) return null;",
    'if (typeof record.deleted !== "boolean") return null;',
), observable_rows(computed_rows(RCL_PE_ITEMS, _rcl_parse_event_model), _rcl_parse_event_model, RCL_PE_FAULTS),
    _rcl_parse_event_model, RCL_PE_FAULTS, gap=800)


def _rcl_bind_model(state, fault):
    env_ok, room_match, group_match, sender_ok = state
    if not env_ok and fault != "skip-env":
        return "null"
    if not room_match and fault != "skip-room-match":
        return "null"
    if not group_match and fault != "skip-group-match":
        return "null"
    if not sender_ok and fault != "skip-sender":
        return "null"
    return "bound"


RCL_BN_FAULTS = ("skip-env", "skip-room-match", "skip-group-match", "skip-sender")
RCL_BN_ITEMS = [
    (f"e{int(e)}-r{int(r)}-g{int(g)}-s{int(s)}", (e, r, g, s))
    for e, r, g, s in product((False, True), repeat=4)
]

matrix(CHECKLIST_TS, "m141_rcl_envelope_and_bind", (
    "if (!text.startsWith(ROOM_CHECKLIST_EVENT_PREFIX) || text.length > 8192) return null;",
    "if (!expected.roomId || event.roomId !== expected.roomId) return null;",
    "if (!physicalGroupId || !expectedGroupId || physicalGroupId !== expectedGroupId) return null;",
    "if (!senderInboxId || senderInboxId.length > 80 || /\\s/u.test(senderInboxId)) return null;",
), observable_rows(computed_rows(RCL_BN_ITEMS, _rcl_bind_model), _rcl_bind_model, RCL_BN_FAULTS),
    _rcl_bind_model, RCL_BN_FAULTS, gap=1400)


def _rcl_upsert_materialize_model(state, fault):
    has_prev, same_event_id, ver_cmp, time_cmp, id_cmp, deleted = state
    if has_prev and same_event_id and fault != "skip-dup-event":
        return "noop"
    if not has_prev:
        return "hidden" if (deleted and fault != "skip-deleted-filter") else "visible"
    newer = (
        ver_cmp == "gt"
        or (ver_cmp == "eq" and time_cmp == "gt")
        or (ver_cmp == "eq" and time_cmp == "eq" and id_cmp == "gt")
    )
    if newer and fault != "skip-crdt-win":
        return "hidden" if (deleted and fault != "skip-deleted-filter") else "visible"
    return "keep_prev"


RCL_UM_FAULTS = ("skip-dup-event", "skip-crdt-win", "skip-deleted-filter")
RCL_UM_ITEMS = [
    (f"hp{int(hp)}-se{int(se)}-v{vc}-t{tc}-i{ic}-d{int(d)}", (hp, se, vc, tc, ic, d))
    for hp in (False, True)
    for se in (False, True)
    for vc in ("lt", "eq", "gt")
    for tc in ("lt", "eq", "gt")
    for ic in ("lt", "gt")
    for d in (False, True)
    if (hp or (not se and vc == "eq" and tc == "eq" and ic == "gt"))
    and (not se or (vc == "eq" and tc == "eq" and ic == "gt" and not d))
    and (vc == "eq" or (tc == "eq" and ic == "gt"))
    and (tc == "eq" or ic == "gt")
]

matrix(CHECKLIST_TS, "m141_rcl_compare_upsert_materialize", (
    "if (left.version !== right.version) return left.version - right.version;",
    "if (timeDelta !== 0) return timeDelta;",
    "if (previous?.eventId === event.eventId) return { winners: next, changed: false };",
    "if (!previous || compareRoomChecklistEvents(previous, event) < 0) {",
    ".filter((event) => !event.deleted)",
), observable_rows(computed_rows(RCL_UM_ITEMS, _rcl_upsert_materialize_model), _rcl_upsert_materialize_model, RCL_UM_FAULTS),
    _rcl_upsert_materialize_model, RCL_UM_FAULTS, gap=2500)


# ==============================================================================
# 15. Additional Wave 204A frontend pure domain & XMTP invariants
# ==============================================================================

def _cc_dedupe_pill_model(state, fault):
    has_key, has_label, seen_dup, is_all_key, is_all_label, kind = state
    if (not has_key or not has_label or seen_dup) and fault != "skip-dedupe-filter":
        return "dropped"
    if (is_all_key or is_all_label) and fault != "skip-all-shortcut":
        return "pill_all"
    return "pill_human" if (kind == "human" and fault != "skip-human-kind") else "pill_assistant"


CC_DP_FAULTS = ("skip-dedupe-filter", "skip-all-shortcut", "skip-human-kind")
CC_DP_ITEMS = [
    (f"k{int(k)}-l{int(l)}-d{int(d)}-ak{int(ak)}-al{int(al)}-{kn}", (k, l, d, ak, al, kn))
    for k, l, d, ak, al in product((False, True), repeat=5)
    for kn in ("human", "assistant")
    if (k and l and not d) or (not ak and not al and kn == "human")
]

matrix(CAPSULES_TS, "m141_cc_dedupe_and_recipient_pill", (
    "if (!item.key || !label || seen.has(item.key)) continue;",
    'const isAllShortcut = recipient.key === "all" || label === "全体";',
    'const kindLabel = isAllShortcut ? "全体" : recipient.kind === "human" ? "成员" : "助手";',
), observable_rows(computed_rows(CC_DP_ITEMS, _cc_dedupe_pill_model), _cc_dedupe_pill_model, CC_DP_FAULTS),
    _cc_dedupe_pill_model, CC_DP_FAULTS, gap=1400)


def _cc_safe_size_summary_model(state, fault):
    count, finite, gt_zero = state
    if count == 0 and fault != "skip-empty-null":
        return "null"
    safe = (finite and gt_zero) and fault != "skip-safe-clamp"
    if count == 1 and fault != "skip-singular-label":
        return f"one-s{int(safe)}"
    return f"many-s{int(safe)}"


CC_SS_FAULTS = ("skip-empty-null", "skip-safe-clamp", "skip-singular-label")
CC_SS_ITEMS = [
    (f"c{c}-f{int(f)}-g{int(g)}", (c, f, g))
    for c in (0, 1, 2, 3)
    for f, g in product((False, True), repeat=2)
    if c > 0 or (f and g)
]

matrix(CAPSULES_TS, "m141_cc_safe_byte_size_and_summary", (
    "if (!Number.isFinite(byteSize) || byteSize <= 0) return 0;",
    "if (items.length === 0) return null;",
    "const label = items.length === 1",
), observable_rows(computed_rows(CC_SS_ITEMS, _cc_safe_size_summary_model), _cc_safe_size_summary_model, CC_SS_FAULTS),
    _cc_safe_size_summary_model, CC_SS_FAULTS, gap=2500)


def _cmd_filter_actions_model(state, fault):
    empty_needle, match_label, match_hint, match_keyword = state
    if empty_needle and fault != "skip-empty-all":
        return "all_actions"
    return (
        "included"
        if (
            (match_label and fault != "skip-label")
            or (match_hint and fault != "skip-hint")
            or (match_keyword and fault != "skip-keyword")
        )
        else "excluded"
    )


CMD_FA_FAULTS = ("skip-empty-all", "skip-label", "skip-hint", "skip-keyword")
CMD_FA_ITEMS = [
    (f"en{int(en)}-ml{int(ml)}-mh{int(mh)}-mk{int(mk)}", (en, ml, mh, mk))
    for en, ml, mh, mk in product((False, True), repeat=4)
    if (not en) or (not ml and not mh and not mk)
]

matrix(COMMANDS_TS, "m141_cmd_filter_actions", (
    "export function filterComposerCommandActions(query: string): ComposerCommandAction[] {",
    "if (!needle) return [...COMPOSER_COMMAND_ACTIONS];",
    "action.label.toLocaleLowerCase().includes(needle)",
    "|| action.hint.toLocaleLowerCase().includes(needle)",
    "|| action.keywords.some((keyword) => keyword.toLocaleLowerCase().includes(needle))",
), observable_rows(computed_rows(CMD_FA_ITEMS, _cmd_filter_actions_model), _cmd_filter_actions_model, CMD_FA_FAULTS),
    _cmd_filter_actions_model, CMD_FA_FAULTS, gap=500)


def _cmd_todo_and_query_model(state, fault):
    has_leading_mention, has_title, starts_slash = state
    todo = "with_assignee" if (has_leading_mention and fault != "skip-mention-extract") else "plain_title"
    title_state = "nonempty" if has_title else "empty"
    query_match = "matched" if (starts_slash and fault != "skip-action-regex") else "none"
    return f"{todo}-{title_state}-{query_match}"


CMD_TQ_FAULTS = ("skip-mention-extract", "skip-action-regex")
CMD_TQ_ITEMS = [
    (f"lm{int(lm)}-ht{int(ht)}-ss{int(ss)}", (lm, ht, ss))
    for lm, ht, ss in product((False, True), repeat=3)
]

matrix(COMMANDS_TS, "m141_cmd_todo_parts_and_action_query", (
    "const mention = /^@([^\\s@，。,.:：]+)(?:\\s+|$)/u.exec(trimmed);",
    "if (!mention) return { title: trimmed };",
    "const match = /(?:^|\\n)\\/([^\\s/]*)$/u.exec(text.slice(0, cursor));",
    "if (!match) return null;",
), observable_rows(computed_rows(CMD_TQ_ITEMS, _cmd_todo_and_query_model), _cmd_todo_and_query_model, CMD_TQ_FAULTS),
    _cmd_todo_and_query_model, CMD_TQ_FAULTS, gap=3000)


def _xam_serialize_guards_model(state, fault):
    transfer_ok, text_is_str, byte_len_ok = state
    if not transfer_ok and fault != "skip-transfer-check":
        return "invalid_attachment"
    if not text_is_str and fault != "skip-text-check":
        return "invalid_attachment"
    if not byte_len_ok and fault != "skip-size-check":
        return "transport_too_large"
    return "encoded"


XAM_SG_FAULTS = ("skip-transfer-check", "skip-text-check", "skip-size-check")
XAM_SG_ITEMS = [
    (f"tr{int(tr)}-tx{int(tx)}-bl{int(bl)}", (tr, tx, bl))
    for tr, tx, bl in product((False, True), repeat=3)
]

matrix(ATTACH_MSG_TS, "m141_xam_serialize_guards", (
    "export function serializeEncryptedAttachmentMessage(input: {",
    "const attachment = validateTransfer(input.attachment);",
    'if (typeof input.text !== "string") throw invalidAttachment();',
    "if (byteLength(encoded) > MAX_INLINE_ATTACHMENT_MESSAGE_BYTES) {",
    '"transport_too_large",',
), observable_rows(computed_rows(XAM_SG_ITEMS, _xam_serialize_guards_model), _xam_serialize_guards_model, XAM_SG_FAULTS),
    _xam_serialize_guards_model, XAM_SG_FAULTS, gap=700)


def _xam_cache_lookup_model(state, fault):
    op, has_cached = state
    if op == "lookup":
        return "attachment" if (has_cached and fault != "skip-hit") else "null"
    return "cleared" if fault != "skip-clear" else "stale"


XAM_CL_FAULTS = ("skip-hit", "skip-clear")
XAM_CL_ITEMS = [("lookup-hit", ("lookup", True)), ("lookup-miss", ("lookup", False)), ("clear-filled", ("clear", True))]

matrix(ATTACH_MSG_TS, "m141_xam_lookup_and_clear", (
    "export function encryptedAttachmentForMessage(messageId: string): XmtpAttachmentTransfer | null {",
    "return payloadByMessageId.get(messageId)?.attachment ?? null;",
    "export function clearEncryptedAttachmentMessages(): void {",
    "payloadByMessageId.clear();",
), observable_rows(computed_rows(XAM_CL_ITEMS, _xam_cache_lookup_model), _xam_cache_lookup_model, XAM_CL_FAULTS),
    _xam_cache_lookup_model, XAM_CL_FAULTS, gap=400)


def _mn_parse_query_model(state, fault):
    preceded_by_ws_or_start, has_at, has_nested_at_or_ws, name_matches = state
    if (not preceded_by_ws_or_start or not has_at or has_nested_at_or_ws) and fault != "skip-query-regex":
        return "no_query"
    return "hit" if (name_matches and fault != "skip-casefold-filter") else "miss"


MN_PQ_FAULTS = ("skip-query-regex", "skip-casefold-filter")
MN_PQ_ITEMS = [
    (f"ws{int(ws)}-at{int(at)}-bd{int(bd)}-nm{int(nm)}", (ws, at, bd, nm))
    for ws, at, bd, nm in product((False, True), repeat=4)
]

matrix(MENTIONS_TS, "m141_mn_parse_query_and_filter", (
    "export function parseMentionQuery(text: string, cursor = text.length) {",
    "const match = /(?:^|\\s)@([^\\s@]*)$/u.exec(text.slice(0, cursor));",
    "export function filterMentionCandidates(candidates: readonly MentionCandidate[], query: string) {",
    "return candidates.filter(({ name }) => name.toLocaleLowerCase().includes(needle));",
), observable_rows(computed_rows(MN_PQ_ITEMS, _mn_parse_query_model), _mn_parse_query_model, MN_PQ_FAULTS),
    _mn_parse_query_model, MN_PQ_FAULTS, gap=500)


def _pr_human_name_fallback_model(state, fault):
    has_display_name, has_username, action = state
    if has_display_name and fault != "skip-display-name":
        who = "display_name"
    elif has_username and fault != "skip-username":
        who = "username"
    else:
        who = "fallback_collab"
    act_lbl = "approve_zh" if (action == "approve" and fault != "skip-approve-label") else "reject_zh"
    return f"{who}:{act_lbl}"


PR_HN_FAULTS = ("skip-display-name", "skip-username", "skip-approve-label")
PR_HN_ITEMS = [
    (f"dn{int(dn)}-un{int(un)}-{act}", (dn, un, act))
    for dn, un in product((False, True), repeat=2)
    for act in ("approve", "reject")
]

matrix(PENDING_REQ_TS, "m141_pr_identity_and_action_labels", (
    '"redeemer_display_name" in redemption ? redemption.redeemer_display_name : null,',
    '"redeemer_username" in redemption ? redemption.redeemer_username : null,',
    "return displayName ?? username;",
    'return action === "approve" ? "同意" : "拒绝";',
), observable_rows(computed_rows(PR_HN_ITEMS, _pr_human_name_fallback_model), _pr_human_name_fallback_model, PR_HN_FAULTS),
    _pr_human_name_fallback_model, PR_HN_FAULTS, gap=1400)


def _rq_strict_ineq_model(state, fault):
    quiet_cmp, record_cmp = state
    active = (quiet_cmp == "gt") and fault != "skip-strict-gt"
    clear = (record_cmp == "lt") and fault != "skip-strict-lt"
    return f"a{int(active)}-c{int(clear)}"


RQ_SI_FAULTS = ("skip-strict-gt", "skip-strict-lt")
RQ_SI_ITEMS = [
    (f"q_{qc}-r_{rc}", (qc, rc))
    for qc in ("lt", "eq", "gt")
    for rc in ("lt", "eq", "gt")
]

matrix(ROOM_QUIET_TS, "m141_rq_strict_boundary_inequalities", (
    "return quietUntil !== null && quietUntil > nowMs;",
    "&& input.quietRecordAt < input.mountedAtMs;",
), observable_rows(computed_rows(RQ_SI_ITEMS, _rq_strict_ineq_model), _rq_strict_ineq_model, RQ_SI_FAULTS),
    _rq_strict_ineq_model, RQ_SI_FAULTS, gap=1200)


def _rs_individual_guards_model(state, fault):
    guard, key = state
    if guard != "none" and fault != f"skip-{guard}":
        return "blocked"
    if key == "ctrl_dot":
        return "inspector"
    if key == "slash":
        return "slash"
    return "mention"


RS_IG_GUARDS = ("defaultPrevented", "isComposing", "keyCode229", "repeat", "altKey", "editing", "overlayOpen")
RS_IG_FAULTS = tuple(f"skip-{g}" for g in RS_IG_GUARDS)
RS_IG_ITEMS = [
    (f"{g}-{k}", (g, k))
    for g in RS_IG_GUARDS
    for k in ("ctrl_dot", "slash", "mention")
]

matrix(ROOM_SHORTCUTS_TS, "m141_rs_individual_guard_flags", (
    "if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat",
    "|| event.altKey || context.editing || context.overlayOpen) return null;",
), observable_rows(computed_rows(RS_IG_ITEMS, _rs_individual_guards_model), _rs_individual_guards_model, RS_IG_FAULTS),
    _rs_individual_guards_model, RS_IG_FAULTS, gap=300)


def _ta_toggle_and_labels_model(state, fault):
    in_selected, action, count_bucket = state
    toggled = "remove" if (in_selected and fault != "skip-toggle-remove") else "add"
    if action == "approve" and fault != "skip-btn-approve":
        btn = f"approve_{count_bucket}"
    elif action == "deny" and fault != "skip-btn-deny":
        btn = f"deny_{count_bucket}"
    else:
        btn = f"snooze_{count_bucket}"
    return f"{toggled}:{btn}"


TA_TL_FAULTS = ("skip-toggle-remove", "skip-btn-approve", "skip-btn-deny")
TA_TL_ITEMS = [
    (f"in{int(ins)}-{act}-{cb}", (ins, act, cb))
    for ins in (False, True)
    for act in ("approve", "deny", "snooze")
    for cb in ("zero", "one", "many")
]

matrix(TRIAGE_TS, "m141_ta_toggle_and_button_labels", (
    "if (selectedIds.includes(itemId)) return selectedIds.filter((id) => id !== itemId);",
    "const noun = count > 0 ? ` ${count} 条` : \"\";",
    'if (action === "approve") return `同意${noun}`;',
    'if (action === "deny") return `拒绝${noun}`;',
    "return `稍后${noun}`;",
), observable_rows(computed_rows(TA_TL_ITEMS, _ta_toggle_and_labels_model), _ta_toggle_and_labels_model, TA_TL_FAULTS),
    _ta_toggle_and_labels_model, TA_TL_FAULTS, gap=2500)


def _cbs_diff_files_and_stats_model(state, fault):
    line_kind, has_plus_header, target_is_devnull, added_gt0, removed_gt0 = state
    if line_kind == "git":
        file_pick = "source_fallback" if (target_is_devnull and fault != "skip-devnull-fallback") else "target"
    elif line_kind == "plus":
        file_pick = "plus_path"
    elif line_kind == "minus":
        file_pick = "skip_minus" if (has_plus_header and fault != "skip-minus-suppress") else "minus_path"
    else:
        file_pick = "none"
    if added_gt0 and removed_gt0:
        stats = "both"
    elif added_gt0 and fault != "skip-added":
        stats = "added"
    elif removed_gt0 and fault != "skip-removed":
        stats = "removed"
    else:
        stats = "line_count"
    return f"{file_pick}:{stats}"


CBS_FS_FAULTS = ("skip-devnull-fallback", "skip-minus-suppress", "skip-added", "skip-removed")
CBS_FS_ITEMS = [
    (f"{lk}-hp{int(hp)}-dn{int(dn)}-a{int(a)}-r{int(r)}", (lk, hp, dn, a, r))
    for lk in ("git", "plus", "minus", "other")
    for hp, dn, a, r in product((False, True), repeat=4)
    if (lk == "git" or not dn) and (lk == "minus" or not hp)
]

matrix(CODE_BLOCK_TS, "m141_cbs_extract_diff_files_and_stats", (
    'if (line.startsWith("diff --git ")) {',
    "addFile(target || match[1]);",
    'if (line.startsWith("+++ ")) {',
    'if (line.startsWith("--- ") && !lines.some((item) => item.startsWith("+++ "))) {',
    "if (addedLines > 0) parts.push(`新增 ${addedLines} 行`);",
    "if (removedLines > 0) parts.push(`删除 ${removedLines} 行`);",
    "if (parts.length === 0) parts.push(lineCountLabel);",
), observable_rows(computed_rows(CBS_FS_ITEMS, _cbs_diff_files_and_stats_model), _cbs_diff_files_and_stats_model, CBS_FS_FAULTS),
    _cbs_diff_files_and_stats_model, CBS_FS_FAULTS, gap=2500)


def _cbs_plain_lang_model(state, fault):
    empty, known_lang = state
    if empty and fault != "skip-empty-default":
        return "default_code"
    if known_lang and fault != "skip-known-map":
        return "mapped_label"
    return "raw_trimmed"


CBS_PL_FAULTS = ("skip-empty-default", "skip-known-map")
CBS_PL_ITEMS = [("empty", (True, False)), ("known", (False, True)), ("unknown", (False, False))]

matrix(CODE_BLOCK_TS, "m141_cbs_plain_language_label", (
    "export function plainLanguageLabel(language: string): string {",
    'if (!trimmed) return "代码";',
    "return LANGUAGE_LABELS[trimmed.toLowerCase()] ?? trimmed;",
), observable_rows(computed_rows(CBS_PL_ITEMS, _cbs_plain_lang_model), _cbs_plain_lang_model, CBS_PL_FAULTS),
    _cbs_plain_lang_model, CBS_PL_FAULTS, gap=400)


def _ci_storage_model(state, fault):
    op, throws = state
    if op == "set":
        return "ignored" if (throws and fault != "skip-set-catch") else "stored"
    return "null" if (throws and fault != "skip-get-catch") else "read"


CI_ST_FAULTS = ("skip-set-catch", "skip-get-catch")
CI_ST_ITEMS = [
    (f"{op}-th{int(th)}", (op, th))
    for op in ("set", "get")
    for th in (False, True)
]

matrix(CLOUD_INVITE_TS, "m141_ci_storage_optional_guards", (
    "export function rememberCloudInviteName(token: string, title: string, storage?: InviteNameStorage) {",
    "(storage ?? sessionStorage).setItem(nameKey(token), title);",
    "export function cloudInviteName(token: string, storage?: Pick<Storage, \"getItem\">): string | null {",
    "return (storage ?? sessionStorage).getItem(nameKey(token));",
), observable_rows(computed_rows(CI_ST_ITEMS, _ci_storage_model), _ci_storage_model, CI_ST_FAULTS),
    _ci_storage_model, CI_ST_FAULTS, gap=600)


def _rcl_sort_and_draft_model(state, fault):
    status_delta, ts_delta, has_mention, has_sender, has_id = state
    if status_delta != 0 and fault != "skip-status-order":
        order = "by_status"
    elif ts_delta != 0 and fault != "skip-ts-order":
        order = "by_updated_desc"
    else:
        order = "by_id"
    if has_mention and fault != "skip-mention-assignee":
        assignee = "mention"
    elif has_sender and fault != "skip-sender-assignee":
        assignee = "sender"
    elif has_id and fault != "skip-id-slice":
        assignee = "id_slice"
    else:
        assignee = "fallback_me"
    return f"{order}:{assignee}"


RCL_SD_FAULTS = ("skip-status-order", "skip-ts-order", "skip-mention-assignee", "skip-sender-assignee", "skip-id-slice")
RCL_SD_ITEMS = [
    (f"sd{sd}-td{td}-m{int(m)}-s{int(s)}-i{int(i)}", (sd, td, m, s, i))
    for sd in (0, 1)
    for td in (0, 1)
    for m, s, i in product((False, True), repeat=3)
]

matrix(CHECKLIST_TS, "m141_rcl_sort_order_and_draft_assignee", (
    "const statusDelta = STATUS_ORDER[left.status] - STATUS_ORDER[right.status];",
    "if (statusDelta !== 0) return statusDelta;",
    "return Date.parse(right.updatedAt) - Date.parse(left.updatedAt) || left.id.localeCompare(right.id);",
    "const mentioned = leadingMention(title);",
    'const sender = message.sender_name?.trim() || message.sender_id.slice(0, 8) || "我";',
    "assigneeLabel: mentioned || sender,",
), observable_rows(computed_rows(RCL_SD_ITEMS, _rcl_sort_and_draft_model), _rcl_sort_and_draft_model, RCL_SD_FAULTS),
    _rcl_sort_and_draft_model, RCL_SD_FAULTS, gap=1400)


def _rcl_full_envelope_parse_model(state, fault):
    has_prefix, len_ok, json_ok, parse_ok = state
    if (not has_prefix or not len_ok) and fault != "skip-prefix-or-len":
        return "null"
    if not json_ok and fault != "skip-json-catch":
        return "null"
    return "event" if (parse_ok and fault != "skip-inner-parse") else "null"


RCL_EP_FAULTS = ("skip-prefix-or-len", "skip-json-catch", "skip-inner-parse")
RCL_EP_ITEMS = [
    (f"p{int(p)}-l{int(l)}-j{int(j)}-o{int(o)}", (p, l, j, o))
    for p, l, j, o in product((False, True), repeat=4)
]

matrix(CHECKLIST_TS, "m141_rcl_envelope_parse_guards", (
    "export function parseRoomChecklistEventEnvelope(text: string): RoomChecklistEvent | null {",
    "if (!text.startsWith(ROOM_CHECKLIST_EVENT_PREFIX) || text.length > 8192) return null;",
    "return parseRoomChecklistEvent(JSON.parse(text.slice(ROOM_CHECKLIST_EVENT_PREFIX.length)));",
), observable_rows(computed_rows(RCL_EP_ITEMS, _rcl_full_envelope_parse_model), _rcl_full_envelope_parse_model, RCL_EP_FAULTS),
    _rcl_full_envelope_parse_model, RCL_EP_FAULTS, gap=400)


def _cc_sanitize_desc_model(state, fault):
    empty_after_clean, has_ctrl_bidi, ext_kind, size_valid = state
    display = "fallback" if (empty_after_clean and fault != "skip-fallback") else ("cleaned" if has_ctrl_bidi else "raw")
    size_out = "clamped" if (size_valid and fault != "skip-size-floor") else "zero"
    return f"{display}:{ext_kind}:{size_out}"


CC_SD_FAULTS = ("skip-fallback", "skip-size-floor")
CC_SD_ITEMS = [
    (f"em{int(em)}-cb{int(cb)}-{ek}-sv{int(sv)}", (em, cb, ek, sv))
    for em, cb in product((False, True), repeat=2)
    for ek in ("image", "code", "document", "file")
    for sv in (False, True)
]

matrix(CAPSULES_TS, "m141_cc_sanitize_and_describe_attachment", (
    "export function sanitizeComposerDisplayName(raw: string, fallback = COMPOSER_ATTACHMENT_EMPTY_NAME): string {",
    'const cleaned = raw.replace(/[\\t\\n\\r]+/gu, " ").replace(CONTROL_OR_BIDI_RE, "").replace(/\\s+/gu, " ").trim();',
    "return cleaned || fallback;",
    "export function describeComposerAttachment(input: {",
    "const displayName = sanitizeComposerDisplayName(input.fileName);",
    "const byteSize = safeAttachmentByteSize(input.byteSize);",
), observable_rows(computed_rows(CC_SD_ITEMS, _cc_sanitize_desc_model), _cc_sanitize_desc_model, CC_SD_FAULTS),
    _cc_sanitize_desc_model, CC_SD_FAULTS, gap=2500)


def _cmd_extract_and_remove_model(state, fault):
    first_starts_slash, first_known, second_known, trailing_eol = state
    if first_starts_slash and first_known and fault != "skip-first-match":
        matched = "first"
    elif second_known and fault != "skip-second-match":
        matched = "second"
    else:
        return "no_match"
    if trailing_eol == "crlf" and fault != "skip-rm-crlf":
        rm = "crlf"
    elif trailing_eol == "lf" and fault != "skip-rm-lf":
        rm = "lf"
    else:
        rm = "slice"
    return f"{matched}:{rm}"


CMD_ER_FAULTS = ("skip-first-match", "skip-second-match", "skip-rm-crlf", "skip-rm-lf")
CMD_ER_ITEMS = [
    (f"s1{int(s1)}-k1{int(k1)}-k2{int(k2)}-{eol}", (s1, k1, k2, eol))
    for s1, k1, k2 in product((False, True), repeat=3)
    for eol in ("crlf", "lf", "none")
]

matrix(COMMANDS_TS, "m141_cmd_extract_first_match", (
    "export function extractComposerCommand(input: string): ComposerCommandMatch | null {",
    'if (!line.text.startsWith("/")) continue;',
    "const command = parseLineCommand(line.text);",
    "if (command) return { command, start: line.start, end: line.contentEnd };",
    "export function removeComposerCommandLine(input: string, match: ComposerCommandMatch): string {",
    'if (input[end] === "\\r" && input[end + 1] === "\\n") end += 2;',
), observable_rows(computed_rows(CMD_ER_ITEMS, _cmd_extract_and_remove_model), _cmd_extract_and_remove_model, CMD_ER_FAULTS),
    _cmd_extract_and_remove_model, CMD_ER_FAULTS, gap=800)


def _rcl_bounded_and_build_model(state, fault):
    is_str, allow_empty, nonblank, len_ok, has_override_ver = state
    ok = (
        is_str
        and (allow_empty or nonblank or fault == "skip-blank-check")
        and (len_ok or fault == "skip-len-check")
    )
    ver = "override" if (has_override_ver and fault != "skip-ver-override") else "item_or_1"
    return f"ok{int(ok)}-{ver}"


RCL_BB_FAULTS = ("skip-blank-check", "skip-len-check", "skip-ver-override")
RCL_BB_ITEMS = [
    (f"s{int(s)}-ae{int(ae)}-nb{int(nb)}-lo{int(lo)}-ov{int(ov)}", (s, ae, nb, lo, ov))
    for s, ae, nb, lo, ov in product((False, True), repeat=5)
]

matrix(CHECKLIST_TS, "m141_rcl_bounded_text_and_build", (
    "function boundedText(value: unknown, maxLength: number, allowEmpty = false): value is string {",
    'return typeof value === "string" && (allowEmpty || value.trim().length > 0) && value.length <= maxLength;',
    "version: input.version ?? input.item.version ?? 1,",
), observable_rows(computed_rows(RCL_BB_ITEMS, _rcl_bounded_and_build_model), _rcl_bounded_and_build_model, RCL_BB_FAULTS),
    _rcl_bounded_and_build_model, RCL_BB_FAULTS, gap=6000)


def _ta_undo_and_breakdown_model(state, fault):
    action, count_bucket, has_approval, has_defer = state
    if action == "snooze" and fault != "skip-snooze-undo":
        undo = "snooze_1" if count_bucket == "one" else "snooze_n"
    elif action == "approve" and fault != "skip-approve-undo":
        undo = "approve_1" if count_bucket == "one" else "approve_n"
    else:
        undo = "deny_1" if count_bucket == "one" else "deny_n"
    if not has_approval and not has_defer:
        bd = "empty"
    elif has_approval and has_defer:
        bd = "both"
    elif has_approval:
        bd = "approval"
    else:
        bd = "defer"
    return f"{undo}:{bd}"


TA_UB_FAULTS = ("skip-snooze-undo", "skip-approve-undo")
TA_UB_ITEMS = [
    (f"{act}-{cb}-a{int(a)}-d{int(d)}", (act, cb, a, d))
    for act in ("approve", "deny", "snooze")
    for cb in ("one", "many")
    for a, d in product((False, True), repeat=2)
]

matrix(TRIAGE_TS, "m141_ta_undo_message_and_breakdown", (
    "export function triageSelectionBreakdown(summary: TriageSelectionSummary): string {",
    'if (summary.selectedCount === 0) return "尚未选择";',
    "export function triageUndoMessage(action: TriageBatchAction, count: number): string {",
    'if (action === "snooze") {',
    'const decision = action === "approve" ? "同意" : "拒绝";',
), observable_rows(computed_rows(TA_UB_ITEMS, _ta_undo_and_breakdown_model), _ta_undo_and_breakdown_model, TA_UB_FAULTS),
    _ta_undo_and_breakdown_model, TA_UB_FAULTS, gap=2500)


def _cbs_header_and_stats_cross_model(state, fault):
    is_diff, files_bucket, added_gt0, removed_gt0, line_gt14 = state
    if not is_diff and fault != "skip-non-diff":
        return f"plain-lg{int(line_gt14)}"
    if files_bucket == 1:
        hdr = "one"
    elif files_bucket == 2:
        hdr = "multi"
    else:
        hdr = "none"
    stats = (
        "both" if (added_gt0 and removed_gt0)
        else "add" if added_gt0
        else "rem" if removed_gt0
        else "lines"
    )
    return f"diff-{hdr}-{stats}-lg{int(line_gt14)}"


CBS_HC_FAULTS = ("skip-non-diff",)
CBS_HC_ITEMS = [
    (f"d{int(d)}-f{fb}-a{int(a)}-r{int(r)}-lg{int(lg)}", (d, fb, a, r, lg))
    for d in (False, True)
    for fb in (0, 1, 2)
    for a, r, lg in product((False, True), repeat=3)
    if not d and fb == 0 and (a or r or lg)
]

matrix(CODE_BLOCK_TS, "m141_cbs_non_diff_suppression", (
    "if (!isDiff) {",
    "isDiff: false,",
    "addedLines: 0,",
    "removedLines: 0,",
), observable_rows(computed_rows(CBS_HC_ITEMS, _cbs_header_and_stats_cross_model), _cbs_header_and_stats_cross_model, CBS_HC_FAULTS),
    _cbs_header_and_stats_cross_model, CBS_HC_FAULTS, gap=400)


def _xam_full_roundtrip_model(state, fault):
    has_prefix, size_ok, v_ok, kind_ok, text_ok, cached = state
    if cached and fault != "skip-cache-hit":
        return "cached_text"
    if not has_prefix and fault != "skip-prefix":
        return "raw"
    if (not size_ok or not v_ok or not kind_ok or not text_ok) and fault != "skip-invalid":
        return "placeholder"
    return "stored_text"


XAM_FR_FAULTS = ("skip-cache-hit", "skip-prefix", "skip-invalid")
XAM_FR_ITEMS = [
    (f"p{int(p)}-s{int(s)}-v{int(v)}-k{int(k)}-t{int(t)}-c{int(c)}", (p, s, v, k, t, c))
    for p, s, v, k, t, c in product((False, True), repeat=6)
    if c or (int(not s) + int(not v) + int(not k) + int(not t)) <= 1
]

matrix(ATTACH_MSG_TS, "m141_xam_incoming_full_roundtrip", (
    "export function parseEncryptedAttachmentMessage(content: string): ParsedXmtpAttachmentMessage {",
    'if (!content.startsWith(MESSAGE_PREFIX)) return { kind: "none" };',
    "if (byteLength(content) > MAX_INLINE_ATTACHMENT_MESSAGE_BYTES) return { kind: \"invalid\" };",
    "export function prepareIncomingXmtpMessage(messageId: string, content: string): string {",
    "if (cached) return cached.text;",
), observable_rows(computed_rows(XAM_FR_ITEMS, _xam_full_roundtrip_model), _xam_full_roundtrip_model, XAM_FR_FAULTS),
    _xam_full_roundtrip_model, XAM_FR_FAULTS, gap=1400)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
