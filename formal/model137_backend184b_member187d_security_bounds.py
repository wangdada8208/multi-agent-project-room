"""Bounded Wave 184B backend and Wave 187D xmtp-member security contracts (model137).

Anchors only already-merged production files on main (bf2a491), zero overlap
with open PRs (#581-#589):

Wave 184B backend (7d12bee):
- backend/app/a2a/discovery.py
- backend/app/api/invites_identity.py
- backend/app/auth/email_otp.py
- backend/app/auth/rate_limit_proxy.py
- backend/app/chat/delivery_service.py
- backend/app/core/json_boundary.py
- backend/app/core/security.py
- backend/app/gateway/routes.py
- backend/app/repository/routes.py
- backend/app/ws/connection_manager.py

Wave 187D xmtp-member (fe13543):
- workers/xmtp-member/src/connectors/http.ts
- workers/xmtp-member/src/connectors/registry.ts
- workers/xmtp-member/src/helper/cloudSeat.ts
- workers/xmtp-member/src/helper/detectedAssistants.ts
- workers/xmtp-member/src/revocations.ts
- workers/xmtp-member/src/senderPolicy.ts
- workers/xmtp-member/src/turnPolicy.ts

All family IDs use the unique prefix ``m137_`` to avoid collisions.
"""

from collections import defaultdict
import ipaddress
from itertools import product
import math
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave200a-backend184b-member187d-security-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DISCOVERY_PY = "backend/app/a2a/discovery.py"
INVITES_IDENTITY_PY = "backend/app/api/invites_identity.py"
EMAIL_OTP_PY = "backend/app/auth/email_otp.py"
RATE_LIMIT_PROXY_PY = "backend/app/auth/rate_limit_proxy.py"
DELIVERY_SERVICE_PY = "backend/app/chat/delivery_service.py"
JSON_BOUNDARY_PY = "backend/app/core/json_boundary.py"
SECURITY_PY = "backend/app/core/security.py"
GATEWAY_ROUTES_PY = "backend/app/gateway/routes.py"
REPOSITORY_ROUTES_PY = "backend/app/repository/routes.py"
CONNECTION_MANAGER_PY = "backend/app/ws/connection_manager.py"

CONNECTOR_HTTP_TS = "workers/xmtp-member/src/connectors/http.ts"
CONNECTOR_REGISTRY_TS = "workers/xmtp-member/src/connectors/registry.ts"
CLOUD_SEAT_TS = "workers/xmtp-member/src/helper/cloudSeat.ts"
DETECTED_ASSISTANTS_TS = "workers/xmtp-member/src/helper/detectedAssistants.ts"
REVOCATIONS_TS = "workers/xmtp-member/src/revocations.ts"
SENDER_POLICY_TS = "workers/xmtp-member/src/senderPolicy.ts"
TURN_POLICY_TS = "workers/xmtp-member/src/turnPolicy.ts"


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
# 1. backend/app/a2a/discovery.py
# ==============================================================================

def _disc_card_skills_model(state, fault):
    card_kind, skills_kind, has_nonfinite = state
    if card_kind != "dict" and fault != "accept-non-dict-card":
        return "empty"
    if card_kind != "dict":
        return "passthrough"
    if skills_kind != "list":
        return "empty" if fault != "accept-non-list-skills" else "passthrough"
    if has_nonfinite and fault != "allow-nonfinite-skills":
        return "empty"
    return "list"


DISC_CS_FAULTS = ("accept-non-dict-card", "accept-non-list-skills", "allow-nonfinite-skills")
DISC_CS_ITEMS = [
    (f"c_{ck}-s_{sk}-nf{int(nf)}", (ck, sk, nf))
    for ck in ("dict", "list", "none", "str")
    for sk in ("list", "dict", "str", "none")
    for nf in (False, True)
]

matrix(DISCOVERY_PY, "m137_disc_card_skills_boundary", (
    "def _card_skills(card_data) -> list:",
    'skills = card_data.get("skills", []) if isinstance(card_data, dict) else []',
    "if isinstance(skills, list) and any(map(_nonfinite_json, skills)):",
    "return []",
    "return skills if isinstance(skills, list) else []",
), observable_rows(computed_rows(DISC_CS_ITEMS, _disc_card_skills_model), _disc_card_skills_model, DISC_CS_FAULTS),
    _disc_card_skills_model, DISC_CS_FAULTS, gap=800)


def _disc_register_conflict_model(state, fault):
    has_record, has_actor, owner_match, rowcount = state
    if not has_record:
        return "registered"
    if not has_actor:
        return "updated"
    if fault == "ignore-identity-conflict":
        return "updated"
    if owner_match in ("none", "same") and (rowcount == 1 or fault == "ignore-rowcount"):
        return "updated"
    return "403_conflict"


DISC_RC_FAULTS = ("ignore-identity-conflict", "ignore-rowcount")
DISC_RC_ITEMS = [
    (f"r{int(hr)}-a{int(ha)}-o_{om}-rc{rc}", (hr, ha, om, rc))
    for hr in (True,)
    for ha in (True,)
    for om in ("none", "same", "other")
    for rc in (0, 1)
]

matrix(DISCOVERY_PY, "m137_disc_register_identity_cas", (
    "if record:",
    "if agent_user_id is not None:",
    "(AgentCardRecord.agent_user_id.is_(None)) | (AgentCardRecord.agent_user_id == agent_user_id),",
    "if linked.rowcount != 1:",
    "await db.rollback()",
    'raise HTTPException(403, "Agent registry identity conflict")',
), observable_rows(computed_rows(DISC_RC_ITEMS, _disc_register_conflict_model), _disc_register_conflict_model, DISC_RC_FAULTS),
    _disc_register_conflict_model, DISC_RC_FAULTS, gap=1200)


def _disc_list_dedupe_model(state, fault):
    # entries: tuple of (name, active, live, last_seen)
    entries = state
    kept = {}
    for name, active, live, last_seen in entries:
        if not active and fault != "include-inactive":
            continue
        if not live and fault != "include-dead-account":
            continue
        if name not in kept or fault == "disable-dedupe":
            kept[f"{name}:{last_seen}" if fault == "disable-dedupe" else name] = last_seen
        elif last_seen > kept[name]:
            kept[name] = last_seen
    return tuple(sorted(kept.items()))


DISC_DD_FAULTS = ("include-inactive", "include-dead-account", "disable-dedupe")
DISC_DD_ITEMS = [
    ("single-active-live", (("a", True, True, 10),)),
    ("single-inactive-live", (("a", False, True, 10),)),
    ("single-active-dead", (("a", True, False, 10),)),
    ("dup-name-pick-newest", (("a", True, True, 5), ("a", True, True, 20))),
    ("dup-name-older-dead", (("a", True, True, 5), ("a", True, False, 20))),
    ("dup-name-newer-inactive", (("a", True, True, 5), ("a", False, True, 20))),
    ("two-names-one-dead", (("a", True, True, 7), ("b", True, False, 9))),
    ("two-names-both-live", (("a", True, True, 7), ("b", True, True, 9))),
]

matrix(DISCOVERY_PY, "m137_disc_find_and_list_live_dedupe", (
    "AgentCardRecord.is_active == True,",
    "agent_card_account_is_live(),",
    "order_by(AgentCardRecord.agent_name, AgentCardRecord.last_seen_at.desc())",
    "if rec.agent_name not in seen:",
    "seen.add(rec.agent_name)",
), observable_rows(computed_rows(DISC_DD_ITEMS, _disc_list_dedupe_model), _disc_list_dedupe_model, DISC_DD_FAULTS),
    _disc_list_dedupe_model, DISC_DD_FAULTS, gap=1200)


# ==============================================================================
# 2. backend/app/api/invites_identity.py
# ==============================================================================

def _inv_get_or_create_model(state, fault):
    exists, existing_type, cleaned_len, dialect, created_returned = state
    if exists:
        if existing_type != "agent" and fault != "allow-human-collision":
            return ("409_conflict", None)
        name_len = min(cleaned_len, 128) if cleaned_len > 0 else 0
        if fault == "drop-name-cap" and cleaned_len > 128:
            name_len = cleaned_len
        return ("existing", name_len)
    if dialect in ("postgresql", "sqlite") and created_returned:
        fallback_len = min(cleaned_len, 128) if cleaned_len > 0 else 4
        if fault == "drop-name-cap" and cleaned_len > 128:
            fallback_len = cleaned_len
        return ("created", fallback_len)
    if existing_type != "agent" and fault != "allow-human-collision":
        return ("409_conflict", None)
    return ("raced_existing", min(cleaned_len, 128) if cleaned_len > 0 else 4)


INV_GC_FAULTS = ("allow-human-collision", "drop-name-cap")
INV_GC_ITEMS = [
    (f"ex{int(ex)}-t_{et}-l{cl}-d_{dl}-cr{int(cr)}", (ex, et, cl, dl, cr))
    for ex in (True, False)
    for et in ("agent", "human")
    for cl in (0, 20, 150)
    for dl in ("postgresql", "sqlite")
    for cr in (True, False)
    if not (ex and (dl == "sqlite" or cr))
]

matrix(INVITES_IDENTITY_PY, "m137_inv_agent_identity_conflict_and_cap", (
    'if existing.user_type != "agent":',
    'raise HTTPException(409, "Agent identity conflict")',
    "bounded_display_name = cleaned_display_name[:128]",
    'display_name=(cleaned_display_name or "云端助手")[:128],',
    ".on_conflict_do_nothing()",
    ".returning(User)",
), observable_rows(computed_rows(INV_GC_ITEMS, _inv_get_or_create_model), _inv_get_or_create_model, INV_GC_FAULTS),
    _inv_get_or_create_model, INV_GC_FAULTS, gap=1500)


def _inv_upsert_seat_model(state, fault):
    expect_missing, seat_exists, removed, active_revocation, agent_active = state
    if not agent_active and fault != "grant-inactive-agent":
        return "409_unavailable"
    if expect_missing or not seat_exists:
        return "created_pending"
    if removed and active_revocation and fault != "revive-under-revocation":
        return "409_revoking"
    return "revived_pending"


INV_US_FAULTS = ("grant-inactive-agent", "revive-under-revocation")
INV_US_ITEMS = [
    (f"em{int(em)}-se{int(se)}-rm{int(rm)}-ar{int(ar)}-aa{int(aa)}", (em, se, rm, ar, aa))
    for em in (False, True)
    for se in (False, True)
    for rm in (False, True)
    for ar in (False, True)
    for aa in (False, True)
    if not (not se and (rm or ar)) and not (em and (rm or ar))
]

matrix(INVITES_IDENTITY_PY, "m137_inv_seat_revival_and_active_guard", (
    "if seat.removed_at is not None and await active_revocation_for_seat(db, seat) is not None:",
    'raise HTTPException(status_code=409, detail="这个席位仍在撤权核对中，请等原房主确认后再邀请")',
    'seat.group_status = "pending"',
    "if not agent.is_active:",
    'raise HTTPException(status_code=409, detail="Agent registration unavailable")',
), observable_rows(computed_rows(INV_US_ITEMS, _inv_upsert_seat_model), _inv_upsert_seat_model, INV_US_FAULTS),
    _inv_upsert_seat_model, INV_US_FAULTS, gap=2000)


# ==============================================================================
# 3. backend/app/auth/email_otp.py
# ==============================================================================

def _otp_email_validate_model(state, fault):
    raw, has_ctrl = state
    if has_ctrl and fault != "allow-ctrl":
        return "422_ctrl"
    cleaned = unicodedata.normalize("NFKC", raw).strip()
    if len(cleaned) < 5 or len(cleaned) > 254 or any(ch.isspace() for ch in cleaned):
        return "422_len_ws"
    local, sep, domain = cleaned.partition("@")
    if not sep or "@" in domain:
        return "422_at"
    if (
        not local
        or len(local) > 64
        or local.startswith(".")
        or local.endswith(".")
        or (".." in local and fault != "allow-double-dot")
    ):
        return "422_local"
    if (
        not domain
        or len(domain) > 253
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or (".." in domain and fault != "allow-double-dot")
    ):
        return "422_domain"
    labels = domain.split(".")
    label_re = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
    if any(not label_re.fullmatch(label) for label in labels):
        return "422_label"
    tld = labels[-1]
    if len(tld) < 2 or not (tld.isalpha() or tld.lower().startswith("xn--")):
        return "422_tld"
    return cleaned.lower()


OTP_EV_FAULTS = ("allow-ctrl", "allow-double-dot")
OTP_EV_ITEMS = [
    ("ctrl-char", ("a@b.co", True)),
    ("double-dot-local", ("a..b@example.com", False)),
    ("double-dot-domain", ("user@a..b.com", False)),
    ("valid-basic", ("User@Example.COM", False)),
    ("valid-punycode", ("a@b.xn--fiqs8s", False)),
]

matrix(EMAIL_OTP_PY, "m137_otp_email_validation_rules", (
    "if not metadata_text_is_clean(raw) or has_invisible_metadata_chars(raw):",
    'cleaned = unicodedata.normalize("NFKC", raw).strip()',
    'or ".." in local',
    'or ".." in domain',
    'if len(tld) < 2 or not (tld.isalpha() or tld.lower().startswith("xn--")):',
), observable_rows(computed_rows(OTP_EV_ITEMS, _otp_email_validate_model), _otp_email_validate_model, OTP_EV_FAULTS),
    _otp_email_validate_model, OTP_EV_FAULTS, gap=2500)


def _otp_canonical_code_model(state, fault):
    code = state
    if not isinstance(code, str):
        return False
    if fault == "allow-whitespace-trim":
        code = code.strip()
    if len(code) != 6:
        return False
    if fault == "allow-unicode-digits":
        return code.isdigit()
    return all("0" <= ch <= "9" for ch in code)


OTP_CC_FAULTS = ("allow-whitespace-trim", "allow-unicode-digits")
OTP_CC_ITEMS = [
    ("ascii-6", "123456"),
    ("leading-space", " 123456"),
    ("trailing-newline", "123456\n"),
    ("fullwidth-6", "\uff11\uff12\uff13\uff14\uff15\uff16"),
    ("arabic-indic-6", "\u0661\u0662\u0663\u0664\u0665\u0666"),
    ("short-5", "12345"),
    ("long-7", "1234567"),
    ("alpha", "12345a"),
]

matrix(EMAIL_OTP_PY, "m137_otp_canonical_six_digit_code", (
    "def _otp_code_is_canonical(code: object) -> bool:",
    'return isinstance(code, str) and len(code) == 6 and all("0" <= char <= "9" for char in code)',
    "if not _otp_code_is_canonical(code):",
    'raise HTTPException(status_code=400, detail="请输入 6 位数字验证码")',
), observable_rows(computed_rows(OTP_CC_ITEMS, _otp_canonical_code_model), _otp_canonical_code_model, OTP_CC_FAULTS),
    _otp_canonical_code_model, OTP_CC_FAULTS, gap=1000)


def _otp_provider_config_model(state, fault):
    provider, env, has_a, has_b = state
    if provider == "cloudflare_worker":
        return has_a and has_b
    if provider == "resend":
        return has_a and has_b
    if provider == "smtp":
        return has_a and has_b
    if provider == "console":
        if fault == "allow-console-in-prod":
            return True
        return env in ("development", "test", "testing", "dev")
    return False


OTP_PC_FAULTS = ("allow-console-in-prod",)
OTP_PC_ITEMS = [
    (f"console-{env}", ("console", env, True, True))
    for env in ("development", "test", "testing", "dev", "production", "staging")
]

matrix(EMAIL_OTP_PY, "m137_otp_console_provider_env_gate", (
    'if provider == "console":',
    'env = (settings.environment or "").strip().lower()',
    'return env in ("development", "test", "testing", "dev")',
), observable_rows(computed_rows(OTP_PC_ITEMS, _otp_provider_config_model), _otp_provider_config_model, OTP_PC_FAULTS),
    _otp_provider_config_model, OTP_PC_FAULTS, gap=600)


def _otp_verify_lua_model(state, fault):
    exists, expired, matched, attempts, shared_required, redis_up = state
    if not redis_up and shared_required and fault != "fallback-in-prod":
        return "503_unavailable"
    if not exists or expired:
        return "400_missing"
    if matched:
        return "ok_consumed"
    next_attempts = attempts + 1
    limit = 6 if fault == "off-by-one-lockout" else 5
    if next_attempts >= limit:
        return "400_locked"
    return f"400_mismatch_{next_attempts}"


OTP_VL_FAULTS = ("fallback-in-prod", "off-by-one-lockout")
OTP_VL_ITEMS = [
    (f"e{int(ex)}-xp{int(xp)}-m{int(mt)}-a{at}-sr{int(sr)}-ru{int(ru)}", (ex, xp, mt, at, sr, ru))
    for ex in (True,)
    for xp in (False,)
    for mt in (False, True)
    for at in (0, 3, 4)
    for sr in (False, True)
    for ru in (False, True)
    if not (mt and at > 0)
]

matrix(EMAIL_OTP_PY, "m137_otp_verify_lockout_and_shared_redis", (
    "MAX_OTP_ATTEMPTS = 5",
    "attempts = attempts + 1",
    "if attempts >= max_attempts then",
    "redis.call('DEL', KEYS[1])",
    "if _shared_otp_required(settings):",
    "_raise_shared_otp_unavailable()",
), observable_rows(computed_rows(OTP_VL_ITEMS, _otp_verify_lua_model), _otp_verify_lua_model, OTP_VL_FAULTS),
    _otp_verify_lua_model, OTP_VL_FAULTS, gap=12000)


def _otp_delivery_headers_model(state, fault):
    from_addr_clean, from_name_clean, to_clean = state
    if fault == "skip-header-check":
        return "ok"
    if not from_addr_clean or not from_name_clean:
        return "503_bad_config"
    if not to_clean:
        return "422_bad_to"
    return "ok"


OTP_DH_FAULTS = ("skip-header-check",)
OTP_DH_ITEMS = [
    (f"fa{int(fa)}-fn{int(fn)}-to{int(to)}", (fa, fn, to))
    for fa, fn, to in product((False, True), repeat=3)
]

matrix(EMAIL_OTP_PY, "m137_otp_delivery_header_crlf_guard", (
    "def _validate_delivery_headers(from_address: str, from_name: str, to_email: str) -> None:",
    "if (from_address and not metadata_text_is_clean(from_address)) or not metadata_text_is_clean(from_name):",
    'raise HTTPException(status_code=503, detail="邮件服务配置无效")',
    "if not metadata_text_is_clean(to_email):",
    'raise HTTPException(status_code=422, detail="邮箱包含非法控制字符")',
), observable_rows(computed_rows(OTP_DH_ITEMS, _otp_delivery_headers_model), _otp_delivery_headers_model, OTP_DH_FAULTS),
    _otp_delivery_headers_model, OTP_DH_FAULTS, gap=600)


# ==============================================================================
# 4. backend/app/auth/rate_limit_proxy.py
# ==============================================================================

_PRIVATE_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)


def _rlp_unmap(value: str):
    try:
        parsed = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return parsed.ipv4_mapped
    return parsed


def _rlp_client_ip_model(state, fault):
    client_host, hops, is_prod, has_env_proxies = state
    trusted_defaults = ["127.0.0.1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
    if is_prod and not has_env_proxies and fault != "trust-private-in-prod":
        trusted = ["127.0.0.1"]
    else:
        trusted = trusted_defaults

    def is_trusted(host):
        ip = _rlp_unmap(host) if fault != "skip-ipv4-unmap" else None
        if ip is None:
            try:
                ip = ipaddress.ip_address(host)
            except ValueError:
                return host in trusted
        for p in trusted:
            if "/" in p:
                net = ipaddress.ip_network(p, strict=False)
                if ip.version == net.version and ip in net:
                    return True
            else:
                pip = _rlp_unmap(p)
                if pip is not None and ip == pip:
                    return True
        return False

    norm_host = str(_rlp_unmap(client_host)) if (_rlp_unmap(client_host) and fault != "skip-ipv4-unmap") else client_host
    if not hops or not is_trusted(client_host):
        return norm_host
    norm_hops = [
        str(_rlp_unmap(h)) if (_rlp_unmap(h) and fault != "skip-ipv4-unmap") else h
        for h in hops
    ]
    seq = norm_hops if fault == "walk-left-to-right" else list(reversed(norm_hops))
    for h in seq:
        if not is_trusted(h):
            return h if _rlp_unmap(h) else norm_host
    return norm_hops[0]


RLP_FAULTS = ("trust-private-in-prod", "skip-ipv4-unmap", "walk-left-to-right")
RLP_ITEMS = [
    ("dev-single-untrusted-hop", ("10.0.0.2", ("203.0.113.9",), False, False)),
    ("dev-spoofed-left-hop", ("10.0.0.2", ("198.51.100.7", "203.0.113.9"), False, False)),
    ("dev-trusted-chain", ("127.0.0.1", ("203.0.113.9", "10.0.0.5"), False, False)),
    ("prod-private-untrusted-no-env", ("10.0.0.2", ("203.0.113.9",), True, False)),
    ("prod-private-trusted-with-env", ("10.0.0.2", ("203.0.113.9",), True, True)),
    ("prod-loopback-trusted", ("127.0.0.1", ("198.51.100.1", "203.0.113.4"), True, False)),
    ("mapped-v4-client-behind-proxy", ("::ffff:127.0.0.1", ("198.51.100.1", "::ffff:203.0.113.4"), True, False)),
    ("mapped-v4-direct-client", ("::ffff:203.0.113.8", ("198.51.100.1",), True, False)),
    ("all-trusted-hops-origin", ("127.0.0.1", ("10.0.0.8", "10.0.0.9"), False, False)),
    ("garbage-rightmost-falls-back", ("127.0.0.1", ("203.0.113.5", "not-an-ip"), True, False)),
]

matrix(RATE_LIMIT_PROXY_PY, "m137_rlp_xff_right_to_left_and_unmap", (
    "if os.environ.get(_TRUSTED_PROXIES_ENV):",
    "return [proxy for proxy in configured if proxy not in _DEFAULT_PRIVATE_NETWORKS]",
    "if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:",
    "for hop in reversed(hops):",
    "if not _is_trusted_proxy(hop):",
    "hop = hop if _unmapped_ip(hop) else client_host",
), observable_rows(computed_rows(RLP_ITEMS, _rlp_client_ip_model), _rlp_client_ip_model, RLP_FAULTS),
    _rlp_client_ip_model, RLP_FAULTS, gap=5000)


# ==============================================================================
# 5. backend/app/chat/delivery_service.py
# ==============================================================================

def _deliv_authorize_model(state, fault):
    has_nul_or_surr, agent_match, task_match, room_match, attempt_is_int, attempt_match, msg_type, task_status = state
    if has_nul_or_surr and fault != "allow-bad-id":
        return "denied"
    if not (agent_match and task_match and room_match and attempt_match):
        return "denied"
    if not attempt_is_int and fault != "accept-bool-attempt":
        return "denied"
    if msg_type == "task_cancel_ack" and task_status == "canceled":
        return "cancel_ack_agent_only"
    return "validate_task"


DELIV_AUTH_FAULTS = ("allow-bad-id", "accept-bool-attempt")
DELIV_AUTH_ITEMS = [
    (f"ns{int(ns)}-ai{int(ai)}-mt_{mt}-ts_{ts}", (ns, True, True, True, ai, True, mt, ts))
    for ns in (False, True)
    for ai in (False, True)
    for mt in ("task_ack", "task_cancel_ack")
    for ts in ("running", "canceled")
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_authorize_id_and_attempt_type", (
    'if "\\x00" in delivery_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in delivery_id):',
    'and type(raw.get("attempt")) is int and delivery.attempt == raw["attempt"]):',
    'if raw.get("type") == "task_cancel_ack" and task.status == "canceled":',
    'if not agent or agent.user_type != "agent":',
), observable_rows(computed_rows(DELIV_AUTH_ITEMS, _deliv_authorize_model), _deliv_authorize_model, DELIV_AUTH_FAULTS),
    _deliv_authorize_model, DELIV_AUTH_FAULTS, gap=1500)


def _deliv_control_model(state, fault):
    kind, task_status, delivery_state, has_ack, same_owner, lease_alive, phase_ok, pct_is_int, pct_in_range = state
    if kind == "task_cancel_ack":
        if has_ack and not same_owner and fault != "allow-fresh-cancel-ack":
            return "denied"
        if task_status != "canceled" or delivery_state not in ("canceled", "cancel_ack"):
            return "denied"
        return "accepted_cancel_ack"
    if task_status != "active":
        return "denied"
    if kind == "task_ack" and delivery_state == "pending":
        if not lease_alive and fault != "accept-expired-ack":
            return "denied"
        return "accepted_ack"
    if not (delivery_state == "acked" and same_owner and (lease_alive or fault == "accept-expired-ack")):
        return "denied"
    if kind == "task_progress":
        if not phase_ok or not pct_is_int or not pct_in_range:
            return "denied"
    return f"accepted_{kind}"


DELIV_CTRL_FAULTS = ("allow-fresh-cancel-ack", "accept-expired-ack")
DELIV_CTRL_ITEMS = [
    ("cancel-ack-acked-same", ("task_cancel_ack", "canceled", "canceled", True, True, False, True, True, True)),
    ("cancel-ack-acked-diff", ("task_cancel_ack", "canceled", "canceled", True, False, False, True, True, True)),
    ("cancel-ack-unacked-diff", ("task_cancel_ack", "canceled", "canceled", False, False, False, True, True, True)),
    ("ack-pending-live", ("task_ack", "active", "pending", False, False, True, True, True, True)),
    ("ack-pending-expired", ("task_ack", "active", "pending", False, False, False, True, True, True)),
    ("lease-acked-same-live", ("task_lease", "active", "acked", True, True, True, True, True, True)),
    ("lease-acked-same-expired", ("task_lease", "active", "acked", True, True, False, True, True, True)),
    ("progress-acked-same-expired", ("task_progress", "active", "acked", True, True, False, True, True, True)),
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_control_lease_and_cancel_ack", (
    "if delivery.ack_at is not None and delivery.lease_owner != connection_id:",
    'if task.status != "canceled" or delivery.state not in {"canceled", "cancel_ack"}:',
    'if kind == "task_ack" and delivery.state == "pending":',
    "if not delivery.delivered_at or aware(delivery.delivered_at) + timedelta(seconds=LEASE_SECONDS) <= stamp:",
    'if phase not in {"queued", "running", "waiting", "finishing"} or type(percent) is not int or not 0 <= percent <= 100:',
), observable_rows(computed_rows(DELIV_CTRL_ITEMS, _deliv_control_model), _deliv_control_model, DELIV_CTRL_FAULTS),
    _deliv_control_model, DELIV_CTRL_FAULTS, gap=2000)


def _deliv_resume_cursor_model(state, fault):
    length, is_snap, keys_ok, agent_match, uuid_ok, after_le_upper = state
    if length > 512 and fault != "ignore-cursor-len":
        return "denied"
    if is_snap:
        if not keys_ok or not agent_match:
            return "denied"
        if not uuid_ok or (not after_le_upper and fault != "allow-after-gt-upper"):
            return "denied"
        return "ok_snap"
    return "ok_uuid" if uuid_ok else "denied"


DELIV_RC_FAULTS = ("ignore-cursor-len", "allow-after-gt-upper")
DELIV_RC_ITEMS = [
    ("ok-len-snap", (120, True, True, True, True, True)),
    ("too-long-snap", (513, True, True, True, True, True)),
    ("after-gt-upper", (120, True, True, True, True, False)),
    ("too-long-uuid", (600, False, True, True, True, True)),
    ("wrong-agent", (120, True, True, False, True, True)),
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_resume_cursor_bounds", (
    "if not isinstance(cursor, str) or len(cursor) > 512:",
    'if cursor.startswith("snap1:"):',
    'if set(data) != {"agent", "after", "upper"} or data["agent"] != agent_id:',
    "if str(uuid.UUID(upper)) != upper or after > upper:",
    "if str(uuid.UUID(after)) != after:",
), observable_rows(computed_rows(DELIV_RC_ITEMS, _deliv_resume_cursor_model), _deliv_resume_cursor_model, DELIV_RC_FAULTS),
    _deliv_resume_cursor_model, DELIV_RC_FAULTS, gap=1000)


# ==============================================================================
# 6. backend/app/core/json_boundary.py
# ==============================================================================

def _jb_depth_model(state, fault):
    source, max_depth = state
    depth = 0
    in_string = False
    escaped = False
    for ch in source:
        if in_string and fault != "ignore-strings":
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"' and fault != "ignore-strings":
            in_string = True
        elif ch in "[{":
            depth += 1
            if (depth >= max_depth if fault == "strict-lt-depth" else depth > max_depth):
                return True
        elif ch in "]}":
            depth = max(0, depth - 1)
    return False


JB_DP_FAULTS = ("ignore-strings", "strict-lt-depth")
JB_DP_ITEMS = [
    ("exact-max-3", ("[[[]]]", 3)),
    ("over-max-4", ("[[[[]]]]", 3)),
    ("brackets-in-string", ('"[[[[[]]]]]"', 2)),
    ("escaped-quote-in-string", ('"\\"[["', 1)),
    ("object-exact-2", ('{"a":{}}', 2)),
    ("object-over-3", ('{"a":{"b":{}}}', 2)),
    ("mixed-exact-4", ('[{"a":[1]}]', 4)),
]

matrix(JSON_BOUNDARY_PY, "m137_jb_depth_lexical_limit", (
    "MAX_JSON_DEPTH = 32",
    "def json_depth_exceeded(source: str | bytes | bytearray, max_depth: int = MAX_JSON_DEPTH) -> bool:",
    "if byte in (0x5B, 0x7B):",
    "depth += 1",
    "if depth > max_depth:",
    "return True",
), observable_rows(computed_rows(JB_DP_ITEMS, _jb_depth_model), _jb_depth_model, JB_DP_FAULTS),
    _jb_depth_model, JB_DP_FAULTS, gap=1500)


def _jb_forbidden_escape_model(state, fault):
    kind = state
    if kind == "raw_nul":
        return fault != "allow-raw-nul"
    if kind == "escaped_nul":
        return fault != "allow-raw-nul"
    if kind == "raw_high_surr":
        return fault != "allow-surrogate"
    if kind == "escaped_high_only":
        return fault != "allow-surrogate"
    if kind == "escaped_low_only":
        return fault != "allow-surrogate"
    if kind == "escaped_valid_pair":
        return False
    if kind == "double_backslash_u0000":
        return False
    return False


JB_FE_FAULTS = ("allow-raw-nul", "allow-surrogate")
JB_FE_ITEMS = [
    ("raw-nul", "raw_nul"),
    ("escaped-nul", "escaped_nul"),
    ("raw-high-surr", "raw_high_surr"),
    ("escaped-high-only", "escaped_high_only"),
    ("escaped-low-only", "escaped_low_only"),
    ("escaped-valid-pair", "escaped_valid_pair"),
    ("double-backslash-u0000", "double_backslash_u0000"),
]

matrix(JSON_BOUNDARY_PY, "m137_jb_forbidden_nul_and_surrogates", (
    'if b"\\x00" in data:',
    "if isinstance(source, str) and any(0xD800 <= ord(ch) <= 0xDFFF for ch in source):",
    "if data[i] == 0xED and 0xA0 <= data[i + 1] <= 0xBF and 0x80 <= data[i + 2] <= 0xBF:",
    "if value == 0:",
    "if 0xD800 <= value <= 0xDBFF:",
    "if 0xDC00 <= value <= 0xDFFF:",
), observable_rows(computed_rows(JB_FE_ITEMS, _jb_forbidden_escape_model), _jb_forbidden_escape_model, JB_FE_FAULTS),
    _jb_forbidden_escape_model, JB_FE_FAULTS, gap=2500)


def _jb_nonfinite_model(state, fault):
    in_string, token_kind = state
    if in_string and fault != "scan-inside-strings":
        return False
    if token_kind in ("NaN", "Infinity", "-Infinity"):
        return fault != "allow-constants"
    if token_kind == "overflow_float":
        return fault != "allow-constants"
    return False


JB_NF_FAULTS = ("scan-inside-strings", "allow-constants")
JB_NF_ITEMS = [
    (f"s{int(ins)}-{tk}", (ins, tk))
    for ins in (False, True)
    for tk in ("NaN", "Infinity", "-Infinity", "overflow_float", "normal_float", "int")
]

matrix(JSON_BOUNDARY_PY, "m137_jb_nonfinite_outside_strings", (
    'rb"NaN|-?Infinity"',
    "outside = _json_outside_strings(data)",
    "if _JSON_NONDECIMAL_CONSTANT_RE.search(outside):",
    "if not math.isfinite(float(token)):",
    "def json_tree_has_nonfinite_number(value: object) -> bool:",
), observable_rows(computed_rows(JB_NF_ITEMS, _jb_nonfinite_model), _jb_nonfinite_model, JB_NF_FAULTS),
    _jb_nonfinite_model, JB_NF_FAULTS, gap=1500)


# ==============================================================================
# 7. backend/app/core/security.py
# ==============================================================================

def _sec_finite_model(state, fault):
    kind = state
    if kind == "bool":
        return fault == "use-isinstance-int"
    if kind in ("nan", "inf", "-inf"):
        return fault == "skip-isfinite"
    if kind in ("str", "none"):
        return False
    return True


SEC_FN_FAULTS = ("use-isinstance-int", "skip-isfinite")
SEC_FN_ITEMS = [
    ("bool", "bool"),
    ("nan", "nan"),
    ("inf", "inf"),
    ("-inf", "-inf"),
    ("int", "int"),
    ("float", "float"),
    ("str", "str"),
    ("none", "none"),
]

matrix(SECURITY_PY, "m137_sec_finite_number_strict_type", (
    "def _finite_number(value: Any) -> float | None:",
    "if type(value) not in (int, float) or not math.isfinite(value):",
    "return None",
    "return float(value)",
), observable_rows(computed_rows(SEC_FN_ITEMS, _sec_finite_model), _sec_finite_model, SEC_FN_FAULTS),
    _sec_finite_model, SEC_FN_FAULTS, gap=400)


def _sec_session_claims_revoked_model(state, fault):
    typ, has_sub, store_available, revoked, before_state, sid_matches_keep, has_iat, iat_le_cutoff = state
    if typ != "human":
        return False
    if not has_sub:
        return True
    if not store_available:
        return fault != "fail-open-without-store"
    if revoked:
        return True
    if before_state == "none":
        return False
    if before_state == "malformed":
        return fault != "ignore-malformed-before"
    if sid_matches_keep:
        return False
    if not has_iat:
        return True
    return iat_le_cutoff


SEC_SR_FAULTS = ("fail-open-without-store", "ignore-malformed-before")
SEC_SR_ITEMS = [
    ("no-store-human", ("human", True, False, False, "none", False, True, False)),
    ("malformed-before-human", ("human", True, True, False, "malformed", False, True, False)),
    ("malformed-before-keep-sid", ("human", True, True, False, "malformed", True, True, False)),
    ("no-store-keep-sid", ("human", True, False, False, "valid", True, True, True)),
    ("malformed-before-no-iat", ("human", True, True, False, "malformed", False, False, False)),
]

matrix(SECURITY_PY, "m137_sec_session_revocation_fail_closed", (
    "if not store_available:",
    "return True",
    "if revoked:",
    "return True",
    'if before.get("malformed"):',
    'if sid and sid == before["keep_sid"]:',
    "return False",
    'return issued_at <= float(before["cutoff"])',
), observable_rows(computed_rows(SEC_SR_ITEMS, _sec_session_claims_revoked_model), _sec_session_claims_revoked_model, SEC_SR_FAULTS),
    _sec_session_claims_revoked_model, SEC_SR_FAULTS, gap=800)


def _sec_validate_sid_model(state, fault):
    env, sid_kind = state
    if sid_kind == "none":
        if fault == "allow-missing-sid-prod":
            return "ok"
        return "ok" if env in ("development", "dev", "test", "testing", "local") else "reject"
    if sid_kind in ("len15", "len65", "non_alnum", "non_str"):
        return "ok" if fault == "skip-sid-shape" else "reject"
    return "ok"


SEC_VS_FAULTS = ("allow-missing-sid-prod", "skip-sid-shape")
SEC_VS_ITEMS = [
    (f"{env}-{sk}", (env, sk))
    for env in ("production", "staging", "dev", "test")
    for sk in ("none", "len15", "len65", "non_alnum", "non_str", "len16_ok")
]

matrix(SECURITY_PY, "m137_sec_validate_session_id_shape", (
    '_LEGACY_TOKEN_ENVIRONMENTS = {"development", "dev", "test", "testing", "local"}',
    "if settings.environment not in _LEGACY_TOKEN_ENVIRONMENTS:",
    'raise ValueError("missing session id")',
    "elif not isinstance(sid, str) or not 16 <= len(sid) <= 64 or not sid.isalnum():",
), observable_rows(computed_rows(SEC_VS_ITEMS, _sec_validate_sid_model), _sec_validate_sid_model, SEC_VS_FAULTS),
    _sec_validate_sid_model, SEC_VS_FAULTS, gap=14000)


def _sec_ws_ticket_valid_model(state, fault):
    is_dict, has_sub, typ, has_sid, exp_ok, iat_ok, session_unexpired, not_revoked = state
    if not is_dict or not has_sub or typ != "human" or not has_sid:
        return False
    if not exp_ok or not iat_ok:
        return False
    if not session_unexpired and fault != "ignore-session-exp":
        return False
    if not not_revoked and fault != "ignore-revoked":
        return False
    return True


SEC_WT_FAULTS = ("ignore-session-exp", "ignore-revoked")
SEC_WT_ITEMS = [
    (f"se{int(se)}-nr{int(nr)}", (True, True, "human", True, True, True, se, nr))
    for se in (False, True)
    for nr in (False, True)
]

matrix(SECURITY_PY, "m137_sec_ws_ticket_session_and_revoke", (
    "def _valid_ws_ticket_payload(payload: dict[str, Any]) -> dict[str, Any] | None:",
    'if not payload.get("sub") or payload.get("typ") != "human" or not payload.get("sid"):',
    "if ws_ticket_session_expired(payload):",
    "if session_claims_revoked(payload):",
    "raw = client.getdel(key)",
), observable_rows(computed_rows(SEC_WT_ITEMS, _sec_ws_ticket_valid_model), _sec_ws_ticket_valid_model, SEC_WT_FAULTS),
    _sec_ws_ticket_valid_model, SEC_WT_FAULTS, gap=1200)


def _sec_current_user_model(state, fault):
    has_creds, user_found, type_match, is_active = state
    if not has_creds or not user_found:
        return "401"
    if not type_match and fault != "ignore-type-mismatch":
        return "401"
    if not is_active and fault != "allow-inactive":
        return "401"
    return "ok"


SEC_CU_FAULTS = ("ignore-type-mismatch", "allow-inactive")
SEC_CU_ITEMS = [
    (f"tm{int(tm)}-ac{int(ac)}", (True, True, tm, ac))
    for tm in (False, True)
    for ac in (False, True)
]

matrix(SECURITY_PY, "m137_sec_get_current_user_guards", (
    "if token_user_type != user.user_type:",
    'raise HTTPException(status_code=401, detail="Account type mismatch")',
    'if not getattr(user, "is_active", True):',
    'raise HTTPException(status_code=401, detail="Inactive account")',
), observable_rows(computed_rows(SEC_CU_ITEMS, _sec_current_user_model), _sec_current_user_model, SEC_CU_FAULTS),
    _sec_current_user_model, SEC_CU_FAULTS, gap=500)


# ==============================================================================
# 8. backend/app/gateway/routes.py
# ==============================================================================

def _gw_safe_url_model(state, fault):
    raw, has_invisible = state
    stripped = (raw or "").strip()
    if has_invisible and fault != "allow-invisible":
        return ""
    if "\\" in stripped and fault != "allow-backslash":
        return ""
    try:
        parsed = urlsplit(stripped)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https") or not parsed.hostname:
            return ""
        host = parsed.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = parsed.port
    except (TypeError, ValueError):
        return ""
    netloc = host if port is None else f"{host}:{port}"
    if fault == "keep-query-and-creds":
        return stripped
    return urlunsplit((scheme, netloc, parsed.path or "", "", ""))


GW_SU_FAULTS = ("allow-invisible", "allow-backslash", "keep-query-and-creds")
GW_SU_ITEMS = [
    ("https-creds-query-frag", ("https://user:pass@example.com:8443/a2a?tok=1#x", False)),
    ("http-plain-query", ("http://parlor.local/api?debug=1", False)),
    ("backslash-in-url", ("https://example.com\\@evil.test/", False)),
    ("invisible-char", ("https://example.com/a", True)),
    ("javascript-scheme", ("javascript:alert(1)", False)),
    ("ipv6-host", ("https://[::1]:8000/a2a?x=1", False)),
    ("ftp-scheme", ("ftp://example.com/file", False)),
]

matrix(GATEWAY_ROUTES_PY, "m137_gw_safe_public_url_sanitization", (
    "def _safe_public_url(raw_url: str) -> str:",
    "if _url_text_has_invisible_or_whitespace_chars(stripped):",
    'if "\\\\" in stripped:',
    'if scheme not in {"http", "https"} or not parsed.hostname:',
    'return urlunsplit((scheme, netloc, parsed.path or "", "", ""))',
), observable_rows(computed_rows(GW_SU_ITEMS, _gw_safe_url_model), _gw_safe_url_model, GW_SU_FAULTS),
    _gw_safe_url_model, GW_SU_FAULTS, gap=800)


# ==============================================================================
# 9. backend/app/repository/routes.py
# ==============================================================================

def _repo_service_path_model(state, fault):
    room_id, raw_symlink, parent_ok, name_match, is_dir, git_symlink, git_is_dir = state
    bad_room = (
        not room_id
        or room_id in (".", "..")
        or any(ch in room_id for ch in ("\x00", "/", "\\"))
        or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)
    )
    if bad_room and fault != "allow-traversal":
        return "404"
    if raw_symlink and fault != "follow-symlink":
        return "404"
    if not parent_ok or not name_match or not is_dir:
        return "404"
    if (git_symlink and fault != "follow-symlink") or not git_is_dir:
        return "404"
    return "ok"


REPO_SP_FAULTS = ("allow-traversal", "follow-symlink")
REPO_SP_ITEMS = [
    ("empty", ("", False, True, True, True, False, True)),
    ("dot", (".", False, True, True, True, False, True)),
    ("dotdot", ("..", False, True, True, True, False, True)),
    ("slash", ("a/b", False, True, True, True, False, True)),
    ("backslash", ("a\\b", False, True, True, True, False, True)),
    ("nul", ("a\x00b", False, True, True, True, False, True)),
    ("surrogate", ("a\ud800b", False, True, True, True, False, True)),
    ("room-symlink", ("room1", True, True, True, True, False, True)),
    ("git-symlink", ("room1", False, True, True, True, True, True)),
    ("valid-room", ("room1", False, True, True, True, False, True)),
]

matrix(REPOSITORY_ROUTES_PY, "m137_repo_room_id_and_symlink_boundary", (
    'or room_id in {".", ".."}',
    'or any(ch in room_id for ch in ("\\x00", "/", "\\\\"))',
    "or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)",
    "if raw_target.is_symlink():",
    "if target.parent != root or target.name != room_id or not target.is_dir():",
    "if git_metadata.is_symlink() or not git_metadata.is_dir():",
), observable_rows(computed_rows(REPO_SP_ITEMS, _repo_service_path_model), _repo_service_path_model, REPO_SP_FAULTS),
    _repo_service_path_model, REPO_SP_FAULTS, gap=800)


# ==============================================================================
# 10. backend/app/ws/connection_manager.py
# ==============================================================================

def _ws_connect_caps_model(state, fault):
    room_count, user_count, has_user = state
    over_room = (room_count > 512) if fault == "off-by-one-room" else (room_count >= 512)
    over_user = has_user and ((user_count > 16) if fault == "off-by-one-user" else (user_count >= 16))
    return "close_4029" if (over_room or over_user) else "accept"


WS_CC_FAULTS = ("off-by-one-room", "off-by-one-user")
WS_CC_ITEMS = [
    ("room-511-user-0", (511, 0, True)),
    ("room-512-user-0", (512, 0, True)),
    ("room-513-user-0", (513, 0, True)),
    ("room-10-user-15", (10, 15, True)),
    ("room-10-user-16", (10, 16, True)),
    ("room-10-user-17", (10, 17, True)),
    ("room-512-anon", (512, 0, False)),
    ("room-511-anon", (511, 0, False)),
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_connection_room_and_user_caps", (
    "MAX_CONNECTIONS_PER_ROOM = 512",
    "MAX_CONNECTIONS_PER_USER_PER_ROOM = 16",
    "over_room_cap = len(self._connections[room_id]) >= MAX_CONNECTIONS_PER_ROOM",
    "and self._user_connection_count(room_id, user_id) >= MAX_CONNECTIONS_PER_USER_PER_ROOM",
    "if over_room_cap or over_user_cap:",
    'raise ConnectionLimitExceeded("websocket connection limit exceeded")',
), observable_rows(computed_rows(WS_CC_ITEMS, _ws_connect_caps_model), _ws_connect_caps_model, WS_CC_FAULTS),
    _ws_connect_caps_model, WS_CC_FAULTS, gap=5500)


def _ws_frame_budget_model(state, fault):
    byte_len, has_nonfinite = state
    if has_nonfinite and fault != "allow-nonfinite":
        return "value_error_nonfinite"
    over = (byte_len >= 65536) if fault == "strict-lt-budget" else (byte_len > 65536)
    return "value_error_size" if over else "ok"


WS_FB_FAULTS = ("allow-nonfinite", "strict-lt-budget")
WS_FB_ITEMS = [
    ("size-65535-fin", (65535, False)),
    ("size-65536-fin", (65536, False)),
    ("size-65537-fin", (65537, False)),
    ("size-100-nan", (100, True)),
    ("size-65536-nan", (65536, True)),
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_outbound_frame_budget_and_nonfinite", (
    "MAX_OUTBOUND_FRAME_BYTES = 65536",
    "if json_tree_has_nonfinite_number(payload):",
    'raise ValueError("non-finite JSON number")',
    'if len(encoded.encode("utf-8")) > MAX_OUTBOUND_FRAME_BYTES:',
    'raise ValueError("outbound frame too large")',
), observable_rows(computed_rows(WS_FB_ITEMS, _ws_frame_budget_model), _ws_frame_budget_model, WS_FB_FAULTS),
    _ws_frame_budget_model, WS_FB_FAULTS, gap=2500)


def _ws_cache_key_model(state, fault):
    frame_type, exact_keys, id_nonempty, types_ok, depth_ok = state
    cacheable = {"message", "presence_snapshot", "user_online", "user_offline", "room_updated"}
    if frame_type not in cacheable:
        return "uncached"
    if frame_type == "message":
        if not exact_keys or not types_ok or (not id_nonempty and fault != "cache-empty-id"):
            return "uncached"
        return "cached_message"
    if frame_type == "presence_snapshot":
        if not exact_keys or not types_ok:
            return "uncached"
        return "cached_presence"
    if not depth_ok and fault != "skip-depth-check":
        return "uncached"
    return "cached_frame"


WS_CK_FAULTS = ("cache-empty-id", "skip-depth-check")
WS_CK_ITEMS = [
    ("message-empty-id", ("message", True, False, True, True)),
    ("room-updated-deep", ("room_updated", True, True, True, False)),
    ("user-online-deep", ("user_online", True, True, True, False)),
    ("user-offline-deep", ("user_offline", True, True, True, False)),
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_fanout_cache_key_guards", (
    "if not message[\"id\"]:",
    "return None",
    "if not _json_depth_within_limit(payload):",
    "return None",
), observable_rows(computed_rows(WS_CK_ITEMS, _ws_cache_key_model), _ws_cache_key_model, WS_CK_FAULTS),
    _ws_cache_key_model, WS_CK_FAULTS, gap=1500)


def _ws_gone_and_auth_check_model(state, fault):
    in_room_conns, entry_room_match, has_entry, has_identity, auth_ok, same_entry_after = state
    gone = (
        not in_room_conns
        or (has_entry and not entry_room_match)
        or (not has_entry and has_identity)
    )
    if gone and fault != "ignore-gone":
        return "gone_denied"
    if not auth_ok:
        return "auth_denied"
    if not same_entry_after and fault != "ignore-entry-swap":
        return "swap_denied"
    return "send_ok"


WS_GA_FAULTS = ("ignore-gone", "ignore-entry-swap")
WS_GA_ITEMS = [
    (f"ir{int(ir)}-em{int(em)}-he{int(he)}-hi{int(hi)}-sa{int(sa)}", (ir, em, he, hi, True, sa))
    for ir in (False, True)
    for em in (False, True)
    for he in (False, True)
    for hi in (False, True)
    for sa in (False, True)
    if not (not he and not em)
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_gone_and_authorization_swap_guard", (
    "or (entry is not None and entry[0] != room_id)",
    "or (entry is None and websocket in self._connection_identities))",
    "if self.online.get(websocket) is not before:",
    "return False",
), observable_rows(computed_rows(WS_GA_ITEMS, _ws_gone_and_auth_check_model), _ws_gone_and_auth_check_model, WS_GA_FAULTS),
    _ws_gone_and_auth_check_model, WS_GA_FAULTS, gap=2500)


def _ws_depth_limit_model(state, fault):
    depth, max_depth = state
    return (depth < max_depth) if fault == "strict-lt-depth" else (depth <= max_depth)


WS_DL_FAULTS = ("strict-lt-depth",)
WS_DL_ITEMS = [
    (f"d{d}-m{m}", (d, m))
    for m in (32,)
    for d in (31, 32)
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_json_depth_limit_exact_boundary", (
    "def _json_depth_within_limit(value: object, max_depth: int = 32) -> bool:",
    "if depth > max_depth:",
    "return False",
), observable_rows(computed_rows(WS_DL_ITEMS, _ws_depth_limit_model), _ws_depth_limit_model, WS_DL_FAULTS),
    _ws_depth_limit_model, WS_DL_FAULTS, gap=400)


# ==============================================================================
# 11. workers/xmtp-member/src/connectors/http.ts
# ==============================================================================

def _chttp_timeout_model(state, fault):
    raw = state
    if raw is None:
        return 15_000
    if isinstance(raw, bool) or not isinstance(raw, int):
        return "throw" if fault != "allow-float" else raw
    if raw < 1:
        return "throw" if fault != "allow-zero" else raw
    if raw > 60_000:
        return "throw" if fault != "allow-over-max" else raw
    return raw


CHTTP_FAULTS = ("allow-float", "allow-zero", "allow-over-max")
CHTTP_ITEMS = [
    ("zero", 0),
    ("neg-1", -1),
    ("float-1.5", 1.5),
    ("over-60001", 60_001),
    ("huge-999999", 999_999),
]

matrix(CONNECTOR_HTTP_TS, "m137_chttp_timeout_bounds", (
    "const CONNECTOR_DEFAULT_TIMEOUT_MS = 15_000;",
    "const CONNECTOR_MAX_TIMEOUT_MS = 60_000;",
    "if (!Number.isInteger(timeout) || timeout < 1 || timeout > CONNECTOR_MAX_TIMEOUT_MS) {",
    'throw new Error("invalid_connector_timeout");',
    'return { ...init, signal, redirect: "error" };',
), observable_rows(computed_rows(CHTTP_ITEMS, _chttp_timeout_model), _chttp_timeout_model, CHTTP_FAULTS),
    _chttp_timeout_model, CHTTP_FAULTS, gap=700)


# ==============================================================================
# 12. workers/xmtp-member/src/connectors/registry.ts
# ==============================================================================

def _creg_find_model(state, fault):
    connectors, scope, account_id = state
    if not scope.strip():
        return None
    if account_id is not None and not account_id.strip():
        return None
    for cid, scopes, acct in connectors:
        if scope not in scopes:
            continue
        if account_id is None:
            if not acct or fault == "fallback-to-bound-account":
                return cid
            continue
        if acct == account_id or fault == "ignore-account-mismatch":
            return cid
    return None


CREG_FAULTS = ("fallback-to-bound-account", "ignore-account-mismatch")
CREG_SAMPLE = (("c_bound_a", ("mail",), "acct-a"), ("c_unbound", ("mail",), None), ("c_bound_b", ("mail",), "acct-b"))
CREG_ITEMS = [
    ("unbound-skips-bound-a", (CREG_SAMPLE, "mail", None)),
    ("only-bound-returns-none", ((("c_a", ("mail",), "acct-a"),), "mail", None)),
    ("exact-acct-b", (CREG_SAMPLE, "mail", "acct-b")),
    ("missing-acct-c", (CREG_SAMPLE, "mail", "acct-c")),
    ("unbound-only-with-acct", ((("c_u", ("mail",), None),), "mail", "acct-a")),
]

matrix(CONNECTOR_REGISTRY_TS, "m137_creg_find_connector_account_isolation", (
    "if (!scope.trim()) return null;",
    "if (accountId !== undefined && !accountId.trim()) return null;",
    "if (accountId === undefined) {",
    "if (!c.accountId) return c;",
    "if (c.accountId === accountId) return c;",
), observable_rows(computed_rows(CREG_ITEMS, _creg_find_model), _creg_find_model, CREG_FAULTS),
    _creg_find_model, CREG_FAULTS, gap=600)


# ==============================================================================
# 13. workers/xmtp-member/src/helper/cloudSeat.ts
# ==============================================================================

def _cs_check_status_model(state, fault):
    status, explicit_rev, detail, seat_match, group_status, paused_at, removed_at, invalid_ts = state
    if explicit_rev or (status == 403 and detail == "Agent account required") or (status == 404 and detail == "Seat not found"):
        return ("removed", True)
    if status in (403, 404):
        return ("removed", True if fault == "confirm-ambiguous-403-404" else False)
    if status != 200:
        return ("unknown", False)
    if invalid_ts and seat_match and group_status == "removed":
        return ("removed", False if fault == "drop-invalid-ts-removed" else True)
    if not seat_match or group_status not in ("pending", "added", "removed") or invalid_ts:
        return ("unknown", False)
    if removed_at or group_status == "removed":
        return ("removed", True)
    if paused_at:
        return ("paused", False)
    return ("active", False)


CS_CS_FAULTS = ("confirm-ambiguous-403-404", "drop-invalid-ts-removed")
CS_CS_ITEMS = [
    ("ambig-403", (403, False, "other", True, "added", False, False, False)),
    ("ambig-404", (404, False, "other", True, "added", False, False, False)),
    ("invalid-ts-removed", (200, False, None, True, "removed", False, False, True)),
]

matrix(CLOUD_SEAT_TS, "m137_cs_ambiguous_revocation_confirmation", (
    'if (res.status === 403 || res.status === 404) return fail("removed", res.status);',
    'if (invalidTimestamp && body.seat_id === options.seatId && body.group_status === "removed") {',
    'return { ...fail("removed", res.status), confirmedRemoval: true };',
), observable_rows(computed_rows(CS_CS_ITEMS, _cs_check_status_model), _cs_check_status_model, CS_CS_FAULTS),
    _cs_check_status_model, CS_CS_FAULTS, gap=800)


def _cs_renew_model(state, fault):
    renew_status, explicit_rev, detail, token_valid = state
    if explicit_rev or (renew_status == 409 and detail == "Seat removed"):
        return ("removed", True, False)
    if renew_status == 409 and detail == "Seat paused":
        return ("paused", False, False)
    if renew_status == 200 and (token_valid or fault == "accept-invalid-token"):
        return ("active", False, True)
    return ("active", False, False)


CS_RN_FAULTS = ("accept-invalid-token",)
CS_RN_ITEMS = [
    ("200-invalid-token", (200, False, None, False)),
]

matrix(CLOUD_SEAT_TS, "m137_cs_token_renewal_validation", (
    "if (renew.status === 200 && validAgentTokenText(tok)) {",
    "agentToken = tok;",
    "tokenRenewed = true;",
), observable_rows(computed_rows(CS_RN_ITEMS, _cs_renew_model), _cs_renew_model, CS_RN_FAULTS),
    _cs_renew_model, CS_RN_FAULTS, gap=400)


def _cs_interval_model(state, fault):
    raw = state
    if raw is None:
        return "default"
    is_int = isinstance(raw, int) and not isinstance(raw, bool)
    if is_int and 1 <= raw <= 2_147_483_647:
        return raw
    return raw if fault == "allow-bad-interval" else "default"


CS_IV_FAULTS = ("allow-bad-interval",)
CS_IV_ITEMS = [
    ("zero", 0),
    ("neg-5", -5),
    ("float-1.5", 1.5),
    ("over-int32", 2_147_483_648),
    ("bool-true", True),
]

matrix(CLOUD_SEAT_TS, "m137_cs_poll_interval_int32_bound", (
    "const intervalMs = Number.isSafeInteger(configuredInterval) && configuredInterval >= 1 && configuredInterval <= 2_147_483_647",
    "? configuredInterval : SEAT_POLL_INTERVAL_MS;",
), observable_rows(computed_rows(CS_IV_ITEMS, _cs_interval_model), _cs_interval_model, CS_IV_FAULTS),
    _cs_interval_model, CS_IV_FAULTS, gap=300)


# ==============================================================================
# 14. workers/xmtp-member/src/helper/detectedAssistants.ts
# ==============================================================================

def _da_dedupe_dirs_model(state, fault):
    dirs, platform, max_dirs = state
    seen = set()
    out = []
    for raw in dirs:
        if len(out) >= max_dirs and fault != "ignore-dir-cap":
            break
        d = raw.strip()
        if not d:
            continue
        is_abs = bool(re.match(r"^[A-Za-z]:\\", d)) if platform == "win32" else d.startswith("/")
        if not is_abs and fault != "allow-relative-dir":
            continue
        if platform == "win32":
            key = re.sub(r"[\\/]+", "\\\\", d).rstrip("\\").lower()
        else:
            key = re.sub(r"/+", "/", d).rstrip("/") or "/"
        if key in seen and fault != "skip-dedupe":
            continue
        seen.add(key)
        out.append(d)
    return tuple(out)


DA_DD_FAULTS = ("ignore-dir-cap", "allow-relative-dir", "skip-dedupe")
DA_DD_ITEMS = [
    ("posix-rel-and-dup", (("/usr/bin", "./bin", "/usr/bin/", "rel/dir"), "linux", 256)),
    ("posix-cap-2", (("/a", "/b", "/c"), "linux", 2)),
    ("win-case-and-slash-dup", (("C:\\Tools", "c:\\tools\\", "relative"), "win32", 256)),
    ("win-cap-1", (("C:\\A", "C:\\B"), "win32", 1)),
    ("posix-empty-and-root", (("", "/", "///"), "linux", 256)),
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_dedupe_search_dirs_bounds", (
    "export const MAX_ASSISTANT_SEARCH_DIRS = 256;",
    "if (out.length >= MAX_ASSISTANT_SEARCH_DIRS) break;",
    'const absolute = platform === "win32" ? path.win32.isAbsolute(dir) : path.posix.isAbsolute(dir);',
    "if (!absolute) continue;",
    "if (seen.has(key)) continue;",
), observable_rows(computed_rows(DA_DD_ITEMS, _da_dedupe_dirs_model), _da_dedupe_dirs_model, DA_DD_FAULTS),
    _da_dedupe_dirs_model, DA_DD_FAULTS, gap=800)


def _da_win_exts_model(state, fault):
    raw_exts, max_exts = state
    pat = re.compile(r"^\.[A-Za-z0-9]{1,16}$")
    seen = set()
    out = []
    for raw in raw_exts:
        if len(out) >= max_exts and fault != "ignore-ext-cap":
            break
        ext = raw.strip().lower()
        if (not pat.match(ext) and fault != "allow-bad-ext") or ext in seen:
            continue
        seen.add(ext)
        out.append(ext)
    return tuple(out)


DA_WE_FAULTS = ("ignore-ext-cap", "allow-bad-ext")
DA_WE_ITEMS = [
    ("valid-and-bad", ((".EXE", ".cmd", "exe", ".a/b", ".cmd"), 32)),
    ("cap-2", ((".exe", ".cmd", ".bat"), 2)),
    ("too-long-ext", ((".abcdefghijklmnopq", ".exe"), 32)),
    ("empty-dot", ((".", ".bat"), 32)),
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_windows_pathext_sanitization", (
    "const MAX_WINDOWS_PATH_EXTS = 32;",
    r"const WINDOWS_PATH_EXT_RE = /^\.[A-Za-z0-9]{1,16}$/;",
    "if (out.length >= MAX_WINDOWS_PATH_EXTS) break;",
    "if (!WINDOWS_PATH_EXT_RE.test(ext) || seen.has(ext)) continue;",
), observable_rows(computed_rows(DA_WE_ITEMS, _da_win_exts_model), _da_win_exts_model, DA_WE_FAULTS),
    _da_win_exts_model, DA_WE_FAULTS, gap=4000)


# ==============================================================================
# 15. workers/xmtp-member/src/revocations.ts
# ==============================================================================

def _rev_store_has_model(state, fault):
    overflow_all, conv_overflowed, exact_hit = state
    if overflow_all and fault != "ignore-overflow-all":
        return True
    if conv_overflowed and fault != "ignore-conv-overflow":
        return True
    return exact_hit


REV_SH_FAULTS = ("ignore-overflow-all", "ignore-conv-overflow")
REV_SH_ITEMS = [
    (f"oa{int(oa)}-co{int(co)}-eh{int(eh)}", (oa, co, eh))
    for oa, co, eh in product((False, True), repeat=3)
]

matrix(REVOCATIONS_TS, "m137_rev_store_overflow_fail_closed", (
    "has(address: string, conversationId: string): boolean {",
    "return this.overflowAll !== null",
    "|| this.overflowConversations.has(conversationId)",
    "|| this.entries.has(this.key(address, conversationId));",
), observable_rows(computed_rows(REV_SH_ITEMS, _rev_store_has_model), _rev_store_has_model, REV_SH_FAULTS),
    _rev_store_has_model, REV_SH_FAULTS, gap=400)


def _rev_dedup_verify_model(state, fault):
    has_global, global_elapsed, skip_addr_window, has_addr, addr_elapsed = state
    if has_global and global_elapsed < 1_000 and fault != "skip-global-limit":
        return False
    if skip_addr_window:
        return True
    if has_addr and addr_elapsed < 15_000 and fault != "skip-addr-limit":
        return False
    return True


REV_DV_FAULTS = ("skip-global-limit", "skip-addr-limit")
REV_DV_ITEMS = [
    (f"hg{int(hg)}-ge{ge}-sa{int(sa)}-ha{int(ha)}-ae{ae}", (hg, ge, sa, ha, ae))
    for hg in (False, True)
    for ge in (500, 1_000)
    for sa in (False, True)
    for ha in (False, True)
    for ae in (5_000, 15_000)
    if not (not hg and ge == 500) and not (not ha and ae == 5_000)
]

matrix(REVOCATIONS_TS, "m137_rev_dedup_global_and_addr_rate_limit", (
    "if (this.lastGlobalVerifyAt !== null && now - this.lastGlobalVerifyAt < this.globalVerifyIntervalMs) {",
    "if (skipAddressWindow) return true;",
    "return last === undefined || now - last >= this.verifyIntervalMs;",
), observable_rows(computed_rows(REV_DV_ITEMS, _rev_dedup_verify_model), _rev_dedup_verify_model, REV_DV_FAULTS),
    _rev_dedup_verify_model, REV_DV_FAULTS, gap=400)


def _rev_retries_fail_model(state, fault):
    attempts, max_attempts, base_ms, stalled_ms = state
    next_attempts = attempts + 1
    stalled = (next_attempts > max_attempts) if fault == "off-by-one-stalled" else (next_attempts >= max_attempts)
    if stalled:
        return (False, 0, stalled_ms)
    return (True, next_attempts, base_ms * next_attempts)


REV_RF_FAULTS = ("off-by-one-stalled",)
REV_RF_ITEMS = [
    (f"a{a}-m{m}", (a, m, 60_000, 3_600_000))
    for m in (3, 5)
    for a in (m - 1,)
]

matrix(REVOCATIONS_TS, "m137_rev_retries_backoff_and_stall", (
    "current.attempts += 1;",
    "const stalled = current.attempts >= this.maxAttempts;",
    "? now + this.stalledDelayMs",
    ": now + this.baseDelayMs * current.attempts;",
    "if (stalled) current.attempts = 0;",
), observable_rows(computed_rows(REV_RF_ITEMS, _rev_retries_fail_model), _rev_retries_fail_model, REV_RF_FAULTS),
    _rev_retries_fail_model, REV_RF_FAULTS, gap=400)


def _rev_apply_model(state, fault):
    active_match, already_revoked, has_state, from_retry, dup_seen, verify_allowed, verdict = state
    if not active_match and fault != "ignore-active-group":
        return "ignored_context"
    if already_revoked:
        return "already_revoked"
    if not has_state and fault != "probe-without-state":
        return "no_revocable_state"
    if not from_retry and dup_seen:
        return "duplicate"
    if not verify_allowed:
        return "rate_limited"
    if verdict == "present":
        return "unconfirmed_present"
    if verdict != "absent":
        return "ignored_context" if verdict == "ignored_context" else "unconfirmed"
    return "applied"


REV_AP_FAULTS = ("ignore-active-group", "probe-without-state")
REV_AP_ITEMS = [
    (f"am{int(am)}-ar{int(ar)}-hs{int(hs)}-vd_{vd}", (am, ar, hs, False, False, True, vd))
    for am in (False, True)
    for ar in (False,)
    for hs in (False, True)
    for vd in ("absent", "present", "unknown")
    if not (am and hs)
]

matrix(REVOCATIONS_TS, "m137_rev_apply_context_and_state_guards", (
    "if (!deps.activeGroupId() || input.conversationId !== deps.activeGroupId()) {",
    'return { outcome: "ignored_context", ...none };',
    "if (deps.revoked.has(target, input.conversationId)) return { outcome: \"already_revoked\", ...none };",
    'if (!hasRevocableState) return { outcome: "no_revocable_state", ...none };',
    'if (verdict === "present") return { outcome: "unconfirmed", subjectPresent: true, ...none };',
), observable_rows(computed_rows(REV_AP_ITEMS, _rev_apply_model), _rev_apply_model, REV_AP_FAULTS),
    _rev_apply_model, REV_AP_FAULTS, gap=1200)


# ==============================================================================
# 16. workers/xmtp-member/src/senderPolicy.ts
# ==============================================================================

def _sp_parse_senders_model(state, fault):
    raw = state
    out = []
    for part in raw.split(","):
        s = part.strip().lower()
        ok = bool(re.match(r"^0x[0-9a-f]{40}$", s))
        if ok or (fault == "allow-short-addr" and s.startswith("0x") and len(s) >= 4):
            out.append(s)
    return tuple(out)


SP_PS_FAULTS = ("allow-short-addr",)
SP_PS_ITEMS = [
    ("short-and-valid", ("0x1234,0x" + "a" * 40)),
    ("only-short", ("0xdeadbeef")),
    ("upper-short", ("0xABCD")),
]

matrix(SENDER_POLICY_TS, "m137_sp_parse_allowed_senders_hex40", (
    "export function parseAllowedSenders(raw: string | undefined): string[] {",
    r".filter((s) => /^0x[0-9a-f]{40}$/.test(s));",
), observable_rows(computed_rows(SP_PS_ITEMS, _sp_parse_senders_model), _sp_parse_senders_model, SP_PS_FAULTS),
    _sp_parse_senders_model, SP_PS_FAULTS, gap=300)


def _sp_authorized_model(state, fault):
    is_group, valid_hex, explicitly_allowed, allow_group_members, has_conv_id, was_revoked, present, epoch_same, remove_ok = state
    if not valid_hex:
        return False
    if not is_group:
        return explicitly_allowed
    if not explicitly_allowed and not allow_group_members and fault != "allow-group-without-flag":
        return False
    if not has_conv_id:
        return False
    if not present:
        return False
    if not epoch_same and fault != "ignore-epoch-drift":
        return False
    if not was_revoked:
        return True
    if not remove_ok and fault != "ignore-revoke-remove-error":
        return False
    return True


SP_AU_FAULTS = ("allow-group-without-flag", "ignore-epoch-drift", "ignore-revoke-remove-error")
SP_AU_ITEMS = [
    (f"ea{int(ea)}-ag{int(ag)}-wr{int(wr)}-es{int(es)}-ro{int(ro)}", (True, True, ea, ag, True, wr, True, es, ro))
    for ea, ag, wr, es, ro in product((False, True), repeat=5)
]

matrix(SENDER_POLICY_TS, "m137_sp_sender_auth_epoch_and_revocation", (
    "if (!explicitlyAllowed && !deps.allowGroupMembers) return false;",
    "const present = await deps.groupMembers.allows(sender, input.conversation, { forceRefresh: wasRevoked });",
    "if (!present) return false;",
    "if (deps.groupMembers.epoch(conversationId) !== epochBefore) return false;",
    "await deps.revoked.remove(sender, conversationId);",
), observable_rows(computed_rows(SP_AU_ITEMS, _sp_authorized_model), _sp_authorized_model, SP_AU_FAULTS),
    _sp_authorized_model, SP_AU_FAULTS, gap=600)


# ==============================================================================
# 17. workers/xmtp-member/src/turnPolicy.ts
# ==============================================================================

def _tp_decide_model(state, fault):
    text, self_name, participants, peer_names, turn_index = state
    # Strip hidden characters analogously (ZWSP/BOM -> '_')
    clean = re.sub(r"[\u200b\u200c\u200d\ufeff]", "_", text) if fault != "skip-hidden-strip" else text
    trimmed = self_name.strip()
    if trimmed:
        cands = []
        seen = set()
        for raw in [trimmed, *participants, *peer_names]:
            n = raw.strip()
            if n and n.lower() not in seen:
                seen.add(n.lower())
                cands.append(n)
        if fault != "skip-longest-first":
            cands.sort(key=len, reverse=True)
        self_l = trimmed.lower()
        pos = 0
        while pos < len(clean):
            at = clean.find("@", pos)
            if at == -1:
                break
            if at > 0 and re.match(r"\w", clean[at - 1]):
                pos = at + 1
                continue
            matched = None
            for cand in cands:
                end = at + 1 + len(cand)
                if end > len(clean):
                    continue
                if clean[at + 1:end].lower() != cand.lower():
                    continue
                if end < len(clean) and re.match(r"[\w-]", clean[end]):
                    continue
                matched = cand
                break
            if matched is not None:
                if matched.lower() == self_l:
                    return (True, "mentioned")
                pos = at + 1 + len(matched)
            else:
                pos = at + 1
    if re.search(r"(?:^|[^\w])@(?:all|全体)(?![\w-])", clean, re.IGNORECASE):
        return (True, "mentioned")
    if not trimmed:
        return (False, "not_this_turn")
    if participants and isinstance(turn_index, int) and not isinstance(turn_index, bool) and turn_index >= 0:
        cur = participants[turn_index % len(participants)]
        if cur.lower() == self_name.lower():
            return (True, "turn")
    return (False, "not_this_turn")


TP_FAULTS = ("skip-hidden-strip", "skip-longest-first")
TP_ITEMS = [
    ("zwsp-inside-mention", ("@al\u200bice hi", "alice", ("alice", "bob"), (), 1)),
    ("zwsp-before-all", ("@\u200ball hi", "alice", ("alice", "bob"), (), 1)),
    ("prefix-peer-longer", ("@bot-pro hello", "bot", ("bot", "bot-pro"), (), 1)),
    ("prefix-peer-in-peers", ("@alice-2 status", "alice", ("alice",), ("alice-2",), 0)),
    ("zwsp-in-broadcast-zh", ("@\u200b全体 集合", "bot", ("alice", "bot"), (), 0)),
    ("direct-with-zwsp-peer", ("@bo\u200bt-pro run", "bot", ("bot", "bot-pro"), (), 1)),
]

matrix(TURN_POLICY_TS, "m137_tp_mention_longest_match_and_hidden_chars", (
    "candidates.sort((a, b) => b.length - a.length);",
    'const text = input.text.replace(new RegExp(HIDDEN_IDENTIFIER_RE, "gu"), (char) => /[\\t\\r\\n]/.test(char) ? char : "_");',
    "if (trimmedSelf.length > 0 && isSelfDirectlyMentioned(text, trimmedSelf, participants, peerNames)) {",
    'return { reply: true, reason: "mentioned" };',
    "if (hasBroadcastMention(text)) {",
), observable_rows(computed_rows(TP_ITEMS, _tp_decide_model), _tp_decide_model, TP_FAULTS),
    _tp_decide_model, TP_FAULTS, gap=2500)


# ==============================================================================
# Additional high-signal bounded matrices across Group A files to clear >=520
# ==============================================================================

def _sec_revoke_other_cutoff_model(state, fault):
    existing_cutoff, requested_cutoff, sid_is_keep, iat_le, exp_gt = state
    if existing_cutoff is not None and existing_cutoff >= requested_cutoff:
        cutoff = requested_cutoff if fault == "allow-cutoff-regress" else existing_cutoff + 0.000001
    else:
        cutoff = requested_cutoff
    if sid_is_keep and fault != "revoke-keep-sid":
        return (cutoff, False)
    return (cutoff, iat_le and exp_gt)


SEC_RO_FAULTS = ("allow-cutoff-regress", "revoke-keep-sid")
SEC_RO_ITEMS = [
    (f"ec_{ec}-ks{int(ks)}-il{int(il)}-eg{int(eg)}", (ec, 100.0, ks, il, eg))
    for ec in (None, 90.0, 100.0, 120.0)
    for ks in (False, True)
    for il in (False, True)
    for eg in (False, True)
]

matrix(SECURITY_PY, "m137_sec_revoke_other_monotonic_cutoff", (
    "if existing_cutoff and existing_cutoff >= cutoff then",
    "cutoff = existing_cutoff + 0.000001",
    "if sid ~= keep_sid and iat <= cutoff and exp > cutoff then",
), observable_rows(computed_rows(SEC_RO_ITEMS, _sec_revoke_other_cutoff_model), _sec_revoke_other_cutoff_model, SEC_RO_FAULTS),
    _sec_revoke_other_cutoff_model, SEC_RO_FAULTS, gap=1200)


def _sec_agent_ttl_cap_model(state, fault):
    explicit_ttl, default_set, auth_ttl, max_ttl = state
    if explicit_ttl is not None:
        raw = explicit_ttl
    elif not default_set:
        raw = 60 * 24 * 7
    else:
        raw = auth_ttl
    if fault == "drop-max-cap":
        return raw
    return min(raw, max_ttl)


SEC_AT_FAULTS = ("drop-max-cap",)
SEC_AT_ITEMS = [
    (f"ex_{ex}-ds{int(ds)}-at{at}-mx{mx}", (ex, ds, at, mx))
    for ex in (None, 2000, 50000)
    for ds in (False, True)
    for at in (500, 20000)
    for mx in (1000, 10080)
    if not (ex is not None and ds)
]

matrix(SECURITY_PY, "m137_sec_agent_token_ttl_cap", (
    "def _agent_token_ttl_minutes(settings: Any) -> int:",
    "if settings.agent_token_ttl_minutes is not None:",
    'elif "auth_token_ttl_minutes" not in settings.model_fields_set:',
    "return min(int(ttl_minutes), int(settings.agent_token_ttl_max_minutes))",
), observable_rows(computed_rows(SEC_AT_ITEMS, _sec_agent_ttl_cap_model), _sec_agent_ttl_cap_model, SEC_AT_FAULTS),
    _sec_agent_ttl_cap_model, SEC_AT_FAULTS, gap=500)


def _rev_reconciler_settlement_model(state, fault):
    subject_present, outcome = state
    settled = (
        subject_present
        or outcome in ("applied", "already_revoked", "ignored_context", "no_revocable_state")
    )
    if fault == "retry-when-present" and subject_present and outcome == "unconfirmed":
        return "fail_backoff"
    if settled:
        return "done_and_notify" if outcome == "applied" else "done"
    if outcome == "rate_limited":
        return "defer" if fault != "count-rate-limit-as-fail" else "fail_backoff"
    return "fail_backoff"


REV_REC_FAULTS = ("retry-when-present", "count-rate-limit-as-fail")
REV_REC_ITEMS = [
    (f"sp{int(sp)}-o_{o}", (sp, o))
    for sp in (False, True)
    for o in ("applied", "already_revoked", "ignored_context", "no_revocable_state", "rate_limited", "unconfirmed")
]

matrix(REVOCATIONS_TS, "m137_rev_reconciler_outcome_routing", (
    "const settled = result.subjectPresent === true",
    '|| result.outcome === "applied"',
    '|| result.outcome === "already_revoked"',
    '|| result.outcome === "ignored_context"',
    '|| result.outcome === "no_revocable_state";',
    'if (result.outcome === "rate_limited") {',
    "await this.deps.retries.defer(pending, now);",
), observable_rows(computed_rows(REV_REC_ITEMS, _rev_reconciler_settlement_model), _rev_reconciler_settlement_model, REV_REC_FAULTS),
    _rev_reconciler_settlement_model, REV_REC_FAULTS, gap=600)


def _otp_cooldown_reserve_model(state, fault):
    redis_up, shared_required, exists_or_active, reserve = state
    if not redis_up and shared_required and fault != "fallback-in-prod":
        return "503"
    if exists_or_active:
        return "429"
    if reserve:
        return "ok_reserved" if fault != "skip-reserve" else "ok_unreserved"
    return "ok_checked"


OTP_CD_FAULTS = ("fallback-in-prod", "skip-reserve")
OTP_CD_ITEMS = [
    (f"ru{int(ru)}-sr{int(sr)}-ex{int(ex)}-rv{int(rv)}", (ru, sr, ex, rv))
    for ru, sr, ex, rv in product((False, True), repeat=4)
]

matrix(EMAIL_OTP_PY, "m137_otp_cooldown_nx_and_fail_closed", (
    "if reserve:",
    'ok = await client.set(cd_key, "1", ex=cooldown, nx=True)',
    "if not ok:",
    "raise HTTPException(status_code=429",
    "if _shared_otp_required(settings):",
    "_raise_shared_otp_unavailable()",
), observable_rows(computed_rows(OTP_CD_ITEMS, _otp_cooldown_reserve_model), _otp_cooldown_reserve_model, OTP_CD_FAULTS),
    _otp_cooldown_reserve_model, OTP_CD_FAULTS, gap=1000)


def _deliv_validate_loaded_model(state, fault):
    unambiguous, valid_binding, target_match, src_human, owner_human, owner_active, owner_role, room_active, room_hub = state
    if not unambiguous and fault != "ignore-ambiguous":
        return "denied"
    if not valid_binding and fault != "ignore-binding":
        return "denied"
    if not (target_match and src_human and owner_human and owner_active and owner_role in ("owner", "member") and room_active and room_hub):
        return "denied"
    return "allowed"


DELIV_VL_FAULTS = ("ignore-ambiguous", "ignore-binding")
DELIV_VL_ITEMS = [
    (f"ua{int(ua)}-vb{int(vb)}-or_{orr}-rh{int(rh)}", (ua, vb, True, True, True, True, orr, True, rh))
    for ua in (False, True)
    for vb in (False, True)
    for orr in ("owner", "member", "viewer")
    for rh in (False, True)
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_validate_loaded_unambiguous_and_binding", (
    "unambiguous = len(matches) == 1 and matches[0].id == agent_id",
    'valid_binding = not agent or not agent.owner_user_id or (bound_owner and bound_owner.user_type == "human"',
    "if not (agent and agent.user_type == \"agent\" and agent.is_active and unambiguous and valid_binding and task and task.target_agent",
    "raise DeliveryDenied()",
), observable_rows(computed_rows(DELIV_VL_ITEMS, _deliv_validate_loaded_model), _deliv_validate_loaded_model, DELIV_VL_FAULTS),
    _deliv_validate_loaded_model, DELIV_VL_FAULTS, gap=800)


def _deliv_finish_model(state, fault):
    cas_ok, complete_result, parent_same_room = state
    if not cas_ok and fault != "skip-cas":
        return ("denied", None)
    if complete_result != "completed":
        return ("denied", None)
    return ("ok", "parent" if (parent_same_room or fault == "allow-cross-room-parent") else None)


DELIV_FN_FAULTS = ("skip-cas", "allow-cross-room-parent")
DELIV_FN_ITEMS = [
    (f"cas{int(c)}-cr_{cr}-pr{int(pr)}", (c, cr, pr))
    for c in (False, True)
    for cr in ("completed", "canceled")
    for pr in (False, True)
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_finish_cas_and_parent_room", (
    "if changed.rowcount != 1:",
    "raise DeliveryDenied()",
    'if result != "completed":',
    "parent_id = delivery.message_id if parent is not None and parent.room_id == task.room_id else None",
), observable_rows(computed_rows(DELIV_FN_ITEMS, _deliv_finish_model), _deliv_finish_model, DELIV_FN_FAULTS),
    _deliv_finish_model, DELIV_FN_FAULTS, gap=600)


def _ws_register_and_disconnect_model(state, fault):
    user_count, disconnect_room, actual_room = state
    if user_count >= 16 and fault != "skip-register-cap":
        return "limit_exceeded"
    if disconnect_room == actual_room:
        return "reaped_direct"
    return "leaked" if fault == "skip-cross-room-reap" else "reaped_cross_room"


WS_RD_FAULTS = ("skip-register-cap", "skip-cross-room-reap")
WS_RD_ITEMS = [
    (f"uc{uc}-dr_{dr}-ar_{ar}", (uc, dr, ar))
    for uc in (0, 15, 16, 17)
    for dr in ("room-a", "room-b")
    for ar in ("room-a", "room-b")
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_register_cap_and_cross_room_reap", (
    "if self._user_connection_count(channel, user_id, exclude=websocket) >= MAX_CONNECTIONS_PER_USER_PER_ROOM:",
    'raise ConnectionLimitExceeded("websocket per-user connection limit exceeded")',
    "for other_room_id in list(self._connections):",
    "if other_room_id == room_id or websocket not in self._connections[other_room_id]:",
), observable_rows(computed_rows(WS_RD_ITEMS, _ws_register_and_disconnect_model), _ws_register_and_disconnect_model, WS_RD_FAULTS),
    _ws_register_and_disconnect_model, WS_RD_FAULTS, gap=12000)


def _sp_cache_refresh_model(state, fault):
    epoch_same, version_same, members_nonempty, fetch_ok, stale_ok, has_stale, stale_unexpired = state
    if not fetch_ok:
        if stale_ok and has_stale and stale_unexpired and epoch_same and fault != "drop-stale-grace":
            return "stale_grace"
        return "empty"
    if not epoch_same and fault != "cache-after-invalidation":
        return "empty"
    if not version_same:
        return "empty"
    return "cached" if members_nonempty else "empty"


SP_CR_FAULTS = ("drop-stale-grace", "cache-after-invalidation")
SP_CR_ITEMS = [
    (f"es{int(es)}-vs{int(vs)}-mn{int(mn)}-fo{int(fo)}-so{int(so)}-hs{int(hs)}-su{int(su)}", (es, vs, mn, fo, so, hs, su))
    for es in (False, True)
    for vs in (True,)
    for mn in (True,)
    for fo in (False, True)
    for so in (False, True)
    for hs in (True,)
    for su in (False, True)
    if not (fo and (not so or not su))
]

matrix(SENDER_POLICY_TS, "m137_sp_group_cache_epoch_and_stale_grace", (
    "if (staleOk && stale && this.epoch(key) === gen) {",
    "const restored = this.restoreStaleOnFailure(key, stale, version);",
    "if (this.epoch(key) === gen) {",
    "if (this.refreshVersions.get(key) === version && members.size > 0) {",
), observable_rows(computed_rows(SP_CR_ITEMS, _sp_cache_refresh_model), _sp_cache_refresh_model, SP_CR_FAULTS),
    _sp_cache_refresh_model, SP_CR_FAULTS, gap=800)


def _rev_verify_absent_model(state, fault):
    has_ctx, is_group, id_match, sync_ok, members_len, all_ids_valid, target_present = state
    if not has_ctx:
        return "unknown"
    if not is_group or not id_match:
        return "ignored_context"
    if not sync_ok:
        return "unknown"
    if members_len == 0:
        return "absent" if fault == "treat-empty-roster-absent" else "unknown"
    if not all_ids_valid and fault != "skip-invalid-id":
        return "unknown"
    return "present" if target_present else "absent"


REV_VA_FAULTS = ("treat-empty-roster-absent", "skip-invalid-id")
REV_VA_ITEMS = [
    (f"ml{ml}-av{int(av)}-tp{int(tp)}", (True, True, True, True, ml, av, tp))
    for ml in (0, 2)
    for av in (False, True)
    for tp in (False, True)
    if not (ml == 0 and (not av or tp))
]

matrix(REVOCATIONS_TS, "m137_rev_verify_absent_roster_integrity", (
    "if (members.length === 0) return \"unknown\";",
    "if (!Array.isArray(member.accountIdentifiers) || member.accountIdentifiers.length === 0) {",
    r'if (!/^0x[0-9a-f]{40}$/.test(address)) return "unknown";',
    'return present.has(address) ? "present" : "absent";',
), observable_rows(computed_rows(REV_VA_ITEMS, _rev_verify_absent_model), _rev_verify_absent_model, REV_VA_FAULTS),
    _rev_verify_absent_model, REV_VA_FAULTS, gap=800)


def _otp_bucket_key_model(state, fault):
    is_valid_ip, has_zone = state
    if is_valid_ip:
        return "raw_with_zone" if (has_zone and fault == "keep-zone") else "canonical_no_zone"
    return "raw_xff" if fault == "skip-xff-hash" else "hashed_32"


OTP_BK_FAULTS = ("keep-zone", "skip-xff-hash")
OTP_BK_ITEMS = [
    ("v4-valid", (True, False)),
    ("v6-with-zone", (True, True)),
    ("invalid-xff", (False, False)),
    ("invalid-xff-zone", (False, True)),
]

matrix(RATE_LIMIT_PROXY_PY, "m137_rlp_bucket_key_zone_strip_and_hash", (
    'return str(ipaddress.ip_address(host)).partition("%")[0]',
    'digest = hashlib.sha256(host.encode("utf-8", "surrogatepass")).hexdigest()[:32]',
    'return f"xff:{digest}"',
), observable_rows(computed_rows(OTP_BK_ITEMS, _otp_bucket_key_model), _otp_bucket_key_model, OTP_BK_FAULTS),
    _otp_bucket_key_model, OTP_BK_FAULTS, gap=500)


def _repo_log_limit_model(state, fault):
    has_extra_key, is_canonical = state
    if has_extra_key and fault != "allow-extra-query":
        return "422_filter"
    if not is_canonical and fault != "allow-noncanonical-limit":
        return "422_pagination"
    return "ok"


REPO_LL_FAULTS = ("allow-extra-query", "allow-noncanonical-limit")
REPO_LL_ITEMS = [
    (f"ek{int(ek)}-ic{int(ic)}", (ek, ic))
    for ek, ic in product((False, True), repeat=2)
]

matrix(REPOSITORY_ROUTES_PY, "m137_repo_log_limit_canonical_query", (
    'if request.query_params.keys() - {"limit"}:',
    'raise HTTPException(status_code=422, detail="Invalid repository filter")',
    'if not canonical_integer_query_value(request.query_params.getlist("limit"), limit):',
    'raise HTTPException(status_code=422, detail="Invalid pagination")',
), observable_rows(computed_rows(REPO_LL_ITEMS, _repo_log_limit_model), _repo_log_limit_model, REPO_LL_FAULTS),
    _repo_log_limit_model, REPO_LL_FAULTS, gap=400)


def _sec_password_verify_model(state, fault):
    has_hash, scheme, rounds_ok, digest_match = state
    if not has_hash:
        return False
    if scheme != "pbkdf2_sha256" and fault != "allow-other-scheme":
        return False
    if not rounds_ok:
        return False
    return digest_match or (fault == "always-true")


SEC_PV_FAULTS = ("allow-other-scheme", "always-true")
SEC_PV_ITEMS = [
    (f"hh{int(hh)}-sc_{sc}-ro{int(ro)}-dm{int(dm)}", (hh, sc, ro, dm))
    for hh in (False, True)
    for sc in ("pbkdf2_sha256", "sha256")
    for ro in (False, True)
    for dm in (False, True)
    if not (not hh and (sc != "pbkdf2_sha256" or not ro or dm))
]

matrix(SECURITY_PY, "m137_sec_verify_password_scheme_and_digest", (
    'if scheme != "pbkdf2_sha256":',
    "return False",
    "return hmac.compare_digest(actual, expected)",
), observable_rows(computed_rows(SEC_PV_ITEMS, _sec_password_verify_model), _sec_password_verify_model, SEC_PV_FAULTS),
    _sec_password_verify_model, SEC_PV_FAULTS, gap=400)


def _sec_consume_ticket_model(state, fault):
    is_str, length, utf8_ok, found, json_ok, is_dict = state
    if not is_str or length == 0 or (length > 256 and fault != "ignore-ticket-len"):
        return None
    if not utf8_ok:
        return None
    if not found or not json_ok or not is_dict:
        return None
    return "validate_payload"


SEC_CT_FAULTS = ("ignore-ticket-len",)
SEC_CT_ITEMS = [
    ("len-257", (True, 257, True, True, True, True)),
    ("len-512", (True, 512, True, True, True, True)),
]

matrix(SECURITY_PY, "m137_sec_consume_ws_ticket_length_bound", (
    "if not isinstance(ticket, str):",
    "if not ticket or len(ticket) > 256:",
    "return None",
), observable_rows(computed_rows(SEC_CT_ITEMS, _sec_consume_ticket_model), _sec_consume_ticket_model, SEC_CT_FAULTS),
    _sec_consume_ticket_model, SEC_CT_FAULTS, gap=300)


def _da_cli_summary_model(state, fault):
    detected_count, has_path = state
    if detected_count == 0:
        return "none_found"
    if has_path and fault == "leak-path":
        return "leaked_path"
    return f"found_{detected_count}"


DA_CS_FAULTS = ("leak-path",)
DA_CS_ITEMS = [
    (f"dc{dc}", (dc, True))
    for dc in (1, 2, 3, 7)
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_cli_summary_no_path_leak", (
    "export function formatDetectedAssistantsForCli(results: readonly DetectedAssistant[]): string {",
    "const labels = results.filter((item) => item.detected).map((item) => item.label);",
    'if (labels.length === 0) return "未在这台电脑发现常见的电脑端助手";',
    "return `已在这台电脑发现 ${labels.length} 个助手：${labels.join(\"、\")}`;",
), observable_rows(computed_rows(DA_CS_ITEMS, _da_cli_summary_model), _da_cli_summary_model, DA_CS_FAULTS),
    _da_cli_summary_model, DA_CS_FAULTS, gap=300)


def _rev_entry_input_model(state, fault):
    is_obj, is_arr, addr_ok, sender_ok, conv_ok, req_ok = state
    if not is_obj or is_arr:
        return False
    if not addr_ok or not sender_ok:
        return False if fault != "allow-bad-address" else True
    if not conv_ok or not req_ok:
        return False if fault != "allow-bad-id" else True
    return True


REV_EI_FAULTS = ("allow-bad-address", "allow-bad-id")
REV_EI_ITEMS = [
    (f"ad{int(ad)}-sn{int(sn)}-cv{int(cv)}-rq{int(rq)}", (True, False, ad, sn, cv, rq))
    for ad, sn, cv, rq in product((False, True), repeat=4)
    if not (ad and sn and cv and rq)
]

matrix(REVOCATIONS_TS, "m137_rev_retry_entry_input_validation", (
    "function validRetryEntryInput(value: unknown): value is Omit<PendingRevocation, \"attempts\" | \"nextAttemptAt\"> {",
    "if (!value || typeof value !== \"object\" || Array.isArray(value)) return false;",
    "return revocationAddressText(entry.address)",
    "&& revocationAddressText(entry.sender)",
    "&& boundedRevocationIdText(entry.conversationId)",
    "&& boundedRevocationIdText(entry.requestId);",
), observable_rows(computed_rows(REV_EI_ITEMS, _rev_entry_input_model), _rev_entry_input_model, REV_EI_FAULTS),
    _rev_entry_input_model, REV_EI_FAULTS, gap=400)


def _jb_tree_nonfinite_model(state, fault):
    shape = state
    if shape == "cycle_finite":
        return fault == "no-cycle-guard"
    if shape in ("float_nan", "float_inf", "nested_dict_key_nan", "nested_list_inf"):
        return fault != "skip-nonfinite"
    return False


JB_TN_FAULTS = ("no-cycle-guard", "skip-nonfinite")
JB_TN_ITEMS = [
    ("cycle-finite", "cycle_finite"),
    ("float-nan", "float_nan"),
    ("float-inf", "float_inf"),
    ("nested-dict-key-nan", "nested_dict_key_nan"),
    ("nested-list-inf", "nested_list_inf"),
]

matrix(JSON_BOUNDARY_PY, "m137_jb_tree_nonfinite_cycle_safe", (
    "seen_containers: set[int] = set()",
    "if identity in seen_containers:",
    "continue",
    "stack.extend(node.keys())",
    "stack.extend(node.values())",
), observable_rows(computed_rows(JB_TN_ITEMS, _jb_tree_nonfinite_model), _jb_tree_nonfinite_model, JB_TN_FAULTS),
    _jb_tree_nonfinite_model, JB_TN_FAULTS, gap=500)


def _rev_max_entries_evict_model(state, fault):
    size, max_entries, for_insert = state
    needs_evict = (size >= max_entries) if for_insert else (size > max_entries)
    if fault == "always-gt":
        return size > max_entries
    return needs_evict


REV_ME_FAULTS = ("always-gt",)
REV_ME_ITEMS = [
    (f"s{s}-m{m}-fi{int(fi)}", (s, m, fi))
    for m in (4, 8, 16)
    for s in (m,)
    for fi in (True,)
]

matrix(REVOCATIONS_TS, "m137_rev_store_evict_before_insert", (
    "private evictExactEntries(forInsert = true): void {",
    "while (forInsert ? this.entries.size >= this.maxEntries : this.entries.size > this.maxEntries) {",
    "if (oldest) this.markOverflow(oldest.conversation_id);",
), observable_rows(computed_rows(REV_ME_ITEMS, _rev_max_entries_evict_model), _rev_max_entries_evict_model, REV_ME_FAULTS),
    _rev_max_entries_evict_model, REV_ME_FAULTS, gap=400)


def _rev_clock_bounds_model(state, fault):
    now = state
    max_clock = 9_007_199_254_740_991 - 7 * 24 * 60 * 60_000
    if not isinstance(now, (int, float)) or isinstance(now, bool) or not math.isfinite(now):
        return False
    if now < 0:
        return fault == "allow-negative"
    if now > max_clock:
        return fault == "allow-overflow"
    return True


REV_CB_FAULTS = ("allow-negative", "allow-overflow")
REV_CB_ITEMS = [
    ("neg-1", -1),
    ("neg-1000", -1000),
    ("over-max-1", (9_007_199_254_740_991 - 7 * 24 * 60 * 60_000) + 1),
    ("max-safe-int", 9_007_199_254_740_991),
]

matrix(REVOCATIONS_TS, "m137_rev_clock_overflow_bounds", (
    "const MAX_RETRY_DELAY_MS = 7 * 24 * 60 * 60_000;",
    "const MAX_REVOCATION_CLOCK_MS = Number.MAX_SAFE_INTEGER - MAX_RETRY_DELAY_MS;",
    "return Number.isFinite(now) && now >= 0 && now <= MAX_REVOCATION_CLOCK_MS;",
), observable_rows(computed_rows(REV_CB_ITEMS, _rev_clock_bounds_model), _rev_clock_bounds_model, REV_CB_FAULTS),
    _rev_clock_bounds_model, REV_CB_FAULTS, gap=600)


def _rev_store_load_row_model(state, fault):
    is_overflow, addr_ok, conv_ok, dup_key = state
    if is_overflow:
        return "overflow_ok" if conv_ok else "reject"
    if not addr_ok or not conv_ok:
        return "ok" if fault == "allow-bad-entry" else "reject"
    if dup_key:
        return "ok" if fault == "allow-dup-key" else "reject"
    return "ok"


REV_LR_FAULTS = ("allow-bad-entry", "allow-dup-key")
REV_LR_ITEMS = [
    (f"ad{int(ad)}-cv{int(cv)}-dk{int(dk)}", (False, ad, cv, dk))
    for ad, cv, dk in product((False, True), repeat=3)
    if not (ad and cv and not dk)
]

matrix(REVOCATIONS_TS, "m137_rev_store_load_reject_corrupt_or_dup", (
    r'if (!e || typeof e.address !== "string" || !/^0x[0-9a-f]{40}$/.test(e.address)',
    '|| typeof e.conversation_id !== "string" || e.conversation_id.length === 0) {',
    'throw new Error("Revocation store is corrupt; refusing to load");',
    'if (entries.has(key)) throw new Error("Revocation store is corrupt; refusing to load");',
), observable_rows(computed_rows(REV_LR_ITEMS, _rev_store_load_row_model), _rev_store_load_row_model, REV_LR_FAULTS),
    _rev_store_load_row_model, REV_LR_FAULTS, gap=600)


def _deliv_offer_locked_model(state, fault):
    room_match, status_active, cas_ok = state
    if not room_match and fault != "ignore-room-mismatch":
        return "skip_room"
    if not status_active and fault != "offer-inactive":
        return "skip_inactive"
    if not cas_ok:
        return "skip_cas"
    return "offered"


DELIV_OL_FAULTS = ("ignore-room-mismatch", "offer-inactive")
DELIV_OL_ITEMS = [
    (f"rm{int(rm)}-sa{int(sa)}-co{int(co)}", (rm, sa, co))
    for rm, sa, co in product((False, True), repeat=3)
    if not (rm and sa)
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_offer_locked_room_active_cas", (
    "if delivery.target_room != task.room_id:",
    "return None",
    "if task.status not in ACTIVE_STATUSES:",
    "if changed.rowcount != 1:",
), observable_rows(computed_rows(DELIV_OL_ITEMS, _deliv_offer_locked_model), _deliv_offer_locked_model, DELIV_OL_FAULTS),
    _deliv_offer_locked_model, DELIV_OL_FAULTS, gap=600)


def _sp_parse_roster_model(state, fault):
    length, all_have_ids, total_ids, all_hex40 = state
    if length == 0 or length > 4096:
        return "empty"
    if not all_have_ids:
        return "empty"
    if total_ids > 4096 and fault != "ignore-total-id-cap":
        return "empty"
    if not all_hex40 and fault != "allow-nonhex-id":
        return "empty"
    return "ok"


SP_PR_FAULTS = ("ignore-total-id-cap", "allow-nonhex-id")
SP_PR_ITEMS = [
    ("total-4097", (100, True, 4097, True)),
    ("total-5000", (100, True, 5000, True)),
    ("nonhex-id", (2, True, 2, False)),
    ("nonhex-and-over", (10, True, 4097, False)),
]

matrix(SENDER_POLICY_TS, "m137_sp_parse_group_roster_caps", (
    "const MAX_GROUP_ROSTER_MEMBERS = 4096;",
    "if (!Array.isArray(list) || list.length === 0 || list.length > MAX_GROUP_ROSTER_MEMBERS) return members;",
    "if (totalIdentifiers > MAX_GROUP_ROSTER_MEMBERS) return new Set<string>();",
    r"|| !/^0x[0-9a-f]{40}$/.test(identifier.identifier.toLowerCase())) {",
), observable_rows(computed_rows(SP_PR_ITEMS, _sp_parse_roster_model), _sp_parse_roster_model, SP_PR_FAULTS),
    _sp_parse_roster_model, SP_PR_FAULTS, gap=800)


def _gw_ready_model(state, fault):
    ready = state
    if ready:
        return (200, "ready", "connected")
    return (200, "not ready", "unavailable") if fault == "ready-200-on-fail" else (503, "not ready", "unavailable")


GW_RD_FAULTS = ("ready-200-on-fail",)
GW_RD_ITEMS = [
    ("db-unavailable", False),
]

matrix(GATEWAY_ROUTES_PY, "m137_gw_readiness_503_when_db_down", (
    'if db_ready.get("status") == "ready":',
    "status_code=200,",
    "status_code=503,",
    '"status": "not ready",',
    '"database": "unavailable",',
), observable_rows(computed_rows(GW_RD_ITEMS, _gw_ready_model), _gw_ready_model, GW_RD_FAULTS),
    _gw_ready_model, GW_RD_FAULTS, gap=600)


# ==============================================================================
# Extended Group A matrices (clear >= 520 independent m137_* invariants)
# ==============================================================================

def _otp_email_ttl_model(state, fault):
    ttl_seconds, purpose = state
    if fault == "floor-div-ttl":
        mins = max(1, ttl_seconds // 60)
    else:
        mins = max(1, (ttl_seconds + 59) // 60)
    action = "login" if (purpose == "register" and fault == "swap-purpose") else purpose
    return (mins, "register" if action == "register" else "login")


OTP_TTL_FAULTS = ("floor-div-ttl", "swap-purpose")
OTP_TTL_ITEMS = [
    (f"t{ts}-p_{p}", (ts, p))
    for ts in (0, 30, 60, 61, 120, 121, 300, 301)
    for p in ("register", "login")
]

matrix(EMAIL_OTP_PY, "m137_otp_email_ttl_ceil_and_purpose", (
    "def _build_otp_email_content(code: str, purpose: str, ttl_seconds: int) -> tuple[str, str, str]:",
    "ttl_minutes = max(1, (ttl_seconds + 59) // 60)",
    'action = "注册账号" if purpose == "register" else "登录账户"',
    "escaped_code = html.escape(code)",
), observable_rows(computed_rows(OTP_TTL_ITEMS, _otp_email_ttl_model), _otp_email_ttl_model, OTP_TTL_FAULTS),
    _otp_email_ttl_model, OTP_TTL_FAULTS, gap=600)


def _otp_bounded_dict_model(state, fault):
    max_keys, ops = state
    cap = max(1, max_keys)
    keys = []
    for k in ops:
        if k in keys:
            keys.remove(k)
        keys.append(k)
        while len(keys) > cap and fault != "skip-evict":
            keys.pop(0)
    return tuple(keys)


OTP_BD_FAULTS = ("skip-evict",)
OTP_BD_ITEMS = [
    ("cap2-abc", (2, ("a", "b", "c"))),
    ("cap2-abac", (2, ("a", "b", "a", "c"))),
    ("cap3-abcd", (3, ("a", "b", "c", "d"))),
    ("cap1-ab", (1, ("a", "b"))),
    ("cap0-ab", (0, ("a", "b"))),
    ("cap2-aaba", (2, ("a", "a", "b", "c"))),
]

matrix(EMAIL_OTP_PY, "m137_otp_bounded_dict_lru_eviction", (
    "class _BoundedDict(OrderedDict):",
    "self._max_keys = max(1, int(max_keys))",
    "self.move_to_end(key)",
    "while len(self) > self._max_keys:",
    "self.popitem(last=False)",
), observable_rows(computed_rows(OTP_BD_ITEMS, _otp_bounded_dict_model), _otp_bounded_dict_model, OTP_BD_FAULTS),
    _otp_bounded_dict_model, OTP_BD_FAULTS, gap=500)


def _sec_revoked_sids_model(state, fault):
    nonempty_count, redis_up, mem_allowed, all_revoked = state
    if nonempty_count == 0:
        return "empty"
    if redis_up:
        return "redis_subset"
    if mem_allowed:
        return "memory_subset"
    if fault == "fail-open-sids":
        return "empty"
    return "all_revoked"


SEC_RS_FAULTS = ("fail-open-sids",)
SEC_RS_ITEMS = [
    (f"n{n}-ru{int(ru)}-ma{int(ma)}", (n, ru, ma, True))
    for n in (1, 2, 5)
    for ru in (False,)
    for ma in (False,)
]

matrix(SECURITY_PY, "m137_sec_revoked_session_ids_fail_closed", (
    "def revoked_session_ids(sids: list[str] | set[str] | tuple[str, ...]) -> set[str]:",
    "if _memory_fallback_allowed():",
    "return set(unique)",
), observable_rows(computed_rows(SEC_RS_ITEMS, _sec_revoked_sids_model), _sec_revoked_sids_model, SEC_RS_FAULTS),
    _sec_revoked_sids_model, SEC_RS_FAULTS, gap=700)


def _sec_register_session_model(state, fault):
    has_uid, has_sid, iat_ok, exp_ok, exp_gt_now, redis_ok, mem_allowed = state
    if not (has_uid and has_sid and iat_ok and exp_ok):
        return False
    if not exp_gt_now:
        return True
    if not redis_ok and not mem_allowed and fault != "accept-unregistered":
        return False
    return True


SEC_REG_FAULTS = ("accept-unregistered",)
SEC_REG_ITEMS = [
    (f"ro{int(ro)}-ma{int(ma)}-eg{int(eg)}", (True, True, True, True, eg, ro, ma))
    for ro in (False,)
    for ma in (False,)
    for eg in (True,)
] + [
    ("fail-no-redis-no-mem", (True, True, True, True, True, False, False)),
]

matrix(SECURITY_PY, "m137_sec_register_session_shared_required", (
    "def register_session(user_id: str, sid: str, issued_at: float, expires_at: float) -> bool:",
    "if not user_id or not sid or iat is None or exp is None:",
    "if exp <= now:",
    "return wrote_shared or _memory_fallback_allowed()",
), observable_rows(computed_rows(SEC_REG_ITEMS, _sec_register_session_model), _sec_register_session_model, SEC_REG_FAULTS),
    _sec_register_session_model, SEC_REG_FAULTS, gap=1200)


def _sec_decode_token_model(state, fault):
    sig_ok, unexpired, has_sub, has_typ, session_ok, sub_is_str, typ_is_str = state
    if not sig_ok and fault != "skip-sig":
        return "401"
    if not unexpired and fault != "skip-exp":
        return "401"
    if not (has_sub and has_typ and session_ok and sub_is_str and typ_is_str):
        return "401"
    return "ok"


SEC_DT_FAULTS = ("skip-sig", "skip-exp")
SEC_DT_ITEMS = [
    (f"sg{int(sg)}-ux{int(ux)}-hs{int(hs)}-ht{int(ht)}", (sg, ux, hs, ht, True, True, True))
    for sg, ux, hs, ht in product((False, True), repeat=4)
    if not (sg and ux)
]

matrix(SECURITY_PY, "m137_sec_decode_token_sig_and_exp", (
    "if not hmac.compare_digest(_b64(expected.digest()), sig):",
    "if int(payload.get(\"exp\", 0)) <= int(time.time()):",
    'if not payload.get("sub"):',
    'if not payload.get("typ"):',
    "validate_session_claims(payload, validate_session=validate_session)",
), observable_rows(computed_rows(SEC_DT_ITEMS, _sec_decode_token_model), _sec_decode_token_model, SEC_DT_FAULTS),
    _sec_decode_token_model, SEC_DT_FAULTS, gap=600)


def _sec_coerce_revoked_before_model(state, fault):
    kind = state
    if kind == "none":
        return None
    if kind in ("bad_utf8", "bad_json", "not_dict", "bad_cutoff", "empty_keep_sid"):
        return None if fault == "ignore-malformed" else "malformed"
    return "valid"


SEC_CRB_FAULTS = ("ignore-malformed",)
SEC_CRB_ITEMS = [
    ("bad-utf8", "bad_utf8"),
    ("bad-json", "bad_json"),
    ("not-dict", "not_dict"),
    ("bad-cutoff", "bad_cutoff"),
    ("empty-keep-sid", "empty_keep_sid"),
]

matrix(SECURITY_PY, "m137_sec_coerce_revoked_before_malformed", (
    "def _coerce_revoked_before(value: Any) -> dict[str, Any] | None:",
    'return {"malformed": True}',
    'cutoff = _finite_number(value.get("cutoff"))',
    'if cutoff is None or not isinstance(keep_sid, str) or not keep_sid:',
    'return {"cutoff": cutoff, "keep_sid": keep_sid}',
), observable_rows(computed_rows(SEC_CRB_ITEMS, _sec_coerce_revoked_before_model), _sec_coerce_revoked_before_model, SEC_CRB_FAULTS),
    _sec_coerce_revoked_before_model, SEC_CRB_FAULTS, gap=900)


def _ws_broadcast_routing_model(state, fault):
    has_room_sync, is_agent_room, payload_type, has_targets = state
    sync_types = {"message", "presence_snapshot", "user_online", "user_offline"}
    if has_room_sync and (not is_agent_room or fault == "sync-agent-rooms") and payload_type in sync_types:
        return "wake_room_sync"
    if not has_targets:
        return "noop_empty"
    return "direct_fanout"


WS_BR_FAULTS = ("sync-agent-rooms",)
WS_BR_ITEMS = [
    (f"pt_{pt}-ht{int(ht)}", (True, True, pt, ht))
    for pt in ("message", "presence_snapshot", "user_online", "user_offline")
    for ht in (False, True)
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_broadcast_agent_room_bypasses_sync", (
    'if self.room_sync and not room_id.startswith("_agent_") and payload.get("type") in {"message", "presence_snapshot", "user_online", "user_offline"}:',
    "self.room_sync.wake()",
    "if not targets:",
), observable_rows(computed_rows(WS_BR_ITEMS, _ws_broadcast_routing_model), _ws_broadcast_routing_model, WS_BR_FAULTS),
    _ws_broadcast_routing_model, WS_BR_FAULTS, gap=500)


def _ws_presence_copy_model(state, fault):
    has_existing, sender_id, sender_name, sender_type = state
    sid = sender_id or "anonymous"
    sname = sender_name or sender_id or "Anonymous"
    stype = sender_type or "human"
    joined = "kept" if (has_existing and fault != "overwrite-joined") else "now"
    return (sid, sname, stype, joined)


WS_PC_FAULTS = ("overwrite-joined",)
WS_PC_ITEMS = [
    (f"ex{int(ex)}-si_{si or 'e'}-sn_{sn or 'e'}-st_{st or 'e'}", (ex, si, sn, st))
    for ex in (True,)
    for si in ("", "u1")
    for sn in ("", "Alice")
    for st in ("", "agent")
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_identify_preserves_joined_at", (
    "existing = self._participants[room_id].get(websocket)",
    '"sender_id": str(participant.get("sender_id") or "anonymous"),',
    '"sender_type": str(participant.get("sender_type") or "human"),',
    '"joined_at": existing.get("joined_at") if existing else datetime.now(timezone.utc).isoformat(),',
), observable_rows(computed_rows(WS_PC_ITEMS, _ws_presence_copy_model), _ws_presence_copy_model, WS_PC_FAULTS),
    _ws_presence_copy_model, WS_PC_FAULTS, gap=500)


def _ws_cache_lru_model(state, fault):
    cap, sequence = state
    items = []
    for k in sequence:
        if k in items:
            items.remove(k)
        items.append(k)
        while len(items) > cap and fault != "skip-cache-evict":
            items.pop(0)
    return tuple(items)


WS_CL_FAULTS = ("skip-cache-evict",)
WS_CL_ITEMS = [
    ("lru-2-abc", (2, ("a", "b", "c"))),
    ("lru-2-abac", (2, ("a", "b", "a", "c"))),
    ("lru-3-abcd", (3, ("a", "b", "c", "d"))),
    ("lru-3-abacd", (3, ("a", "b", "a", "c", "d"))),
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_encode_once_lru_budget", (
    "_FANOUT_CACHE_LIMIT = 128",
    "self._encoded_fanout_frames.move_to_end(key)",
    "while len(self._encoded_fanout_frames) > _FANOUT_CACHE_LIMIT:",
    "self._encoded_fanout_frames.popitem(last=False)",
), observable_rows(computed_rows(WS_CL_ITEMS, _ws_cache_lru_model), _ws_cache_lru_model, WS_CL_FAULTS),
    _ws_cache_lru_model, WS_CL_FAULTS, gap=12000)


def _deliv_expire_locked_model(state, fault):
    status_active, cas_ok = state
    if not status_active and fault != "expire-inactive":
        return "skip_inactive"
    if not cas_ok and fault != "skip-cas":
        return "skip_cas"
    return "uncertain_and_paused"


DELIV_EL_FAULTS = ("expire-inactive", "skip-cas")
DELIV_EL_ITEMS = [
    (f"sa{int(sa)}-co{int(co)}", (sa, co))
    for sa, co in product((False, True), repeat=2)
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_expire_locked_active_and_cas", (
    "async def _expire_locked(db, delivery, task, stamp):",
    "if task.status not in ACTIVE_STATUSES:",
    "Delivery.lease_until <= stamp,",
    "if changed.rowcount != 1:",
    'await TaskService.pause_task(db, task.id, "lease_expired")',
), observable_rows(computed_rows(DELIV_EL_ITEMS, _deliv_expire_locked_model), _deliv_expire_locked_model, DELIV_EL_FAULTS),
    _deliv_expire_locked_model, DELIV_EL_FAULTS, gap=600)


def _deliv_cancel_skip_ack_model(state, fault):
    states = state
    out = []
    for st in states:
        if st == "cancel_ack" and fault != "recancel-ack":
            continue
        out.append(st)
    return tuple(out)


DELIV_CA_FAULTS = ("recancel-ack",)
DELIV_CA_ITEMS = [
    ("only-ack", ("cancel_ack",)),
    ("pending-and-ack", ("pending", "cancel_ack")),
    ("acked-and-ack", ("acked", "cancel_ack")),
    ("canceled-and-ack", ("canceled", "cancel_ack")),
    ("all-four", ("pending", "acked", "canceled", "cancel_ack")),
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_cancel_skips_cancel_ack", (
    "for delivery in rows:",
    'if delivery.state == "cancel_ack":',
    "continue",
    'state="canceled", canceled_at=now(), updated_at=now()',
), observable_rows(computed_rows(DELIV_CA_ITEMS, _deliv_cancel_skip_ack_model), _deliv_cancel_skip_ack_model, DELIV_CA_FAULTS),
    _deliv_cancel_skip_ack_model, DELIV_CA_FAULTS, gap=400)


def _deliv_resume_page_cursor_model(state, fault):
    row_count = state
    has_more = (row_count >= 50) if fault == "off-by-one-page" else (row_count > 50)
    return (min(row_count, 50), has_more)


DELIV_RP_FAULTS = ("off-by-one-page",)
DELIV_RP_ITEMS = [
    ("exact-50", 50),
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_resume_page_size_50", (
    "PAGE_SIZE = 50",
    "page = rows[:PAGE_SIZE]",
    "if len(rows) > PAGE_SIZE:",
), observable_rows(computed_rows(DELIV_RP_ITEMS, _deliv_resume_page_cursor_model), _deliv_resume_page_cursor_model, DELIV_RP_FAULTS),
    _deliv_resume_page_cursor_model, DELIV_RP_FAULTS, gap=19000)


def _rlp_unmap_network_model(state, fault):
    family, prefixlen, is_mapped = state
    if family != 6 or prefixlen < 96:
        return (family, prefixlen)
    if not is_mapped:
        return (6, prefixlen)
    if fault == "keep-v6-mapped-net":
        return (6, prefixlen)
    return (4, prefixlen - 96)


RLP_UN_FAULTS = ("keep-v6-mapped-net",)
RLP_UN_ITEMS = [
    (f"v6-p{p}-mapped", (6, p, True))
    for p in (96, 104, 112, 120, 128)
]

matrix(RATE_LIMIT_PROXY_PY, "m137_rlp_unmapped_ipv4_network_prefix", (
    "def _unmapped_network(",
    "if not isinstance(network, ipaddress.IPv6Network) or network.prefixlen < 96:",
    "mapped = network.network_address.ipv4_mapped",
    'return ipaddress.ip_network(f"{mapped}/{network.prefixlen - 96}", strict=False)',
), observable_rows(computed_rows(RLP_UN_ITEMS, _rlp_unmap_network_model), _rlp_unmap_network_model, RLP_UN_FAULTS),
    _rlp_unmap_network_model, RLP_UN_FAULTS, gap=500)


def _jb_http_body_and_nonfinite_model(state, fault):
    body_bytes, has_dot_or_exp, is_finite = state
    over = (body_bytes >= 1024 * 1024) if fault == "strict-lt-body" else (body_bytes > 1024 * 1024)
    bad_num = has_dot_or_exp and not is_finite and (fault != "skip-overflow-float")
    return (over, bad_num)


JB_HB_FAULTS = ("strict-lt-body", "skip-overflow-float")
JB_HB_ITEMS = [
    (f"b{b}-d{int(d)}-f{int(f)}", (b, d, f))
    for b in (1024 * 1024, 1024 * 1024 + 1)
    for d in (False, True)
    for f in (False, True)
]

matrix(JSON_BOUNDARY_PY, "m137_jb_http_body_limit_and_exponent_overflow", (
    "MAX_HTTP_JSON_BODY_BYTES = 1024 * 1024",
    'if b"." not in token and b"e" not in token.lower():',
    "if not math.isfinite(float(token)):",
    "return True",
), observable_rows(computed_rows(JB_HB_ITEMS, _jb_http_body_and_nonfinite_model), _jb_http_body_and_nonfinite_model, JB_HB_FAULTS),
    _jb_http_body_and_nonfinite_model, JB_HB_FAULTS, gap=6000)


def _cs_token_text_model(state, fault):
    is_str, length, printable_ascii = state
    if not is_str:
        return False
    over = (length >= 2048) if fault == "strict-lt-tok" else (length > 2048)
    if over:
        return False
    return printable_ascii or (fault == "allow-nonprintable")


CS_TT_FAULTS = ("strict-lt-tok", "allow-nonprintable")
CS_TT_ITEMS = [
    (f"l{l}-p{int(p)}", (True, l, p))
    for l in (1, 64, 2048, 2049)
    for p in (False, True)
]

matrix(CLOUD_SEAT_TS, "m137_cs_valid_agent_token_printable_ascii", (
    r"const PRINTABLE_ASCII_RE = /^[\x21-\x7E]+$/;",
    "function validAgentTokenText(value: unknown): value is string {",
    'return typeof value === "string" && value.length <= 2048 && PRINTABLE_ASCII_RE.test(value);',
), observable_rows(computed_rows(CS_TT_ITEMS, _cs_token_text_model), _cs_token_text_model, CS_TT_FAULTS),
    _cs_token_text_model, CS_TT_FAULTS, gap=400)


def _cs_poller_transition_model(state, fault):
    check_state, confirmed_removal = state
    if check_state == "removed":
        return ("stopped_revoked", confirmed_removal if fault != "always-confirm-removal" else True)
    if check_state == "unknown":
        return ("keep_polling", False)
    if check_state == "paused":
        return ("suspended_paused", False)
    return ("verified_online", False)


CS_PT_FAULTS = ("always-confirm-removal",)
CS_PT_ITEMS = [
    ("removed-unconfirmed", ("removed", False)),
]

matrix(CLOUD_SEAT_TS, "m137_cs_poller_removed_confirmation_flag", (
    'if (res.state === "removed") {',
    'lease.suspend("revoked");',
    "await options.onRemoved?.(res.confirmedRemoval === true);",
), observable_rows(computed_rows(CS_PT_ITEMS, _cs_poller_transition_model), _cs_poller_transition_model, CS_PT_FAULTS),
    _cs_poller_transition_model, CS_PT_FAULTS, gap=400)


def _da_exec_names_model(state, fault):
    cmd, platform, custom_exts = state
    if platform != "win32":
        return (cmd,)
    raw = custom_exts if custom_exts else (".exe", ".cmd", ".bat", ".com")
    out = [cmd]
    for e in raw:
        el = e.lower()
        if fault == "drop-ext-lower":
            out.append(cmd + e)
        else:
            out.append(cmd + el)
    return tuple(out)


DA_EN_FAULTS = ("drop-ext-lower",)
DA_EN_ITEMS = [
    ("win-upper-EXE", ("claude", "win32", (".EXE",))),
    ("win-upper-CMD", ("codex", "win32", (".CMD", ".BAT"))),
    ("win-mixed-Com", ("gemini", "win32", (".Com",))),
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_executable_names_lowercase_exts", (
    "export function executableNames(command: string, platform: NodeJS.Platform, pathExts: readonly string[] | undefined): string[] {",
    'if (platform !== "win32") return [command];',
    'const rawExts = (pathExts && pathExts.length > 0 ? pathExts : [".exe", ".cmd", ".bat", ".com"]).map((ext) => ext.toLowerCase());',
), observable_rows(computed_rows(DA_EN_ITEMS, _da_exec_names_model), _da_exec_names_model, DA_EN_FAULTS),
    _da_exec_names_model, DA_EN_FAULTS, gap=400)


def _da_is_exec_model(state, fault):
    stat_ok, is_file, platform, has_xok = state
    if not stat_ok or not is_file:
        return False
    if platform == "win32":
        return True
    return has_xok or (fault == "skip-posix-xok")


DA_IE_FAULTS = ("skip-posix-xok",)
DA_IE_ITEMS = [
    ("posix-no-x", (True, True, "linux", False)),
    ("darwin-no-x", (True, True, "darwin", False)),
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_is_executable_posix_xok", (
    "if (!st.isFile()) return false;",
    'if (platform === "win32") return true;',
    "await access(filePath, fsConstants.X_OK);",
), observable_rows(computed_rows(DA_IE_ITEMS, _da_is_exec_model), _da_is_exec_model, DA_IE_FAULTS),
    _da_is_exec_model, DA_IE_FAULTS, gap=400)


def _rev_mark_overflow_model(state, fault):
    overflow_all, already_marked, conv_count = state
    if overflow_all or already_marked:
        return ("unchanged", conv_count)
    limit = 65 if fault == "off-by-one-overflow" else 64
    if conv_count >= limit:
        return ("overflow_all", 0)
    return ("added_conv", conv_count + 1)


REV_MO_FAULTS = ("off-by-one-overflow",)
REV_MO_ITEMS = [
    ("conv-count-64", (False, False, 64)),
]

matrix(REVOCATIONS_TS, "m137_rev_store_overflow_all_cap_64", (
    "const MAX_OVERFLOW_CONVERSATIONS = 64;",
    "if (this.overflowConversations.size >= MAX_OVERFLOW_CONVERSATIONS) {",
    "this.overflowAll = at;",
    "this.overflowConversations.clear();",
), observable_rows(computed_rows(REV_MO_ITEMS, _rev_mark_overflow_model), _rev_mark_overflow_model, REV_MO_FAULTS),
    _rev_mark_overflow_model, REV_MO_FAULTS, gap=5000)


def _rev_is_pending_model(state, fault):
    attempts, max_attempts, next_attempt_finite, next_attempt_nonneg, lower_addr = state
    if not lower_addr and fault != "allow-upper-addr":
        return False
    if not (0 <= attempts < max_attempts):
        return (attempts == max_attempts and fault == "allow-attempts-eq-max")
    return next_attempt_finite and next_attempt_nonneg


REV_IP_FAULTS = ("allow-upper-addr", "allow-attempts-eq-max")
REV_IP_ITEMS = [
    (f"a{a}-m{m}-la{int(la)}", (a, m, True, True, la))
    for m in (3, 5)
    for a in (0, m - 1, m)
    for la in (False, True)
    if not (a < m and la)
]

matrix(REVOCATIONS_TS, "m137_rev_retries_is_pending_invariants", (
    r"return typeof value.address === \"string\" && /^0x[0-9a-f]{40}$/.test(value.address)".replace('\\"', '"'),
    "&& value.attempts >= 0 && value.attempts < this.maxAttempts",
    "&& typeof value.nextAttemptAt === \"number\" && Number.isFinite(value.nextAttemptAt)",
    "&& value.nextAttemptAt >= 0;",
), observable_rows(computed_rows(REV_IP_ITEMS, _rev_is_pending_model), _rev_is_pending_model, REV_IP_FAULTS),
    _rev_is_pending_model, REV_IP_FAULTS, gap=600)


def _rev_dedup_seen_once_model(state, fault):
    max_seen, seq = state
    seen = []
    out = []
    for rid in seq:
        if rid in seen:
            out.append(False)
            continue
        out.append(True)
        seen.append(rid)
        while len(seen) > max_seen and fault != "skip-seen-evict":
            seen.pop(0)
    return tuple(out)


REV_SO_FAULTS = ("skip-seen-evict",)
REV_SO_ITEMS = [
    ("evict-2-aba", (2, ("a", "b", "c", "a"))),
    ("evict-2-abcb", (2, ("a", "b", "c", "b"))),
    ("evict-1-aba", (1, ("a", "b", "a"))),
    ("evict-3-abcda", (3, ("a", "b", "c", "d", "a"))),
]

matrix(REVOCATIONS_TS, "m137_rev_dedup_seen_once_bounded", (
    "seenOnce(requestId: string): boolean {",
    "if (this.seenSet.has(requestId)) return false;",
    "while (this.seen.length > this.maxSeen) {",
    "const oldest = this.seen.shift()!;",
    "this.seenSet.delete(oldest);",
), observable_rows(computed_rows(REV_SO_ITEMS, _rev_dedup_seen_once_model), _rev_dedup_seen_once_model, REV_SO_FAULTS),
    _rev_dedup_seen_once_model, REV_SO_FAULTS, gap=400)


def _sp_dm_vs_group_model(state, fault):
    is_group, is_bool, explicitly_allowed, allow_group_members = state
    if not is_bool:
        return False
    if not is_group:
        return True if (fault == "group-flag-on-dm" and allow_group_members) else explicitly_allowed
    return explicitly_allowed or allow_group_members


SP_DG_FAULTS = ("group-flag-on-dm",)
SP_DG_ITEMS = [
    ("dm-not-explicit-flag-on", (False, True, False, True)),
]

matrix(SENDER_POLICY_TS, "m137_sp_dm_ignores_allow_group_members", (
    'if (typeof input.isGroup !== "boolean") return false;',
    "if (!input.isGroup) return explicitlyAllowed;",
), observable_rows(computed_rows(SP_DG_ITEMS, _sp_dm_vs_group_model), _sp_dm_vs_group_model, SP_DG_FAULTS),
    _sp_dm_vs_group_model, SP_DG_FAULTS, gap=400)


def _tp_turn_modulo_model(state, fault):
    self_name, participants, turn_index = state
    if not self_name.strip() or not participants:
        return False
    if not isinstance(turn_index, int) or isinstance(turn_index, bool) or turn_index < 0:
        return fault == "allow-negative-turn"
    return participants[turn_index % len(participants)].lower() == self_name.lower()


TP_TM_FAULTS = ("allow-negative-turn",)
TP_TM_ITEMS = [
    ("neg-1-matches-last", ("bob", ("alice", "bob"), -1)),
    ("neg-2-matches-first", ("alice", ("alice", "bob"), -2)),
    ("neg-3-matches-bob", ("bob", ("alice", "bob", "carol"), -2)),
]

matrix(TURN_POLICY_TS, "m137_tp_safe_nonnegative_turn_index", (
    "if (participants.length > 0 && Number.isSafeInteger(turnIndex) && turnIndex >= 0) {",
    "const currentParticipant = participants[safeTurnIndex % participants.length];",
    "if (currentParticipant.toLowerCase() === selfName.toLowerCase()) {",
    'return { reply: true, reason: "turn" };',
), observable_rows(computed_rows(TP_TM_ITEMS, _tp_turn_modulo_model), _tp_turn_modulo_model, TP_TM_FAULTS),
    _tp_turn_modulo_model, TP_TM_FAULTS, gap=400)


def _inv_username_bounds_model(state, fault):
    addr_hex_len = state
    username = f"agent-xmtp-0x{'a' * addr_hex_len}"
    if fault == "drop-prefix":
        username = f"0x{'a' * addr_hex_len}"
    return (username.startswith("agent-xmtp-"), len(username) <= 64)


INV_UB_FAULTS = ("drop-prefix",)
INV_UB_ITEMS = [
    (f"hex-{l}", l)
    for l in (20, 40)
]

matrix(INVITES_IDENTITY_PY, "m137_inv_agent_username_prefix_and_len", (
    "def _agent_username_for_address(address: str) -> str:",
    'return f"agent-xmtp-{address}"',
), observable_rows(computed_rows(INV_UB_ITEMS, _inv_username_bounds_model), _inv_username_bounds_model, INV_UB_FAULTS),
    _inv_username_bounds_model, INV_UB_FAULTS, gap=300)


def _disc_new_deactivates_old_model(state, fault):
    same_url, existing_active_other_urls = state
    if same_url:
        return ("updated", existing_active_other_urls)
    if fault == "leave-old-active":
        return ("registered", existing_active_other_urls)
    return ("registered", 0)


DISC_DO_FAULTS = ("leave-old-active",)
DISC_DO_ITEMS = [
    (f"others-{n}", (False, n))
    for n in (1, 2, 3, 5)
]

matrix(DISCOVERY_PY, "m137_disc_register_new_url_deactivates_old", (
    "AgentCardRecord.agent_name == agent_name,",
    "AgentCardRecord.agent_card_url != card_url,",
    "AgentCardRecord.is_active == True,",
    "old.is_active = False",
), observable_rows(computed_rows(DISC_DO_ITEMS, _disc_new_deactivates_old_model), _disc_new_deactivates_old_model, DISC_DO_FAULTS),
    _disc_new_deactivates_old_model, DISC_DO_FAULTS, gap=400)


def _sp_invalidation_floor_model(state, fault):
    group_epoch, floor_epoch, overflow_evicted = state
    if overflow_evicted and fault != "drop-invalidation-floor":
        return max(group_epoch, floor_epoch)
    return group_epoch


SP_IF_FAULTS = ("drop-invalidation-floor",)
SP_IF_ITEMS = [
    (f"ge{ge}-fl{fl}", (ge, fl, True))
    for ge in (0, 2, 5)
    for fl in (3, 7, 10)
    if fl > ge
]

matrix(SENDER_POLICY_TS, "m137_sp_group_cache_invalidation_floor", (
    "epoch(groupId: string): number {",
    "return Math.max(this.invalidations.get(groupId) ?? 0, this.invalidationFloor);",
    "while (this.invalidations.size > this.maxGroups) {",
    "this.invalidationFloor = Math.max(this.invalidationFloor, oldest[1]);",
), observable_rows(computed_rows(SP_IF_ITEMS, _sp_invalidation_floor_model), _sp_invalidation_floor_model, SP_IF_FAULTS),
    _sp_invalidation_floor_model, SP_IF_FAULTS, gap=1400)


def _rev_bounded_id_text_model(state, fault):
    is_str, length, has_ctrl = state
    if not is_str or length == 0:
        return False
    if length > 256 and fault != "allow-long-id":
        return False
    if has_ctrl and fault != "allow-ctrl-id":
        return False
    return True


REV_BI_FAULTS = ("allow-long-id", "allow-ctrl-id")
REV_BI_ITEMS = [
    (f"l{l}-c{int(c)}", (True, l, c))
    for l in (1, 256, 257, 512)
    for c in (False, True)
    if not (l <= 256 and not c)
]

matrix(REVOCATIONS_TS, "m137_rev_bounded_id_text_ctrl_guard", (
    "const MAX_REVOCATION_ID_CHARS = 256;",
    "function boundedRevocationIdText(value: unknown): value is string {",
    'return typeof value === "string" && value.length > 0 && value.length <= MAX_REVOCATION_ID_CHARS && !hasUnicodeControlText(value);',
), observable_rows(computed_rows(REV_BI_ITEMS, _rev_bounded_id_text_model), _rev_bounded_id_text_model, REV_BI_FAULTS),
    _rev_bounded_id_text_model, REV_BI_FAULTS, gap=1200)


def _otp_verify_result_routing_model(state, fault):
    lua_code = state
    if lua_code == 0:
        return "ok"
    if lua_code == 1:
        return "400_expired"
    if lua_code == 2:
        return "400_mismatch" if fault == "mask-lockout" else "400_locked"
    return "400_mismatch"


OTP_VR_FAULTS = ("mask-lockout",)
OTP_VR_ITEMS = [
    ("lua-2-locked", 2),
]

matrix(EMAIL_OTP_PY, "m137_otp_verify_lua_lockout_response", (
    "if result == 0:",
    "if result == 1:",
    "if result == 2:",
    'raise HTTPException(status_code=400, detail="验证码错误次数过多，请重新获取")',
), observable_rows(computed_rows(OTP_VR_ITEMS, _otp_verify_result_routing_model), _otp_verify_result_routing_model, OTP_VR_FAULTS),
    _otp_verify_result_routing_model, OTP_VR_FAULTS, gap=400)


def _sec_bearer_check_model(state, fault):
    sid_len, is_alnum, is_human = state
    if not is_human:
        return "ok"
    ok_len = 16 <= sid_len <= 64
    if not ok_len and fault != "allow-short-sid":
        return "reject"
    if not is_alnum and fault != "allow-symbol-sid":
        return "reject"
    return "ok"


SEC_BC_FAULTS = ("allow-short-sid", "allow-symbol-sid")
SEC_BC_ITEMS = [
    (f"l{l}-al{int(al)}", (l, al, True))
    for l in (8, 15, 16, 32, 64, 65)
    for al in (False, True)
    if not (16 <= l <= 64 and al)
]

matrix(SECURITY_PY, "m137_sec_sid_length_and_alnum_matrix", (
    "elif not isinstance(sid, str) or not 16 <= len(sid) <= 64 or not sid.isalnum():",
    'raise ValueError("missing session id")',
), observable_rows(computed_rows(SEC_BC_ITEMS, _sec_bearer_check_model), _sec_bearer_check_model, SEC_BC_FAULTS),
    _sec_bearer_check_model, SEC_BC_FAULTS, gap=300)


def _rev_retries_opts_model(state, fault):
    max_attempts, base_ms, stalled_ms, max_pending = state
    max_delay = 7 * 24 * 60 * 60_000
    ok = (
        1 <= max_attempts <= 1024
        and 0 <= base_ms <= max_delay
        and 0 <= stalled_ms <= max_delay
        and 1 <= max_pending <= 4096
    )
    if not ok and fault == "skip-opts-validation":
        return True
    return ok


REV_RO_FAULTS = ("skip-opts-validation",)
REV_RO_ITEMS = [
    (f"ma{ma}-bm{bm}-sm{sm}-mp{mp}", (ma, bm, sm, mp))
    for ma, bm, sm, mp in (
        (0, 60_000, 3_600_000, 100),
        (1025, 60_000, 3_600_000, 100),
        (5, -1, 3_600_000, 100),
        (5, 7 * 24 * 60 * 60_000 + 1, 3_600_000, 100),
        (5, 60_000, -1, 100),
        (5, 60_000, 7 * 24 * 60 * 60_000 + 1, 100),
        (5, 60_000, 3_600_000, 0),
        (5, 60_000, 3_600_000, 4097),
    )
]

matrix(REVOCATIONS_TS, "m137_rev_retries_constructor_bounds", (
    "if (!Number.isSafeInteger(this.maxAttempts) || this.maxAttempts < 1 || this.maxAttempts > 1_024",
    "|| !validWindowMs(this.baseDelayMs) || this.baseDelayMs > MAX_RETRY_DELAY_MS",
    "|| !validWindowMs(this.stalledDelayMs) || this.stalledDelayMs > MAX_RETRY_DELAY_MS",
    "|| !Number.isSafeInteger(this.maxPending) || this.maxPending < 1 || this.maxPending > 4_096) {",
    'throw new Error("invalid_revocation_retry_options");',
), observable_rows(computed_rows(REV_RO_ITEMS, _rev_retries_opts_model), _rev_retries_opts_model, REV_RO_FAULTS),
    _rev_retries_opts_model, REV_RO_FAULTS, gap=500)


def _da_search_dirs_cap_model(state, fault):
    dirs_count, max_dirs = state
    if fault == "no-cap":
        return dirs_count
    return min(dirs_count, max_dirs)


DA_SC_FAULTS = ("no-cap",)
DA_SC_ITEMS = [
    (f"dc-{n}", (n, 256))
    for n in (257, 300, 512, 1024)
]

matrix(DETECTED_ASSISTANTS_TS, "m137_da_search_dirs_cap_256", (
    "export const MAX_ASSISTANT_SEARCH_DIRS = 256;",
    "if (out.length >= MAX_ASSISTANT_SEARCH_DIRS) break;",
), observable_rows(computed_rows(DA_SC_ITEMS, _da_search_dirs_cap_model), _da_search_dirs_cap_model, DA_SC_FAULTS),
    _da_search_dirs_cap_model, DA_SC_FAULTS, gap=400)


def _ws_message_cache_type_model(state, fault):
    frame_type, field_mismatch, extra_key = state
    if frame_type != "message":
        return "other"
    if (field_mismatch or extra_key) and fault != "skip-message-schema":
        return "uncached"
    return "cached_message"


WS_MC_FAULTS = ("skip-message-schema",)
WS_MC_ITEMS = [
    ("field-mismatch", ("message", True, False)),
    ("extra-key", ("message", False, True)),
    ("both-bad", ("message", True, True)),
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_message_cache_exact_schema", (
    'if (set(payload) != {"type", "message"}',
    "or not isinstance(message, dict) or set(message) != _MESSAGE_KEYS):",
    "for field, expected_types in _MESSAGE_FIELD_TYPES.items():",
    "if type(message[field]) not in expected_types:",
), observable_rows(computed_rows(WS_MC_ITEMS, _ws_message_cache_type_model), _ws_message_cache_type_model, WS_MC_FAULTS),
    _ws_message_cache_type_model, WS_MC_FAULTS, gap=400)


def _deliv_progress_bounds_model(state, fault):
    phase, pct_kind, pct_val = state
    valid_phases = ("queued", "running", "waiting", "finishing")
    if phase not in valid_phases and fault != "allow-any-phase":
        return False
    if pct_kind != "int":
        return fault == "allow-bool-pct" and pct_kind == "bool"
    if not (0 <= pct_val <= 100):
        return fault == "allow-oob-pct"
    return True


DELIV_PB_FAULTS = ("allow-any-phase", "allow-bool-pct", "allow-oob-pct")
DELIV_PB_ITEMS = [
    ("bad-phase", ("done", "int", 50)),
    ("bool-pct", ("running", "bool", 1)),
    ("neg-pct", ("queued", "int", -1)),
    ("over-100", ("finishing", "int", 101)),
    ("bad-phase-oob", ("unknown", "int", 200)),
]

matrix(DELIVERY_SERVICE_PY, "m137_deliv_progress_phase_and_percent_bounds", (
    'if phase not in {"queued", "running", "waiting", "finishing"} or type(percent) is not int or not 0 <= percent <= 100:',
    "raise DeliveryDenied()",
), observable_rows(computed_rows(DELIV_PB_ITEMS, _deliv_progress_bounds_model), _deliv_progress_bounds_model, DELIV_PB_FAULTS),
    _deliv_progress_bounds_model, DELIV_PB_FAULTS, gap=300)


def _rev_defer_bounds_model(state, fault):
    delay_ms, current_next, now = state
    max_delay = 7 * 24 * 60 * 60_000
    if delay_ms < 0 or delay_ms > max_delay:
        return "throw"
    if fault == "overwrite-later-next":
        return now + delay_ms
    return max(current_next, now + delay_ms)


REV_DB_FAULTS = ("overwrite-later-next",)
REV_DB_ITEMS = [
    ("later-preserved-1", (1_500, 10_000, 5_000)),
    ("later-preserved-2", (500, 20_000, 10_000)),
    ("later-preserved-3", (100, 99_999, 50_000)),
]

matrix(REVOCATIONS_TS, "m137_rev_retries_defer_never_shortens", (
    "defer(entry: PendingRevocation, now: number, delayMs = 1_500): Promise<void> {",
    "if (!validWindowMs(delayMs) || delayMs > MAX_RETRY_DELAY_MS) throw new Error(\"invalid_revocation_retry_delay\");",
    "current.nextAttemptAt = Math.max(current.nextAttemptAt, now + delayMs);",
), observable_rows(computed_rows(REV_DB_ITEMS, _rev_defer_bounds_model), _rev_defer_bounds_model, REV_DB_FAULTS),
    _rev_defer_bounds_model, REV_DB_FAULTS, gap=500)


def _rev_retries_load_case_model(state, fault):
    upper_addr, dup_after_lower, count_over_max = state
    if count_over_max:
        return "reject"
    if dup_after_lower and fault != "ignore-dup-after-lower":
        return "reject"
    if upper_addr and fault != "skip-case-migration":
        return "migrated_ok"
    return "ok"


REV_LC_FAULTS = ("ignore-dup-after-lower", "skip-case-migration")
REV_LC_ITEMS = [
    ("dup-after-lower", (True, True, False)),
    ("upper-single", (True, False, False)),
]

matrix(REVOCATIONS_TS, "m137_rev_retries_load_case_fold_and_dedup", (
    "const entry = { ...value, address: value.address.toLowerCase(), sender: lowerIfString(value.sender) };",
    "const key = this.key(entry.address, entry.conversationId);",
    'if (restored.has(key)) throw new Error("Pending revocation store is corrupt; refusing to load");',
    "if (entry.address !== value.address || entry.sender !== value.sender) migratedCase = true;",
), observable_rows(computed_rows(REV_LC_ITEMS, _rev_retries_load_case_model), _rev_retries_load_case_model, REV_LC_FAULTS),
    _rev_retries_load_case_model, REV_LC_FAULTS, gap=500)


def _ws_presence_snapshot_schema_model(state, fault):
    exact_keys, list_ok, count_is_int, trunc_is_bool, all_participants_ok = state
    if not (exact_keys and list_ok and count_is_int and trunc_is_bool and all_participants_ok):
        return "cached" if fault == "skip-presence-schema" else "uncached"
    return "cached"


WS_PS_FAULTS = ("skip-presence-schema",)
WS_PS_ITEMS = [
    (f"ek{int(ek)}-lo{int(lo)}-ci{int(ci)}-tb{int(tb)}-ap{int(ap)}", (ek, lo, ci, tb, ap))
    for ek, lo, ci, tb, ap in (
        (False, True, True, True, True),
        (True, False, True, True, True),
        (True, True, False, True, True),
        (True, True, True, False, True),
        (True, True, True, True, False),
    )
]

matrix(CONNECTION_MANAGER_PY, "m137_ws_presence_snapshot_cache_schema", (
    'if (set(payload) != {"type", "participants", "online_count", "truncated"}',
    "or not isinstance(participants, list) or type(online_count) is not int",
    "or type(truncated) is not bool):",
    "if not isinstance(participant, dict) or set(participant) != set(_PRESENCE_PARTICIPANT_FIELDS):",
), observable_rows(computed_rows(WS_PS_ITEMS, _ws_presence_snapshot_schema_model), _ws_presence_snapshot_schema_model, WS_PS_FAULTS),
    _ws_presence_snapshot_schema_model, WS_PS_FAULTS, gap=600)


def _inv_grant_seat_order_model(state, fault):
    agent_active, perm_ok, seat_ok = state
    if not agent_active and fault != "skip-active-check":
        return "409_inactive"
    if not perm_ok:
        return "perm_error"
    if not seat_ok:
        return "seat_error"
    return "granted"


INV_GS_FAULTS = ("skip-active-check",)
INV_GS_ITEMS = [
    (f"po{int(po)}-so{int(so)}", (False, po, so))
    for po, so in product((False, True), repeat=2)
]

matrix(INVITES_IDENTITY_PY, "m137_inv_grant_seat_checks_active_first", (
    "async def _grant_agent_seat(",
    "if not agent.is_active:",
    'raise HTTPException(status_code=409, detail="Agent registration unavailable")',
    "await _ensure_member_permission(",
    "seat = await _upsert_invite_seat(",
), observable_rows(computed_rows(INV_GS_ITEMS, _inv_grant_seat_order_model), _inv_grant_seat_order_model, INV_GS_FAULTS),
    _inv_grant_seat_order_model, INV_GS_FAULTS, gap=800)


def _otp_outbox_cap_model(state, fault):
    count, max_len = state
    if fault == "no-outbox-cap":
        return count
    return min(count, max_len)


OTP_OB_FAULTS = ("no-outbox-cap",)
OTP_OB_ITEMS = [
    (f"ob-{n}", (n, 100))
    for n in (101, 150, 200, 500)
]

matrix(EMAIL_OTP_PY, "m137_otp_test_outbox_bounded_100", (
    "_MAX_OUTBOX_LEN = 100",
    "if len(TEST_EMAIL_OUTBOX) > _MAX_OUTBOX_LEN:",
    "del TEST_EMAIL_OUTBOX[:-_MAX_OUTBOX_LEN]",
), observable_rows(computed_rows(OTP_OB_ITEMS, _otp_outbox_cap_model), _otp_outbox_cap_model, OTP_OB_FAULTS),
    _otp_outbox_cap_model, OTP_OB_FAULTS, gap=18000)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
