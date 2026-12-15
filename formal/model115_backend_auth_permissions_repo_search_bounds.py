"""Wave 178A finite auth, room read, and Git output contracts."""

from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import product
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave178a-backend-auth-permissions-repo-search"
OTP = "backend/app/auth/email_otp.py"
GOOGLE = "backend/app/auth/google_oauth.py"
AUTH = "backend/app/auth/routes.py"
SECURITY = "backend/app/core/security.py"
PERMISSIONS = "backend/app/permissions/service.py"
SEARCH = "backend/app/api/search.py"
BOOTSTRAP = "backend/app/api/room_bootstrap.py"
REPO = "backend/app/repository/service.py"


def cases(path, fragments, step, rows, *, actions=("evaluate",), gap=450):
    for name, initial, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        invariant = f"{name} yields {expected!r}"
        yield TransitionCase(path, SourceCase(name, invariant, mutation, fragments, gap),
                             initial, actions, transition, expected)


@dataclass(frozen=True)
class Otp:
    attempts: int | None
    now: int = 0
    deadline: int = 60
    accepted: int = 0
    result: str = ""


def verify_otp(state, action, mutation):
    if action == "tick":
        return replace(state, now=state.now + 1)
    if action == "malformed" and mutation != "charge malformed input":
        return replace(state, result="malformed")
    if state.attempts is None or (
        state.now >= state.deadline and mutation != "accept expired OTP"
    ):
        return replace(state, attempts=None, result="missing")
    if action in ("first verifier", "second verifier", "match"):
        remaining = state.attempts if mutation == "retain matched OTP" else None
        return replace(state, attempts=remaining, accepted=state.accepted + 1, result="matched")
    attempts = state.attempts + 1
    if attempts >= 5 and mutation != "retain exhausted OTP":
        return replace(state, attempts=None, result="locked")
    return replace(state, attempts=attempts, result="mismatch")


def otp_cases():
    for attempts in range(5):
        for storage, fragments in (
            ("redis", ("if stored == ARGV[1] then", "redis.call('DEL', KEYS[1])", "return 0")),
            ("memory", ("if hmac.compare_digest(stored_digest, expected_digest):",
                        "_fallback_codes.pop(c_key, None)", "return")),
        ):
            yield from cases(OTP, fragments, verify_otp, (
                (f"otp-{storage}-single-use-after-{attempts}-misses", Otp(attempts),
                 Otp(None, accepted=1, result="missing"), "retain matched OTP"),
            ), actions=(("first verifier", "second verifier"), ("first verifier", "second verifier")))
        yield from cases(OTP, ("if not _otp_code_is_canonical(code):", "expected_digest = _otp_digest",
                              "entry = _fallback_codes.get(c_key)"), verify_otp, (
            (f"otp-malformed-preserves-attempts-{attempts}", Otp(attempts),
             Otp(attempts, result="malformed"), "charge malformed input"),
        ), actions=("malformed",), gap=1450)
    for start in (0, 1, 2, 3, 4):
        for storage, fragments in (
            ("redis", ("attempts = attempts + 1", "if attempts >= max_attempts then",
                       "redis.call('DEL', KEYS[1])", "return 2")),
            ("memory", ("attempts += 1", "if attempts >= MAX_OTP_ATTEMPTS:",
                        "_fallback_codes.pop(c_key, None)")),
        ):
            yield from cases(OTP, fragments, verify_otp, (
                (f"otp-{storage}-exhaustion-from-{start}", Otp(start),
                 Otp(None, result="missing"), "retain exhausted OTP"),
            ), actions=("wrong",) * (5 - start) + ("match",))
    for now, ticks in ((59, 1), (60, 0), (61, 0)):
        yield from cases(OTP, ("if now >= expires_at:", "_fallback_codes.pop(c_key, None)",
                              "if hmac.compare_digest(stored_digest, expected_digest):"), verify_otp, (
            (f"otp-memory-expiry-from-{now}", Otp(2, now), Otp(None, now + ticks, result="missing"),
             "accept expired OTP"),
        ), actions=("tick",) * ticks + ("match",))


def google_claims(state, _action, mutation):
    verified, email_valid = state
    if verified is not True and mutation != "accept unverified email":
        return "401"
    if not email_valid and mutation != "accept malformed email":
        return "401"
    return "identity"


def google_login(state, _action, mutation):
    branch, user, active, verified, bound, conflict = state
    if branch == "linked":
        if user != "human" and mutation != "accept invalid linked user":
            return "401"
    elif branch == "email":
        if user != "human" and mutation != "bind nonhuman":
            return "409"
        if not active and mutation != "accept inactive":
            return "401"
        if not verified and mutation != "bind unverified local email":
            return "409"
        if bound and mutation != "replace existing provider binding":
            return "409"
        if conflict and mutation != "accept conflicting commit":
            return "rollback 409"
        return "bind"
    elif branch == "winner" and user != "human" and mutation != "accept invalid winner":
        return "rollback 409"
    if not active and mutation != "accept inactive":
        return "401"
    if branch == "winner" and conflict and mutation != "accept conflicting commit":
        return "rollback 409"
    return "login"


def current_user(state, _action, mutation):
    credentials, actual, token_type, active = state
    if not credentials and mutation != "allow missing credentials":
        return "authentication required"
    if actual is None and mutation != "allow unknown user":
        return "user missing"
    if token_type != actual and mutation != "ignore account type":
        return "type mismatch"
    if not active and mutation != "accept inactive":
        return "inactive"
    return "authenticated"


def email_login(state, _action, mutation):
    otp_available, user_type, active = state
    if not otp_available:
        return False, 400
    if user_type != "human" and mutation != "accept nonhuman login":
        return mutation == "leave rejected OTP usable", 401
    if not active and mutation != "accept inactive login":
        return mutation == "leave rejected OTP usable", 401
    return False, 200


def auth_cases():
    yield from cases(AUTH, ("async def login_with_email_code(", "await verify_and_consume_email_otp(",
                           "user = await _find_user_by_email(db, normalized_email)",
                           'if user is None or user.user_type != "human":',
                           'if not getattr(user, "is_active", True):'), email_login, (
        ("email-login-missing-user-consumes-code", (True, None, True), (False, 401), "leave rejected OTP usable"),
        ("email-login-inactive-human-consumes-code", (True, "human", False), (False, 401), "leave rejected OTP usable"),
        ("email-login-nonhuman-rejected", (True, "agent", True), (False, 401), "accept nonhuman login"),
        ("email-login-inactive-rejected", (True, "human", False), (False, 401), "accept inactive login"),
    ))
    for label, value in (("false", False), ("string", "true"), ("numeric", 1), ("missing", None)):
        yield from cases(GOOGLE, ('claims.get("email_verified") is not True:',
                                 'normalize_and_validate_email(claims.get("email", ""))'), google_claims, (
            (f"google-verified-claim-{label}", (value, True), "401", "accept unverified email"),
        ))
    yield from cases(GOOGLE, ('normalize_and_validate_email(claims.get("email", ""))',
                             "except HTTPException:", "status_code=401"), google_claims, (
        ("google-rejects-invalid-email", (True, False), "401", "accept malformed email"),
    ))
    yield from cases(AUTH, ("if oauth_link is not None:", "user = await db.get(User, oauth_link.user_id)",
                           'if user is None or user.user_type != "human":',
                           'if not getattr(user, "is_active", True):'), google_login, (
        ("google-linked-missing", ("linked", None, True, True, False, False), "401", "accept invalid linked user"),
        ("google-linked-agent", ("linked", "agent", True, True, False, False), "401", "accept invalid linked user"),
        ("google-linked-inactive", ("linked", "human", False, True, False, False), "401", "accept inactive"),
    ))
    yield from cases(AUTH, ('if existing_user.user_type != "human":', 'if not getattr(existing_user, "is_active", True):',
                           "if existing_user.email_verified_at is None:",
                           'if await _has_provider_binding(db, user_id=existing_user.id, provider="google"):'),
                     google_login, (
        ("google-email-agent", ("email", "agent", True, True, False, False), "409", "bind nonhuman"),
        ("google-email-inactive", ("email", "human", False, True, False, False), "401", "accept inactive"),
        ("google-email-unverified", ("email", "human", True, False, False, False), "409", "bind unverified local email"),
        ("google-email-already-bound", ("email", "human", True, True, True, False), "409",
         "replace existing provider binding"),
    ))
    yield from cases(AUTH, ("await db.commit()", "except IntegrityError:", "await db.rollback()",
                           'raise HTTPException(status_code=409, detail="Google 账号绑定冲突，请重试")'),
                     google_login, (
        ("google-email-binding-conflict", ("email", "human", True, True, False, True),
         "rollback 409", "accept conflicting commit"),
    ))
    yield from cases(AUTH, ("winner_user = await db.get(User, winner_link.user_id)",
                           'winner_user.user_type == "human"', 'if not getattr(winner_user, "is_active", True):',
                           "except IntegrityError:", "await db.rollback()"), google_login, (
        ("google-race-inactive-winner", ("winner", "human", False, True, False, False), "401", "accept inactive"),
        ("google-race-agent-winner", ("winner", "agent", True, True, False, False), "rollback 409", "accept invalid winner"),
        ("google-race-no-winner", ("winner", None, True, True, False, False), "rollback 409", "accept invalid winner"),
        ("google-race-winner-conflict", ("winner", "human", True, True, False, True), "rollback 409",
         "accept conflicting commit"),
    ))
    yield from cases(SECURITY, ("async def get_current_user(", "if credentials is None:",
                               "if user is None:", "if token_user_type != user.user_type:",
                               'if not getattr(user, "is_active", True):'), current_user, (
        ("bearer-missing", (False, "human", "human", True), "authentication required", "allow missing credentials"),
        ("bearer-unknown-user", (True, None, None, True), "user missing", "allow unknown user"),
        ("bearer-human-type-mismatch", (True, "human", "agent", True), "type mismatch", "ignore account type"),
        ("bearer-agent-type-mismatch", (True, "agent", "human", True), "type mismatch", "ignore account type"),
        ("bearer-inactive-human", (True, "human", "human", False), "inactive", "accept inactive"),
        ("bearer-inactive-agent", (True, "agent", "agent", False), "inactive", "accept inactive"),
    ))


ROLES = ("viewer", "member", "owner")


def room_access(state, _action, mutation):
    active, room, user, grants, minimum = state
    matching = [role for rid, uid, role in grants
                if (rid == room or mutation == "ignore room")
                and (uid == user or mutation == "ignore user")]
    if not active and mutation != "allow closed room":
        return "denied"
    if not matching or matching[0] not in ROLES:
        return "denied"
    rank = ROLES.index(matching[0])
    required = ROLES.index(minimum) if minimum in ROLES else 0
    return matching[0] if rank >= required or mutation == "skip rank check" else "denied"


def search_messages(state, _action, mutation):
    role, transport, query, room, cutoff, rows, offset, limit = state
    if role not in ROLES and mutation != "omit viewer gate":
        return "denied"
    if transport == "xmtp" and mutation != "query encrypted room":
        return "body_not_on_hub", (), 0
    allowed = all(ch in "\u200c\u200d" or unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                  for ch in query)
    if (not query.strip() or not allowed) and mutation != "allow invalid query":
        return "422"
    matched = [(at, mid) for rid, at, mid, body, sender in rows
               if (rid == room or mutation == "drop room filter")
               and (at >= cutoff or mutation == "drop retention filter")
               and (query.casefold() in body.casefold() or query.casefold() in sender.casefold())]
    ordered = [mid for _, mid in sorted(matched, key=lambda hit: (-hit[0], hit[1]))]
    page = tuple(ordered[offset:offset + limit])
    total = 0 if not page and mutation == "skip fallback count" else len(ordered)
    return "queried", page, total


def bootstrap(state, _action, mutation):
    room_id, rows = state
    candidates = sorted((row for row in rows if row[0] == room_id or (row[1] == room_id and row[2])),
                        key=lambda row: row[0] != room_id)[:2]
    if mutation == "pick first active alias":
        candidates = [row for row in candidates if row[2]]
    if not candidates or (len(candidates) > 1 and candidates[0][0] != room_id
                          and mutation != "allow ambiguous alias"):
        return "404"
    room, _, active, role, transport = candidates[0]
    if not active:
        return "404"
    if role not in ROLES and mutation != "allow invalid role":
        return "403"
    work = role in ("owner", "member") or mutation == "give viewer work states"
    invites = role == "owner" or mutation == "give nonowner redemptions"
    selects_plaintext = transport != "xmtp" or mutation == "select encrypted plaintext"
    return room, work, invites, selects_plaintext


def room_cases():
    for role, minimum in product(ROLES, repeat=2):
        if ROLES.index(role) < ROLES.index(minimum):
            yield from cases(PERMISSIONS, ('_ROLE_HIERARCHY = {"viewer": 0, "member": 1, "owner": 2}',
                                           "def ensure_room_role(", "_ROLE_HIERARCHY[permission.role] <"),
                             room_access, (
                (f"permission-{role}-below-{minimum}", (True, "r", "u", (("r", "u", role),), minimum),
                 "denied", "skip rank check"),
            ), gap=1600)
    for role in ROLES:
        yield from cases(PERMISSIONS, ("RoomPermission.room_id == Room.id,",
                                       "RoomPermission.user_id == user.id,", ".where(Room.id == room_id)"),
                         room_access, (
            (f"permission-{role}-other-room", (True, "r", "u", (("s", "u", role),), "viewer"),
             "denied", "ignore room"),
            (f"permission-{role}-other-user", (True, "r", "u", (("r", "v", role),), "viewer"),
             "denied", "ignore user"),
        ))
        yield from cases(PERMISSIONS, ("def ensure_room_role(", "or not room or not room.is_active:"),
                         room_access, (
            (f"permission-{role}-closed-room", (False, "r", "u", (("r", "u", role),), "viewer"),
             "denied", "allow closed room"),
        ), gap=600)
    rows = (("r", 10, "b", "term", ""), ("r", 10, "a", "", "term"),
            ("r", 9, "old", "term", ""), ("elsewhere", 11, "foreign", "term", ""))
    for role in ROLES:
        base = (role, "hub", "term", "r", 10, rows)
        yield from cases(SEARCH, ('await require_role(room.id, current_user, db, min_role="viewer")',
                                 'if room.transport == "xmtp":', '"reason": "body_not_on_hub"',
                                 "if not _search_query_is_clean(q):"), search_messages, (
            (f"search-{role}-encrypted-no-query", (role, "xmtp", *base[2:], 0, 20),
             ("body_not_on_hub", (), 0), "query encrypted room"),
            (f"search-{role}-encrypted-short-circuits-cleanliness", (role, "xmtp", "\x00", *base[3:], 0, 20),
             ("body_not_on_hub", (), 0), "query encrypted room"),
        ))
        yield from cases(SEARCH, ("Message.room_id == room.id,", "filters[-1] = Message.created_at >= cutoff",
                                 ".where(*filters)", ".order_by(Message.created_at.desc(), Message.id)"),
                         search_messages, (
            (f"search-{role}-same-room-only", (*base, 0, 20), ("queried", ("a", "b"), 2), "drop room filter"),
            (f"search-{role}-retention-cutoff", (*base, 1, 20), ("queried", ("b",), 2), "drop retention filter"),
        ))
        yield from cases(SEARCH, ("elif offset == 0:", "total = 0", "else:",
                                 "select(func.count()).select_from(Message).where(*filters)"), search_messages, (
            (f"search-{role}-offset-past-page", (*base, 2, 1), ("queried", (), 2), "skip fallback count"),
        ))
        yield from cases(BOOTSTRAP, ('encrypted_transport = room.transport == "xmtp"', "if encrypted_transport:",
                                    'task_query_expr = literal("")',
                                    "task_result_expr = literal(None, type_=A2ATask.result.type)"), bootstrap, (
            (f"bootstrap-{role}-never-selects-xmtp-task-plaintext", ("r", (("r", "alias", True, role, "xmtp"),)),
             ("r", role != "viewer", role == "owner", False), "select encrypted plaintext"),
        ), gap=700)
    for label, query in (("blank", " "), ("control", "a\x00"), ("format", "a\u202e"),
                         ("line-separator", "a\u2028"), ("paragraph-separator", "a\u2029")):
        yield from cases(SEARCH, ("def _search_query_is_clean(q: str)", "if not q.strip():",
                                 "unicodedata.category(ch) not in _SEARCH_FORBIDDEN_CATEGORIES"), search_messages, (
            (f"search-query-rejects-{label}", ("viewer", "hub", query, "r", 10, rows, 0, 20),
             "422", "allow invalid query"),
        ))
    for transport in ("hub", "xmtp"):
        yield from cases(SEARCH, ('await require_role(room.id, current_user, db, min_role="viewer")',
                                 'if room.transport == "xmtp":'), search_messages, (
            (f"search-{transport}-permission-before-response", (None, transport, "term", "r", 10, rows, 0, 20),
             "denied", "omit viewer gate"),
        ))
    yield from cases(BOOTSTRAP, (".order_by(case((Room.id == room_id, 0), else_=1))", ".limit(2)",
                                "if room_rows and room_rows[0][0].id == room_id:", "elif len(room_rows) == 1:",
                                "if room is None or not room.is_active:"), bootstrap, (
        ("bootstrap-closed-exact-id-beats-active-name",
         ("r", (("r", "old", False, "owner", "hub"), ("s", "r", True, "owner", "hub"))),
         "404", "pick first active alias"),
        ("bootstrap-ambiguous-active-name",
         ("alias", (("r", "alias", True, "owner", "hub"), ("s", "alias", True, "owner", "hub"))),
         "404", "allow ambiguous alias"),
    ))
    yield from cases(BOOTSTRAP, ('if permission.role not in ("owner", "member", "viewer"):',), bootstrap, (
        ("bootstrap-invalid-role", ("r", (("r", "alias", True, "guest", "hub"),)), "403", "allow invalid role"),
    ))
    yield from cases(BOOTSTRAP, ("work_states = None", 'if role in ("owner", "member"):', "get_seat_work_states_batch"),
                     bootstrap, (
        ("bootstrap-viewer-has-no-work-states", ("r", (("r", "alias", True, "viewer", "hub"),)),
         ("r", False, False, True), "give viewer work states"),
    ))
    for role in ("viewer", "member"):
        yield from cases(BOOTSTRAP, ("tail_statement = task_select", 'if role == "owner":', "ranked_redemptions = select("),
                         bootstrap, (
            (f"bootstrap-{role}-has-no-invite-redemptions", ("r", (("r", "alias", True, role, "hub"),)),
             ("r", role == "member", False, True), "give nonowner redemptions"),
        ))


def git_output(state, action, mutation):
    stdout, stderr, status = state
    if status != "running":
        return state
    stream, amount = action.split()
    if stream == "deadline":
        return stdout, stderr, "running" if mutation == "ignore deadline" else "timed out"
    size = int(amount)
    if stream == "stdout":
        if stdout + size > 65536 and mutation != "ignore stdout cap":
            return 65536, stderr, "truncated"
        return stdout + size, stderr, status
    return stdout, stderr + size if mutation == "ignore stderr cap" else min(stderr + size, 8192), status


def complete_git_lines(state, _action, mutation):
    text, truncated = state
    lines = text.splitlines()
    if truncated and text and not text.endswith(("\n", "\r")) and mutation != "keep partial line":
        lines = lines[:-1]
    if len(lines) > 1000 and mutation != "ignore entry cap":
        return len(lines[:1000]), True
    return len(lines), truncated


def git_log(state, _action, mutation):
    limit, fields = state
    if mutation != "ignore log limit cap":
        limit = max(1, min(50, limit))
    commits = []
    for index in range(0, len(fields), 6):
        record = fields[index:index + 6]
        if len(record) < 5 or not record[0] or len(commits) >= limit:
            break
        if len(record) == 5 and mutation != "allow incomplete record":
            break
        if len(record) == 6 and record[-1] and mutation != "allow nonempty terminator":
            break
        commits.append(record[0])
    return len(commits), commits[-1] if commits else None


def git_cases():
    complete = ("hash", "author", "email", "date", "message", "")
    yield from cases(REPO, ('fields = raw.text.split("\\x00")',
                           "while index + 5 < len(fields) and len(commits) < bounded_limit:",
                           'if fields[index + 5] != "" or not commit_hash:'), git_log, (
        ("repo-log-discards-incomplete-first-record", (10, complete[:-1]), (0, None), "allow incomplete record"),
        ("repo-log-discards-incomplete-tail", (10, complete + complete[:-1]), (1, "hash"), "allow incomplete record"),
        ("repo-log-stops-at-nonempty-terminator", (10, complete[:-1] + ("partial",)), (0, None),
         "allow nonempty terminator"),
    ), gap=600)
    yield from cases(REPO, ("bounded_limit = max(1, min(50, bounded_limit))",
                           'f"-{bounded_limit}",'), git_log, (
        ("repo-log-clamps-requested-limit", (51, complete * 51), (50, "hash"), "ignore log limit cap"),
    ))
    for left, right in ((0, 65537), (1, 65536), (65535, 2), (65536, 1)):
        yield from cases(REPO, ("keep = max(0, _MAX_OUTPUT_BYTES - before)", "if stdout_size > _MAX_OUTPUT_BYTES:",
                               "truncated = True", "self._kill_process_group(process)"), git_output, (
            (f"repo-stdout-overflow-after-{left}", (0, 0, "running"), (65536, 0, "truncated"), "ignore stdout cap"),
        ), actions=(f"stdout {left}", f"stdout {right}", "stdout 1"))
    for left, right in ((0, 8193), (8191, 2), (8192, 1)):
        yield from cases(REPO, ("stderr_size += len(chunk)", "keep = max(0, _MAX_STDERR_BYTES - before)",
                               "stderr_parts.append(chunk[:keep])"), git_output, (
            (f"repo-stderr-cap-after-{left}", (0, 0, "running"), (0, 8192, "running"), "ignore stderr cap"),
        ), actions=(f"stderr {left}", f"stderr {right}"))
    for size in (0, 1, 65536):
        yield from cases(REPO, ("remaining = deadline - time.monotonic()", "if remaining <= 0:",
                               "timed_out = True", "self._kill_process_group(process)"), git_output, (
            (f"repo-deadline-after-{size}-stdout-bytes", (0, 0, "running"), (size, 0, "timed out"), "ignore deadline"),
        ), actions=(f"stdout {size}", "deadline 0"))
    for count in (0, 1, 10, 999):
        yield from cases(REPO, ("def _complete_lines(", 'not output.text.endswith(("\\n", "\\r")):',
                               "lines = lines[:-1]"), complete_git_lines, (
            (f"repo-discards-partial-line-after-{count}", (" M file\n" * count + " M par", True),
             (count, True), "keep partial line"),
        ))
    for count in (1001, 1002, 1200):
        yield from cases(REPO, ("if len(lines) > _MAX_LIST_ENTRIES:", "lines = lines[:_MAX_LIST_ENTRIES]",
                               "truncated = True"), complete_git_lines, (
            (f"repo-file-list-cap-at-{count}", (" M file\n" * count, False), (1000, True), "ignore entry cap"),
        ))


TRANSITIONS = (*otp_cases(), *auth_cases(), *room_cases(), *git_cases())
SOURCE_CASES = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_CASES[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
