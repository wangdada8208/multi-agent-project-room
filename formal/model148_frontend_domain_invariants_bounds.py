"""Bounded Wave 211A frontend pure-domain invariants (model148).

Anchors only the 20 zero-overlap already-merged frontend/src/lib/domain/** files:
- actionCards.ts, approvalsInbox.ts, artifacts.ts, assistantQuickStart.ts,
  assistantWorkstream.ts, assistantsHub.ts, attachmentReview.ts,
  attentionQueue.ts, cloudInvite.ts, codeBlockSummary.ts,
  commandPaletteActions.ts, commandPaletteSearch.ts, composerCapsules.ts,
  composerCommands.ts, composerInteraction.ts, decisionStream.ts,
  displayMessages.ts, helperSetup.ts, homeArchive.ts, homePrivacyTrust.ts

Zero overlap with open PRs or sibling waves. All family IDs use ``m148_fe_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave211a-frontend-domain-invariants-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACTION_CARDS = "frontend/src/lib/domain/actionCards.ts"
APPROVALS_INBOX = "frontend/src/lib/domain/approvalsInbox.ts"
ARTIFACTS = "frontend/src/lib/domain/artifacts.ts"
ASSISTANT_QUICK_START = "frontend/src/lib/domain/assistantQuickStart.ts"
ASSISTANT_WORKSTREAM = "frontend/src/lib/domain/assistantWorkstream.ts"
ASSISTANTS_HUB = "frontend/src/lib/domain/assistantsHub.ts"
ATTACHMENT_REVIEW = "frontend/src/lib/domain/attachmentReview.ts"
ATTENTION_QUEUE = "frontend/src/lib/domain/attentionQueue.ts"
CLOUD_INVITE = "frontend/src/lib/domain/cloudInvite.ts"
CODE_BLOCK_SUMMARY = "frontend/src/lib/domain/codeBlockSummary.ts"
CMD_PALETTE_ACTIONS = "frontend/src/lib/domain/commandPaletteActions.ts"
CMD_PALETTE_SEARCH = "frontend/src/lib/domain/commandPaletteSearch.ts"
COMPOSER_CAPSULES = "frontend/src/lib/domain/composerCapsules.ts"
COMPOSER_COMMANDS = "frontend/src/lib/domain/composerCommands.ts"
COMPOSER_INTERACTION = "frontend/src/lib/domain/composerInteraction.ts"
DECISION_STREAM = "frontend/src/lib/domain/decisionStream.ts"
DISPLAY_MESSAGES = "frontend/src/lib/domain/displayMessages.ts"
HELPER_SETUP = "frontend/src/lib/domain/helperSetup.ts"
HOME_ARCHIVE = "frontend/src/lib/domain/homeArchive.ts"
HOME_PRIVACY_TRUST = "frontend/src/lib/domain/homePrivacyTrust.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2400):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def bool_items(bits):
    labels = tuple(f"b{i}" for i in range(bits))
    for vals in product((False, True), repeat=bits):
        yield "-".join(f"{lbl}{int(v)}" for lbl, v in zip(labels, vals)), vals


# ==============================================================================
# 1. frontend/src/lib/domain/actionCards.ts
# ==============================================================================

def _fe_action_overall_status(state, fault):
    non_empty, has_attention, has_running, all_done = state
    if not non_empty and fault != "empty-done":
        return "pending"
    if has_attention and fault != "skip-attention":
        return "attention"
    if has_running and fault != "skip-running":
        return "running"
    if all_done and fault != "skip-done":
        return "done"
    return "pending"


matrix(ACTION_CARDS, "m148_fe_action_overall_status", (
    'if (steps.length === 0) return "pending";',
    'if (steps.some((step) => step.status === "attention")) return "attention";',
    'if (steps.some((step) => step.status === "running")) return "running";',
    'if (steps.every((step) => step.status === "done")) return "done";',
    'return "pending";',
), observable_rows(
    computed_rows(bool_items(4), _fe_action_overall_status),
    _fe_action_overall_status,
    ("empty-done", "skip-attention", "skip-running", "skip-done"),
), _fe_action_overall_status, ("empty-done", "skip-attention", "skip-running", "skip-done"))


def _fe_action_card_extract(state, fault):
    non_empty, has_fence, has_cn_header, two_steps, has_detail = state
    if not non_empty and fault != "allow-empty":
        return "none"
    if has_fence and two_steps and fault != "drop-fence":
        return "card_with_detail" if has_detail else "card"
    if has_cn_header and two_steps and fault != "drop-cn":
        return "card_with_detail" if has_detail else "card"
    return "none"


matrix(ACTION_CARDS, "m148_fe_action_extract_guard", (
    "if (steps.length < 2) return null;",
    "if (!text || text.trim().length === 0) return null;",
    "const fenceMatch = /```(?:progress|steps|action)",
    "const headerMatch = /^(执行步骤|进度汇报|处理步骤)",
    "const card = buildCardFromLines(title, blockLines);",
), observable_rows(
    computed_rows(bool_items(5), _fe_action_card_extract),
    _fe_action_card_extract,
    ("allow-empty", "drop-fence", "drop-cn"),
), _fe_action_card_extract, ("allow-empty", "drop-fence", "drop-cn"), gap=4000)


def _fe_action_clip_detail(state, fault):
    has_lines, over_limit, limit_pos = state
    if not limit_pos and fault != "allow-zero-limit":
        return "clamped_min_1"
    if not has_lines:
        return "unclipped"
    if over_limit and fault != "skip-clip":
        return "clipped"
    return "unclipped"


matrix(ACTION_CARDS, "m148_fe_action_clip_detail", (
    "const normalizedLimit = Math.max(1, Math.floor(maxLines));",
    "if (lines.length <= normalizedLimit) {",
    "return { visible: detail, hiddenLineCount: 0, clipped: false };",
    "hiddenLineCount: lines.length - normalizedLimit,",
    "clipped: true,",
), observable_rows(
    computed_rows(bool_items(3), _fe_action_clip_detail),
    _fe_action_clip_detail,
    ("allow-zero-limit", "skip-clip"),
), _fe_action_clip_detail, ("allow-zero-limit", "skip-clip"))


def _fe_action_meta_labels(state, fault):
    is_done, is_running, is_attention, has_run_idx = state
    if is_done and fault != "bad-done":
        return "done_ratio"
    if is_attention and fault != "bad-attn":
        return "attention_count"
    if is_running and has_run_idx and fault != "bad-run":
        return "running_index"
    if is_running:
        return "running_total"
    return "pending_total"


matrix(ACTION_CARDS, "m148_fe_action_meta_labels", (
    'card.status === "done"',
    '`${doneCount}/${total} 步`',
    'card.status === "attention"',
    '`${attentionCount} 项待确认`',
    'card.status === "running" && runningIndex >= 0',
    '`第 ${runningIndex + 1}/${total} 步`',
), observable_rows(
    computed_rows(bool_items(4), _fe_action_meta_labels),
    _fe_action_meta_labels,
    ("bad-done", "bad-attn", "bad-run"),
), _fe_action_meta_labels, ("bad-done", "bad-attn", "bad-run"))


# ==============================================================================
# 2. frontend/src/lib/domain/approvalsInbox.ts
# ==============================================================================

def _fe_approvals_filter(state, fault):
    room_exists, actor_matches, non_empty_after, room_is_all, actor_is_all = state
    if not room_is_all and not room_exists and fault != "keep-stale-room":
        return "reset_room_to_all"
    if not actor_is_all and not actor_matches and fault != "ignore-actor":
        return "filtered_out"
    if not non_empty_after and fault != "emit-empty-group":
        return "drop_group"
    return "keep_group"


matrix(APPROVALS_INBOX, "m148_fe_approvals_filter", (
    'if (roomFilter === "all") return "all";',
    'return groups.some((group) => group.room.id === roomFilter && group.items.length > 0) ? roomFilter : "all";',
    'if (activeRoom !== "all" && group.room.id !== activeRoom) continue;',
    'actorFilter === "all"',
    "if (items.length === 0) continue;",
), observable_rows(
    computed_rows(bool_items(5), _fe_approvals_filter),
    _fe_approvals_filter,
    ("keep-stale-room", "ignore-actor", "emit-empty-group"),
), _fe_approvals_filter, ("keep-stale-room", "ignore-actor", "emit-empty-group"))


def _fe_approvals_clear_copy(state, fault):
    has_visible, actor_filtered, room_filtered = state
    if has_visible and (actor_filtered or room_filtered) and fault != "always-zero":
        return "filtered-empty"
    if not has_visible and fault != "wrong-zero":
        return "zero-inbox"
    return "zero-inbox"


matrix(APPROVALS_INBOX, "m148_fe_approvals_clear_copy", (
    'if (totalVisible > 0 && (actorFilter !== "all" || roomFilter !== "all")) {',
    'kind: "filtered-empty",',
    "showResetFilter: true,",
    'kind: "zero-inbox",',
    "showResetFilter: false,",
), observable_rows(
    computed_rows(bool_items(3), _fe_approvals_clear_copy),
    _fe_approvals_clear_copy,
    ("always-zero", "wrong-zero"),
), _fe_approvals_clear_copy, ("always-zero", "wrong-zero"))


def _fe_approvals_dedupe(state, fault):
    already_seen, empty_group, unchanged_len = state
    if already_seen and fault != "allow-dup":
        return "skip_item"
    if empty_group and fault != "emit-empty":
        return "skip_group"
    if unchanged_len and fault != "always-clone":
        return "reuse_group"
    return "new_group"


matrix(APPROVALS_INBOX, "m148_fe_approvals_dedupe", (
    "const key = `${group.room.id}\\u0000${item.id}`;",
    "if (seen.has(key)) continue;",
    "seen.add(key);",
    "if (uniqueItems.length === 0) continue;",
    "result.push(uniqueItems.length === group.items.length ? group : { ...group, items: uniqueItems });",
), observable_rows(
    computed_rows(bool_items(3), _fe_approvals_dedupe),
    _fe_approvals_dedupe,
    ("allow-dup", "emit-empty", "always-clone"),
), _fe_approvals_dedupe, ("allow-dup", "emit-empty", "always-clone"))


# ==============================================================================
# 3. frontend/src/lib/domain/artifacts.ts
# ==============================================================================

def _fe_artifacts_previewable(state, fault):
    size_finite, non_negative, within_max, text_ext = state
    if (not size_finite or not non_negative or not within_max) and fault != "skip-size":
        return False
    if not text_ext and fault != "allow-binary":
        return False
    return True


matrix(ARTIFACTS, "m148_fe_artifacts_previewable", (
    "export const ARTIFACT_PREVIEW_MAX_BYTES = 256 * 1024;",
    "export function isPreviewableTextFile(filename: string, sizeBytes: number): boolean {",
    "if (!Number.isFinite(sizeBytes) || sizeBytes < 0 || sizeBytes > ARTIFACT_PREVIEW_MAX_BYTES) return false;",
    "return MARKDOWN_EXTENSIONS.has(ext) || TEXT_EXTENSIONS.has(ext)",
    "|| TABLE_EXTENSIONS.has(ext) || DATA_EXTENSIONS.has(ext) || CODE_EXTENSIONS.has(ext);",
), observable_rows(
    computed_rows(bool_items(4), _fe_artifacts_previewable),
    _fe_artifacts_previewable,
    ("skip-size", "allow-binary"),
), _fe_artifacts_previewable, ("skip-size", "allow-binary"), gap=3000)


def _fe_artifacts_ext_kind(state, fault):
    is_md, is_txt, is_table, is_data, is_image = state
    if is_md and fault != "bad-md":
        return "md"
    if is_txt and fault != "bad-txt":
        return "txt"
    if is_table and fault != "bad-table":
        return "table"
    if is_data and fault != "bad-data":
        return "data"
    if is_image and fault != "bad-image":
        return "image"
    return "fallback"


matrix(ARTIFACTS, "m148_fe_artifacts_kind_label", (
    'if (MARKDOWN_EXTENSIONS.has(ext)) return "成果物 · 文字稿";',
    'if (TEXT_EXTENSIONS.has(ext)) return "成果物 · 纯文字";',
    'if (TABLE_EXTENSIONS.has(ext)) return "成果物 · 表格";',
    'if (DATA_EXTENSIONS.has(ext)) return "成果物 · 数据清单";',
    'if (IMAGE_EXTENSIONS.has(ext)) return "成果物 · 图片";',
), observable_rows(
    computed_rows(bool_items(5), _fe_artifacts_ext_kind),
    _fe_artifacts_ext_kind,
    ("bad-md", "bad-txt", "bad-table", "bad-data", "bad-image"),
), _fe_artifacts_ext_kind, ("bad-md", "bad-txt", "bad-table", "bad-data", "bad-image"))


def _fe_artifacts_source_label(state, fault):
    has_actor, has_date, from_task = state
    who = "actor" if (has_actor or fault == "drop-actor") else "member_fallback"
    origin = "task" if (from_task and fault != "drop-origin") else "room"
    date = "date" if (has_date and fault != "drop-date") else "omit"
    return f"{who}:{origin}:{date}"


matrix(ARTIFACTS, "m148_fe_artifacts_source_label", (
    'const who = (input.actorName ?? "").trim() || "一位成员";',
    "const when = plainDateLabel(input.uploadedAt);",
    'const origin = input.fromTask ? "这次任务的产出" : "放入本房";',
    'return [who, origin, when].filter(Boolean).join(" · ");',
), observable_rows(
    computed_rows(bool_items(3), _fe_artifacts_source_label),
    _fe_artifacts_source_label,
    ("drop-actor", "drop-origin", "drop-date"),
), _fe_artifacts_source_label, ("drop-actor", "drop-origin", "drop-date"))


# ==============================================================================
# 4. frontend/src/lib/domain/assistantQuickStart.ts
# ==============================================================================

def _fe_quickstart_entries(state, fault):
    removed, matches_claude, matches_codex, matches_gemini, matches_cursor = state
    if removed and fault != "include-removed":
        return "skip"
    if matches_claude and fault != "drop-claude":
        return "claude-code"
    if matches_codex and fault != "drop-codex":
        return "codex"
    if matches_gemini and fault != "drop-gemini":
        return "gemini-cli"
    if matches_cursor and fault != "drop-cursor":
        return "cursor"
    return "none"


matrix(ASSISTANT_QUICK_START, "m148_fe_quickstart_entries", (
    'if (seat.kind === "claude-code" || name.includes("claudecode")) return ASSISTANT_ROLE_CARDS[0];',
    'if (seat.kind === "codex" || name.includes("codex")) return ASSISTANT_ROLE_CARDS[1];',
    'if (seat.kind === "gemini-cli" || name.includes("geminicli") || name.includes("gemini")) return ASSISTANT_ROLE_CARDS[2];',
    'if (name.includes("cursor")) return ASSISTANT_ROLE_CARDS[3];',
    'if (seat.group_status === "removed") continue;',
    "if (!role) continue;",
), observable_rows(
    computed_rows(bool_items(5), _fe_quickstart_entries),
    _fe_quickstart_entries,
    ("include-removed", "drop-claude", "drop-codex", "drop-gemini", "drop-cursor"),
), _fe_quickstart_entries, ("include-removed", "drop-claude", "drop-codex", "drop-gemini", "drop-cursor"))


# ==============================================================================
# 5. frontend/src/lib/domain/assistantWorkstream.ts
# ==============================================================================

def _fe_workstream_secret_guard(state, fault):
    has_jwt, has_bearer, has_apikey, has_helper_tok, has_control = state
    if has_control and fault != "allow-control":
        return "reject"
    if has_jwt and fault != "allow-jwt":
        return "reject"
    if has_bearer and fault != "allow-bearer":
        return "reject"
    if has_apikey and fault != "allow-apikey":
        return "reject"
    if has_helper_tok and fault != "allow-helper":
        return "reject"
    return "accept"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_secret_guard", (
    "const CONTROL_OR_BIDI = ",
    "const JWT_LIKE = ",
    "const BEARER_LIKE = ",
    "const API_KEY_LIKE = ",
    "const HELPER_SECRET_LIKE = ",
    "if (CONTROL_OR_BIDI.test(value)) invalid();",
), observable_rows(
    computed_rows(bool_items(5), _fe_workstream_secret_guard),
    _fe_workstream_secret_guard,
    ("allow-control", "allow-jwt", "allow-bearer", "allow-apikey", "allow-helper"),
), _fe_workstream_secret_guard, ("allow-control", "allow-jwt", "allow-bearer", "allow-apikey", "allow-helper"))


def _fe_workstream_feed_validation(state, fault):
    is_record, has_no_extra_keys, is_array, count_matches, non_neg_int = state
    if not is_record and fault != "skip-record":
        return "invalid"
    if not has_no_extra_keys and fault != "allow-extra":
        return "invalid"
    if not is_array and fault != "skip-array":
        return "invalid"
    if not non_neg_int and fault != "allow-neg":
        return "invalid"
    if not count_matches and fault != "skip-count":
        return "invalid"
    return "valid"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_feed_validation", (
    "if (typeof value !== \"number\" || !Number.isInteger(value) || value < 0) invalid();",
    "export function parseAssistantWorkstreamFeed(value: unknown): AssistantWorkstreamFeed {",
    'rejectUnknownKeys(value, ["room_id", "workstreams", "count"]);',
    "if (!Array.isArray(value.workstreams)) invalid();",
    "if (count !== workstreams.length) invalid();",
), observable_rows(
    computed_rows(bool_items(5), _fe_workstream_feed_validation),
    _fe_workstream_feed_validation,
    ("skip-record", "allow-extra", "skip-array", "allow-neg", "skip-count"),
), _fe_workstream_feed_validation, ("skip-record", "allow-extra", "skip-array", "allow-neg", "skip-count"), gap=3500)


def _fe_workstream_importance(state, fault):
    is_blocked, is_review, is_working = state
    if (is_blocked or is_review) and fault != "skip-needs-you":
        return "needs_you"
    if is_working and fault != "skip-working":
        return "in_motion"
    return "resting"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_importance", (
    "export function workstreamImportance(workState: AssistantWorkstreamState): AssistantWorkstreamImportance {",
    'if (workState === "blocked" || workState === "review") return "needs_you";',
    'if (workState === "working") return "in_motion";',
    'return "resting";',
), observable_rows(
    computed_rows(bool_items(3), _fe_workstream_importance),
    _fe_workstream_importance,
    ("skip-needs-you", "skip-working"),
), _fe_workstream_importance, ("skip-needs-you", "skip-working"))


def _fe_workstream_lane_view(state, fault):
    is_review, is_blocked, has_artifact, multi_collapsed = state
    review_target = "artifact" if (is_review and has_artifact and fault != "drop-review-target") else "none"
    blocked_help = "help" if (is_blocked and fault != "drop-blocked-help") else "none"
    collapsed = "merged" if (multi_collapsed and fault != "drop-collapsed") else "none"
    return f"{review_target}:{blocked_help}:{collapsed}"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_lane_view", (
    'const reviewArtifactTarget = row.workState === "review" && row.artifactRef',
    'const blockedHelpText = row.workState === "blocked"',
    "collapsedText: row.collapsedHeartbeats > 1 ? `已合并 ${row.collapsedHeartbeats} 条同类进度` : null,",
), observable_rows(
    computed_rows(bool_items(4), _fe_workstream_lane_view),
    _fe_workstream_lane_view,
    ("drop-review-target", "drop-blocked-help", "drop-collapsed"),
), _fe_workstream_lane_view, ("drop-review-target", "drop-blocked-help", "drop-collapsed"))


def _fe_workstream_http_null(state, fault):
    is_403, is_404, is_ok, is_idle = state
    if (is_403 or is_404) and fault != "throw-denied":
        return "null"
    if not is_ok and fault != "ignore-not-ok":
        return "throw"
    if is_idle and fault != "keep-idle":
        return "filtered_rhythm"
    return "present"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_http_and_rhythm", (
    "if (response.status === 403 || response.status === 404) return null;",
    'if (!response.ok) throw new Error("assistant workstreams unavailable");',
    'return sortAssistantWorkstreams(rows).filter((row) => row.workState !== "idle");',
), observable_rows(
    computed_rows(bool_items(4), _fe_workstream_http_null),
    _fe_workstream_http_null,
    ("throw-denied", "ignore-not-ok", "keep-idle"),
), _fe_workstream_http_null, ("throw-denied", "ignore-not-ok", "keep-idle"), gap=5500)


# ==============================================================================
# 6. frontend/src/lib/domain/assistantsHub.ts
# ==============================================================================

def _fe_hub_sanitize_plain(state, fault):
    is_string, non_empty, has_jargon, over_max = state
    if not is_string and fault != "allow-nonstring":
        return "null"
    if not non_empty and fault != "allow-empty":
        return "null"
    if has_jargon and fault != "leak-jargon":
        return "null"
    if over_max and fault != "skip-truncate":
        return "truncated"
    return "clean"


matrix(ASSISTANTS_HUB, "m148_fe_hub_sanitize_plain", (
    'if (typeof raw !== "string") return null;',
    "if (!normalized || hasEngineeringJargon(normalized)) return null;",
    "if (normalized.length <= maxLength) return normalized;",
    "return `${normalized.slice(0, maxLength - 1).trimEnd()}…`;",
), observable_rows(
    computed_rows(bool_items(4), _fe_hub_sanitize_plain),
    _fe_hub_sanitize_plain,
    ("allow-nonstring", "allow-empty", "leak-jargon", "skip-truncate"),
), _fe_hub_sanitize_plain, ("allow-nonstring", "allow-empty", "leak-jargon", "skip-truncate"))


def _fe_hub_onboarding_steps(state, fault):
    has_helper, has_paired, has_room, is_mobile = state
    s1 = "done" if (has_helper or fault == "skip-s1") else "current"
    s2 = "done" if (has_helper and has_paired and fault != "skip-s2") else ("current" if has_helper else "upcoming")
    s3 = "current" if (has_helper and has_paired and fault != "skip-s3") else "upcoming"
    desc = "mobile" if (is_mobile and fault != "drop-mobile") else ("room" if has_room else "noroom")
    return f"{s1}:{s2}:{s3}:{desc}"


matrix(ASSISTANTS_HUB, "m148_fe_hub_onboarding_steps", (
    "const step1Done = hasHelper;",
    "const step2Done = hasHelper && hasPaired;",
    'state: step1Done ? "done" : "current",',
    'state: step2Done ? "done" : step1Done ? "current" : "upcoming",',
    'state: step2Done ? "current" : "upcoming",',
), observable_rows(
    computed_rows(bool_items(4), _fe_hub_onboarding_steps),
    _fe_hub_onboarding_steps,
    ("skip-s1", "skip-s2", "skip-s3", "drop-mobile"),
), _fe_hub_onboarding_steps, ("skip-s1", "skip-s2", "skip-s3", "drop-mobile"))


def _fe_hub_outcome_summary(state, fault):
    has_items, seat_match, plain_title, known_kind, known_status = state
    if not has_items or not seat_match:
        return "null"
    if plain_title and fault != "skip-title":
        return "title"
    if known_kind and fault != "skip-kind":
        return "kind_fallback"
    if known_status and fault != "skip-status":
        return "status_fallback"
    return "null"


matrix(ASSISTANTS_HUB, "m148_fe_hub_outcome_summary", (
    "if (!items || items.length === 0) return null;",
    "if (!activityMatchesSeat(item, seat)) continue;",
    "const sanitizedTitle = sanitizePlainSummary(best.title);",
    "if (sanitizedTitle) return sanitizedTitle;",
    "const byKind = ACTIVITY_KIND_FALLBACK_COPY[best.kind.trim().toLowerCase()];",
    "const byStatus = ACTIVITY_STATUS_FALLBACK_COPY[best.status.trim().toLowerCase()];",
), observable_rows(
    computed_rows(bool_items(5), _fe_hub_outcome_summary),
    _fe_hub_outcome_summary,
    ("skip-title", "skip-kind", "skip-status"),
), _fe_hub_outcome_summary, ("skip-title", "skip-kind", "skip-status"))


# ==============================================================================
# 7. frontend/src/lib/domain/attachmentReview.ts
# ==============================================================================

def _fe_attach_preview_classify(state, fault):
    non_empty, within_limit, is_patch, is_image, is_doc = state
    if not non_empty and fault != "skip-empty":
        return "empty"
    if not within_limit and fault != "skip-limit":
        return "too_large"
    supported = is_patch or is_image or is_doc
    if not supported and fault != "allow-unsupported":
        return "unsupported_type"
    if is_patch and fault != "drop-patch":
        return "ready_patch"
    if is_image and fault != "drop-image":
        return "ready_image"
    return "ready_doc"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_preview_classify", (
    'const kind: SafeAttachmentKind = patchLike ? "code_patch" : imageMime || imageExtension ? "image" : "document";',
    "const supportedType = patchLike || imageMime || imageExtension || documentMime || documentExtension;",
    'if (byteSize === 0) status = "empty";',
    "else if (byteSize > previewLimitBytes) status = \"too_large\";",
    'else if (!supportedType) status = "unsupported_type";',
), observable_rows(
    computed_rows(bool_items(5), _fe_attach_preview_classify),
    _fe_attach_preview_classify,
    ("skip-empty", "skip-limit", "allow-unsupported", "drop-patch", "drop-image"),
), _fe_attach_preview_classify, ("skip-empty", "skip-limit", "allow-unsupported", "drop-patch", "drop-image"))


def _fe_attach_patch_bounds(state, fault):
    over_chars, over_lines, over_files, over_hunks, over_preview_lines = state
    trunc = (
        (over_chars and fault != "drop-chars")
        or (over_lines and fault != "drop-lines")
        or (over_files and fault != "drop-files")
        or (over_hunks and fault != "drop-hunks")
        or (over_preview_lines and fault != "drop-preview")
    )
    return "truncated" if trunc else "complete"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_patch_bounds", (
    "if (limited.length > MAX_PATCH_INPUT_CHARS) {",
    "if (allLines.length > MAX_PATCH_INPUT_LINES) truncated = true;",
    "if (isFileHeaderStart(lines, index) && files.length >= MAX_PATCH_FILES) {",
    "if (file.hunks.length >= MAX_PATCH_HUNKS_PER_FILE) {",
    "if (previewLineCount < MAX_PATCH_PREVIEW_LINES) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_attach_patch_bounds),
    _fe_attach_patch_bounds,
    ("drop-chars", "drop-lines", "drop-files", "drop-hunks", "drop-preview"),
), _fe_attach_patch_bounds, ("drop-chars", "drop-lines", "drop-files", "drop-hunks", "drop-preview"), gap=4000)


def _fe_attach_escape_char(state, fault):
    is_amp, is_lt, is_gt, is_ctrl, is_bidi = state
    if is_amp and fault != "skip-amp":
        return "escaped"
    if is_lt and fault != "skip-lt":
        return "escaped"
    if is_gt and fault != "skip-gt":
        return "escaped"
    if (is_ctrl or is_bidi) and fault != "skip-ctrl":
        return "replaced"
    return "raw"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_escape_char", (
    'case "&": return "&amp;";',
    'case "<": return "&lt;";',
    'case ">": return "&gt;";',
    'const isControl = (code < 32 && char !== "\\t") || code === 0x7f;',
    "const isBidiControl = (code >= 0x202a && code <= 0x202e) || (code >= 0x2066 && code <= 0x2069)",
), observable_rows(
    computed_rows(bool_items(5), _fe_attach_escape_char),
    _fe_attach_escape_char,
    ("skip-amp", "skip-lt", "skip-gt", "skip-ctrl"),
), _fe_attach_escape_char, ("skip-amp", "skip-lt", "skip-gt", "skip-ctrl"))


def _fe_attach_file_kind(state, fault):
    old_dev_null, new_dev_null, is_binary, malformed = state
    if is_binary and fault != "drop-bin":
        return "binary"
    if malformed and fault != "drop-malformed":
        return "truncated_patch"
    if old_dev_null and fault != "drop-add":
        return "added_file"
    if new_dev_null and fault != "drop-del":
        return "deleted_file"
    return "modified_file"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_file_kind", (
    'if (oldPath === "/dev/null") return "added_file";',
    'if (newPath === "/dev/null") return "deleted_file";',
    'return "modified_file";',
    "file.isBinary = true;",
    "if (remainingOld !== 0 || remainingNew !== 0) malformed = true;",
), observable_rows(
    computed_rows(bool_items(4), _fe_attach_file_kind),
    _fe_attach_file_kind,
    ("drop-bin", "drop-malformed", "drop-add", "drop-del"),
), _fe_attach_file_kind, ("drop-bin", "drop-malformed", "drop-add", "drop-del"), gap=6000)


# ==============================================================================
# 8. frontend/src/lib/domain/attentionQueue.ts
# ==============================================================================

def _fe_attention_room_kind(state, fault):
    decide, blocked, review, working = state
    if decide and fault != "skip-decide":
        return "decide"
    if blocked and fault != "skip-blocked":
        return "blocked"
    if review and fault != "skip-review":
        return "review"
    if working and fault != "skip-working":
        return "working"
    return "idle"


matrix(ATTENTION_QUEUE, "m148_fe_attention_room_kind", (
    'if (counts.decide > 0) return { roomId, kind: "decide", label: "等你拍板", count: counts.decide };',
    'if (counts.blocked > 0) return { roomId, kind: "blocked", label: "卡住了", count: counts.blocked };',
    'if (counts.review > 0) return { roomId, kind: "review", label: "待验收", count: counts.review };',
    'if (counts.working > 0) return { roomId, kind: "working", label: "正在干活", count: counts.working };',
    'return { roomId, kind: "idle", label: null, count: 0 };',
), observable_rows(
    computed_rows(bool_items(4), _fe_attention_room_kind),
    _fe_attention_room_kind,
    ("skip-decide", "skip-blocked", "skip-review", "skip-working"),
), _fe_attention_room_kind, ("skip-decide", "skip-blocked", "skip-review", "skip-working"))


def _fe_attention_snooze_clean(state, fault):
    is_approval, valid_id, valid_room, finite_times, future_restore = state
    if is_approval and fault != "allow-approval-snooze":
        return "denied"
    if not valid_id and fault != "allow-bad-id":
        return "null"
    if not valid_room and fault != "allow-bad-room":
        return "null"
    if not finite_times and fault != "allow-nan":
        return "null"
    if not future_restore and fault != "allow-expired":
        return "null"
    return "kept"


matrix(ATTENTION_QUEUE, "m148_fe_attention_snooze_clean", (
    'if (item.kind === "approval") return null;',
    'if (typeof candidate.itemId !== "string" || !candidate.itemId || candidate.itemId.length > 256) return null;',
    'if (typeof candidate.roomId !== "string" || !candidate.roomId || candidate.roomId.length > 256) return null;',
    'if (typeof candidate.snoozedAtMs !== "number" || !Number.isFinite(candidate.snoozedAtMs)) return null;',
    "if (candidate.restoreAtMs <= nowMs || candidate.restoreAtMs < candidate.snoozedAtMs) return null;",
), observable_rows(
    computed_rows(bool_items(5), _fe_attention_snooze_clean),
    _fe_attention_snooze_clean,
    ("allow-approval-snooze", "allow-bad-id", "allow-bad-room", "allow-nan", "allow-expired"),
), _fe_attention_snooze_clean, ("allow-approval-snooze", "allow-bad-id", "allow-bad-room", "allow-nan", "allow-expired"))


def _fe_attention_role_gate(state, fault):
    is_owner, is_viewer, has_pending_human, has_pending_agent, has_blocked = state
    approvals = is_owner and (has_pending_human or has_pending_agent)
    if fault == "leak-approvals" and not is_owner and (has_pending_human or has_pending_agent):
        approvals = True
    work = (not is_viewer) and has_blocked
    if fault == "leak-viewer" and is_viewer and has_blocked:
        work = True
    return f"a{int(approvals)}-w{int(work)}"


matrix(ATTENTION_QUEUE, "m148_fe_attention_role_gate", (
    'const pendingApprovals = roomSummary.role === "owner"',
    'redemption.status === "pending" && (redemption.kind === "human" || redemption.kind === "agent")',
    'const workStates = roomSummary.role === "viewer" ? [] : roomSummary.workStates ?? [];',
    'const blockedStates = workStates.filter((state) => state.workState === "blocked");',
), observable_rows(
    computed_rows(bool_items(5), _fe_attention_role_gate),
    _fe_attention_role_gate,
    ("leak-approvals", "leak-viewer"),
), _fe_attention_role_gate, ("leak-approvals", "leak-viewer"))


# ==============================================================================
# 9. frontend/src/lib/domain/cloudInvite.ts
# ==============================================================================

def _fe_cloud_invite_reducer(state, fault):
    state_kind, event_type, token_match = state
    if event_type == "reset" and fault != "ignore-reset":
        return "idle"
    if event_type == "generate":
        return "generating" if (state_kind == "idle" or fault == "gen-any") else state_kind
    if event_type == "generationFailed":
        return "idle" if (state_kind == "generating" or fault == "fail-any") else state_kind
    if event_type == "generated":
        return "ready" if (state_kind == "generating" or fault == "ready-any") else state_kind
    if not token_match and fault != "skip-token-match":
        return state_kind
    if state_kind in ("approved", "denied", "expired") and fault != "override-terminal":
        return state_kind
    if event_type == "copied" and state_kind != "ready" and fault != "copy-any":
        return state_kind
    return event_type


matrix(CLOUD_INVITE, "m148_fe_cloud_invite_reducer", (
    'if (event.type === "reset") return { kind: "idle" };',
    'if (event.type === "generate") return state.kind === "idle" ? { kind: "generating" } : state;',
    'if (event.type === "generationFailed") return state.kind === "generating" ? { kind: "idle" } : state;',
    'if (event.type === "generated") {',
    'if (!("token" in state) || !("token" in event) || state.token !== event.token) return state;',
    'if (state.kind === "approved" || state.kind === "denied" || state.kind === "expired") return state;',
    'if (event.type === "copied" && state.kind !== "ready") return state;',
), observable_rows(
    computed_rows(
        ((f"{s}-{e}-t{int(t)}", (s, e, t))
         for s in ("idle", "generating", "ready", "copied", "pending", "approved", "denied", "expired")
         for e in ("reset", "generate", "generationFailed", "generated", "copied", "approved", "denied")
         for t in (False, True)),
        _fe_cloud_invite_reducer,
    ),
    _fe_cloud_invite_reducer,
    ("ignore-reset", "gen-any", "fail-any", "ready-any", "skip-token-match", "override-terminal", "copy-any"),
), _fe_cloud_invite_reducer, ("ignore-reset", "gen-any", "fail-any", "ready-any", "skip-token-match", "override-terminal", "copy-any"))


# ==============================================================================
# 10. frontend/src/lib/domain/codeBlockSummary.ts
# ==============================================================================

def _fe_codeblock_is_diff(state, fault):
    lang_diff, has_hunk, has_file_pair, has_git_hdr, has_changed = state
    if lang_diff and fault != "skip-lang-diff":
        return True
    has_hdr = has_hunk or has_file_pair or has_git_hdr
    if has_changed and has_hdr and fault != "skip-hdr":
        return True
    return False


matrix(CODE_BLOCK_SUMMARY, "m148_fe_codeblock_is_diff", (
    'if (normalized === "diff" || normalized === "patch") return true;',
    'const hasHunk = lines.some((line) => line.startsWith("@@"));',
    'const hasFilePair = lines.some((line) => line.startsWith("--- ")) && lines.some((line) => line.startsWith("+++ "));',
    'const hasGitHeader = lines.some((line) => line.startsWith("diff --git "));',
    "return hasChangedLine && (hasHunk || hasFilePair || hasGitHeader);",
), observable_rows(
    computed_rows(bool_items(5), _fe_codeblock_is_diff),
    _fe_codeblock_is_diff,
    ("skip-lang-diff", "skip-hdr"),
), _fe_codeblock_is_diff, ("skip-lang-diff", "skip-hdr"))


def _fe_codeblock_header_title(state, fault):
    is_diff, zero_files, one_file, multi_files, is_large = state
    if not is_diff and fault != "treat-as-diff":
        return "plain_large" if is_large else "plain"
    if one_file and not zero_files and not multi_files and fault != "bad-one":
        return "single_file"
    if multi_files and not zero_files and fault != "bad-multi":
        return "multi_files"
    return "generic_diff"


matrix(CODE_BLOCK_SUMMARY, "m148_fe_codeblock_header_title", (
    "const LARGE_BLOCK_LINE_THRESHOLD = 14;",
    "const isLarge = safeLineCount > LARGE_BLOCK_LINE_THRESHOLD;",
    "if (!isDiff) {",
    "files.length === 1",
    "files.length > 1",
), observable_rows(
    computed_rows(bool_items(5), _fe_codeblock_header_title),
    _fe_codeblock_header_title,
    ("treat-as-diff", "bad-one", "bad-multi"),
), _fe_codeblock_header_title, ("treat-as-diff", "bad-one", "bad-multi"), gap=4000)


# ==============================================================================
# 11. frontend/src/lib/domain/commandPaletteActions.ts
# ==============================================================================

def _fe_cmd_batch_count(state, fault):
    owned, is_later, has_err, status_undo, status_submitting = state
    if not owned and fault != "count-unowned":
        return "skip"
    if is_later:
        return "undoable" if (status_undo or fault == "later-always-undo") else "processed"
    if has_err and fault != "ignore-err":
        return "failed"
    if status_undo and fault != "skip-undo":
        return "undoable"
    if status_submitting and fault != "skip-submitting":
        return "inProgress"
    return "processed"


matrix(CMD_PALETTE_ACTIONS, "m148_fe_cmd_batch_count", (
    "if (!ownedItemIds.has(itemId)) continue;",
    'if (batch.action === "later") {',
    "if (decisionErrors[itemId]) {",
    'if (entry?.status === "undo") counts.undoable += 1;',
    'else if (entry?.status === "submitting") counts.inProgress += 1;',
    'else if (entry?.status === "succeeded") counts.processed += 1;',
), observable_rows(
    computed_rows(bool_items(5), _fe_cmd_batch_count),
    _fe_cmd_batch_count,
    ("count-unowned", "later-always-undo", "ignore-err", "skip-undo", "skip-submitting"),
), _fe_cmd_batch_count, ("count-unowned", "later-always-undo", "ignore-err", "skip-undo", "skip-submitting"))


def _fe_cmd_approval_item(state, fault):
    valid_kind, is_pending, is_human = state
    if (not valid_kind or not is_pending) and fault != "allow-nonpending":
        return "null"
    if is_human and fault != "bad-human":
        return "human_with_username"
    return "agent_null_username"


matrix(CMD_PALETTE_ACTIONS, "m148_fe_cmd_approval_item", (
    'const kind = row.kind === "human" ? "human" : row.kind === "agent" ? "agent" : null;',
    'if (!kind || row.status !== "pending") return null;',
    'const username = kind === "human" ? cleanIdentityText(row.redeemer_username) : null;',
    'token: "",',
), observable_rows(
    computed_rows(bool_items(3), _fe_cmd_approval_item),
    _fe_cmd_approval_item,
    ("allow-nonpending", "bad-human"),
), _fe_cmd_approval_item, ("allow-nonpending", "bad-human"))


def _fe_cmd_footer_model(state, fault):
    is_nav, is_approval, is_attention, has_selected, quick_keys = state
    if is_nav and fault != "leak-nav":
        return "nav_only"
    consequence = "approval_undo" if is_approval else ("later_note" if is_attention else "none")
    if not quick_keys and fault != "ignore-typing":
        consequence += "_typing"
    if has_selected and fault != "drop-selected":
        consequence += "_batch"
    return consequence


matrix(CMD_PALETTE_ACTIONS, "m148_fe_cmd_footer_model", (
    'if (subject.kind === "approval" || selectedApprovalCount > 0) {',
    'if (subject.kind !== "navigation") {',
    "consequence = null;",
    'if (!quickKeysAvailable && subject.kind !== "navigation") {',
), observable_rows(
    computed_rows(bool_items(5), _fe_cmd_footer_model),
    _fe_cmd_footer_model,
    ("leak-nav", "ignore-typing", "drop-selected"),
), _fe_cmd_footer_model, ("leak-nav", "ignore-typing", "drop-selected"))


# ==============================================================================
# 12. frontend/src/lib/domain/commandPaletteSearch.ts
# ==============================================================================

def _fe_palette_fuzzy_score(state, fault):
    empty_q, exact, prefix, substr, subseq = state
    if empty_q and fault != "score-empty-null":
        return 0
    if exact and fault != "skip-exact":
        return -1
    if prefix and fault != "skip-prefix":
        return 0
    if substr and fault != "skip-substr":
        return 1
    if subseq and fault != "skip-subseq":
        return 4
    return None


matrix(CMD_PALETTE_SEARCH, "m148_fe_palette_fuzzy_score", (
    "if (!needle) return 0;",
    "if (haystack === needle) return -1;",
    "if (index === 0) return 0;",
    "if (index > 0) return 1;",
    "if (position < 0) return null;",
    "return 4;",
), observable_rows(
    computed_rows(bool_items(5), _fe_palette_fuzzy_score),
    _fe_palette_fuzzy_score,
    ("score-empty-null", "skip-exact", "skip-prefix", "skip-substr", "skip-subseq"),
), _fe_palette_fuzzy_score, ("score-empty-null", "skip-exact", "skip-prefix", "skip-substr", "skip-subseq"))


def _fe_palette_group_for(state, fault):
    is_room, is_attention, is_assistant_cmd = state
    if is_room and fault != "bad-room":
        return "rooms"
    if is_attention and fault != "bad-attn":
        return "attention"
    if is_assistant_cmd and fault != "bad-assistant":
        return "assistants"
    return "actions"


matrix(CMD_PALETTE_SEARCH, "m148_fe_palette_group_for", (
    'if (kind === "room") return "rooms";',
    'if (kind === "attention") return "attention";',
    '["working-assistants", "agents", "rescan-assistants", "pairing-guide"].includes(commandId ?? "")',
    'return "assistants";',
    'return "actions";',
), observable_rows(
    computed_rows(bool_items(3), _fe_palette_group_for),
    _fe_palette_group_for,
    ("bad-room", "bad-attn", "bad-assistant"),
), _fe_palette_group_for, ("bad-room", "bad-attn", "bad-assistant"))


def _fe_palette_index_nav(state, fault):
    has_items, in_range, neg_delta = state
    if not has_items and fault != "allow-empty-idx":
        return -1
    if not in_range and fault != "skip-clamp":
        return "reset_base"
    return "wrap_prev" if neg_delta else "wrap_next"


matrix(CMD_PALETTE_SEARCH, "m148_fe_palette_index_nav", (
    "if (count <= 0) return -1;",
    "const base = currentIndex >= 0 && currentIndex < count ? currentIndex : delta < 0 ? 0 : -1;",
    "return ((base + delta) % count + count) % count;",
), observable_rows(
    computed_rows(bool_items(3), _fe_palette_index_nav),
    _fe_palette_index_nav,
    ("allow-empty-idx", "skip-clamp"),
), _fe_palette_index_nav, ("allow-empty-idx", "skip-clamp"))


def _fe_palette_empty_and_load(state, fault):
    non_empty_query, over_limit, is_loading, zero_entries = state
    create_room = "offered" if (non_empty_query and fault != "drop-create") else "null"
    trunc = "clipped" if (non_empty_query and over_limit and fault != "skip-trunc") else "full"
    skel = "show" if (is_loading and zero_entries and fault != "always-skel") else "hide"
    return f"{create_room}:{trunc}:{skel}"


matrix(CMD_PALETTE_SEARCH, "m148_fe_palette_empty_and_load", (
    "if (cleaned.length <= EMPTY_STATE_QUERY_LIMIT) return cleaned;",
    'createRoomName: fullName.length > 0 ? fullName.slice(0, 60) : null,',
    "const showSkeleton = isLoading && entryCount === 0;",
    "skeletonRowCount: showSkeleton ? COMMAND_PALETTE_SKELETON_ROW_COUNT : 0,",
), observable_rows(
    computed_rows(bool_items(4), _fe_palette_empty_and_load),
    _fe_palette_empty_and_load,
    ("drop-create", "skip-trunc", "always-skel"),
), _fe_palette_empty_and_load, ("drop-create", "skip-trunc", "always-skel"))


def _fe_palette_recents_parse(state, fault):
    is_array, valid_id, not_seen, under_limit = state
    if not is_array and fault != "allow-nonarray":
        return "empty"
    if not valid_id and fault != "allow-blank":
        return "skip"
    if not not_seen and fault != "allow-dup":
        return "skip"
    if not under_limit and fault != "ignore-limit":
        return "stop"
    return "push"


matrix(CMD_PALETTE_SEARCH, "m148_fe_palette_recents_parse", (
    "if (!Array.isArray(parsed)) return [];",
    "if (!roomId || seen.has(roomId)) continue;",
    "seen.add(roomId);",
    "if (result.length >= limit) break;",
), observable_rows(
    computed_rows(bool_items(4), _fe_palette_recents_parse),
    _fe_palette_recents_parse,
    ("allow-nonarray", "allow-blank", "allow-dup", "ignore-limit"),
), _fe_palette_recents_parse, ("allow-nonarray", "allow-blank", "allow-dup", "ignore-limit"))


# ==============================================================================
# 13. frontend/src/lib/domain/composerCapsules.ts
# ==============================================================================

def _fe_capsules_classify(state, fault):
    is_img_ext, is_code_ext, is_doc_ext, is_img_mime, is_text_mime = state
    if is_img_ext and fault != "drop-img":
        return "image"
    if is_code_ext and fault != "drop-code":
        return "code"
    if is_doc_ext and fault != "drop-doc":
        return "document"
    if is_img_mime and fault != "drop-img-mime":
        return "image"
    if is_text_mime and fault != "drop-text-mime":
        return "document"
    return "file"


matrix(COMPOSER_CAPSULES, "m148_fe_capsules_classify", (
    'if (ext && IMAGE_EXTS.has(ext)) return "image";',
    'if (ext && CODE_EXTS.has(ext)) return "code";',
    'if (ext && DOC_EXTS.has(ext)) return "document";',
    'if (normalizedMime.startsWith("image/")) return "image";',
    'if (normalizedMime.startsWith("text/")) return "document";',
    'return "file";',
), observable_rows(
    computed_rows(bool_items(5), _fe_capsules_classify),
    _fe_capsules_classify,
    ("drop-img", "drop-code", "drop-doc", "drop-img-mime", "drop-text-mime"),
), _fe_capsules_classify, ("drop-img", "drop-code", "drop-doc", "drop-img-mime", "drop-text-mime"))


def _fe_capsules_draft(state, fault):
    has_text, has_attachment, is_long, disabled, has_menu = state
    can_send = has_text or has_attachment
    if fault == "require-text" and has_attachment and not has_text:
        can_send = False
    active = (not disabled) and has_menu
    if fault == "active-when-disabled" and disabled and has_menu:
        active = True
    meta = "long" if (is_long and fault != "drop-long") else "short"
    return f"send{int(can_send)}-act{int(active)}-{meta}"


matrix(COMPOSER_CAPSULES, "m148_fe_capsules_draft_and_state", (
    "const canSend = !isEmpty || input.hasAttachment;",
    "const isLong = charCount >= threshold;",
    "mentionActive: !input.disabled && input.hasMentionMenu,",
    "actionsActive: !input.disabled && input.hasCommandMenu,",
), observable_rows(
    computed_rows(bool_items(5), _fe_capsules_draft),
    _fe_capsules_draft,
    ("require-text", "active-when-disabled", "drop-long"),
), _fe_capsules_draft, ("require-text", "active-when-disabled", "drop-long"), gap=4000)


def _fe_capsules_slash_plan(state, fault):
    existing_slash, empty_text, ends_newline = state
    if existing_slash and fault != "ignore-existing":
        return "focus-existing"
    if empty_text and fault != "bad-empty":
        return "open_root"
    if ends_newline and fault != "double-newline":
        return "open_append"
    return "open_newline"


matrix(COMPOSER_CAPSULES, "m148_fe_capsules_slash_plan", (
    "if (/(?:^|\\n)\\/[^\\s/]*$/u.test(before)) {",
    'return { kind: "focus-existing", nextText: text, nextCursor: bounded };',
    'return { kind: "open", nextText: "/", nextCursor: 1 };',
    'const needsNewline = text.length > 0 && !text.endsWith("\\n");',
    'const token = needsNewline ? "\\n/" : "/";',
), observable_rows(
    computed_rows(bool_items(3), _fe_capsules_slash_plan),
    _fe_capsules_slash_plan,
    ("ignore-existing", "bad-empty", "double-newline"),
), _fe_capsules_slash_plan, ("ignore-existing", "bad-empty", "double-newline"))


# ==============================================================================
# 14. frontend/src/lib/domain/composerCommands.ts
# ==============================================================================

def _fe_cmd_parse_line(state, fault):
    starts_slash, is_todo, is_search, is_exact_unit, trailing_junk = state
    if not starts_slash and fault != "allow-no-slash":
        return "null"
    if is_todo and fault != "drop-todo":
        return "checklist.add"
    if is_search and fault != "drop-search":
        return "room.search"
    if is_exact_unit and not trailing_junk and fault != "drop-unit":
        return "unit_cmd"
    return "null"


matrix(COMPOSER_COMMANDS, "m148_fe_cmd_parse_line", (
    'const todo = commandRest(line, "/待办");',
    'const search = commandRest(line, "/搜索");',
    '["/邀请", { type: "room.invite" } ],',
    '["/锁定", { type: "room.lock" } ],',
    '["/交办", { type: "intent.handoff" } ],',
    "if (rest !== null && !rest.trim()) return command;",
), observable_rows(
    computed_rows(bool_items(5), _fe_cmd_parse_line),
    _fe_cmd_parse_line,
    ("allow-no-slash", "drop-todo", "drop-search", "drop-unit"),
), _fe_cmd_parse_line, ("allow-no-slash", "drop-todo", "drop-search", "drop-unit"))


def _fe_cmd_serialize(state, fault):
    dup_key, blank_label, is_handoff = state
    if (dup_key or blank_label) and fault != "allow-bad-recipient":
        prefix = "skip"
    else:
        prefix = "mention"
    body = "handoff" if (is_handoff and fault != "skip-handoff") else "plain"
    return f"{prefix}:{body}"


matrix(COMPOSER_COMMANDS, "m148_fe_cmd_serialize", (
    "if (!recipient.label.trim() || seen.has(recipient.key)) return false;",
    "seen.add(recipient.key);",
    'const body = submission.intent === "handoff" ? handoffText(submission.text) : submission.text;',
    "return `${prefix}${body}`;",
), observable_rows(
    computed_rows(bool_items(3), _fe_cmd_serialize),
    _fe_cmd_serialize,
    ("allow-bad-recipient", "skip-handoff"),
), _fe_cmd_serialize, ("allow-bad-recipient", "skip-handoff"))


def _fe_cmd_remove_line(state, fault):
    is_standalone, has_crlf_after, has_lf_after, has_lf_before = state
    if is_standalone and fault != "bad-standalone":
        return "standalone"
    if has_crlf_after and fault != "bad-crlf":
        return "drop_crlf_after"
    if has_lf_after and fault != "bad-lf-after":
        return "drop_lf_after"
    if has_lf_before and fault != "bad-lf-before":
        return "drop_lf_before"
    return "exact_slice"


matrix(COMPOSER_COMMANDS, "m148_fe_cmd_remove_line", (
    "export function isStandaloneComposerCommand(input: string, match: ComposerCommandMatch): boolean {",
    'if (input[end] === "\\r" && input[end + 1] === "\\n") end += 2;',
    'else if (input[end] === "\\n") end += 1;',
    'else if (start > 0 && input[start - 1] === "\\n") {',
    "return input.slice(0, start) + input.slice(end);",
), observable_rows(
    computed_rows(bool_items(4), _fe_cmd_remove_line),
    _fe_cmd_remove_line,
    ("bad-standalone", "bad-crlf", "bad-lf-after", "bad-lf-before"),
), _fe_cmd_remove_line, ("bad-standalone", "bad-crlf", "bad-lf-after", "bad-lf-before"))


# ==============================================================================
# 15. frontend/src/lib/domain/composerInteraction.ts
# ==============================================================================

def _fe_composer_submit_guard(state, fault):
    prevented, composing, key_229, is_enter, shift_key = state
    if prevented and fault != "ignore-prevented":
        return "prevented"
    if (composing or key_229) and fault != "ignore-ime":
        return "composing"
    if not is_enter and fault != "ignore-key":
        return "not-enter"
    if shift_key and fault != "ignore-shift":
        return "newline"
    return "allow"


matrix(COMPOSER_INTERACTION, "m148_fe_composer_submit_guard", (
    'if (event.defaultPrevented) return "prevented";',
    'if (event.composing || event.isComposing || event.keyCode === 229) return "composing";',
    'if (event.key !== "Enter") return "not-enter";',
    'if (event.shiftKey) return "newline";',
    'return "allow";',
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_submit_guard),
    _fe_composer_submit_guard,
    ("ignore-prevented", "ignore-ime", "ignore-key", "ignore-shift"),
), _fe_composer_submit_guard, ("ignore-prevented", "ignore-ime", "ignore-key", "ignore-shift"))


def _fe_composer_escape_order(state, fault):
    preview_open, cmd_open, mention_open, has_reply = state
    if preview_open and fault != "skip-preview":
        return "close-preview"
    if cmd_open and fault != "skip-cmd":
        return "close-command-menu"
    if mention_open and fault != "skip-mention":
        return "close-mention-menu"
    if has_reply and fault != "skip-reply":
        return "cancel-reply"
    return "none"


matrix(COMPOSER_INTERACTION, "m148_fe_composer_escape_order", (
    'if (state.attachmentPreviewOpen) {',
    'return { action: "close-preview", clearsDraft: false, consumesEvent: true };',
    'if (state.commandMenuOpen) {',
    'return { action: "close-command-menu", clearsDraft: false, consumesEvent: true };',
    'if (state.mentionMenuOpen) {',
    'return { action: "close-mention-menu", clearsDraft: false, consumesEvent: true };',
    'if (state.hasReplyTarget) {',
    'return { action: "cancel-reply", clearsDraft: false, consumesEvent: true };',
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_escape_order),
    _fe_composer_escape_order,
    ("skip-preview", "skip-cmd", "skip-mention", "skip-reply"),
), _fe_composer_escape_order, ("skip-preview", "skip-cmd", "skip-mention", "skip-reply"))


def _fe_composer_enqueue(state, fault):
    valid, under_single, not_dup, under_count, under_total = state
    if not valid and fault != "allow-invalid":
        return "invalid"
    if not under_single and fault != "allow-single":
        return "file-too-large"
    if not not_dup and fault != "allow-dup":
        return "duplicate"
    if not under_count and fault != "allow-count":
        return "too-many"
    if not under_total and fault != "allow-total":
        return "total-too-large"
    return "added"


matrix(COMPOSER_INTERACTION, "m148_fe_composer_enqueue", (
    'if (!trimmedId || !trimmedName || candidateBytes === null) {',
    'if (candidateBytes > maxSingleBytes) {',
    'if (current.some((item) => item.id.trim() === trimmedId || attachmentIdentityKey(item) === candidateKey)) {',
    'if (current.length >= maxCount) {',
    'if (currentTotal + candidateBytes > maxTotalBytes) {',
    'return { kind: "added", queue: nextQueue, totalBytes: currentTotal + candidateBytes };',
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_enqueue),
    _fe_composer_enqueue,
    ("allow-invalid", "allow-single", "allow-dup", "allow-count", "allow-total"),
), _fe_composer_enqueue, ("allow-invalid", "allow-single", "allow-dup", "allow-count", "allow-total"))


def _fe_composer_rail_priority(state, fault):
    is_decide, is_review, is_working, is_pinned, has_unread = state
    if is_decide and fault != "skip-decide":
        return 0
    if is_review and fault != "skip-review":
        return 1
    if is_working and fault != "skip-working":
        return 2
    if is_pinned and fault != "skip-pinned":
        return 3
    if has_unread and fault != "skip-unread":
        return 4
    return 5


matrix(COMPOSER_INTERACTION, "m148_fe_composer_rail_priority", (
    'if (entry.status === "decide") return 0;',
    'if (entry.status === "review") return 1;',
    'if (entry.status === "working") return 2;',
    "if (entry.pinned) return 3;",
    "if (entry.unread > 0) return 4;",
    "return 5;",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_rail_priority),
    _fe_composer_rail_priority,
    ("skip-decide", "skip-review", "skip-working", "skip-pinned", "skip-unread"),
), _fe_composer_rail_priority, ("skip-decide", "skip-review", "skip-working", "skip-pinned", "skip-unread"))


# ==============================================================================
# 16. frontend/src/lib/domain/decisionStream.ts
# ==============================================================================

def _fe_decision_receipt_classify(state, fault):
    non_empty, is_approved, is_denied, is_pending = state
    if not non_empty and fault != "allow-empty":
        return "null"
    if is_approved and fault != "drop-approved":
        return "approved"
    if is_denied and fault != "drop-denied":
        return "denied"
    if is_pending and fault != "drop-pending":
        return "pending"
    return "null"


matrix(DECISION_STREAM, "m148_fe_decision_receipt_classify", (
    "if (!normalized) return null;",
    'if (normalized.includes("审批已批准") || normalized.includes("已同意加入")) {',
    'if (normalized.includes("审批已拒绝") || normalized.includes("已拒绝加入")) {',
    'if (normalized.includes("审批请求") || normalized.includes("申请加入")) {',
    "return null;",
), observable_rows(
    computed_rows(bool_items(4), _fe_decision_receipt_classify),
    _fe_decision_receipt_classify,
    ("allow-empty", "drop-approved", "drop-denied", "drop-pending"),
), _fe_decision_receipt_classify, ("allow-empty", "drop-approved", "drop-denied", "drop-pending"))


def _fe_decision_impact(state, fault):
    is_agent, encrypted, can_decide, is_dup = state
    if is_dup and fault != "keep-dup":
        return "deduped_skip"
    eyebrow = "decide" if (can_decide and fault != "flip-eyebrow") else "request"
    kind = "agent" if (is_agent and fault != "flip-kind") else "human"
    enc = "enc" if (not is_agent and encrypted and fault != "drop-enc") else "std"
    return f"{eyebrow}:{kind}:{enc}"


matrix(DECISION_STREAM, "m148_fe_decision_impact", (
    "if (seen.has(key)) continue;",
    'const isAgent = request.kind === "agent";',
    'const eyebrow = canDecide ? "等你拍板" : "加入申请";',
    "房主设备完成确认前，对方看不到加密聊天；确认后只能看到这个房间的内容。",
), observable_rows(
    computed_rows(bool_items(4), _fe_decision_impact),
    _fe_decision_impact,
    ("keep-dup", "flip-eyebrow", "flip-kind", "drop-enc"),
), _fe_decision_impact, ("keep-dup", "flip-eyebrow", "flip-kind", "drop-enc"))


def _fe_decision_format_outcome(state, fault):
    outcome_approved, outcome_denied, is_agent, has_details = state
    if outcome_approved and fault != "bad-approved":
        label = "approved_agent" if is_agent else "approved_human"
    elif outcome_denied and fault != "bad-denied":
        label = "denied"
    else:
        label = "expired"
    return f"{label}:{'detail' if (has_details or fault == 'drop-fallback') else 'fallback'}"


matrix(DECISION_STREAM, "m148_fe_decision_format_outcome", (
    'resolution.outcome === "approved"',
    'resolution.outcome === "denied"',
    "if (detailParts.length === 0) {",
    "对方不会进入这个房间。",
    "如需加入，请重新发送邀请链接。",
), observable_rows(
    computed_rows(bool_items(4), _fe_decision_format_outcome),
    _fe_decision_format_outcome,
    ("bad-approved", "bad-denied", "drop-fallback"),
), _fe_decision_format_outcome, ("bad-approved", "bad-denied", "drop-fallback"))


# ==============================================================================
# 17. frontend/src/lib/domain/displayMessages.ts
# ==============================================================================

def _fe_display_actor_enrich(state, fault):
    is_me, is_agent, from_invite, is_cloud_kind, other_owner = state
    if is_me and fault != "flip-me":
        return "me"
    if not is_agent and fault != "flip-human":
        return "human"
    if (from_invite or is_cloud_kind) and fault != "flip-cloud":
        return "cloud"
    if other_owner and fault != "drop-owner":
        return "local_other_owner"
    return "local"


matrix(DISPLAY_MESSAGES, "m148_fe_display_actor_enrich", (
    'const actor: ActorKind = me ? "me" : message.sender_type !== "agent" ? "human"',
    ': seat?.source === "invite" || seat?.kind === "cloud-agent" ? "cloud" : "local";',
    'const seatOwner = seat && seat.owner_user_id !== userId ? source.memberNames?.get(seat.owner_user_id) : undefined;',
    'display.actor === "local" && seatOwner ? `电脑端 · ${seatOwner} 接入` : display.sourceSubtitle,',
), observable_rows(
    computed_rows(bool_items(5), _fe_display_actor_enrich),
    _fe_display_actor_enrich,
    ("flip-me", "flip-human", "flip-cloud", "drop-owner"),
), _fe_display_actor_enrich, ("flip-me", "flip-human", "flip-cloud", "drop-owner"), gap=3500)


# ==============================================================================
# 18. frontend/src/lib/domain/helperSetup.ts
# ==============================================================================

def _fe_helper_download_url(state, fault):
    is_string, non_empty, bad_scheme, http_or_https, ends_tarball = state
    if (not is_string or not non_empty) and fault != "allow-empty":
        return False
    if bad_scheme and fault != "allow-bad-scheme":
        return False
    if not http_or_https and fault != "allow-other-proto":
        return False
    if not ends_tarball and fault != "allow-any-path":
        return False
    return True


matrix(HELPER_SETUP, "m148_fe_helper_download_url", (
    'if (typeof url !== "string") return false;',
    "if (!trimmed) return false;",
    "if (/^(?:javascript|data|vbscript|file):/i.test(trimmed)) return false;",
    'if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return false;',
    'return parsed.pathname.endsWith("/downloads/xmtp-member-latest.tar.gz");',
), observable_rows(
    computed_rows(bool_items(5), _fe_helper_download_url),
    _fe_helper_download_url,
    ("allow-empty", "allow-bad-scheme", "allow-other-proto", "allow-any-path"),
), _fe_helper_download_url, ("allow-empty", "allow-bad-scheme", "allow-other-proto", "allow-any-path"))


def _fe_helper_platform_phase(state, fault):
    is_mobile_ua, is_ipad_touch, is_win, running, paired = state
    if (is_mobile_ua or is_ipad_touch) and fault != "skip-mobile":
        platform = "mobile"
    elif is_win and fault != "skip-win":
        platform = "windows"
    else:
        platform = "posix"
    if running and paired and fault != "skip-ready":
        phase = "ready"
    elif running and fault != "skip-pair":
        phase = "pair"
    else:
        phase = "download"
    return f"{platform}:{phase}"


matrix(HELPER_SETUP, "m148_fe_helper_platform_phase", (
    "if (/iPhone|iPad|iPod|Android|Mobile/i.test(ua) || (/Macintosh/i.test(ua) && maxTouchPoints > 1)) {",
    'return "mobile";',
    'if (/Windows/i.test(ua)) return "windows";',
    'if (input.running && input.paired) return "ready";',
    'if (input.running) return "pair";',
    'return "download";',
), observable_rows(
    computed_rows(bool_items(5), _fe_helper_platform_phase),
    _fe_helper_platform_phase,
    ("skip-mobile", "skip-win", "skip-ready", "skip-pair"),
), _fe_helper_platform_phase, ("skip-mobile", "skip-win", "skip-ready", "skip-pair"))


# ==============================================================================
# 19. frontend/src/lib/domain/homeArchive.ts
# ==============================================================================

def _fe_home_archive_partition(state, fault):
    in_done_set, toggle_done = state
    bucket = "archived" if (in_done_set and fault != "flip-bucket") else "active"
    next_state = "done" if (toggle_done and fault != "invert-toggle") else "undone"
    return f"{bucket}:{next_state}"


matrix(HOME_ARCHIVE, "m148_fe_home_archive_partition", (
    "(doneRoomIds.has(room.id) ? archivedRooms : activeRooms).push(room);",
    "return { activeRooms, archivedRooms };",
    "if (done) next.add(roomId);",
    "else next.delete(roomId);",
), observable_rows(
    computed_rows(bool_items(2), _fe_home_archive_partition),
    _fe_home_archive_partition,
    ("flip-bucket", "invert-toggle"),
), _fe_home_archive_partition, ("flip-bucket", "invert-toggle"))


# ==============================================================================
# 20. frontend/src/lib/domain/homePrivacyTrust.ts
# ==============================================================================

def _fe_privacy_shared_boundary(state, fault):
    is_string, non_empty, ge_min, le_max, safe_chars = state
    if (not is_string or not non_empty) and fault != "allow-empty":
        return "invalid:empty"
    if not ge_min and fault != "allow-short":
        return "invalid:too-short"
    if not le_max and fault != "allow-long":
        return "invalid:too-long"
    if not safe_chars and fault != "allow-unsafe":
        return "invalid:invalid-chars"
    return "valid:readonly"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_shared_boundary", (
    "isReadOnly: true as const,",
    "canPost: false as const,",
    "if (token.length < MIN_SHARED_TOKEN_CHARS) {",
    "if (token.length > MAX_SHARED_TOKEN_CHARS) {",
    "if (!SHARED_TOKEN_SAFE_RE.test(token)) {",
    'kind: "valid",',
), observable_rows(
    computed_rows(bool_items(5), _fe_privacy_shared_boundary),
    _fe_privacy_shared_boundary,
    ("allow-empty", "allow-short", "allow-long", "allow-unsafe"),
), _fe_privacy_shared_boundary, ("allow-empty", "allow-short", "allow-long", "allow-unsafe"))


def _fe_privacy_passphrase_strength(state, fault):
    non_empty, ge_min, ge_14, ge_18, high_variety = state
    if not non_empty and fault != "skip-empty":
        return 0
    if not ge_min and fault != "skip-min":
        return 1
    if (ge_18 or (ge_14 and high_variety)) and fault != "skip-strong":
        return 4
    if (ge_14 or high_variety) and fault != "skip-good":
        return 3
    return 2


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_passphrase_strength", (
    "if (value.length === 0) {",
    "if (value.length < safeMin) {",
    "if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {",
    "if (value.length >= 14 || variety >= 3) {",
    "score: 2,",
), observable_rows(
    computed_rows(bool_items(5), _fe_privacy_passphrase_strength),
    _fe_privacy_passphrase_strength,
    ("skip-empty", "skip-min", "skip-strong", "skip-good"),
), _fe_privacy_passphrase_strength, ("skip-empty", "skip-min", "skip-strong", "skip-good"))


def _fe_privacy_helper_triage(state, fault):
    mobile, running, paired = state
    if mobile and fault != "skip-mobile":
        return "mobile-handoff"
    if running and paired and fault != "skip-connected":
        return "connected"
    if running and fault != "skip-pair":
        return "ready-to-pair"
    return "waiting-install"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_helper_triage", (
    "if (input.mobile) {",
    'phase: "mobile-handoff",',
    "if (input.running && input.paired) {",
    'phase: "connected",',
    "if (input.running) {",
    'phase: "ready-to-pair",',
    'phase: "waiting-install",',
), observable_rows(
    computed_rows(bool_items(3), _fe_privacy_helper_triage),
    _fe_privacy_helper_triage,
    ("skip-mobile", "skip-connected", "skip-pair"),
), _fe_privacy_helper_triage, ("skip-mobile", "skip-connected", "skip-pair"))


def _fe_privacy_room_encryption(state, fault):
    is_encrypted, is_group_ready, archived, status_decide, status_working = state
    enc = "encrypted" if (is_encrypted and is_group_ready) else ("pending" if is_encrypted else "plain")
    if fault == "leak-encrypted" and is_encrypted and not is_group_ready:
        enc = "encrypted"
    if archived and fault != "count-archived":
        return f"archived:{enc}"
    if status_decide and fault != "skip-decide":
        return f"decide:{enc}"
    if status_working and fault != "skip-working":
        return f"working:{enc}"
    return f"other:{enc}"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_room_encryption", (
    "if (room.archived) {",
    'const encryptionState: RoomCardTrustSummary["encryptionState"] = input.isEncrypted',
    '? (input.isGroupReady ? "encrypted" : "pending")',
    ': "plain";',
), observable_rows(
    computed_rows(bool_items(5), _fe_privacy_room_encryption),
    _fe_privacy_room_encryption,
    ("leak-encrypted", "count-archived", "skip-decide", "skip-working"),
), _fe_privacy_room_encryption, ("leak-encrypted", "count-archived", "skip-decide", "skip-working"), gap=5500)


def _fe_privacy_triage_headline(state, fault):
    has_active, has_archived, has_decide, has_working, has_review = state
    if not has_active and fault != "skip-empty":
        return "archived_empty" if has_archived else "no_rooms"
    if has_decide and fault != "skip-decide":
        return "decide"
    if has_working and fault != "skip-working":
        return "working"
    if has_review and fault != "skip-review":
        return "review"
    return "quiet"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_triage_headline", (
    "if (totalActive === 0) {",
    "} else if (decide > 0) {",
    "} else if (working > 0) {",
    "} else if (review > 0) {",
    'headline = "一切都安安静静，想做点什么随时开口。";',
), observable_rows(
    computed_rows(bool_items(5), _fe_privacy_triage_headline),
    _fe_privacy_triage_headline,
    ("skip-empty", "skip-decide", "skip-working", "skip-review"),
), _fe_privacy_triage_headline, ("skip-empty", "skip-decide", "skip-working", "skip-review"))


def _fe_privacy_error_mapping(state, fault):
    err_kind = state[0]
    if err_kind == "incorrect-password":
        return "password:danger" if fault != "bad-field" else "general:danger"
    if err_kind == "password-too-short":
        return "password:attn" if fault != "bad-short" else "general:attn"
    if err_kind == "password-mismatch":
        return "confirm:attn" if fault != "bad-confirm" else "password:attn"
    if err_kind == "cancelled":
        return "general:neutral" if fault != "bad-cancel" else "general:danger"
    return "general:preserve" if fault != "drop-preserve" else "general:wipe"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_error_mapping", (
    'case "incorrect-password":',
    'case "password-too-short":',
    'case "password-mismatch":',
    'case "cancelled":',
    "preservesLocalData: true,",
), observable_rows(
    computed_rows(
        ((k, (k,)) for k in (
            "incorrect-password", "password-too-short", "password-mismatch",
            "invalid-legacy-identity", "legacy-migration-interrupted",
            "identity-save-failed", "opening-timeout", "connecting-failure",
            "connecting-timeout", "syncing-failure", "syncing-timeout",
            "cancelled", "unknown",
        )),
        _fe_privacy_error_mapping,
    ),
    _fe_privacy_error_mapping,
    ("bad-field", "bad-short", "bad-confirm", "bad-cancel", "drop-preserve"),
), _fe_privacy_error_mapping, ("bad-field", "bad-short", "bad-confirm", "bad-cancel", "drop-preserve"), gap=4000)


# Additional cross-product coverage for high-assurance frontend domain invariants

def _fe_action_step_marker_parse(state, fault):
    is_checkbox, marker_done, marker_run, marker_attn, has_label = state
    if not has_label and fault != "allow-empty-label":
        return "null"
    if is_checkbox:
        if marker_done and fault != "bad-done":
            return "done"
        if marker_run and fault != "bad-run":
            return "running"
        if marker_attn and fault != "bad-attn":
            return "attention"
        return "pending"
    if marker_done and fault != "bad-num-done":
        return "done"
    if marker_run and fault != "bad-num-run":
        return "running"
    if marker_attn and fault != "bad-num-attn":
        return "attention"
    return "pending"


matrix(ACTION_CARDS, "m148_fe_action_step_marker", (
    'marker === "x" || marker === "X"',
    '? "done"',
    ': marker === "~"',
    '? "running"',
    ': marker === "!"',
    '? "attention"',
), observable_rows(
    computed_rows(bool_items(5), _fe_action_step_marker_parse),
    _fe_action_step_marker_parse,
    ("allow-empty-label", "bad-done", "bad-run", "bad-attn", "bad-num-done", "bad-num-run", "bad-num-attn"),
), _fe_action_step_marker_parse, ("allow-empty-label", "bad-done", "bad-run", "bad-attn", "bad-num-done", "bad-num-run", "bad-num-attn"))


def _fe_attach_tour_reason(state, fault):
    is_binary, is_added, is_deleted, has_section, multi_hunk = state
    if is_binary and fault != "skip-binary":
        return "binary_warn"
    if is_added and fault != "skip-added":
        return "new_file"
    if is_deleted and fault != "skip-deleted":
        return "deleted_file"
    if has_section and fault != "skip-section":
        return "section"
    if multi_hunk and fault != "skip-multi":
        return "multi_hunk"
    return "single_hunk"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_tour_reason", (
    'if (file.isBinary) return "这种文件没法一行行看，先确认来源对不对。";',
    'if (file.kind === "added_file") return "这是一份全新的文件，先看它多了什么。";',
    'if (file.kind === "deleted_file") return "这份文件要删掉，确认没人再用它。";',
    'if (sections.length > 0) return `主要改在「${sections.join("、")}」附近。`;',
    'if (file.hunks.length > 1) return `改了 ${file.hunks.length} 处地方，挨个看最稳妥。`;',
), observable_rows(
    computed_rows(bool_items(5), _fe_attach_tour_reason),
    _fe_attach_tour_reason,
    ("skip-binary", "skip-added", "skip-deleted", "skip-section", "skip-multi"),
), _fe_attach_tour_reason, ("skip-binary", "skip-added", "skip-deleted", "skip-section", "skip-multi"))


def _fe_attach_checklist_draft(state, fault):
    is_empty, is_too_large, is_unsupported, is_patch, is_image = state
    if is_empty and fault != "skip-empty":
        return "desc_empty"
    if is_too_large and fault != "skip-large":
        return "desc_large"
    if is_unsupported and fault != "skip-unsupported":
        return "desc_unsupported"
    if is_patch and fault != "skip-patch":
        return "desc_patch"
    if is_image and fault != "skip-image":
        return "desc_image"
    return "desc_doc"


matrix(ATTACHMENT_REVIEW, "m148_fe_attach_checklist_draft", (
    'if (classification.status === "empty") {',
    '} else if (classification.status === "too_large") {',
    '} else if (classification.status === "unsupported_type") {',
    '} else if (classification.kind === "code_patch") {',
    '} else if (classification.kind === "image") {',
), observable_rows(
    computed_rows(bool_items(5), _fe_attach_checklist_draft),
    _fe_attach_checklist_draft,
    ("skip-empty", "skip-large", "skip-unsupported", "skip-patch", "skip-image"),
), _fe_attach_checklist_draft, ("skip-empty", "skip-large", "skip-unsupported", "skip-patch", "skip-image"))


def _fe_composer_step_menu(state, fault):
    has_enabled, is_first, is_last, pos_found, is_next = state
    if not has_enabled and fault != "allow-none":
        return -1
    if is_first and fault != "bad-first":
        return "first"
    if is_last and fault != "bad-last":
        return "last"
    if not pos_found and fault != "bad-unfound":
        return "edge_next" if is_next else "edge_prev"
    return "wrap_next" if is_next else "wrap_prev"


matrix(COMPOSER_INTERACTION, "m148_fe_composer_step_menu", (
    "if (enabledIndices.length === 0) return -1;",
    'if (direction === "first") return enabledIndices[0];',
    'if (direction === "last") return enabledIndices[enabledIndices.length - 1];',
    "if (pos === -1) {",
    "const nextPos = wrapMenuIndex(pos + delta, enabledIndices.length);",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_step_menu),
    _fe_composer_step_menu,
    ("allow-none", "bad-first", "bad-last", "bad-unfound"),
), _fe_composer_step_menu, ("allow-none", "bad-first", "bad-last", "bad-unfound"))


def _fe_composer_diff_tone(state, fault):
    has_added, has_removed, has_changed, has_trunc = state
    parts = []
    if has_added and fault != "drop-added":
        parts.append("a")
    if has_removed and fault != "drop-removed":
        parts.append("r")
    if has_changed and fault != "drop-changed":
        parts.append("c")
    if has_trunc and fault != "drop-trunc":
        parts.append("t")
    return "+".join(parts) if parts else "none"


matrix(COMPOSER_INTERACTION, "m148_fe_composer_diff_tone", (
    "if (addedCount > 0) parts.push(`新增 ${addedCount} 行`);",
    "if (removedCount > 0) parts.push(`删除 ${removedCount} 行`);",
    "if (changedCount > 0) parts.push(`修改 ${changedCount} 行`);",
    "if (truncatedRowCount > 0) parts.push(`${truncatedRowCount} 行已折叠`);",
    'plainLabel: parts.length > 0 ? parts.join(" · ") : "没有内容改动",',
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_diff_tone),
    _fe_composer_diff_tone,
    ("drop-added", "drop-removed", "drop-changed", "drop-trunc"),
), _fe_composer_diff_tone, ("drop-added", "drop-removed", "drop-changed", "drop-trunc"))


def _fe_attention_summary_mutate(state, fault):
    room_exists, row_exists, count_pos = state
    if not room_exists and fault != "create-room":
        return "noop"
    if not row_exists and fault != "double-dec":
        return "restore_ok"
    return "remove_dec" if (count_pos and fault != "underflow") else "remove_clamp0"


matrix(ATTENTION_QUEUE, "m148_fe_attention_summary_mutate", (
    "if (!roomSummary) return summary;",
    "if (removed === 0) return summary;",
    "pending_redemption_count: Math.max(0, roomSummary.pending_redemption_count - removed),",
    "if (!roomSummary || roomSummary.pending_redemptions.some((row) => row.id === redemption.id)) {",
    "pending_redemption_count: roomSummary.pending_redemption_count + 1,",
), observable_rows(
    computed_rows(bool_items(3), _fe_attention_summary_mutate),
    _fe_attention_summary_mutate,
    ("create-room", "double-dec", "underflow"),
), _fe_attention_summary_mutate, ("create-room", "double-dec", "underflow"))


def _fe_workstream_rel_time(state, fault):
    has_ts, finite_ts, lt_45s, lt_60m, lt_24h = state
    if (not has_ts or not finite_ts) and fault != "bad-missing":
        return "sync_pending"
    if lt_45s and fault != "bad-just-now":
        return "just_now"
    if lt_60m and fault != "bad-min":
        return "minutes"
    if lt_24h and fault != "bad-hour":
        return "hours"
    return "days_or_date"


matrix(ASSISTANT_WORKSTREAM, "m148_fe_workstream_rel_time", (
    'if (!updatedAt) return "时间待同步";',
    'if (!Number.isFinite(updated) || !Number.isFinite(nowMs)) return "时间待同步";',
    'if (diff < 45_000) return "刚刚";',
    "if (minutes < 60) return `${Math.max(1, minutes)} 分钟前`;",
    "if (hours < 24) return `${hours} 小时前`;",
), observable_rows(
    computed_rows(bool_items(5), _fe_workstream_rel_time),
    _fe_workstream_rel_time,
    ("bad-missing", "bad-just-now", "bad-min", "bad-hour"),
), _fe_workstream_rel_time, ("bad-missing", "bad-just-now", "bad-min", "bad-hour"))


def _fe_privacy_unlock_steps(state, fault):
    active_stage = state[0]
    if active_stage is None:
        return "all_pending" if fault != "bad-null" else "all_done"
    if active_stage == "opening":
        return "s1_cur" if fault != "bad-open" else "s1_done"
    if active_stage == "connecting":
        return "s2_cur" if fault != "bad-conn" else "s1_pending"
    if active_stage == "syncing":
        return "s3_cur" if fault != "bad-sync" else "s4_cur"
    return "s4_cur" if fault != "bad-ready" else "s4_pending"


matrix(HOME_PRIVACY_TRUST, "m148_fe_privacy_unlock_steps", (
    '{ id: "opening", label: "本机解开锁" },',
    '{ id: "connecting", label: "连接私密房" },',
    '{ id: "syncing", label: "同步历史" },',
    '{ id: "ready", label: "可以聊天" },',
    "const status: UnlockTrustStep[\"status\"] = activeIdx === -1",
), observable_rows(
    computed_rows(
        ((str(s), (s,)) for s in (None, "opening", "connecting", "syncing", "ready")),
        _fe_privacy_unlock_steps,
    ),
    _fe_privacy_unlock_steps,
    ("bad-null", "bad-open", "bad-conn", "bad-sync", "bad-ready"),
), _fe_privacy_unlock_steps, ("bad-null", "bad-open", "bad-conn", "bad-sync", "bad-ready"))


def _fe_cmd_palette_ownership(state, fault):
    owned, later_action, has_entry, not_expired, non_empty_ids = state
    if later_action:
        keep = not_expired and non_empty_ids
        if fault == "ignore-expiry" and non_empty_ids and not not_expired:
            keep = True
        return "later_undoable" if keep else "later_done"
    if owned and (has_entry or not_expired) and fault != "skip-undo":
        return "decision_undoable"
    return "decision_done"


matrix(CMD_PALETTE_ACTIONS, "m148_fe_cmd_palette_ownership", (
    "export function undoableCommandPaletteBatchIds(",
    'if (batch.action === "later") {',
    "return batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs && itemIds.size > 0;",
    'return entry?.status === "undo" || (!entry && batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs);',
), observable_rows(
    computed_rows(bool_items(5), _fe_cmd_palette_ownership),
    _fe_cmd_palette_ownership,
    ("ignore-expiry", "skip-undo"),
), _fe_cmd_palette_ownership, ("ignore-expiry", "skip-undo"))


def _fe_hub_fleet_pause_and_group(state, fault):
    is_paused, has_blocked, has_review, has_working = state
    act = "resume" if (is_paused and fault != "flip-pause") else "pause"
    if has_blocked and fault != "skip-blocked":
        top = "blocked"
    elif has_review and fault != "skip-review":
        top = "needs_review"
    elif has_working and fault != "skip-working":
        top = "working"
    else:
        top = "other"
    return f"{act}:{top}"


matrix(ASSISTANTS_HUB, "m148_fe_hub_fleet_pause_and_group", (
    "export function groupAssistantsByState",
    "return ASSISTANT_HUB_STATE_ORDER",
    'if (state === "paused") {',
    'action: "resume",',
    'action: "pause",',
), observable_rows(
    computed_rows(bool_items(4), _fe_hub_fleet_pause_and_group),
    _fe_hub_fleet_pause_and_group,
    ("flip-pause", "skip-blocked", "skip-review", "skip-working"),
), _fe_hub_fleet_pause_and_group, ("flip-pause", "skip-blocked", "skip-review", "skip-working"))


def _fe_composer_recipient_pill(state, fault):
    is_all, is_human, has_label, is_dup_key = state
    if is_dup_key and fault != "keep-dup":
        return "drop"
    if not has_label and fault != "keep-blank":
        return "fallback_or_drop"
    if is_all and fault != "bad-all":
        return "all"
    if is_human and fault != "bad-human":
        return "human"
    return "assistant"


matrix(COMPOSER_CAPSULES, "m148_fe_composer_recipient_pill", (
    "if (!item.key || !label || seen.has(item.key)) continue;",
    'const isAllShortcut = recipient.key === "all" || label === "全体";',
    'const kindLabel = isAllShortcut ? "全体" : recipient.kind === "human" ? "成员" : "助手";',
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_recipient_pill),
    _fe_composer_recipient_pill,
    ("keep-dup", "keep-blank", "bad-all", "bad-human"),
), _fe_composer_recipient_pill, ("keep-dup", "keep-blank", "bad-all", "bad-human"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
