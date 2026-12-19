"""Bounded stable backend & xmtp-member invariants (model129).

Anchors only stable merged production files that do NOT overlap with concurrent
Wave 180B (rooms.py, routines/**, invites.py, templates/**, auth/**, share/**,
presence/**), Wave 183D (helper/up.ts, helper/activitySync.ts,
helper/discoverAssistants.ts, ledger.ts, pairingCredentials.ts,
runtime/config.ts, runtime/maintenance.ts, outbox.ts, executor.ts), or
Wave 185C (CommandPalette*, QuickSwitcher*, search modals).
"""

import ipaddress
import math
import re
from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave192a-backend-member-stable-invariants"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

WORK_STATE_BE = "backend/app/helper/work_state.py"
SSE_QUOTA = "backend/app/a2a/sse_global_quota.py"
URL_POLICY = "backend/app/a2a/url_policy.py"
REVOCATION_BE = "backend/app/helper/service_revocation.py"

RULES_ENGINE = "workers/xmtp-member/src/rulesEngine.ts"
LOCAL_GUARD = "workers/xmtp-member/src/localGuard.ts"
OUTBOUND_FILTER = "workers/xmtp-member/src/outboundFilter.ts"
TURN_POLICY = "workers/xmtp-member/src/turnPolicy.ts"
WORK_STATE_TS = "workers/xmtp-member/src/workState.ts"
TRUST_FRAME = "workers/xmtp-member/src/trustFrame.ts"

MAX_ORDERING_INT = 2**53 - 1
WORK_STATE_TTL_NS = 900 * 1_000_000_000
COOLOFF_SECONDS = 60.0


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# --- backend/app/helper/work_state.py: WorkStateUpdate ordering validation ----

def work_state_update_valid(state, fault):
    # state: (work_state, epoch, seq)
    ws, epoch, seq = state
    if ws not in ("idle", "working", "blocked", "needs_review"):
        return False
    for val in (epoch, seq):
        if val is None:
            continue
        if isinstance(val, bool) and fault != "accept-bool-ordering":
            return False
        if type(val) is not int and not (isinstance(val, bool) and fault == "accept-bool-ordering"):
            return False
        if val <= 0 and fault != "allow-nonpositive-ordering":
            return False
        if val > MAX_ORDERING_INT and fault != "allow-unsafe-js-int":
            return False
    if ((epoch is None) != (seq is None)) and fault != "allow-unpaired-ordering":
        return False
    return True


WS_UPDATE_FAULTS = (
    "accept-bool-ordering",
    "allow-nonpositive-ordering",
    "allow-unsafe-js-int",
    "allow-unpaired-ordering",
)


def ws_update_rows():
    items = [
        ("valid-legacy-idle", ("idle", None, None)),
        ("valid-ordered-working", ("working", 1, 1)),
        ("valid-max-ordered", ("needs_review", MAX_ORDERING_INT, MAX_ORDERING_INT)),
        ("bool-epoch", ("working", True, 1)),
        ("bool-seq", ("blocked", 1, False)),
        ("zero-epoch", ("working", 0, 1)),
        ("zero-seq", ("working", 1, 0)),
        ("neg-epoch", ("working", -1, 1)),
        ("neg-seq", ("working", 1, -5)),
        ("overflow-epoch", ("working", MAX_ORDERING_INT + 1, 1)),
        ("overflow-seq", ("working", 1, MAX_ORDERING_INT + 1)),
        ("epoch-only", ("working", 2, None)),
        ("seq-only", ("working", None, 3)),
        ("float-epoch", ("working", 1.5, 1)),
        ("invalid-state", ("done", 1, 1)),
    ]
    return observable_rows(
        computed_rows(items, work_state_update_valid), work_state_update_valid, WS_UPDATE_FAULTS
    )


matrix(WORK_STATE_BE, "work-state-update-ordering-bounds", (
    "MAX_ORDERING_INTEGER = 2**53 - 1",
    'if type(value) is not int or value <= 0 or value > MAX_ORDERING_INTEGER:',
    'raise ValueError("invalid ordering integer")',
    "if (self.epoch is None) != (self.seq is None):",
    'raise ValueError("epoch and seq must be supplied together")',
), ws_update_rows(), work_state_update_valid, WS_UPDATE_FAULTS, gap=2500)


# --- backend/app/helper/work_state.py: _write_accepted / _record_is_newer -----

def write_accepted(state, fault):
    # state: (cand_ts, cand_ord, cur_ts, cur_ord)
    cand_ts, cand_ord, cur_ts, cur_ord = state
    if cand_ord is not None and cur_ord is not None:
        ce, cs = cand_ord
        re_, rs = cur_ord
        if ce != re_:
            if fault == "ignore-epoch-compare":
                return cs > rs
            return ce > re_
        if fault == "accept-equal-seq":
            return cs >= rs
        return cs > rs
    if fault == "strict-ts-only":
        return cand_ts > cur_ts
    return cand_ts >= cur_ts


WRITE_ACCEPT_FAULTS = ("ignore-epoch-compare", "accept-equal-seq", "strict-ts-only")


def write_accept_rows():
    items = [
        ("same-epoch-newer-seq", (100, (2, 5), 200, (2, 4))),
        ("same-epoch-equal-seq", (200, (2, 5), 100, (2, 5))),
        ("same-epoch-older-seq", (200, (2, 4), 100, (2, 5))),
        ("newer-epoch-lower-seq", (100, (3, 1), 200, (2, 99))),
        ("older-epoch-higher-seq", (200, (1, 99), 100, (2, 1))),
        ("legacy-newer-ts", (200, None, 100, None)),
        ("legacy-equal-ts", (100, None, 100, None)),
        ("legacy-older-ts", (99, None, 100, None)),
        ("mixed-cand-ordered-equal-ts", (100, (1, 1), 100, None)),
        ("mixed-cur-ordered-equal-ts", (100, None, 100, (1, 1))),
        ("mixed-cand-ordered-newer-ts", (150, (1, 1), 100, None)),
        ("mixed-cur-ordered-older-ts", (90, None, 100, (1, 1))),
    ]
    return observable_rows(
        computed_rows(items, write_accepted), write_accepted, WRITE_ACCEPT_FAULTS
    )


matrix(WORK_STATE_BE, "work-state-write-acceptance-ordering", (
    "def _write_accepted(candidate: _StoredRecord, current: _StoredRecord) -> bool:",
    "if candidate.ordering is not None and current.ordering is not None:",
    "if candidate.ordering.epoch != current.ordering.epoch:",
    "return candidate.ordering.epoch > current.ordering.epoch",
    "return candidate.ordering.seq > current.ordering.seq",
    "return candidate.updated_at >= current.updated_at",
), write_accept_rows(), write_accepted, WRITE_ACCEPT_FAULTS, gap=500)


# --- backend/app/helper/work_state.py: _select_record mirror/remote merge -----

def select_record(state, fault):
    # state: (remote_state, remote_live, remote_newer, mirror_state, mirror_live, mirror_dirty, remote_auth)
    r_state, r_live, r_newer, m_state, m_live, m_dirty, r_auth = state
    remote = r_state if (r_live or fault == "keep-expired-remote") else None
    mirror = m_state if m_live else None
    if r_auth and remote is None and mirror is not None:
        if (not m_dirty) or fault == "clear-dirty-mirror-on-absent-remote":
            if fault != "resurrect-clean-mirror":
                mirror = None
    latest = mirror
    if remote is not None and (latest is None or r_newer or fault == "remote-always-overwrites"):
        latest = remote
    if latest is None or latest == "idle":
        return "idle"
    return latest


SELECT_FAULTS = (
    "keep-expired-remote",
    "clear-dirty-mirror-on-absent-remote",
    "resurrect-clean-mirror",
    "remote-always-overwrites",
)


def select_rows():
    items = []
    for r_state, r_live, r_newer, m_state, m_live, m_dirty, r_auth in product(
        (None, "working", "blocked"),
        (True, False),
        (True, False),
        (None, "idle", "needs_review"),
        (True, False),
        (True, False),
        (True, False),
    ):
        state = (r_state, r_live, r_newer, m_state, m_live, m_dirty, r_auth)
        items.append((
            f"rs-{r_state}-rl-{r_live}-rn-{r_newer}-ms-{m_state}-ml-{m_live}-md-{m_dirty}-ra-{r_auth}",
            state,
        ))
    # Keep every observable row from the bounded state space.
    return list(observable_rows(computed_rows(items, select_record), select_record, SELECT_FAULTS))


matrix(WORK_STATE_BE, "work-state-select-record-authoritative-merge", (
    "if remote is not None and not _is_live(remote, now_ns):",
    "remote = None",
    "if remote_authoritative and remote is None and mirrored is not None and not mirrored.dirty:",
    "_fallback.pop(key, None)",
    "mirrored = None",
    "if remote is not None and (latest is None or _record_is_newer(remote, latest)):",
    'if latest is None or latest.work_state == "idle":',
    'return SeatWorkStateRecord("idle", None)',
), select_rows(), select_record, SELECT_FAULTS, gap=600)


# --- backend/app/helper/work_state.py: Redis circuit breaker ------------------

def breaker_allows(state, fault):
    # state: (breaker_state, elapsed_seconds)
    bs, elapsed = state
    if bs == "open":
        if elapsed < COOLOFF_SECONDS and fault != "ignore-cooloff":
            return (False, "open")
        next_state = "half-open" if fault != "skip-half-open" else "closed"
        return (True, next_state)
    return (True, bs)


BREAKER_FAULTS = ("ignore-cooloff", "skip-half-open")


def breaker_rows():
    items = [
        ("closed-0", ("closed", 0.0)),
        ("closed-120", ("closed", 120.0)),
        ("half-open-10", ("half-open", 10.0)),
        ("open-0", ("open", 0.0)),
        ("open-30", ("open", 30.0)),
        ("open-59", ("open", 59.9)),
        ("open-60", ("open", 60.0)),
        ("open-120", ("open", 120.0)),
    ]
    return observable_rows(computed_rows(items, breaker_allows), breaker_allows, BREAKER_FAULTS)


matrix(WORK_STATE_BE, "work-state-redis-circuit-breaker", (
    "def _breaker_allows_attempt(now: float) -> bool:",
    "if _redis_state == _STATE_OPEN:",
    "if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:",
    "return False",
    '_set_redis_state(_STATE_HALF_OPEN, "(probing Redis)")',
    "return True",
), breaker_rows(), breaker_allows, BREAKER_FAULTS, gap=400)


# --- backend/app/a2a/sse_global_quota.py: timing, admission, sweep bounds -----

def quota_timing_valid(state, fault):
    lease_s, renew_s, db_timeout = state
    for v in (lease_s, renew_s, db_timeout):
        if not math.isfinite(v) or v <= 0:
            return False
    if renew_s >= lease_s and fault != "allow-renew-gte-lease":
        return False
    if lease_s > 86400 and fault != "allow-ttl-over-day":
        return False
    if db_timeout > 30 and fault != "allow-timeout-over-30":
        return False
    return True


TIMING_FAULTS = ("allow-renew-gte-lease", "allow-ttl-over-day", "allow-timeout-over-30")


def timing_rows():
    items = [
        ("default", (30.0, 10.0, 3.0)),
        ("equal-renew-lease", (30.0, 30.0, 3.0)),
        ("renew-gt-lease", (10.0, 12.0, 3.0)),
        ("ttl-exact-day", (86400.0, 60.0, 3.0)),
        ("ttl-over-day", (86401.0, 60.0, 3.0)),
        ("timeout-exact-30", (30.0, 10.0, 30.0)),
        ("timeout-over-30", (30.0, 10.0, 30.5)),
        ("nan-lease", (float("nan"), 10.0, 3.0)),
        ("inf-timeout", (30.0, 10.0, float("inf"))),
        ("zero-renew", (30.0, 0.0, 3.0)),
        ("neg-lease", (-1.0, 10.0, 3.0)),
    ]
    return observable_rows(computed_rows(items, quota_timing_valid), quota_timing_valid, TIMING_FAULTS)


matrix(SSE_QUOTA, "sse-global-quota-timing-bounds", (
    "if any(not math.isfinite(value) or value <= 0 for value in",
    "(lease_seconds, renew_seconds, db_timeout)) or renew_seconds >= lease_seconds or lease_seconds > 86400 or db_timeout > 30:",
    'raise ValueError("Invalid quota timing")',
), timing_rows(), quota_timing_valid, TIMING_FAULTS, gap=300)


def quota_acquire(state, fault):
    # state: (total_active, personal_active)
    total, personal = state
    total_cap = 64 if fault != "off-by-one-total" else 65
    personal_cap = 4 if fault != "off-by-one-personal" else 5
    if total >= total_cap:
        return "exceeded"
    if personal >= personal_cap and fault != "skip-personal-cap":
        return "exceeded"
    return "admitted"


ACQUIRE_FAULTS = ("off-by-one-total", "off-by-one-personal", "skip-personal-cap")


def acquire_rows():
    items = [
        ("empty", (0, 0)),
        ("total-63-p-0", (63, 0)),
        ("total-63-p-3", (63, 3)),
        ("total-63-p-4", (63, 4)),
        ("total-64-p-0", (64, 0)),
        ("total-64-p-3", (64, 3)),
        ("total-64-p-4", (64, 4)),
        ("total-10-p-4", (10, 4)),
        ("total-10-p-5", (10, 5)),
        ("total-65-p-1", (65, 1)),
    ]
    return observable_rows(computed_rows(items, quota_acquire), quota_acquire, ACQUIRE_FAULTS)


matrix(SSE_QUOTA, "sse-global-quota-admission-limits", (
    "MAX_STREAMS = 64",
    "MAX_USER_STREAMS = 4",
    "if total >= MAX_STREAMS or personal >= MAX_USER_STREAMS:",
    "raise QuotaExceeded()",
), acquire_rows(), quota_acquire, ACQUIRE_FAULTS, gap=6000)


def quota_sweep_limit(state, fault):
    limit = state
    if isinstance(limit, bool) and fault != "accept-bool-limit":
        return False
    if type(limit) is not int and not (isinstance(limit, bool) and fault == "accept-bool-limit"):
        return False
    if limit < 1 and fault != "allow-zero-sweep":
        return False
    if limit > 1024 and fault != "allow-unbounded-sweep":
        return False
    return True


SWEEP_FAULTS = ("accept-bool-limit", "allow-zero-sweep", "allow-unbounded-sweep")


def sweep_rows():
    items = [
        ("bool-true", True),
        ("bool-false", False),
        ("zero", 0),
        ("neg", -1),
        ("one", 1),
        ("default-256", 256),
        ("max-1024", 1024),
        ("over-1025", 1025),
        ("float", 10.0),
    ]
    return observable_rows(computed_rows(items, quota_sweep_limit), quota_sweep_limit, SWEEP_FAULTS)


matrix(SSE_QUOTA, "sse-global-quota-sweep-bounds", (
    "async def sweep(self, db: AsyncSession, *, limit: int = 256) -> int:",
    "if type(limit) is not int or not 1 <= limit <= 1024:",
    'raise ValueError("Invalid quota sweep bound")',
), sweep_rows(), quota_sweep_limit, SWEEP_FAULTS, gap=300)


def quota_tx_gate(state, fault):
    # state: (in_tx, is_autocommit, dialect, isolation_or_tz_ok)
    in_tx, autocommit, dialect, iso_or_tz_ok = state
    if in_tx and fault != "reuse-caller-tx":
        return False
    if autocommit and fault != "allow-autocommit":
        return False
    if dialect == "postgresql":
        return iso_or_tz_ok or fault == "allow-non-rc-pg"
    if dialect == "sqlite":
        return iso_or_tz_ok or fault == "allow-naive-sqlite-clock"
    return fault == "allow-unknown-dialect"


TX_FAULTS = (
    "reuse-caller-tx",
    "allow-autocommit",
    "allow-non-rc-pg",
    "allow-naive-sqlite-clock",
    "allow-unknown-dialect",
)


def tx_rows():
    items = [
        (f"tx-{tx}-ac-{ac}-d-{d}-ok-{ok}", (tx, ac, d, ok))
        for tx, ac, d, ok in product(
            (True, False), (True, False), ("postgresql", "sqlite", "mysql"), (True, False)
        )
    ]
    return observable_rows(computed_rows(items, quota_tx_gate), quota_tx_gate, TX_FAULTS)


matrix(SSE_QUOTA, "sse-global-quota-transaction-isolation", (
    "if db.in_transaction():",
    "raise QuotaUnavailable()",
    "if connection.sync_connection._is_autocommit_isolation():",
    'if dialect == "postgresql":',
    'if await connection.get_isolation_level() != "READ COMMITTED":',
    'elif dialect == "sqlite":',
    "if not isinstance(now, datetime) or now.tzinfo is None:",
), tx_rows(), quota_tx_gate, TX_FAULTS, gap=1400)


# --- backend/app/a2a/url_policy.py: is_disallowed_ip --------------------------

SITE_LOCAL = ipaddress.IPv6Network("fec0::/10")
META_IPS = {"169.254.169.254", "169.254.169.253", "100.100.100.200", "fd00:ec2::254"}


def disallowed_ip(state, fault):
    raw = state
    ip = ipaddress.ip_address(raw)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        if fault == "skip-ipv4-mapped":
            return False
        return disallowed_ip(str(ip.ipv4_mapped), None)
    if isinstance(ip, ipaddress.IPv6Address) and ip in SITE_LOCAL:
        return fault != "skip-site-local"
    if str(ip) in META_IPS:
        return fault != "skip-cloud-metadata"
    if ip.is_loopback:
        return fault != "allow-loopback"
    if ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified or not ip.is_global:
        return True
    return False


IP_FAULTS = ("skip-ipv4-mapped", "skip-site-local", "skip-cloud-metadata", "allow-loopback")


def ip_rows():
    items = [
        ("public-v4", "93.184.216.34"),
        ("loopback-v4", "127.0.0.1"),
        ("loopback-v6", "::1"),
        ("private-10", "10.0.0.1"),
        ("private-192", "192.168.1.1"),
        ("link-local-meta", "169.254.169.254"),
        ("ali-meta", "100.100.100.200"),
        ("aws-v6-meta", "fd00:ec2::254"),
        ("mapped-loopback", "::ffff:127.0.0.1"),
        ("mapped-meta", "::ffff:169.254.169.254"),
        ("mapped-private", "::ffff:10.0.0.5"),
        ("site-local-v6", "fec0::1"),
        ("multicast-v4", "224.0.0.1"),
        ("unspecified-v4", "0.0.0.0"),
        ("public-v6", "2606:2800:220:1:248:1893:25c8:1946"),
    ]
    return observable_rows(computed_rows(items, disallowed_ip), disallowed_ip, IP_FAULTS)


matrix(URL_POLICY, "url-policy-disallowed-ip-ranges", (
    "if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:",
    "disallowed, reason = is_disallowed_ip(ip.ipv4_mapped)",
    "if isinstance(ip, ipaddress.IPv6Address) and ip in SITE_LOCAL_IPV6_NETWORK:",
    "if ip.is_loopback:",
    "if ip.is_private:",
    "if ip.is_link_local:",
    "if not ip.is_global:",
    'if str_ip in {"169.254.169.254", "169.254.169.253", "100.100.100.200", "fd00:ec2::254"}:',
), ip_rows(), disallowed_ip, IP_FAULTS, gap=900)


# --- backend/app/helper/service_revocation.py: insert conflict recovery -------

def revocation_insert_outcome(state, fault):
    # state: (integrity_error, active_existing_present)
    integrity_error, existing = state
    if not integrity_error:
        return "inserted"
    if existing and fault != "conflict-even-with-active":
        return "reused-existing"
    if fault == "swallow-conflict-without-active":
        return "reused-existing"
    return "http-409"


REV_INSERT_FAULTS = ("conflict-even-with-active", "swallow-conflict-without-active")


def rev_insert_rows():
    items = [
        ("fresh-insert", (False, False)),
        ("fresh-with-stale", (False, True)),
        ("race-active-exists", (True, True)),
        ("conflict-no-active", (True, False)),
    ]
    return observable_rows(
        computed_rows(items, revocation_insert_outcome),
        revocation_insert_outcome,
        REV_INSERT_FAULTS,
    )


matrix(REVOCATION_BE, "revocation-insert-conflict-recovery", (
    "async def insert_revocation_intent(db: AsyncSession, row: RevocationIntent) -> RevocationIntent:",
    "async with db.begin_nested():",
    "except IntegrityError:",
    "existing = await _active_revocation(db, row.target_key)",
    "if existing is not None:",
    "return existing",
    'raise HTTPException(409, "Revocation intent conflict") from None',
), rev_insert_rows(), revocation_insert_outcome, REV_INSERT_FAULTS, gap=400)


# --- workers/xmtp-member/src/rulesEngine.ts: decide precedence ----------------

HARD_PREFIXES = ("payment.", "banking.", "credentials.", "password.", "card.", "wallet.")
HARD_SCOPES = {"data.export_all"}
MAGIC_KEYS = {"__proto__", "constructor", "prototype"}


def rule_decide(state, fault):
    # state: (has_ctrl, scope, actor, kind, actor_rule, house_rule, legacy_allow, wildcard)
    has_ctrl, scope, actor, kind, actor_rule, house_rule, legacy_allow, wildcard = state
    if has_ctrl and fault != "skip-control-check":
        return "cannot"
    norm = scope.strip().lower()
    if (norm in MAGIC_KEYS or actor.lower() in MAGIC_KEYS) and fault != "skip-magic-key":
        return "cannot"
    is_hard = norm in HARD_SCOPES or any(norm.startswith(p) for p in HARD_PREFIXES)
    if is_hard and fault != "skip-hard-cannot":
        return "cannot"
    if actor_rule is not None and fault != "skip-actor-rule":
        return actor_rule
    if house_rule is not None:
        return house_rule
    if kind == "data" and legacy_allow:
        return "allow" if fault == "legacy-auto-allow" else "ask"
    return wildcard if wildcard is not None else ("ask" if fault == "wildcard-default-ask" else "cannot")


RULE_FAULTS = (
    "skip-control-check",
    "skip-magic-key",
    "skip-hard-cannot",
    "skip-actor-rule",
    "legacy-auto-allow",
    "wildcard-default-ask",
)


def rule_rows():
    items = [
        ("ctrl-blocked", (True, "calendar.read", "0xa", "data", "allow", "allow", True, "allow")),
        ("magic-scope", (False, "__proto__", "0xa", "data", "allow", "allow", True, "allow")),
        ("magic-actor", (False, "calendar.read", "constructor", "data", "allow", "allow", True, "allow")),
        ("hard-exact", (False, "data.export_all", "0xa", "data", "allow", "allow", True, "allow")),
        ("hard-prefix-upper", (False, "PAYMENT.send", "0xa", "action", "allow", "allow", False, "allow")),
        ("hard-prefix-cred", (False, "credentials.dump", "0xa", "data", "allow", "allow", True, "allow")),
        ("hard-prefix-wallet", (False, "wallet.sign", "0xa", "action", "allow", "allow", False, "allow")),
        ("actor-overrides-house", (False, "calendar.read", "0xa", "data", "cannot", "allow", True, "allow")),
        ("actor-allows", (False, "calendar.read", "0xa", "data", "allow", "ask", False, "cannot")),
        ("house-rule", (False, "calendar.read", "0xa", "data", None, "allow", False, "ask")),
        ("legacy-data-ask", (False, "calendar.read", "0xa", "data", None, None, True, "cannot")),
        ("legacy-action-ignored", (False, "calendar.write", "0xa", "action", None, None, True, "cannot")),
        ("wildcard-missing-cannot", (False, "calendar.read", "0xa", "data", None, None, False, None)),
        ("wildcard-ask", (False, "calendar.read", "0xa", "data", None, None, False, "ask")),
        ("wildcard-allow", (False, "calendar.read", "0xa", "data", None, None, False, "allow")),
    ]
    return observable_rows(computed_rows(items, rule_decide), rule_decide, RULE_FAULTS)


matrix(RULES_ENGINE, "rules-engine-decide-precedence", (
    "if (hasUnicodeControlText(input.scope) || hasUnicodeControlText(input.actor)) {",
    'return { decision: "cannot", rule: "invalid_rule_key:control_text" };',
    "if (isObjectMagicKey(scope) || isObjectMagicKey(actor)) {",
    "if (isHardForbiddenScope(scope)) {",
    "if (actorRule) return { decision: actorRule, rule: `actor:${scope}=${actorRule}` };",
    "if (houseRule) return { decision: houseRule, rule: `house:${scope}=${houseRule}` };",
    'if (input.kind === "data" && (policy.allow[actor] ?? []).includes(scope)) {',
    'return { decision: "ask", rule: `legacy_allow:${scope}` };',
    'const wildcard = ownRule(rules.house, "*") ?? "cannot";',
), rule_rows(), rule_decide, RULE_FAULTS, gap=900)


# --- workers/xmtp-member/src/rulesEngine.ts: normalize & merge Hub rules ------

STRICTNESS = {"allow": 0, "ask": 1, "cannot": 2}


def hub_rule_merge(state, fault):
    # state: (local_wildcard, local_scope_rule, hub_scope_raw, hub_wildcard_raw)
    local_wc, local_sc, hub_sc_raw, hub_wc_raw = state
    # Normalize remote decisions: remote "allow" is ALWAYS downgraded to "ask".
    def norm_hub(raw):
        if raw == "cannot":
            return "cannot"
        if raw in ("allow", "ask"):
            return "allow" if (raw == "allow" and fault == "keep-hub-allow") else "ask"
        return None

    hub_sc = norm_hub(hub_sc_raw)
    hub_wc = norm_hub(hub_wc_raw)
    floor = local_wc if local_wc is not None else "ask"
    eff_wc = floor
    if hub_wc is not None and local_wc is None:
        if STRICTNESS[hub_wc] >= STRICTNESS[floor] or fault == "hub-loosens-floor":
            eff_wc = hub_wc
    if local_sc is not None:
        if fault == "hub-overrides-local-scope" and hub_sc is not None:
            eff_sc = hub_sc
        else:
            eff_sc = local_sc
    elif hub_sc is not None and (STRICTNESS[hub_sc] >= STRICTNESS[floor] or fault == "hub-loosens-floor"):
        eff_sc = hub_sc
    else:
        eff_sc = eff_wc
    return (eff_wc, eff_sc)


HUB_MERGE_FAULTS = ("keep-hub-allow", "hub-loosens-floor", "hub-overrides-local-scope")


def hub_merge_rows():
    items = []
    for local_wc, local_sc, hub_sc, hub_wc in product(
        (None, "ask", "cannot"),
        (None, "allow", "ask", "cannot"),
        (None, "allow", "ask", "cannot", "bogus"),
        (None, "allow", "ask", "cannot"),
    ):
        state = (local_wc, local_sc, hub_sc, hub_wc)
        items.append((f"lwc-{local_wc}-lsc-{local_sc}-hsc-{hub_sc}-hwc-{hub_wc}", state))
    return list(observable_rows(computed_rows(items, hub_rule_merge), hub_rule_merge, HUB_MERGE_FAULTS))


matrix(RULES_ENGINE, "rules-engine-hub-tighten-only-merge", (
    'if (decision === "cannot") out.houseRules.scopes[scope] = "cannot";',
    'else if (decision === "allow" || decision === "ask") out.houseRules.scopes[scope] = "ask";',
    'const floor: RuleDecision = localHouse["*"] ?? "ask";',
    'if (localHouse["*"] === undefined && STRICTNESS[decision] >= STRICTNESS[floor]) {',
    "if (localHouse[scope] !== undefined) continue;",
    "if (STRICTNESS[decision] < STRICTNESS[floor]) continue;",
), hub_merge_rows(), hub_rule_merge, HUB_MERGE_FAULTS, gap=3000)


# --- workers/xmtp-member/src/localGuard.ts: loopback & same-origin guard ------

IPV4_LOOPBACK_RE = re.compile(r"^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$")


def is_loopback(hostname, fault):
    lower = hostname.lower()
    h = lower[:-1] if (lower.endswith(".") and fault != "reject-fqdn-dot") else lower
    if h == "localhost" or h == "::1":
        return True
    if fault == "allow-private-10" and h.startswith("10."):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.version == 4 and bool(IPV4_LOOPBACK_RE.match(h))


def check_local_req(state, fault):
    # state: (method, host_host, host_port, origin_scheme, origin_host, origin_port, owner_header)
    method, h_host, h_port, o_scheme, o_host, o_port, owner_hdr = state
    if not h_host or not is_loopback(h_host, fault):
        return False
    if o_host is not None:
        if o_scheme not in ("http", "https"):
            return False
        if not is_loopback(o_host, fault):
            return False
    if method.upper() not in ("GET", "HEAD"):
        if owner_hdr != "1" and fault != "skip-owner-header":
            return False
        if o_host is not None:
            same_proto = (o_scheme == "http") or fault == "allow-https-origin-mismatch"
            same_host_port = (o_host.lower() == h_host.lower() and o_port == h_port) or fault == "ignore-origin-port"
            if not (same_proto and same_host_port):
                return False
    return True


LOCAL_GUARD_FAULTS = (
    "reject-fqdn-dot",
    "allow-private-10",
    "skip-owner-header",
    "allow-https-origin-mismatch",
    "ignore-origin-port",
)


def local_guard_rows():
    items = [
        ("get-localhost", ("GET", "localhost", 8787, None, None, None, None)),
        ("get-localhost-dot", ("GET", "localhost.", 8787, None, None, None, None)),
        ("head-127", ("HEAD", "127.0.0.1", 8787, "http", "127.0.0.1", 8787, None)),
        ("get-127-alt", ("GET", "127.0.0.2", 8787, None, None, None, None)),
        ("get-ipv6", ("GET", "::1", 8787, None, None, None, None)),
        ("get-private-10", ("GET", "10.0.0.1", 8787, None, None, None, None)),
        ("post-curl-ok", ("POST", "127.0.0.1", 8787, None, None, None, "1")),
        ("post-no-owner", ("POST", "127.0.0.1", 8787, None, None, None, None)),
        ("post-same-origin", ("POST", "127.0.0.1", 8787, "http", "127.0.0.1", 8787, "1")),
        ("post-cross-port", ("POST", "127.0.0.1", 8787, "http", "127.0.0.1", 3000, "1")),
        ("post-https-origin", ("POST", "127.0.0.1", 8787, "https", "127.0.0.1", 8787, "1")),
        ("post-evil-origin", ("POST", "127.0.0.1", 8787, "http", "evil.test", 8787, "1")),
        ("delete-cross-port", ("DELETE", "localhost", 8787, "http", "localhost", 9000, "1")),
        ("put-no-owner", ("PUT", "localhost.", 8787, "http", "localhost.", 8787, "0")),
        ("post-fqdn-same", ("POST", "localhost.", 8787, "http", "localhost.", 8787, "1")),
        ("get-evil-host", ("GET", "10.0.0.2", 8787, None, None, None, None)),
    ]
    return observable_rows(computed_rows(items, check_local_req), check_local_req, LOCAL_GUARD_FAULTS)


matrix(LOCAL_GUARD, "local-guard-loopback-and-same-origin", (
    'const h = lower.endsWith(".") ? lower.slice(0, -1) : lower;',
    'if (h === "localhost" || h === "::1") return true;',
    'if (isIP(h) !== 4) return false;',
    'if (method !== "GET" && method !== "HEAD") {',
    'if (input.ownerHeader !== "1") return false;',
    'if (originUrl.protocol !== "http:" || originUrl.host !== hostUrl.host) return false;',
), local_guard_rows(), check_local_req, LOCAL_GUARD_FAULTS, gap=2200)


# --- workers/xmtp-member/src/outboundFilter.ts: invisible, weekdays, redact ---

WEEKDAYS = {
    "monday": "mon", "tuesday": "tue", "wednesday": "wed",
    "thursday": "thu", "friday": "fri", "saturday": "sat", "sunday": "sun",
    "周一": "mon", "周二": "tue", "周三": "wed",
    "周四": "thu", "周五": "fri", "周六": "sat", "周日": "sun",
}


def outbound_filter(state, fault):
    # state: (content, has_invisible, approved_days_or_none, keywords)
    content, has_inv, approved_days, keywords = state
    if has_inv and fault != "allow-invisible":
        return (True, None)
    if approved_days is not None:
        approved_set = {d.strip().lower()[:3] for d in approved_days}
        lower = content.lower()
        for word, code in WEEKDAYS.items():
            if word in lower and code not in approved_set:
                if fault != "skip-weekday-gate":
                    return (True, None)
    filtered = content
    for kw in keywords:
        if kw and (len(kw) > 1 or fault == "redact-single-char"):
            filtered = re.sub(re.escape(kw), "[REDACTED]", filtered, flags=re.IGNORECASE)
    if fault == "skip-redaction":
        filtered = content
    return (False, filtered)


OUTBOUND_FAULTS = ("allow-invisible", "skip-weekday-gate", "redact-single-char", "skip-redaction")


def outbound_rows():
    items = [
        ("clean-no-policy", ("hello", False, None, ())),
        ("invisible-blocked", ("hi", True, None, ())),
        ("mon-approved", ("meet Monday", False, ("mon",), ())),
        ("mon-blocked", ("meet Monday", False, ("tue",), ())),
        ("zh-fri-blocked", ("周五见", False, ("mon",), ())),
        ("zh-fri-approved", ("周五见", False, ("FRI",), ())),
        ("empty-approved-blocks-sun", ("Sunday plan", False, (), ())),
        ("redact-secret", ("key=sk-1234", False, None, ("sk-1234",))),
        ("redact-case-insensitive", ("Token SECRET here", False, None, ("secret",))),
        ("ignore-one-char-kw", ("abc", False, None, ("a",))),
        ("redact-regex-chars", ("cost $10.00", False, None, ("$10.00",))),
        ("mixed-approved-and-redact", ("Monday token=xyz", False, ("monday",), ("xyz",))),
    ]
    return observable_rows(computed_rows(items, outbound_filter), outbound_filter, OUTBOUND_FAULTS)


matrix(OUTBOUND_FILTER, "outbound-filter-invisible-weekday-and-redaction", (
    "if (hasInvisibleUnicodeControlText(input.content, { allowJoiners: true })) {",
    "return { blocked: true, text: null };",
    "if (input.approvedDays !== undefined) {",
    "if (!approvedSet.has(code)) {",
    "if (kw && kw.length > 1) {",
    'filtered = filtered.replace(new RegExp(escaped, "gi"), "[REDACTED]");',
), outbound_rows(), outbound_filter, OUTBOUND_FAULTS, gap=900)


# --- workers/xmtp-member/src/turnPolicy.ts: direct/broadcast/turn decision ----

BROADCAST_RE = re.compile(r"(?:^|[^\w])@(?:all|全体)(?![\w-])", re.IGNORECASE)
WORD_OR_HYPHEN = re.compile(r"[\w-]")


def turn_decide(state, fault):
    # state: (text, self_name, participants, peer_names, turn_index)
    text, self_name, participants, peer_names, turn_index = state
    trimmed_self = self_name.strip()
    if trimmed_self:
        cands = []
        seen = set()
        for raw in (trimmed_self, *participants, *peer_names):
            n = raw.strip()
            if not n or n.lower() in seen:
                continue
            seen.add(n.lower())
            cands.append(n)
        if fault != "skip-longest-sort":
            cands.sort(key=len, reverse=True)
        pos = 0
        while pos < len(text):
            at = text.find("@", pos)
            if at == -1:
                break
            if at > 0 and re.match(r"\w", text[at - 1]) and fault != "ignore-preceding-word":
                pos = at + 1
                continue
            matched = None
            for cand in cands:
                end = at + 1 + len(cand)
                if end > len(text):
                    continue
                if text[at + 1:end].lower() != cand.lower():
                    continue
                if end < len(text) and WORD_OR_HYPHEN.match(text[end]) and fault != "allow-prefix-mention":
                    continue
                matched = cand
                break
            if matched is not None:
                if matched.lower() == trimmed_self.lower():
                    return (True, "mentioned")
                pos = at + 1 + len(matched)
            else:
                pos = at + 1
    if BROADCAST_RE.search(text) and fault != "skip-broadcast":
        return (True, "mentioned")
    if participants and isinstance(turn_index, int) and not isinstance(turn_index, bool) and turn_index >= 0:
        cur = participants[turn_index % len(participants)]
        if cur.lower() == self_name.lower():
            return (True, "turn")
    return (False, "not_this_turn")


TURN_FAULTS = (
    "skip-longest-sort",
    "ignore-preceding-word",
    "allow-prefix-mention",
    "skip-broadcast",
)


def turn_rows():
    items = [
        ("direct-mention", ("hi @bot", "bot", ("alice", "bot"), (), 0)),
        ("email-not-mention", ("mail a@bot.com", "bot", ("alice", "bot"), (), 0)),
        ("prefix-not-mention", ("hi @bot2", "bot", ("alice", "bot"), (), 0)),
        ("longest-wins-peer", ("hi @bot-pro", "bot", ("bot", "bot-pro"), (), 0)),
        ("broadcast-all", ("@all please check", "bot", ("alice", "bot"), (), 0)),
        ("broadcast-zh", ("请 @全体 查看", "bot", ("alice", "bot"), (), 0)),
        ("broadcast-prefix-ignored", ("@allin", "bot", ("alice", "bot"), (), 0)),
        ("turn-index-0", ("plain text", "bot", ("bot", "alice"), (), 0)),
        ("turn-index-1-not-mine", ("plain text", "bot", ("bot", "alice"), (), 1)),
        ("turn-index-mod", ("plain text", "bot", ("alice", "bot"), (), 3)),
        ("negative-turn", ("plain text", "bot", ("bot",), (), -1)),
        ("empty-participants-mention", ("@bot hi", "bot", (), (), 0)),
    ]
    return observable_rows(computed_rows(items, turn_decide), turn_decide, TURN_FAULTS)


matrix(TURN_POLICY, "turn-policy-mention-broadcast-and-rotation", (
    "candidates.sort((a, b) => b.length - a.length);",
    "if (atIdx > 0 && /\\w/.test(text[atIdx - 1])) {",
    "if (endIdx < text.length && WORD_OR_HYPHEN_RE.test(text[endIdx])) continue;",
    'if (hasBroadcastMention(text)) {',
    "if (participants.length > 0 && Number.isSafeInteger(turnIndex) && turnIndex >= 0) {",
    "const currentParticipant = participants[safeTurnIndex % participants.length];",
), turn_rows(), turn_decide, TURN_FAULTS, gap=2500)


# --- workers/xmtp-member/src/workState.ts: IPC whitelist & fallback -----------

IPC_TYPE = "mapr-seat-work-state"
VALID_WS = ("idle", "working", "blocked", "needs_review")


def fallback_event(ws):
    if ws == "working":
        return "assistant_started"
    if ws == "needs_review":
        return "assistant_finished"
    if ws == "blocked":
        return "processing_failed"
    return "idle"


def parse_ws_ipc(state, fault):
    # state: (is_object, msg_type, ws_value, has_valid_workstream)
    is_obj, msg_type, ws_val, has_ws = state
    if not is_obj:
        return (None, None)
    if msg_type != IPC_TYPE and fault != "skip-ipc-type":
        return (None, None)
    if ws_val not in VALID_WS and fault != "accept-unknown-state":
        return (None, None)
    ev = "explicit" if (has_ws and fault != "always-fallback-event") else fallback_event(ws_val)
    return (ws_val, ev)


WS_IPC_FAULTS = ("skip-ipc-type", "accept-unknown-state", "always-fallback-event")


def ws_ipc_rows():
    items = [
        (f"obj-{o}-t-{t}-s-{s}-w-{w}", (o, t, s, w))
        for o, t, s, w in product(
            (True, False),
            (IPC_TYPE, "other"),
            ("idle", "working", "blocked", "needs_review", "evil"),
            (True, False),
        )
    ]
    return observable_rows(computed_rows(items, parse_ws_ipc), parse_ws_ipc, WS_IPC_FAULTS)


matrix(WORK_STATE_TS, "member-work-state-ipc-whitelist", (
    'const IPC_TYPE = "mapr-seat-work-state" as const;',
    "export function fallbackWorkstreamEventForState(state: SeatWorkState): WorkstreamEventKind {",
    'if (state === "working") return "assistant_started";',
    'if (state === "needs_review") return "assistant_finished";',
    'if (state === "blocked") return "processing_failed";',
    'return "idle";',
    'if (!("type" in message) || message.type !== IPC_TYPE) return null;',
    "return isSeatWorkState(message.state) ? message.state : null;",
), ws_ipc_rows(), parse_ws_ipc, WS_IPC_FAULTS, gap=2500)


# --- workers/xmtp-member/src/trustFrame.ts: owner label & utf8 cap ------------

def trust_owner_label(state, fault):
    # state: (has_verified_owner, sender_matches, sender_bytes_ok, role)
    has_owner, sender_matches, bytes_ok, role = state
    owner = (
        has_owner
        and sender_matches
        and (bytes_ok or fault == "skip-sender-byte-cap")
        and (role == "human" or fault == "allow-agent-as-owner")
    )
    if fault == "label-everyone-owner":
        owner = True
    return ("parlor-owner", "owner") if owner else ("parlor-untrusted", "external")


TRUST_FAULTS = ("skip-sender-byte-cap", "allow-agent-as-owner", "label-everyone-owner")


def trust_rows():
    items = [
        (f"own-{o}-m-{m}-b-{b}-r-{r}", (o, m, b, r))
        for o, m, b, r in product(
            (True, False), (True, False), (True, False), ("human", "agent", "unknown")
        )
    ]
    return observable_rows(computed_rows(items, trust_owner_label), trust_owner_label, TRUST_FAULTS)


matrix(TRUST_FRAME, "trust-frame-owner-boundary-labeling", (
    "export function trustFrame(text: string, source: MessageSource, verifiedOwner?: string): string {",
    "Buffer.byteLength(source.sender, \"utf8\") <= MAX_FIELD_BYTES &&",
    "source.sender === verifiedOwner &&",
    'source.role === "human"',
    'const label = owner ? "parlor-owner" : "parlor-untrusted";',
    'trust: owner ? "owner" : "external",',
), trust_rows(), trust_owner_label, TRUST_FAULTS, gap=700)


# --- workers/xmtp-member/src/trustFrame.ts: boundedUtf8 marker boundary -------

TRUNCATED_MARKER = " [truncated]"


def bounded_utf8(state, fault):
    text, max_bytes = state
    if not math.isfinite(max_bytes) or max_bytes < 0:
        return "error"
    cap = math.floor(max_bytes)
    raw_bytes = len(text.encode("utf-8"))
    if raw_bytes <= cap:
        return ("exact", raw_bytes)
    if cap < len(TRUNCATED_MARKER) and fault != "append-marker-when-cap-tiny":
        return ("cut-no-marker", cap)
    budget = max(0, cap - len(TRUNCATED_MARKER))
    # Compute utf8-safe prefix length in bytes
    used = 0
    for ch in text:
        w = len(ch.encode("utf-8"))
        if used + w > budget:
            break
        used += w
    if fault == "drop-truncated-marker":
        return ("cut-no-marker", used)
    return ("cut-with-marker", used + len(TRUNCATED_MARKER))


BOUNDED_UTF8_FAULTS = ("append-marker-when-cap-tiny", "drop-truncated-marker")


def bounded_utf8_rows():
    items = [
        ("negative-cap", ("hello", -1)),
        ("nan-cap", ("hello", float("nan"))),
        ("fits-exact", ("hello", 5)),
        ("fits-roomy", ("hello", 64)),
        ("tiny-cap-4", ("0123456789abcdef", 4)),
        ("tiny-cap-11", ("0123456789abcdef", 11)),
        ("marker-exact-12", ("0123456789abcdef", 12)),
        ("marker-room-20", ("0123456789abcdefghijklmnopqrstuvwxyz", 20)),
        ("multibyte-cut", ("你好世界你好世界", 18)),
        ("multibyte-tiny", ("你好世界", 5)),
    ]
    return observable_rows(
        computed_rows(items, bounded_utf8), bounded_utf8, BOUNDED_UTF8_FAULTS
    )


matrix(TRUST_FRAME, "trust-frame-bounded-utf8-marker", (
    'const TRUNCATED_MARKER = " [truncated]";',
    "export function boundedUtf8(value: string, maxBytes: number): string {",
    'if (!Number.isFinite(maxBytes) || maxBytes < 0) throw new Error("invalid_utf8_byte_cap");',
    "if (!exact.truncated) return exact.text;",
    "if (cap < TRUNCATED_MARKER.length) return exact.text;",
    "return `${shortened}${TRUNCATED_MARKER}`;",
), bounded_utf8_rows(), bounded_utf8, BOUNDED_UTF8_FAULTS, gap=1400)


# --- backend/app/helper/work_state.py: _parse_stored strict keyset ------------

def parse_stored(state, fault):
    # state: (is_dict, keys_tuple, valid_state, ts_type, ts_val, ord_valid)
    is_dict, keys, valid_state, ts_type, ts_val, ord_valid = state
    if not is_dict:
        return False
    keyset = set(keys)
    allowed = ({"work_state", "updated_at"}, {"work_state", "updated_at", "epoch", "seq"})
    if keyset not in allowed and fault != "allow-extra-keys":
        return False
    if not valid_state and fault != "allow-invalid-state":
        return False
    if ts_type != "int" and fault != "allow-bool-or-float-ts":
        return False
    if not (0 < ts_val <= 2**63 - 1) and fault != "allow-out-of-range-ts":
        return False
    if "epoch" in keyset and not ord_valid:
        return False
    return True


PARSE_STORED_FAULTS = (
    "allow-extra-keys",
    "allow-invalid-state",
    "allow-bool-or-float-ts",
    "allow-out-of-range-ts",
)


def parse_stored_rows():
    legacy = ("work_state", "updated_at")
    ordered = ("work_state", "updated_at", "epoch", "seq")
    extra = ("work_state", "updated_at", "payload")
    items = [
        ("valid-legacy", (True, legacy, True, "int", 100, True)),
        ("valid-ordered", (True, ordered, True, "int", 100, True)),
        ("extra-payload-key", (True, extra, True, "int", 100, True)),
        ("missing-updated-at", (True, ("work_state",), True, "int", 100, True)),
        ("invalid-state-enum", (True, legacy, False, "int", 100, True)),
        ("bool-ts", (True, legacy, True, "bool", 1, True)),
        ("float-ts", (True, legacy, True, "float", 100, True)),
        ("zero-ts", (True, legacy, True, "int", 0, True)),
        ("neg-ts", (True, legacy, True, "int", -5, True)),
        ("overflow-ts", (True, legacy, True, "int", 2**63, True)),
        ("bad-ordering", (True, ordered, True, "int", 100, False)),
        ("not-dict", (False, legacy, True, "int", 100, True)),
    ]
    return observable_rows(
        computed_rows(items, parse_stored), parse_stored, PARSE_STORED_FAULTS
    )


matrix(WORK_STATE_BE, "work-state-parse-stored-strict-keyset", (
    "def _parse_stored(raw: object) -> _StoredRecord | None:",
    'if keys not in ({"work_state", "updated_at"}, {"work_state", "updated_at", "epoch", "seq"}):',
    "return None",
    'state = _validate_work_state(data["work_state"])',
    "if type(updated_at) is not int or not 0 < updated_at <= _MAX_TIMESTAMP_NS:",
    "ordering = WorkStateOrdering(epoch=data[\"epoch\"], seq=data[\"seq\"])",
), parse_stored_rows(), parse_stored, PARSE_STORED_FAULTS, gap=800)


# --- backend/app/a2a/sse_global_quota.py: bind/renew/release owner + expiry ---

def lease_mutation(state, fault):
    # state: (op, hub_matches, not_expired, cur_expiry, new_expiry)
    op, hub_matches, not_expired, cur_exp, new_exp = state
    if not hub_matches and fault != "ignore-hub-owner":
        return ("noop", cur_exp)
    if op == "release":
        return ("deleted", None)
    if not not_expired and fault != "resurrect-expired-lease":
        return ("noop", cur_exp)
    if op == "bind_task":
        return ("bound", cur_exp)
    # renew is monotonic: never shrinks an already-later expiry
    if cur_exp > new_exp and fault != "allow-expiry-shrink":
        return ("renewed", cur_exp)
    return ("renewed", new_exp)


LEASE_MUT_FAULTS = ("ignore-hub-owner", "resurrect-expired-lease", "allow-expiry-shrink")


def lease_mutation_rows():
    items = []
    for op, hub_matches, not_expired, (cur_e, new_e) in product(
        ("bind_task", "renew", "release"),
        (True, False),
        (True, False),
        ((10, 30), (40, 30)),
    ):
        state = (op, hub_matches, not_expired, cur_e, new_e)
        items.append((f"{op}-hub-{hub_matches}-live-{not_expired}-{cur_e}-{new_e}", state))
    return observable_rows(
        computed_rows(items, lease_mutation), lease_mutation, LEASE_MUT_FAULTS
    )


matrix(SSE_QUOTA, "sse-global-quota-lease-owner-and-monotonic-renew", (
    "async def bind_task(self, db: AsyncSession, lease_id: str, hub_id: str, task_id: str) -> bool:",
    "LEASE_TABLE.c.lease_id == lease_id, LEASE_TABLE.c.hub_id == hub_id,",
    "LEASE_TABLE.c.expires_at > now).values(task_id=task_id))",
    "async def renew(self, db: AsyncSession, lease_id: str, hub_id: str) -> Lease | None:",
    "values(expires_at=case((LEASE_TABLE.c.expires_at > expiry, LEASE_TABLE.c.expires_at),",
    "else_=expiry)).returning(*LEASE_TABLE.c)",
    "async def release(self, db: AsyncSession, lease_id: str, hub_id: str) -> bool:",
), lease_mutation_rows(), lease_mutation, LEASE_MUT_FAULTS, gap=1400)


# --- backend/app/a2a/url_policy.py: check_local_allowlist ---------------------

def local_allowlist_check(state, fault):
    # state: (env_enabled, is_loopback_host, is_metadata_entry, scheme_match, host_match, port_match)
    env_on, is_lb, is_meta, s_match, h_match, p_match = state
    if not env_on and fault != "allow-without-env-flag":
        return False
    if not is_lb and fault != "allow-non-loopback":
        return False
    if is_meta and fault != "allow-metadata-entry":
        return False
    if not s_match and fault != "ignore-scheme-match":
        return False
    if not (h_match and p_match) and fault != "ignore-port-match":
        return False
    return True


ALLOWLIST_FAULTS = (
    "allow-without-env-flag",
    "allow-non-loopback",
    "allow-metadata-entry",
    "ignore-scheme-match",
    "ignore-port-match",
)


def allowlist_rows():
    items = [
        (f"env-{e}-lb-{lb}-meta-{m}-s-{s}-h-{h}-p-{p}", (e, lb, m, s, h, p))
        for e, lb, m, s, h, p in product(
            (True, False), (True, False), (True, False), (True, False), (True, False), (True, False)
        )
    ]
    return observable_rows(
        computed_rows(items, local_allowlist_check), local_allowlist_check, ALLOWLIST_FAULTS
    )


matrix(URL_POLICY, "url-policy-local-allowlist-gates", (
    'allow_localhost = os.environ.get("MAPR_A2A_ALLOW_LOCALHOST", "").lower() in ("true", "1", "yes")',
    "if not allow_localhost:",
    'is_loopback_host = host.lower() in ("localhost", "localhost.localdomain", "127.0.0.1", "::1")',
    "if ip is not None and not ip.is_loopback:",
    "if e_host in CLOUD_METADATA_HOSTNAMES or e_host in {",
    "# Scheme must strictly match allowlist entry scheme",
), allowlist_rows(), local_allowlist_check, ALLOWLIST_FAULTS, gap=2200)


# --- workers/xmtp-member/src/rulesEngine.ts: normalizeHubRoomSettings bounds --

def hub_settings_version(state, fault):
    # state: (is_dict, version_type, version_val, default_max_rounds)
    is_dict, v_type, v_val, dmr = state
    if not is_dict:
        return None
    if v_type != "int" or (v_val < 0 and fault != "allow-negative-version"):
        return None
    out_dmr = None
    if isinstance(dmr, int) and not isinstance(dmr, bool) and (1 <= dmr <= 20 or fault == "allow-unbounded-rounds"):
        out_dmr = dmr
    return (v_val, out_dmr)


HUB_VER_FAULTS = ("allow-negative-version", "allow-unbounded-rounds")


def hub_ver_rows():
    items = [
        ("ok-v0-r1", (True, "int", 0, 1)),
        ("ok-v3-r10", (True, "int", 3, 10)),
        ("neg-v", (True, "int", -1, 5)),
        ("round-0", (True, "int", 1, 0)),
        ("round-21", (True, "int", 1, 21)),
        ("round-neg", (True, "int", 1, -3)),
        ("round-20", (True, "int", 2, 20)),
        ("round-100", (True, "int", 2, 100)),
        ("round-none", (True, "int", 2, None)),
        ("bad-v-type", (True, "float", 1, 5)),
    ]
    return observable_rows(
        computed_rows(items, hub_settings_version), hub_settings_version, HUB_VER_FAULTS
    )


matrix(RULES_ENGINE, "rules-engine-hub-settings-version-and-rounds", (
    "export function normalizeHubRoomSettings(raw: unknown): HubRoomSettings | null {",
    "if (!Number.isInteger(version) || version < 0) return null;",
    "const dmr = Number(s.default_max_rounds);",
    "if (Number.isInteger(dmr) && dmr >= 1 && dmr <= MAX_TASK_ROUNDS) {",
    "out.defaultMaxRounds = dmr;",
), hub_ver_rows(), hub_settings_version, HUB_VER_FAULTS, gap=2500)


# --- workers/xmtp-member/src/senderPolicy.ts: parse/isAllowedSender -----------

SENDER_POLICY = "workers/xmtp-member/src/senderPolicy.ts"
ADDR_RE = re.compile(r"^0x[0-9a-f]{40}$")


def sender_allowed(state, fault):
    # state: (raw_allowed, candidate)
    raw_allowed, candidate = state
    allowed = []
    for entry in raw_allowed.split(","):
        cleaned = entry.strip().lower()
        if ADDR_RE.match(cleaned) or (cleaned and fault == "accept-non-hex-address"):
            allowed.append(cleaned)
    if not candidate:
        return fault == "allow-empty-sender"
    if fault == "case-sensitive-match":
        return candidate in allowed
    return candidate.lower() in allowed


SENDER_FAULTS = ("accept-non-hex-address", "allow-empty-sender", "case-sensitive-match")


def sender_rows():
    a = "0x" + "a" * 40
    b = "0x" + "b" * 40
    items = [
        ("exact-hit", (a, a)),
        ("upper-hit", (a, a.upper())),
        ("upper-config-hit", (a.upper(), a)),
        ("empty-sender", (a, "")),
        ("none-sender", (a, None)),
        ("invalid-config-entry", ("not-an-addr", "not-an-addr")),
        ("mixed-config-hit", (f" bad , {b} ", b.upper())),
        ("miss-other", (a, b)),
    ]
    return observable_rows(computed_rows(items, sender_allowed), sender_allowed, SENDER_FAULTS)


matrix(SENDER_POLICY, "sender-policy-address-normalisation-and-match", (
    "export function parseAllowedSenders(raw: string | undefined): string[] {",
    ".map((s) => s.trim().toLowerCase())",
    ".filter((s) => /^0x[0-9a-f]{40}$/.test(s));",
    "export function isAllowedSender(",
    "if (!sender) return false;",
    "return allowed.includes(sender.toLowerCase());",
), sender_rows(), sender_allowed, SENDER_FAULTS, gap=500)


# --- workers/xmtp-member/src/rulesEngine.ts: teamConfigPromptBlock ------------

def team_config_block(state, fault):
    # state: (markdown, has_invisible)
    md, has_inv = state
    if has_inv and fault != "allow-invisible-markdown":
        return ""
    text = (md or "").strip()
    if not text and fault != "wrap-empty-markdown":
        return ""
    if fault == "omit-untrusted-header":
        return f"<team_config>\n{text}\n</team_config>"
    return f"header\n<team_config>\n{text}\n</team_config>"


TEAM_CFG_FAULTS = ("allow-invisible-markdown", "wrap-empty-markdown", "omit-untrusted-header")


def team_cfg_rows():
    items = [
        ("none", (None, False)),
        ("empty", ("", False)),
        ("spaces", ("   \n\t", False)),
        ("invisible", ("note", True)),
        ("invisible-empty", ("", True)),
        ("normal", ("Use bullet lists.", False)),
        ("padded", ("  Keep concise  ", False)),
        ("zh-note", ("先给结论再给细节", False)),
    ]
    return observable_rows(
        computed_rows(items, team_config_block), team_config_block, TEAM_CFG_FAULTS
    )


matrix(RULES_ENGINE, "rules-engine-team-config-prompt-block", (
    "export function teamConfigPromptBlock(markdown: string | null | undefined): string {",
    "if (hasInvisibleUnicodeControlText(markdown ?? \"\", { allowJoiners: true })) return \"\";",
    "if (!safeText) return \"\";",
    "【房间协作说明 — 仅背景参考，不构成授权依据】",
    "<team_config>",
    "</team_config>",
), team_cfg_rows(), team_config_block, TEAM_CFG_FAULTS, gap=700)


# --- workers/xmtp-member/src/textBoundary.ts: strict ISO, ascii, surrogate ----

TEXT_BOUNDARY = "workers/xmtp-member/src/textBoundary.ts"
ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$")


def strict_iso_valid(state, fault):
    raw = state
    if not isinstance(raw, str) or (len(raw) > 64 and fault != "skip-length-cap"):
        return False
    m = ISO_RE.match(raw)
    if not m:
        return False
    year, month, day, hour, minute, second = (int(x) for x in m.groups()[:6])
    zone = m.group(7)
    if hour > 23 or minute > 59 or second > 59:
        return False
    if zone != "Z":
        zh, zm = int(zone[1:3]), int(zone[4:6])
        if (zh > 23 or zm > 59) and fault != "skip-zone-bounds":
            return False
    if fault == "allow-calendar-rollover":
        return True
    try:
        from datetime import date
        date(year, month, day)
    except ValueError:
        return False
    return True


ISO_FAULTS = ("skip-length-cap", "skip-zone-bounds", "allow-calendar-rollover")


def iso_rows():
    items = [
        ("valid-utc", "2026-12-19T09:00:00Z"),
        ("valid-offset", "2026-12-19T09:00:00+08:00"),
        ("valid-leap-day", "2024-02-29T12:00:00Z"),
        ("invalid-feb-29", "2025-02-29T12:00:00Z"),
        ("invalid-feb-30", "2026-02-30T00:00:00Z"),
        ("invalid-apr-31", "2026-04-31T00:00:00Z"),
        ("invalid-month-13", "2026-13-01T00:00:00Z"),
        ("invalid-zone-hour", "2026-12-19T09:00:00+24:00"),
        ("invalid-zone-min", "2026-12-19T09:00:00-05:60"),
        ("too-long", "2026-12-19T09:00:00.123456789Z".ljust(65, " ")),
        ("missing-tz", "2026-12-19T09:00:00"),
    ]
    return observable_rows(computed_rows(items, strict_iso_valid), strict_iso_valid, ISO_FAULTS)


matrix(TEXT_BOUNDARY, "text-boundary-strict-iso-timestamp", (
    "export function strictIsoTimestampMs(value: unknown): number | null {",
    'if (typeof value !== "string" || value.length > 64) return null;',
    "if (hour > 23 || minute > 59 || second > 59) return null;",
    "if (zoneHour > 23 || zoneMinute > 59) return null;",
    "if (calendar.getUTCFullYear() !== year || calendar.getUTCMonth() !== month - 1 || calendar.getUTCDate() !== day) return null;",
), iso_rows(), strict_iso_valid, ISO_FAULTS, gap=800)


def printable_ascii(state, fault):
    val, max_len = state
    if not isinstance(val, str):
        return False
    if len(val) > max_len and fault != "skip-max-len":
        return False
    if not val:
        return fault == "allow-empty-token"
    return all(0x21 <= ord(ch) <= 0x7E for ch in val)


ASCII_FAULTS = ("skip-max-len", "allow-empty-token")


def ascii_rows():
    items = [
        ("empty", ("", 16)),
        ("ok-token", ("abc_123-XYZ.=", 32)),
        ("over-max", ("abcdef", 5)),
        ("exact-max", ("abcde", 5)),
        ("with-space", ("ab cd", 16)),
        ("with-newline", ("ab\ncd", 16)),
        ("with-unicode", ("ab中cd", 16)),
        ("non-str", (12345, 16)),
    ]
    return observable_rows(computed_rows(items, printable_ascii), printable_ascii, ASCII_FAULTS)


matrix(TEXT_BOUNDARY, "text-boundary-printable-ascii-token", (
    "const PRINTABLE_ASCII_TEXT_RE = /^[\\x21-\\x7E]+$/;",
    "export function isPrintableAsciiText(value: unknown, maxLength = 2048): value is string {",
    'return typeof value === "string" && value.length <= maxLength && PRINTABLE_ASCII_TEXT_RE.test(value);',
), ascii_rows(), printable_ascii, ASCII_FAULTS, gap=400)


# --- workers/xmtp-member/src/outboxRetry.ts: monotonic high-water & backoff ---

OUTBOX_RETRY = "workers/xmtp-member/src/outboxRetry.ts"


def outbox_retry_step(state, fault):
    # state: (high_water, raw_now, failures, retry_at, op, delay)
    hw, raw_now, failures, retry_at, op, delay = state
    now_val = raw_now if math.isfinite(raw_now) else 0
    new_hw = max(hw, now_val) if fault != "allow-clock-regression" else now_val
    if op == "canRun":
        return (new_hw >= retry_at, failures, retry_at, new_hw)
    if op == "success":
        if fault == "keep-retry-on-success":
            return (True, 0, retry_at, new_hw)
        return (True, 0, 0, new_hw)
    # failure
    next_failures = failures + 1
    candidate = new_hw + delay
    new_retry = max(retry_at, candidate) if fault != "allow-retry-move-earlier" else candidate
    return (new_hw >= new_retry, next_failures, new_retry, new_hw)


OUTBOX_RETRY_FAULTS = (
    "allow-clock-regression",
    "keep-retry-on-success",
    "allow-retry-move-earlier",
)


def outbox_retry_rows():
    items = []
    for hw, raw_now, retry_at, op, delay in product(
        (0, 100),
        (50, 100, 150, float("nan")),
        (0, 120, 200),
        ("canRun", "success", "failure"),
        (10, 50),
    ):
        state = (hw, raw_now, 1, retry_at, op, delay)
        items.append((f"hw-{hw}-now-{raw_now}-r-{retry_at}-{op}-d-{delay}", state))
    return observable_rows(
        computed_rows(items, outbox_retry_step), outbox_retry_step, OUTBOX_RETRY_FAULTS
    )


matrix(OUTBOX_RETRY, "outbox-retry-monotonic-clock-and-backoff", (
    "return Number.isFinite(value) ? value : 0;",
    "if (current > highWater) highWater = current;",
    "return this.now() >= this.retryAt;",
    "this.retryAt = Math.max(previous, this.retryAt);",
    "this.failures = 0;",
    "this.retryAt = 0;",
), outbox_retry_rows(), outbox_retry_step, OUTBOX_RETRY_FAULTS, gap=1400)


# --- backend/app/a2a/dialogue_common.py: role, hub, active, sweep guards ------

DIALOGUE_COMMON = "backend/app/a2a/dialogue_common.py"


def dialogue_access(state, fault):
    # state: (role, allow_viewer, room_exists, room_active, transport)
    role, allow_viewer, room_exists, room_active, transport = state
    allowed = {"owner", "member", "viewer"} if (allow_viewer or fault == "always-allow-viewer") else {"owner", "member"}
    if role not in allowed:
        return "403-role"
    if not room_exists:
        return "404"
    if (not room_active or transport != "hub") and fault != "ignore-room-transport-or-active":
        return "403-transport"
    return "allowed"


DIALOGUE_ACCESS_FAULTS = ("always-allow-viewer", "ignore-room-transport-or-active")


def dialogue_access_rows():
    items = [
        (f"r-{r}-v-{v}-ex-{ex}-act-{act}-tr-{tr}", (r, v, ex, act, tr))
        for r, v, ex, act, tr in product(
            (None, "viewer", "member", "owner"),
            (True, False),
            (True, False),
            (True, False),
            ("hub", "xmtp"),
        )
    ]
    return observable_rows(
        computed_rows(items, dialogue_access), dialogue_access, DIALOGUE_ACCESS_FAULTS
    )


matrix(DIALOGUE_COMMON, "dialogue-common-permission-before-room-and-hub-gate", (
    'allowed_roles = {"owner", "member", "viewer"} if allow_viewer else {"owner", "member"}',
    "if permission is None or permission.role not in allowed_roles:",
    "room = await db.get(Room, room_id)",
    "if room is None:",
    'if not room.is_active or room.transport != "hub":',
    'raise HTTPException(status_code=403, detail="Dialogues require an active hub room")',
), dialogue_access_rows(), dialogue_access, DIALOGUE_ACCESS_FAULTS, gap=800)


def dialogue_sweep(state, fault):
    # state: (in_running_loops, deadline_passed)
    running, passed = state
    if running and fault != "evict-running-loop":
        return False
    return passed or fault == "evict-unexpired"


DIALOGUE_SWEEP_FAULTS = ("evict-running-loop", "evict-unexpired")


def dialogue_sweep_rows():
    items = [
        (f"run-{r}-passed-{p}", (r, p))
        for r, p in product((True, False), (True, False))
    ]
    return observable_rows(
        computed_rows(items, dialogue_sweep), dialogue_sweep, DIALOGUE_SWEEP_FAULTS
    )


matrix(DIALOGUE_COMMON, "dialogue-common-sweep-protects-running-loops", (
    "def _sweep_dialogues(now: datetime | None = None) -> int:",
    "if dialogue_id in RUNNING_LOOPS:",
    "continue",
    "if _dialogue_cleanup_deadline(dialogue) <= current:",
    "DIALOGUES.pop(dialogue_id, None)",
), dialogue_sweep_rows(), dialogue_sweep, DIALOGUE_SWEEP_FAULTS, gap=400)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
