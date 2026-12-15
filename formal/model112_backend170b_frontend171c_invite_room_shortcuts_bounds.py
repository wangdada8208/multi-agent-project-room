"""Invite admission, document access, and room keyboard models for #505 and #504."""

from collections import defaultdict
from dataclasses import dataclass, replace
from unicodedata import category

from model67util import SourceCase, TransitionCase

MODEL = "wave175a-backend170b-frontend171c-invite-room-shortcuts"
INVITES = "backend/app/api/invites_support.py"
PERMISSIONS = "backend/app/api/permissions.py"
KNOWLEDGE = "backend/app/knowledge/routes.py"
TEXT = "backend/app/core/text.py"
ROOM_SHORTCUTS = "frontend/src/lib/domain/roomShortcuts.ts"
PAGE = "frontend/src/pages/RoomPage.tsx"
COMPOSER = "frontend/src/components/room/Composer.tsx"
MENU_KEYS = "frontend/src/components/room/composerMenuKeys.ts"
COMMAND_MENU = "frontend/src/components/room/ComposerCommandMenu.tsx"
MENTION_PICKER = "frontend/src/components/room/MentionPicker.tsx"
DOC_FUNCTIONS = {"create": "create_doc", "list": "list_docs", "search": "search_docs", "get": "get_doc"}


def case(name, path, fragments, initial, expected, transition, mutation, *, event="evaluate"):
    def step(value, action, broken):
        return transition(value, mutation if broken else "")

    source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap=1600)
    return TransitionCase(path, source, initial, (event,), step, expected)


@dataclass(frozen=True)
class InviteRead:
    dialect: str
    cached: str
    current: str
    active: int = 0
    rows: tuple[tuple[str, str, int | None], ...] = ()


def pending_guard(state, mutation):
    locking = state.dialect == "postgresql" and mutation != "omit lock"
    reads = ("locked invite",) if locking else ("plain invite",)
    if locking and mutation == "split lock and refresh":
        reads = ("lock", "plain invite")
    invite = state.cached if mutation == "read cached invite" else state.current
    if invite != "open" and mutation != f"ignore {invite}":
        return (404 if invite == "missing" else 410, reads)
    active = state.active + sum(
        (token == "target" or mutation == "drop token filter")
        and (status == "pending" or mutation == "drop status filter")
        and (expires is None or expires > 0 or mutation == "count expired"
             or (expires == 0 and mutation == "include deadline"))
        for token, status, expires in state.rows
    )
    limit = 65 if mutation == "allow full queue" else 64
    return (429 if active >= limit else 200, (*reads, "count"))


def direct_invite(state, mutation):
    existing, active, revoking, role = state
    if existing and mutation != "skip existing":
        return "already in room"
    if not active and mutation != "skip active check":
        return "account unavailable"
    if revoking and mutation != "skip revocation":
        return "revocation pending"
    return ("permission committed", role)


def knowledge_access(state, mutation):
    endpoint, role, xmtp, valid_request = state
    calls = ()
    if endpoint == "list" and not valid_request and mutation != "skip pagination":
        return (422, calls)
    calls = ("require role",)
    if (role == "none" or (endpoint == "create" and role == "viewer")) and mutation != "skip role":
        return (403, calls)
    calls += ("read transport",)
    if xmtp and mutation != "skip transport":
        return (409, calls)
    if not valid_request and mutation not in ("skip pagination", "skip endpoint validation"):
        return (403 if endpoint == "create" else 422, calls)
    return (200, (*calls, endpoint))


def backend_cases():
    guard = "async def _pending_redemption_guard("
    load = "invite_stmt.execution_options(populate_existing=True)"
    lock = '.cte("pending_invite_write_lock")'
    expiry = "(RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now)"
    for dialect, read in (("postgresql", "locked invite"), ("sqlite", "plain invite")):
        for status, code, fragment in (
            ("missing", 404, "if invite is None:"),
            ("revoked", 410, "if invite.revoked_at is not None:"),
            ("expired", 410, "if as_utc(now) >= as_utc(invite.expires_at):"),
        ):
            state = InviteRead(dialect, "open", status)
            yield case(f"{dialect}-refreshes-{status}-invite", INVITES, (guard, load, fragment),
                       state, (code, (read,)), pending_guard, "read cached invite")
    for mutation in ("omit lock", "split lock and refresh"):
        yield case(mutation.replace(" ", "-"), INVITES,
                   (guard, ".with_for_update()", lock, "invite_stmt = select(invite_row)", load),
                   InviteRead("postgresql", "open", "open"), (200, ("locked invite", "count")),
                   pending_guard, mutation)
    for name, row, expected, mutation, fragment in (
        ("expired", ("target", "pending", -1), 200, "count expired", expiry),
        ("at-deadline", ("target", "pending", 0), 200, "include deadline", expiry),
        ("other-token", ("other", "pending", 1), 200, "drop token filter", "RoomInviteRedemption.token == token,"),
        ("nonpending", ("target", "approved", 1), 200, "drop status filter", 'RoomInviteRedemption.status == "pending",'),
        ("future", ("target", "pending", 1), 429, "allow full queue", expiry),
        ("no-expiry", ("target", "pending", None), 429, "allow full queue", expiry),
    ):
        yield case(f"queue-{name}-at-capacity", INVITES,
                   (guard, fragment, "if (pending or 0) >= MAX_PENDING_REDEMPTIONS_PER_TOKEN:"),
                   InviteRead("postgresql", "open", "open", 63, (row,)),
                   (expected, ("locked invite", "count")), pending_guard, mutation)
    for name, state, outcome, mutation, fragment in (
        ("inactive", (False, False, False, "member"), "account unavailable", "skip active check", "if not target_user.is_active:"),
        ("inactive-revoking", (False, False, True, "viewer"), "account unavailable", "skip active check", "if not target_user.is_active:"),
        ("existing-inactive", (True, False, False, "viewer"), "already in room", "skip existing", "if existing:"),
        ("active-revoking", (False, True, True, "member"), "revocation pending", "skip revocation", "if await active_revocation_for_room_user("),
    ):
        yield case(f"direct-invite-{name}", PERMISSIONS,
                   ("async def invite_member(", fragment, "db.add(perm)", "await db.commit()"),
                   state, outcome, direct_invite, mutation)
    for endpoint, role_check in (
        ("create", '_member_perm = await require_role(room_id, current_user, db, min_role="member")'),
        ("list", "_perm = await require_role(room_id, current_user, db)"),
        ("search", "_perm = await require_role(room_id, current_user, db)"),
        ("get", "_perm = await require_role(room_id, current_user, db)"),
    ):
        fragments = (f"async def {DOC_FUNCTIONS[endpoint]}", role_check, "await _reject_encrypted_room(db, room_id)")
        yield case(f"knowledge-{endpoint}-denied-before-transport", KNOWLEDGE, fragments,
                   (endpoint, "viewer" if endpoint == "create" else "none", True, True),
                   (403, ("require role",)), knowledge_access, "skip role")
        yield case(f"knowledge-{endpoint}-xmtp", KNOWLEDGE, (*fragments, f"knowledge_service.{DOC_FUNCTIONS[endpoint]}"),
                   (endpoint, "member", True, True), (409, ("require role", "read transport")),
                   knowledge_access, "skip transport")
    for endpoint, fragment, expected in (
        ("list", "_reject_noncanonical_doc_pagination(request, limit, offset)", (422, ())),
        ("search", "_reject_unclean_doc_search_query(q)", (422, ("require role", "read transport"))),
        ("create", "if payload.author_id is not None and payload.author_id != current_user.id:",
         (403, ("require role", "read transport"))),
    ):
        yield case(f"knowledge-{endpoint}-invalid-request", KNOWLEDGE, (f"async def {DOC_FUNCTIONS[endpoint]}", fragment),
                   (endpoint, "member", False, False), expected, knowledge_access,
                   "skip pagination" if endpoint == "list" else "skip endpoint validation")


def invisible_modifier(char):
    point = ord(char)
    return point in (0x034F, 0x180F) or any(
        low <= point <= high
        for low, high in ((0x17B4, 0x17B5), (0x180B, 0x180D), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
    )


def text_allowed(state, mutation):
    field, value = state
    if field == "document title":
        joiners = "" if mutation == "reject joiners" else "\u200c\u200d"
        if mutation != "allow control metadata" and any(
            category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} and c not in joiners for c in value
        ):
            return False
        return mutation == "ignore visible ink" or any(
            c.isprintable() and not c.isspace() and c not in "\u115f\u1160\u2800\u3164\uffa0"
            and not invisible_modifier(c) for c in value
        )
    joiners = "\u200c\u200d" if mutation == "keep joiners" else ""
    if mutation != "allow control metadata" and any(
        (category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} or (not c.isprintable() and not c.isspace()))
        and c not in joiners for c in value
    ):
        return False
    if mutation != "allow visually blank metadata" and any(c in "\u115f\u1160\u2800\u3164\uffa0" for c in value):
        return False
    return (mutation == "allow modifiers") or not any(invisible_modifier(c) for c in value)


def unicode_cases():
    for field, path, fragments in (
        ("template_key", "backend/app/api/rooms.py", ('value = settings["template_key"]', "or has_invisible_metadata_chars(value)")),
        ("author_id", "backend/app/api/templates.py", ('author_id = entry.get("author_id")', "or has_invisible_metadata_chars(author_id)")),
        ("source_approval_id", "backend/app/api/templates.py", ('for optional in ("source_approval_id", "doc_id"):', "or has_invisible_metadata_chars(opt)")),
        ("doc_id", "backend/app/api/templates.py", ('for optional in ("source_approval_id", "doc_id"):', "or has_invisible_metadata_chars(opt)")),
        ("routine-id", "backend/app/routines/schemas.py", ('rid = item.get("id")', "_is_clean_identifier(rid, MAX_ROUTINE_ID_CHARS)")),
        ("seat_ref", "backend/app/routines/schemas.py", ('seat_ref = item.get("seat_ref")', "_is_clean_identifier(seat_ref, MAX_SEAT_REF_CHARS)")),
    ):
        for label, mark in (("cgj", "\u034f"), ("mongolian-selector", "\u180f"),
                            ("emoji-selector", "\ufe0f"), ("supplementary-selector", "\U000e0100")):
            yield case(f"{field}-rejects-{label}", path, fragments, (field, "a" + mark + "b"),
                       False, text_allowed, "allow modifiers")
    yield case("machine-metadata-rejects-joiners", TEXT,
               ("def has_invisible_identity_chars(", "not ch.isprintable() and not ch.isspace()",
                "def has_invisible_metadata_chars("),
               ("seat_ref", "a\u200db"), False, text_allowed, "keep joiners")
    yield case("document-title-keeps-meaningful-joiner", TEXT,
               ("def metadata_text_is_clean(", "if char in _MEANINGFUL_JOINERS or (allow_newline"),
               ("document title", "a\u200db"), True, text_allowed, "reject joiners")
    for label, mark, fragment in (
        ("khmer-selector-start", "\u17b4", "or 0x17B4 <= cp <= 0x17B5"),
        ("khmer-selector-end", "\u17b5", "or 0x17B4 <= cp <= 0x17B5"),
        ("mongolian-selector-start", "\u180b", "or 0x180B <= cp <= 0x180D"),
        ("mongolian-selector-end", "\u180d", "or 0x180B <= cp <= 0x180D"),
        ("supplementary-selector-end", "\U000e01ef", "or 0xE0100 <= cp <= 0xE01EF"),
    ):
        yield case(f"machine-metadata-rejects-{label}", TEXT,
                   ("def is_invisible_unicode_modifier(", fragment),
                   ("seat_ref", "a" + mark + "b"), False, text_allowed, "allow modifiers")
    yield case("machine-metadata-rejects-bidi-control", TEXT,
               ("def has_invisible_identity_chars(", 'unicodedata.category(ch) in ("Cf", "Cc")',
                "def has_invisible_metadata_chars("),
               ("seat_ref", "a\u202eb"), False, text_allowed, "allow control metadata")
    yield case("machine-metadata-rejects-visually-blank", TEXT,
               ("def has_invisible_identity_chars(", "or ch in _VISUALLY_BLANK_CHARS", "def has_invisible_metadata_chars("),
               ("seat_ref", "a\u2800b"), False, text_allowed, "allow visually blank metadata")
    for mark in ("\ufe0f", "\u034f", "\u2800"):
        yield case(f"document-title-no-visible-ink-{ord(mark):x}", KNOWLEDGE,
                   ("def _title_is_clean(", "if normalize_visible_name(value) is None:"),
                   ("document title", mark), False, text_allowed, "ignore visible ink")


@dataclass(frozen=True)
class Key:
    key: str
    control: bool = False
    meta: bool = False
    shift: bool = False
    alt: bool = False
    composing: bool = False
    ime229: bool = False
    prevented: bool = False
    repeat: bool = False
    editing: bool = False
    overlay: bool = False
    can_compose: bool = True


SHORTCUT_GUARDS = (
    ("prevented", "event.defaultPrevented"),
    ("composing", "event.isComposing"),
    ("ime229", "event.keyCode === 229"),
    ("repeat", "event.repeat"),
    ("alt", "event.altKey"),
    ("editing", "context.editing"),
    ("overlay", "context.overlayOpen"),
)


def room_shortcut(key, mutation):
    if any(getattr(key, field) and field != mutation for field, _ in SHORTCUT_GUARDS):
        return None
    if not key.can_compose and mutation == "inspector requires composer":
        return None
    if key.control or key.meta:
        if key.key == "." and (not key.shift or mutation == "shifted inspector") and (
            key.control != key.meta or mutation == "both inspector modifiers"
        ):
            return "inspector"
        return None
    if not key.can_compose and mutation != "ignore composer lock":
        return None
    if key.key == "/" and (not key.shift or mutation == "shifted slash"):
        return "slash"
    if key.key == "@" and (not key.shift or mutation != "reject shifted mention"):
        return "mention"
    return None


def shortcut_cases():
    for name, key in (("slash", Key("/")), ("mention", Key("@", shift=True)),
                      ("control-dot", Key(".", control=True)), ("meta-dot", Key(".", meta=True))):
        for field, fragment in SHORTCUT_GUARDS:
            yield case(f"{name}-blocked-by-{field}", ROOM_SHORTCUTS, ("export function roomShortcut(", fragment),
                       replace(key, **{field: True}), None, room_shortcut, field)
    for name, key, expected, mutation, fragment in (
        ("locked-slash", Key("/", can_compose=False), None, "ignore composer lock", "if (!context.canCompose) return null;"),
        ("locked-mention", Key("@", can_compose=False), None, "ignore composer lock", "if (!context.canCompose) return null;"),
        ("inspector-with-locked-composer", Key(".", meta=True, can_compose=False), "inspector", "inspector requires composer", 'if (event.ctrlKey || event.metaKey) {'),
        ("dual-modifier-dot", Key(".", meta=True, control=True), None, "both inspector modifiers", "event.ctrlKey !== event.metaKey"),
        ("shifted-dot", Key(".", meta=True, shift=True), None, "shifted inspector", '!event.shiftKey && event.ctrlKey !== event.metaKey'),
        ("shifted-slash", Key("/", shift=True), None, "shifted slash", 'event.key === "/" && !event.shiftKey'),
        ("shifted-mention", Key("@", shift=True), "mention", "reject shifted mention", 'if (event.key === "@") return "mention";'),
    ):
        fragments = ("export function roomShortcut(", fragment)
        if name == "inspector-with-locked-composer":
            fragments += ("if (!context.canCompose) return null;",)
        yield case(name, ROOM_SHORTCUTS, fragments,
                   key, expected, room_shortcut, mutation)


def room_dispatch(state, mutation):
    key, room, opening, pending, error, composer_handled, inspector_open = state
    for blocked, label in ((not room, "missing room"), (opening, "invite accepting"),
                           (pending, "pending approval"), (error, "room error")):
        if blocked and mutation != label:
            return (None, False)
    action = room_shortcut(key, "")
    if action == "inspector":
        if inspector_open:
            return ("close" if mutation != "always open inspector" else "open", True)
        return ("open" if mutation != "never open inspector" else None, True)
    handled = composer_handled or mutation == "always prevent"
    if mutation == "ignore composer handoff":
        handled = False
    return (action, bool(action) and handled)


def page_cases():
    for position, name in enumerate(("missing room", "invite accepting", "pending approval", "room error"), 1):
        state = [Key("/"), True, False, False, False, True, False]
        state[position] = position != 1
        yield case(f"page-{name.replace(' ', '-')}", PAGE,
                   ("const handleRoomKey = useEffectEvent(", "if (!room || workspace.inviteAccepting || workspace.pendingApproval || workspace.roomError) return;"),
                   tuple(state), (None, False), room_dispatch, name)
    yield case("page-keeps-default-when-composer-declines", PAGE,
               ("} else if (composerShortcuts.current?.open(action)) {", "event.preventDefault();"),
               (Key("@"), True, False, False, False, False, False),
               ("mention", False), room_dispatch, "always prevent")
    yield case("page-prevents-default-when-composer-accepts", PAGE,
               ("} else if (composerShortcuts.current?.open(action)) {", "event.preventDefault();"),
               (Key("@"), True, False, False, False, True, False),
               ("mention", True), room_dispatch, "ignore composer handoff")
    yield case("page-opens-closed-inspector", PAGE,
               ('if (action === "inspector") {', "if (showInspector) closeInspector();", "else openPeek();"),
               (Key(".", meta=True), True, False, False, False, False, False),
               ("open", True), room_dispatch, "never open inspector")
    yield case("page-closes-open-inspector", PAGE,
               ('if (action === "inspector") {', "if (showInspector) closeInspector();", "else openPeek();"),
               (Key(".", meta=True), True, False, False, False, False, True),
               ("close", True), room_dispatch, "always open inspector")


@dataclass(frozen=True)
class Menu:
    kind: str
    items: tuple[tuple[str, str, bool], ...] = ()
    index: int = 0
    text: str = "@name"
    cursor: int = 5
    snapshot: tuple[str, int] | None = None
    mention_dismissed: bool = False
    active: str = ""


MENU_ACTIONS = {"Escape": "dismiss", "ArrowDown": "next", "ArrowUp": "previous",
                "Enter": "confirm", "Tab": "complete"}


def menu_key(key, mutation):
    if any(getattr(key, m) and mutation != m for m in ("shift", "control", "meta", "alt")):
        return None
    return MENU_ACTIONS.get(key.key)


def composer_menu_action(key, mutation):
    if any(getattr(key, field) and mutation != field for field in ("prevented", "composing", "ime229")):
        return None
    return menu_key(key, mutation)


def menu_step(state, action, mutation):
    if action == "dismiss":
        return replace(state,
                       snapshot=None if mutation == "forget dismissal snapshot" else (state.text, state.cursor),
                       mention_dismissed=state.kind == "mention")
    if state.kind == "mention" and mutation != "use input order":
        order = {"shortcut": 0, "cloud": 1, "local": 1, "human": 2}
        items = sorted(state.items, key=lambda item: order[item[1]])
    else:
        items = state.items
    enabled = [item for item in items if not item[2] or mutation == "include disabled"]
    if action in ("confirm", "complete"):
        if not enabled:
            return state
        return replace(state, active=enabled[state.index % len(enabled)][0])
    if not enabled:
        return replace(state, index=1) if mutation == "move empty menu" else state
    direction = 1 if action == "next" else -1
    index = state.index % len(enabled) + direction
    if mutation == "clamp at edge":
        index = min(max(index, 0), len(enabled) - 1)
    return replace(state, index=index % len(enabled), active=enabled[index % len(enabled)][0])


def menu_visibility(state, action, mutation):
    explicit = state.mention_dismissed and state.kind == "mention"
    snapshot = state.snapshot
    if action == "move cursor" and mutation == "clear mention dismissal on cursor":
        explicit = False
    if action == "type" and mutation != "keep dismissal after edit":
        explicit = False
        snapshot = None
    if mutation == "keep dismissal after edit":
        return False
    if mutation == "suppress forever" and snapshot is not None:
        return False
    snapshot_match = bool(snapshot) and mutation != "ignore snapshot" and snapshot == (state.text, state.cursor)
    return not (explicit or snapshot_match)


def menu_cases():
    for field in ("prevented", "composing", "ime229"):
        yield case(f"menu-composer-blocked-by-{field}", COMPOSER,
                   ("if (e.defaultPrevented || composing || e.nativeEvent.isComposing || e.keyCode === 229) return;",
                    "const action = composerMenuKey(e);"),
                   replace(Key("ArrowDown"), **{field: True}), None, composer_menu_action, field)
    for name, field in (("shift", "shiftKey"), ("control", "ctrlKey"), ("meta", "metaKey"), ("alt", "altKey")):
        for key in ("Escape", "ArrowUp", "ArrowDown", "Enter", "Tab"):
            yield case(f"menu-{name}-{key.lower()}-uses-default", MENU_KEYS,
                       (f"event.{field}", f'case "{key}":'), Key(key, **{name: True}),
                       None, menu_key, name)
    items = (("human", "human", False), ("paused", "cloud", True), ("all", "shortcut", False),
             ("ready", "local", False))
    command_items = tuple((action, "command", False) for action in ("checklist", "search", "invite", "lock", "handoff"))
    for key, initial, expected, mutation, path, fragments in (
        ("ArrowDown", Menu("mention", items, text="@", cursor=1), (1, "ready"), "include disabled", COMPOSER,
         ("groupMentionCandidates(matches)", "group.items.filter((item) => !item.disabled)")),
        ("ArrowUp", Menu("mention", items, text="@", cursor=1), (2, "human"), "clamp at edge", MENU_KEYS,
         ('export function moveComposerOption(', "index % count", "count - 1")),
        ("Tab", Menu("mention", items, text="@", cursor=1), (0, "all"), "use input order", MENTION_PICKER,
         ('item.actor === "shortcut"', 'item.actor === "human"', "items.filter(matches)")),
        ("Tab", Menu("mention", (("paused", "cloud", True),), text="@", cursor=1), (0, ""), "include disabled", MENTION_PICKER,
         ('role="option"', "aria-selected={activeId === item.id} disabled={item.disabled}")),
        ("ArrowDown", Menu("mention"), (0, ""), "move empty menu", COMPOSER,
         ("if (selectable.length > 0) {", "moveComposerOption(index, selectable.length, action)")),
        ("ArrowDown", Menu("command", command_items, 4, "/", 1),
         (0, "checklist"), "clamp at edge", COMPOSER,
         ("setCommandActiveIndex((commandActiveIndex + direction + commandMatches.length) % commandMatches.length);",)),
        ("ArrowUp", Menu("command", command_items, 0, "/", 1),
         (4, "handoff"), "clamp at edge", COMMAND_MENU,
         ("items.map((action)", "tabIndex={-1}", "aria-selected={activeId === action.id}")),
    ):
        yield case(f"{initial.kind}-{key.lower()}-{mutation.replace(' ', '-')}", path, fragments,
                   initial, replace(initial, index=expected[0], active=expected[1]),
                   lambda state, broken, action=MENU_ACTIONS[key]: menu_step(state, action, broken),
                   mutation, event=MENU_ACTIONS[key])
    for kind, text, cursor in (("command", "/search", 7), ("mention", "@name", 5), ("mention", "@name more", 5)):
        initial = Menu(kind, text=text, cursor=cursor)
        yield case(f"{kind}-escape-preserves-draft-{len(text)}", COMPOSER,
                   ('if (action === "dismiss") {', 'if (hasPicker && e.key === "Escape") setDismissed(true);',
                    "setMenuDismissedAt({ text: e.currentTarget.value, cursor: e.currentTarget.selectionStart });"),
                   initial, replace(initial, snapshot=(text, cursor), mention_dismissed=kind == "mention"),
                   lambda state, broken: menu_step(state, "dismiss", broken), "forget dismissal snapshot",
                   event="dismiss")
    suppression = "menuDismissedAt.text === text && menuDismissedAt.cursor === cursor"
    clearing = ("const updateText = (next: string, selection: number) => {", "setDismissed(false);",
                "setCommandDismissed(false);", "setMenuDismissedAt(null);")
    for name, initial, action, expected, mutation, fragments in (
        ("command-rerender-stays-closed", Menu("command", text="/", cursor=1, snapshot=("/", 1)),
         "rerender", False, "ignore snapshot", ("const commandSuppressed = commandDismissed ||", suppression)),
        ("command-cursor-change-reopens", Menu("command", text="/search", cursor=3, snapshot=("/search", 7)),
         "move cursor", True, "suppress forever", ("const commandSuppressed = commandDismissed ||", suppression)),
        ("command-text-change-reopens", Menu("command", text="/搜", cursor=2, snapshot=("/", 1)),
         "type", True, "keep dismissal after edit", clearing),
        ("mention-text-change-reopens", Menu("mention", text="@namex", cursor=6,
                                             snapshot=("@name", 5), mention_dismissed=True),
         "type", True, "keep dismissal after edit", clearing),
        ("mention-cursor-change-stays-dismissed", Menu("mention", text="@name", cursor=4,
                                                       snapshot=("@name", 5), mention_dismissed=True),
         "move cursor", False, "clear mention dismissal on cursor",
         ("const mentionSuppressed = dismissed ||", suppression)),
    ):
        yield case(name, COMPOSER, fragments, initial, expected,
                   lambda state, broken, menu_action=action: menu_visibility(state, menu_action, broken),
                   mutation, event=action)


CASES = (*backend_cases(), *unicode_cases(), *shortcut_cases(), *page_cases(), *menu_cases())
SOURCE_CASES = defaultdict(list)
for item in CASES:
    SOURCE_CASES[item.path].append(item.source)


def run_checks(*, mutate=False):
    return [item.run(MODEL, mutate=mutate) for item in CASES]
