"""Bounded Wave 199C + Wave 200C frontend composer, diff review, home triage & unlock contracts (model146).

Anchors only the 14 already-merged frontend/src/** files from:
- Wave 199C (b22791b): AppShell.css, CodeChangeReview.css, CodeChangeReview.tsx, Composer.css,
  ComposerAttachmentDock.css, FollowUpBar.css, composerInteraction.ts
- Wave 200C (552939f): homePrivacyTrust.ts, HomePage.css, SettingsPage.css, XmtpUnlock.css,
  HelperPage.css, SharedRoomPage.css, PracticeRoom.css

Zero overlap with open PRs or sibling waves. All family IDs use ``m146_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave209a-frontend199c-200c-composer-home-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

# Wave 199C (7 files)
APP_SHELL_CSS = "frontend/src/components/layout/AppShell.css"
DIFF_CSS = "frontend/src/components/room/CodeChangeReview.css"
DIFF_TSX = "frontend/src/components/room/CodeChangeReview.tsx"
COMPOSER_CSS = "frontend/src/components/room/Composer.css"
DOCK_CSS = "frontend/src/components/room/ComposerAttachmentDock.css"
FOLLOWUP_CSS = "frontend/src/components/room/FollowUpBar.css"
COMPOSER_DOMAIN = "frontend/src/lib/domain/composerInteraction.ts"

# Wave 200C (7 files)
HOME_PRIVACY_DOMAIN = "frontend/src/lib/domain/homePrivacyTrust.ts"
HOME_CSS = "frontend/src/pages/HomePage.css"
SETTINGS_CSS = "frontend/src/pages/SettingsPage.css"
UNLOCK_CSS = "frontend/src/components/XmtpUnlock.css"
HELPER_CSS = "frontend/src/pages/HelperPage.css"
SHARED_ROOM_CSS = "frontend/src/pages/SharedRoomPage.css"
PRACTICE_CSS = "frontend/src/components/PracticeRoom.css"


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
# Wave 199C (7 files)
# ==============================================================================

# 1. AppShell.css
def _fe_appshell_nav_and_pills(state, fault):
    is_current, is_attn, is_review, is_working, topbar_min_w = state
    if not topbar_min_w and fault != "drop-topbar-min-w":
        return "topbar_overflow"
    if is_current and fault != "drop-current-bar":
        return "active_accent_bar"
    if is_attn:
        return "pill_attn"
    if is_review:
        return "pill_jade"
    if is_working and fault != "merge-working-jade":
        return "pill_quiet_working"
    return "pill_idle"


matrix(APP_SHELL_CSS, "m146_fe_appshell_nav_pills", (
    ".app-rail nav a[aria-current=\"page\"]::before {",
    "background: var(--accent);",
    ".app-rail__status-pill[data-tone=\"review\"] { background: var(--jade-bg); color: var(--jade);",
    ".app-rail__status-pill[data-tone=\"working\"] { background: transparent; color: var(--text-2);",
    "min-width: 0;",
    "overflow: hidden;",
), observable_rows(
    computed_rows(bool_items(5), _fe_appshell_nav_and_pills),
    _fe_appshell_nav_and_pills,
    ("drop-topbar-min-w", "drop-current-bar", "merge-working-jade"),
), _fe_appshell_nav_and_pills, ("drop-topbar-min-w", "drop-current-bar", "merge-working-jade"), gap=8000)


# 2. CodeChangeReview.css
def _fe_diff_css_containment(state, fault):
    overflow_x_auto, min_w_560, tabular_nums, white_space_pre, added_bar, removed_bar = state
    if not overflow_x_auto and fault != "drop-scroll":
        return "clip_risk"
    if not min_w_560 and fault != "drop-min-width":
        return "crushed_cols"
    if not tabular_nums and fault != "drop-tabular":
        return "jitter_nums"
    if not white_space_pre and fault != "wrap-lines":
        return "wrapped_diff"
    if added_bar and removed_bar:
        return "full_bars"
    if added_bar or removed_bar:
        return "partial_bars"
    return "no_bars"


matrix(DIFF_CSS, "m146_fe_diff_css_containment", (
    ".code-change-review__scroll {",
    "overflow-x: auto;",
    "overscroll-behavior-x: contain;",
    "min-width: 560px;",
    "font-variant-numeric: tabular-nums;",
    "white-space: pre;",
    "box-shadow: inset 2px 0 0 var(--jade-border);",
    "box-shadow: inset 2px 0 0 var(--danger-border);",
), observable_rows(
    computed_rows(bool_items(6), _fe_diff_css_containment),
    _fe_diff_css_containment,
    ("drop-scroll", "drop-min-width", "drop-tabular", "wrap-lines"),
), _fe_diff_css_containment, ("drop-scroll", "drop-min-width", "drop-tabular", "wrap-lines"))


# 3. CodeChangeReview.tsx
def _fe_diff_copy_patch_button(state, fault):
    has_patch_text, busy, clipboard_ok, write_succeeds, mounted = state
    if (busy or not has_patch_text) and fault != "skip-guard":
        return "noop"
    if not clipboard_ok and fault != "skip-clip-check":
        return "failure_unavailable"
    if not mounted and fault != "set-after-unmount":
        return "unmounted_noop"
    return "copied_ok" if write_succeeds else "failure_catch"


matrix(DIFF_TSX, "m146_fe_diff_copy_patch_button", (
    "const canCopy = patchText.trim().length > 0;",
    "function CopyPatchButton({ patchText, disabled, onFeedback }: {",
    "if (disabled || !patchText.trim()) return;",
    "if (!navigator.clipboard?.writeText) {",
    "await navigator.clipboard.writeText(patchText);",
    "if (!mountedRef.current) return;",
    "setCopied(true);",
), observable_rows(
    computed_rows(bool_items(5), _fe_diff_copy_patch_button),
    _fe_diff_copy_patch_button,
    ("skip-guard", "skip-clip-check", "set-after-unmount"),
), _fe_diff_copy_patch_button, ("skip-guard", "skip-clip-check", "set-after-unmount"), gap=8000)


# 4. Composer.css
def _fe_composer_css_states(state, fault):
    selected_opt, opt_disabled, send_ready, send_disabled, reduced_motion = state
    if reduced_motion and fault != "keep-motion":
        return "no_transition"
    if selected_opt and not opt_disabled and fault != "drop-opt-bar":
        return "option_accent_bar"
    if send_ready and not send_disabled:
        return "send_active"
    if send_disabled:
        return "send_empty"
    return "default"


matrix(COMPOSER_CSS, "m146_fe_composer_css_states", (
    ".composer-menu__options [role=\"option\"][aria-selected=\"true\"]:not(:disabled)::before {",
    "background: var(--accent);",
    ".wb-chat .wb-composer,",
    ".wb-composer .wb-composer-capsule,",
    ".wb-composer .wb-send {",
    "transition: none;",
    ".wb-composer .wb-send--ready:hover:not(:disabled) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_css_states),
    _fe_composer_css_states,
    ("keep-motion", "drop-opt-bar"),
), _fe_composer_css_states, ("keep-motion", "drop-opt-bar"), gap=8000)


# 5. ComposerAttachmentDock.css
def _fe_dock_css_card_error(state, fault):
    has_border, has_radius, has_lift, is_error = state
    if is_error and fault != "drop-error-tone":
        return "error_surface"
    if (not has_border or not has_radius or not has_lift) and fault != "drop-card-chrome":
        return "flat_card"
    return "raised_card"


matrix(DOCK_CSS, "m146_fe_dock_css_card_error", (
    "border: 1px solid var(--border-2);",
    "border-radius: var(--r-xl);",
    "box-shadow: var(--sh-lift);",
    ".composer-attachment-dock__card--error {",
    "border-color: var(--danger-border);",
    "background: var(--danger-bg);",
), observable_rows(
    computed_rows(bool_items(4), _fe_dock_css_card_error),
    _fe_dock_css_card_error,
    ("drop-error-tone", "drop-card-chrome"),
), _fe_dock_css_card_error, ("drop-error-tone", "drop-card-chrome"))


# 6. FollowUpBar.css
def _fe_followup_css_responsive(state, fault):
    is_mobile, chip_44, dismiss_44, label_nowrap, reduced_motion = state
    if reduced_motion and fault != "keep-motion":
        return "no_transition"
    if is_mobile and (not chip_44 or not dismiss_44) and fault != "drop-mobile-44":
        return "small_touch_target"
    if not label_nowrap and fault != "wrap-label":
        return "wrapped_label"
    return "mobile_ok" if is_mobile else "desktop_ok"


matrix(FOLLOWUP_CSS, "m146_fe_followup_css_responsive", (
    ".wb-followup__label {",
    "white-space: nowrap;",
    "@media (max-width: 767px) {",
    ".wb-followup .wb-followup__chip,",
    ".wb-followup .wb-followup__dismiss {",
    "min-height: 44px;",
    "@media (prefers-reduced-motion: reduce) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_followup_css_responsive),
    _fe_followup_css_responsive,
    ("keep-motion", "drop-mobile-44", "wrap-label"),
), _fe_followup_css_responsive, ("keep-motion", "drop-mobile-44", "wrap-label"))


# 7. composerInteraction.ts — submit guard
def _fe_composer_submit_guard(state, fault):
    default_prevented, composing, keycode_229, is_enter, shift_key = state
    if default_prevented and fault != "skip-prevented":
        return "prevented"
    if (composing or keycode_229) and fault != "skip-ime":
        return "composing"
    if not is_enter and fault != "skip-enter":
        return "not-enter"
    if shift_key and fault != "skip-shift":
        return "newline"
    return "allow"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_submit_guard", (
    "export function evaluateComposerSubmitKey(event: ComposerKeyEventLike): ComposerSubmitGuardReason {",
    "if (event.defaultPrevented) return \"prevented\";",
    "if (event.composing || event.isComposing || event.keyCode === 229) return \"composing\";",
    "if (event.key !== \"Enter\") return \"not-enter\";",
    "if (event.shiftKey) return \"newline\";",
    "return \"allow\";",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_submit_guard),
    _fe_composer_submit_guard,
    ("skip-prevented", "skip-ime", "skip-enter", "skip-shift"),
), _fe_composer_submit_guard, ("skip-prevented", "skip-ime", "skip-enter", "skip-shift"))


# 7b. composerInteraction.ts — escape layering
def _fe_composer_escape_action(state, fault):
    preview_open, command_open, mention_open, has_reply = state
    if preview_open and fault != "skip-preview":
        return "close-preview"
    if command_open and fault != "skip-command":
        return "close-command-menu"
    if mention_open and fault != "skip-mention":
        return "close-mention-menu"
    if has_reply and fault != "skip-reply":
        return "cancel-reply"
    return "none"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_escape_action", (
    "export function resolveComposerEscapeAction(state: ComposerEscapeState): ComposerEscapeResolution {",
    "if (state.attachmentPreviewOpen) {",
    "return { action: \"close-preview\", clearsDraft: false, consumesEvent: true };",
    "if (state.commandMenuOpen) {",
    "if (state.mentionMenuOpen) {",
    "if (state.hasReplyTarget) {",
    "return { action: \"none\", clearsDraft: false, consumesEvent: false };",
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_escape_action),
    _fe_composer_escape_action,
    ("skip-preview", "skip-command", "skip-mention", "skip-reply"),
), _fe_composer_escape_action, ("skip-preview", "skip-command", "skip-mention", "skip-reply"))


# 7c. composerInteraction.ts — attachment enqueue
def _fe_composer_enqueue_attachment(state, fault):
    info_valid, single_ok, not_duplicate, count_ok, total_ok = state
    if not info_valid and fault != "skip-invalid":
        return "invalid"
    if not single_ok and fault != "skip-single":
        return "file-too-large"
    if not not_duplicate and fault != "skip-dup":
        return "duplicate"
    if not count_ok and fault != "skip-count":
        return "too-many"
    if not total_ok and fault != "skip-total":
        return "total-too-large"
    return "added"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_enqueue_attachment", (
    "export function enqueuePendingAttachment(",
    "if (!trimmedId || !trimmedName || candidateBytes === null) {",
    "if (candidateBytes > maxSingleBytes) {",
    "if (current.some((item) => item.id.trim() === trimmedId || attachmentIdentityKey(item) === candidateKey)) {",
    "if (current.length >= maxCount) {",
    "if (currentTotal + candidateBytes > maxTotalBytes) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_enqueue_attachment),
    _fe_composer_enqueue_attachment,
    ("skip-invalid", "skip-single", "skip-dup", "skip-count", "skip-total"),
), _fe_composer_enqueue_attachment, ("skip-invalid", "skip-single", "skip-dup", "skip-count", "skip-total"))


# 7d. composerInteraction.ts — rail badge priority & primary tone
def _fe_composer_rail_priority(state, fault):
    is_decide, is_review, is_working, is_pinned, has_unread = state
    if is_decide and fault != "skip-decide":
        return "0_attention"
    if is_review and fault != "skip-review":
        return "1_review"
    if is_working and fault != "skip-working":
        return "2_working"
    if is_pinned and fault != "skip-pinned":
        return "3_pinned"
    if has_unread and fault != "skip-unread":
        return "4_unread"
    return "5_idle"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_rail_priority", (
    "export function railBadgePriority(entry: Pick<RailRoomBadgeEntry, \"status\" | \"pinned\" | \"unread\">): number {",
    "if (entry.status === \"decide\") return 0;",
    "if (entry.status === \"review\") return 1;",
    "if (entry.status === \"working\") return 2;",
    "if (entry.pinned) return 3;",
    "if (entry.unread > 0) return 4;",
    "return 5;",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_rail_priority),
    _fe_composer_rail_priority,
    ("skip-decide", "skip-review", "skip-working", "skip-pinned", "skip-unread"),
), _fe_composer_rail_priority, ("skip-decide", "skip-review", "skip-working", "skip-pinned", "skip-unread"))


# 7e. composerInteraction.ts — diff summary & safe truncation
def _fe_composer_diff_summary_and_trunc(state, fault):
    has_added, has_removed, has_changed, has_truncated, within_limit, finite_limit = state
    if not finite_limit and fault != "nan-limit":
        return "fallback_limit"
    parts = int(has_added) + int(has_removed) + int(has_changed) + int(has_truncated)
    label = "detailed" if parts > 0 else "unchanged"
    trunc = "full" if (within_limit or fault == "always-trunc") else "ellipsis"
    return f"{label}:{trunc}"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_diff_summary_trunc", (
    "export function summarizeDiffRows(",
    "plainLabel: parts.length > 0 ? parts.join(\" · \") : \"没有内容改动\",",
    "export function truncateDiffLineSafe(text: string, maxChars = DIFF_LINE_PREVIEW_MAX_CHARS): {",
    "const codePoints = Array.from(text);",
    "if (codePoints.length <= limit) return { text, truncated: false };",
), observable_rows(
    computed_rows(bool_items(6), _fe_composer_diff_summary_and_trunc),
    _fe_composer_diff_summary_and_trunc,
    ("nan-limit", "always-trunc"),
), _fe_composer_diff_summary_and_trunc, ("nan-limit", "always-trunc"))


# ==============================================================================
# Wave 200C (7 files)
# ==============================================================================

# 8a. homePrivacyTrust.ts — jargon guard & sanitize
def _fe_trust_sanitize_copy(state, fault):
    is_str, non_empty_after_clean, has_jargon = state
    if not is_str and fault != "skip-type":
        return "fallback"
    if not non_empty_after_clean and fault != "skip-empty":
        return "fallback"
    if has_jargon and fault != "leak-jargon":
        return "fallback"
    return "cleaned"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_sanitize_copy", (
    "export function hasEngineeringJargon(text: string): boolean {",
    "return ENGINEERING_JARGON_RE.test(text);",
    "export function sanitizePlainTrustCopy(raw: unknown, fallback: string): string {",
    "if (typeof raw !== \"string\") return fallback;",
    "if (!cleaned || hasEngineeringJargon(cleaned)) return fallback;",
), observable_rows(
    computed_rows(bool_items(3), _fe_trust_sanitize_copy),
    _fe_trust_sanitize_copy,
    ("skip-type", "skip-empty", "leak-jargon"),
), _fe_trust_sanitize_copy, ("skip-type", "skip-empty", "leak-jargon"))


# 8b. homePrivacyTrust.ts — home triage summary counts
def _fe_trust_home_triage_headline(state, fault):
    has_archived, has_decide, has_working, has_review, has_idle = state
    total_active = has_decide or has_working or has_review or has_idle
    if not total_active:
        return "all_archived" if (has_archived and fault != "skip-archived") else "no_rooms"
    if has_decide and fault != "skip-decide":
        return "decide_headline"
    if has_working and fault != "skip-working":
        return "working_headline"
    if has_review and fault != "skip-review":
        return "review_headline"
    return "quiet_headline"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_home_triage_headline", (
    "export function summarizeHomeTriageCounts(",
    "if (totalActive === 0) {",
    "} else if (decide > 0) {",
    "} else if (working > 0) {",
    "} else if (review > 0) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_trust_home_triage_headline),
    _fe_trust_home_triage_headline,
    ("skip-archived", "skip-decide", "skip-working", "skip-review"),
), _fe_trust_home_triage_headline, ("skip-archived", "skip-decide", "skip-working", "skip-review"))


# 8c. homePrivacyTrust.ts — room card encryption trust summary
def _fe_trust_room_card_encryption(state, fault):
    is_encrypted, is_group_ready, is_decide, is_working, is_review, has_seats = state
    enc = "encrypted" if (is_encrypted and is_group_ready) else ("pending" if is_encrypted else "plain")
    if is_encrypted and not is_group_ready and fault == "premature-encrypted":
        enc = "encrypted"
    if is_decide:
        tone = "attn"
    elif is_working or is_review:
        tone = "jade"
    else:
        tone = "neutral_badge" if (has_seats and fault != "hide-idle-seats") else "neutral_quiet"
    return f"{tone}:{enc}"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_room_card_encryption", (
    "export function summarizeRoomCardTrust(input: {",
    "showBadge = safeSeats > 0;",
    "const encryptionState: RoomCardTrustSummary[\"encryptionState\"] = input.isEncrypted",
    "? (input.isGroupReady ? \"encrypted\" : \"pending\")",
    ": \"plain\";",
), observable_rows(
    computed_rows(bool_items(6), _fe_trust_room_card_encryption),
    _fe_trust_room_card_encryption,
    ("premature-encrypted", "hide-idle-seats"),
), _fe_trust_room_card_encryption, ("premature-encrypted", "hide-idle-seats"))


# 8d. homePrivacyTrust.ts — unlock passphrase strength
def _fe_trust_unlock_strength(state, fault):
    non_empty, meets_min, len_14, len_18, variety_3 = state
    if not non_empty and fault != "skip-empty":
        return "0_empty"
    if not meets_min and fault != "skip-min":
        return "1_weak"
    if (len_18 or (len_14 and variety_3)) and fault != "skip-strong":
        return "4_strong"
    if (len_14 or variety_3) and fault != "skip-good":
        return "3_good"
    return "2_fair"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_unlock_strength", (
    "export function assessUnlockPassphraseStrength(",
    "if (value.length === 0) {",
    "if (value.length < safeMin) {",
    "if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {",
    "if (value.length >= 14 || variety >= 3) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_trust_unlock_strength),
    _fe_trust_unlock_strength,
    ("skip-empty", "skip-min", "skip-strong", "skip-good"),
), _fe_trust_unlock_strength, ("skip-empty", "skip-min", "skip-strong", "skip-good"))


# 8e. homePrivacyTrust.ts — shared read-only boundary
def _fe_trust_shared_readonly_boundary(state, fault):
    is_str, non_empty, ge_min_len, le_max_len, safe_chars = state
    if not is_str and fault != "skip-type":
        return "invalid_empty"
    if not non_empty and fault != "skip-empty":
        return "invalid_empty"
    if not ge_min_len and fault != "skip-min":
        return "invalid_short"
    if not le_max_len and fault != "skip-max":
        return "invalid_long"
    if not safe_chars and fault != "skip-chars":
        return "invalid_chars"
    return "valid_readonly"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_shared_readonly_boundary", (
    "export function validateSharedReadOnlyBoundary(rawToken: unknown): SharedReadOnlyBoundaryResult {",
    "if (typeof rawToken !== \"string\") {",
    "if (!token) {",
    "if (token.length < MIN_SHARED_TOKEN_CHARS) {",
    "if (token.length > MAX_SHARED_TOKEN_CHARS) {",
    "if (!SHARED_TOKEN_SAFE_RE.test(token)) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_trust_shared_readonly_boundary),
    _fe_trust_shared_readonly_boundary,
    ("skip-type", "skip-empty", "skip-min", "skip-max", "skip-chars"),
), _fe_trust_shared_readonly_boundary, ("skip-type", "skip-empty", "skip-min", "skip-max", "skip-chars"))


# 8f. homePrivacyTrust.ts — helper connection state triage
def _fe_trust_helper_connection(state, fault):
    mobile, running, paired = state
    if mobile and fault != "skip-mobile":
        return "mobile_handoff_step1"
    if running and paired and fault != "skip-connected":
        return "connected_step3"
    if running and fault != "skip-pair":
        return "ready_to_pair_step2"
    return "waiting_install_step1"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_helper_connection", (
    "export function triageHelperConnectionState(input: {",
    "if (input.mobile) {",
    "if (input.running && input.paired) {",
    "if (input.running) {",
    "phase: \"waiting-install\",",
), observable_rows(
    computed_rows(bool_items(3), _fe_trust_helper_connection),
    _fe_trust_helper_connection,
    ("skip-mobile", "skip-connected", "skip-pair"),
), _fe_trust_helper_connection, ("skip-mobile", "skip-connected", "skip-pair"))


# 8g. homePrivacyTrust.ts — unlock error plain mapping & data preservation
def _fe_trust_unlock_error_preserves(state, fault):
    is_pwd, is_mismatch, is_cancelled, is_timeout = state
    if is_pwd:
        return "field_password_danger" if fault != "wipe-data" else "wiped"
    if is_mismatch:
        return "field_confirm_attn"
    if is_cancelled and fault != "mask-cancel":
        return "general_neutral"
    if is_timeout:
        return "general_retry_attn"
    return "general_unknown_attn"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_unlock_error_copy", (
    "export function mapUnlockErrorToPlainCopy(code: UnlockErrorCode | string): UnlockPlainErrorCopy {",
    "case \"incorrect-password\":",
    "case \"password-mismatch\":",
    "case \"cancelled\":",
    "preservesLocalData: true,",
), observable_rows(
    computed_rows(bool_items(4), _fe_trust_unlock_error_preserves),
    _fe_trust_unlock_error_preserves,
    ("wipe-data", "mask-cancel"),
), _fe_trust_unlock_error_preserves, ("wipe-data", "mask-cancel"))


# 8h. homePrivacyTrust.ts — shared preview message sanitization
def _fe_trust_shared_preview_msg(state, fault):
    is_agent, clean_name, clean_id, non_empty_content = state
    if clean_name:
        sender = "name"
    elif clean_id and fault != "skip-id-fallback":
        sender = "id"
    else:
        sender = "agent_fallback" if is_agent else "member_fallback"
    empty_flag = "text" if (non_empty_content or fault == "ignore-empty") else "empty"
    return f"{sender}:{empty_flag}"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_shared_preview_msg", (
    "export function classifySharedPreviewMessage(",
    "const senderLabel = sanitizePlainTrustCopy(input.senderName, \"\")",
    "|| sanitizePlainTrustCopy(input.senderId, \"\")",
    "|| fallbackName;",
    "isEmptyContent: content.length === 0,",
), observable_rows(
    computed_rows(bool_items(4), _fe_trust_shared_preview_msg),
    _fe_trust_shared_preview_msg,
    ("skip-id-fallback", "ignore-empty"),
), _fe_trust_shared_preview_msg, ("skip-id-fallback", "ignore-empty"))


# 9. HomePage.css
def _fe_home_css_cards_and_focus(state, fault):
    ask_focus, row_focus, is_decide, is_review_working, is_mobile, reduced_motion = state
    if reduced_motion and fault != "keep-motion":
        return "no_transition"
    if (ask_focus or row_focus) and fault != "drop-focus-ring":
        return "focus_ring"
    if is_decide and fault != "drop-decide-hover":
        return "decide_hover"
    if is_review_working:
        return "jade_hover"
    return "mobile_stacked" if is_mobile else "desktop_grid"


matrix(HOME_CSS, "m146_fe_home_css_cards_focus", (
    ".wb-home-ask:focus-visible { outline: none; box-shadow: var(--focus-ring); }",
    ".wb-rooms-page .wb-room-card--decide:hover {",
    "border-color: var(--attn-dot);",
    ".wb-rooms-page .wb-room-card--review:hover,",
    ".wb-room-card__row:focus-visible { outline: none; box-shadow: var(--focus-ring); }",
    ".wb-room-card__actions {",
    ".wb-room-card__archive,",
), observable_rows(
    computed_rows(bool_items(6), _fe_home_css_cards_and_focus),
    _fe_home_css_cards_and_focus,
    ("keep-motion", "drop-focus-ring", "drop-decide-hover"),
), _fe_home_css_cards_and_focus, ("keep-motion", "drop-focus-ring", "drop-decide-hover"), gap=6500)


# 10. SettingsPage.css
def _fe_settings_css_posture(state, fault):
    is_mobile, has_surface, has_radius, tabular_nums = state
    if not tabular_nums and fault != "drop-tabular":
        return "jitter_nums"
    if (not has_surface or not has_radius) and fault != "drop-card":
        return "plain_metrics"
    return "two_col" if is_mobile else "three_col"


matrix(SETTINGS_CSS, "m146_fe_settings_css_posture", (
    ".settings-posture__metrics {",
    "grid-template-columns: repeat(3, minmax(0, 1fr));",
    "border-radius: var(--r-lg);",
    "background: var(--bg-subtle);",
    "font-variant-numeric: tabular-nums;",
    "grid-template-columns: repeat(2, minmax(0, 1fr));",
), observable_rows(
    computed_rows(bool_items(4), _fe_settings_css_posture),
    _fe_settings_css_posture,
    ("drop-tabular", "drop-card"),
), _fe_settings_css_posture, ("drop-tabular", "drop-card"), gap=13000)


# 11. XmtpUnlock.css
def _fe_unlock_css_focus_and_jade(state, fault):
    jade_pill, pill_radius, focus_ring, is_disabled, reduced_motion = state
    if reduced_motion and fault != "keep-motion":
        return "no_transition"
    if focus_ring and fault != "drop-focus-ring":
        return "focus_ring"
    if is_disabled:
        return "wait_cursor"
    if jade_pill and pill_radius:
        return "jade_pill"
    return "plain"


matrix(UNLOCK_CSS, "m146_fe_unlock_css_focus_jade", (
    "background: var(--jade-bg);",
    "border: 1px solid var(--jade-border);",
    "color: var(--jade);",
    ".unlock-card .unlock-submit,",
    "border-radius: var(--r-full);",
    ".unlock-card .unlock-submit:focus-visible { outline: none; box-shadow: var(--focus-ring); }",
    ".unlock-card .unlock-submit:disabled { opacity: 0.7; cursor: wait; }",
), observable_rows(
    computed_rows(bool_items(5), _fe_unlock_css_focus_and_jade),
    _fe_unlock_css_focus_and_jade,
    ("keep-motion", "drop-focus-ring"),
), _fe_unlock_css_focus_and_jade, ("keep-motion", "drop-focus-ring"))


# 12. HelperPage.css
def _fe_helper_css_steps_focus(state, fault):
    is_current, is_done, has_focus_visible = state
    if has_focus_visible and fault != "drop-focus-ring":
        return "focus_ring"
    if is_current and fault != "drop-lift":
        return "current_lifted"
    if is_done:
        return "done_surface"
    return "pending"


matrix(HELPER_CSS, "m146_fe_helper_css_steps_focus", (
    ".helper-page__steps li.is-current {",
    "box-shadow: var(--sh-lift);",
    ".helper-page__steps li.is-done {",
    "border-color: var(--jade-border);",
    "background: var(--bg-surface);",
    ".helper-page__download-first .ui-button:focus-visible,",
    "box-shadow: var(--focus-ring);",
), observable_rows(
    computed_rows(bool_items(3), _fe_helper_css_steps_focus),
    _fe_helper_css_steps_focus,
    ("drop-focus-ring", "drop-lift"),
), _fe_helper_css_steps_focus, ("drop-focus-ring", "drop-lift"))


# 13. SharedRoomPage.css
def _fe_shared_css_mobile_targets(state, fault):
    is_mobile, min_h_44, nowrap, gap_10 = state
    if is_mobile and (not min_h_44 or not nowrap) and fault != "drop-mobile-target":
        return "mobile_target_risk"
    if not gap_10 and fault != "drop-gap":
        return "old_gap"
    return "mobile_ok" if is_mobile else "desktop_ok"


matrix(SHARED_ROOM_CSS, "m146_fe_shared_css_mobile_targets", (
    "gap: 10px;",
    ".shared-page .topbar__brand,",
    ".shared-page .topbar a[href] {",
    "min-height: 44px;",
    "display: inline-flex;",
    "white-space: nowrap;",
), observable_rows(
    computed_rows(bool_items(4), _fe_shared_css_mobile_targets),
    _fe_shared_css_mobile_targets,
    ("drop-mobile-target", "drop-gap"),
), _fe_shared_css_mobile_targets, ("drop-mobile-target", "drop-gap"))


# 14. PracticeRoom.css
def _fe_practice_css_recommended(state, fault):
    has_shadow, is_recommended, has_jade_bg = state
    if not has_shadow and fault != "drop-shadow":
        return "flat"
    if is_recommended and not has_jade_bg and fault != "drop-jade-bg":
        return "border_only"
    return "recommended" if is_recommended else "normal"


matrix(PRACTICE_CSS, "m146_fe_practice_css_recommended", (
    "box-shadow: var(--sh-card);",
    ".wb-practice__chip[data-recommended=\"true\"] {",
    "border-color: var(--jade-border);",
    "background: var(--jade-bg);",
), observable_rows(
    computed_rows(bool_items(3), _fe_practice_css_recommended),
    _fe_practice_css_recommended,
    ("drop-shadow", "drop-jade-bg"),
), _fe_practice_css_recommended, ("drop-shadow", "drop-jade-bg"), gap=5000)


# ==============================================================================
# Additional deep domain matrices to comfortably exceed 640 unique cases
# ==============================================================================

def _fe_composer_step_menu_index(state, fault):
    has_enabled, dir_first, dir_last, dir_next, in_bounds = state
    if not has_enabled and fault != "skip-empty":
        return "minus_one"
    if dir_first:
        return "first_enabled"
    if dir_last:
        return "last_enabled"
    if not in_bounds and fault != "skip-oob":
        return "first_or_last"
    return "step_next" if dir_next else "step_prev"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_step_menu_index", (
    "export function stepMenuIndex(",
    "if (enabledIndices.length === 0) return -1;",
    "if (direction === \"first\") return enabledIndices[0];",
    "if (direction === \"last\") return enabledIndices[enabledIndices.length - 1];",
    "const nextPos = wrapMenuIndex(pos + delta, enabledIndices.length);",
), observable_rows(
    computed_rows(bool_items(5), _fe_composer_step_menu_index),
    _fe_composer_step_menu_index,
    ("skip-empty", "skip-oob"),
), _fe_composer_step_menu_index, ("skip-empty", "skip-oob"))


def _fe_composer_rail_primary_tone(state, fault):
    decide_gt_0, review_gt_0, working_gt_0, unread_gt_0 = state
    if decide_gt_0 and fault != "skip-decide":
        return "attention"
    if review_gt_0 and fault != "skip-review":
        return "review"
    if working_gt_0 and fault != "skip-working":
        return "working"
    return "idle_with_unread" if (unread_gt_0 and fault != "drop-unread") else "idle"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_rail_primary_tone", (
    "export function summarizeRailBadgeCounts(entries: readonly RailRoomBadgeEntry[]): RailBadgeCounts {",
    "const primaryTone = decideCount > 0",
    "? \"attention\"",
    ": reviewCount > 0",
    "? \"review\"",
    ": workingCount > 0",
    "? \"working\"",
    ": \"idle\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_rail_primary_tone),
    _fe_composer_rail_primary_tone,
    ("skip-decide", "skip-review", "skip-working", "drop-unread"),
), _fe_composer_rail_primary_tone, ("skip-decide", "skip-review", "skip-working", "drop-unread"))


def _fe_trust_unlock_steps_progress(state, fault):
    has_stage, is_opening, is_connecting, is_syncing, is_ready = state
    if not has_stage and fault != "skip-null-stage":
        return "all_pending"
    if is_opening:
        return "step1_current"
    if is_connecting:
        return "step2_current"
    if is_syncing:
        return "step3_current"
    if is_ready and fault != "skip-ready":
        return "step4_current"
    return "pending_fallback"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_unlock_steps_progress", (
    "export function evaluateUnlockTrustSteps(activeStage: UnlockProgressStage | null): readonly UnlockTrustStep[] {",
    "{ id: \"opening\", label: \"本机解开锁\" },",
    "{ id: \"connecting\", label: \"连接私密房\" },",
    "{ id: \"syncing\", label: \"同步历史\" },",
    "{ id: \"ready\", label: \"可以聊天\" },",
), observable_rows(
    computed_rows(bool_items(5), _fe_trust_unlock_steps_progress),
    _fe_trust_unlock_steps_progress,
    ("skip-null-stage", "skip-ready"),
), _fe_trust_unlock_steps_progress, ("skip-null-stage", "skip-ready"))


def _fe_trust_triage_priority_and_sort(state, fault):
    rank_diff, time_diff, id_diff, archived_flag = state
    if archived_flag and fault != "include-archived":
        return "archived_bucket"
    if rank_diff:
        return "sort_by_rank"
    if time_diff:
        return "sort_by_time_desc"
    if id_diff:
        return "sort_by_id_asc"
    return "stable_original_index"


matrix(HOME_PRIVACY_DOMAIN, "m146_fe_trust_triage_priority_sort", (
    "export function triagePriorityRank(status: HomeTriageStatus): number {",
    "export function sortHomeTriageRooms<T extends Pick<HomeTriageRoomCandidate, \"id\" | \"status\" | \"updatedAtMs\">>(",
    "const rankDiff = triagePriorityRank(left.room.status) - triagePriorityRank(right.room.status);",
    "const timeDiff = safeTimestamp(right.room.updatedAtMs) - safeTimestamp(left.room.updatedAtMs);",
    "const idDiff = left.room.id.localeCompare(right.room.id);",
    "return left.originalIndex - right.originalIndex;",
), observable_rows(
    computed_rows(bool_items(4), _fe_trust_triage_priority_and_sort),
    _fe_trust_triage_priority_and_sort,
    ("include-archived",),
), _fe_trust_triage_priority_and_sort, ("include-archived",))


def _fe_composer_filter_menu_options(state, fault):
    query_non_empty, matches_label, matches_hint, matches_alias = state
    if not query_non_empty and fault != "always-filter":
        return "all_items"
    if matches_label or matches_hint or matches_alias:
        return "matched"
    return "empty"


matrix(COMPOSER_DOMAIN, "m146_fe_composer_filter_menu_options", (
    "export function filterComposerMenuOptions<T extends MenuFilterOption>(",
    "if (!query) return [...items];",
    "const haystack = [item.label, item.hint ?? \"\", ...(item.aliases ?? [])]",
    "return haystack.includes(query);",
), observable_rows(
    computed_rows(bool_items(4), _fe_composer_filter_menu_options),
    _fe_composer_filter_menu_options,
    ("always-filter",),
), _fe_composer_filter_menu_options, ("always-filter",))


def _fe_diff_tsx_feedback_and_actions(state, fault):
    has_add, has_req, can_copy, is_busy, is_truncated = state
    footer = (has_add or has_req or can_copy)
    if not footer and fault != "always-footer":
        return "no_footer"
    state_str = "busy" if is_busy else "ready"
    notice = "trunc" if is_truncated else "full"
    return f"{state_str}:{notice}"


matrix(DIFF_TSX, "m146_fe_diff_tsx_feedback_actions", (
    "const busy = feedback.kind === \"busy\";",
    "const showTruncationNotice = truncated || summary.truncated;",
    "{(onAddToChecklist || onRequestChanges || canCopy) && (",
    "{canCopy && <CopyPatchButton patchText={patchText} disabled={busy} onFeedback={setFeedback} />}",
), observable_rows(
    computed_rows(bool_items(5), _fe_diff_tsx_feedback_and_actions),
    _fe_diff_tsx_feedback_and_actions,
    ("always-footer",),
), _fe_diff_tsx_feedback_and_actions, ("always-footer",), gap=6500)


def _fe_composer_css_send_and_capsule(state, fault):
    capsule_hover, capsule_active, send_empty, send_ready, send_active, focus_within = state
    if send_empty and fault != "drop-empty-muted":
        return "send_muted"
    if send_ready and send_active:
        return "send_pressed"
    if send_ready:
        return "send_accent"
    if capsule_hover or capsule_active:
        return "capsule_feedback"
    if focus_within:
        return "focused_shell"
    return "idle_shell"


matrix(COMPOSER_CSS, "m146_fe_composer_css_send_capsule", (
    ".wb-composer .wb-composer-capsule:hover:not(:disabled) {",
    ".wb-composer .wb-composer-capsule:active:not(:disabled) {",
    ".wb-composer .wb-send--empty,",
    "background: var(--bg-muted);",
    ".wb-composer .wb-send--ready:active:not(:disabled) {",
    "transform: translateY(0.5px);",
), observable_rows(
    computed_rows(bool_items(6), _fe_composer_css_send_and_capsule),
    _fe_composer_css_send_and_capsule,
    ("drop-empty-muted",),
), _fe_composer_css_send_and_capsule, ("drop-empty-muted",), gap=9500)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
