"""Bounded Wave 178B delivery, history, routine and share contracts."""

from collections import defaultdict
from itertools import product

from model67util import SourceCase, TransitionCase

MODEL = "wave189a-backend178b-delivery-routine-share-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []


def register_cases(checks, anchors, path, family, fragments, cases, step, *, gap=360):
    for name, initial, actions, expected, fault in cases:
        invariant = f"{family}: {name} yields {expected!r}"
        source = SourceCase(f"{family}-{name}", invariant, fault, fragments, gap)

        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        anchors[path].append(source)
        checks.append(TransitionCase(path, source, initial, actions, transition, expected))


def register_matrix(checks, anchors, path, family, fragments, rows, evaluate, faults, *, gap=360):
    def step(state, _action, fault):
        return evaluate(state, fault)

    def cases():
        for name, state, expected in rows:
            fault = next((fault for fault in faults if evaluate(state, fault) != expected), None)
            if fault is None:
                raise ValueError(f"No observable mutation for {family}: {name}")
            yield name, state, ("evaluate",), expected, fault

    register_cases(checks, anchors, path, family, fragments, cases(), step, gap=gap)


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=360):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


DELIVERY = "backend/app/chat/delivery_service.py"
HISTORY = "backend/app/chat/routes.py"
ROUTINES = "backend/app/routines/engine.py"
ROOMS = "backend/app/api/rooms.py"

WRITE_ROLES = ("owner", "member")
READ_ONLY_ROLES = ("viewer", None)
ROLES = WRITE_ROLES + READ_ONLY_ROLES


def delivery(state, fault):
    sender_kind, active, grant, source_kind, binding_grant, transport = state
    return (
        (sender_kind == "human" or fault == "ignore sender account type")
        and (active or fault == "accept inactive sender")
        and (grant in WRITE_ROLES or fault == "accept sender without write grant")
        and (source_kind == "human" or fault == "ignore source sender type")
        and (binding_grant in WRITE_ROLES or fault == "accept binding without write grant")
        and (transport == "hub" or fault == "ignore room transport")
        and fault != "reject eligible delivery"
    )


def delivery_rows():
    # Each row crosses sender-account eligibility with the source and binding
    # gates. Keep other gates passing when isolating a denial.
    good = ("human", True, "owner", "human", "owner", "hub")
    axes = (
        ("account", ("agent",)),
        ("active", (False,)),
        ("grant", READ_ONLY_ROLES),
        ("source", ("agent", "system")),
        ("binding", READ_ONLY_ROLES),
        ("transport", ("xmtp",)),
    )
    for sender_grant, binding_grant in product(WRITE_ROLES, repeat=2):
        state = good[:2] + (sender_grant,) + good[3:4] + (binding_grant,) + good[5:]
        yield f"{sender_grant}-{binding_grant}-allowed", state, True
        for index, (axis, invalid) in enumerate(axes):
            for value in invalid:
                candidate = state[:index] + (value,) + state[index + 1:]
                prefix = tuple(role for role_index, role in ((2, sender_grant), (4, binding_grant)) if role_index != index)
                if index in (2, 4) and (sender_grant if index == 2 else binding_grant) != "owner":
                    continue
                yield "-".join((*prefix, axis, str(value))), candidate, False


matrix(DELIVERY, "delivery-sender-and-binding", (
    'bound_owner.is_active and binding_permission and binding_permission.role in {"owner", "member"}',
    'and source and source.room_id == task.room_id and source.sender_type == "human"',
    'and owner and owner.user_type == "human" and permission and permission.role in {"owner", "member"}',
    'and owner.is_active',
    'and room and room.is_active and room.transport == "hub"',
    'raise DeliveryDenied()',
), delivery_rows(), delivery, (
    "accept inactive sender", "ignore sender account type", "accept sender without write grant",
    "ignore source sender type", "accept binding without write grant", "ignore room transport", "reject eligible delivery",
))


def batch_join(state, fault):
    sender, sponsor, room_ids, grants = state
    accounts = {sender, sponsor}
    matched = {
        (room, user): role for room, user, role in grants
        if (room in room_ids or fault == "drop room predicate")
        and (user in accounts or fault == "drop selected user predicate")
    }
    if fault == "require joined permission":
        accounts &= {user for _, user in matched}
    return tuple(sorted(accounts)), tuple(sorted(matched.items()))


def batch_rows():
    # Two rooms in the same batch, with a possible sponsor/source identity alias.
    for same_owner, requested, grant_room, grant_user in product(
        (False, True), (("a",), ("b",), ("a", "b")), ("a", "b", "other"), ("sender", "sponsor", "other"),
    ):
        if same_owner and grant_user == "sponsor":
            continue
        sponsor = "sender" if same_owner else "sponsor"
        accounts = ("sender",) if same_owner else ("sender", "sponsor")
        grants = (((grant_room, grant_user), "member"),) if grant_room in requested and grant_user in accounts else ()
        if len(accounts) == 1 and grants:
            # A single matched account makes INNER JOIN indistinguishable.
            continue
        name = f"{'shared' if same_owner else 'separate'}-{''.join(requested)}-{grant_room}-{grant_user}"
        yield name, ("sender", sponsor, requested, ((grant_room, grant_user, "member"),)), (accounts, grants)


matrix(DELIVERY, "delivery-account-grant-outer-join", (
    'user_ids = {source.sender_id for source in sources.values()}',
    'user_ids.add(agent.owner_user_id)',
    'stmt = select(User, RoomPermission).outerjoin(',
    '(RoomPermission.user_id == User.id) & RoomPermission.room_id.in_(room_ids),',
    ').where(User.id.in_(user_ids)).execution_options(populate_existing=True)',
    'users = {user.id: user for user, _ in accounts_and_grants}',
    'if permission is not None',
    'permissions = {(row.room_id, row.user_id): row for row in rows}',
), batch_rows(), batch_join, ("require joined permission", "drop room predicate", "drop selected user predicate"))


def history(state, fault):
    active, transport, cursor, cutoff, limit, entries = state
    selected = sorted(
        seq for seq, created in entries
        if (active or fault == "omit active recheck")
        and (transport == "hub" or fault == "omit hub recheck")
        and (seq > cursor or (fault == "include cursor row" and seq == cursor))
        and (created >= cutoff or fault == "omit retention cutoff")
    )
    page = tuple(selected[:limit])
    next_cursor = page[-1] if page else cursor
    if fault == "advance beyond the returned page" and selected:
        next_cursor = selected[-1]
    if fault == "reset empty cursor" and not page:
        next_cursor = 0
    has_more = len(selected) > limit and fault != "drop lookahead"
    if fault == "use inclusive lookahead":
        has_more = len(selected) >= limit
    return page, next_cursor, has_more


def history_rows():
    for cursor, limit, (active, transport) in product(
        (1, 9, 2**63 - 5), (1, 2, 3, 4), ((True, "hub"), (False, "hub"), (True, "xmtp")),
    ):
        # The row at the cursor must be excluded even at the retention cutoff.
        entries = ((cursor + 3, 11), (cursor, 10), (cursor + 1, 10), (cursor + 2, 11))
        page = tuple(range(cursor + 1, cursor + 1 + min(limit, 3)))
        expected = (page, page[-1], limit < 3) if active and transport == "hub" else ((), cursor, False)
        yield f"{cursor}-{limit}-{active}-{transport}", (active, transport, cursor, 10, limit, entries), expected
    for cursor, limit in product((1, 9, 2**63 - 5), (1, 2, 3, 4)):
        entries = ((cursor + 1, 9), (cursor + 2, 8))
        yield f"expired-{cursor}-{limit}", (True, "hub", cursor, 10, limit, entries), ((), cursor, False)


matrix(HISTORY, "cursor-history-room-recheck", (
    'select(Message).join(Message.room).where(',
    'Message.room_id == room.id, Room.transport == "hub", Room.is_active.is_(True),',
    'Message.room_seq > after_seq, Message.created_at >= chat_service.retention_cutoff()',
    '.order_by(Message.room_seq).limit(limit + 1)',
    'messages = rows[:limit]',
    '"next_cursor": messages[-1].room_seq if messages else after_seq,',
    '"has_more": len(rows) > limit',
), history_rows(), history, (
    "omit active recheck", "omit hub recheck", "omit retention cutoff", "include cursor row",
    "advance beyond the returned page", "drop lookahead", "use inclusive lookahead", "reset empty cursor",
))


def routine(state, fault):
    agent_role, sponsor_kind, sponsor_active, sponsor_role, sponsor_room, matches, paused = state
    sponsor_eligible = (
        (sponsor_kind == "human" or fault == "ignore sponsor type")
        and (sponsor_active or fault == "ignore sponsor activity")
        and (sponsor_role in WRITE_ROLES or fault == "ignore sponsor grant")
        and (sponsor_room or fault == "ignore sponsor room scope")
    )
    member = agent_role in WRITE_ROLES or fault == "ignore agent grant"
    return (
        member
        and (sponsor_kind is None or sponsor_eligible or fault == "drop sponsor requirement")
        and (matches == 1 or fault == "accept ambiguous seat")
        and (not paused or fault == "accept paused seat")
        and fault != "deny eligible seat"
    )


def routine_rows():
    # A sponsor's role is independent of the seat account's own room grant.
    valid_sponsors = ((None, False, None, False), ("human", True, "owner", True), ("human", True, "member", True))
    invalid_sponsors = (
        ("human", False, "owner", True), ("human", False, "member", True),
        ("agent", True, "owner", True), ("agent", True, "member", True),
        ("human", True, "viewer", True), ("human", True, None, True),
        ("human", True, "owner", False), ("human", True, "member", False),
        ("missing", False, None, False),
    )
    for role, sponsor in product(ROLES, valid_sponsors):
        sponsor_label = sponsor[2] or "unbound"
        yield f"{role}-{sponsor_label}", (role, *sponsor, 1, False), role in WRITE_ROLES
        if role in WRITE_ROLES:
            yield f"{role}-{sponsor_label}-paused", (role, *sponsor, 1, True), False
            yield f"{role}-{sponsor_label}-ambiguous", (role, *sponsor, 2, False), False
    for role, sponsor in product(WRITE_ROLES, invalid_sponsors):
        name = "-".join(map(str, (role, *sponsor)))
        yield name, (role, *sponsor, 1, False), False


matrix(ROUTINES, "routine-sponsored-seat-membership", (
    'RoomPermission.user_id == AgentSeat.agent_user_id,',
    'RoomPermission.role.in_(("owner", "member")),',
    'RoomPermission.room_id == AgentSeat.room_id,',
    'RoomPermission.user_id == User.owner_user_id,',
    'RoomPermission.role.in_(("owner", "member")),',
    'sponsor.user_type == "human",',
    'sponsor.is_active.is_(True),',
    'agent_member_exists = agent_member_exists & (User.owner_user_id.is_(None) | sponsor_member_exists)',
    'if len(matches) != 1:',
    'if seat.paused_at is not None or not is_room_member:',
), routine_rows(), routine, (
    "ignore sponsor type", "ignore sponsor activity", "ignore sponsor grant", "ignore sponsor room scope",
    "drop sponsor requirement", "ignore agent grant", "accept ambiguous seat", "accept paused seat", "deny eligible seat",
), gap=750)


def revoke(state, action, fault):
    tokens, responses = state
    role, room, token = action.split("/")
    if role != "owner" and fault != "permit non-owner":
        return tokens, (*responses, "denied")
    matches = tuple(
        item for item in tokens
        if (item[0] == room or fault == "omit delete room")
        and (item[1] == token or fault == "omit delete token")
    )
    if not matches and fault != "report missing token revoked":
        return tokens, (*responses, "missing")
    if fault == "report success without delete":
        return tokens, (*responses, "revoked")
    return tuple(item for item in tokens if item not in matches), (*responses, "revoked")


def revoke_cases():
    target = ("a", "primary")
    sibling = ("a", "secondary")
    other = ("b", "other")
    for siblings in ((), (sibling,), (other,), (sibling, other)):
        label = "-".join(item[1] for item in siblings) or "only-token"
        tokens = (target, *siblings)
        for role in ("member", "viewer"):
            yield (f"{label}-{role}-then-owner", (tokens, ()), (f"{role}/a/primary", "owner/a/primary"),
                   (siblings, ("denied", "revoked")), "permit non-owner")
        yield (f"{label}-twice", (tokens, ()), ("owner/a/primary", "owner/a/primary"),
               (siblings, ("revoked", "missing")), "report success without delete")
        yield (f"{label}-wrong-room", (tokens, ()), ("owner/b/primary", "owner/a/primary"),
               (siblings, ("missing", "revoked")), "omit delete room")
        yield (f"{label}-wrong-token", (tokens, ()), ("owner/a/absent", "owner/a/primary"),
               (siblings, ("missing", "revoked")), "omit delete token")


register_cases(CHECKS, SOURCE_ANCHORS, ROOMS, "share-token-delete-returning", (
    'async def revoke_share_token(',
    'await _require_role_for_update(db, room_id, current_user, min_role="owner")',
    'stmt = delete(RoomShareToken).where(',
    'RoomShareToken.room_id == room_id,',
    'RoomShareToken.token == token,',
    ').returning(RoomShareToken.id)',
    'if (await db.execute(stmt)).scalar_one_or_none() is None:',
    'raise HTTPException(status_code=404,',
    'await db.commit()',
    'return {"revoked": True, "token": token}',
), revoke_cases(), revoke)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
