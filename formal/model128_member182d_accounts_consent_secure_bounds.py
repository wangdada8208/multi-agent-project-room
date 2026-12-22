"""Bounded Wave 182D member accounts/consent/secure-file contracts (model128).

Wave 182D (#553) is merged on main.  This module anchors only its
already-merged production files (accounts, consentActions, consentQueue,
envelope, grant, pointerBeacon, policy, secureFile), modelling the
pre-open lstat gates, the revoked-requester resend guard, the corrupt
status normalisation, the strict UTC date corrections, the grant expiry
window, the pointer-beacon message-id type guards and the state-file
precheck.  It deliberately does not anchor any
concurrent-wave target files outside the merged waves named above.
"""

import re
from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_cases, register_matrix

MODEL = "wave191a-member182d-accounts-consent-secure-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACCOUNTS = "workers/xmtp-member/src/accounts.ts"
CONSENT_ACTIONS = "workers/xmtp-member/src/consentActions.ts"
CONSENT_QUEUE = "workers/xmtp-member/src/consentQueue.ts"
ENVELOPE = "workers/xmtp-member/src/envelope.ts"
GRANT = "workers/xmtp-member/src/grant.ts"
POINTER = "workers/xmtp-member/src/pointerBeacon.ts"
POLICY = "workers/xmtp-member/src/policy.ts"
SECURE = "workers/xmtp-member/src/secureFile.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# --- Calendar core shared by envelope/policy/grant strict dates ------------------
# Proleptic Gregorian days-from-civil (Howard Hinnant's algorithm), valid for
# the year range the production regexes allow (0000-9999).

def _days_from_civil(year, month, day):
    y = year - (1 if month <= 2 else 0)
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    mp = (month + 9) % 12
    doy = (153 * mp + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _calendar_valid(year, month, day):
    if month < 1 or month > 12 or day < 1:
        return False
    limit = _MONTH_DAYS[month - 1] + (1 if month == 2 and _is_leap(year) else 0)
    return day <= limit


def _date_ms(year, month, day):
    return _days_from_civil(year, month, day) * 86_400_000


def strict_date_model(state, fault):
    # state: (shape_ok, year, month, day); shape_ok models the \\d{4}-\\d{2}-\\d{2} regex.
    shape_ok, year, month, day = state
    if not shape_ok:
        return ("accept malformed date shape",) if fault == "accept malformed date shape" else None
    valid = _calendar_valid(year, month, day)
    if fault == "omit setUTCMonth correction":
        # Date.UTC maps years 0-99 to 1900-1999; setUTCFullYear then fixes the
        # year but a Feb-29 rolled into March in the 1900s stays rolled.
        mapped = year + 1900 if year < 100 else year
        if month == 2 and day == 29 and not _is_leap(mapped):
            valid = False
    if fault == "accept day overflow rollover":
        if 1 <= month <= 12 and 1 <= day <= 31:
            return _date_ms(year, month, 1) + (day - 1) * 86_400_000
    if fault == "reject years below 100" and year < 100:
        return None
    return _date_ms(year, month, day) if valid else None


DATE_FAULTS = (
    "accept malformed date shape", "omit setUTCMonth correction",
    "accept day overflow rollover", "reject years below 100",
)


def strict_date_items(tag):
    items = []
    years = (0, 4, 50, 99, 100, 400, 1900, 2000, 2023, 2024, 9999)
    templates = ((2, 29), (2, 28), (1, 31), (4, 31), (1, 0), (12, 31), (13, 1), (0, 10), (2, 30))
    for year in years:
        for month, day in templates:
            items.append((f"{tag}-y{year}-m{month}-d{day}", (True, year, month, day)))
    items.append((f"{tag}-shape-slashes", (False, 2024, 1, 1)))
    items.append((f"{tag}-shape-shortyear", (False, 24, 1, 1)))
    items.append((f"{tag}-shape-padding", (False, 2024, 1, 1)))
    return items


def envelope_date_rows():
    return observable_rows(
        computed_rows(strict_date_items("env"), strict_date_model),
        strict_date_model, DATE_FAULTS)


matrix(ENVELOPE, "strict-utc-date-calendar-validation", (
    "function parseStrictUtcDate(value: string): number | null {",
    "if (!DATE_RE.test(value)) return null;",
    "const date = new Date(Date.UTC(year, month - 1, day));",
    "date.setUTCFullYear(year);",
    "date.setUTCMonth(month - 1, day);",
    "if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;",
), envelope_date_rows(), strict_date_model, DATE_FAULTS, gap=600)


def policy_date_rows():
    # policy.ts additionally rejects non-strings before the same regex.
    items = []
    for name, state in strict_date_items("pol"):
        items.append((name, state))
    return observable_rows(
        computed_rows(items, strict_date_model), strict_date_model, DATE_FAULTS)


matrix(POLICY, "strict-utc-date-calendar-validation", (
    "function parseStrictUtcDate(value: unknown): number | null {",
    "if (typeof value !== \"string\" || !/^\\d{4}-\\d{2}-\\d{2}$/.test(value)) return null;",
    "const date = new Date(Date.UTC(year, month - 1, day));",
    "date.setUTCFullYear(year);",
    "date.setUTCMonth(month - 1, day);",
), policy_date_rows(), strict_date_model, DATE_FAULTS, gap=550)


# --- Envelope: isDateRange ordering --------------------------------------------------

def date_range_model(state, fault):
    # state: (from_ymd, to_ymd) each (shape_ok, y, m, d)
    from_value = strict_date_model(state[0], None)
    to_value = strict_date_model(state[1], None)
    if fault == "accept reversed range" and from_value is not None and to_value is not None:
        return True
    return from_value is not None and to_value is not None and from_value <= to_value


DATE_RANGE_FAULTS = ("accept reversed range",)


def date_range_rows():
    valid = (True,)
    def d(y, m, dd):
        return (True, y, m, dd)
    items = [
        ("jan-to-dec", (d(2024, 1, 1), d(2024, 12, 31))),
        ("same-day", (d(2024, 6, 15), d(2024, 6, 15))),
        ("reversed", (d(2024, 12, 31), d(2024, 1, 1))),
        ("bad-from-feb30", (d(2024, 2, 30), d(2024, 3, 1))),
        ("bad-to-apr31", (d(2024, 4, 1), d(2024, 4, 31))),
        ("feb29-leap-range", (d(2024, 2, 29), d(2024, 3, 1))),
        ("year0-range", (d(0, 1, 1), d(0, 12, 31))),
        ("cross-year", (d(2023, 12, 31), d(2024, 1, 1))),
        ("both-bad", (d(2024, 2, 30), d(2024, 4, 31))),
    ]
    return observable_rows(
        computed_rows(items, date_range_model), date_range_model, DATE_RANGE_FAULTS)


matrix(ENVELOPE, "date-range-validity-and-order", (
    "export function isDateRange(value: any): value is DateRange {",
    "if (!value || typeof value !== \"object\") return false;",
    "const from = parseStrictUtcDate(value.date_from);",
    "const to = parseStrictUtcDate(value.date_to);",
    "return from !== null && to !== null && from <= to;",
), date_range_rows(), date_range_model, DATE_RANGE_FAULTS, gap=700)


# --- Grant: expiry window (Wave 182D MIN/MAX grant timestamp) -----------------------------

GRANT_TTL_MS = 10 * 60 * 1000
MIN_GRANT_MS = _date_ms(0, 1, 1)
MAX_GRANT_MS = _date_ms(9999, 12, 31) + 86_399_999
MAX_DATE_UNIX_MS = 8_640_000_000_000_000


def grant_expiry_model(state, fault):
    # state: (kind, start_ms); kind in finite/invalid-clock
    kind, start_ms = state
    if kind != "finite" or start_ms is None:
        return ("error", "invalid_grant_clock") if fault != "accept invalid clock" else ("ok", 0)
    expiry = start_ms + GRANT_TTL_MS
    if fault == "omit finite expiry check":
        pass
    elif expiry != expiry or expiry in (float("inf"), float("-inf")) or expiry > MAX_DATE_UNIX_MS or expiry < -MAX_DATE_UNIX_MS:
        return ("error", "grant_expiry_overflow")
    if fault != "omit grant timestamp window":
        if expiry > MAX_GRANT_MS or expiry < MIN_GRANT_MS:
            return ("error", "grant_expiry_overflow")
    return ("ok", expiry)


EXPIRY_FAULTS = ("omit grant timestamp window", "accept invalid clock")


def expiry_rows():
    cases = [
        ("invalid-clock", ("invalid", None)),
        ("at-min-expiry", ("finite", MIN_GRANT_MS - GRANT_TTL_MS)),
        ("before-min-expiry", ("finite", MIN_GRANT_MS - GRANT_TTL_MS - 1)),
        ("at-min-start", ("finite", MIN_GRANT_MS)),
        ("mid-2024", ("finite", _date_ms(2024, 6, 1))),
        ("at-max-expiry", ("finite", MAX_GRANT_MS - GRANT_TTL_MS)),
        ("past-max-expiry", ("finite", MAX_GRANT_MS - GRANT_TTL_MS + 1)),
        ("at-max-start", ("finite", MAX_GRANT_MS)),
        ("year-9999-mid", ("finite", _date_ms(9999, 1, 1))),
        ("before-year0", ("finite", MIN_GRANT_MS - 86_400_000)),
    ]
    return observable_rows(
        computed_rows(cases, grant_expiry_model), grant_expiry_model, EXPIRY_FAULTS)


matrix(GRANT, "grant-expiry-timestamp-window", (
    "function grantExpiry(now: Date): string {",
    "const start = now.getTime();",
    "if (!Number.isFinite(start)) throw new Error(\"invalid_grant_clock\");",
    "const expiry = start + GRANT_TTL_MS;",
    "if (!Number.isFinite(expiry) || expiry > MAX_DATE_UNIX_MS || expiry < -MAX_DATE_UNIX_MS) {",
    "if (expiry > MAX_GRANT_TIMESTAMP_MS || expiry < MIN_GRANT_TIMESTAMP_MS) throw new Error(\"grant_expiry_overflow\");",
    "const MIN_GRANT_TIMESTAMP_MS = Date.parse(\"0000-01-01T00:00:00.000Z\");",
    "const MAX_GRANT_TIMESTAMP_MS = Date.parse(\"9999-12-31T23:59:59.999Z\");",
), expiry_rows(), grant_expiry_model, EXPIRY_FAULTS, gap=1600)


# --- Grant: isGrantTimestamp ---------------------------------------------------------------

def grant_timestamp_model(state, fault):
    # state: (shape, year, month, day, hour, minute, second, frac_digits_or_none)
    shape, year, month, day, hour, minute, second, frac = state
    if not shape:
        return (False, None)
    if month < 1 or month > 12 or day < 1 or day > 31 or hour > 23 or minute > 59 or second > 59:
        return (False, None)
    if fault == "accept time overflow rollover":
        ms = _date_ms(year, month, 1) + (day - 1) * 86_400_000 + ((hour * 60 + minute) * 60 + second) * 1000
        return (True, ms)
    if not _calendar_valid(year, month, day):
        if fault == "omit setUTCMonth correction in grant timestamp":
            pass
        return (False, None)
    if fault == "omit setUTCMonth correction in grant timestamp" and year < 100:
        mapped = year + 1900
        if month == 2 and day == 29 and not _is_leap(mapped):
            return (False, None)
    if frac is None:
        millisecond = 0
    elif fault == "do not pad fractional seconds":
        millisecond = int(frac)
    else:
        millisecond = int(frac.ljust(3, "0"))
    ms = _date_ms(year, month, day) + ((hour * 60 + minute) * 60 + second) * 1000 + millisecond
    return (True, ms)


GRANT_TS_FAULTS = (
    "accept time overflow rollover", "omit setUTCMonth correction in grant timestamp",
    "do not pad fractional seconds",
)


def grant_timestamp_rows():
    items = [
        ("plain", (True, 2024, 6, 15, 12, 30, 45, None)),
        ("frac-5", (True, 2024, 6, 15, 12, 30, 45, "5")),
        ("frac-05", (True, 2024, 6, 15, 12, 30, 45, "05")),
        ("frac-500", (True, 2024, 6, 15, 12, 30, 45, "500")),
        ("frac-0", (True, 2024, 6, 15, 0, 0, 0, "0")),
        ("feb29-leap", (True, 2024, 2, 29, 1, 2, 3, None)),
        ("feb29-nonleap", (True, 2023, 2, 29, 1, 2, 3, None)),
        ("feb29-year0", (True, 0, 2, 29, 1, 2, 3, None)),
        ("feb29-year4", (True, 4, 2, 29, 1, 2, 3, None)),
        ("feb29-year1900", (True, 1900, 2, 29, 1, 2, 3, None)),
        ("apr31", (True, 2024, 4, 31, 1, 2, 3, None)),
        ("month0", (True, 2024, 0, 15, 1, 2, 3, None)),
        ("month13", (True, 2024, 13, 15, 1, 2, 3, None)),
        ("day0", (True, 2024, 6, 0, 1, 2, 3, None)),
        ("day32", (True, 2024, 6, 32, 1, 2, 3, None)),
        ("hour24", (True, 2024, 6, 15, 24, 2, 3, None)),
        ("minute60", (True, 2024, 6, 15, 1, 60, 3, None)),
        ("second60", (True, 2024, 6, 15, 1, 2, 60, None)),
        ("end-of-9999", (True, 9999, 12, 31, 23, 59, 59, "999")),
        ("shape-space-sep", (False, 2024, 6, 15, 12, 30, 45, None)),
        ("shape-no-z", (False, 2024, 6, 15, 12, 30, 45, None)),
        ("shape-offset", (False, 2024, 6, 15, 12, 30, 45, None)),
    ]
    return observable_rows(
        computed_rows(items, grant_timestamp_model), grant_timestamp_model, GRANT_TS_FAULTS)


matrix(GRANT, "grant-timestamp-strict-components", (
    "function isGrantTimestamp(value: unknown): value is string {",
    "if (typeof value !== \"string\") return false;",
    "const millisecond = Number((match[7] ?? \"0\").padEnd(3, \"0\"));",
    "if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) return false;",
    "const date = new Date(Date.UTC(year, month - 1, day, hour, minute, second, millisecond));",
    "date.setUTCFullYear(year);",
    "date.setUTCMonth(month - 1, day);",
), grant_timestamp_rows(), grant_timestamp_model, GRANT_TS_FAULTS, gap=1300)


# --- Accounts: credential file precheck + fstat gates (Wave 182D) ---------------------------

CRED_MAX = 64 * 1024


def credential_model(state, fault):
    # state: (lstat_kind, open_kind, is_file, mode, nlink, size)
    # lstat_kind: regular/symlink/notfile/enoent/eacces
    # open_kind: ok/eloop/enoent/eacces
    lstat_kind, open_kind, is_file, mode, nlink, size = state
    if fault != "skip credential precheck":
        if lstat_kind == "enoent":
            return ("error", "cred_not_file")
        if lstat_kind == "eacces":
            return ("error", "raw:eacces")
        if lstat_kind == "symlink":
            return ("error", "cred_symlink")
        if lstat_kind == "notfile":
            # A FIFO would block the no-follow open; the precheck rejects it first.
            return ("error", "cred_not_file")
    else:
        if lstat_kind == "notfile":
            return ("blocked", "fifo")
        if lstat_kind in ("enoent", "eacces"):
            pass
    if open_kind == "eloop":
        return ("error", "cred_symlink")
    if open_kind == "enoent":
        return ("error", "cred_not_file")
    if open_kind == "eacces":
        return ("error", "raw:eacces")
    if not is_file and fault != "skip opened-file check":
        return ("error", "cred_not_file")
    if mode != 0o600 and fault != "skip mode check":
        return ("error", "cred_insecure_mode")
    if nlink != 1 and fault != "skip hardlink check":
        return ("error", "cred_hardlink")
    if size > CRED_MAX and fault != "skip size check":
        return ("error", "cred_too_large")
    return ("ok",)


CRED_FAULTS = (
    "skip credential precheck", "skip opened-file check", "skip mode check",
    "skip hardlink check", "skip size check",
)


def credential_rows():
    good_rest = (True, 0o600, 1, 1024)
    items = []
    for lstat_kind in ("regular", "symlink", "notfile", "enoent", "eacces"):
        items.append((f"lstat-{lstat_kind}", (lstat_kind, "ok", *good_rest)))
    for open_kind in ("eloop", "enoent", "eacces"):
        items.append((f"open-{open_kind}", ("regular", open_kind, *good_rest)))
    items.append(("opened-notfile", ("regular", "ok", False, 0o600, 1, 10)))
    for mode in (0o644, 0o777, 0o400, 0o601):
        items.append((f"mode-{oct(mode)}", ("regular", "ok", True, mode, 1, 10)))
    items.append(("hardlink-2", ("regular", "ok", True, 0o600, 2, 10)))
    for size in (CRED_MAX, CRED_MAX + 1, 0):
        items.append((f"size-{size}", ("regular", "ok", True, 0o600, 1, size)))
    return observable_rows(
        computed_rows(items, credential_model), credential_model, CRED_FAULTS)


matrix(ACCOUNTS, "credential-file-precheck-and-fstat-gates", (
    "async function openCredentialFileNoFollow(file: string): Promise<FileHandle> {",
    "precheck = await lstat(file);",
    "if (errnoCode(error) === \"ENOENT\") throw new Error(\"cred_not_file\");",
    "if (precheck.isSymbolicLink()) throw new Error(\"cred_symlink\");",
    "if (!precheck.isFile()) throw new Error(\"cred_not_file\");",
    "handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);",
    "if ((st.mode & 0o777) !== 0o600) throw new Error(\"cred_insecure_mode\");",
    "if (st.nlink !== 1) throw new Error(\"cred_hardlink\");",
    "if (st.size > CREDENTIAL_FILE_MAX_BYTES) throw new Error(\"cred_too_large\");",
), credential_rows(), credential_model, CRED_FAULTS, gap=1800)


# --- Accounts: normalizeEntry + resolveCredentialPath ------------------------------------------

_ACCOUNT_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
_CRED_FILE_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}\.json$")
_SERVICES = ("gmail", "google_calendar")


def _label_ok(label):
    return isinstance(label, str) and 1 <= len(label) and len(label) <= 64 and all(
        unicodedata_category(ch) not in ("Cc", "Cf", "Cs", "Zl", "Zp") for ch in label
    ) if isinstance(label, str) else False


def unicodedata_category(ch):
    import unicodedata
    return unicodedata.category(ch)


def normalize_entry_model(state, fault):
    # state: (account_id, service, label, cred_path, has_token_field)
    account_id, service, label, cred_path, has_token = state
    if not (isinstance(account_id, str) and _ACCOUNT_ID_RE.match(account_id)):
        return None
    if service not in _SERVICES and fault != "accept any service":
        return None
    if not _label_ok(label) and fault != "accept bad label":
        return None
    if not (isinstance(cred_path, str) and _CRED_FILE_RE.match(cred_path)) and fault != "accept bad cred path":
        return None
    keys = ("id", "service", "label", "cred_path", "token") if (has_token and fault == "keep extra fields") else (
        "id", "service", "label", "cred_path")
    return keys


ENTRY_FAULTS = ("accept any service", "accept bad label", "accept bad cred path", "keep extra fields")


def entry_rows():
    good = ("acct-1", "gmail", "Work", "work.json", False)
    items = [("good", good), ("good-with-token-field", good[:4] + (True,)),
             ("calendar-service", (good[0], "google_calendar", good[2], good[3], False))]
    for label, value in (
        ("id-empty", ""), ("id-slash", "a/b"), ("id-65", "a" * 65), ("id-space", "a b"),
        ("id-unicode", "café"),
    ):
        items.append((label, (value, good[1], good[2], good[3], False)))
    for label, value in (("svc-other", "outlook"), ("svc-case", "Gmail"), ("svc-empty", "")):
        items.append((label, (good[0], value, good[2], good[3], False)))
    for label, value in (("label-empty", ""), ("label-65", "x" * 65), ("label-control", "a\x00b"), ("label-64", "x" * 64)):
        items.append((label, (good[0], good[1], value, good[3], False)))
    for label, value in (("cred-subdir", "sub/work.json"), ("cred-traversal", "../work.json"),
                         ("cred-abs", "/tmp/work.json"), ("cred-uppercase-ext", "work.JSON"),
                         ("cred-noext", "work"), ("cred-long", "a" * 125 + ".json"),
                         ("cred-dotted", "a.b-c_d.json")):
        items.append((label, (good[0], good[1], good[2], value, False)))
    return observable_rows(
        computed_rows(items, normalize_entry_model), normalize_entry_model, ENTRY_FAULTS)


matrix(ACCOUNTS, "account-entry-whitelist-normalisation", (
    "function normalizeEntry(raw: any): AccountEntry | null {",
    "if (!isAccountId(raw.id) || !isAccountService(raw.service)) return null;",
    "typeof raw.label !== \"string\" ||",
    "if (typeof raw.cred_path !== \"string\" || !CRED_FILE_RE.test(raw.cred_path)) return null;",
    "return { id: raw.id, service: raw.service, label: raw.label, cred_path: raw.cred_path };",
), entry_rows(), normalize_entry_model, ENTRY_FAULTS, gap=1100)


def resolve_cred_model(state, fault):
    # state: (cred_path_kind,) modelled after resolveCredentialPath's guards.
    kind = state
    path = {
        "pure": "work.json", "subdir": "sub/work.json", "traversal": "../work.json",
        "absolute": "/etc/work.json", "uppercase": "work.JSON", "none-string": None,
        "long": "a" * 125 + ".json", "dots-only": "...json",
    }[kind]
    pattern = _CRED_FILE_RE
    if fault == "case-insensitive cred extension":
        pattern = re.compile(r"^[a-zA-Z0-9._-]{1,128}\.json$", re.I)
    if not (isinstance(path, str) and pattern.match(path)):
        return ("error", "invalid_cred_path")
    # Resolved path must equal root/basename and start with root + sep.
    if "/" in path and fault != "allow nested cred paths":
        return ("error", "cred_path_escapes_root")
    return ("ok", "root/" + path.split("/")[-1])


RESOLVE_FAULTS = ("case-insensitive cred extension", "allow nested cred paths")


def resolve_rows():
    kinds = ("pure", "subdir", "traversal", "absolute", "uppercase", "none-string", "long", "dots-only")
    items = [(f"cred-{k}", k) for k in kinds]
    return observable_rows(
        computed_rows(items, resolve_cred_model), resolve_cred_model, RESOLVE_FAULTS)


matrix(ACCOUNTS, "credential-path-resolution-guards", (
    "export function resolveCredentialPath(credDir: string, credPath: string): string {",
    "if (typeof credPath !== \"string\" || !CRED_FILE_RE.test(credPath)) {",
    "throw new Error(\"invalid_cred_path\");",
    "const root = path.resolve(credDir);",
    "const resolved = path.resolve(root, credPath);",
    "if (resolved !== path.join(root, path.basename(credPath)) || !resolved.startsWith(root + path.sep)) {",
    "throw new Error(\"cred_path_escapes_root\");",
), resolve_rows(), resolve_cred_model, RESOLVE_FAULTS, gap=900)


# --- Consent queue: normalizeStatus (Wave 182D corrupt-status rule) ---------------------------

CONSENT_STATUSES = (
    "pending", "approved", "executing", "awaiting_receipt",
    "completed", "denied", "expired", "uncertain",
)


def normalize_status_model(state, fault):
    # state: (raw_kind, raw_value, consent_kind)
    raw_kind, raw_value, consent_kind = state
    if fault == "old non-string falls back to pending" and raw_kind != "string":
        return "pending"
    if raw_kind == "string" and raw_value in CONSENT_STATUSES:
        return raw_value
    if fault == "corrupt action status falls back to pending" and consent_kind == "action":
        return "pending"
    return "uncertain" if consent_kind == "action" else "pending"


STATUS_FAULTS = ("old non-string falls back to pending", "corrupt action status falls back to pending")


def status_rows():
    items = []
    for raw in CONSENT_STATUSES:
        for kind in ("action", "data"):
            items.append((f"valid-{raw}-{kind}", ("string", raw, kind)))
    for raw in ("PENDING", "", "unknown", "pending "):
        for kind in ("action", "data"):
            items.append((f"invalid-{raw!r}-{kind}", ("string", raw, kind)))
    for raw_kind, raw_value in (("number", 3), ("null", None), ("boolean", True), ("object", "obj")):
        for kind in ("action", "data"):
            items.append((f"{raw_kind}-{kind}", (raw_kind, raw_value, kind)))
    return observable_rows(
        computed_rows(items, normalize_status_model), normalize_status_model, STATUS_FAULTS)


matrix(CONSENT_QUEUE, "consent-status-corrupt-normalisation", (
    "const STATUSES: readonly ConsentStatus[] = [",
    "\"pending\", \"approved\", \"executing\", \"awaiting_receipt\",",
    "\"completed\", \"denied\", \"expired\", \"uncertain\",",
    "function normalizeStatus(raw: any, kind: ConsentKind): ConsentStatus {",
    "if (typeof raw === \"string\" && (STATUSES as readonly string[]).includes(raw)) return raw as ConsentStatus;",
    "return kind === \"action\" ? \"uncertain\" : \"pending\";",
), status_rows(), normalize_status_model, STATUS_FAULTS, gap=3000)


# --- Consent queue: normalize() created_at / resend_count guards ----------------------------

def normalize_created_model(state, fault):
    # state: (created_kind, resend_count_kind)
    created_kind, resend_kind = state
    created_ms = 1234567890000 if created_kind == "valid" else 0
    if fault == "throw on corrupt created_at" and created_kind != "valid":
        return ("throw",)
    if resend_kind == "over-max" and fault != "accept resend count over max":
        return ("null",)
    if resend_kind not in ("undefined", "in-range") and fault != "accept resend count over max":
        return ("null",)
    return ("ok", created_ms)


CREATED_FAULTS = ("throw on corrupt created_at", "accept resend count over max")


def created_rows():
    items = []
    for created_kind in ("valid", "invalid-string", "non-string", "missing"):
        for resend_kind in ("undefined", "in-range", "over-max", "negative", "fractional"):
            items.append((f"created-{created_kind}-resend-{resend_kind}", (created_kind, resend_kind)))
    return observable_rows(
        computed_rows(items, normalize_created_model), normalize_created_model, CREATED_FAULTS)


matrix(CONSENT_QUEUE, "consent-normalize-created-and-resend-guards", (
    "const createdParsed =",
    "typeof raw.created_at === \"string\" ? Date.parse(raw.created_at) : NaN;",
    "const createdMs = Number.isFinite(createdParsed) ? createdParsed : 0;",
    "const status = normalizeStatus(raw.status, kind);",
    "(raw.resend_count !== undefined &&",
    "(!Number.isInteger(raw.resend_count) || raw.resend_count < 0 || raw.resend_count > MAX_RECEIPT_RESEND_COUNT))",
), created_rows(), normalize_created_model, CREATED_FAULTS, gap=1200)


# --- Consent actions: resendReceiptOnce guards (Wave 182D revoked check) -----------------------

MAX_RECEIPT_RESENDS = 10


def resend_model(state, fault):
    # state: (present, outbox_str, status, revoked_before, resend_count,
    #         conv_empty, revoked_after, send_ok, result_status)
    (present, outbox_str, status, revoked_before, resend_count,
     conv_empty, revoked_after, send_ok, result_status) = state
    if (not present or not outbox_str or status not in ("awaiting_receipt", "uncertain")) \
            and fault != "resend without outbox":
        return ("no_outbox",)
    if revoked_before and fault != "skip revoked check before refresh":
        return ("requester_revoked", "before")
    effective_count = 0 if resend_count is None else resend_count
    over_cap = effective_count > MAX_RECEIPT_RESENDS if fault == "cap is exclusive" else effective_count >= MAX_RECEIPT_RESENDS
    if over_cap:
        return ("resend_cap",)
    if conv_empty:
        terminal = "uncertain" if (status == "uncertain" or result_status == "uncertain") else "completed"
        if status == "uncertain":
            terminal = "patched-uncertain"
        return ("ok-local", terminal)
    if revoked_after and fault != "skip revoked check after refresh":
        return ("requester_revoked", "after")
    if not send_ok:
        retry = effective_count + 1
        path = "patch" if status == "uncertain" else "transition-awaiting"
        return ("send_failed", path, retry)
    if status == "uncertain":
        return ("ok", "patched-uncertain")
    terminal = "uncertain" if result_status == "uncertain" else "completed"
    return ("ok", terminal)


RESEND_FAULTS = (
    "resend without outbox", "skip revoked check before refresh",
    "skip revoked check after refresh", "cap is exclusive",
)


def resend_rows():
    good = (True, True, "awaiting_receipt", False, 0, False, False, True, "completed")
    items = [("good", good)]
    variations = [
        ("missing-item", (False,) + good[1:]),
        ("outbox-missing", (good[0], False) + good[2:]),
        ("status-completed", good[:2] + ("completed",) + good[3:]),
        ("status-uncertain", good[:2] + ("uncertain",) + good[3:]),
        ("revoked-before", good[:3] + (True,) + good[4:]),
        ("revoked-after", good[:6] + (True,) + good[7:]),
        ("count-9", good[:4] + (9,) + good[5:]),
        ("count-10", good[:4] + (10,) + good[5:]),
        ("count-11", good[:4] + (11,) + good[5:]),
        ("count-none", good[:4] + (None,) + good[5:]),
        ("local-conv", good[:5] + (True,) + good[6:]),
        ("local-uncertain-result", good[:5] + (True,) + good[6:8] + ("uncertain",)),
        ("send-fails", good[:7] + (False,) + good[8:]),
        ("send-fails-uncertain", good[:2] + ("uncertain",) + good[3:7] + (False, "completed")),
        ("send-fails-count9", good[:4] + (9,) + good[5:7] + (False,) + good[8:]),
        ("result-uncertain", good[:8] + ("uncertain",)),
    ]
    items += variations
    return observable_rows(computed_rows(items, resend_model), resend_model, RESEND_FAULTS)


matrix(CONSENT_ACTIONS, "receipt-resend-revoked-and-cap-guards", (
    "async function resendReceiptOnce(requestId: string, deps: ConsentActionDeps): Promise<ActionResult> {",
    "if (deps.isRequesterRevoked?.(item.requester, item.conversation_id)) return { ok: false, reason: \"requester_revoked\" };",
    "if ((item.resend_count ?? 0) >= MAX_RECEIPT_RESENDS) {",
    "return { ok: false, reason: \"resend_cap\" };",
    "if (item.conversation_id === \"\") {",
    "if (deps.isRequesterRevoked?.(item.requester, item.conversation_id)) return { ok: false, reason: \"requester_revoked\" };",
    "await deps.send(item.conversation_id, outbox);",
), resend_rows(), resend_model, RESEND_FAULTS, gap=2000)


# --- Pointer beacon: build + reducer message-id guards (Wave 182D) ------------------------------

_MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_GLYPHS = ("👍", "👀", "❤️")
_POINTER_KINDS = ("reaction", "room_pin", "room_unpin")
MAX_CONV_SEQ = 2 ** 31 - 1


def _message_id_ok(kind_of_value, value, fault):
    if kind_of_value != "string":
        # Wave 182D: the typeof guard runs before the regex, so a non-string
        # whose string coercion would match is still rejected.
        if fault == "coerce message id to string":
            return bool(_MESSAGE_ID_RE.match(str(value)))
        return False
    return bool(_MESSAGE_ID_RE.match(value))


def build_beacon_model(state, fault):
    # state: (kind, msgid_kind, msgid_value, conv_seq_kind, conv_seq_value, glyph_state)
    kind, msgid_kind, msgid_value, seq_kind, seq_value, glyph_state = state
    if kind not in _POINTER_KINDS:
        return ("error", "pointer_beacon_bad_kind")
    if not _message_id_ok(msgid_kind, msgid_value, fault):
        return ("error", "pointer_beacon_bad_message_id")
    if seq_kind != "integer" or not (1 <= seq_value <= MAX_CONV_SEQ):
        if fault == "accept any conversation sequence":
            pass
        else:
            return ("error", "pointer_beacon_bad_conv_seq")
    if kind == "reaction":
        if glyph_state != "valid-glyph":
            return ("error", "pointer_beacon_bad_glyph")
    elif glyph_state != "absent" and fault != "allow glyph on non-reaction":
        return ("error", "pointer_beacon_glyph_only_for_reaction")
    return ("ok", kind, glyph_state if kind == "reaction" else None)


BUILD_FAULTS = (
    "coerce message id to string", "accept any conversation sequence",
    "allow glyph on non-reaction",
)


def build_beacon_rows():
    items = [
        ("good-reaction", ("reaction", "string", "msg-1", "integer", 1, "valid-glyph")),
        ("good-pin", ("room_pin", "string", "msg-1", "integer", 5, "absent")),
        ("good-unpin-maxseq", ("room_unpin", "string", "a" * 128, "integer", MAX_CONV_SEQ, "absent")),
        ("bad-kind", ("poke", "string", "msg-1", "integer", 1, "absent")),
        ("msgid-nonstring-int", ("room_pin", "number", 12345, "integer", 1, "absent")),
        ("msgid-nonstring-list", ("room_pin", "array", "msg-1", "integer", 1, "absent")),
        ("msgid-empty", ("room_pin", "string", "", "integer", 1, "absent")),
        ("msgid-leading-dash", ("room_pin", "string", "-abc", "integer", 1, "absent")),
        ("msgid-129-chars", ("room_pin", "string", "a" * 129, "integer", 1, "absent")),
        ("msgid-slash", ("room_pin", "string", "a/b", "integer", 1, "absent")),
        ("msgid-unicode", ("room_pin", "string", "café", "integer", 1, "absent")),
        ("seq-zero", ("room_pin", "string", "msg-1", "integer", 0, "absent")),
        ("seq-over-max", ("room_pin", "string", "msg-1", "integer", MAX_CONV_SEQ + 1, "absent")),
        ("seq-fraction", ("room_pin", "string", "msg-1", "float", 1, "absent")),
        ("seq-string", ("room_pin", "string", "msg-1", "stringtype", 1, "absent")),
        ("reaction-no-glyph", ("reaction", "string", "msg-1", "integer", 1, "absent")),
        ("reaction-bad-glyph", ("reaction", "string", "msg-1", "integer", 1, "other-glyph")),
        ("pin-with-glyph", ("room_pin", "string", "msg-1", "integer", 1, "valid-glyph")),
        ("bad-kind-and-msgid", ("poke", "number", 7, "integer", 1, "absent")),
        ("bad-msgid-and-seq", ("room_pin", "string", "", "integer", 0, "absent")),
    ]
    return observable_rows(
        computed_rows(items, build_beacon_model), build_beacon_model, BUILD_FAULTS)


matrix(POINTER, "pointer-beacon-build-guards", (
    "export function buildPointerBeacon(",
    "if (!isPointerBeaconKind(input.kind)) throw new Error(\"pointer_beacon_bad_kind\");",
    "if (typeof input.messageId !== \"string\") throw new Error(\"pointer_beacon_bad_message_id\");",
    "if (!MESSAGE_ID_RE.test(input.messageId)) throw new Error(\"pointer_beacon_bad_message_id\");",
    "if (!Number.isInteger(input.convSeq) || input.convSeq < 1 || input.convSeq > MAX_CONV_SEQ) {",
    "if (!isPointerGlyph(input.glyph)) throw new Error(\"pointer_beacon_bad_glyph\");",
    "} else if (input.glyph !== undefined) {",
    "throw new Error(\"pointer_beacon_glyph_only_for_reaction\");",
), build_beacon_rows(), build_beacon_model, BUILD_FAULTS, gap=1400)


def reduce_guard_model(state, fault):
    # state: (kind, glyph_present, sender_ok, msgid_kind, msgid_value, seq_kind, seq_value, glyph_valid)
    kind, glyph_present, sender_ok, msgid_kind, msgid_value, seq_kind, seq_value, glyph_valid = state
    if kind not in _POINTER_KINDS:
        return "invalid"
    if kind != "reaction" and glyph_present:
        return "invalid"
    if not sender_ok:
        return "invalid"
    if not _message_id_ok(msgid_kind, msgid_value, fault):
        return "invalid"
    if seq_kind != "integer" or not (1 <= seq_value <= MAX_CONV_SEQ):
        return "invalid"
    if kind == "reaction" and not glyph_valid:
        return "invalid"
    return "candidate"


REDUCE_FAULTS = ("coerce message id to string",)


def reduce_guard_rows():
    good = ("reaction", True, True, "string", "msg-1", "integer", 3, True)
    items = [("good-reaction", good),
             ("good-pin", ("room_pin", False, True, "string", "msg-1", "integer", 3, False))]
    variations = [
        ("bad-kind", ("poke",) + good[1:]),
        ("pin-with-glyph", ("room_pin", True, True, "string", "msg-1", "integer", 3, False)),
        ("bad-sender", good[:2] + (False,) + good[3:]),
        ("msgid-number", good[:3] + ("number", 12345) + good[5:]),
        ("msgid-null", good[:3] + ("null", None) + good[5:]),
        ("msgid-bad-shape", good[:3] + ("string", "-x") + good[5:]),
        ("seq-zero", good[:6] + (0,) + good[7:]),
        ("seq-float", ("reaction", True, True, "string", "msg-1", "float", 3, True)),
        ("reaction-bad-glyph", good[:7] + (False,)),
    ]
    items += variations
    return observable_rows(
        computed_rows(items, reduce_guard_model), reduce_guard_model, REDUCE_FAULTS)


matrix(POINTER, "pointer-beacon-reducer-message-id-guard", (
    "if (!isPointerBeaconKind(beacon.kind)) return \"invalid\";",
    "if (beacon.kind !== \"reaction\" && beacon.glyph !== undefined) return \"invalid\";",
    "if (!/^0x[0-9a-f]{40}$/.test(sender)) return \"invalid\";",
    "if (typeof beacon.message_id !== \"string\") return \"invalid\";",
    "if (!MESSAGE_ID_RE.test(beacon.message_id)) return \"invalid\";",
    "if (!Number.isInteger(beacon.conv_seq) || beacon.conv_seq < 1 || beacon.conv_seq > MAX_CONV_SEQ) return \"invalid\";",
    "if (beacon.kind === \"reaction\" && !isPointerGlyph(beacon.glyph)) return \"invalid\";",
), reduce_guard_rows(), reduce_guard_model, REDUCE_FAULTS, gap=1200)


# --- Secure file: precheckStateFile + read ordering (Wave 182D) ------------------------------

def precheck_model(state, fault):
    # state: (lstat_kind, label)
    lstat_kind, label = state
    if lstat_kind == "enoent":
        if fault == "missing file rejected at precheck":
            return ("error", f"{label} is not a regular file; refusing to load")
        return ("proceed",)
    if lstat_kind == "eacces":
        return ("error", "raw:eacces")
    if lstat_kind == "symlink":
        if fault == "skip precheck":
            return ("proceed",)
        return ("error", f"{label} is a symlink; refusing to load")
    if lstat_kind == "notfile":
        if fault == "skip precheck":
            return ("blocked", "fifo-open")
        return ("error", f"{label} is not a regular file; refusing to load")
    return ("proceed",)


PRECHECK_FAULTS = ("skip precheck", "missing file rejected at precheck")


def precheck_rows():
    items = []
    for lstat_kind in ("regular", "symlink", "notfile", "enoent", "eacces"):
        for label in ("State", "Policy"):
            items.append((f"{lstat_kind}-{label}", (lstat_kind, label)))
    return observable_rows(computed_rows(items, precheck_model), precheck_model, PRECHECK_FAULTS)


matrix(SECURE, "state-file-precheck-outcomes", (
    "async function precheckStateFile(file: string, label: string): Promise<void> {",
    "st = await lstat(file);",
    "if (errnoCode(error) === \"ENOENT\") return;",
    "if (st.isSymbolicLink()) throw new Error(`${label} is a symlink; refusing to load`);",
    "if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);",
), precheck_rows(), precheck_model, PRECHECK_FAULTS, gap=700)


def read_order_model(state, fault):
    # state: (precheck_kind, max_bytes_kind, require_private, file_present_after)
    precheck_kind, max_bytes_kind, require_private, present = state
    pre = precheck_model((precheck_kind, "State"), fault)
    if pre[0] == "error":
        return ("precheck-error", pre[1])
    if pre[0] == "blocked":
        return ("blocked", "fifo-open")
    # Precheck runs before the maxBytes validation in production.
    if max_bytes_kind == "invalid" or (require_private and max_bytes_kind == "undefined"):
        if fault == "validate maxBytes before precheck" and precheck_kind in ("symlink", "notfile", "eacces"):
            return ("error", "invalid_state_file_max_bytes")
        return ("error", "invalid_state_file_max_bytes")
    if not present:
        return ("null",)
    return ("content",)


READ_ORDER_FAULTS = ("skip precheck", "validate maxBytes before precheck")


def read_order_rows():
    items = []
    for precheck_kind, max_bytes_kind, require_private, present in product(
        ("regular", "missing", "symlink", "notfile"),
        ("undefined", "valid", "invalid"),
        (True, False),
        (True, False),
    ):
        # "missing" maps to the enoent precheck path.
        mapped = "enoent" if precheck_kind == "missing" else precheck_kind
        items.append((f"pre-{precheck_kind}-max-{max_bytes_kind}-priv-{require_private}-present-{present}",
                      (mapped, max_bytes_kind, require_private, present)))
    return observable_rows(
        computed_rows(items, read_order_model), read_order_model, READ_ORDER_FAULTS)


matrix(SECURE, "state-file-read-precheck-before-maxbytes", (
    "await precheckStateFile(file, label);",
    "if (maxBytes !== undefined && (!Number.isInteger(maxBytes) || maxBytes < 1)) throw new Error(\"invalid_state_file_max_bytes\");",
    "if (options.requirePrivate && maxBytes === undefined) throw new Error(\"invalid_state_file_max_bytes\");",
    "handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);",
    "if (code === \"ENOENT\") return null;",
), read_order_rows(), read_order_model, READ_ORDER_FAULTS, gap=1000)


# --- Policy: max_range_days clamp -----------------------------------------------------------

def _js_number(value_kind, value):
    if value_kind in ("nan", "undefined"):
        return float("nan")
    if value_kind == "nan2":
        return float("nan")
    if value_kind == "infinity":
        return float("inf")
    if value_kind == "numeric-string":
        return float(value)
    if value_kind == "empty-string":
        return 0.0
    if value_kind == "null":
        return 0.0
    if value_kind == "boolean-true":
        return 1.0
    return float(value)


def policy_days_model(state, fault):
    # state: (kind, value)
    kind, value = state
    days = _js_number(kind, value)
    import math
    if not math.isfinite(days):
        return 14
    if days < 1:
        return 14 if fault == "below-range falls back to wide default" else 1
    if days <= 31:
        if fault == "do not floor days":
            return int(days) if days == int(days) else days
        return max(1, int(math.floor(days)))
    return 31 if fault == "above-range clamps to thirty-one" else 14


DAYS_FAULTS = (
    "below-range falls back to wide default", "above-range clamps to thirty-one", "do not floor days",
)


def policy_days_rows():
    values = [
        ("nan", None), ("undefined", None), ("infinity", None),
        ("number", 0), ("number", -5), ("number", 0.5), ("number", 1),
        ("number", 1.9), ("number", 14), ("number", 31), ("number", 31.5),
        ("number", 32), ("number", 100), ("numeric-string", "20"),
        ("empty-string", ""), ("null", None), ("boolean-true", True),
        ("number", 30.9), ("number", -0.5),
    ]
    items = [(f"days-{i}-{kind}", (kind, value)) for i, (kind, value) in enumerate(values)]
    return observable_rows(
        computed_rows(items, policy_days_model), policy_days_model, DAYS_FAULTS)


matrix(POLICY, "policy-max-range-days-clamp", (
    "const days = Number(raw?.max_range_days);",
    "const max_range_days = !Number.isFinite(days) ? 14 : days < 1 ? 1 : days <= 31 ? Math.max(1, Math.floor(days)) : 14;",
), policy_days_rows(), policy_days_model, DAYS_FAULTS, gap=400)


# --- Policy: allow-map address normalisation --------------------------------------------------

_ADDR_RE = re.compile(r"^0x[0-9a-f]{40}$")


def policy_allow_model(state, fault):
    # state: tuple of (address_raw, scopes_tuple) entries in object order.
    seen = set()
    allow = {}
    for address_raw, scopes in state:
        actor = address_raw.lower()
        if not _ADDR_RE.match(actor):
            continue
        if actor in seen:
            if fault != "keep first duplicate actor":
                allow.pop(actor, None)
            continue
        seen.add(actor)
        allow[actor] = tuple(s for s in scopes if isinstance(s, str))
    return tuple(sorted(allow.items()))


ALLOW_FAULTS = ("keep first duplicate actor",)


def policy_allow_rows():
    addr_a = "0x" + "a" * 40
    addr_a_upper = "0x" + "A" * 40
    addr_b = "0x" + "b" * 40
    items = [
        ("single", ((addr_a, ("calendar.free_busy",)),)),
        ("uppercase-normalised", ((addr_a_upper, ("task.run",)),)),
        ("duplicate-case-variant", ((addr_a_upper, ("task.run",)), (addr_a, ("email.receipt",)))),
        ("bad-address", (("0x1234", ("task.run",)),)),
        ("non-address", (("alice", ("task.run",)),)),
        ("two-actors", ((addr_a, ("task.run",)), (addr_b, ("email.receipt",)))),
        ("empty", ()),
        ("bad-then-good", (("nope", ("x",)), (addr_b, ("task.run",)))),
    ]
    return observable_rows(
        computed_rows(items, policy_allow_model), policy_allow_model, ALLOW_FAULTS)


matrix(POLICY, "policy-allow-address-normalisation", (
    "const actor = address.toLowerCase();",
    "if (!/^0x[0-9a-f]{40}$/.test(actor)) continue;",
    "if (seen.has(actor)) {",
    "delete allow[actor];",
    "allow[address.toLowerCase()] = scopes",
), policy_allow_rows(), policy_allow_model, ALLOW_FAULTS, gap=700)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
