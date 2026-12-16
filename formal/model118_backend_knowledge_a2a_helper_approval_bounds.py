"""Wave 181A bounds for knowledge, A2A, helpers, approvals and proxy identity.

Inputs stand for classifications already computed by production dependencies.
No case opens sockets, accesses a database, or supplies credentials.
"""

from collections import defaultdict
from itertools import product
import re

from model67util import SourceCase, TransitionCase

MODEL = "wave181a-backend-knowledge-a2a-helper-approval"
DOCS = "backend/app/knowledge/routes.py"
KNOWLEDGE = "backend/app/knowledge/service.py"
DOCUMENT = "backend/app/knowledge/models.py"
PROTOCOL = "backend/app/a2a/http_protocol.py"
EGRESS = "backend/app/a2a/url_policy.py"
DIALOGUE = "backend/app/a2a/dialogue_common.py"
PAIRING = "backend/app/helper/service_pairing.py"
SEATS = "backend/app/helper/service_seats.py"
WORK = "backend/app/helper/work_state.py"
APPROVAL = "backend/app/approval/service.py"
PROXY = "backend/app/auth/rate_limit_proxy.py"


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


def document_request(state, operation, fault):
    title_size, content_size, author_size, author, role, transport = state
    if operation == "create":
        if not 1 <= title_size <= 256 and fault != "ignore title length":
            return 422
        if not 1 <= content_size <= 65536 and fault != "ignore content length":
            return 422
        if author_size > 36 and fault != "ignore author length":
            return 422
        if role not in ("member", "owner") and fault != "omit member floor":
            return 403
    elif role not in ("viewer", "member", "owner") and fault != "omit reader permission":
        return 403
    if transport == "xmtp" and fault != "omit body transport gate":
        return 409
    if operation == "create" and author == "other" and fault != "accept another author":
        return 403
    return 200


def document_request_cases():
    valid = (1, 1, 0, "absent", "member", "hub")
    for field, position, values, fault in (
        ("title", 0, (0, 257), "ignore title length"),
        ("content", 1, (0, 65537), "ignore content length"),
        ("author-length", 2, (37, 38), "ignore author length"),
        ("author", 3, ("other",), "accept another author"),
        ("role", 4, ("viewer",), "omit member floor"),
        ("transport", 5, ("xmtp",), "omit body transport gate"),
    ):
        status = {3: 403, 4: 403, 5: 409}.get(position, 422)
        for value in values:
            state = valid[:position] + (value,) + valid[position + 1:]
            if field == "author-length":
                state = state[:3] + ("other",) + state[4:]
            yield from cases(DOCS, "doc-create", (
                'title: str = Field(min_length=1, max_length=256)',
                'content: str = Field(min_length=1, max_length=65536)',
                'author_id: str | None = Field(default=None, max_length=36)',
                'await require_role(room_id, current_user, db, min_role="member")',
                'await _reject_encrypted_room(db, room_id)',
                'payload.author_id is not None and payload.author_id != current_user.id',
                'author_id=current_user.id,',
            ), document_request, samples("create", ((f"{field}-{value}", state, status, fault),)), gap=2500)
    for operation, declaration in (
        ("list", "async def list_docs("), ("search", "async def search_docs("), ("get", "async def get_doc("),
    ):
        yield from cases(DOCS, "doc-read", (
            declaration, '_perm = await require_role(room_id, current_user, db)',
            'await _reject_encrypted_room(db, room_id)',
        ), document_request, samples(operation, (
            (f"{operation}-xmtp", valid[:-1] + ("xmtp",), 409, "omit body transport gate"),
            (f"{operation}-no-permission", valid[:4] + ("absent", "hub"), 403, "omit reader permission"),
            (f"{operation}-unknown-role", valid[:4] + ("unknown", "hub"), 403, "omit reader permission"),
            (f"{operation}-permission-first", valid[:4] + ("absent", "xmtp"), 403, "omit reader permission"),
        )))


def document_inventory(state, action, fault):
    rows, offset, limit = state
    scoped = (row for row in rows if row[0] == "room" or fault == "omit room scope")
    ordered = sorted(scoped, key=lambda row: (-row[2], row[1] if fault != "omit ID tie break" else ""))
    fetched = ordered[offset:offset + limit + (fault != "omit lookahead")]
    return tuple(row[1] for row in fetched[:limit]), len(fetched) > limit


def document_inventory_cases():
    rows = (("room", "b", 2), ("other", "z", 3), ("room", "a", 2), ("room", "c", 1))
    yield from cases(KNOWLEDGE, "doc-page", (
        '.where(KnowledgeDoc.room_id == room_id)',
        '.order_by(KnowledgeDoc.updated_at.desc(), KnowledgeDoc.id)',
        '.offset(offset)', '.limit(limit + 1)', 'return docs[:limit], len(docs) > limit',
    ), document_inventory, samples("list", (
        ("first", (rows, 0, 1), (("a",), True), "omit lookahead"),
        ("middle", (rows, 1, 1), (("b",), True), "omit lookahead"),
        ("two", (rows, 0, 2), (("a", "b"), True), "omit ID tie break"),
        ("tail", (rows, 2, 3), (("c",), False), "omit room scope"),
        ("past-end", (rows, 3, 2), ((), False), "omit room scope"),
        ("exact", (rows, 0, 3), (("a", "b", "c"), False), "omit room scope"),
    )))
    for include in (False, True):
        yield from cases(DOCUMENT, "doc-projection", (
            '"updated_at": self.updated_at.isoformat(),', '"created_at": self.created_at.isoformat(),',
            'if include_content:', 'data["content"] = self.content', 'data["author_id"] = self.author_id',
        ), document_projection, samples("serialize", ((
            "detail" if include else "summary", include, (True, True, include, include), "invert body projection",
        ),)))


def document_projection(include, action, fault):
    has_body = not include if fault else include
    return True, True, has_body, has_body


def document_lookup(state, action, fault):
    room, doc_id, rows = state
    for row_room, row_id in rows:
        room_matches = row_room == room or fault == "omit document room"
        id_matches = row_id == doc_id or fault == "omit document ID"
        if room_matches and id_matches:
            return row_room, row_id
    return None


def document_lookup_cases():
    yield from cases(KNOWLEDGE, "doc-lookup-scope", (
        'async def get_doc(', 'KnowledgeDoc.room_id == room_id,',
        'KnowledgeDoc.id == doc_id,', 'return result.scalars().first()',
    ), document_lookup, samples("lookup-document", (
        ("foreign-id", ("room-a", "doc-b", (("room-b", "doc-b"),)), None, "omit document room"),
        ("foreign-id-with-local-document", ("room-a", "doc-b", (("room-a", "doc-a"), ("room-b", "doc-b"))),
         None, "omit document room"),
        ("missing-id-with-local-document", ("room-a", "missing", (("room-a", "doc-a"),)), None, "omit document ID"),
    )))


def create_transaction(state, action, fault):
    author_exists, locked_member, commit = state
    if author_exists is None and fault != "allow missing author":
        return "missing-author"
    if author_exists is False and fault != "allow deleted author":
        return "unknown-author"
    if not locked_member and fault != "omit membership recheck":
        return "role-denied"
    return "committed" if commit or fault == "commit caller transaction" else "flushed"


def create_transaction_cases():
    yield from cases(KNOWLEDGE, "doc-create-transaction", (
        'if author_id is None:', 'author = await db.get(User, author_id)', 'if author is None:',
        'await _require_role_for_update(db, room_id, author, min_role="member")',
        'db.add(doc)', 'if commit:', 'await db.commit()', 'await db.flush()',
    ), create_transaction, samples("create-under-lock", (
        ("no-author", (None, True, True), "missing-author", "allow missing author"),
        ("deleted-author", (False, True, True), "unknown-author", "allow deleted author"),
        ("demoted-before-write", (True, False, True), "role-denied", "omit membership recheck"),
        ("demoted-in-caller-transaction", (True, False, False), "role-denied", "omit membership recheck"),
        ("caller-transaction", (True, True, False), "flushed", "commit caller transaction"),
    )))


def protocol_cursor(state, action, fault):
    terminal, header, query = state
    if terminal and header is None and query is None and fault != "allow terminal without cursor":
        return "replay-required"
    raw = header or ("0" if query is None else query)
    if fault == "prefer query" and query is not None:
        raw = query
    if not re.fullmatch(r"0|-?[1-9][0-9]*", raw) and fault != "ignore canonical form":
        return "invalid"
    after = int(raw)
    if after < 0 and fault != "omit cursor floor":
        return "invalid"
    return "invalid" if after > 2**31 - 1 and fault != "omit cursor cap" else after


def protocol_cases():
    fragments = (
        "if method == 'SubscribeToTask' and task.status in TERMINAL_STATUSES:",
        "if 'last-event-id' not in request.headers and 'after_seq' not in request.query_params:",
        "raw_after = request.headers.get('last-event-id') or request.query_params.get('after_seq', '0')",
        "if not is_canonical_integer_text(raw_after):", "if not 0 <= after <= 2**31 - 1:",
    )
    rows = [("terminal-without-cursor", (True, None, None), "replay-required", "allow terminal without cursor")]
    for terminal in (False, True):
        for value, fault in (("00", "ignore canonical form"), ("-1", "omit cursor floor"),
                             ("2147483648", "omit cursor cap")):
            for location in ("header", "query"):
                raw = (value, None) if location == "header" else (None, value)
                rows.append((f"{terminal}-{location}-{value}", (terminal, *raw), "invalid", fault))
        for header, query in (("1", "2"), ("2147483647", "0"), ("0", "7")):
            rows.append((f"{terminal}-header-{header}", (terminal, header, query), int(header), "prefer query"))
    yield from cases(PROTOCOL, "a2a-replay-cursor", fragments, protocol_cursor, samples("subscribe", rows))


def a2a_task_artifacts(state, action, fault):
    requested, transport, status = state
    hide = (
        not requested and fault != "ignore opt-in"
        or transport == "xmtp" and fault != "ignore encrypted transport"
        or status == "failed" and fault != "ignore failed state"
    )
    return not hide


def artifact_cases():
    yield from cases(PROTOCOL, "a2a-list-artifacts", (
        "if not params.include_artifacts or room_transport == 'xmtp' or row.status == 'failed':",
        "task.ClearField('artifacts')", "response.tasks.append(task)",
    ), a2a_task_artifacts, samples("list-visible-task", (
        (f"{requested}-{transport}-{status}", (requested, transport, status), False, fault)
        for requested, transport, status, fault in (
            *((False, "hub", status, "ignore opt-in") for status in ("working", "completed", "canceled")),
            *((True, "xmtp", status, "ignore encrypted transport") for status in ("working", "completed", "canceled")),
            (True, "hub", "failed", "ignore failed state"),
        )
    )))


def dns_pin(records, action, fault):
    if not records:
        return "no-address" if fault != "allow empty answers" else "unverified"
    for classification, label in records:
        if classification != "public" and fault != "skip rejected answer":
            return "rejected"
    return records[-1 if fault == "pin last verified answer" else 0][1]


def egress_response(state, action, fault):
    status, compressed, chunks, timed_out = state
    if timed_out and fault != "ignore total timeout":
        return "timeout"
    if 300 <= status < 400 and fault != "accept redirect":
        return "redirect"
    if compressed and fault != "accept compression":
        return "compression"
    size = 0
    for chunk in chunks:
        size += chunk
        if size > 1024 * 1024 and fault != "omit cumulative cap":
            return "body-limit"
    return size


def scheme_allowed(scheme, action, fault):
    return scheme in ("http", "https") or fault == "omit scheme gate"


def egress_cases():
    yield from cases(EGRESS, "egress-url-scheme", (
        'if not (card_url.startswith("http://") or card_url.startswith("https://")):',
        'raise SSRFValidationError("Scheme must be http or https")',
    ), scheme_allowed, samples("validate-scheme", (
        (scheme, scheme, False, "omit scheme gate") for scheme in ("file", "ftp", "ws", "gopher", "HTTP", "data")
    )))
    yield from cases(EGRESS, "egress-dns-pin", (
        'if not addrinfo:', 'disallowed, reason = is_disallowed_ip(resolved_ip)',
        'if disallowed:', 'verified_ips.append(resolved_ip)', 'chosen_ip = verified_ips[0]',
    ), dns_pin, samples("pin-dns-answers", (
        ("empty", (), "no-address", "allow empty answers"),
        ("ordered", (("public", "a"), ("public", "b")), "a", "pin last verified answer"),
        ("ipv6-first", (("public", "v6"), ("public", "v4")), "v6", "pin last verified answer"),
        *(
            (f"{kind}-{side}", records, "rejected", "skip rejected answer")
            for kind, side in product(("private", "loopback", "link-local", "non-global", "reserved"), ("first", "last"))
            for records in ((("public", "a"), (kind, "b"))[::1 if side == "last" else -1],)
        ),
    )), gap=900)
    yield from cases(EGRESS, "egress-materialized-response", (
        "if size > MAX_AGENT_RESPONSE_BYTES:", "async with asyncio.timeout(total_timeout):",
        "if 300 <= response.status_code < 400:", "if _response_uses_compression(response.headers):",
        "return await _read_bounded_response(response)", "except TimeoutError:",
    ), egress_response, samples("materialize", (
        *((f"redirect-{status}", (status, False, (), False), "redirect", "accept redirect")
          for status in (300, 301, 302, 303, 304, 307, 308, 399)),
        *((f"compressed-{status}", (status, True, (), False), "compression", "accept compression")
          for status in (200, 204, 400, 503)),
        *((f"total-bytes-{size}", (200, False, (1048576, size), False), "body-limit", "omit cumulative cap")
          for size in (1, 512, 8192)),
        ("many-chunks", (200, False, (4096,) * 257, False), "body-limit", "omit cumulative cap"),
        ("deadline", (200, False, (), True), "timeout", "ignore total timeout"),
    )), gap=1750)


def dialogue_bound(state, action, fault):
    value, default, low, high = state
    if value is None or value == "":
        value = low if fault == "lose default" else default
    elif type(value) is not int:
        return "invalid" if fault != "coerce non-integer" else int(value)
    lower = value if fault == "omit lower bound" else max(low, value)
    return lower if fault == "omit upper bound" else min(lower, high)


def dialogue_retention(state, action, fault):
    ended, expires, created, now, running = state
    if running and fault != "evict running dialogue":
        return "kept"
    base = next(time for time in (ended, expires, created) if time is not None)
    if fault == "prefer creation time":
        base = created
    deadline = base + 60
    return "removed" if deadline < now or (deadline == now and fault != "retain at deadline") else "kept"


def dialogue_participants(value, action, fault):
    if value is None:
        return () if fault != "lose empty default" else "invalid"
    if not isinstance(value, tuple) and fault != "allow non-list":
        return "invalid"
    if len(value) > 8 and fault != "omit participant cap":
        return "invalid"
    return tuple(value)


def dialogue_cases():
    fragments = (
        'if value is None or value == "":', 'raw = default', 'elif type(value) is not int:',
        'return max(minimum, min(raw, maximum))',
    )
    for family, low, high, default in (("rpc-turns", 1, 40, 8), ("loop-turns", 2, 20, 6), ("duration", 5, 300, 30)):
        yield from cases(DIALOGUE, family, fragments, dialogue_bound, samples("bound-integer", (
            (name, (value, default, low, high), expected, fault)
            for name, value, expected, fault in (
                ("missing", None, default, "lose default"), ("empty", "", default, "lose default"),
                ("below", low - 1, low, "omit lower bound"), ("negative", -14, low, "omit lower bound"),
                ("above", high + 1, high, "omit upper bound"), ("far-above", high * 10, high, "omit upper bound"),
                ("bool", True, "invalid", "coerce non-integer"), ("numeric-string", "12", "invalid", "coerce non-integer"),
                ("fraction", 8.25, "invalid", "coerce non-integer"),
            )
        )))
    yield from cases(DIALOGUE, "dialogue-retention", (
        'base = ended or expires or created', 'return base + timedelta(seconds=DIALOGUE_RETENTION_SECONDS)',
        'if dialogue_id in RUNNING_LOOPS:', 'if _dialogue_cleanup_deadline(dialogue) <= current:',
        'DIALOGUES.pop(dialogue_id, None)',
    ), dialogue_retention, samples("sweep", (
        ("ended-boundary", (10, 30, 1, 70, False), "removed", "retain at deadline"),
        ("expired-boundary", (None, 30, 1, 90, False), "removed", "retain at deadline"),
        ("created-boundary", (None, None, 1, 61, False), "removed", "retain at deadline"),
        ("prefer-end", (40, 30, 1, 99, False), "kept", "prefer creation time"),
        ("prefer-expiry", (None, 30, 1, 89, False), "kept", "prefer creation time"),
        ("active-loop", (None, 30, 1, 100, True), "kept", "evict running dialogue"),
    )), gap=750)
    yield from cases(DIALOGUE, "dialogue-participants", (
        'MAX_DIALOGUE_PARTICIPANTS = 8', 'def _bounded_participants(value) -> list:',
        'if value is None:', 'return []', 'if not isinstance(value, list):', 'if len(value) > MAX_DIALOGUE_PARTICIPANTS:',
    ), dialogue_participants, samples("validate-participants", (
        ("missing", None, (), "lose empty default"),
        ("text", "one", "invalid", "allow non-list"),
        *((f"over-cap-{count}", tuple(range(count)), "invalid", "omit participant cap") for count in (9, 12, 16)),
    )), gap=6200)


def pair(state, action, fault):
    found, owner, expiry_delta, consumed, minted = state
    clock_delta = 1 if action == "retry-one-tick-later" else 0
    if not found and fault != "ignore missing code":
        return state
    if owner != "active-human" and fault != "omit owner check":
        return state
    if consumed and fault != "allow re-consumption":
        return state
    if expiry_delta <= clock_delta and fault != "ignore expiry":
        return state
    return found, owner, expiry_delta, True, minted + 1


def pairing_cases():
    fragments = (
        'if row is None:', 'if owner is None or owner.user_type != "human" or not owner.is_active:',
        'HelperCode.consumed_at.is_(None),', 'HelperCode.expires_at > now,', 'if consumed.rowcount != 1:',
        'await db.rollback()', 'db.add(HelperDevice(', 'await db.commit()',
    )
    rows = [
        (f"owner-{owner}", (True, owner, 2, False, 0), (True, owner, 2, False, 0), "omit owner check")
        for owner in ("missing", "inactive-human", "active-agent")
    ]
    rows += [
        (f"expiry-{delta}", (True, "active-human", delta, False, 0),
         (True, "active-human", delta, False, 0), "ignore expiry")
        for delta in (-60, -1, 0)
    ]
    rows.append(("missing-code", (False, "active-human", 1, False, 0),
                 (False, "active-human", 1, False, 0), "ignore missing code"))
    yield from cases(PAIRING, "helper-pair-admission", fragments, pair, samples("pair", rows))
    yield from cases(PAIRING, "helper-pair-one-use", fragments, pair, (
        ("two-same-tick-contenders", (True, "active-human", 2, False, 0),
         (("first-device-pair", "second-device-pair"), "other-device-pair"),
         (True, "active-human", 2, True, 1), "allow re-consumption"),
        ("retry-before-expiry", (True, "active-human", 2, False, 0), ("pair", "retry-one-tick-later"),
         (True, "active-human", 2, True, 1), "allow re-consumption"),
        ("retry-at-expiry", (True, "active-human", 1, False, 0), ("retry-one-tick-later",),
         (True, "active-human", 1, False, 0), "ignore expiry"),
    ))


def renew_seat(state, action, fault):
    revoked, before, locked, role_granted, member = state
    if action == "helper" and revoked and fault != "ignore revoked helper":
        return 401
    if before != "ready" and fault != "ignore initial seat checks":
        return 404 if before == "foreign" else 409
    if locked != "ready" and fault != "ignore locked seat checks":
        return 404 if locked == "foreign" else 409
    if not role_granted and fault != "omit sponsor role":
        return "role-denied"
    if action == "agent" and not member and fault != "omit agent membership":
        return "membership-denied"
    return "renewed"


def renewal_cases():
    for action, declaration, scope in (
        ("agent", "async def refresh_agent_seat_token", "seat.agent_user_id != user.id"),
        ("helper", "async def refresh_agent_token", "seat.helper_id != locked_helper.id"),
    ):
        authority = (
            ('await _require_seat_agent_membership(db, seat)', 'await _require_seat_sponsor_authority_under_room_lock(db, seat)')
            if action == "agent" else
            ('await _check_owner_member_role_under_room_lock(db, seat.room_id, locked_helper.owner_user_id)',)
        )
        entry = () if action == "agent" else ('if locked_helper is None or locked_helper.revoked_at is not None:',)
        fragments = (
            declaration, *entry, scope, 'if seat.removed_at is not None:', 'if seat.paused_at is not None:',
            'await _lock_room_for_seat_lifecycle(db, seat.room_id)',
            'seat = await _fresh_seat_under_room_lock(db, seat_id)',
            scope, 'if seat.removed_at is not None:', 'if seat.paused_at is not None:', *authority,
            'return create_access_token(seat.agent_user_id, "agent")',
        )
        rows = [
            (f"{stage}-{status}", (False, before, locked, True, True), code, f"ignore {stage} seat checks")
            for status, code in (("foreign", 404), ("paused", 409), ("removed", 409))
            for stage, before, locked in (("initial", status, "ready"), ("locked", "ready", status))
        ]
        rows.append(("lost-sponsor", (False, "ready", "ready", False, True), "role-denied", "omit sponsor role"))
        if action == "helper":
            rows.append(("revoked", (True, "ready", "ready", True, True), 401, "ignore revoked helper"))
        else:
            rows.append(("lost-agent-member", (False, "ready", "ready", True, False), "membership-denied", "omit agent membership"))
        yield from cases(SEATS, f"seat-{action}-renewal", fragments, renew_seat, samples(action, rows))


def work_order(state, action, fault):
    old, new = state
    old_time, old_order = old
    new_time, new_order = new
    if old_order is not None and new_order is not None and fault != "use time for ordered writes":
        return new_order >= old_order if fault == "accept identical order" else new_order > old_order
    if action == "write":
        return new_time > old_time if fault == "disallow equal legacy time" else new_time >= old_time
    return new_time >= old_time if fault == "prefer remote on equal time" else new_time > old_time


def work_read(state, action, fault):
    # Use whole seconds to represent nanosecond records on both sides of the TTL.
    now, mirror, dirty, remote, authoritative = state

    def live(record):
        if record is None:
            return None
        deadline = record[1] + 900
        return record if deadline > now or (deadline == now and fault != "expire at boundary") else None

    mirror, remote = live(mirror), live(remote)
    if authoritative and remote is None and mirror is not None and fault != "keep clean absent mirror":
        if not dirty or fault == "drop unflushed mirror":
            mirror = None
    latest = mirror
    if remote is not None and (latest is None or remote[1] > latest[1] or fault == "prefer older remote"):
        latest = remote
    if latest is None or (latest[0] == "idle" and fault != "expose idle timestamp"):
        return "idle", None
    return latest


def work_cases():
    yield from cases(WORK, "seat-work-write-order", (
        'def _write_accepted(', 'if candidate.ordering is not None and current.ordering is not None:',
        'if candidate.ordering.epoch != current.ordering.epoch:',
        'return candidate.ordering.epoch > current.ordering.epoch',
        'return candidate.ordering.seq > current.ordering.seq', 'return candidate.updated_at >= current.updated_at',
    ), work_order, samples("write", (
        ("old-epoch-new-clock", ((1, (4, 1)), (2, (3, 99))), False, "use time for ordered writes"),
        ("new-epoch-old-clock", ((2, (3, 99)), (1, (4, 1))), True, "use time for ordered writes"),
        ("old-seq-new-clock", ((1, (3, 2)), (2, (3, 1))), False, "use time for ordered writes"),
        ("new-seq-old-clock", ((2, (3, 1)), (1, (3, 2))), True, "use time for ordered writes"),
        ("duplicate-seq", ((1, (3, 2)), (2, (3, 2))), False, "accept identical order"),
        *((label, ((1, old), (1, new)), True, "disallow equal legacy time")
          for label, old, new in (("legacy-pair", None, None), ("legacy-candidate", (3, 2), None),
                                  ("legacy-current", None, (3, 2)))),
    )))
    yield from cases(WORK, "seat-work-read-order", (
        'def _record_is_newer(', 'return candidate_key > current_key',
        'return candidate.updated_at > current.updated_at',
    ), work_order, samples("read", (
        *((label, ((1, old), (1, new)), False, "prefer remote on equal time")
          for label, old, new in (("legacy-pair", None, None), ("legacy-mirror", None, (3, 2)),
                                  ("legacy-remote", (3, 2), None))),
        ("stale-remote-seq", ((1, (3, 2)), (2, (3, 1))), False, "use time for ordered writes"),
    )))
    yield from cases(WORK, "seat-work-read-authority", (
        'def _select_record(', 'mirrored = _mirror_live(key, now_ns)',
        'if remote is not None and not _is_live(remote, now_ns):',
        'if remote_authoritative and remote is None and mirrored is not None and not mirrored.dirty:',
        'if remote is not None and (latest is None or _record_is_newer(remote, latest)):',
        'if latest is None or latest.work_state == "idle":', 'return SeatWorkStateRecord("idle", None)',
    ), work_read, samples("read-work-state", (
        ("redis-deleted-clean", (1000, ("working", 101), False, None, True),
         ("idle", None), "keep clean absent mirror"),
        ("redis-expired-clean", (1000, ("working", 101), False, ("blocked", 99), True),
         ("idle", None), "keep clean absent mirror"),
        ("preserve-dirty", (1000, ("working", 101), True, None, True),
         ("working", 101), "drop unflushed mirror"),
        ("preserve-dirty-at-ttl", (1000, ("working", 100), True, None, True),
         ("working", 100), "expire at boundary"),
        ("remote-at-ttl", (1000, None, False, ("blocked", 100), True),
         ("blocked", 100), "expire at boundary"),
        ("older-remote", (1000, ("working", 201), True, ("blocked", 200), True),
         ("working", 201), "prefer older remote"),
        ("idle-timestamp", (1000, ("working", 210), True, ("idle", 211), True),
         ("idle", None), "expose idle timestamp"),
    )))


def decide_batch(state, decision, fault):
    requested, records, _, _, _ = state
    ordered = tuple(dict.fromkeys(requested)) if fault != "repeat input IDs" else requested
    by_id = {row[0]: row for row in records}
    if any(aid not in by_id for aid in ordered):
        return requested, records, "missing", (), ()
    if any(by_id[aid][2] == "high" for aid in ordered) and fault != "allow high risk in batch":
        return requested, records, "high-risk", (), ()
    claimed = set()
    for aid in sorted(ordered, key=lambda aid: (by_id[aid][1], aid)):
        _, room, risk, status = by_id[aid]
        if status == decision and fault != "reclaim same decision":
            continue
        if status not in ("pending", decision):
            saved = tuple(by_id[row[0]] for row in records) if fault == "omit rollback" else records
            return requested, saved, "conflict", (), ()
        claimed.add(aid)
        by_id[aid] = aid, room, risk, decision
    saved = tuple(by_id[row[0]] for row in records)
    return requested, saved, "committed", ordered, tuple(aid for aid in ordered if aid in claimed)


def batch_cases():
    batch_anchors = (
        'ordered_ids = list(dict.fromkeys(str(a) for a in approval_ids))',
        'high_risk_ids = [aid for aid in ordered_ids if risk_by_id.get(aid) == "high"]',
        'process_ids = sorted(ordered_ids, key=lambda aid: (room_by_id[aid], aid))',
        'commit=False,', 'if approval_id not in claimed_transports:', 'await db.commit()',
        'except Exception:', 'await db.rollback()', 'return [results_by_id[aid] for aid in ordered_ids]',
    )
    for decision, inverse in (("approved", "rejected"), ("rejected", "approved")):
        def rows():
            for second_room in ("a", "b"):
                a = ("a", "a", "low", "pending")
                b = ("b", second_room, "low", "pending")
                updated = (a[:-1] + (decision,), b[:-1] + (decision,))
                for order in (("a", "b"), ("b", "a")):
                    requested = (order[0], order[1], order[0])
                    initial = (requested, (a, b), None, (), ())
                    yield (f"{second_room}-{order[0]}-dedupe", initial, (decision,),
                           (requested, updated, "committed", order, order), "repeat input IDs")
                    yield (f"{second_room}-{order[0]}-replay", initial, (decision, decision),
                           (requested, updated, "committed", order, ()), "reclaim same decision")
                conflicted = (a, b[:-1] + (inverse,))
                yield (f"{second_room}-rollback", (("b", "a"), conflicted, None, (), ()), (decision,),
                       (("b", "a"), conflicted, "conflict", (), ()), "omit rollback")
                high = (a, ("b", second_room, "high", "pending"))
                yield (f"{second_room}-high-risk", (("a", "b"), high, None, (), ()), (decision,),
                       (("a", "b"), high, "high-risk", (), ()), "allow high risk in batch")
        yield from cases(APPROVAL, f"approval-batch-{decision}", batch_anchors, decide_batch, rows(), gap=1200)


def approval_claim(state, decision, fault):
    loaded, current = state
    if loaded != "pending" and fault != "skip loaded terminal check":
        return (loaded if loaded == decision else "conflict"), "no-claim"
    if current != "pending" and fault != "overwrite after lost claim":
        return (current if current == decision else "conflict"), "refresh"
    return decision, "claimed"


def claim_cases():
    yield from cases(APPROVAL, "approval-claim-terminal", (
        'def terminal_or_conflict() -> Approval:', 'if approval.status == decision:',
        'raise ApprovalDecisionConflict(', 'if approval.status != "pending":',
        'return terminal_or_conflict()', '.where(Approval.id == approval.id, Approval.status == "pending")',
        'if claim.rowcount != 1:', 'await db.refresh(approval)', 'return terminal_or_conflict()',
    ), approval_claim, (
        (f"{decision}-{stage}-{stored}", (loaded, current), (decision,),
         (decision if stored == decision else "conflict", checkpoint), fault)
        for decision, stored in product(("approved", "rejected"), repeat=2)
        for stage, loaded, current, checkpoint, fault in (
            ("loaded", stored, stored, "no-claim", "skip loaded terminal check"),
            ("lost-claim", "pending", stored, "refresh", "overwrite after lost claim"),
        )
    ))


def proxy_identity(state, action, fault):
    peer, hops = state
    peer_name, peer_trusted = peer
    if not hops or (not peer_trusted and fault != "ignore direct peer trust"):
        return peer_name
    if fault == "ignore right-to-left order":
        hops = hops[::-1]
    for name, trusted, valid in reversed(hops):
        if not trusted:
            return name if valid or fault == "keep malformed hop" else peer_name
    return hops[-1 if fault == "choose last trusted hop" else 0][0]


def proxy_cases():
    yield from cases(PROXY, "auth-proxy-client", (
        'if not forwarded or not _is_trusted_proxy(client_host):', 'if not hops:',
        'for hop in reversed(hops):', 'if not _is_trusted_proxy(hop):',
        'hop = hop if _unmapped_ip(hop) else client_host', 'return _rate_limit_bucket_key(hops[0])',
    ), proxy_identity, samples("resolve-client", (
        ("direct-untrusted", (("peer", False), (("origin", False, True),)), "peer", "ignore direct peer trust"),
        ("two-untrusted-hops", (("peer", True), (("left", False, True), ("right", False, True))),
         "right", "ignore right-to-left order"),
        ("trusted-suffix", (("peer", True), (("left", False, True), ("right", False, True), ("tail", True, True))),
         "right", "ignore right-to-left order"),
        ("trusted-chain", (("peer", True), (("first", True, True), ("last", True, True))),
         "first", "choose last trusted hop"),
        ("invalid-right", (("peer", True), (("origin", False, True), ("invalid", False, False))),
         "peer", "keep malformed hop"),
        ("invalid-before-trusted-suffix", (("peer", True), (("invalid", False, False), ("tail", True, True))),
         "peer", "keep malformed hop"),
    )))


TRANSITIONS = (
    *document_request_cases(),
    *document_inventory_cases(),
    *document_lookup_cases(),
    *create_transaction_cases(),
    *protocol_cases(),
    *artifact_cases(),
    *egress_cases(),
    *dialogue_cases(),
    *pairing_cases(),
    *renewal_cases(),
    *work_cases(),
    *batch_cases(),
    *claim_cases(),
    *proxy_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
