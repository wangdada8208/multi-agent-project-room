"""Wave 182A bounded backend, websocket, discovery and room-surface contracts.

The transition systems are deliberately small observable boundaries.  Inputs
stand for values already classified by the production dependencies; no case
opens sockets, touches a database, or reads credentials.
"""

from collections import defaultdict
import json
import re
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave182a-backend173b-frontend175c-ws-share-room-surface"
AGENT = "backend/app/agent/service.py"
ANALYTICS = "backend/app/api/analytics.py"
WS_HANDLER = "backend/app/chat/ws_handler.py"
CONNECTIONS = "backend/app/ws/connection_manager.py"
CORE_TEXT = "backend/app/core/text.py"
DISCOVERY = "backend/app/a2a/discovery.py"
ENCRYPTED_ATTACHMENT = "frontend/src/components/room/EncryptedAttachmentMessage.tsx"
MOBILE_DECK = "frontend/src/components/room/MobileCommandDeck.tsx"
ROOM_INSPECTOR = "frontend/src/components/room/RoomInspector.tsx"
NAV_DRAWER = "frontend/src/components/ui/NavDrawer.tsx"


def cases(path, family, fragments, step, rows, *, gap=550):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def samples(action, rows):
    for name, initial, expected, fault in rows:
        yield name, initial, (action,), expected, fault


MEANINGFUL_JOINERS = {"\u200c", "\u200d"}
VISUALLY_BLANK = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}
FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def invisible_modifier(ch):
    cp = ord(ch)
    return cp == 0x034F or 0x17B4 <= cp <= 0x17B5 or 0x180B <= cp <= 0x180D or cp == 0x180F or 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF


def normalize_name(state, action, fault):
    value = state
    if value is None:
        return "" if fault == "invent a name for none" else None
    if fault == "reject visible unicode" and any(ord(ch) > 127 for ch in value):
        return None
    prepared = "".join(ch if fault == "keep visually blank chars" or ch not in VISUALLY_BLANK else " " for ch in value)
    printable = "".join(
        ch if ch.isprintable() or ch.isspace() or ch in MEANINGFUL_JOINERS or fault == "keep invisible controls" else " "
        for ch in prepared
    )
    if fault == "drop meaningful joiners":
        printable = "".join(ch for ch in printable if ch not in MEANINGFUL_JOINERS)
    if fault == "skip whitespace collapse":
        cleaned = printable.strip()
    else:
        cleaned = re.sub(r"\s+", " ", printable).strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in cleaned):
        return cleaned if fault == "accept invisible-only name" else None
    if not any(
        ch.isprintable() and not ch.isspace() and ch not in VISUALLY_BLANK and not invisible_modifier(ch)
        for ch in cleaned
    ) and fault != "accept invisible-only name":
        return None
    return cleaned


def normalize_name_cases():
    anchors = (
        'def normalize_visible_name(value: Optional[str]) -> Optional[str]:',
        'prepared = "".join(" " if ch in _VISUALLY_BLANK_CHARS else ch for ch in value)',
        'ch if (ch.isprintable() or ch.isspace() or ch in _MEANINGFUL_JOINERS) else " "',
        'cleaned = re.sub(r"\\s+", " ", printable).strip()',
        'if not has_visible_text(cleaned):', 'return cleaned',
    )
    yield from cases(CORE_TEXT, "core-normalize-visible-name", anchors, normalize_name, samples("normalize", (
        ("collapse-whitespace", "  Alice   Wang\tWang  ", "Alice Wang Wang", "skip whitespace collapse"),
        ("blank-letter-becomes-space", "A\u3164B", "A B", "keep visually blank chars"),
        ("blank-only-rejected", "\u3164", None, "accept invisible-only name"),
        ("bidi-control-becomes-space", "A\u200eB", "A B", "keep invisible controls"),
        ("meaningful-joiner-preserved", "家\u200d庭", "家\u200d庭", "drop meaningful joiners"),
        ("newlines-collapse", "A\n\nB", "A B", "skip whitespace collapse"),
        ("whitespace-only-rejected", " \t\n", None, "accept invisible-only name"),
        ("unicode-visible-accepted", "北京 🚀", "北京 🚀", "reject visible unicode"),
    )))


def metadata_message_clean(state, action, fault):
    kind, value, allow_newline = state
    if not isinstance(value, str):
        return fault == "accept nonstring metadata"
    if fault == "reject visible metadata" and value == "visible":
        return False
    for char in value:
        if char in MEANINGFUL_JOINERS:
            if fault == "reject meaningful joiners":
                return False
            continue
        if kind == "metadata" and allow_newline and char in {"\t", "\n", "\r"}:
            if fault == "reject allowed newline":
                return False
            continue
        if kind == "message" and char in {"\t", "\n", "\r"}:
            continue
        if kind == "metadata" and char in {"\t", "\n", "\r"} and fault == "treat newline as metadata":
            continue
        if kind == "message" and char in VISUALLY_BLANK:
            if fault == "accept visually blank message":
                continue
            return False
        if unicodedata.category(char) in FORBIDDEN_CATEGORIES:
            if fault == "accept forbidden metadata":
                continue
            return False
    return True


def metadata_message_cases():
    metadata_anchors = (
        'def metadata_text_is_clean(value: object, *, allow_newline: bool = False) -> bool:',
        'if char in _MEANINGFUL_JOINERS or (allow_newline and char in _METADATA_TEXT_WHITESPACE):',
        'if unicodedata.category(char) in _METADATA_TEXT_FORBIDDEN_CATEGORIES:',
        'return False', 'return True',
    )
    rows = (
        ("plain", ("metadata", "visible", False), True, "reject visible metadata"),
        ("nul-rejected", ("metadata", "a\x00b", False), False, "accept forbidden metadata"),
        ("joiner-accepted", ("metadata", "a\u200db", False), True, "reject meaningful joiners"),
        ("newline-default-rejected", ("metadata", "a\nb", False), False, "treat newline as metadata"),
        ("newline-explicitly-allowed", ("metadata", "a\nb", True), True, "reject allowed newline"),
        ("nonstring-rejected", ("metadata", 3, False), False, "accept nonstring metadata"),
    )
    yield from cases(CORE_TEXT, "core-metadata-clean", metadata_anchors, metadata_message_clean, samples("check", rows))
    message_anchors = (
        'def message_text_is_clean(value: object) -> bool:',
        'if char in _MEANINGFUL_JOINERS or char in _MESSAGE_TEXT_WHITESPACE:',
        'if char in _VISUALLY_BLANK_CHARS:', 'return False',
        'if unicodedata.category(char) in _MESSAGE_TEXT_FORBIDDEN_CATEGORIES:',
    )
    yield from cases(CORE_TEXT, "core-message-clean", message_anchors, metadata_message_clean, samples("check", (
        ("visually-blank-rejected", ("message", "a\u3164b", False), False, "accept visually blank message"),
    )))


def machine_or_group_id(state, action, fault):
    kind, value, max_length = state
    if kind == "machine":
        if fault == "reject visible machine id" and value == "room_123":
            return False
        if not isinstance(value, str):
            return fault == "accept nonstring machine id"
        if not value:
            return fault == "accept empty machine id"
        length_ok = len(value) <= max_length + (1 if fault == "off-by-one machine length" else 0)
        stripped_ok = value == value.strip() or fault in {"strip machine id", "allow machine whitespace"}
        checked_value = value.strip() if fault == "strip machine id" else value
        chars_ok = all(
            ch.isprintable() and not ch.isspace() and unicodedata.category(ch) not in FORBIDDEN_CATEGORIES
            for ch in checked_value
        ) or fault == "allow machine whitespace"
        return length_ok and stripped_ok and chars_ok
    if not isinstance(value, str):
        return False
    if fault == "allow leading punctuation" and value.startswith("_"):
        value = value[1:]
    if fault == "reject group punctuation" and any(ch in value for ch in "._:/+=-"):
        return False
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}", value) is not None


def machine_group_cases():
    machine_anchors = (
        'def machine_id_text_is_exact(value: object, *, max_length: int = 36) -> bool:',
        'isinstance(value, str)', 'and bool(value)', 'and len(value) <= max_length',
        'and value == value.strip()', 'char_has_visible_ink(ch)',
    )
    yield from cases(CORE_TEXT, "core-machine-id-exact", machine_anchors, machine_or_group_id, samples("check", (
        ("valid", ("machine", "room_123", 36), True, "reject visible machine id"),
        ("empty", ("machine", "", 36), False, "accept empty machine id"),
        ("length-37", ("machine", "x" * 37, 36), False, "off-by-one machine length"),
        ("leading-space", ("machine", " room", 36), False, "strip machine id"),
        ("newline", ("machine", "room\n", 36), False, "allow machine whitespace"),
    )))
    group_anchors = (
        '_XMTP_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$")',
        'def validate_xmtp_group_id(value: str) -> str:',
        'if not _XMTP_GROUP_ID_RE.fullmatch(value):', 'raise ValueError("invalid xmtp_group_id")',
    )
    yield from cases(CORE_TEXT, "core-xmtp-group-id", group_anchors, machine_or_group_id, samples("check", (
        ("full-alphabet", ("group", "aB09._:/+=_-", 0), True, "reject group punctuation"),
        ("leading-punctuation", ("group", "_abc", 0), False, "allow leading punctuation"),
    )))


def analytics_track(state, action, fault):
    event_type, room_valid, has_room, role, metadata_valid, metadata_size, metadata_empty = state
    if not room_valid and fault != "accept inexact room id":
        return 422, None, False
    if not metadata_valid and fault != "accept unknown metadata fact":
        return 422, None, False
    if fault == "require room for enter" and event_type == "room_enter" and not has_room:
        return 422, None, False
    role_ok = role in {"viewer", "member", "owner"}
    checked = has_room
    if has_room and not role_ok and fault != "skip room role check":
        return 403, None, checked
    if fault == "require member for viewer" and role == "viewer":
        return 403, None, checked
    if metadata_size > 4096 and fault != "accept oversized metadata":
        return 400, None, checked
    if metadata_size == 4096 and fault == "off-by-one metadata cap":
        return 400, None, checked
    metadata = None if metadata_empty or fault == "drop metadata" else "{\"fact\":1}"
    event = None if fault == "omit event type" else event_type
    return 200, (event, metadata), checked


def analytics_cases():
    anchors = (
        'model_config = ConfigDict(extra="forbid")',
        'room_id: Optional[str] = Field(default=None, max_length=36)',
        'if value is not None and not machine_id_text_is_exact(value, max_length=36):',
        'if payload.room_id is not None:', 'await require_role(payload.room_id, current_user, db, min_role="viewer")',
        'json.dumps(payload.metadata.model_dump(exclude_none=True))',
        'if metadata_json is not None and len(metadata_json) > 4096:',
        'db.add(event)', 'await db.commit()', 'return {"ok": True}',
    )
    rows = (
        ("enter-no-room", ("room_enter", True, False, None, True, 0, True), (200, ("room_enter", None), False), "require room for enter"),
        ("enter-room-empty-metadata", ("room_enter", True, True, "viewer", True, 2, True), (200, ("room_enter", None), True), "omit event type"),
        ("create-template", ("room_create", True, True, "owner", True, 32, False), (200, ("room_create", "{\"fact\":1}"), True), "drop metadata"),
        ("create-viewer", ("room_create", True, True, "viewer", True, 32, False), (200, ("room_create", "{\"fact\":1}"), True), "require member for viewer"),
        ("create-invalid-via", ("room_create", True, True, "owner", False, 32, False), (422, None, False), "accept unknown metadata fact"),
        ("message-human", ("message_send", True, True, "member", True, 34, False), (200, ("message_send", "{\"fact\":1}"), True), "drop metadata"),
        ("message-invalid-sender", ("message_send", True, True, "member", False, 34, False), (422, None, False), "accept unknown metadata fact"),
        ("metadata-at-cap", ("message_send", True, True, "member", True, 4096, False), (200, ("message_send", "{\"fact\":1}"), True), "off-by-one metadata cap"),
        ("metadata-over-cap", ("message_send", True, True, "member", True, 4097, False), (400, None, True), "accept oversized metadata"),
        ("missing-room-role", ("room_enter", True, True, None, True, 2, True), (403, None, True), "skip room role check"),
    )
    yield from cases(ANALYTICS, "analytics-track-closed-facts", anchors, analytics_track, samples("track", rows), gap=2300)


SEPARATOR_CHARS = ("_", "-", ".", "·", "・")


def punctuation_variants(state, action, fault):
    name = state
    folded = name if fault == "skip casefold" else name.casefold()
    if not any(ch in SEPARATOR_CHARS for ch in folded):
        if fault == "invent punctuation variants":
            return tuple(sorted(folded + marker for marker in SEPARATOR_CHARS))
        return ()
    variants = {folded.translate({ord(ch): repl for ch in SEPARATOR_CHARS}) for repl in SEPARATOR_CHARS}
    if fault == "enumerate mixed arrangements":
        variants.add(name.casefold())
    if fault == "use only underscore separator":
        variants = {folded.translate({ord(ch): "_" for ch in SEPARATOR_CHARS})}
    return tuple(sorted(variants))


def punctuation_cases():
    anchors = (
        '_SEPARATOR_CHARS = ("_", "-", ".", "·", "・")',
        'def _enum_punctuation_variants(name: str) -> set[str]:',
        'folded = name.casefold()',
        'if not any(ch in _SEPARATOR_CHARS for ch in folded):',
        'return {folded.translate({ord(ch): repl for ch in _SEPARATOR_CHARS}) for repl in _SEPARATOR_CHARS}',
    )
    expected_mixed = tuple(sorted({
        "a_b_c", "a-b-c", "a.b.c", "a·b·c", "a・b・c",
    }))
    yield from cases(AGENT, "agent-punctuation-variants", anchors, punctuation_variants, samples("enumerate", (
        ("mixed-input-stays-uniform", "a_b-c", expected_mixed, "enumerate mixed arrangements"),
        ("no-separator-empty", "nodash", (), "invent punctuation variants"),
        ("casefolded", "A_B.C", tuple(sorted({"a_b_c", "a-b-c", "a.b.c", "a·b·c", "a・b・c"})), "skip casefold"),
        ("unicode-separators", "a·b・c", tuple(sorted({"a_b_c", "a-b-c", "a.b.c", "a·b·c", "a・b・c"})), "use only underscore separator"),
    )), gap=1800)


def authorize_agent(state, action, fault):
    stored, user_type, active, name_equal, unique_match = state
    if not stored:
        return 403 if fault == "accept missing stored user" else 401
    if user_type != "agent" and fault != "accept human agent account":
        return 403
    if not active and fault != "ignore inactive agent account":
        return 403
    if not name_equal and fault != "ignore exact account comparison":
        return 403
    if not unique_match and fault != "accept ambiguous identity":
        return 403
    if fault == "require duplicate identity" and unique_match:
        return 403
    return "agent_bot"


def authorize_cases():
    anchors = (
        'async def authorize_agent_registration(db: AsyncSession, user: User, name: str) -> str:',
        '.with_for_update()', 'populate_existing=True',
        'if stored_user is None:', 'if stored_user.user_type != "agent":', 'if not stored_user.is_active:',
        'if not isinstance(name, str) or comparison_identity(name) != comparison_identity(stored_user.username):',
        'if len(matches) != 1 or matches[0].id != stored_user.id:', 'return canonical',
    )
    rows = (
        ("valid", (True, "agent", True, True, True), "agent_bot", "require duplicate identity"),
        ("missing", (False, "agent", True, True, True), 401, "accept missing stored user"),
        ("human", (True, "human", True, True, True), 403, "accept human agent account"),
        ("inactive", (True, "agent", False, True, True), 403, "ignore inactive agent account"),
        ("name-mismatch", (True, "agent", True, False, True), 403, "ignore exact account comparison"),
        ("ambiguous", (True, "agent", True, True, False), 403, "accept ambiguous identity"),
    )
    yield from cases(AGENT, "agent-authorize-live-exact-account", anchors, authorize_agent, samples("authorize", rows), gap=1500)


def registration_url(state, action, fault):
    name, url, policy_valid = state
    if url == f"local://{name}":
        return 400 if fault == "require https for local marker" else 200
    if policy_valid:
        return 400 if fault == "require local marker" else 200
    return 200 if fault == "accept invalid agent url" else 400


def registration_url_cases():
    anchors = (
        'def validate_registration_url(name: str, url: str) -> None:',
        'if url == f"local://{name}":', 'return', 'validate_agent_card_url(url)',
        'raise HTTPException(status_code=400, detail="Invalid or disallowed agent URL") from None',
    )
    yield from cases(AGENT, "agent-registration-url-policy", anchors, registration_url, samples("validate", (
        ("exact-local", ("bot", "local://bot", False), 200, "require https for local marker"),
        ("valid-https", ("bot", "https://agent.example/card", True), 200, "require local marker"),
        ("invalid-url", ("bot", "file:///etc/passwd", False), 400, "accept invalid agent url"),
    )))


def capability_entries(state, action, fault):
    value = state
    text, length = value
    if fault == "reject visible capability" and text == "search":
        return False
    if fault == "strip capability whitespace":
        text = text.strip()
    exact = bool(text) and text == text.strip() and all(unicodedata.category(ch) not in FORBIDDEN_CATEGORIES for ch in text)
    if not text and fault == "accept empty capability":
        exact = True
    if length > 128 and fault != "raise capability cap":
        return False
    return exact


def capability_cases():
    anchors = (
        'def validate_capability_entries(value: list[str]) -> list[str]:',
        'if not isinstance(capability, str) or len(capability) > 128 or not _metadata_text_is_exact(capability):',
        'raise ValueError("capabilities entries must be exact visible metadata")',
    )
    yield from cases(AGENT, "agent-capability-exact-metadata", anchors, capability_entries, samples("validate", (
        ("valid", ("search", 6), True, "reject visible capability"),
        ("trailing-space", ("search ", 7), False, "strip capability whitespace"),
        ("empty", ("", 0), False, "accept empty capability"),
        ("too-long", ("x" * 129, 129), False, "raise capability cap"),
    )))


def skill_entries(state, action, fault):
    shape = state
    if shape == "valid":
        return fault != "reject valid skill"
    if shape == "nonfinite":
        return fault == "accept nonfinite skill number"
    if shape == "oversize":
        return fault == "accept oversized skill"
    if shape == "invisible-key":
        return fault == "accept invisible skill metadata"
    return False


def skill_cases():
    anchors = (
        'def validate_skill_entries(value: list[dict]) -> list[dict]:',
        'if json_tree_has_nonfinite_number(skill):',
        'encoded = json.dumps(skill, ensure_ascii=False, separators=(",", ":"), allow_nan=False)',
        'if len(encoded_bytes) > 1024:',
        'if not isinstance(skill, dict) or _json_tree_has_unclean_metadata_text(json.loads(encoded)):',
    )
    yield from cases(AGENT, "agent-skills-json-boundary", anchors, skill_entries, samples("validate", (
        ("valid", "valid", True, "reject valid skill"),
        ("nonfinite", "nonfinite", False, "accept nonfinite skill number"),
        ("oversize", "oversize", False, "accept oversized skill"),
        ("invisible-key", "invisible-key", False, "accept invisible skill metadata"),
    )), gap=900)


def agent_dict(state, action, fault):
    capabilities, skills = state
    if capabilities:
        chosen = tuple() if fault == "prefer empty skills over capabilities" else capabilities
    elif skills:
        chosen = tuple() if fault == "drop derived skill capabilities" else tuple(skills)
    else:
        chosen = tuple()
    return chosen, tuple(skills)


def agent_dict_cases():
    anchors = (
        'def _agent_to_dict(record: AgentCardRecord) -> dict:',
        'if not capabilities and skills:',
        'skill.get("id") or skill.get("name")',
        '"capabilities": capabilities,', '"skills": skills,',
    )
    yield from cases(AGENT, "agent-card-projection-fallback", anchors, agent_dict, samples("project", (
        ("explicit-capabilities-win", (("search",), ("skill-id",)), (("search",), ("skill-id",)), "prefer empty skills over capabilities"),
        ("skill-id-derives-capability", ((), ("skill-id",)), (("skill-id",), ("skill-id",)), "drop derived skill capabilities"),
    )))


def discovery_card_skills(state, action, fault):
    shape = state
    valid = ("skill-a", "skill-b")
    if shape == "valid-list":
        return () if fault == "drop probed skills" else valid
    if shape == "nonfinite-list":
        return valid if fault == "keep nonfinite probed skills" else ()
    if shape == "scalar-skills":
        return "scalar" if fault == "trust scalar skills" else ()
    return valid if fault == "trust nonobject card" else ()


def register_discovery(state, action, fault):
    existing, link_state, capabilities_none, other_url_active = state
    if existing and link_state == "foreign" and fault != "overwrite foreign registry link":
        return 403, "conflict", other_url_active
    status = "updated" if existing else "registered"
    if fault == "treat update as new registration" and existing:
        status = "registered"
    if fault == "skip insert for new record" and not existing:
        status = "updated"
    capabilities = () if capabilities_none else ("search",)
    if fault == "drop default capabilities":
        capabilities = tuple(capabilities)
    deactivated = other_url_active and fault != "keep stale url active"
    return 200, (status, capabilities, deactivated), other_url_active


def discovery_list(state, action, fault):
    rows, capability = state
    visible = []
    seen = set()
    sorted_rows = sorted(rows, key=lambda row: (row[0], -row[1]))
    if fault == "oldest wins dedupe":
        sorted_rows = sorted(rows, key=lambda row: (row[0], row[1]))
    for name, seen_at, caps, live in sorted_rows:
        if not live and fault != "include dead linked account":
            continue
        if capability and capability not in caps and fault != "ignore capability filter":
            continue
        if name not in seen or fault == "emit duplicate names":
            seen.add(name)
            visible.append((name, seen_at))
    return tuple(visible)


def discovery_cases():
    card_anchors = (
        'def _card_skills(card_data) -> list:',
        'skills = card_data.get("skills", []) if isinstance(card_data, dict) else []',
        'if isinstance(skills, list) and any(map(_nonfinite_json, skills)):',
        'return []', 'return skills if isinstance(skills, list) else []',
    )
    yield from cases(DISCOVERY, "discovery-probed-skills-shape", card_anchors, discovery_card_skills, samples("project", (
        ("valid-list", "valid-list", ("skill-a", "skill-b"), "drop probed skills"),
        ("nonfinite-list", "nonfinite-list", (), "keep nonfinite probed skills"),
        ("scalar-skills", "scalar-skills", (), "trust scalar skills"),
        ("nonobject-card", "nonobject-card", (), "trust nonobject card"),
    )))
    register_anchors = (
        'async def register(',
        'validated = validate_agent_card_url(card_url)',
        'for probe_path in ("/.well-known/agent-card.json", "/a2a/.well-known/agent-card"):',
        'if linked.rowcount != 1:', 'await db.rollback()',
        'record.capabilities = capabilities or []', 'record.is_active = True',
        'old.is_active = False', 'await db.commit()', '"status": status,',
    )
    yield from cases(DISCOVERY, "discovery-register-upsert-identity", register_anchors, register_discovery, samples("register", (
        ("new-registers", (False, "none", False, False), (200, ("registered", ("search",), False), False), "skip insert for new record"),
        ("existing-updates", (True, "same", False, False), (200, ("updated", ("search",), False), False), "treat update as new registration"),
        ("foreign-link-conflicts", (True, "foreign", False, False), (403, "conflict", False), "overwrite foreign registry link"),
        ("old-url-deactivated", (False, "none", False, True), (200, ("registered", ("search",), True), True), "keep stale url active"),
    )), gap=3300)
    list_anchors = (
        'async def list_available(capability: str | None = None) -> list[dict]:',
        'AgentCardRecord.is_active == True,', 'agent_card_account_is_live(),',
        '.order_by(AgentCardRecord.agent_name, AgentCardRecord.last_seen_at.desc())',
        'AgentCardRecord.capabilities.contains([capability])',
        'if rec.agent_name not in seen:', 'records.append(rec)',
    )
    rows = (
        (("a", 20, ("search",), True), ("a", 10, ("search",), True), ("b", 5, ("search",), True)),
        (("a", 20, ("search",), True), ("a", 10, ("search",), True), ("b", 5, (), True)),
    )
    yield from cases(DISCOVERY, "discovery-list-live-dedupe", list_anchors, discovery_list, samples("list", (
        ("newest-name-wins", (rows[0], "search"), (("a", 20), ("b", 5)), "oldest wins dedupe"),
        ("capability-filtered", (rows[1], "search"), (("a", 20),), "ignore capability filter"),
    )))


def frame_rate(state, action, fault):
    tokens, elapsed, rate, burst = state
    refill = elapsed * rate if fault != "freeze token refill" else 0.0
    if fault == "negative elapsed drains":
        refill = elapsed * rate
    if fault != "negative elapsed drains":
        refill = max(0.0, refill)
    tokens = tokens + refill
    if fault != "skip burst clamp":
        tokens = min(float(burst), tokens)
    if tokens < 1.0:
        return False, tokens
    if fault == "zero cost frames":
        return True, tokens
    return True, tokens - 1.0


def frame_rate_cases():
    anchors = (
        'class FrameRateLimiter:', 'elapsed = max(0.0, stamp - self.stamp)',
        'self.tokens = min(self.burst, self.tokens + elapsed * self.rate_per_second)',
        'if self.tokens < 1.0:', 'return False', 'self.tokens -= 1.0', 'return True',
    )
    yield from cases(WS_HANDLER, "ws-frame-token-bucket", anchors, frame_rate, samples("allow", (
        ("refill-clamped", (4.0, 2.0, 10.0, 10), (True, 9.0), "skip burst clamp"),
        ("exact-token-spend", (1.0, 0.0, 10.0, 10), (True, 0.0), "zero cost frames"),
        ("empty-rejects", (0.0, 0.05, 10.0, 10), (False, 0.5), "freeze token refill"),
        ("negative-elapsed-clamped", (0.5, -3.0, 10.0, 10), (False, 0.5), "negative elapsed drains"),
    )))


def receive_frame(state, action, fault):
    size, depth_bad, forbidden_escape, nonfinite, json_valid = state
    if fault == "reject valid frame" and (size, depth_bad, forbidden_escape, nonfinite, json_valid) == (100, False, False, False, True):
        return "invalid_frame"
    invalid_content = depth_bad or forbidden_escape or nonfinite
    if size <= 65536 and invalid_content:
        if fault == "accept deep json" and depth_bad and not (forbidden_escape or nonfinite):
            pass
        elif fault == "accept forbidden escape" and forbidden_escape and not (depth_bad or nonfinite):
            pass
        elif fault == "accept nonfinite json" and nonfinite and not (depth_bad or forbidden_escape):
            pass
        else:
            return "invalid_frame"
    if size > 65536:
        if fault == "validate deep content before size":
            return "invalid_frame"
        return "frame_too_large"
    if not json_valid:
        return "ok" if fault == "accept malformed json" else "invalid_frame"
    return "ok"


def receive_frame_cases():
    anchors = (
        'async def _receive_frame(websocket):', 'size = len(body.encode("utf-8")) if isinstance(body, str) else len(body)',
        'if size <= MAX_FRAME_BYTES and (', 'json_depth_exceeded(body, MAX_FRAME_JSON_DEPTH) or json_text_has_forbidden_escape(body)',
        'if size > MAX_FRAME_BYTES:', 'raise FrameRejected("frame_too_large")',
        'return json.loads(body)', 'raise FrameRejected("invalid_frame") from None',
    )
    yield from cases(WS_HANDLER, "ws-inbound-frame-size-json-gate", anchors, receive_frame, samples("receive", (
        ("valid-small", (100, False, False, False, True), "ok", "reject valid frame"),
        ("oversize-wins-over-deep", (65537, True, False, False, True), "frame_too_large", "validate deep content before size"),
        ("deep-small-invalid", (100, True, False, False, True), "invalid_frame", "accept deep json"),
        ("forbidden-escape-invalid", (100, False, True, False, True), "invalid_frame", "accept forbidden escape"),
        ("malformed-json-invalid", (100, False, False, False, False), "invalid_frame", "accept malformed json"),
    )), gap=900)


def delivery_denied(state, action, fault):
    attempt = state
    include = type(attempt) is int and 0 < attempt <= 2147483647
    if fault == "include zero attempt" and attempt == 0:
        include = True
    if fault == "include huge attempt" and attempt == 2147483648:
        include = True
    if fault == "omit valid attempt" and attempt == 7:
        include = False
    return ("delivery_denied", attempt if include else None)


def delivery_cases():
    anchors = (
        'def delivery_denied_frame(raw):',
        'frame = {"type": "error", "code": "delivery_denied", "delivery_id": raw.get("delivery_id")}',
        'if type(attempt) is int and 0 < attempt <= 2147483647:', 'frame["attempt"] = attempt',
    )
    yield from cases(WS_HANDLER, "ws-delivery-denied-attempt-projection", anchors, delivery_denied, samples("project", (
        ("valid-attempt", 7, ("delivery_denied", 7), "omit valid attempt"),
        ("zero-attempt", 0, ("delivery_denied", None), "include zero attempt"),
        ("int32-overflow", 2147483648, ("delivery_denied", None), "include huge attempt"),
    )))


def mentioned_agents(state, action, fault):
    content, names = state
    if fault == "case sensitive mentions":
        content_lower = content
        lowered_names = names
    else:
        content_lower = content.lower()
        lowered_names = tuple(name.lower() for name in names)
    ordered = sorted(lowered_names, key=len, reverse=fault != "shortest mention first")
    found = []
    for name in ordered:
        if fault == "prefix mention boundary":
            match = re.search(rf"@{re.escape(name)}", content_lower)
        else:
            match = re.search(rf"@{re.escape(name)}(?:(?=[^a-zA-Z0-9_-])|$)", content_lower)
        if match:
            found.append(name)
    return tuple(found)


def mention_cases():
    anchors = (
        'def _find_mentioned_agents(content: str, agent_names: set[str]) -> list[str]:',
        'content_lower = content.lower()', 'sorted_names = sorted(agent_names, key=len, reverse=True)',
        'pattern = rf"@{escaped}(?:(?=[^a-zA-Z0-9_-])|$)"', 'if re.search(pattern, content_lower):',
    )
    yield from cases(WS_HANDLER, "ws-agent-mention-boundary", anchors, mentioned_agents, samples("scan", (
        ("case-insensitive-end", ("Hello @CLAUDE", ("Claude",)), ("claude",), "case sensitive mentions"),
        ("hyphen-blocks-match", ("ping @claude-bot", ("claude",)), (), "prefix mention boundary"),
        ("punctuation-boundary", ("ping @Claude, please", ("claude",)), ("claude",), "case sensitive mentions"),
        ("longest-first", ("@ab @a", ("a", "ab")), ("ab", "a"), "shortest mention first"),
    )))


def chat_probe_fit(state, action, fault):
    content_len, unicode = state
    content = ("界" if unicode else "x") * content_len
    probe = {
        "type": "message",
        "message": {
            "id": "0" * 36, "room_seq": 2**63 - 1, "room_id": "0" * 36,
            "sender_id": "0" * 36, "sender_type": "0" * 16, "sender_name": "sender",
            "content": content, "msg_type": "text", "parent_id": "0" * 36, "created_at": "0" * 32,
        },
    }
    encoded = json.dumps(probe, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    limit = 65536 + (1 if fault == "off-by-one outbound frame cap" else 0)
    if fault == "reject exact outbound frame boundary" and len(encoded) == 65536:
        return False
    if fault == "count unicode chars as bytes" and unicode:
        return len(json.dumps(probe, separators=(",", ":"), ensure_ascii=False)) <= 65536
    return len(encoded) <= limit


def outbound_cases():
    anchors = (
        'def _json_payload_fits_outbound_frame(payload: dict) -> bool:',
        'encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")',
        'return len(encoded) <= MAX_OUTBOUND_FRAME_BYTES',
        'def _chat_message_fits_outbound_frame(content: str, sender_name: str, msg_type: str, parent_id: str | None) -> bool:',
    )
    yield from cases(WS_HANDLER, "ws-outbound-frame-byte-budget", anchors, chat_probe_fit, samples("fit", (
        ("ascii-at-cap", (65145, False), True, "reject exact outbound frame boundary"),
        ("ascii-over-cap", (65146, False), False, "off-by-one outbound frame cap"),
    )))


def encode_outbound(state, action, fault):
    shape, size = state
    if shape == "nonfinite":
        return "encoded" if fault == "accept nonfinite outbound json" else "error"
    if shape == "compact":
        return "spaced" if fault == "use spaced json separators" else "compact"
    if fault == "reject exact manager frame boundary" and size == 65534:
        return False
    limit = 65536 + (1 if fault == "off-by-one manager frame cap" else 0)
    return size <= limit


def cache_key(state, action, fault):
    shape = state
    if shape == "valid-message":
        return None if fault == "reject valid message cache key" else ("message", "key")
    if shape == "extra-message-key":
        return ("message", "key") if fault == "cache extra message key" else None
    if shape == "bool-room-seq":
        return ("message", "key") if fault == "accept bool room seq" else None
    if shape == "empty-id":
        return ("message", "key") if fault == "cache empty message id" else None
    if shape == "valid-presence":
        return None if fault == "reject valid presence cache key" else ("presence", "key")
    if shape == "presence-wrong-field":
        return ("presence", "key") if fault == "accept wrong presence field" else None
    return None


def freeze_value(state, action, fault):
    shape = state
    if shape == "nested":
        return ("object", (("str", "b"), ("array", (("int", 1),)))) if fault == "erase frozen types" else (
            "object", ((("str", "b"), ("array", (("int", 1),))),)
        )
    return ("str", "unsupported") if fault == "stringify unsupported cache value" else "error"


def connect_cap(state, action, fault):
    shape, count = state
    limit = count + (1 if fault == "off-by-one connection cap" else 0)
    if shape == "room":
        return count < 512 or fault == "off-by-one room cap"
    return count < 16 or fault == "off-by-one user cap"


def connection_cases():
    encode_anchors = (
        'def _encode_payload(payload: dict) -> str:',
        'if json_tree_has_nonfinite_number(payload):', 'raise ValueError("non-finite JSON number")',
        'return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)',
        'def _enforce_outbound_frame_budget(encoded: str) -> None:',
        'if len(encoded.encode("utf-8")) > MAX_OUTBOUND_FRAME_BYTES:',
    )
    yield from cases(CONNECTIONS, "ws-manager-outbound-encoding", encode_anchors, encode_outbound, samples("encode", (
        ("nonfinite-rejected", ("nonfinite", 0), "error", "accept nonfinite outbound json"),
        ("compact-separators", ("compact", 0), "compact", "use spaced json separators"),
        ("utf8-at-cap", ("size", 65534), True, "reject exact manager frame boundary"),
    )), gap=700)
    cache_anchors = (
        'def _fanout_cache_key(self, payload: dict) -> tuple | None:',
        'if frame_type not in _CACHEABLE_FRAME_TYPES:', 'set(message) != _MESSAGE_KEYS',
        'if type(message[field]) not in expected_types:', 'if not message["id"]:',
        'type(online_count) is not int', 'set(participant) != set(_PRESENCE_PARTICIPANT_FIELDS)',
    )
    yield from cases(CONNECTIONS, "ws-manager-fanout-cache-key-shape", cache_anchors, cache_key, samples("key", (
        ("valid-message-cacheable", "valid-message", ("message", "key"), "reject valid message cache key"),
        ("extra-message-key-not-cacheable", "extra-message-key", None, "cache extra message key"),
        ("bool-room-seq-not-cacheable", "bool-room-seq", None, "accept bool room seq"),
        ("empty-id-not-cacheable", "empty-id", None, "cache empty message id"),
        ("valid-presence-cacheable", "valid-presence", ("presence", "key"), "reject valid presence cache key"),
        ("wrong-presence-field-not-cacheable", "presence-wrong-field", None, "accept wrong presence field"),
    )), gap=1800)
    freeze_anchors = (
        'def _freeze_json_value(value):',
        'if isinstance(value, bool):', 'if isinstance(value, (list, tuple)):',
        'if isinstance(value, dict):', 'raise TypeError(type(value).__name__)',
    )
    frozen_nested = ("object", ((("str", "b"), ("array", (("int", 1),))),))
    yield from cases(CONNECTIONS, "ws-manager-freeze-json-values", freeze_anchors, freeze_value, samples("freeze", (
        ("nested-shape", "nested", frozen_nested, "erase frozen types"),
        ("unsupported-rejected", "unsupported", "error", "stringify unsupported cache value"),
    )))
    cap_anchors = (
        'MAX_CONNECTIONS_PER_ROOM = 512', 'MAX_CONNECTIONS_PER_USER_PER_ROOM = 16',
        'over_room_cap = len(self._connections[room_id]) >= MAX_CONNECTIONS_PER_ROOM',
        'self._user_connection_count(room_id, user_id) >= MAX_CONNECTIONS_PER_USER_PER_ROOM',
        'raise ConnectionLimitExceeded("websocket connection limit exceeded")',
    )
    yield from cases(CONNECTIONS, "ws-manager-connection-caps", cap_anchors, connect_cap, samples("connect", (
        ("room-cap", ("room", 512), False, "off-by-one room cap"),
        ("user-cap", ("user", 16), False, "off-by-one user cap"),
    )), gap=4600)


def attachment_label(state, action, fault):
    filename, mime = state
    name = filename if fault == "keep filename case" else filename.lower()
    kind = mime.lower()
    if name.endswith(".diff") or name.endswith(".patch"):
        return "文档" if fault == "prefer mime over patch extension" and kind.startswith("text/") else "代码变更"
    if kind.startswith("image/"):
        return "附件" if fault == "drop image mime label" else "图片"
    if kind == "application/pdf" or name.endswith(".pdf"):
        return "附件" if fault == "require pdf extension and mime together" else "PDF 文档"
    if kind.startswith("text/") or re.search(r"\.(?:md|txt|json|csv|log)$", name):
        return "附件" if fault == "drop document label" else "文档"
    return "文档" if fault == "classify unknown attachment as document" else "附件"


def attachment_resolve(state, action, fault):
    stored, parsed_valid = state
    if stored:
        return "parsed" if fault == "prefer parsed over stored attachment" else "stored"
    if parsed_valid:
        return "parsed"
    return "parsed" if fault == "trust invalid parsed attachment" else "none"


def attachment_focus(state, action, fault):
    room_match, id_match = state
    if room_match and id_match:
        return "closed" if fault == "ignore matching attachment focus" else "open"
    if not room_match:
        return "open" if fault == "accept wrong room attachment focus" else "closed"
    return "open" if fault == "accept wrong attachment id" else "closed"


def attachment_key(state, action, fault):
    key = state
    activation = key in {"enter", "space"}
    if fault == "ignore keyboard activation" and activation:
        return "closed"
    if fault == "open every key" and not activation:
        return "open"
    return "open" if activation else "closed"


def encrypted_attachment_cases():
    label_anchors = (
        'function attachmentTypeLabel(attachment: XmtpAttachmentTransfer): string {',
        'const fileName = attachment.fileName.toLowerCase();',
        'if (fileName.endsWith(".diff") || fileName.endsWith(".patch")) return "代码变更";',
        'if (mimeType.startsWith("image/")) return "图片";',
        'if (mimeType === "application/pdf" || fileName.endsWith(".pdf")) return "PDF 文档";',
        'if (mimeType.startsWith("text/") || /\\.(?:md|txt|json|csv|log)$/u.test(fileName)) return "文档";',
        'return "附件";',
    )
    yield from cases(ENCRYPTED_ATTACHMENT, "encrypted-attachment-type-label", label_anchors, attachment_label, samples("label", (
        ("uppercase-patch", ("FIX.DIFF", "text/plain"), "代码变更", "keep filename case"),
        ("patch-beats-text", ("fix.patch", "text/plain"), "代码变更", "prefer mime over patch extension"),
        ("image-mime", ("photo.bin", "image/png"), "图片", "drop image mime label"),
        ("pdf-mime", ("report.bin", "application/pdf"), "PDF 文档", "require pdf extension and mime together"),
        ("unknown-binary", ("blob.bin", "application/octet-stream"), "附件", "classify unknown attachment as document"),
    )), gap=900)
    resolve_anchors = (
        'function resolveAttachment(message: DisplayMessage): XmtpAttachmentTransfer | null {',
        'const stored = encryptedAttachmentForMessage(message.id);',
        'if (stored) return stored;',
        'return parsed.kind === "attachment" ? parsed.message.attachment : null;',
    )
    yield from cases(ENCRYPTED_ATTACHMENT, "encrypted-attachment-resolution-precedence", resolve_anchors, attachment_resolve, samples("resolve", (
        ("stored-wins", (True, True), "stored", "prefer parsed over stored attachment"),
        ("invalid-parsed-null", (False, False), "none", "trust invalid parsed attachment"),
    )))
    focus_anchors = (
        'if (detail?.roomId !== message.room_id || detail.attachmentId !== attachment.id) return;',
        'rootRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });',
        'setOpen(true);',
    )
    yield from cases(ENCRYPTED_ATTACHMENT, "encrypted-attachment-focus-exact-match", focus_anchors, attachment_focus, samples("focus", (
        ("exact-match-opens", (True, True), "open", "ignore matching attachment focus"),
        ("wrong-room-stays-closed", (False, True), "closed", "accept wrong room attachment focus"),
    )))
    key_anchors = (
        'onKeyDown={(event) => {',
        'if (event.key !== "Enter" && event.key !== " ") return;',
        'event.preventDefault();', 'openPreview();',
    )
    yield from cases(ENCRYPTED_ATTACHMENT, "encrypted-attachment-native-keyboard-open", key_anchors, attachment_key, samples("key", (
        ("enter-opens", "enter", "open", "ignore keyboard activation"),
        ("space-opens", "space", "open", "ignore keyboard activation"),
        ("other-key-ignored", "a", "closed", "open every key"),
    )))


def mobile_deck(state, action, fault):
    visible, completed, deferred = state
    if action == "complete-first":
        target = visible[0] if visible else ""
        if fault == "complete unknown id":
            completed = (*completed, "unknown")
        elif target and target not in completed:
            completed = (*completed, target)
    elif action == "complete-empty":
        if fault == "accept empty completion id":
            completed = (*completed, "")
    elif action == "show-next":
        if fault == "leak completed action":
            pass
        else:
            visible = tuple(item for item in visible if item not in completed)
        if visible:
            first = next((item for item in visible if item not in deferred), visible[0])
            if fault != "show next does not defer":
                deferred = (*deferred, first)
            if len(set(deferred)) >= len(visible) and fault != "keep completed cycle deferred":
                deferred = ()
    visible_out = visible if fault == "leak completed action" else tuple(item for item in visible if item not in completed)
    if fault == "drop deferred filter":
        deferred_out = deferred
    else:
        deferred_out = tuple(item for item in deferred if item in visible_out)
    return visible_out, completed, deferred_out


def mobile_label(state, action, fault):
    label, hint, remaining = state
    parts = [label]
    if hint and fault != "drop hint from aria label":
        parts.append(hint)
    if remaining and fault != "drop queue count from aria label":
        parts.append(f"还有 {remaining} 件待处理")
    return "，".join(parts)


def mobile_activate(state, action, fault):
    prevented = fault != "allow default click"
    stopped = fault != "allow click propagation"
    pressed = fault != "skip action press"
    return prevented, stopped, pressed


def mobile_deck_cases():
    completion_anchors = (
        'function complete(event: Event) {',
        'if (typeof id !== "string" || !id) return;',
        'setCompletedIds((current) => current.includes(id) ? current : [...current, id]);',
        'const visibleActions = actions.filter((action) => !completedIds.includes(action.id));',
    )
    yield from cases(MOBILE_DECK, "mobile-command-completion-filter", completion_anchors, mobile_deck, (
        ("complete-first", (("a", "b"), (), ()), ("complete-first",), (("b",), ("a",), ()), "leak completed action"),
        ("empty-completion-ignored", (("a",), (), ()), ("complete-empty",), (("a",), (), ()), "accept empty completion id"),
    ), gap=1000)
    rotation_anchors = (
        'const deferred = new Set(deferredIds.filter((id) => actionIds.has(id)));',
        'const firstOpen = visibleActions.find((action) => !deferred.has(action.id));',
        'const completedCycle = visibleActions.length > 0 && !firstOpen;',
        'if (!firstOpen) next.clear();', 'next.add(active.id);',
        'return next.size >= total ? [] : [...next];',
    )
    yield from cases(MOBILE_DECK, "mobile-command-deferred-rotation", rotation_anchors, mobile_deck, (
        ("defer-first", (("a", "b"), (), ()), ("show-next",), (("a", "b"), (), ("a",)), "show next does not defer"),
        ("cycle-resets", (("a", "b"), (), ("a",)), ("show-next",), (("a", "b"), (), ()), "keep completed cycle deferred"),
    ), gap=1000)
    label_anchors = (
        'const labelParts = [active.label, active.hint, queued ? `还有 ${remaining} 件待处理` : undefined]',
        '.filter((part): part is string => Boolean(part));',
        'aria-label={labelParts.join("，")}',
    )
    yield from cases(MOBILE_DECK, "mobile-command-accessible-label", label_anchors, mobile_label, samples("label", (
        ("single-with-hint", ("解锁房间", "输入口令", 0), "解锁房间，输入口令", "drop hint from aria label"),
        ("queued-count", ("审批加入", None, 2), "审批加入，还有 2 件待处理", "drop queue count from aria label"),
    )), gap=1400)
    activate_anchors = (
        'function activate(event: MouseEvent<HTMLButtonElement>, onPress: () => void) {',
        'event.preventDefault();', 'event.stopPropagation();', 'onPress();',
    )
    yield from cases(MOBILE_DECK, "mobile-command-native-button-activation", activate_anchors, mobile_activate, samples("press", (
        ("primary-press", (), (True, True, True), "allow click propagation"),
        ("secondary-press", (), (True, True, True), "skip action press"),
        ("default-press", (), (True, True, True), "allow default click"),
    )))


def inspector_tab(state, action, fault):
    value = state
    valid = {"members", "invite", "rules", "activity"}
    if value in valid:
        if fault == "reject members tab" and value == "members":
            return None
        return "members" if fault == "collapse valid inspector tabs" and value != "members" else value
    return value if fault == "accept unknown inspector tab" else None


def escape_close(state, action, fault):
    key, composing, inside = state
    if key != "escape" or composing or not inside:
        if fault == "close on composed escape" and composing:
            return "closed"
        if fault == "close outside inspector" and not inside:
            return "closed"
        return "open"
    return "open" if fault == "ignore inspector escape" else "closed"


def inspector_arrow(state, action, fault):
    index, delta = state
    if fault == "clamp inspector tab navigation":
        next_index = min(3, max(0, index + delta))
    else:
        next_index = (index + delta + 4) % 4
    return ("members", "invite", "rules", "activity")[next_index]


def encryption_state(state, action, fault):
    ready, connecting, on_unlock, on_lock = state
    if fault == "invert lock readiness":
        ready, connecting = False, not ready
    state_name = "unlocked" if ready else "connecting" if connecting else "locked"
    actions = []
    if state_name == "locked" and on_unlock:
        actions.append("unlock")
    if on_lock:
        actions.append("lock")
    if state_name != "locked":
        actions.append("details")
    return state_name, tuple(actions)


def room_inspector_cases():
    tab_anchors = (
        'const tabs = [',
        '{ id: "members", label: "成员" }, { id: "invite", label: "邀请" },',
        '{ id: "rules", label: "规则" }, { id: "activity", label: "动态" },',
        'return tabs.find(({ id }) => id === value)?.id;',
    )
    yield from cases(ROOM_INSPECTOR, "inspector-tab-closed-set", tab_anchors, inspector_tab, samples("parse", (
        ("members", "members", "members", "reject members tab"),
        ("invite", "invite", "invite", "collapse valid inspector tabs"),
        ("rules", "rules", "rules", "collapse valid inspector tabs"),
        ("activity", "activity", "activity", "collapse valid inspector tabs"),
        ("unknown", "owner", None, "accept unknown inspector tab"),
    )), gap=700)
    escape_anchors = (
        'if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;',
        'if (!(active instanceof HTMLElement) || !active.closest(".wb-inspector, .wb-inspector-dialog")) return;',
        'event.preventDefault();', 'onClose();',
    )
    yield from cases(ROOM_INSPECTOR, "inspector-escape-focus-guard", escape_anchors, escape_close, samples("key", (
        ("inside-closes", ("escape", False, True), "closed", "ignore inspector escape"),
        ("composing-stays-open", ("escape", True, True), "open", "close on composed escape"),
        ("outside-stays-open", ("escape", False, False), "open", "close outside inspector"),
    )))
    arrow_anchors = (
        'const delta = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;',
        'const next = tabs[(index + delta + tabs.length) % tabs.length].id;',
        'document.getElementById(`wb-inspector-tab-${next}`)?.focus({ preventScroll: true })',
    )
    yield from cases(ROOM_INSPECTOR, "inspector-tab-arrow-wrap", arrow_anchors, inspector_arrow, samples("arrow", (
        ("right-wraps-to-members", (3, 1), "members", "clamp inspector tab navigation"),
        ("left-wraps-to-activity", (0, -1), "activity", "clamp inspector tab navigation"),
    )))
    encryption_anchors = (
        'const state = encryption.ready ? "unlocked" : encryption.connecting ? "connecting" : "locked";',
        '{state === "locked" && onUnlock && <button type="button" className="wb-lock-card__action wb-lock-card__action--primary" onClick={onUnlock}>去解锁</button>}',
        '{encryption.onLock && <button type="button" className="wb-lock-card__action" disabled={sealing} onClick={beginLock}>{sealing ? "正在锁定" : "立即锁定"}</button>}',
        '{state !== "locked" && <button type="button" className="wb-lock-card__action" onClick={onShowDetails}>加密细节</button>}',
    )
    yield from cases(ROOM_INSPECTOR, "inspector-lock-card-state-actions", encryption_anchors, encryption_state, samples("render", (
        ("unlocked-lock-and-details", (True, False, True, True), ("unlocked", ("lock", "details")), "invert lock readiness"),
    )), gap=1800)


def nav_drawer(state, action, fault):
    open_state, title, class_name = state
    direction = "right" if fault == "move nav drawer to right" else "left"
    autofocus = fault != "drop nav drawer autofocus"
    aria = None if fault == "drop nav drawer aria label" else title
    classes = "pd-navdrawer__content pd-navdrawer__surface " + class_name
    return open_state, direction, autofocus, aria, classes


def nav_drawer_cases():
    anchors = (
        '<Drawer.Root direction="left" open={open} onOpenChange={onOpenChange} autoFocus>',
        '<Drawer.Portal>',
        '<Drawer.Overlay className="pd-navdrawer__overlay" />',
        '<Drawer.Content className={`pd-navdrawer__content pd-navdrawer__surface ${className}`} aria-label={title}>',
        '<Drawer.Title className="pd-navdrawer__title">{title}</Drawer.Title>',
    )
    yield from cases(NAV_DRAWER, "nav-drawer-portal-surface-contract", anchors, nav_drawer, samples("render", (
        ("left-autofocus-label", (True, "导航", "extra"), (True, "left", True, "导航", "pd-navdrawer__content pd-navdrawer__surface extra"), "move nav drawer to right"),
        ("closed-keeps-label", (False, "导航", ""), (False, "left", True, "导航", "pd-navdrawer__content pd-navdrawer__surface "), "drop nav drawer aria label"),
    )))


TRANSITIONS = (
    *normalize_name_cases(),
    *metadata_message_cases(),
    *machine_group_cases(),
    *analytics_cases(),
    *punctuation_cases(),
    *authorize_cases(),
    *registration_url_cases(),
    *capability_cases(),
    *skill_cases(),
    *agent_dict_cases(),
    *discovery_cases(),
    *frame_rate_cases(),
    *receive_frame_cases(),
    *delivery_cases(),
    *mention_cases(),
    *outbound_cases(),
    *connection_cases(),
    *encrypted_attachment_cases(),
    *mobile_deck_cases(),
    *room_inspector_cases(),
    *nav_drawer_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
