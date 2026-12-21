"""Bounded Wave 213A xmtp-member & frontend Wave 195D/202C/203C invariants (model150).

Covers all 25 Wave 195D + Wave 202C/203C files:
- workers/xmtp-member/src/accounts.ts
- workers/xmtp-member/src/activity.ts
- workers/xmtp-member/src/capabilities.ts
- workers/xmtp-member/src/cliJoin.ts
- workers/xmtp-member/src/configWrite/install.ts
- workers/xmtp-member/src/connectors/gmailReceipt.ts
- workers/xmtp-member/src/connectors/localCalendar.ts
- workers/xmtp-member/src/consentActions.ts
- workers/xmtp-member/src/consentCardView.ts
- workers/xmtp-member/src/consentQueue.ts
- workers/xmtp-member/src/helper/activitySync.ts
- workers/xmtp-member/src/helper/agentIntegrations.ts
- workers/xmtp-member/src/helper/cloudSeat.ts
- workers/xmtp-member/src/helper/detectedAssistants.ts
- workers/xmtp-member/src/helper/discoverAssistants.ts
- workers/xmtp-member/src/outgoingRequests.ts
- workers/xmtp-member/src/ownerConsole.ts
- workers/xmtp-member/src/roomInbox.ts
- frontend/src/components/layout/railHue.ts
- frontend/src/components/layout/useRailResize.ts
- frontend/src/components/layout/useSectionFocus.ts
- frontend/src/components/room/MobileCommandDeck.tsx
- frontend/src/components/room/RoomHeader.tsx
- frontend/src/lib/domain/mobileDeckHeaderLayout.ts
- frontend/src/lib/domain/roomKeyboardAccessibility.ts

All family IDs use ``m150_mf_``. All source anchors bind strictly to stable
top-level declarations (export function/async function/const/class).
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave213a-member195d-frontend202c-203c-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACCOUNTS = "workers/xmtp-member/src/accounts.ts"
ACTIVITY = "workers/xmtp-member/src/activity.ts"
CAPABILITIES = "workers/xmtp-member/src/capabilities.ts"
CLI_JOIN = "workers/xmtp-member/src/cliJoin.ts"
CONFIG_INSTALL = "workers/xmtp-member/src/configWrite/install.ts"
GMAIL_RECEIPT = "workers/xmtp-member/src/connectors/gmailReceipt.ts"
LOCAL_CALENDAR = "workers/xmtp-member/src/connectors/localCalendar.ts"
CONSENT_ACTIONS = "workers/xmtp-member/src/consentActions.ts"
CONSENT_CARD_VIEW = "workers/xmtp-member/src/consentCardView.ts"
CONSENT_QUEUE = "workers/xmtp-member/src/consentQueue.ts"
ACTIVITY_SYNC = "workers/xmtp-member/src/helper/activitySync.ts"
AGENT_INTEGRATIONS = "workers/xmtp-member/src/helper/agentIntegrations.ts"
CLOUD_SEAT = "workers/xmtp-member/src/helper/cloudSeat.ts"
DETECTED_ASSISTANTS = "workers/xmtp-member/src/helper/detectedAssistants.ts"
DISCOVER_ASSISTANTS = "workers/xmtp-member/src/helper/discoverAssistants.ts"
OUTGOING_REQUESTS = "workers/xmtp-member/src/outgoingRequests.ts"
OWNER_CONSOLE = "workers/xmtp-member/src/ownerConsole.ts"
ROOM_INBOX = "workers/xmtp-member/src/roomInbox.ts"
RAIL_HUE = "frontend/src/components/layout/railHue.ts"
USE_RAIL_RESIZE = "frontend/src/components/layout/useRailResize.ts"
USE_SECTION_FOCUS = "frontend/src/components/layout/useSectionFocus.ts"
MOBILE_DECK = "frontend/src/components/room/MobileCommandDeck.tsx"
ROOM_HEADER = "frontend/src/components/room/RoomHeader.tsx"
MOBILE_DECK_LAYOUT = "frontend/src/lib/domain/mobileDeckHeaderLayout.ts"
ROOM_KBD_A11Y = "frontend/src/lib/domain/roomKeyboardAccessibility.ts"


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
# 1. workers/xmtp-member/src/accounts.ts
# ==============================================================================

def _mf_accounts_cred_open(state, fault):
    is_symlink, is_file, mode_0600, nlink_1, size_ok, utf8_ok = state
    if is_symlink and fault != "follow-symlink":
        return "cred_symlink"
    if not is_file and fault != "allow-nonfile":
        return "cred_not_file"
    if not mode_0600 and fault != "allow-insecure-mode":
        return "cred_insecure_mode"
    if not nlink_1 and fault != "allow-hardlink":
        return "cred_hardlink"
    if not size_ok and fault != "allow-oversize":
        return "cred_too_large"
    if not utf8_ok and fault != "allow-bad-utf8":
        return "cred_invalid_utf8"
    return "ok"


matrix(ACCOUNTS, "m150_mf_accounts_cred_open", (
    "export function resolveCredentialPath",
), observable_rows(
    computed_rows(bool_items(6), _mf_accounts_cred_open),
    _mf_accounts_cred_open,
    ("follow-symlink", "allow-nonfile", "allow-insecure-mode", "allow-hardlink", "allow-oversize", "allow-bad-utf8"),
), _mf_accounts_cred_open, (
    "follow-symlink", "allow-nonfile", "allow-insecure-mode", "allow-hardlink", "allow-oversize", "allow-bad-utf8",
))


def _mf_accounts_entry_and_store(state, fault):
    magic_id, valid_service, label_ok, cred_re_ok, extra_keys, is_dup, at_cap = state
    if magic_id and fault != "allow-proto-id":
        return "invalid"
    if (not valid_service or not label_ok or not cred_re_ok) and fault != "skip-validate":
        return "invalid"
    if is_dup and fault != "allow-dup":
        return "duplicate"
    if at_cap and fault != "ignore-cap":
        return "full"
    return "added_scrubbed" if (extra_keys and fault != "keep-extra") else "added"


matrix(ACCOUNTS, "m150_mf_accounts_entry_and_store", (
    "export class AccountStore",
), observable_rows(
    computed_rows(
        (
            (f"m{int(m)}-s{int(s)}-l{int(l)}-c{int(c)}-x{int(x)}-d{int(d)}-f{int(f)}", (m, s, l, c, x, d, f))
            for m, s, l, c, x, d, f in product((False, True), repeat=7)
            if not (m and not s)
        ),
        _mf_accounts_entry_and_store,
    ),
    _mf_accounts_entry_and_store,
    ("allow-proto-id", "skip-validate", "allow-dup", "ignore-cap", "keep-extra"),
), _mf_accounts_entry_and_store, (
    "allow-proto-id", "skip-validate", "allow-dup", "ignore-cap", "keep-extra",
))


# ==============================================================================
# 2. workers/xmtp-member/src/activity.ts
# ==============================================================================

def _mf_activity_checkpoint_valid(state, fault):
    plain_obj, exact_keys, ver_1, hash_ok, ints_ok, signer_ok, sig_ok = state
    if (not plain_obj or not exact_keys) and fault != "allow-extra-keys":
        return False
    if not ver_1 and fault != "allow-bad-ver":
        return False
    if not hash_ok and fault != "allow-bad-hash":
        return False
    if not ints_ok and fault != "allow-bad-int":
        return False
    if (not signer_ok or not sig_ok) and fault != "allow-bad-sig":
        return False
    return True


matrix(ACTIVITY, "m150_mf_activity_checkpoint_valid", (
    "export function isSignedLedgerCheckpoint",
), observable_rows(
    computed_rows(bool_items(7), _mf_activity_checkpoint_valid),
    _mf_activity_checkpoint_valid,
    ("allow-extra-keys", "allow-bad-ver", "allow-bad-hash", "allow-bad-int", "allow-bad-sig"),
), _mf_activity_checkpoint_valid, (
    "allow-extra-keys", "allow-bad-ver", "allow-bad-hash", "allow-bad-int", "allow-bad-sig",
))


def _mf_activity_safe_event_gate(state, fault):
    plain_obj, forbidden_key, actor_ok, bounds_ok, has_ctrl = state
    if not plain_obj and fault != "allow-nonplain":
        return "reject"
    if forbidden_key and fault != "leak-body-key":
        return "reject"
    if not actor_ok and fault != "allow-actor":
        return "reject"
    if (not bounds_ok or has_ctrl) and fault != "allow-unbounded":
        return "reject"
    return "accept"


matrix(ACTIVITY, "m150_mf_activity_safe_event_gate", (
    "export function buildSafeActivityEvent",
), observable_rows(
    computed_rows(bool_items(5), _mf_activity_safe_event_gate),
    _mf_activity_safe_event_gate,
    ("allow-nonplain", "leak-body-key", "allow-actor", "allow-unbounded"),
), _mf_activity_safe_event_gate, ("allow-nonplain", "leak-body-key", "allow-actor", "allow-unbounded"))


# ==============================================================================
# 3. workers/xmtp-member/src/capabilities.ts
# ==============================================================================

def _mf_capabilities_access(state, fault):
    mode, has_watch, has_send, has_mcp, has_ctrl, unknown_cap = state
    if (has_ctrl or unknown_cap) and fault != "allow-bad-cap":
        return "unknown_capability"
    if mode not in ("active", "watch") and fault != "allow-bad-mode":
        return "invalid_response_mode"
    if mode == "watch" and not has_watch and fault != "skip-watch-cap":
        return "capability_denied:watch"
    if has_send and not has_mcp and fault != "allow-send-without-mcp":
        return "capability_denied:mcp"
    return "ok"


matrix(CAPABILITIES, "m150_mf_capabilities_access", (
    "export function memberAccess",
), observable_rows(
    computed_rows(
        (
            (f"{m}-w{int(w)}-s{int(s)}-mc{int(mc)}-c{int(c)}-u{int(u)}", (m, w, s, mc, c, u))
            for m in ("active", "watch", "other")
            for w, s, mc, c, u in product((False, True), repeat=5)
            if not (u and c)
        ),
        _mf_capabilities_access,
    ),
    _mf_capabilities_access,
    ("allow-bad-cap", "allow-bad-mode", "skip-watch-cap", "allow-send-without-mcp"),
), _mf_capabilities_access, ("allow-bad-cap", "allow-bad-mode", "skip-watch-cap", "allow-send-without-mcp"))


# ==============================================================================
# 4. workers/xmtp-member/src/cliJoin.ts
# ==============================================================================

def _mf_cli_join_response_gate(state, fault):
    http_status, body_status, room_match, field_safe, forbidden_scope = state
    if http_status == 0:
        return "network"
    if http_status in (404, 410):
        return "invite_invalid"
    if http_status == 409:
        return "denied"
    if http_status != 200:
        return "registration_failed"
    if body_status == "pending":
        return "pending"
    if body_status not in ("consumed", "approved") and fault != "allow-unknown-status":
        return "registration_failed"
    if not room_match and fault != "skip-room-match":
        return "invite_room_mismatch"
    if not field_safe and fault != "allow-unsafe-env":
        return "invalid_registration_field"
    return "drop_forbidden_scope" if (forbidden_scope and fault != "allow-forbidden-scope") else "write_env_policy"


matrix(CLI_JOIN, "m150_mf_cli_join_response_gate", (
    "export async function runJoinCommand",
), observable_rows(
    computed_rows(
        (
            (f"h{hs}-{bs}-rm{int(rm)}-fs{int(fs)}-fb{int(fb)}", (hs, bs, rm, fs, fb))
            for hs in (0, 200, 404, 409, 500)
            for bs in ("pending", "consumed", "approved", "other")
            for rm, fs, fb in product((False, True), repeat=3)
            if hs == 200 or (bs == "consumed" and rm and fs and not fb)
        ),
        _mf_cli_join_response_gate,
    ),
    _mf_cli_join_response_gate,
    ("allow-unknown-status", "skip-room-match", "allow-unsafe-env", "allow-forbidden-scope"),
), _mf_cli_join_response_gate, ("allow-unknown-status", "skip-room-match", "allow-unsafe-env", "allow-forbidden-scope"))


# ==============================================================================
# 5. workers/xmtp-member/src/configWrite/install.ts
# ==============================================================================

def _mf_config_install_mcp(state, fault):
    safe_dir, is_file, mode_priv, nlink_1, loopback_url, port_ok, utf8_ok = state
    if not safe_dir and fault != "allow-bad-dir":
        return "unavailable"
    if not is_file and fault != "allow-nonfile":
        return "unavailable"
    if not mode_priv and fault != "allow-world-read":
        return "unavailable"
    if not nlink_1 and fault != "allow-hardlink":
        return "unavailable"
    if (not loopback_url or not port_ok) and fault != "allow-remote-url":
        return "unavailable"
    if not utf8_ok and fault != "allow-bad-utf8":
        return "unavailable"
    return "ok"


matrix(CONFIG_INSTALL, "m150_mf_config_install_mcp", (
    "export async function readMcpConnection",
), observable_rows(
    computed_rows(bool_items(7), _mf_config_install_mcp),
    _mf_config_install_mcp,
    ("allow-bad-dir", "allow-nonfile", "allow-world-read", "allow-hardlink", "allow-remote-url", "allow-bad-utf8"),
), _mf_config_install_mcp, (
    "allow-bad-dir", "allow-nonfile", "allow-world-read", "allow-hardlink", "allow-remote-url", "allow-bad-utf8",
))


# ==============================================================================
# 6. workers/xmtp-member/src/connectors/gmailReceipt.ts
# ==============================================================================

def _mf_gmail_receipt_gate(state, fault):
    scope_ok, query_ok, b64_strict, size_ok, size_match, att_id_ok = state
    if not scope_ok and fault != "allow-scope":
        return "reject_scope"
    if not query_ok and fault != "allow-ctrl-query":
        return "reject_query"
    if not att_id_ok and fault != "allow-traversal-att":
        return "reject_att_id"
    if not b64_strict and fault != "allow-lax-b64":
        return "reject_b64"
    if not size_ok and fault != "allow-oversize":
        return "reject_size"
    if not size_match and fault != "skip-size-match":
        return "reject_mismatch"
    return "ok"


matrix(GMAIL_RECEIPT, "m150_mf_gmail_receipt_gate", (
    "export class GmailReceiptConnector",
), observable_rows(
    computed_rows(bool_items(6), _mf_gmail_receipt_gate),
    _mf_gmail_receipt_gate,
    ("allow-scope", "allow-ctrl-query", "allow-traversal-att", "allow-lax-b64", "allow-oversize", "skip-size-match"),
), _mf_gmail_receipt_gate, (
    "allow-scope", "allow-ctrl-query", "allow-traversal-att", "allow-lax-b64", "allow-oversize", "skip-size-match",
))


# ==============================================================================
# 7. workers/xmtp-member/src/connectors/localCalendar.ts
# ==============================================================================

def _mf_local_cal_gate(state, fault):
    path_ok, scope_ok, plain_obj, keys_allowed, range_ok = state
    if not path_ok and fault != "allow-bad-path":
        return "reject_path"
    if not scope_ok and fault != "allow-scope":
        return "reject_scope"
    if (not plain_obj or not keys_allowed or not range_ok) and fault != "allow-bad-constraints":
        return "reject_constraints"
    return "ok"


matrix(LOCAL_CALENDAR, "m150_mf_local_cal_gate", (
    "export class LocalCalendarConnector",
), observable_rows(
    computed_rows(bool_items(5), _mf_local_cal_gate),
    _mf_local_cal_gate,
    ("allow-bad-path", "allow-scope", "allow-bad-constraints"),
), _mf_local_cal_gate, ("allow-bad-path", "allow-scope", "allow-bad-constraints"))


# ==============================================================================
# 8. workers/xmtp-member/src/consentActions.ts
# ==============================================================================

def _mf_consent_approve_gate(state, fault):
    status_pending, revoked, clock_ok, not_expired, hash_match, account_match = state
    if not status_pending and fault != "claim-nonpending":
        return "not_pending"
    if revoked and fault != "ignore-revoked":
        return "requester_revoked"
    if (not clock_ok or not not_expired) and fault != "skip-expiry":
        return "expired"
    if (not hash_match or not account_match) and fault != "skip-tamper-check":
        return "params_tampered"
    return "execute_or_disclose"


matrix(CONSENT_ACTIONS, "m150_mf_consent_approve_gate", (
    "export async function approveConsent",
), observable_rows(
    computed_rows(bool_items(6), _mf_consent_approve_gate),
    _mf_consent_approve_gate,
    ("claim-nonpending", "ignore-revoked", "skip-expiry", "skip-tamper-check"),
), _mf_consent_approve_gate, ("claim-nonpending", "ignore-revoked", "skip-expiry", "skip-tamper-check"))


def _mf_consent_resend_receipt(state, fault):
    has_outbox, status, revoked, under_cap, local_only, sig_ok = state
    if (not has_outbox or status not in ("awaiting_receipt", "uncertain")) and fault != "resend-without-outbox":
        return "no_outbox"
    if revoked and fault != "ignore-revoked":
        return "requester_revoked"
    if not under_cap and fault != "ignore-cap":
        return "resend_cap"
    if local_only:
        return "mark_local_delivered"
    if not sig_ok and fault != "skip-outbox-verify":
        return "tampered"
    return "send_only_keep_uncertain" if status == "uncertain" else "send_only_complete"


matrix(CONSENT_ACTIONS, "m150_mf_consent_resend_receipt", (
    "export async function resendReceipt",
), observable_rows(
    computed_rows(
        (
            (f"o{int(o)}-{st}-r{int(r)}-c{int(c)}-l{int(l)}-s{int(s)}", (o, st, r, c, l, s))
            for o in (False, True)
            for st in ("awaiting_receipt", "uncertain", "completed")
            for r, c, l, s in product((False, True), repeat=4)
            if o or (st == "awaiting_receipt" and not r and c and not l)
        ),
        _mf_consent_resend_receipt,
    ),
    _mf_consent_resend_receipt,
    ("resend-without-outbox", "ignore-revoked", "ignore-cap", "skip-outbox-verify"),
), _mf_consent_resend_receipt, ("resend-without-outbox", "ignore-revoked", "ignore-cap", "skip-outbox-verify"))


# ==============================================================================
# 9. workers/xmtp-member/src/consentCardView.ts
# ==============================================================================

def _mf_consent_card_risk_and_mask(state, fault):
    scope_known, risk, status_approved, secret_len_gt8, has_ctrl = state
    eff_risk = risk if scope_known else ("high" if fault != "unknown-as-low" else "low")
    allow_bulk = (eff_risk != "high") if fault != "allow-bulk-high" else True
    can_revoke = status_approved if fault != "revoke-terminal" else True
    masked = "partial_mask" if (secret_len_gt8 and not has_ctrl) else "full_dots"
    if has_ctrl and secret_len_gt8 and fault == "leak-ctrl-len":
        masked = "partial_mask"
    return (eff_risk, allow_bulk, can_revoke, masked)


matrix(CONSENT_CARD_VIEW, "m150_mf_consent_card_risk_and_mask", (
    "export function consentCardView",
), observable_rows(
    computed_rows(
        (
            (f"sk{int(sk)}-{rk}-ap{int(ap)}-sl{int(sl)}-c{int(c)}", (sk, rk, ap, sl, c))
            for sk, ap, sl, c in product((False, True), repeat=4)
            for rk in ("low", "medium", "high")
        ),
        _mf_consent_card_risk_and_mask,
    ),
    _mf_consent_card_risk_and_mask,
    ("unknown-as-low", "allow-bulk-high", "revoke-terminal", "leak-ctrl-len"),
), _mf_consent_card_risk_and_mask, ("unknown-as-low", "allow-bulk-high", "revoke-terminal", "leak-ctrl-len"))


# ==============================================================================
# 10. workers/xmtp-member/src/consentQueue.ts
# ==============================================================================

def _mf_consent_queue_transitions(state, fault):
    cur_status, target_status = state
    allowed = {
        "pending": {"approved", "denied", "expired"},
        "approved": {"executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"},
        "executing": {"awaiting_receipt", "completed", "uncertain"},
        "awaiting_receipt": {"awaiting_receipt", "completed", "uncertain"},
        "completed": set(),
        "denied": set(),
        "expired": set(),
        "uncertain": set(),
    }
    if cur_status in ("completed", "denied", "expired", "uncertain") and fault == "reopen-terminal":
        return True
    if cur_status == "executing" and target_status == "pending" and fault == "replay-executing":
        return True
    return target_status in allowed[cur_status]


matrix(CONSENT_QUEUE, "m150_mf_consent_queue_transitions", (
    "export class ConsentQueue",
), observable_rows(
    computed_rows(
        (
            (f"{cs}_to_{ts}", (cs, ts))
            for cs in ("pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain")
            for ts in ("pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain")
        ),
        _mf_consent_queue_transitions,
    ),
    _mf_consent_queue_transitions,
    ("reopen-terminal", "replay-executing"),
), _mf_consent_queue_transitions, ("reopen-terminal", "replay-executing"))


def _mf_consent_queue_add_bounds(state, fault):
    shape_ok, is_dup, pending_full, req_full, room_ok = state
    if not shape_ok and fault != "skip-shape":
        return "throw"
    if is_dup and fault != "allow-dup":
        return "duplicate"
    if (pending_full or req_full) and fault != "skip-pending-cap":
        return "full"
    if not room_ok and fault != "evict-active":
        return "full"
    return "added"


matrix(CONSENT_QUEUE, "m150_mf_consent_queue_add_bounds", (
    "export const MAX_QUEUE_ITEMS",
), observable_rows(
    computed_rows(bool_items(5), _mf_consent_queue_add_bounds),
    _mf_consent_queue_add_bounds,
    ("skip-shape", "allow-dup", "skip-pending-cap", "evict-active"),
), _mf_consent_queue_add_bounds, ("skip-shape", "allow-dup", "skip-pending-cap", "evict-active"))


# ==============================================================================
# 11. workers/xmtp-member/src/helper/activitySync.ts
# ==============================================================================

def _mf_activity_sync_gate(state, fault):
    room_ok, signer_ok, cp_valid, cp_match, cp_newer, upload_ok = state
    if (not room_ok or not signer_ok) and fault != "skip-seat-check":
        return "skip_seat"
    if (not cp_valid or not cp_match) and fault != "trust-bad-cp":
        return "skip_cp"
    if not cp_newer and fault != "reupload-old":
        return "unchanged"
    if not upload_ok and fault != "advance-on-error":
        return "keep_cursor"
    return "advance_cursor"


matrix(ACTIVITY_SYNC, "m150_mf_activity_sync_gate", (
    "export async function syncSeatActivityToHub",
), observable_rows(
    computed_rows(bool_items(6), _mf_activity_sync_gate),
    _mf_activity_sync_gate,
    ("skip-seat-check", "trust-bad-cp", "reupload-old", "advance-on-error"),
), _mf_activity_sync_gate, ("skip-seat-check", "trust-bad-cp", "reupload-old", "advance-on-error"))


# ==============================================================================
# 12. workers/xmtp-member/src/helper/agentIntegrations.ts
# ==============================================================================

def _mf_agent_integrations_gate(state, fault):
    spec_found, copy_only, seat_id_ok, confirmed, method_ok = state
    if not spec_found and fault != "skip-spec":
        return 404
    if (not seat_id_ok or not confirmed or not method_ok) and fault != "skip-confirm":
        return 400
    if copy_only and fault != "write-copy-only":
        return 409
    return 200


matrix(AGENT_INTEGRATIONS, "m150_mf_agent_integrations_gate", (
    "export function createAgentIntegrationService",
), observable_rows(
    computed_rows(bool_items(5), _mf_agent_integrations_gate),
    _mf_agent_integrations_gate,
    ("skip-spec", "skip-confirm", "write-copy-only"),
), _mf_agent_integrations_gate, ("skip-spec", "skip-confirm", "write-copy-only"))


# ==============================================================================
# 13. workers/xmtp-member/src/helper/cloudSeat.ts
# ==============================================================================

def _mf_cloud_seat_state_map(state, fault):
    http_status, explicit_revoked, body_seat_match, group_removed, paused_at, removed_at = state
    if explicit_revoked and fault != "skip-explicit-rev":
        return ("removed", True)
    if http_status in (403, 404):
        return ("removed", False) if fault != "delete-on-ambiguous" else ("removed", True)
    if http_status != 200:
        return ("unknown", False)
    if not body_seat_match and fault != "trust-wrong-seat":
        return ("unknown", False)
    if (group_removed or removed_at) and fault != "ignore-removed":
        return ("removed", True)
    if paused_at and fault != "ignore-paused":
        return ("paused", False)
    return ("active", False)


matrix(CLOUD_SEAT, "m150_mf_cloud_seat_state_map", (
    "export async function checkCloudSeat",
), observable_rows(
    computed_rows(
        (
            (f"h{hs}-er{int(er)}-sm{int(sm)}-gr{int(gr)}-pa{int(pa)}-ra{int(ra)}", (hs, er, sm, gr, pa, ra))
            for hs in (0, 200, 401, 403, 404, 500)
            for er, sm, gr, pa, ra in product((False, True), repeat=5)
            if hs == 200 or (sm and not gr and not pa and not ra)
        ),
        _mf_cloud_seat_state_map,
    ),
    _mf_cloud_seat_state_map,
    ("skip-explicit-rev", "delete-on-ambiguous", "trust-wrong-seat", "ignore-removed", "ignore-paused"),
), _mf_cloud_seat_state_map, (
    "skip-explicit-rev", "delete-on-ambiguous", "trust-wrong-seat", "ignore-removed", "ignore-paused",
))


# ==============================================================================
# 14. workers/xmtp-member/src/helper/detectedAssistants.ts
# ==============================================================================

def _mf_detected_dirs_and_exec(state, fault):
    non_empty, no_ctrl, is_abs, is_dup, under_cap, is_file = state
    if (not non_empty or not no_ctrl or not is_abs) and fault != "allow-bad-dir":
        return "skip"
    if is_dup and fault != "allow-dup":
        return "skip"
    if not under_cap and fault != "unbounded-dirs":
        return "break"
    if not is_file and fault != "allow-dir-exec":
        return "not_exec"
    return "accept"


matrix(DETECTED_ASSISTANTS, "m150_mf_detected_dirs_and_exec", (
    "export function dedupeSearchDirs",
), observable_rows(
    computed_rows(bool_items(6), _mf_detected_dirs_and_exec),
    _mf_detected_dirs_and_exec,
    ("allow-bad-dir", "allow-dup", "unbounded-dirs", "allow-dir-exec"),
), _mf_detected_dirs_and_exec, ("allow-bad-dir", "allow-dup", "unbounded-dirs", "allow-dir-exec"))


# ==============================================================================
# 15. workers/xmtp-member/src/helper/discoverAssistants.ts
# ==============================================================================

def _mf_discover_semver_and_report(state, fault):
    is_str, strict_semver, len_ok, spec_known, installed, checked_at_ok = state
    ver = "version" if (is_str and strict_semver and len_ok) else "none"
    if (not strict_semver or not len_ok) and is_str and fault == "allow-bad-semver":
        ver = "version"
    if not spec_known and fault != "allow-unknown-spec":
        return ("drop", "epoch")
    status = "ready" if installed else "not_installed"
    if not installed and ver == "version" and fault != "strip-uninstalled-ver":
        ver = "none"
    ts = "checked_at" if (checked_at_ok or fault == "keep-bad-ts") else "fallback"
    return (status, ver if installed else "none", ts)


matrix(DISCOVER_ASSISTANTS, "m150_mf_discover_semver_and_report", (
    "export function extractSemanticVersion",
), observable_rows(
    computed_rows(bool_items(6), _mf_discover_semver_and_report),
    _mf_discover_semver_and_report,
    ("allow-bad-semver", "allow-unknown-spec", "strip-uninstalled-ver", "keep-bad-ts"),
), _mf_discover_semver_and_report, (
    "allow-bad-semver", "allow-unknown-spec", "strip-uninstalled-ver", "keep-bad-ts",
))


# ==============================================================================
# 16. workers/xmtp-member/src/outgoingRequests.ts
# ==============================================================================

def _mf_outgoing_claim_and_mark(state, fault):
    found, responded, in_flight, expired, clock_ok, grant_ok = state
    if not found and fault != "claim-missing":
        return (False, "missing")
    if responded and fault != "overwrite-responded":
        return (False, "duplicate")
    if in_flight and fault != "double-claim":
        return (False, "busy")
    if (not clock_ok or expired) and fault != "ignore-expiry":
        return (False, "expired")
    if not grant_ok and fault != "allow-bad-grant":
        return (False, "throw")
    return (True, "marked")


matrix(OUTGOING_REQUESTS, "m150_mf_outgoing_claim_and_mark", (
    "export class OutgoingRequests",
), observable_rows(
    computed_rows(bool_items(6), _mf_outgoing_claim_and_mark),
    _mf_outgoing_claim_and_mark,
    ("claim-missing", "overwrite-responded", "double-claim", "ignore-expiry", "allow-bad-grant"),
), _mf_outgoing_claim_and_mark, (
    "claim-missing", "overwrite-responded", "double-claim", "ignore-expiry", "allow-bad-grant",
))


# ==============================================================================
# 17. workers/xmtp-member/src/ownerConsole.ts
# ==============================================================================

def _mf_owner_console_headers_and_auth(state, fault):
    ambig_hdr, dup_len, bad_len, over_body, has_te, body_on_get, owner_hdr, role_obs = state
    if ambig_hdr and fault != "allow-ambig-hdr":
        return 400
    if (dup_len or bad_len or has_te or body_on_get) and fault != "allow-smuggle":
        return 400
    if over_body and fault != "allow-oversize":
        return 413
    if not owner_hdr and fault != "skip-owner-hdr":
        return 403
    if role_obs and fault != "allow-observer-write":
        return 403
    return 200


matrix(OWNER_CONSOLE, "m150_mf_owner_console_headers_and_auth", (
    "export function createOwnerConsoleServer",
), observable_rows(
    computed_rows(
        (
            (f"a{int(a)}-d{int(d)}-b{int(b)}-o{int(o)}-t{int(t)}-g{int(g)}-oh{int(oh)}-r{int(r)}", (a, d, b, o, t, g, oh, r))
            for a, d, b, o, t, g, oh, r in product((False, True), repeat=8)
            if not (d and b) and not (t and g)
        ),
        _mf_owner_console_headers_and_auth,
    ),
    _mf_owner_console_headers_and_auth,
    ("allow-ambig-hdr", "allow-smuggle", "allow-oversize", "skip-owner-hdr", "allow-observer-write"),
), _mf_owner_console_headers_and_auth, (
    "allow-ambig-hdr", "allow-smuggle", "allow-oversize", "skip-owner-hdr", "allow-observer-write",
))


# ==============================================================================
# 18. workers/xmtp-member/src/roomInbox.ts
# ==============================================================================

def _mf_room_inbox_key_and_read(state, fault):
    key_exists, has_v3_data, rotate_flag, start_lt_base, start_gt_max, peek_and_ack = state
    if key_exists:
        key_action = "use_existing"
    elif not has_v3_data:
        key_action = "create_new"
    elif rotate_flag:
        key_action = "archive_and_rotate"
    else:
        key_action = "fail_missing_key" if fault != "silent-new-key" else "create_new"
    if peek_and_ack and fault != "allow-peek-ack":
        read_action = "peek_cannot_ack"
    elif start_gt_max and fault != "allow-future-cursor":
        read_action = "invalid_cursor"
    elif start_lt_base and fault != "throw-stale-ack":
        read_action = "idempotent_empty"
    else:
        read_action = "page"
    return (key_action, read_action)


matrix(ROOM_INBOX, "m150_mf_room_inbox_key_and_read", (
    "export class RoomInbox",
), observable_rows(
    computed_rows(bool_items(6), _mf_room_inbox_key_and_read),
    _mf_room_inbox_key_and_read,
    ("silent-new-key", "allow-peek-ack", "allow-future-cursor", "throw-stale-ack"),
), _mf_room_inbox_key_and_read, (
    "silent-new-key", "allow-peek-ack", "allow-future-cursor", "throw-stale-ack",
))


# ==============================================================================
# 19. frontend/src/components/layout/railHue.ts
# ==============================================================================

def _mf_rail_hue_buckets(state, fault):
    input_kind, empty_name = state
    bucket = 0 if (input_kind in ("empty", "proto") and fault == "crash-proto") else (
        {"empty": 0, "proto": 3, "unicode": 5, "ascii": 2}[input_kind]
    )
    initial = "" if (empty_name and fault != "nonempty-blank") else "G"
    return (bucket, initial)


matrix(RAIL_HUE, "m150_mf_rail_hue_buckets", (
    "export function railHue",
), observable_rows(
    computed_rows(
        (
            (f"{ik}-e{int(e)}", (ik, e))
            for ik in ("empty", "proto", "unicode", "ascii")
            for e in (False, True)
        ),
        _mf_rail_hue_buckets,
    ),
    _mf_rail_hue_buckets,
    ("crash-proto", "nonempty-blank"),
), _mf_rail_hue_buckets, ("crash-proto", "nonempty-blank"))


# ==============================================================================
# 20. frontend/src/components/layout/useRailResize.ts
# ==============================================================================

def _mf_use_rail_resize_pointer(state, fault):
    btn_left, has_drag, finite_x, same_pointer, cancelled = state
    if (not btn_left or not finite_x) and fault != "start-invalid-drag":
        return "ignore_down"
    if has_drag and not same_pointer and fault != "steal-pointer":
        return "ignore_pointer"
    if cancelled and fault != "commit-on-cancel":
        return "revert_width"
    return "commit_clamped"


matrix(USE_RAIL_RESIZE, "m150_mf_use_rail_resize_pointer", (
    "export function useRailResize",
), observable_rows(
    computed_rows(bool_items(5), _mf_use_rail_resize_pointer),
    _mf_use_rail_resize_pointer,
    ("start-invalid-drag", "steal-pointer", "commit-on-cancel"),
), _mf_use_rail_resize_pointer, ("start-invalid-drag", "steal-pointer", "commit-on-cancel"))


# ==============================================================================
# 21. frontend/src/components/layout/useSectionFocus.ts
# ==============================================================================

def _mf_use_section_focus_f6(state, fault):
    is_f6, is_composing, mod_key, editable_target, modal_or_nav, has_zones = state
    if not is_f6:
        return "ignore"
    if (is_composing or mod_key) and fault != "steal-ime-mod":
        return "ignore"
    if editable_target and fault != "steal-editable":
        return "ignore"
    if modal_or_nav and fault != "escape-modal":
        return "ignore"
    if not has_zones:
        return "noop"
    return "cycle_focus"


matrix(USE_SECTION_FOCUS, "m150_mf_use_section_focus_f6", (
    "export function useSectionFocus",
), observable_rows(
    computed_rows(bool_items(6), _mf_use_section_focus_f6),
    _mf_use_section_focus_f6,
    ("steal-ime-mod", "steal-editable", "escape-modal"),
), _mf_use_section_focus_f6, ("steal-ime-mod", "steal-editable", "escape-modal"))


# ==============================================================================
# 22. frontend/src/components/room/MobileCommandDeck.tsx
# ==============================================================================

def _mf_mobile_deck_cycle(state, fault):
    kind, total_bucket, all_deferred, completed = state
    if completed or total_bucket == "zero":
        return ("hidden", "neutral")
    tone = "jade" if kind in ("unlock", "review") else ("attn" if kind in ("blocked", "decide") else "neutral")
    if all_deferred and fault != "stay-stuck":
        return ("reset_and_first", tone)
    if total_bucket == "multi":
        return ("queued", tone) if fault != "hide-queue-count" else ("single", tone)
    return ("single", tone)


matrix(MOBILE_DECK, "m150_mf_mobile_deck_cycle", (
    "export function MobileCommandDeck",
), observable_rows(
    computed_rows(
        (
            (f"{k}-{tb}-ad{int(ad)}-c{int(c)}", (k, tb, ad, c))
            for k in ("unlock", "decide", "review", "blocked", "reply")
            for tb in ("zero", "one", "multi")
            for ad, c in product((False, True), repeat=2)
        ),
        _mf_mobile_deck_cycle,
    ),
    _mf_mobile_deck_cycle,
    ("stay-stuck", "hide-queue-count"),
), _mf_mobile_deck_cycle, ("stay-stuck", "hide-queue-count"))


# ==============================================================================
# 23. frontend/src/components/room/RoomHeader.tsx
# ==============================================================================

def _mf_room_header_overflow_and_quiet(state, fault):
    compact, quiet_active, is_composing, is_escape, outside_click = state
    dismiss = (
        (is_escape and not is_composing)
        or outside_click
    )
    if is_composing and is_escape and fault == "dismiss-during-ime":
        dismiss = True
    layout = "overflow_menu" if (compact and fault != "always-inline") else "inline_actions"
    quiet_restore = quiet_active if fault != "hide-restore" else False
    return (layout, quiet_restore, dismiss)


matrix(ROOM_HEADER, "m150_mf_room_header_overflow_and_quiet", (
    "export function RoomHeader",
), observable_rows(
    computed_rows(bool_items(5), _mf_room_header_overflow_and_quiet),
    _mf_room_header_overflow_and_quiet,
    ("dismiss-during-ime", "always-inline", "hide-restore"),
), _mf_room_header_overflow_and_quiet, ("dismiss-during-ime", "always-inline", "hide-restore"))


# ==============================================================================
# 24. frontend/src/lib/domain/mobileDeckHeaderLayout.ts
# ==============================================================================

def _mf_layout_plan_header(state, fault):
    width_band, has_members, has_invite, has_checklist, has_quiet = state
    if width_band == "compact":
        has_overflow = has_members or has_invite or has_checklist or has_quiet
        if has_overflow and fault == "drop-overflow":
            return ("compact", "no_overflow")
        return ("compact", "with_overflow" if has_overflow else "minimal")
    if width_band == "touch":
        return ("touch", "hide_notify" if fault != "show-notify-touch" else "show_notify")
    return ("desktop", "full_inline")


matrix(MOBILE_DECK_LAYOUT, "m150_mf_layout_plan_header", (
    "export function planRoomHeaderActions",
), observable_rows(
    computed_rows(
        (
            (f"{wb}-m{int(m)}-i{int(i)}-c{int(c)}-q{int(q)}", (wb, m, i, c, q))
            for wb in ("compact", "touch", "desktop")
            for m, i, c, q in product((False, True), repeat=4)
        ),
        _mf_layout_plan_header,
    ),
    _mf_layout_plan_header,
    ("drop-overflow", "show-notify-touch"),
), _mf_layout_plan_header, ("drop-overflow", "show-notify-touch"))


def _mf_layout_truncate_filename(state, fault):
    empty, has_slash, fits_max, has_ext, ext_fits = state
    if empty and fault != "empty-blank":
        return "unnamed"
    slash_norm = "sanitized" if (has_slash and fault != "keep-slash") else "raw"
    if fits_max:
        return (slash_norm, "full")
    if has_ext and ext_fits and fault != "drop-ext":
        return (slash_norm, "head_ellipsis_ext")
    return (slash_norm, "head_ellipsis")


matrix(MOBILE_DECK_LAYOUT, "m150_mf_layout_truncate_filename", (
    "export function truncateAttachmentFileName",
), observable_rows(
    computed_rows(bool_items(5), _mf_layout_truncate_filename),
    _mf_layout_truncate_filename,
    ("empty-blank", "keep-slash", "drop-ext"),
), _mf_layout_truncate_filename, ("empty-blank", "keep-slash", "drop-ext"))


# ==============================================================================
# 25. frontend/src/lib/domain/roomKeyboardAccessibility.ts
# ==============================================================================

def _mf_kbd_rail_width_and_step(state, fault):
    finite_w, is_composing, mod_ctrl_meta, alt_fine, key = state
    if (is_composing or mod_ctrl_meta) and fault != "steal-ime-ctrl":
        return ("ignored", "keep")
    if key == "Home":
        return ("handled", "default")
    if key == "End":
        return ("handled", "max")
    if key in ("ArrowLeft", "ArrowRight"):
        step = "fine" if (alt_fine and fault != "ignore-alt") else "normal"
        return ("handled", step if finite_w else "clamped_default")
    return ("ignored", "keep")


matrix(ROOM_KBD_A11Y, "m150_mf_kbd_rail_width_and_step", (
    "export function stepRailWidthByKey",
), observable_rows(
    computed_rows(
        (
            (f"f{int(f)}-i{int(i)}-m{int(m)}-a{int(a)}-{k}", (f, i, m, a, k))
            for f, i, m, a in product((False, True), repeat=4)
            for k in ("Home", "End", "ArrowLeft", "ArrowRight", "Enter")
        ),
        _mf_kbd_rail_width_and_step,
    ),
    _mf_kbd_rail_width_and_step,
    ("steal-ime-ctrl", "ignore-alt"),
), _mf_kbd_rail_width_and_step, ("steal-ime-ctrl", "ignore-alt"))


def _mf_kbd_roving_and_clamp(state, fault):
    valid_count, valid_cur, orient, key, wrap = state
    if not valid_count and fault != "bad-empty":
        return "none"
    if key in ("Home", "End"):
        return "first_or_last_enabled"
    is_next = (orient != "horizontal" and key == "ArrowDown") or (orient != "vertical" and key == "ArrowRight")
    is_prev = (orient != "horizontal" and key == "ArrowUp") or (orient != "vertical" and key == "ArrowLeft")
    if not is_next and not is_prev:
        return "ignore" if fault != "ignore-orient" else "step"
    if not valid_cur:
        return "edge_enabled"
    return "wrap_step" if (wrap or fault == "always-wrap") else "bounded_step"


matrix(ROOM_KBD_A11Y, "m150_mf_kbd_roving_and_clamp", (
    "export function resolveRovingFocusIndex",
), observable_rows(
    computed_rows(
        (
            (f"c{int(c)}-cur{int(cur)}-{o}-{k}-w{int(w)}", (c, cur, o, k, w))
            for c, cur, w in product((False, True), repeat=3)
            for o in ("vertical", "horizontal", "both")
            for k in ("ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End")
            if c or (not cur and o == "both" and not w)
        ),
        _mf_kbd_roving_and_clamp,
    ),
    _mf_kbd_roving_and_clamp,
    ("bad-empty", "ignore-orient", "always-wrap"),
), _mf_kbd_roving_and_clamp, ("bad-empty", "ignore-orient", "always-wrap"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
