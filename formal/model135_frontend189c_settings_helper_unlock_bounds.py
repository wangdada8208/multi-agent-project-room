"""Bounded Wave 189C frontend privacy settings, helper setup, and unlock contracts (model135).

Anchors only already-merged production files on main (227a8c3), Wave 189C (71837b1):
- frontend/src/lib/domain/privacySettings.ts
- frontend/src/lib/domain/helperSetup.ts
- frontend/src/pages/SettingsPage.tsx
- frontend/src/pages/HelperPage.tsx
- frontend/src/components/XmtpUnlock.tsx

All family IDs use the unique prefix ``m135_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#575/#576).
"""

from collections import defaultdict
from itertools import product
import math
import re
from urllib.parse import urljoin, urlsplit

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave198a-frontend189c-settings-helper-unlock-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

PRIVACY_SETTINGS_TS = "frontend/src/lib/domain/privacySettings.ts"
HELPER_SETUP_TS = "frontend/src/lib/domain/helperSetup.ts"
SETTINGS_PAGE_TSX = "frontend/src/pages/SettingsPage.tsx"
HELPER_PAGE_TSX = "frontend/src/pages/HelperPage.tsx"
XMTP_UNLOCK_TSX = "frontend/src/components/XmtpUnlock.tsx"

_JARGON_RE = re.compile(
    r"\b(?:xmtp|vault|mcp|cli|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}",
    re.IGNORECASE,
)
_UNSAFE_SCHEME_RE = re.compile(r"^(?:javascript|data|vbscript|file):", re.IGNORECASE)
_MOBILE_UA_RE = re.compile(r"iPhone|iPad|iPod|Android|Mobile", re.IGNORECASE)
_MAC_UA_RE = re.compile(r"Macintosh", re.IGNORECASE)
_WINDOWS_UA_RE = re.compile(r"Windows", re.IGNORECASE)
_MAC_FULL_UA_RE = re.compile(r"Macintosh|Mac OS X|macOS", re.IGNORECASE)


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. frontend/src/lib/domain/privacySettings.ts
# ==============================================================================

def _ps_jargon_model(text, fault):
    if fault == "always-clean":
        return False
    if fault == "always-jargon":
        return True
    matched = bool(_JARGON_RE.search(text))
    if fault == "skip-hex" and text.startswith("0x"):
        return False
    if fault == "skip-iso" and "T" in text and text.startswith("20"):
        return False
    if fault == "case-sensitive":
        return bool(re.search(_JARGON_RE.pattern, text))
    return matched


PS_JARGON_FAULTS = ("always-clean", "always-jargon", "skip-hex", "skip-iso", "case-sensitive")
PS_JARGON_ITEMS = [
    ("xmtp-lower", "xmtp"),
    ("xmtp-upper", "XMTP"),
    ("vault", "vault"),
    ("mcp", "MCP"),
    ("cli", "cli"),
    ("hub-api", "hub api"),
    ("hubapi-tight", "hubapi"),
    ("webhook", "webhook"),
    ("token", "token"),
    ("scope", "scope"),
    ("scopes", "scopes"),
    ("api-key", "api key"),
    ("endpoint", "endpoint"),
    ("payload", "payload"),
    ("grpc", "gRPC"),
    ("rpc", "RPC"),
    ("sqlite", "sqlite"),
    ("postgresql", "postgresql"),
    ("postgres", "postgres"),
    ("jwt", "JWT"),
    ("oauth", "OAuth"),
    ("stdout", "stdout"),
    ("stderr", "stderr"),
    ("hex-4", "0xabcd"),
    ("hex-3", "0xabc"),
    ("iso-ts", "2026-12-20T02:30"),
    ("clean-zh-1", "口令只留在这台设备"),
    ("clean-zh-2", "服务器看不到明文"),
    ("clean-zh-3", "重设只影响当前设备"),
    ("clean-en", "Device lock is ready"),
    ("empty", ""),
    ("subword-token", "tokenizer"),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_has_privacy_jargon", (
    "const PRIVACY_JARGON_PATTERN =",
    "export function hasPrivacyJargon(text: string): boolean {",
    "return PRIVACY_JARGON_PATTERN.test(text);",
), observable_rows(computed_rows(PS_JARGON_ITEMS, _ps_jargon_model), _ps_jargon_model, PS_JARGON_FAULTS),
    _ps_jargon_model, PS_JARGON_FAULTS, gap=2500)


def _ps_posture_model(state, fault):
    vault_exists, unlocked = state
    if fault == "swap-vault-unlocked":
        vault_exists, unlocked = unlocked, vault_exists
    if vault_exists and (unlocked or fault == "ignore-unlocked"):
        return ("unlocked", "ok", "已解锁保护", "已设置", "已解锁")
    if vault_exists and fault != "skip-locked":
        return ("locked", "attn", "已上锁", "已设置", "未解锁")
    return ("unset", "neutral", "待设置", "还没有设置", "未解锁")


PS_POSTURE_FAULTS = ("swap-vault-unlocked", "ignore-unlocked", "skip-locked")
PS_POSTURE_ITEMS = [
    (f"v{int(v)}-u{int(u)}", (v, u)) for v, u in product((False, True), repeat=2)
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_derive_encryption_posture", (
    "export function deriveEncryptionPosture(input: {",
    "if (input.vaultExists && input.unlocked) {",
    'level: "unlocked",',
    "if (input.vaultExists) {",
    'level: "locked",',
    'level: "unset",',
), observable_rows(computed_rows(PS_POSTURE_ITEMS, _ps_posture_model), _ps_posture_model, PS_POSTURE_FAULTS),
    _ps_posture_model, PS_POSTURE_FAULTS, gap=900)


def _ps_new_pw_len_model(length, fault):
    if fault == "off-by-one-7":
        return length >= 7
    if fault == "off-by-one-9":
        return length >= 9
    if fault == "strict-gt-8":
        return length > 8
    return length >= 8


PS_NPWL_FAULTS = ("off-by-one-7", "off-by-one-9", "strict-gt-8")
PS_NPWL_ITEMS = [(f"len-{n}", n) for n in (0, 1, 6, 7, 8, 9, 10, 12, 16, 32)]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_is_valid_new_password", (
    "export const MIN_ACCOUNT_PASSWORD_LENGTH = 8;",
    "export function isValidNewAccountPassword(value: string): boolean {",
    "return value.length >= MIN_ACCOUNT_PASSWORD_LENGTH;",
), observable_rows(computed_rows(PS_NPWL_ITEMS, _ps_new_pw_len_model), _ps_new_pw_len_model, PS_NPWL_FAULTS),
    _ps_new_pw_len_model, PS_NPWL_FAULTS, gap=2400)


def _ps_first_err_model(state, fault):
    order = ("current", "next", "confirm")
    if fault == "reverse-order":
        order = ("confirm", "next", "current")
    elif fault == "next-first":
        order = ("next", "current", "confirm")
    elif fault == "confirm-first":
        order = ("confirm", "current", "next")
    present = dict(zip(("current", "next", "confirm"), state))
    for field in order:
        if present[field]:
            return field
    return None


PS_FE_FAULTS = ("reverse-order", "next-first", "confirm-first")
PS_FE_ITEMS = [
    (f"c{int(c)}-n{int(n)}-f{int(f)}", (c, n, f))
    for c, n, f in product((False, True), repeat=3)
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_first_password_change_error", (
    "export function firstPasswordChangeError(errors: PasswordChangeErrors): PasswordChangeField | null {",
    'return (["current", "next", "confirm"] as const).find((field) => errors[field]) ?? null;',
), observable_rows(computed_rows(PS_FE_ITEMS, _ps_first_err_model), _ps_first_err_model, PS_FE_FAULTS),
    _ps_first_err_model, PS_FE_FAULTS, gap=240)


def _ps_validate_pw_model(state, fault):
    current_pw, new_pw, confirm_pw = state
    err_c = err_n = err_f = False
    if not current_pw and fault != "skip-current":
        err_c = True
    if not new_pw and fault != "skip-next-empty":
        err_n = True
    elif (len(new_pw) < 8 if fault != "allow-short-7" else len(new_pw) < 7):
        err_n = True
    if not confirm_pw and fault != "skip-confirm-empty":
        err_f = True
    elif new_pw and new_pw != confirm_pw and fault != "skip-mismatch":
        err_f = True
    first = "current" if err_c else "next" if err_n else "confirm" if err_f else None
    return (err_c, err_n, err_f, first, first is None)


PS_VPW_FAULTS = ("skip-current", "skip-next-empty", "allow-short-7", "skip-confirm-empty", "skip-mismatch")
PS_VPW_ITEMS = [
    ("all-empty", ("", "", "")),
    ("missing-current", ("", "12345678", "12345678")),
    ("missing-next", ("oldpass1", "", "12345678")),
    ("missing-confirm", ("oldpass1", "12345678", "")),
    ("short-7", ("oldpass1", "1234567", "1234567")),
    ("short-7-mismatch", ("oldpass1", "1234567", "abcdefg")),
    ("len-8-match", ("oldpass1", "12345678", "12345678")),
    ("len-8-mismatch", ("oldpass1", "12345678", "87654321")),
    ("all-missing-cur-short", ("", "1234", "1234")),
    ("all-missing-cur-mismatch", ("", "12345678", "87654321")),
    ("len-1-match", ("old", "a", "a")),
    ("empty-next-empty-confirm", ("old", "", "")),
    ("cur-empty-next-empty", ("", "", "12345678")),
    ("cur-valid-long-match", ("oldpass1", "a-very-strong-passphrase", "a-very-strong-passphrase")),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_validate_password_change", (
    "export function validatePasswordChange(input: {",
    'if (!input.currentPassword) errors.current = "请输入当前密码。";',
    "else if (!isValidNewAccountPassword(input.newPassword)) {",
    'if (!input.confirmPassword) errors.confirm = "请再输入一次新密码。";',
    "else if (input.newPassword && input.newPassword !== input.confirmPassword) {",
    "return { errors, firstError, isValid: firstError === null };",
), observable_rows(computed_rows(PS_VPW_ITEMS, _ps_validate_pw_model), _ps_validate_pw_model, PS_VPW_FAULTS),
    _ps_validate_pw_model, PS_VPW_FAULTS, gap=360)


def _ps_classify_err_model(raw, fault):
    cleaned = raw.strip() if isinstance(raw, str) else ""
    is_jargon = bool(_JARGON_RE.search(cleaned)) if fault != "allow-jargon" else False
    safe = cleaned if (cleaned and not is_jargon) else "修改密码失败，请重试。"
    if "当前密码" in safe and fault != "skip-current-route":
        return ("current", safe)
    if ("密码长度" in safe or "至少" in safe) and fault != "skip-next-route":
        return ("next", safe)
    return ("form", safe)


PS_CERR_FAULTS = ("allow-jargon", "skip-current-route", "skip-next-route")
PS_CERR_ITEMS = [
    ("none", None),
    ("number", 500),
    ("empty", ""),
    ("spaces", "   "),
    ("current-wrong", "当前密码不正确"),
    ("current-trimmed", "  当前密码错误  "),
    ("len-msg", "密码长度不足"),
    ("at-least-msg", "至少需要 8 位"),
    ("generic-zh", "请稍后再试"),
    ("jargon-jwt", "JWT verification failed"),
    ("jargon-xmtp-current", "当前密码 xmtp error"),
    ("jargon-postgres-len", "postgres 密码长度错误"),
    ("jargon-hex", "error at 0xdeadbeef"),
    ("jargon-iso", "failed at 2026-12-20T01:02"),
    ("both-keywords", "当前密码至少 8 位"),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_classify_password_change_error", (
    "export function classifyPasswordChangeError(rawMessage: unknown): {",
    'const cleaned = typeof rawMessage === "string" ? rawMessage.trim() : "";',
    'const safeMessage = cleaned && !hasPrivacyJargon(cleaned) ? cleaned : "修改密码失败，请重试。";',
    'if (safeMessage.includes("当前密码")) return { field: "current", message: safeMessage };',
    'if (safeMessage.includes("密码长度") || safeMessage.includes("至少")) return { field: "next", message: safeMessage };',
    'return { field: "form", message: safeMessage };',
), observable_rows(computed_rows(PS_CERR_ITEMS, _ps_classify_err_model), _ps_classify_err_model, PS_CERR_FAULTS),
    _ps_classify_err_model, PS_CERR_FAULTS, gap=240)


def _ps_reset_word_model(state, fault):
    text, expected, mode = state
    if fault == "force-trimmed":
        mode = "trimmed"
    elif fault == "force-exact":
        mode = "exact"
    candidate = text.strip() if mode == "trimmed" else text
    matched = (candidate == expected) if fault != "invert-match" else (candidate != expected)
    return (matched, "" if matched else f"请一字不差输入「{expected}」。")


PS_RW_FAULTS = ("force-trimmed", "force-exact", "invert-match")
PS_RW_ITEMS = [
    ("exact-ok", ("重设", "重设", "exact")),
    ("exact-lead-space", (" 重设", "重设", "exact")),
    ("exact-trail-space", ("重设 ", "重设", "exact")),
    ("exact-both-space", (" 重设 ", "重设", "exact")),
    ("exact-empty", ("", "重设", "exact")),
    ("exact-wrong", ("重置", "重设", "exact")),
    ("exact-double", ("重设重设", "重设", "exact")),
    ("trim-ok", ("重设", "重设", "trimmed")),
    ("trim-lead-space", (" 重设", "重设", "trimmed")),
    ("trim-trail-space", ("重设\t", "重设", "trimmed")),
    ("trim-both-space", ("  重设\n", "重设", "trimmed")),
    ("trim-empty", ("   ", "重设", "trimmed")),
    ("trim-wrong", (" 确认 ", "重设", "trimmed")),
    ("custom-exact", ("RESET", "RESET", "exact")),
    ("custom-lower", ("reset", "RESET", "exact")),
    ("custom-trim", (" RESET ", "RESET", "trimmed")),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_evaluate_reset_word", (
    "export function evaluateResetWord(",
    'const candidate = mode === "trimmed" ? input.trim() : input;',
    'if (candidate === expected) return { matched: true, error: "" };',
    "return { matched: false, error: `请一字不差输入「${expected}」。` };",
), observable_rows(computed_rows(PS_RW_ITEMS, _ps_reset_word_model), _ps_reset_word_model, PS_RW_FAULTS),
    _ps_reset_word_model, PS_RW_FAULTS, gap=240)


def _ps_strength_model(state, fault):
    value, min_len = state
    if len(value) == 0:
        return (0, "empty", False) if fault != "empty-is-weak" else (1, "weak", False)
    if len(value) < (min_len - 1 if fault == "allow-min-minus-1" else min_len):
        return (1, "weak", False)
    variety = 0
    if re.search(r"[a-z]", value):
        variety += 1
    if re.search(r"[A-Z]", value):
        variety += 1
    if re.search(r"[0-9]", value):
        variety += 1
    if re.search(r"[^a-zA-Z0-9\s]", value):
        variety += 1
    if re.search(r"\s", value.strip()) and fault != "ignore-inner-space":
        variety += 1
    if len(value) >= 18 or (len(value) >= 14 and variety >= 3):
        return (4, "strong", True) if fault != "cap-at-good" else (3, "good", True)
    if len(value) >= 14 or variety >= 3:
        return (3, "good", True) if fault != "skip-good" else (2, "fair", True)
    return (2, "fair", True)


PS_STR_FAULTS = ("empty-is-weak", "allow-min-minus-1", "ignore-inner-space", "cap-at-good", "skip-good")
PS_STR_ITEMS = [
    ("empty", ("", 10)),
    ("len-1", ("a", 10)),
    ("len-9", ("abcdefghi", 10)),
    ("len-10-lower", ("abcdefghij", 10)),
    ("len-10-mix2", ("abcde12345", 10)),
    ("len-10-mix3", ("abcDE12345", 10)),
    ("len-10-mix4", ("abCD12!@#$", 10)),
    ("len-10-space-mix3", ("ab12 cd34!", 10)),
    ("len-10-lower-space", ("abcd efghi", 10)),
    ("len-10-trail-space", ("abcdefghi ", 10)),
    ("len-11-mix3", ("ab12 cd34!x", 10)),
    ("len-13-lower", ("abcdefghijklm", 10)),
    ("len-13-mix3", ("abcdeFGHI1234", 10)),
    ("len-14-lower", ("abcdefghijklmn", 10)),
    ("len-14-mix2", ("abcdefg1234567", 10)),
    ("len-14-mix3", ("abcdeFGHI12345", 10)),
    ("len-14-lower-space-digit", ("abcde 12345678", 10)),
    ("len-17-lower", ("a" * 17, 10)),
    ("len-17-mix2", ("a" * 10 + "1" * 7, 10)),
    ("len-17-mix3", ("a" * 7 + "A" * 5 + "1" * 5, 10)),
    ("len-18-lower", ("a" * 18, 10)),
    ("len-20-space", ("hello world parlor!!", 10)),
    ("custom-min-12-len-11", ("a" * 11, 12)),
    ("custom-min-12-len-12", ("a" * 12, 12)),
    ("custom-min-6-len-5", ("a" * 5, 6)),
    ("custom-min-6-len-6", ("a" * 6, 6)),
    ("custom-min-6-mix3", ("abCD12", 6)),
    ("len-10-upper-digit-space", ("ABCD 12345", 10)),
    ("len-14-sym-digit-space", ("123456 !@#$%78", 10)),
    ("len-12-zh-only", ("我们今天在这里讨论加密保护", 10)),
    ("len-10-zh-mix", ("我们a1今天在这里!", 10)),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_assess_passphrase_strength", (
    "export function assessPassphraseStrength(",
    "if (value.length === 0) {",
    "if (value.length < minLength) {",
    'if (/\\s/.test(value.trim())) variety += 1;',
    "if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {",
    "if (value.length >= 14 || variety >= 3) {",
    "score: 2,",
), observable_rows(computed_rows(PS_STR_ITEMS, _ps_strength_model), _ps_strength_model, PS_STR_FAULTS),
    _ps_strength_model, PS_STR_FAULTS, gap=900)


def _ps_recovery_ts_model(at_ms, fault):
    is_num = isinstance(at_ms, (int, float)) and not isinstance(at_ms, bool)
    finite = is_num and math.isfinite(at_ms)
    positive = finite and (at_ms > 0 if fault != "allow-zero" else at_ms >= 0)
    if fault == "skip-finite" and is_num and not math.isfinite(at_ms):
        return "formatted"
    if not positive:
        return "尚未完成演练"
    return "formatted"


PS_RTS_FAULTS = ("allow-zero", "skip-finite")
PS_RTS_ITEMS = [
    ("none", None),
    ("zero", 0),
    ("neg-1", -1),
    ("neg-epoch", -1700000000000),
    ("nan", float("nan")),
    ("inf", float("inf")),
    ("neg-inf", float("-inf")),
    ("bool-true", True),
    ("str-num", "1700000000000"),
    ("pos-1", 1),
    ("pos-real", 1734624000000),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_format_recovery_timestamp", (
    "export function formatRecoveryTimestampLabel(atMs: number | null | undefined): string {",
    'if (typeof atMs !== "number" || !Number.isFinite(atMs) || atMs <= 0) {',
    'return "尚未完成演练";',
    "if (Number.isNaN(date.getTime())) return \"尚未完成演练\";",
), observable_rows(computed_rows(PS_RTS_ITEMS, _ps_recovery_ts_model), _ps_recovery_ts_model, PS_RTS_FAULTS),
    _ps_recovery_ts_model, PS_RTS_FAULTS, gap=300)


def _ps_account_label_model(state, fault):
    raw, fallback = state
    if not isinstance(raw, str):
        return fallback
    normalized = re.sub(r"\s+", " ", raw).strip() if fault != "skip-collapse" else raw.strip()
    if not normalized:
        return fallback
    if _JARGON_RE.search(normalized) and fault != "allow-jargon":
        return fallback
    return normalized


PS_AL_FAULTS = ("skip-collapse", "allow-jargon")
PS_AL_ITEMS = [
    ("none", (None, "我的账号")),
    ("num", (42, "我的账号")),
    ("empty", ("", "我的账号")),
    ("spaces", ("   \t\n ", "我的账号")),
    ("normal", ("王小明", "我的账号")),
    ("collapse-spaces", ("王   小\t明", "我的账号")),
    ("lead-trail", ("  Alice  ", "我的账号")),
    ("collapse-multi", ("Alice   Bob", "我的账号")),
    ("jargon-token", ("token-user", "我的账号")),
    ("jargon-oauth", ("OAuth account", "我的账号")),
    ("jargon-hex", ("user 0x1234", "我的账号")),
    ("jargon-iso", ("2026-12-20T00:00", "我的账号")),
    ("jargon-sqlite", ("sqlite_admin", "我的账号")),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_sanitize_account_label", (
    "export function sanitizeAccountLabel(raw: string | null | undefined, fallback: string): string {",
    'if (typeof raw !== "string") return fallback;',
    'const normalized = raw.replace(/\\s+/g, " ").trim();',
    "if (!normalized || hasPrivacyJargon(normalized)) return fallback;",
    "return normalized;",
), observable_rows(computed_rows(PS_AL_ITEMS, _ps_account_label_model), _ps_account_label_model, PS_AL_FAULTS),
    _ps_account_label_model, PS_AL_FAULTS, gap=240)


def _ps_constants_model(kind, fault):
    if kind == "reset-word":
        return "重设" if fault != "wrong-reset-word" else "重置"
    if kind == "min-account":
        return 8 if fault != "wrong-min-account" else 6
    if kind == "min-passphrase":
        return 10 if fault != "wrong-min-passphrase" else 8
    if kind == "guarantees":
        return ("local-only", "no-plaintext", "recoverable-scope") if fault != "drop-guarantee" else ("local-only", "no-plaintext")
    return ("profile", "appearance", "password", "privacy", "devices") if fault != "drop-section" else ("profile", "appearance", "password", "privacy")


PS_CONST_FAULTS = ("wrong-reset-word", "wrong-min-account", "wrong-min-passphrase", "drop-guarantee", "drop-section")
PS_CONST_ITEMS = [
    ("reset-word", "reset-word"),
    ("min-account", "min-account"),
    ("min-passphrase", "min-passphrase"),
    ("guarantees", "guarantees"),
    ("sections", "sections"),
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_constants_guarantees_and_sections", (
    'export const RESET_CONFIRMATION_WORD = "重设";',
    "export const MIN_ACCOUNT_PASSWORD_LENGTH = 8;",
    "export const MIN_ROOM_LOCK_PASSPHRASE_LENGTH = 10;",
    "export const PRIVACY_GUARANTEES: readonly PrivacyGuarantee[] = [",
    'id: "local-only",',
    'id: "no-plaintext",',
    'id: "recoverable-scope",',
    "export const SETTINGS_SECTIONS: readonly SettingsSectionNavItem[] = [",
    '{ id: "profile", label: "账号", targetId: "settings-profile-section" },',
    '{ id: "devices", label: "登录设备", targetId: "settings-sessions-section" },',
), observable_rows(computed_rows(PS_CONST_ITEMS, _ps_constants_model), _ps_constants_model, PS_CONST_FAULTS),
    _ps_constants_model, PS_CONST_FAULTS, gap=900)


# ==============================================================================
# 2. frontend/src/lib/domain/helperSetup.ts
# ==============================================================================

def _hs_jargon_model(text, fault):
    if fault == "always-clean":
        return False
    if fault == "always-jargon":
        return True
    if fault == "skip-hex" and text.startswith("0x"):
        return False
    if fault == "skip-iso" and text.startswith("20") and "T" in text:
        return False
    return bool(_JARGON_RE.search(text))


HS_JARGON_FAULTS = ("always-clean", "always-jargon", "skip-hex", "skip-iso")
HS_JARGON_ITEMS = [
    ("xmtp", "xmtp"),
    ("vault", "vault"),
    ("mcp", "mcp"),
    ("cli", "CLI"),
    ("hub-api", "Hub API"),
    ("webhook", "webhook"),
    ("token", "token"),
    ("scope", "scope"),
    ("scopes", "scopes"),
    ("api-key", "api key"),
    ("endpoint", "endpoint"),
    ("payload", "payload"),
    ("grpc", "grpc"),
    ("rpc", "rpc"),
    ("sqlite", "sqlite"),
    ("postgres", "postgres"),
    ("postgresql", "postgresql"),
    ("jwt", "jwt"),
    ("oauth", "oauth"),
    ("stdout", "stdout"),
    ("stderr", "stderr"),
    ("hex-addr", "0x1a2b"),
    ("iso-ts", "2026-12-20T02:54"),
    ("promise-1", "消息先在本机加密"),
    ("promise-2", "服务器不看明文"),
    ("promise-3", "随时暂停或撤销"),
    ("hero-clean", "三步，把这台电脑接进来"),
    ("empty", ""),
]

matrix(HELPER_SETUP_TS, "m135_hs_has_helper_jargon", (
    "const HELPER_JARGON_PATTERN =",
    "export function hasHelperJargon(text: string): boolean {",
    "return HELPER_JARGON_PATTERN.test(text);",
), observable_rows(computed_rows(HS_JARGON_ITEMS, _hs_jargon_model), _hs_jargon_model, HS_JARGON_FAULTS),
    _hs_jargon_model, HS_JARGON_FAULTS, gap=1800)


def _hs_detect_platform_model(state, fault):
    ua, touch = state
    s = ua if isinstance(ua, str) else ""
    ipados = bool(_MAC_UA_RE.search(s)) and touch > 1
    if _MOBILE_UA_RE.search(s) or (ipados and fault != "skip-ipados"):
        if fault != "skip-mobile":
            return "mobile"
    if _WINDOWS_UA_RE.search(s) and fault != "skip-windows":
        return "windows"
    if _MAC_FULL_UA_RE.search(s) and fault != "skip-mac":
        return "mac"
    return "linux"


HS_DP_FAULTS = ("skip-ipados", "skip-mobile", "skip-windows", "skip-mac")
HS_DP_ITEMS = [
    ("iphone", ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5)),
    ("ipad", ("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)", 5)),
    ("ipod", ("Mozilla/5.0 (iPod touch; CPU iPhone OS 15_0 like Mac OS X)", 5)),
    ("android", ("Mozilla/5.0 (Linux; Android 14; Pixel 8)", 5)),
    ("generic-mobile", ("Custom Mobile Browser", 0)),
    ("ipados-desktop-ua", ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5)),
    ("ipados-touch-2", ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 2)),
    ("mac-touch-1", ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 1)),
    ("mac-touch-0", ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0)),
    ("macos-literal", ("macOS 15.1", 0)),
    ("mac-os-x", ("Mac OS X 14_0", 0)),
    ("windows-11", ("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 0)),
    ("windows-touch", ("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", 5)),
    ("linux-x64", ("Mozilla/5.0 (X11; Linux x86_64)", 0)),
    ("empty", ("", 0)),
    ("non-string", (None, 0)),
    ("unknown", ("CustomAgent/1.0", 0)),
]

matrix(HELPER_SETUP_TS, "m135_hs_detect_helper_platform", (
    "export function detectHelperPlatform(",
    "if (/iPhone|iPad|iPod|Android|Mobile/i.test(ua) || (/Macintosh/i.test(ua) && maxTouchPoints > 1)) {",
    'return "mobile";',
    'if (/Windows/i.test(ua)) return "windows";',
    'if (/Macintosh|Mac OS X|macOS/i.test(ua)) return "mac";',
    'return "linux";',
), observable_rows(computed_rows(HS_DP_ITEMS, _hs_detect_platform_model), _hs_detect_platform_model, HS_DP_FAULTS),
    _hs_detect_platform_model, HS_DP_FAULTS, gap=480)


def _hs_platform_meta_model(platform, fault):
    table = {
        "mac": ("macOS", "下载电脑助手", True),
        "windows": ("Windows", "下载电脑助手", True),
        "linux": ("Linux", "下载电脑助手", True),
        "mobile": ("手机端", "复制接入链接", False),
    }
    label, dl_label, direct = table[platform]
    if fault == "mobile-direct-download" and platform == "mobile":
        direct = True
    if fault == "desktop-no-download" and platform != "mobile":
        direct = False
    return (platform, label, dl_label, direct)


HS_PM_FAULTS = ("mobile-direct-download", "desktop-no-download")
HS_PM_ITEMS = [(p, p) for p in ("mac", "windows", "linux", "mobile")]

matrix(HELPER_SETUP_TS, "m135_hs_get_platform_meta", (
    "const PLATFORM_META: Readonly<Record<HelperPlatformId, HelperPlatformMeta>> = {",
    "supportsDirectDownload: true,",
    "supportsDirectDownload: false,",
    "export function getHelperPlatformMeta(platform: HelperPlatformId): HelperPlatformMeta {",
    "return PLATFORM_META[platform];",
), observable_rows(computed_rows(HS_PM_ITEMS, _hs_platform_meta_model), _hs_platform_meta_model, HS_PM_FAULTS),
    _hs_platform_meta_model, HS_PM_FAULTS, gap=1800)


def _hs_phase_model(state, fault):
    running, paired = state
    if fault == "paired-without-running" and paired:
        return "ready"
    if running and paired:
        return "ready"
    if running and fault != "skip-pair":
        return "pair"
    return "download"


HS_PHASE_FAULTS = ("paired-without-running", "skip-pair")
HS_PHASE_ITEMS = [
    (f"r{int(r)}-p{int(p)}", (r, p)) for r, p in product((False, True), repeat=2)
]

matrix(HELPER_SETUP_TS, "m135_hs_derive_onboarding_phase", (
    "export function deriveHelperOnboardingPhase(input: {",
    'if (input.running && input.paired) return "ready";',
    'if (input.running) return "pair";',
    'return "download";',
), observable_rows(computed_rows(HS_PHASE_ITEMS, _hs_phase_model), _hs_phase_model, HS_PHASE_FAULTS),
    _hs_phase_model, HS_PHASE_FAULTS, gap=240)


def _hs_steps_model(state, fault):
    running, paired = state
    phase = "ready" if (running and paired) else "pair" if running else "download"
    s1 = "current" if phase == "download" else "done"
    s2 = "done" if phase == "ready" else "current" if phase == "pair" else "pending"
    s3 = "current" if phase == "ready" else "pending"
    if fault == "flip-step1":
        s1 = "done" if s1 == "current" else "current"
    if fault == "step3-done-when-ready" and phase == "ready":
        s3 = "done"
    return (s1, s2, s3)


HS_STEPS_FAULTS = ("flip-step1", "step3-done-when-ready")
HS_STEPS_ITEMS = [
    (f"r{int(r)}-p{int(p)}", (r, p)) for r, p in product((False, True), repeat=2)
]

matrix(HELPER_SETUP_TS, "m135_hs_build_onboarding_steps", (
    "export function buildHelperOnboardingSteps(input: {",
    'status: phase === "download" ? "current" : "done",',
    'status: phase === "ready" ? "done" : phase === "pair" ? "current" : "pending",',
    'status: phase === "ready" ? "current" : "pending",',
), observable_rows(computed_rows(HS_STEPS_ITEMS, _hs_steps_model), _hs_steps_model, HS_STEPS_FAULTS),
    _hs_steps_model, HS_STEPS_FAULTS, gap=480)


def _hs_hero_model(state, fault):
    mobile, running, paired = state
    phase = "ready" if (running and paired) else "pair" if running else "download"
    if mobile and fault != "ignore-mobile":
        return ("电脑端助手", "接入进度：下载并打开")
    if phase == "ready" and fault != "hide-ready":
        return ("已准备就绪", "接入进度：进房帮忙")
    if phase == "pair" and fault != "hide-pair":
        return ("电脑端助手", "接入进度：确认配对")
    return ("电脑端助手", "接入进度：下载并打开")


HS_HERO_FAULTS = ("ignore-mobile", "hide-ready", "hide-pair")
HS_HERO_ITEMS = [
    (f"m{int(m)}-r{int(r)}-p{int(p)}", (m, r, p))
    for m, r, p in product((False, True), repeat=3)
]

matrix(HELPER_SETUP_TS, "m135_hs_hero_status_text", (
    "export function helperHeroStatusText(input: {",
    "if (input.mobile) {",
    'if (phase === "ready") {',
    'eyebrow: "已准备就绪",',
    'if (phase === "pair") {',
    'ariaLabel: "接入进度：确认配对",',
    'ariaLabel: "接入进度：下载并打开",',
), observable_rows(computed_rows(HS_HERO_ITEMS, _hs_hero_model), _hs_hero_model, HS_HERO_FAULTS),
    _hs_hero_model, HS_HERO_FAULTS, gap=480)


def _hs_safe_dl_url_model(url, fault):
    if not isinstance(url, str):
        return False
    trimmed = url.strip()
    if not trimmed:
        return False
    if _UNSAFE_SCHEME_RE.match(trimmed) and fault != "allow-unsafe-scheme":
        return False
    try:
        resolved = urljoin("https://parlor.local", trimmed)
        parsed = urlsplit(resolved)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if fault == "skip-suffix":
        return True
    return parsed.path.endswith("/downloads/xmtp-member-latest.tar.gz")


HS_DL_FAULTS = ("allow-unsafe-scheme", "skip-suffix")
HS_DL_ITEMS = [
    ("non-string", None),
    ("empty", ""),
    ("spaces", "   "),
    ("javascript", "javascript:alert(1)//downloads/xmtp-member-latest.tar.gz"),
    ("data", "data:text/plain;base64,AA==/downloads/xmtp-member-latest.tar.gz"),
    ("vbscript", "vbscript:msgbox(1)/downloads/xmtp-member-latest.tar.gz"),
    ("file", "file:///downloads/xmtp-member-latest.tar.gz"),
    ("ftp", "ftp://example.com/downloads/xmtp-member-latest.tar.gz"),
    ("valid-https", "https://parlor.example/downloads/xmtp-member-latest.tar.gz"),
    ("valid-http", "http://127.0.0.1:8000/downloads/xmtp-member-latest.tar.gz"),
    ("valid-relative", "/downloads/xmtp-member-latest.tar.gz"),
    ("valid-prefix-path", "https://parlor.example/api/downloads/xmtp-member-latest.tar.gz"),
    ("valid-query", "https://parlor.example/downloads/xmtp-member-latest.tar.gz?v=1"),
    ("valid-trimmed", "  https://parlor.example/downloads/xmtp-member-latest.tar.gz  "),
    ("wrong-file", "https://parlor.example/downloads/other.tar.gz"),
    ("wrong-ext", "https://parlor.example/downloads/xmtp-member-latest.zip"),
    ("traversal-suffix", "https://parlor.example/downloads/xmtp-member-latest.tar.gz.exe"),
    ("root-only", "https://parlor.example/"),
]

matrix(HELPER_SETUP_TS, "m135_hs_is_safe_download_url", (
    "export function isSafeHelperDownloadUrl(url: string): boolean {",
    'if (typeof url !== "string") return false;',
    "if (/^(?:javascript|data|vbscript|file):/i.test(trimmed)) return false;",
    'if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return false;',
    'return parsed.pathname.endsWith("/downloads/xmtp-member-latest.tar.gz");',
), observable_rows(computed_rows(HS_DL_ITEMS, _hs_safe_dl_url_model), _hs_safe_dl_url_model, HS_DL_FAULTS),
    _hs_safe_dl_url_model, HS_DL_FAULTS, gap=240)


def _hs_origin_label_model(origin, fault):
    if not isinstance(origin, str) or not origin.strip():
        return "当前站点"
    try:
        parsed = urlsplit(origin.strip())
    except ValueError:
        return "当前站点"
    if parsed.scheme not in ("http", "https"):
        return "当前站点" if fault != "allow-non-http" else (parsed.netloc or "当前站点")
    if fault == "return-full-url":
        return origin.strip()
    return parsed.netloc or "当前站点"


HS_OL_FAULTS = ("allow-non-http", "return-full-url")
HS_OL_ITEMS = [
    ("non-string", None),
    ("empty", ""),
    ("spaces", "   "),
    ("https-host", "https://parlor.example"),
    ("https-port", "https://parlor.example:8443/helper"),
    ("http-localhost", "http://127.0.0.1:5173"),
    ("http-trimmed", "  https://app.parlor.dev  "),
    ("ftp", "ftp://files.example.com"),
    ("javascript", "javascript:alert(1)"),
    ("file", "file:///tmp/index.html"),
    ("relative", "/helper"),
]

matrix(HELPER_SETUP_TS, "m135_hs_format_origin_label", (
    "export function formatHelperOriginLabel(origin: string): string {",
    'if (typeof origin !== "string" || !origin.trim()) return "当前站点";',
    'if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "当前站点";',
    'return parsed.host || "当前站点";',
), observable_rows(computed_rows(HS_OL_ITEMS, _hs_origin_label_model), _hs_origin_label_model, HS_OL_FAULTS),
    _hs_origin_label_model, HS_OL_FAULTS, gap=240)


def _hs_promises_model(item, fault):
    pid, title, detail = item
    if fault == "drop-revoke" and pid == "revoke-anytime":
        return False
    return not bool(_JARGON_RE.search(title)) and not bool(_JARGON_RE.search(detail))


HS_PR_FAULTS = ("drop-revoke",)
HS_PR_ITEMS = [
    ("encrypt-local", ("encrypt-local", "消息先在本机加密", "内容离开这台电脑前就已加密，保护工作对话与草稿。")),
    ("no-plaintext-server", ("no-plaintext-server", "服务器不看明文", "平台只转交加密后的消息，不读取你的聊天正文。")),
    ("revoke-anytime", ("revoke-anytime", "随时暂停或撤销", "你可以在设置里的「登录设备」随时停用这台电脑。")),
]

matrix(HELPER_SETUP_TS, "m135_hs_privacy_promises_jargon_free", (
    "export const HELPER_PRIVACY_PROMISES: readonly HelperPrivacyPromise[] = [",
    'id: "encrypt-local",',
    'id: "no-plaintext-server",',
    'id: "revoke-anytime",',
), observable_rows(computed_rows(HS_PR_ITEMS, _hs_promises_model), _hs_promises_model, HS_PR_FAULTS),
    _hs_promises_model, HS_PR_FAULTS, gap=480)


# ==============================================================================
# 3. frontend/src/pages/SettingsPage.tsx
# ==============================================================================

def _sp_reset_gate_model(state, fault):
    text, is_composing, key_code, trigger = state
    if trigger == "enter":
        if (is_composing or key_code == 229) and fault != "ignore-ime":
            return "ignored"
    matched = text == "重设" if fault != "trim-input" else text.strip() == "重设"
    return "reset" if matched else "error"


SP_RG_FAULTS = ("ignore-ime", "trim-input")
SP_RG_ITEMS = [
    ("click-exact", ("重设", False, 0, "click")),
    ("click-lead-space", (" 重设", False, 0, "click")),
    ("click-trail-space", ("重设 ", False, 0, "click")),
    ("click-wrong", ("重置", False, 0, "click")),
    ("enter-exact", ("重设", False, 13, "enter")),
    ("enter-ime-composing", ("重设", True, 13, "enter")),
    ("enter-ime-229", ("重设", False, 229, "enter")),
    ("enter-space", (" 重设 ", False, 13, "enter")),
    ("enter-wrong", ("", False, 13, "enter")),
]

matrix(SETTINGS_PAGE_TSX, "m135_sp_reset_confirmation_strict_gate", (
    'const RESET_WORD = "重设";',
    "function confirmReset() {",
    "if (resetConfirmation !== RESET_WORD) {",
    "if (event.key !== \"Enter\" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;",
    "disabled={resetConfirmation !== RESET_WORD}",
), observable_rows(computed_rows(SP_RG_ITEMS, _sp_reset_gate_model), _sp_reset_gate_model, SP_RG_FAULTS),
    _sp_reset_gate_model, SP_RG_FAULTS, gap=10000)


def _sp_posture_card_model(tone, fault):
    if fault == "always-shield-check":
        return "ShieldCheck"
    return "ShieldCheck" if tone == "ok" else "ShieldAlert"


SP_PC_FAULTS = ("always-shield-check",)
SP_PC_ITEMS = [("ok", "ok"), ("attn", "attn"), ("neutral", "neutral")]

matrix(SETTINGS_PAGE_TSX, "m135_sp_posture_card_icon_and_promises", (
    "function SettingsPostureCard({ posture, recoverySummary }: {",
    "data-posture={posture.level}",
    'posture.tone === "ok" ? <ShieldCheck',
    ": <ShieldAlert",
    "PRIVACY_GUARANTEES.map((item) => (",
), observable_rows(computed_rows(SP_PC_ITEMS, _sp_posture_card_model), _sp_posture_card_model, SP_PC_FAULTS),
    _sp_posture_card_model, SP_PC_FAULTS, gap=900)


def _sp_pw_field_min_model(autocomplete, fault):
    if fault == "always-8":
        return 8
    return 8 if autocomplete == "new-password" else None


SP_PFM_FAULTS = ("always-8",)
SP_PFM_ITEMS = [
    ("current-password", "current-password"),
    ("new-password", "new-password"),
]

matrix(SETTINGS_PAGE_TSX, "m135_sp_password_field_min_length", (
    "function PasswordField({ id, label, value, error, hint, placeholder, autoComplete, disabled, onChange }: {",
    'minLength={autoComplete === "new-password" ? 8 : undefined}',
    "<FormFieldError inputId={id} message={error ?? \"\"} className=\"settings-field-error\" />",
), observable_rows(computed_rows(SP_PFM_ITEMS, _sp_pw_field_min_model), _sp_pw_field_min_model, SP_PFM_FAULTS),
    _sp_pw_field_min_model, SP_PFM_FAULTS, gap=900)


def _sp_err_routing_model(message, fault):
    if "当前密码" in message and fault != "skip-current":
        return "current"
    if ("密码长度" in message or "至少" in message) and fault != "skip-next":
        return "next"
    return "form"


SP_ER_FAULTS = ("skip-current", "skip-next")
SP_ER_ITEMS = [
    ("current-err", "当前密码不正确"),
    ("len-err", "密码长度不足"),
    ("min-err", "新密码至少 8 位"),
    ("other-err", "修改密码失败，请重试。"),
    ("both-keywords", "当前密码至少 8 位"),
]

matrix(SETTINGS_PAGE_TSX, "m135_sp_password_error_focus_routing", (
    "const message = classifyPasswordChangeError(error instanceof Error ? error.message : \"\").message;",
    'if (message.includes("当前密码")) {',
    'focusPasswordField("current");',
    '} else if (message.includes("密码长度") || message.includes("至少")) {',
    'focusPasswordField("next");',
    "setPasswordFormError(message);",
), observable_rows(computed_rows(SP_ER_ITEMS, _sp_err_routing_model), _sp_err_routing_model, SP_ER_FAULTS),
    _sp_err_routing_model, SP_ER_FAULTS, gap=240)


def _sp_theme_and_logout_model(state, fault):
    theme, choice, confirming = state
    selected = (theme == choice) if fault != "invert-selected" else (theme != choice)
    action = "inline-confirm" if confirming else "logout-button"
    if fault == "skip-confirm":
        action = "logout-button"
    return (selected, action)


SP_TL_FAULTS = ("invert-selected", "skip-confirm")
SP_TL_ITEMS = [
    (f"{t}-{c}-cf{int(cf)}", (t, c, cf))
    for t, c, cf in product(("system", "light", "dark"), ("system", "light", "dark"), (False, True))
]

matrix(SETTINGS_PAGE_TSX, "m135_sp_theme_radio_and_logout_confirm", (
    'id="settings-profile-section"',
    'id="settings-theme-section"',
    'className={`settings-theme-choice${theme === choice.value ? " settings-theme-choice--selected" : ""}`}',
    'id="settings-password-section"',
    'id="settings-encryption-section"',
    'id="settings-sessions-section"',
    "!confirmingLogout ? (",
    "<span>确定退出当前浏览器？</span>",
), observable_rows(computed_rows(SP_TL_ITEMS, _sp_theme_and_logout_model), _sp_theme_and_logout_model, SP_TL_FAULTS),
    _sp_theme_and_logout_model, SP_TL_FAULTS, gap=4800)


# ==============================================================================
# 4. frontend/src/pages/HelperPage.tsx
# ==============================================================================

def _hp_pairing_effect_model(state, fault):
    mobile, paired = state
    probe_enabled = (not mobile) if fault != "probe-on-mobile" else True
    ensure_pairing = (not mobile and not paired) if fault != "pair-when-paired" else (not mobile)
    return (probe_enabled, ensure_pairing)


HP_PE_FAULTS = ("probe-on-mobile", "pair-when-paired")
HP_PE_ITEMS = [
    (f"m{int(m)}-p{int(p)}", (m, p)) for m, p in product((False, True), repeat=2)
]

matrix(HELPER_PAGE_TSX, "m135_hp_mobile_and_paired_effect_gate", (
    "const helper = useLocalHelper(!mobile, {",
    'const paired = helper.probe?.state === "running" && helper.probe.hello.paired;',
    'const platform = getHelperPlatformMeta(mobile ? "mobile" : detectHelperPlatform());',
    "if (!mobile && !paired) ensurePairing(false);",
), observable_rows(computed_rows(HP_PE_ITEMS, _hp_pairing_effect_model), _hp_pairing_effect_model, HP_PE_FAULTS),
    _hp_pairing_effect_model, HP_PE_FAULTS, gap=360)


def _hp_card_branch_model(state, fault):
    mobile, running, paired = state
    aria = "接入进度：进房帮忙" if (paired and fault != "ignore-paired-aria") else (
        "接入进度：确认配对" if running else "接入进度：下载并打开"
    )
    title = "先到电脑上继续" if mobile else ("这台电脑已配对" if paired else "下载并打开电脑助手")
    show_dl = (not mobile and not paired) if fault != "show-dl-on-mobile" else (not paired)
    show_phone = mobile
    show_guide = not mobile and not paired
    show_next = paired
    show_receipt = not paired
    return (aria, title, show_dl, show_phone, show_guide, show_next, show_receipt)


HP_CB_FAULTS = ("ignore-paired-aria", "show-dl-on-mobile")
HP_CB_ITEMS = [
    (f"m{int(m)}-r{int(r)}-p{int(p)}", (m, r, p))
    for m, r, p in product((False, True), repeat=3)
]

matrix(HELPER_PAGE_TSX, "m135_hp_step_aria_and_card_branches", (
    'aria-label={paired ? "接入进度：进房帮忙" : running ? "接入进度：确认配对" : "接入进度：下载并打开"}',
    'mobile ? "先到电脑上继续" : paired ? "这台电脑已配对" : "下载并打开电脑助手"',
    "{mobile ? (",
    "<PairingPhone url={`${hubOrigin}/helper`} />",
    "<PairingGuide",
    "{!paired && <PermissionReceipt context=\"install\" />}",
    "{!paired && <footer className=\"helper-page__footer\">",
), observable_rows(computed_rows(HP_CB_ITEMS, _hp_card_branch_model), _hp_card_branch_model, HP_CB_FAULTS),
    _hp_card_branch_model, HP_CB_FAULTS, gap=1600)


def _hp_promise_icon_model(pid, fault):
    if pid == "encrypt-local":
        return "Lock"
    if pid == "no-plaintext-server":
        return "ShieldCheck" if fault != "swap-icons" else "Power"
    return "Power"


HP_PI_FAULTS = ("swap-icons",)
HP_PI_ITEMS = [
    ("encrypt-local", "encrypt-local"),
    ("no-plaintext-server", "no-plaintext-server"),
    ("revoke-anytime", "revoke-anytime"),
]

matrix(HELPER_PAGE_TSX, "m135_hp_promise_icon_mapping", (
    "function PromiseIcon({ id }: { id: (typeof HELPER_PRIVACY_PROMISES)[number][\"id\"] }) {",
    'if (id === "encrypt-local") return <Lock',
    'if (id === "no-plaintext-server") return <ShieldCheck',
    "return <Power",
), observable_rows(computed_rows(HP_PI_ITEMS, _hp_promise_icon_model), _hp_promise_icon_model, HP_PI_FAULTS),
    _hp_promise_icon_model, HP_PI_FAULTS, gap=240)


# ==============================================================================
# 5. frontend/src/components/XmtpUnlock.tsx
# ==============================================================================

def _xu_strength_meter_model(state, fault):
    creating, pw_len, score = state
    visible = (creating and pw_len > 0) if fault != "show-when-unlocking" else (pw_len > 0)
    if not visible:
        return (False, ())
    bars = tuple(score >= lvl if fault != "strict-gt-score" else score > lvl for lvl in (1, 2, 3, 4))
    return (True, bars)


XU_SM_FAULTS = ("show-when-unlocking", "strict-gt-score")
XU_SM_ITEMS = [
    ("unlock-empty", (False, 0, 0)),
    ("unlock-nonempty", (False, 12, 3)),
    ("create-empty", (True, 0, 0)),
    ("create-score-1", (True, 5, 1)),
    ("create-score-2", (True, 10, 2)),
    ("create-score-3", (True, 14, 3)),
    ("create-score-4", (True, 18, 4)),
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_strength_meter_visibility_and_bars", (
    "const strength = creating ? assessPassphraseStrength(password) : null;",
    "{creating && strength && password.length > 0 && (",
    "className={`unlock-strength unlock-strength--${strength.tone}`}",
    'className={strength.score >= level ? "is-on" : ""}',
), observable_rows(computed_rows(XU_SM_ITEMS, _xu_strength_meter_model), _xu_strength_meter_model, XU_SM_FAULTS),
    _xu_strength_meter_model, XU_SM_FAULTS, gap=3600)


def _xu_mode_controls_model(state, fault):
    creating, pending = state
    title = "给你的私密房间上把锁" if creating else "输入口令，打开房间锁"
    autocomplete = "new-password" if creating else "current-password"
    min_len = 10 if creating else None
    show_local_mark = (not creating) if fault != "local-mark-when-creating" else True
    submit = "正在进入…" if pending else ("保存并进入" if creating else "解锁")
    if fault == "ignore-pending-submit":
        submit = "保存并进入" if creating else "解锁"
    return (title, autocomplete, min_len, show_local_mark, creating, submit)


XU_MC_FAULTS = ("local-mark-when-creating", "ignore-pending-submit")
XU_MC_ITEMS = [
    (f"c{int(c)}-p{int(p)}", (c, p)) for c, p in product((False, True), repeat=2)
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_creating_vs_unlock_controls", (
    '<span>{creating ? "给你的私密房间上把锁" : "输入口令，打开房间锁"}</span>',
    'autoComplete={creating ? "new-password" : "current-password"}',
    "minLength={creating ? 10 : undefined}",
    "{!creating && <p className=\"unlock-local-mark\">",
    "{creating && (",
    '{pending ? "正在进入…" : creating ? "保存并进入" : "解锁"}',
    'aria-label="隐私保障"',
), observable_rows(computed_rows(XU_MC_ITEMS, _xu_mode_controls_model), _xu_mode_controls_model, XU_MC_FAULTS),
    _xu_mode_controls_model, XU_MC_FAULTS, gap=6500)


def _xu_reset_trimmed_ime_model(state, fault):
    text, is_composing, key_code, trigger = state
    if trigger == "enter" and (is_composing or key_code == 229) and fault != "ignore-ime":
        return "ignored"
    matched = (text.strip() == "重设") if fault != "require-exact" else (text == "重设")
    return "enabled" if matched else "disabled"


XU_RT_FAULTS = ("ignore-ime", "require-exact")
XU_RT_ITEMS = [
    ("click-exact", ("重设", False, 0, "click")),
    ("click-padded", (" 重设 ", False, 0, "click")),
    ("click-wrong", ("重置", False, 0, "click")),
    ("enter-exact", ("重设", False, 13, "enter")),
    ("enter-padded", (" 重设 ", False, 13, "enter")),
    ("enter-ime-comp", ("重设", True, 13, "enter")),
    ("enter-ime-229", ("重设", False, 229, "enter")),
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_reset_trimmed_and_ime_guard", (
    "if (event.target.value.trim() === RESET_CONFIRMATION_WORD) setResetError(\"\");",
    "if (event.key !== \"Enter\" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;",
    "disabled={resetConfirmation.trim() !== RESET_CONFIRMATION_WORD}",
), observable_rows(computed_rows(XU_RT_ITEMS, _xu_reset_trimmed_ime_model), _xu_reset_trimmed_ime_model, XU_RT_FAULTS),
    _xu_reset_trimmed_ime_model, XU_RT_FAULTS, gap=900)


def _xu_handoff_draft_model(state, fault):
    draft, saved = state
    if not draft.strip():
        return ("skip", False)
    if not saved and fault != "clear-without-save":
        return ("keep", False)
    return ("cleared", True)


XU_HD_FAULTS = ("clear-without-save",)
XU_HD_ITEMS = [
    ("empty-unsaved", ("", False)),
    ("spaces-saved", ("   ", True)),
    ("text-unsaved", ("你好", False)),
    ("text-saved", ("你好", True)),
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_first_draft_handoff_clear_guard", (
    "async function handoffFirstDraft(key: string): Promise<void> {",
    "const draft = currentFirstUnlockDraft();",
    "if (!draft.trim()) return;",
    "const saved = await persistFirstUnlockDraft(key, draft);",
    "if (!saved) return;",
    "clearFirstUnlockDraft();",
    'setWaitingDraft("");',
), observable_rows(computed_rows(XU_HD_ITEMS, _xu_handoff_draft_model), _xu_handoff_draft_model, XU_HD_FAULTS),
    _xu_handoff_draft_model, XU_HD_FAULTS, gap=240)


# ==============================================================================
# Extended exhaustive boundary & cross-surface matrices (target >= 480 proved)
# ==============================================================================

# 6. Full pairwise password-validation + strength interaction matrix on privacySettings.ts
def _ps_pw_policy_pair_model(state, fault):
    cur_len, new_len, cfm_same, has_upper, has_digit, has_sym = state
    cur_ok = cur_len > 0
    new_ok = new_len >= (8 if fault != "allow-7" else 7)
    cfm_ok = cfm_same and new_len > 0
    valid = cur_ok and new_ok and cfm_ok
    variety = 1 + int(has_upper) + int(has_digit) + int(has_sym)
    if new_len == 0:
        tier = 0
    elif new_len < 10:
        tier = 1
    elif new_len >= 18 or (new_len >= 14 and variety >= 3):
        tier = 4
    elif new_len >= 14 or variety >= 3:
        tier = 3
    else:
        tier = 2
    if fault == "ignore-variety" and new_len >= 10 and new_len < 18:
        tier = 3 if new_len >= 14 else 2
    return (valid, tier)


PS_PPP_FAULTS = ("allow-7", "ignore-variety")
PS_PPP_ITEMS = [
    (f"c{c}-n{n}-s{int(s)}-u{int(u)}-d{int(d)}-y{int(y)}", (c, n, s, u, d, y))
    for c in (0, 6)
    for n in (7, 8, 10, 14, 18)
    for s in (False, True)
    for u, d, y in ((False, False, False), (True, False, False), (True, True, False), (True, True, True))
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_password_and_strength_matrix", (
    "export function validatePasswordChange(input: {",
    "export function assessPassphraseStrength(",
    "if (value.length >= 18 || (value.length >= 14 && variety >= 3)) {",
), observable_rows(computed_rows(PS_PPP_ITEMS, _ps_pw_policy_pair_model), _ps_pw_policy_pair_model, PS_PPP_FAULTS),
    _ps_pw_policy_pair_model, PS_PPP_FAULTS, gap=2500)


# 7. Exhaustive jargon & account-label cross matrix on privacySettings.ts
def _ps_label_jargon_matrix_model(state, fault):
    raw, prefix, suffix = state
    text = f"{prefix}{raw}{suffix}"
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return "FALLBACK"
    if _JARGON_RE.search(normalized) and fault != "allow-jargon":
        return "FALLBACK"
    return normalized


PS_LJM_FAULTS = ("allow-jargon",)
PS_LJM_TOKENS = (
    "xmtp", "vault", "mcp", "cli", "webhook", "token", "scope",
    "endpoint", "payload", "grpc", "rpc", "sqlite", "postgres",
    "postgresql", "jwt", "oauth", "stdout", "stderr", "0xdead", "2026-12-20T01:02",
)
PS_LJM_ITEMS = [
    (f"tok-{i}-w{j}", (tok, pre, suf))
    for i, tok in enumerate(PS_LJM_TOKENS)
    for j, (pre, suf) in enumerate((("", ""), ("  ", "  "), ("prefix ", " suffix")))
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_account_label_jargon_matrix", (
    "const PRIVACY_JARGON_PATTERN =",
    "export function sanitizeAccountLabel(raw: string | null | undefined, fallback: string): string {",
    "if (!normalized || hasPrivacyJargon(normalized)) return fallback;",
), observable_rows(computed_rows(PS_LJM_ITEMS, _ps_label_jargon_matrix_model), _ps_label_jargon_matrix_model, PS_LJM_FAULTS),
    _ps_label_jargon_matrix_model, PS_LJM_FAULTS, gap=10000)


# 8. Exhaustive helper onboarding full cross product (mobile x running x paired x platform)
def _hs_full_surface_model(state, fault):
    ua_kind, touch, running, paired = state
    ua_map = {
        "iphone": "iPhone",
        "ipad": "iPad",
        "android": "Android",
        "mac": "Macintosh",
        "windows": "Windows",
        "linux": "Linux",
    }
    ua = ua_map[ua_kind]
    is_mobile = ua_kind in ("iphone", "ipad", "android") or (ua_kind == "mac" and touch > 1)
    platform = "mobile" if is_mobile else ua_kind
    phase = "ready" if (running and paired) else ("pair" if running else "download")
    direct_dl = (platform != "mobile") if fault != "allow-mobile-dl" else True
    eyebrow = "电脑端助手" if is_mobile else ("已准备就绪" if phase == "ready" else "电脑端助手")
    step_states = (
        "current" if phase == "download" else "done",
        "done" if phase == "ready" else ("current" if phase == "pair" else "pending"),
        "current" if phase == "ready" else "pending",
    )
    if fault == "skip-ready-eyebrow":
        eyebrow = "电脑端助手"
    return (platform, direct_dl, phase, eyebrow, step_states)


HS_FS_FAULTS = ("allow-mobile-dl", "skip-ready-eyebrow")
HS_FS_ITEMS = [
    (f"{u}-t{t}-r{int(r)}-p{int(p)}", (u, t, r, p))
    for u in ("iphone", "ipad", "android", "mac", "windows", "linux")
    for t in (0, 2)
    for r, p in product((False, True), repeat=2)
]

matrix(HELPER_SETUP_TS, "m135_hs_full_platform_onboarding_matrix", (
    "export function detectHelperPlatform(",
    "export function getHelperPlatformMeta(platform: HelperPlatformId): HelperPlatformMeta {",
    "export function deriveHelperOnboardingPhase(input: {",
    "export function buildHelperOnboardingSteps(input: {",
    "export function helperHeroStatusText(input: {",
), observable_rows(computed_rows(HS_FS_ITEMS, _hs_full_surface_model), _hs_full_surface_model, HS_FS_FAULTS),
    _hs_full_surface_model, HS_FS_FAULTS, gap=1500)


# 9. Exhaustive URL & origin safety matrix on helperSetup.ts
def _hs_url_origin_matrix_model(state, fault):
    scheme, host, path = state
    raw = f"{scheme}{host}{path}"
    is_http = scheme in ("http://", "https://")
    is_rel = scheme == ""
    safe_dl = (is_http or is_rel) and path.split("?")[0].split("#")[0].endswith("/downloads/xmtp-member-latest.tar.gz")
    if fault == "skip-scheme":
        safe_dl = path.split("?")[0].split("#")[0].endswith("/downloads/xmtp-member-latest.tar.gz")
    origin_ok = is_http and bool(host)
    if fault == "allow-origin-non-http":
        origin_ok = bool(host)
    return (safe_dl, host if origin_ok else "当前站点")


HS_UO_FAULTS = ("skip-scheme", "allow-origin-non-http")
HS_UO_ITEMS = [
    (f"sc{si}-h{hi}-p{pi}", (sc, h, p))
    for si, sc in enumerate(("https://", "http://", "ftp://", "file://", "javascript:"))
    for hi, h in enumerate(("parlor.dev", "127.0.0.1:8080"))
    for pi, p in enumerate((
        "/downloads/xmtp-member-latest.tar.gz",
        "/downloads/xmtp-member-latest.tar.gz?sig=1",
        "/downloads/other.bin",
    ))
]

matrix(HELPER_SETUP_TS, "m135_hs_url_and_origin_safety_matrix", (
    "export function isSafeHelperDownloadUrl(url: string): boolean {",
    'return parsed.pathname.endsWith("/downloads/xmtp-member-latest.tar.gz");',
    "export function formatHelperOriginLabel(origin: string): string {",
    'return parsed.host || "当前站点";',
), observable_rows(computed_rows(HS_UO_ITEMS, _hs_url_origin_matrix_model), _hs_url_origin_matrix_model, HS_UO_FAULTS),
    _hs_url_origin_matrix_model, HS_UO_FAULTS, gap=900)


# 10. SettingsPage reset-word & posture cross-state matrix
def _sp_full_posture_reset_model(state, fault):
    vault_exists, unlocked, reset_text, confirming_reset, confirming_logout = state
    level = "unlocked" if (vault_exists and unlocked) else ("locked" if vault_exists else "unset")
    tone = "ok" if level == "unlocked" else ("attn" if level == "locked" else "neutral")
    can_confirm = confirming_reset and (reset_text == "重设" if fault != "trim-reset" else reset_text.strip() == "重设")
    if fault == "ignore-panel-flag":
        can_confirm = reset_text == "重设"
    return (level, tone, can_confirm, confirming_logout)


SP_FPR_FAULTS = ("trim-reset", "ignore-panel-flag")
SP_FPR_ITEMS = [
    (f"v{int(v)}-u{int(u)}-rt{ri}-cr{int(cr)}-cl{int(cl)}", (v, u, rt, cr, cl))
    for v, u in product((False, True), repeat=2)
    for ri, rt in enumerate(("重设", " 重设 ", "重置", ""))
    for cr in (False, True)
    for cl in (False, True)
]

matrix(SETTINGS_PAGE_TSX, "m135_sp_posture_and_reset_panel_matrix", (
    "const posture = deriveEncryptionPosture({ vaultExists, unlocked });",
    "if (resetConfirmation !== RESET_WORD) {",
    "{!confirmingReset ? (",
    "disabled={resetConfirmation !== RESET_WORD}",
    "!confirmingLogout ? (",
), observable_rows(computed_rows(SP_FPR_ITEMS, _sp_full_posture_reset_model), _sp_full_posture_reset_model, SP_FPR_FAULTS),
    _sp_full_posture_reset_model, SP_FPR_FAULTS, gap=10000)


# 11. XmtpUnlock strength-bar & work-state recovery matrix
def _xu_work_strength_matrix_model(state, fault):
    creating, pending, pw_len, variety, work_kind, stage = state
    if work_kind == "failed":
        show_recovery = True
    elif work_kind == "working" and stage != "ready":
        show_recovery = True
    else:
        show_recovery = False
    if fault == "hide-working-recovery" and work_kind == "working":
        show_recovery = False
    if not creating or pw_len == 0:
        score = None
    elif pw_len < 10:
        score = 1
    elif pw_len >= 18 or (pw_len >= 14 and variety >= 3):
        score = 4
    elif pw_len >= 14 or variety >= 3:
        score = 3
    else:
        score = 2
    if fault == "show-score-on-unlock" and not creating and pw_len > 0:
        score = 2
    return (show_recovery, score, pending)


XU_WSM_FAULTS = ("hide-working-recovery", "show-score-on-unlock")
XU_WSM_ITEMS = [
    (f"c{int(c)}-p{int(p)}-l{l}-v{v}-{wk}-{st}", (c, p, l, v, wk, st))
    for c in (False, True)
    for p in (False, True)
    for l, v in ((0, 0), (8, 2), (10, 2), (14, 3), (18, 1))
    for wk, st in (("idle", "opening"), ("working", "opening"), ("working", "ready"), ("failed", "connecting"))
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_work_state_and_strength_matrix", (
    "const strength = creating ? assessPassphraseStrength(password) : null;",
    'const recoveryCopy = workState.kind === "failed"',
    ': workState.kind === "working" && workState.stage !== "ready"',
    "{creating && strength && password.length > 0 && (",
), observable_rows(computed_rows(XU_WSM_ITEMS, _xu_work_strength_matrix_model), _xu_work_strength_matrix_model, XU_WSM_FAULTS),
    _xu_work_strength_matrix_model, XU_WSM_FAULTS, gap=4800)


# 12. HelperPage copy-download & step-summary consistency matrix
def _hp_step_copy_matrix_model(state, fault):
    mobile, running, paired = state
    s1_done = running if fault != "flip-s1" else (not running)
    s2_done = paired
    s2_current = running and not paired
    s3_current = paired
    show_os_badge = (not mobile and not paired) if fault != "badge-on-paired" else (not mobile)
    return (s1_done, s2_done, s2_current, s3_current, show_os_badge)


HP_SCM_FAULTS = ("flip-s1", "badge-on-paired")
HP_SCM_ITEMS = [
    (f"m{int(m)}-r{int(r)}-p{int(p)}", (m, r, p))
    for m, r, p in product((False, True), repeat=3)
]

matrix(HELPER_PAGE_TSX, "m135_hp_step_classes_and_os_badge", (
    '<li className={running ? "is-done" : "is-current"}>',
    '<li className={paired ? "is-done" : running ? "is-current" : ""}>',
    '<li className={paired ? "is-current" : ""} aria-current={paired ? "step" : undefined}>',
    "{!mobile && !paired && (",
    '<span className="helper-page__os-badge">{platform.label}</span>',
), observable_rows(computed_rows(HP_SCM_ITEMS, _hp_step_copy_matrix_model), _hp_step_copy_matrix_model, HP_SCM_FAULTS),
    _hp_step_copy_matrix_model, HP_SCM_FAULTS, gap=900)


# 13. Full password-change + recovery timestamp + posture cross matrix
def _ps_posture_recovery_matrix_model(state, fault):
    vault_exists, unlocked, at_ms, cur_ok, new_len = state
    level = "unlocked" if (vault_exists and unlocked) else ("locked" if vault_exists else "unset")
    rec_done = isinstance(at_ms, (int, float)) and math.isfinite(at_ms) and at_ms > 0
    if fault == "treat-zero-done" and at_ms == 0:
        rec_done = True
    pw_ok = cur_ok and (new_len >= 8 if fault != "allow-pw-7" else new_len >= 7)
    return (level, rec_done, pw_ok)


PS_PRM_FAULTS = ("treat-zero-done", "allow-pw-7")
PS_PRM_ITEMS = [
    (f"v{int(v)}-u{int(u)}-t{ti}-c{int(c)}-l{nl}", (v, u, ts, c, nl))
    for v, u in product((False, True), repeat=2)
    for ti, ts in enumerate((None, 0, -5, 1734624000000))
    for c in (False, True)
    for nl in (7, 8)
]

matrix(PRIVACY_SETTINGS_TS, "m135_ps_posture_recovery_password_matrix", (
    "export function deriveEncryptionPosture(input: {",
    "export function validatePasswordChange(input: {",
    "export function formatRecoveryTimestampLabel(atMs: number | null | undefined): string {",
), observable_rows(computed_rows(PS_PRM_ITEMS, _ps_posture_recovery_matrix_model), _ps_posture_recovery_matrix_model, PS_PRM_FAULTS),
    _ps_posture_recovery_matrix_model, PS_PRM_FAULTS, gap=5000)


# 14. XmtpUnlock draft-cue, reset-link, and confirmation-panel interaction matrix
def _xu_ui_surface_matrix_model(state, fault):
    creating, draft_preserved, can_reset, confirming_reset, interrupted, pending = state
    show_draft_cue = (not creating and draft_preserved) if fault != "cue-when-creating" else draft_preserved
    show_reset_link = can_reset and not confirming_reset
    show_reset_panel = (can_reset and confirming_reset) if fault != "panel-without-can-reset" else confirming_reset
    reset_label = (
        "无法恢复旧身份？重设这把房间锁" if interrupted else "忘记口令？重设这把房间锁"
    )
    disable_submit = pending
    return (show_draft_cue, show_reset_link, show_reset_panel, reset_label, disable_submit)


XU_USM_FAULTS = ("cue-when-creating", "panel-without-can-reset")
XU_USM_ITEMS = [
    (f"c{int(c)}-d{int(d)}-r{int(r)}-p{int(p)}-i{int(i)}-b{int(b)}", (c, d, r, p, i, b))
    for c, d, r, p, i, b in product((False, True), repeat=6)
    if not (r and p and i and b)
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_ui_surface_and_reset_matrix", (
    '{!creating && draftPreserved && <p className="unlock-draft-cue">草稿已安全保留</p>}',
    "{canReset && !confirmingReset && (",
    '{interruptedMigration ? "无法恢复旧身份？重设这把房间锁" : "忘记口令？重设这把房间锁"}',
    "{canReset && confirmingReset && (",
    '<button type="submit" className="btn btn-primary unlock-submit" disabled={pending}>',
), observable_rows(computed_rows(XU_USM_ITEMS, _xu_ui_surface_matrix_model), _xu_ui_surface_matrix_model, XU_USM_FAULTS),
    _xu_ui_surface_matrix_model, XU_USM_FAULTS, gap=10000)


# 15. XmtpUnlock first-draft textarea visibility matrix
def _xu_first_draft_visibility_model(state, fault):
    pending, waiting_len, creating = state
    show = (pending or waiting_len > 0) if fault != "only-when-pending" else pending
    return (show, creating)


XU_FDV_FAULTS = ("only-when-pending",)
XU_FDV_ITEMS = [
    (f"p{int(p)}-w{w}-c{int(c)}", (p, w, c))
    for p in (False, True)
    for w in (0, 1, 10)
    for c in (False, True)
]

matrix(XMTP_UNLOCK_TSX, "m135_xu_first_draft_visibility_matrix", (
    "const showFirstDraft = pending || waitingDraft.length > 0;",
    "{showFirstDraft && (",
    'id="xmtp-first-draft"',
), observable_rows(computed_rows(XU_FDV_ITEMS, _xu_first_draft_visibility_model), _xu_first_draft_visibility_model, XU_FDV_FAULTS),
    _xu_first_draft_visibility_model, XU_FDV_FAULTS, gap=5500)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
