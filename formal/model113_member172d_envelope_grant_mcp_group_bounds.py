"""Member wire, approval, and group boundaries from Wave 172D."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
import re
from unicodedata import category
from urllib.parse import quote, unquote

from model67util import SourceCase, TransitionCase

MODEL = "wave176a-member172d-envelope-grant-mcp-group"
MEMBER = "workers/xmtp-member/src/"
ENVELOPE = MEMBER + "envelope.ts"
GRANT = MEMBER + "grant.ts"
MCP = MEMBER + "mcp.ts"
MEMBERS = MEMBER + "groupMembers.ts"
PLAN = MEMBER + "groupPlan.ts"
INVITE = MEMBER + "inviteRegistration.ts"

GRANT_KEYS = frozenset({
    "grant_id", "owner", "audience", "request_id", "scope", "constraints",
    "payload_hash", "expires_at", "max_uses",
})
RANGE_KEYS = frozenset({"date_from", "date_to"})
APPROVAL_KEYS = frozenset({"id", "roomId", "text", "expiresAt"})
ADDRESS = re.compile(r"0x[0-9a-f]{40}")
HASH = re.compile(r"[0-9a-f]{64}")


def case(name, path, fragments, initial, expected, transition, mutation, *, actions=("evaluate",)):
    def step(state, action, broken):
        return transition(state, action, mutation if broken else "")

    source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap=2400)
    return TransitionCase(path, source, initial, actions, step, expected)


@dataclass(frozen=True)
class OwnKeys:
    enumerable: frozenset[str]
    inherited: frozenset[str] = frozenset()
    nonenumerable: frozenset[str] = frozenset()

    def matches(self, expected, mutation):
        own = self.enumerable | self.nonenumerable
        if mutation == "require enumerable keys":
            return self.enumerable == expected
        visible = own | self.inherited if mutation == "count inherited key" else own
        if mutation == "ignore missing key":
            return self.enumerable <= expected
        if mutation == "ignore extra key":
            return expected <= own
        return len(self.enumerable) == len(expected) and expected <= visible


@dataclass(frozen=True)
class GrantShape:
    keys: OwnKeys = OwnKeys(GRANT_KEYS)
    range_keys: OwnKeys = OwnKeys(RANGE_KEYS)
    start: str = ""
    end: str = ""
    digest: str = "a" * 64
    uses: int = 1


def grant_shape(state, action, mutation):
    reason = "malformed" if action == "verify" else "discard"
    if not state.keys.matches(GRANT_KEYS, mutation) or not state.range_keys.matches(RANGE_KEYS, mutation):
        return reason
    if state.start or state.end:
        try:
            if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", bound) for bound in (state.start, state.end)):
                raise ValueError
            start, end = date.fromisoformat(state.start), date.fromisoformat(state.end)
        except ValueError:
            if mutation != "accept invalid range":
                return reason
        else:
            if start > end and mutation != "accept reversed range":
                return reason
    if not HASH.fullmatch(state.digest) and mutation != "skip hash syntax":
        return reason
    if (type(state.uses) is not int or state.uses != 1) and mutation != "skip single-use guard":
        return reason
    if mutation == "reject empty range" and not state.start and not state.end:
        return reason
    return "verify signature prerequisites" if action == "verify" else "accept grant shape"


def exact_keys(state, _, mutation):
    keys, required = state
    return keys.matches(required, mutation)


def grant_cases():
    exact = ("export function hasExactKeys(", "Object.keys(value).length === keys.length",
             "Object.prototype.hasOwnProperty.call(value, key)")
    for label, required in (("grant", GRANT_KEYS), ("constraints", RANGE_KEYS)):
        for key in sorted(required):
            yield case(f"wire-{label}-exact-keys-require-{key}", ENVELOPE, exact,
                       (OwnKeys(required - {key}), required), False, exact_keys, "ignore missing key")
    for name, keys, expected, mutation in (
        ("inherited-required-key", OwnKeys((GRANT_KEYS - {"owner"}) | {"extra"}, frozenset({"owner"})),
         False, "count inherited key"),
        ("nonenumerable-own-key", OwnKeys((GRANT_KEYS - {"owner"}) | {"extra"}, nonenumerable=frozenset({"owner"})),
         True, "require enumerable keys"),
    ):
        yield case(f"wire-grant-{name}", ENVELOPE, exact, (keys, GRANT_KEYS), expected, exact_keys, mutation)
    for entry, path, fragments in (
        ("disclosure", ENVELOPE, ('case "disclosure":', "if (!isWireGrant(raw.grant)) return null;",
                                  "if (!isDisclosurePayload(raw.payload, raw.grant.scope)) return null;")),
        ("action_result", ENVELOPE, ('case "action_result":', "if (!isWireGrant(raw.grant)) return null;",
                                     "GRANT_PAYLOAD_HASH_RE.test(raw.params_hash)")),
        ("verify", GRANT, ("function isGrant(", "isWireGrant(value) &&",
                          'if (!isGrant(input.grant)) return { ok: false, reason: "malformed" };')),
    ):
        failure = "malformed" if entry == "verify" else "discard"
        for name, state, mutation in (
            ("extra-grant-key", GrantShape(keys=OwnKeys(GRANT_KEYS | {"extra"})), "ignore extra key"),
            ("extra-range-key", GrantShape(range_keys=OwnKeys(RANGE_KEYS | {"extra"})), "ignore extra key"),
        ):
            yield case(f"{entry}-rejects-{name}", path, fragments, state, failure,
                       grant_shape, mutation, actions=(entry,))
    for name, state, expected, mutation, guard in (
        ("empty-pair", GrantShape(), "accept grant shape", "reject empty range", "isEmptyGrantRange(grant.constraints)"),
        ("half-empty", GrantShape(start="2026-01-01"), "discard", "accept invalid range", "isEmptyGrantRange(grant.constraints)"),
        ("invalid-day", GrantShape(start="2026-02-30", end="2026-03-01"), "discard", "accept invalid range", "isDateRange(grant.constraints)"),
        ("reversed-range", GrantShape(start="2026-02-02", end="2026-02-01"), "discard", "accept reversed range", "isDateRange(grant.constraints)"),
        ("zero-uses", GrantShape(uses=0), "discard", "skip single-use guard", "grant.max_uses === 1"),
        ("multiple-uses", GrantShape(uses=2), "discard", "skip single-use guard", "grant.max_uses === 1"),
        ("boolean-uses", GrantShape(uses=True), "discard", "skip single-use guard", "grant.max_uses === 1"),
        ("short-hash", GrantShape(digest="a" * 63), "discard", "skip hash syntax", "GRANT_PAYLOAD_HASH_RE.test(grant.payload_hash)"),
        ("uppercase-hash", GrantShape(digest="A" * 64), "discard", "skip hash syntax", "GRANT_PAYLOAD_HASH_RE.test(grant.payload_hash)"),
    ):
        yield case(f"wire-grant-{name}", ENVELOPE, ("export function isWireGrant(", guard),
                   state, expected, grant_shape, mutation)


def action_result_hash(digest, _, mutation):
    return isinstance(digest, str) and bool(digest) and (
        bool(HASH.fullmatch(digest)) or mutation == "allow other short strings")


def wire_params(state, _, mutation):
    wire_projection, wire, serialized_bytes, bounded_shape = state
    if wire == "failed":
        return "raw input" if mutation == "use unserialized object" else "bad_params"
    if wire != "object" and mutation != "check only original shape":
        return "bad_params"
    if serialized_bytes > 8192 and mutation != "ignore wire byte budget":
        return "bad_params"
    if not bounded_shape and mutation != "ignore wire shape budget":
        return "bad_params"
    return "raw input" if mutation == "use unserialized object" else wire_projection


def envelope_cases():
    for name, value in (("short", "0" * 63), ("long", "0" * 65), ("uppercase", "A" * 64),
                        ("nonhex", "g" * 64)):
        yield case(f"action-result-rejects-{name}-params-hash", ENVELOPE,
                   ('case "action_result":', "GRANT_PAYLOAD_HASH_RE.test(raw.params_hash)"),
                   value, False, action_result_hash, "allow other short strings")
    for name, state, expected, mutation in (
        ("serialization-fails", (None, "failed", 0, True), "bad_params", "use unserialized object"),
        ("wire-array", ((), "array", 2, True), "bad_params", "check only original shape"),
        ("wire-scalar", (3, "scalar", 1, True), "bad_params", "check only original shape"),
        ("wire-over-bytes", ((), "object", 8193, True), "bad_params", "ignore wire byte budget"),
        ("wire-over-shape", ((), "object", 100, False), "bad_params", "ignore wire shape budget"),
        ("wire-snapshot-at-cap", (("retained",), "object", 8192, True), ("retained",), "use unserialized object"),
    ):
        yield case(f"action-request-{name}", ENVELOPE,
                   ("function jsonWireValue(", "JSON.stringify(value)", "JSON.parse(text)",
                    "function wireJsonParams(", "MAX_PARAM_BYTES || !paramsShapeOk(wire.value)", "return wire.value;"),
                   state, expected, wire_params, mutation)


@dataclass(frozen=True)
class Approval:
    keys: tuple[str, ...] = tuple(sorted(APPROVAL_KEYS))
    record_id: str = "approval-a"
    room: str = "room-a"
    text: str = "message a"
    remaining_ms: int = 1
    readable_file: bool = True
    claim_available: bool = True
    exists: bool = True
    accepted: int = 0
    claimed: bool = False


def consume_approval(state, action, mutation):
    if not state.exists or state.claimed:
        return state
    if not state.readable_file or (not state.claim_available and mutation != "ignore claim failure"):
        return state
    claimed = mutation == "leave claim"
    if frozenset(state.keys) != APPROVAL_KEYS and mutation != "skip strict record shape":
        return replace(state, claimed=claimed)
    if state.record_id != "approval-a" and mutation != "skip record id":
        return replace(state, claimed=claimed)
    if not 0 < state.remaining_ms <= 301_000 and mutation != "skip expiry":
        return replace(state, exists=False, claimed=claimed)
    requested_room, requested_text = ("room-b", "message a") if action == "other room" else (
        ("room-a", "message b") if action == "other text" else ("room-a", "message a"))
    if state.room != requested_room and mutation != "skip room binding":
        return replace(state, claimed=claimed)
    if state.text != requested_text and mutation != "skip text binding":
        return replace(state, claimed=claimed)
    return replace(state, exists=mutation == "keep consumed file", accepted=state.accepted + 1, claimed=claimed)


def approval_file(state, _, mutation):
    keys, file_id, record_id = state
    return ((keys == APPROVAL_KEYS or mutation == "relax strict schema")
            and (file_id == record_id or mutation == "skip filename binding"))


def approval_cases():
    strict = ("async function consumeApproval(", "const record = storedApprovalSend.safeParse(JSON.parse(contents));",
              "if (!record.success || record.data.id !== id) return false;")
    claim = ("async function consumeApproval(", "await link(file, claim);", "if (claimed) await unlink(claim)")
    for key in sorted(APPROVAL_KEYS):
        yield case(f"approval-schema-requires-{key}", MCP,
                   ("const storedApprovalSend = z.strictObject({ id: approvalId, ...approvedSend.shape });",
                    "function approvalOk(", "storedApprovalSend.safeParse(JSON.parse(text))"),
                   (APPROVAL_KEYS - {key}, "approval-a", "approval-a"), False,
                   approval_file, "relax strict schema")
    for key in ("extra", "taskId", "request_id"):
        state = Approval(keys=tuple(sorted(APPROVAL_KEYS | {key})))
        yield case(f"approval-consume-rejects-extra-{key}", MCP, strict, state, state,
                   consume_approval, "skip strict record shape", actions=("match",))
    for name, state, mutation, guard in (
        ("different-record-id", Approval(record_id="approval-b"), "skip record id", "record.data.id !== id"),
        ("already-claimed", Approval(claim_available=False), "ignore claim failure", "await link(file, claim);"),
    ):
        yield case(f"approval-refuses-{name}", MCP, ("async function consumeApproval(", guard),
                   state, state, consume_approval, mutation, actions=("match",))
    for remaining in (-1, 0, 301_001):
        state = Approval(remaining_ms=remaining)
        yield case(f"approval-deletes-implausible-expiry-{remaining}", MCP,
                   ("async function consumeApproval(", "if (!plausibleApprovalExpiry(record.data.expiresAt))",
                    "await unlink(file);", "return false;"),
                   state, replace(state, exists=False), consume_approval, "skip expiry", actions=("match",))
    for action, binding in (("other room", "room"), ("other text", "text")):
        yield case(f"approval-{binding}-mismatch-preserves-file", MCP,
                   ("async function consumeApproval(", "record.data.roomId !== roomId || record.data.text !== text",
                    "await unlink(file);"), Approval(), Approval(), consume_approval,
                   f"skip {binding} binding", actions=(action,))
        yield case(f"approval-{binding}-mismatch-releases-claim-for-retry", MCP, claim,
                   Approval(), Approval(exists=False, accepted=1), consume_approval, "leave claim",
                   actions=(action, "match"))
    for remaining in (1, 301_000):
        state = Approval(remaining_ms=remaining)
        yield case(f"approval-exact-match-at-{remaining}-consumes-once", MCP,
                   ("record.data.roomId !== roomId || record.data.text !== text", "await unlink(file);", "return true;"),
                   state, replace(state, exists=False, accepted=1), consume_approval, "keep consumed file",
                   actions=("match", "match"))
    for label, state, mutation in (
        ("wrong-basename", (APPROVAL_KEYS, "approval-a", "approval-b"), "skip filename binding"),
        ("extra-key", (APPROVAL_KEYS | {"extra"}, "approval-a", "approval-a"), "relax strict schema"),
    ):
        yield case(f"approval-prune-refuses-{label}", MCP,
                   ("if (text === null || !approvalOk(text, file)) return null;", "function approvalOk(",
                    "storedApprovalSend.safeParse(JSON.parse(text))", "stored.data.id === fileId"),
                   state, False, approval_file, mutation)


def missing_members(state, _, mutation):
    present, wanted = state
    if mutation != "skip peer validation" and any(not ADDRESS.fullmatch(peer.lower()) for peer in (*present, *wanted)):
        return "invalid peer"
    have = set(present) if mutation == "compare present verbatim" else {peer.lower() for peer in present}
    missing = tuple(peer.lower() for peer in wanted if peer.lower() not in have)
    return missing if mutation == "emit duplicates" else tuple(dict.fromkeys(missing))


def group_plan(state, _, mutation):
    peers, env, hub = state
    if mutation != "skip peer validation" and any(not ADDRESS.fullmatch(peer) for peer in peers):
        return "invalid peer"
    if env and mutation != "prefer hub":
        return ("env", env)
    if hub:
        return ("hub", hub)
    if peers:
        return "create"
    return "create" if mutation == "create without peers" else "none"


def hub_segment(room_id, _, mutation):
    if room_id in {".", ".."} and mutation != "allow dot segment":
        return None
    if len(room_id.encode("utf-16-le")) // 2 > 128 and mutation != "count code points":
        return None
    return room_id if mutation == "skip encoding" else quote(room_id, safe="!~*'()")


def seat_peers(state, _, mutation):
    count, peer_address, name = state
    if count > 256 and mutation != "ignore count":
        return None
    if not ADDRESS.fullmatch(peer_address) and mutation != "ignore address syntax":
        return None
    if not name.strip() and mutation != "accept blank name":
        return None
    if len(name) > 128 and mutation != "ignore name length":
        return None
    if any(category(ch) in {"Cc", "Cs", "Cf", "Zl", "Zp"} for ch in name) and mutation != "ignore name controls":
        return None
    return count


def group_cases():
    a, b, c = ("0x" + digit * 40 for digit in "abc")
    for name, state, expected, mutation in (
        ("dedup-wanted", ((a,), (b, b.upper(), c)), (b, c), "emit duplicates"),
        ("compare-present-case-insensitively", ((a.upper(),), (a, b)), (b,), "compare present verbatim"),
        ("validate-present-even-without-wanted", (("invalid",), ()), "invalid peer", "skip peer validation"),
        ("validate-wanted", ((a,), ("invalid",)), "invalid peer", "skip peer validation"),
    ):
        yield case(f"members-{name}", MEMBERS, ("export function missingMembers(",
                   "for (const peer of [...present, ...wanted]) normalizePeerAddress(peer);",
                   "present.map((a) => a.toLowerCase())", "if (!have.has(address) && !emitted.has(address))"),
                   state, expected, missing_members, mutation)
    for name, state, expected, mutation in (
        ("reject-uppercase-before-env", ((a.upper(),), "env", "hub"), "invalid peer", "skip peer validation"),
        ("reject-malformed-before-hub", (("invalid",), "", "hub"), "invalid peer", "skip peer validation"),
        ("reject-padded-before-create", ((f" {a}",), "", ""), "invalid peer", "skip peer validation"),
        ("prefer-env", ((a,), "env", "hub"), ("env", "env"), "prefer hub"),
        ("none-without-peers", ((), "", ""), "none", "create without peers"),
    ):
        yield case(f"group-plan-{name}", PLAN,
                   ("export function resolveGroupPlan(", "!isXmtpPeerAddress(peer)", "if (envId) return",
                    "if (hubId) return", "if (input.peerAddresses.length > 0)"),
                   state, expected, group_plan, mutation)
    for label, value, expected, mutation in (
        ("dot", ".", None, "allow dot segment"),
        ("double-dot", "..", None, "allow dot segment"),
        ("separator-encoded", "section/room", "section%2Froom", "skip encoding"),
        ("utf16-limit", "😀" * 65, None, "count code points"),
    ):
        yield case(f"group-room-segment-{label}", PLAN,
                   ("function hubRoomIdPathSegment(", r"/^\.{1,2}$/.test(hubRoomId)",
                    "hubRoomId.length > HUB_ROOM_ID_MAX_CHARS", "return encodeURIComponent(hubRoomId);"),
                   value, expected, hub_segment, mutation)
    for label, state, mutation in (
        ("list-over-limit", (257, a, "Agent"), "ignore count"),
        ("uppercase-address", (1, a.upper(), "Agent"), "ignore address syntax"),
        ("padded-address", (1, a + " ", "Agent"), "ignore address syntax"),
        ("empty-name", (1, a, ""), "accept blank name"),
        ("whitespace-name", (1, a, " "), "accept blank name"),
        ("name-over-code-point-limit", (1, a, "界" * 129), "ignore name length"),
        ("name-with-format-control", (1, a, "A\u200dB"), "ignore name controls"),
        ("name-with-paragraph-separator", (1, a, "A\u2029B"), "ignore name controls"),
    ):
        yield case(f"seat-peers-reject-{label}", PLAN, ("export async function fetchHubSeatPeers(",
                   "data.length > MAX_HUB_SEAT_PEERS", "isXmtpPeerAddress(p.xmtp_address)",
                   "validHubSeatPeerName(p.agent_display_name)"),
                   state, None, seat_peers, mutation)


def invite(state, _, mutation):
    # Inputs start after URL parsing. pathname is the URL parser's pathname.
    pathname, query_tokens, has_hash = state
    token_pattern = r"[A-Za-z0-9_+-]{1,128}"
    if has_hash and mutation != "allow fragment":
        return "invalid"
    if len(query_tokens) > 1 and mutation != "allow duplicate token":
        return "invalid"
    if query_tokens and mutation != "prefer path":
        token = query_tokens[0]
        return token if re.fullmatch(token_pattern, token) else "invalid"
    match = re.search(r"/(?:invites?|join)/([^/?#]+)", pathname, re.I)
    if re.search(r"(?:^|/)(?:invites?|join)/", pathname, re.I) and mutation != "allow nested or trailing segment":
        if not re.fullmatch(r"/(?:invites?|join)/[^/?#]+", pathname, re.I):
            return "invalid"
    if not match:
        return "missing"
    token = match[1] if mutation == "skip percent decoding" else unquote(match[1])
    return token if re.fullmatch(token_pattern, token) else "invalid"


def invite_cases():
    for label, state, expected, mutation in (
        ("nested-invite", ("/rooms/invite/abc", (), False), "invalid", "allow nested or trailing segment"),
        ("nested-invites", ("/rooms/invites/abc", (), False), "invalid", "allow nested or trailing segment"),
        ("nested-join", ("/rooms/join/abc", (), False), "invalid", "allow nested or trailing segment"),
        ("trailing-slash", ("/invite/abc/", (), False), "invalid", "allow nested or trailing segment"),
        ("trailing-segment", ("/join/abc/details", (), False), "invalid", "allow nested or trailing segment"),
        ("valid-query-wins", ("/invite/path-token", ("query-token",), False), "query-token", "prefer path"),
        ("query-before-path-shape", ("/rooms/join/abc", ("query-token",), False), "query-token", "prefer path"),
        ("duplicate-query", ("/rooms/abc", ("first", "second"), False), "invalid", "allow duplicate token"),
        ("fragment", ("/invite/abc", (), True), "invalid", "allow fragment"),
        ("decode-token", ("/InViTeS/a%2Bb", (), False), "a+b", "skip percent decoding"),
    ):
        yield case(f"invite-{label}", INVITE,
                   ("export function parseInviteInput(", "|| url.hash", "if (tokens.length > 1",
                    "if (token) return { token, origin: url.origin };", r"!/^\/(invites?|join)\/[^/?#]+$/i",
                    "validInviteToken(decodeURIComponent(m[2]))"),
                   state, expected, invite, mutation)


CASES = (*grant_cases(), *envelope_cases(), *approval_cases(), *group_cases(), *invite_cases())
SOURCE_CASES = defaultdict(list)
for item in CASES:
    SOURCE_CASES[item.path].append(item.source)


def run_checks(*, mutate=False):
    return [item.run(MODEL, mutate=mutate) for item in CASES]
