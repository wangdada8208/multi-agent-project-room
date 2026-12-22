"""Wave 181A bounded keyboard, filter, onboarding and settings page contracts."""

from collections import defaultdict
from itertools import product

from model67util import SourceCase, TransitionCase

MODEL = "wave181a-frontend-approvals-agents-helper-settings"
APPROVALS = "frontend/src/pages/ApprovalsPage.tsx"
AGENTS = "frontend/src/pages/AgentsPage.tsx"
HELPER = "frontend/src/pages/HelperPage.tsx"
SETTINGS = "frontend/src/pages/SettingsPage.tsx"
HOME = "frontend/src/pages/HomePage.tsx"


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


def move(ids, current, delta, *, wrap=True):
    if not ids:
        return current
    if current not in ids:
        return ids[0 if delta == 1 else -1]
    index = ids.index(current) + delta
    return ids[index % len(ids) if wrap else min(len(ids) - 1, max(0, index))]


def approval_keys(state, key, fault):
    rows, queued, guard, mode, current, scheduled = state
    if guard is not None and fault != f"omit {guard} suppression":
        return state
    if key.startswith("repeat-"):
        key = key.removeprefix("repeat-")
        if key in ("a", "r", "1", "2") and fault != "allow repeated decision":
            return state
    if mode == "confirm" and key in ("j", "k", "arrowdown", "arrowup", "a") and fault != "allow keys during confirmation":
        return state

    def outcome(new_mode, new_current, new_scheduled=scheduled):
        return rows, queued, guard, new_mode, new_current, new_scheduled

    selectable = tuple(row for row in rows if row not in queued or fault == "navigate queued items")
    if key in ("j", "arrowdown", "k", "arrowup"):
        delta = 1 if key in ("j", "arrowdown") else -1
        target = move(selectable, current, delta, wrap=fault != "clamp triage")
        return outcome("browse", target) if selectable else state
    if key == "escape" and mode == "confirm":
        return state if fault == "ignore cancel" else outcome("browse", current)
    if current not in selectable:
        return state
    if key == "r" and mode == "browse" and fault != "skip rejection preview":
        return outcome("confirm", current)
    if key == "r" or (mode == "browse" and key in ("a", "1", "2")):
        decision = "approve" if key in ("a", "1") else "reject"
        # The source rotates the filtered list from the decided card.
        index = rows.index(current)
        candidates = rows[index + 1:] + rows[:index]
        next_item = next((item for item in candidates if item in selectable), current)
        return rows, (*queued, current), guard, "browse", next_item, (*scheduled, (current, decision))
    return state


def approval_key_cases():
    anchors = (
        'if (event.isComposing || event.keyCode === 229 || isEditableShortcutTarget(event.target) || hasOpenModalLayer()) return;',
        'if (event.metaKey || event.ctrlKey || event.altKey) return;',
        'if (isInteractiveApprovalTarget(event.target)) return;',
        'if (event.repeat && ["a", "r", "1", "2"].includes(key))',
        'if (triage.mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a"))',
        'if (key === "j" || key === "arrowdown")', 'moveTriage(1)',
        'else if (key === "k" || key === "arrowup")', 'moveTriage(-1)',
    )
    rows = ("a", "b", "c")
    guards = ("composition", "ime-229", "editable", "modal", "meta", "ctrl", "alt", "interactive")
    yield from cases(APPROVALS, "approvals-key-suppression", anchors, approval_keys, (
        (f"{guard}-{key}", (rows, (), guard, "browse", "b", ()), (key,), (rows, (), guard, "browse", "b", ()),
         f"omit {guard} suppression")
        for guard, key in product(guards, ("j", "k", "a"))
    ))
    yield from cases(APPROVALS, "approvals-key-wrap", (
        'function moveTriage(delta: -1 | 1)', 'if (selectableItems.length === 0) return;',
        'selectableItems.findIndex((item) => item.id === triage.itemId)',
        '(currentIndex + delta + selectableItems.length) % selectableItems.length',
        'setTriage({ mode: "browse", itemId: next.id });',
    ), approval_keys, (
        (f"{key}-{current}", (rows, (), None, "browse", current, ()), (key,),
         (rows, (), None, "browse", expected, ()), "clamp triage")
        for key, current, expected in (("j", "c", "a"), ("k", "a", "c"), ("arrowdown", "c", "a"), ("arrowup", "a", "c"))
    ))
    yield from cases(APPROVALS, "approvals-skip-queued", (
        'const selectableItems = useMemo(() => filteredItems.filter((item) => (',
        '!decisionQueue.entries[item.id]', 'function moveTriage(delta: -1 | 1)',
        'selectableItems.findIndex((item) => item.id === triage.itemId)',
    ), approval_keys, (
        (f"{key}-{current}", (rows, ("b",), None, "browse", current, ()), (key,),
         (rows, ("b",), None, "browse", expected, ()), "navigate queued items")
        for key, current, expected in (("j", "a", "c"), ("k", "c", "a"), ("arrowdown", "a", "c"), ("arrowup", "c", "a"))
    ), gap=2000)
    yield from cases(APPROVALS, "approvals-rejection-panel", (
        'function confirmRejectCurrent()', 'if (triage.mode !== "confirm-reject") return;',
        'handleDecide(item, "reject")', 'function cancelRejectPreview(itemId?: string)',
        'function requestRejectCurrent()', 'confirmRejectCurrent();',
        'setTriage({ mode: "confirm-reject", itemId: item.id })',
    ), approval_keys, (
        *((f"lock-{key}", (rows, (), None, "browse", "b", ()), ("r", key),
           (rows, (), None, "confirm", "b", ()), "allow keys during confirmation")
          for key in ("j", "k", "arrowdown", "arrowup")),
        ("first-r-previews", (rows, (), None, "browse", "b", ()), ("r",),
         (rows, (), None, "confirm", "b", ()), "skip rejection preview"),
        ("second-r-confirms", (rows, (), None, "browse", "b", ()), ("r", "r"),
         (rows, ("b",), None, "browse", "c", (("b", "reject"),)), "skip rejection preview"),
        ("escape-clears-preview", (rows, (), None, "browse", "b", ()), ("r", "escape"),
         (rows, (), None, "browse", "b", ()), "ignore cancel"),
    ))
    yield from cases(APPROVALS, "approvals-repeat-decision", anchors, approval_keys, (
        (key, (rows, (), None, "browse", "b", ()), (f"repeat-{key}",),
         (rows, (), None, "browse", "b", ()), "allow repeated decision")
        for key in ("a", "r", "1", "2")
    ))


def approval_select(state, action, fault):
    rows, queued, selected = state
    visible = tuple(aid for aid, kind in rows if action == "all" or kind == action or fault == "ignore filter")
    eligible = tuple(aid for aid in visible if aid not in queued or fault == "include queued items")
    if len(eligible) < 2 and fault != "retain selection below two":
        retained = ()
    else:
        retained = tuple(aid for aid in selected if aid in eligible or fault == "retain hidden selection")
    return visible, eligible, retained


def approval_select_cases():
    rows = (("h1", "human"), ("a1", "agent"), ("h2", "human"), ("a2", "agent"))
    for kind, visible in (("human", ("h1", "h2")), ("agent", ("a1", "a2"))):
        foreign = "a1" if kind == "human" else "h1"
        yield from cases(APPROVALS, f"approvals-batch-{kind}", (
            'if (filter === "all") return visibleGroups;',
            'items: group.items.filter((item) => item.kind === filter)',
            '.filter((group) => group.items.length > 0)',
            '!decisionQueue.entries[item.id]', 'const batchMode = selectableItems.length >= 2;',
            'if (!batchMode) return current.size === 0 ? current : new Set();',
            '[...current].filter((id) => selectableIds.has(id))',
        ), approval_select, samples(kind, (
            ("visible-only", (rows, (), ()), (visible, visible, ()), "ignore filter"),
            ("exclude-hidden-selection", (rows, (), (visible[0], foreign)),
             (visible, visible, (visible[0],)), "retain hidden selection"),
            ("first-queued", (rows, (visible[0],), (visible[1],)),
             (visible, (visible[1],), ()), "include queued items"),
            ("second-queued", (rows, (visible[1],), (visible[0],)),
             (visible, (visible[0],), ()), "retain selection below two"),
        )), gap=1850)


def agent_focus(state, key, fault):
    links, focus, enabled, guard = state
    if guard is not None and fault != f"omit {guard} suppression":
        return state
    if key == "/" and focus in ("body", *links):
        return (links, "search", enabled, guard) if enabled or fault == "force letter shortcuts" else state
    if focus == "body":
        if key in ("j", "k") and links and (enabled or fault == "force letter shortcuts"):
            return links, links[0 if key == "j" else -1], enabled, guard
        return state
    if focus not in links:
        return state
    if key in ("j", "k") and not enabled and fault != "force letter shortcuts":
        return state
    if key in ("home", "end"):
        return links, links[0 if key == "home" else -1], enabled, guard
    if key in ("j", "k", "arrowdown", "arrowup", "arrowleft", "arrowright"):
        delta = 1 if key in ("j", "arrowdown", "arrowright") else -1
        wrap = key not in ("j", "k")
        if fault == "invert wrap policy":
            wrap = not wrap
        return links, move(links, focus, delta, wrap=wrap), enabled, guard
    return state


def agent_focus_cases():
    quick = (
        'if (!shortcutsEnabled) return;', 'if (event.defaultPrevented || event.isComposing || event.keyCode === 229',
        'event.ctrlKey || event.altKey || event.metaKey || managing || hasOpenModalLayer()) return;',
        'if (isEditableShortcutTarget(event.target) || isEditableShortcutTarget(active)',
        'active?.closest(\'[role="menu"], [role="listbox"], [inert]\')) return;',
        'if (event.key === "/")', 'searchRef.current?.focus();', 'else if (active === document.body)',
        'const target = key === "j" ? links?.[0] : links?.[links.length - 1];',
    )
    links = ("first", "middle", "last")
    guards = ("prevented", "composition", "ime-229", "ctrl", "alt", "meta", "managing", "modal",
              "editable-target", "editable-focus", "menu", "listbox", "inert")
    yield from cases(AGENTS, "agents-quick-search", quick, agent_focus, (
        *((guard, (links, "body", True, guard), ("/",), (links, "body", True, guard), f"omit {guard} suppression")
          for guard in guards),
        *((f"disabled-{key}", (links, "body", False, None), (key,), (links, "body", False, None), "force letter shortcuts")
          for key in ("/", "j", "k")),
    ))
    yield from cases(AGENTS, "agents-focus-movement", (
        'if (!shortcutsEnabled && (key === "j" || key === "k")) return;',
        'const index = links.findIndex((link) => link === event.target);',
        'const next = key === "j" || key === "k"',
        'Math.max(0, Math.min(links.length - 1, index + delta))',
        '(index + delta + links.length) % links.length',
        'if (key === "arrowdown" || key === "arrowright" || key === "j") move(1);',
        'else if (key === "arrowup" || key === "arrowleft" || key === "k") move(-1);',
    ), agent_focus, (
        *((key, (links, focus, True, None), (key,), (links, expected, True, None), "invert wrap policy")
          for key, focus, expected in (("j", "last", "last"), ("k", "first", "first"),
                                       ("arrowdown", "last", "first"), ("arrowright", "last", "first"),
                                       ("arrowup", "first", "last"), ("arrowleft", "first", "last"))),
        ("disabled-j", (links, "first", False, None), ("j",), (links, "first", False, None), "force letter shortcuts"),
        ("disabled-k", (links, "last", False, None), ("k",), (links, "last", False, None), "force letter shortcuts"),
    ))


def agent_fleet(state, action, fault):
    failure, pending, rows, search = state
    query = search.strip().lower() if fault != "ignore query trimming" else search.lower()
    matches = tuple(
        name for name, room, label in rows
        if any(query in value.lower() for field, value in zip(("name", "room", "status"), (name, room, label))
               if fault != f"omit {field} match")
    )
    if failure and fault != "hide query error":
        return "error", ()
    if not rows and pending and fault != "hide loading":
        return "loading", ()
    if not rows:
        return ("no-matches" if fault == "hide empty fleet" else "empty"), ()
    if not matches:
        return ("empty" if fault == "conflate unmatched fleet" else "no-matches"), ()
    return "rows", matches


def agent_fleet_cases():
    rows = (("Robin", "Studio", "正在干活"), ("Scout", "Library", "空闲"))
    yield from cases(AGENTS, "agents-filter-empty", (
        'const term = search.trim().toLocaleLowerCase();',
        '[row.name, row.roomName, fleetStateCopy[row.state]].some((value) => value.toLocaleLowerCase().includes(term))',
        'const hasMatches = fleetGroups.some((group) => group.rows.length > 0);',
        '{summaryQuery.isError ?', 'summaryQuery.isPending && rows.length === 0 ?',
        'rows.length === 0 ?', '!hasMatches ?',
    ), agent_fleet, samples("render-fleet", (
        ("name", (False, False, rows, "robin"), ("rows", ("Robin",)), "omit name match"),
        ("room", (False, False, rows, "STUDIO"), ("rows", ("Robin",)), "omit room match"),
        ("state", (False, False, rows, "空闲"), ("rows", ("Scout",)), "omit status match"),
        ("trimmed-query", (False, False, rows, " studio "), ("rows", ("Robin",)), "ignore query trimming"),
        ("blank-query", (False, False, rows, "  "), ("rows", ("Robin", "Scout")), "ignore query trimming"),
        ("unmatched", (False, False, rows, "missing"), ("no-matches", ()), "conflate unmatched fleet"),
        ("empty", (False, False, (), ""), ("empty", ()), "hide empty fleet"),
        ("loading", (False, True, (), ""), ("loading", ()), "hide loading"),
        ("error-empty", (True, False, (), ""), ("error", ()), "hide query error"),
        ("error-cached", (True, False, rows, ""), ("error", ()), "hide query error"),
    )), gap=3500)


def agent_link(state, action, fault):
    room, seat, status = state
    if status == "needs_review":
        return room if fault == "omit review focus" else f"{room}?focus=review"
    if status in ("blocked", "working"):
        return room if fault == "omit assistant focus" else f"{room}?focus=assistant&seat={seat}"
    return room


def agent_link_cases():
    yield from cases(AGENTS, "agents-native-link-destination", (
        'if (row.state === "needs_review") return', '?focus=review',
        'if (row.state === "blocked" || row.state === "working")',
        '?focus=assistant&seat=', 'to={fleetHref(row)}',
    ), agent_link, samples("activate-link", (
        (status, ("room", "seat", status), f"room?{query}", fault)
        for status, query, fault in (
            ("needs_review", "focus=review", "omit review focus"),
            ("blocked", "focus=assistant&seat=seat", "omit assistant focus"),
            ("working", "focus=assistant&seat=seat", "omit assistant focus"),
        )
    )), gap=9000)


def helper_page(state, action, fault):
    width, mobile_browser, probe, stored_pairing = state
    mobile = width < 768 or mobile_browser
    if fault == "ignore mobile browser":
        mobile = width < 768
    if fault == "extend compact width to 768":
        mobile = width <= 768 or mobile_browser
    running = probe in ("paired", "unpaired")
    paired = probe == "paired" or (stored_pairing is not None and fault == "treat issued code as paired")
    step = "room" if paired else "pair" if running else "download"
    if fault == "skip pairing step" and step == "pair":
        step = "room"
    guide = not mobile and not paired
    receipt = not paired
    if fault == "hide receipt during pairing":
        receipt = False
    if fault == "show receipt after pairing":
        receipt = True
    request = guide or (mobile and not paired and fault == "issue pairing on phone")
    return mobile, step, request, guide, receipt, paired, stored_pairing if guide else None


def helper_page_cases():
    yield from cases(HELPER, "helper-guide-projection", (
        'const mobile = useViewportWidth() < 768 || isMobileBrowser();',
        'const running = helper.available;', 'const paired = helper.probe?.state === "running" && helper.probe.hello.paired;',
        'if (!mobile && !paired) ensurePairing(false);',
        'aria-label={paired ? "接入进度：进房帮忙" : running ? "接入进度：确认配对" : "接入进度：下载并打开"}',
        'mobile ? (', '<PairingPhone url=', ') : !paired ? (', '<PairingGuide',
        'pairing={pairing}', 'onGenerate={() => ensurePairing(true)}',
        '{paired ? <div className="helper-page__next">',
        '{!paired && <PermissionReceipt context="install" />}',
    ), helper_page, samples("render", (
        ("tablet-width", (767, False, "not-running", None),
         (True, "download", False, False, True, False, None), "issue pairing on phone"),
        ("desktop-cutoff", (768, False, "not-running", None),
         (False, "download", True, True, True, False, None), "extend compact width to 768"),
        ("desktop-cutoff-running", (768, False, "unpaired", "code"),
         (False, "pair", True, True, True, False, "code"), "extend compact width to 768"),
        ("wide-phone-browser", (1024, True, None, None),
         (True, "download", False, False, True, False, None), "ignore mobile browser"),
        ("phone-never-issues-pairing", (390, True, None, None),
         (True, "download", False, False, True, False, None), "issue pairing on phone"),
        ("wait-for-running", (1024, False, "not-running", "code"),
         (False, "download", True, True, True, False, "code"), "treat issued code as paired"),
        ("running-unpaired", (1024, False, "unpaired", "code"),
         (False, "pair", True, True, True, False, "code"), "skip pairing step"),
        ("desktop-before-pairing-receipt", (1024, False, "blocked", None),
         (False, "download", True, True, True, False, None), "hide receipt during pairing"),
        ("desktop-pairing-receipt", (1024, False, "unpaired", "code"),
         (False, "pair", True, True, True, False, "code"), "hide receipt during pairing"),
        ("phone-install-receipt", (390, True, None, None),
         (True, "download", False, False, True, False, None), "hide receipt during pairing"),
        ("desktop-paired", (1024, False, "paired", "code"),
         (False, "room", False, False, False, True, None), "show receipt after pairing"),
    )), gap=2300)


def helper_pairing_effect(state, action, fault):
    mobile, paired, calls = state
    signal = "cached-or-fetch" if action == "effect" else "force-new"
    if action == "effect" and (mobile or paired) and fault != "ignore effect guard":
        return state
    return mobile, paired, (*calls, signal if fault != "omit force refresh" else "cached-or-fetch")


def helper_effect_cases():
    yield from cases(HELPER, "helper-pairing-request", (
        'if (!mobile && !paired) ensurePairing(false);', 'onGenerate={() => ensurePairing(true)}',
    ), helper_pairing_effect, (
        ("phone-effect", (True, False, ()), ("effect",), (True, False, ()), "ignore effect guard"),
        ("paired-effect", (False, True, ()), ("effect",), (False, True, ()), "ignore effect guard"),
        ("desktop-regenerate", (False, False, ()), ("effect", "generate"),
         (False, False, ("cached-or-fetch", "force-new")), "omit force refresh"),
    ), gap=4400)


def password_submit(state, action, fault):
    current, new, confirmation, outcome = state
    errors = []
    if not current and fault != "accept empty current":
        errors.append("current")
    if (not new and fault != "accept empty new") or (0 < new < 8 and fault != "accept short new"):
        errors.append("next")
    if confirmation == "empty" and fault != "accept empty confirmation":
        errors.append("confirm")
    elif new and confirmation == "different" and fault != "accept mismatched confirmation":
        errors.append("confirm")
    if errors:
        return tuple(errors), errors[-1 if fault == "reverse field focus" else 0], False
    if outcome == "success":
        return (), None, fault == "retain passwords after success"
    field = {"current": "current", "length": "next", "minimum": "next"}.get(outcome)
    if field is not None and fault != "lose field error routing":
        return (field,), field, True
    return ("form",), None, True


def password_cases():
    yield from cases(SETTINGS, "settings-password-validation", (
        'return (["current", "next", "confirm"] as const).find((field) => errors[field]) ?? null;',
        'if (!currentPassword) errors.current', 'if (!newPassword) errors.next',
        'else if (newPassword.length < 8)', 'if (!confirmPassword) errors.confirm',
        'else if (newPassword && newPassword !== confirmPassword)',
        'const firstError = firstPasswordError(errors);', 'focusPasswordField(firstError);',
    ), password_submit, samples("submit", (
        ("missing-all", (False, 0, "empty", "success"), (("current", "next", "confirm"), "current", False), "reverse field focus"),
        ("missing-current", (False, 8, "same", "success"), (("current",), "current", False), "accept empty current"),
        ("missing-new", (True, 0, "different", "success"), (("next",), "next", False), "accept empty new"),
        ("missing-confirmation", (True, 8, "empty", "success"), (("confirm",), "confirm", False), "accept empty confirmation"),
        ("two-field-errors", (True, 7, "empty", "success"), (("next", "confirm"), "next", False), "reverse field focus"),
        *((f"new-length-{length}", (True, length, "same", "success"), (("next",), "next", False), "accept short new")
          for length in (1, 4, 7)),
        *((f"mismatched-length-{length}", (True, length, "different", "success"), (("confirm",), "confirm", False),
           "accept mismatched confirmation") for length in (8, 12, 32)),
    )), gap=3000)
    yield from cases(SETTINGS, "settings-password-result", (
        'await changePassword({ current_password: currentPassword, new_password: newPassword });',
        'setCurrentPassword("");', 'setNewPassword("");', 'setConfirmPassword("");', 'setPasswordDone(true);',
        'if (message.includes("当前密码"))', 'focusPasswordField("current");',
        'else if (message.includes("密码长度") || message.includes("至少"))', 'focusPasswordField("next");',
        'setPasswordFormError(message);', 'setPasswordBusy(false);',
    ), password_submit, samples("submit", (
        *((label, (True, 8, "same", label), ((field,), field, True), "lose field error routing")
          for label, field in (("current", "current"), ("length", "next"), ("minimum", "next"))),
        *((f"clear-{length}", (True, length, "same", "success"), ((), None, False), "retain passwords after success")
          for length in (8, 12, 32)),
    )))


def reset_flow(state, action, fault):
    value, panel, error, resets = state
    if action == "cancel":
        return value if fault == "retain confirmation on close" else "", False, False, resets
    if action in ("composing-enter", "ime229-enter", "non-enter") and fault != "omit keyboard guard":
        return state
    if value != "重设" and fault != "accept nonexact phrase":
        return value, panel, True, resets
    return "", False, False, resets + 1


def reset_cases():
    anchors = (
        'function closeResetPanel()', 'setConfirmingReset(false);', 'setResetConfirmation("");',
        'setResetConfirmationError("");', 'function confirmReset()', 'if (resetConfirmation !== RESET_WORD)',
        'resetLocalXmtpIdentity();', 'setVaultExists(hasEncryptedVault());', 'setUnlocked(hasUnlockedXmtpKey());',
        'closeResetPanel();',
    )
    yield from cases(SETTINGS, "settings-reset-exact-confirmation", anchors, reset_flow, samples("enter", (
        (name, (value, True, False, 0), (value, True, True, 0), "accept nonexact phrase")
        for name, value in (("empty", ""), ("prefix", "重"), ("leading", " 重设"), ("trailing", "重设 "),
                            ("other", "重置"), ("newline", "重设\n"))
    )))
    yield from cases(SETTINGS, "settings-reset-keyboard", (
        'if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;',
        'event.preventDefault();', 'confirmReset();',
    ), reset_flow, (
        (event, ("重设", True, False, 0), (event,), ("重设", True, False, 0), "omit keyboard guard")
        for event in ("composing-enter", "ime229-enter", "non-enter")
    ))
    yield from cases(SETTINGS, "settings-reset-cancel-clears", anchors, reset_flow, samples("cancel", (
        (name, (value, True, error, 0), ("", False, False, 0), "retain confirmation on close")
        for name, value, error in (("exact", "重设", False), ("partial", "重", False), ("error", "错", True))
    )))


def theme_change(theme, picked, fault):
    return theme if fault else picked


def session_controls(state, action, fault):
    confirming, other_open, logout_calls = state
    if action == "open-current":
        return True, other_open, logout_calls + (fault == "log out before confirmation")
    if action == "cancel-current":
        return False, other_open, logout_calls + (fault == "log out on cancel")
    if action == "confirm-current" and confirming:
        return confirming, other_open, logout_calls + (fault != "omit logout")
    if action == "open-others":
        return confirming, True, logout_calls + (fault == "log out current with others")
    if action == "close-others":
        return confirming, fault == "leave other browsers dialog open", logout_calls
    return state


def settings_controls_cases():
    yield from cases(SETTINGS, "settings-theme-change", (
        'type="radio"', 'name="settings-theme"', 'value={choice.value}',
        'checked={theme === choice.value}', 'onChange={() => setThemePreference(choice.value)}',
    ), theme_change, (
        (f"{old}-to-{new}", old, (new,), new, "keep previous theme")
        for old, new in product(("system", "light", "dark"), repeat=2) if old != new
    ))
    yield from cases(SETTINGS, "settings-session-controls", (
        'onClick={() => setOtherBrowsersOpen(true)}', '{!confirmingLogout ? (',
        'onClick={() => setConfirmingLogout(true)}', 'onClick={() => setConfirmingLogout(false)}',
        'onClick={logout}', 'open={otherBrowsersOpen} onClose={() => setOtherBrowsersOpen(false)}',
    ), session_controls, (
        ("open-before-logout", (False, False, 0), ("open-current",), (True, False, 0), "log out before confirmation"),
        ("cancel-logout", (False, False, 0), ("open-current", "cancel-current"), (False, False, 0), "log out on cancel"),
        ("confirm-logout", (False, False, 0), ("open-current", "confirm-current"), (True, False, 1), "omit logout"),
        ("open-other-browsers", (False, False, 0), ("open-others",), (False, True, 0), "log out current with others"),
        ("close-other-browsers", (False, False, 0), ("open-others", "close-others"), (False, False, 0),
         "leave other browsers dialog open"),
    ), gap=1450)


def home_keys(state, key, fault):
    rooms, attention, room, item, focused_room, guard, opened = state
    if guard is not None and guard != "interactive-enter" and fault != f"omit {guard} suppression":
        return state
    if key in ("arrowdown", "arrowup", "j", "k"):
        delta = 1 if key in ("arrowdown", "j") else -1
        choose_room = key.startswith("arrow") or bool(focused_room or room or not attention)
        if fault == "invert navigation priority":
            choose_room = not choose_room
        if choose_room:
            actual = room if focused_room is None or fault == "ignore focused card" else focused_room
            room = move(rooms, actual, delta, wrap=fault != "clamp home navigation") if rooms else room
        else:
            item = move(attention, item, delta, wrap=fault != "clamp home navigation")
    if key == "enter" and (guard != "interactive-enter" or fault == "intercept interactive Enter"):
        if (room or not attention) and fault != "prefer attention over room":
            opened = room if room in rooms else rooms[0] if rooms else None
        elif attention:
            opened = item if item in attention else attention[0]
    return rooms, attention, room, item, focused_room, guard, opened


def home_key_cases():
    rooms = ("room-a", "room-b", "room-c")
    attention = ("item-a", "item-b", "item-c")
    guards = ("composition", "ime-229", "meta", "ctrl", "alt", "editable", "dialog")
    yield from cases(HOME, "home-key-suppression", (
        'if (event.isComposing || event.keyCode === 229) return;',
        'if (event.metaKey || event.ctrlKey || event.altKey) return;',
        'if (isEditableShortcutTarget(event.target) || homeDialogIsOpen()) return;',
        'if (key === "j" || key === "k")',
    ), home_keys, (
        (f"{guard}-{key}", initial, (key,), initial, f"omit {guard} suppression")
        for guard, key in product(guards, ("j", "k", "enter"))
        for initial in ((rooms, attention, "room-b", "item-b", None, guard, None),)
    ), gap=2750)
    yield from cases(HOME, "home-key-priority", (
        'function moveAttentionHighlight(delta: 1 | -1)', 'function moveRoomHighlight(delta: 1 | -1',
        'const nextRoomId = filteredRooms[nextIndex].id;', 'setHighlightedRoomId(nextRoomId);',
        'if (key === "arrowdown" || key === "arrowup")',
        'if (key === "j" || key === "k")',
        'if (focusedRoomId || highlightedRoomId || activeAttentionItems.length === 0) moveRoomHighlight(delta, focusedRoomId);',
        'else moveAttentionHighlight(delta);',
    ), home_keys, (
        ("j-attention", (rooms, attention, None, None, None, None, None), ("j",),
         (rooms, attention, None, "item-a", None, None, None), "invert navigation priority"),
        ("k-attention", (rooms, attention, None, None, None, None, None), ("k",),
         (rooms, attention, None, "item-c", None, None, None), "invert navigation priority"),
        ("arrow-rooms", (rooms, attention, None, None, None, None, None), ("arrowdown",),
         (rooms, attention, "room-a", None, None, None, None), "invert navigation priority"),
        ("no-attention", (rooms, (), None, None, None, None, None), ("k",),
         (rooms, (), "room-c", None, None, None, None), "invert navigation priority"),
        ("focused-room", (rooms, attention, "room-a", None, "room-b", None, None), ("j",),
         (rooms, attention, "room-c", None, "room-b", None, None), "ignore focused card"),
        ("room-forward-wrap", (rooms, attention, "room-c", None, None, None, None), ("j",),
         (rooms, attention, "room-a", None, None, None, None), "clamp home navigation"),
        ("room-back-wrap", (rooms, attention, "room-a", None, None, None, None), ("k",),
         (rooms, attention, "room-c", None, None, None, None), "clamp home navigation"),
        ("attention-forward-wrap", (rooms, attention, None, "item-c", None, None, None), ("j",),
         (rooms, attention, None, "item-a", None, None, None), "clamp home navigation"),
        ("attention-back-wrap", (rooms, attention, None, "item-a", None, None, None), ("k",),
         (rooms, attention, None, "item-c", None, None, None), "clamp home navigation"),
    ), gap=3400)
    yield from cases(HOME, "home-enter-route", (
        'if (key === "enter")', 'if (interactiveEnterTarget(event.target)) return;',
        'if (highlightedRoomId)', 'if (openRoomFromKeyboard()) markHandled(event);',
        'if (activeAttentionItems.length > 0)', 'navigate(item.href);',
    ), home_keys, (
        ("highlighted-room", (rooms, attention, "room-b", "item-b", None, None, None), ("enter",),
         (rooms, attention, "room-b", "item-b", None, None, "room-b"), "prefer attention over room"),
        ("interactive-target", (rooms, attention, "room-b", None, None, "interactive-enter", None), ("enter",),
         (rooms, attention, "room-b", None, None, "interactive-enter", None), "intercept interactive Enter"),
    ))


TRANSITIONS = (
    *approval_key_cases(),
    *approval_select_cases(),
    *agent_focus_cases(),
    *agent_fleet_cases(),
    *agent_link_cases(),
    *helper_page_cases(),
    *helper_effect_cases(),
    *password_cases(),
    *reset_cases(),
    *settings_controls_cases(),
    *home_key_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
