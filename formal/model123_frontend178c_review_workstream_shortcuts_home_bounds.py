"""Bounded component contracts for the merged Wave 178C frontend."""

from collections import defaultdict
from itertools import product

from model67util import SourceCase, TransitionCase

MODEL = "wave186a-frontend178c-review-workstream-shortcuts-home"
REVIEW = "frontend/src/components/room/CodeChangeReview.tsx"
WORKSTREAM = "frontend/src/components/room/AssistantWorkstream.tsx"
SHORTCUTS = "frontend/src/components/ShortcutHelpModal.tsx"
START = "frontend/src/components/home/HomeStartCard.tsx"
DOCK = "frontend/src/components/home/HomeSnoozeUndoBar.tsx"
HOME = "frontend/src/pages/HomePage.tsx"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


def register(path, family, fragments, rows, step, *, actions=("evaluate",), gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def review_feedback(state, event, fault):
    action, available, result, mounted, phase, calls, message, link = state
    if event in ("click", "retry"):
        if not available or (phase == "busy" and fault != "allow busy click"):
            return state
        return action, available, result, mounted, "busy", calls + 1, "", False
    if phase != "busy" or (not mounted and fault != "publish after unmount"):
        return state
    if result in ("false", "reject") and fault != "treat failure as success":
        return action, available, result, mounted, "failure", calls, action, False
    message = "existing" if action == "add" and result.startswith("existing") else action
    link = action == "add" and result.endswith("link") and fault != "lose checklist link"
    return action, available, result, mounted, "success", calls, message, link


REVIEW_FEEDBACK = (
    'if (feedback.kind === "busy") return;',
    'const callback = action === "add" ? onAddToChecklist : onRequestChanges;',
    "if (!callback) return;",
    'setFeedback({ kind: "busy", action });',
    "if (!mountedRef.current) return;",
    "if (result === false)",
    'setFeedback({ kind: "failure", action, message: actionFailedMessage(action) });',
    'const checklistResult = action === "add" && result && typeof result === "object" ? result : null;',
    'message: checklistResult?.state === "existing"',
    '...(checklistResult?.openChecklist ? { openChecklist: checklistResult.openChecklist } : {}),',
    'if (mountedRef.current) setFeedback({ kind: "failure", action, message: actionFailedMessage(action) });',
)
review_results = ("false", "reject", "void", "true", "added-link", "existing-link", "existing")
for prior in ("idle", "failure", "success"):
    register(REVIEW, f"review-feedback-{prior}", REVIEW_FEEDBACK, (
        (f"{action}-{result}-{mounted}", (action, True, result, mounted, prior, 0, "", False),
         (action, True, result, mounted,
          "busy" if not mounted else "failure" if result in ("false", "reject") else "success",
          1, "" if not mounted else "existing" if result.startswith("existing") and action == "add" else action,
          mounted and action == "add" and result.endswith("link")),
         "allow busy click")
        for action, result, mounted in product(("add", "request"), review_results, (True, False))
    ), review_feedback, actions=("click", "click", "settle"))

register(REVIEW, "review-retry", REVIEW_FEEDBACK, (
    (f"{action}-{result}", (action, True, result, True, "idle", 0, "", False),
     (action, True, result, True, "failure", 2, action, False), "treat failure as success")
    for action, result in product(("add", "request"), ("false", "reject"))
), review_feedback, actions=("click", "settle", "retry", "settle"))


def file_view(state, event, fault):
    index, card, binary, hunks, requested, parsed = state
    prefix = "shared" if fault == "reuse card id" else card
    return (f"{prefix}-code-change-file-{index}", index == 0,
            "binary" if binary else "lines" if hunks else "empty", requested or parsed)


register(REVIEW, "review-file-view", (
    "const reviewId = useId();", "const showTruncationNotice = truncated || summary.truncated;",
    "{showTruncationNotice && (", "{files.map((file, fileIndex) => (",
    'open={fileIndex === 0} id={`${reviewId}-code-change-file-${fileIndex}`}',
    "{file.isBinary ? (", ") : file.hunks.length === 0 ? (",
), (
    (f"{card}-{index}-{shape}-{flag}", (index, card, shape == "binary", shape == "lines", requested, parsed),
     (f"{card}-code-change-file-{index}", index == 0, shape, flag != "none"), "reuse card id")
    for card, index, shape, (flag, requested, parsed) in product(
        ("card-a", "card-b"), (0, 2), ("binary", "empty", "lines"),
        (("none", False, False), ("prop", True, False), ("summary", False, True), ("both", True, True)),
    )
), file_view, gap=2300)


def tour_view(state, event, fault):
    files, tour, target = state
    if tour == 0 or (target != "details" and fault != "open arbitrary focus target"):
        return files == 0, tour > 0, ()
    effects = ("open", "scroll")
    return files == 0, True, effects if fault == "lose summary focus" else (*effects, "focus-summary")


register(REVIEW, "review-tour-target", (
    "{tour.length > 0 && (", 'href={`#${reviewId}-${item.anchorId}`}', "event.preventDefault();",
    "document.getElementById(event.currentTarget.hash.slice(1))", "if (file instanceof HTMLDetailsElement)",
    "file.open = true;", 'file.scrollIntoView?.({ block: "start" });',
    'file.querySelector("summary")?.focus({ preventScroll: true });', "{files.length === 0 && (",
), (
    (f"{files}-{tour}-{target}", (files, tour, target),
     (False, True, ("open", "scroll", "focus-summary") if target == "details" else ()),
     "lose summary focus" if target == "details" else "open arbitrary focus target")
    for files, tour, target in product((1, 3, 6), (1, 2), ("missing", "other", "details"))
    if tour <= files
), tour_view, gap=900)


def empty_preview(state, event, fault):
    files, requested, parsed = state
    return files == 0 and fault != "omit empty preview", requested or parsed


register(REVIEW, "review-empty-preview", (
    "const showTruncationNotice = truncated || summary.truncated;",
    "{showTruncationNotice && (", "{files.length === 0 && (",
    "没有识别出可以逐行对照的代码变更。",
), (
    (f"{requested}-{parsed}", (0, requested, parsed), (True, requested or parsed), "omit empty preview")
    for requested, parsed in product((False, True), repeat=2)
), empty_preview, gap=2500)


def lane_view(state, event, fault):
    states, ask_callback, recovery_callback = state
    if not states:
        return None if fault != "render empty workstream" else ((), (), 0, None)
    cap = 4 if fault == "show four lanes" else 3
    visible = states[:cap]
    actions = tuple(
        "ask" if ask_callback and (status in ("blocked", "working") or fault == "ask completed lane") else "open"
        for status in visible
    )
    recovery = tuple(index for index, status in enumerate(visible) if recovery_callback and status == "blocked")
    return actions, recovery, len(states[cap:]), cap if len(states) > cap else None


register(WORKSTREAM, "workstream-lanes", (
    "const MAX_VISIBLE_LANES = 3;", "if (activeLanes.length === 0) return null;",
    "activeLanes.slice(0, MAX_VISIBLE_LANES)", "activeLanes.slice(MAX_VISIBLE_LANES)",
    'const canAsk = lane.workState === "blocked" || lane.workState === "working";',
    "onClick={() => canAsk && onAskLane ? onAskLane(lane) : onOpenLane(lane)}",
    '{onStalledAction && visible.filter((l) => l.workState === "blocked").map((lane) => (',
    "{hidden.length > 0 &&", "onClick={() => onOpenLane(hidden[0] ?? activeLanes[0])}",
), (
    (f"{count}-{ask}-{recovery}", (("review", "working", "blocked", "blocked", "review", "working")[:count], ask, recovery),
     None if not count else (
         ("open", "ask" if ask else "open", "ask" if ask else "open")[:count],
         (2,) if count >= 3 and recovery else (), max(0, count - 3), 3 if count > 3 else None,
     ), "render empty workstream" if not count else "show four lanes" if count > 3 else "ask completed lane")
    for count, ask, recovery in product(range(7), (False, True), (False, True))
    if count == 0 or count > 3 or ask
), lane_view, gap=3000)


def toggle_details(opened, event, fault):
    if event == "mount":
        return fault != "start collapsed"
    if event in ("click-summary", "enter-summary", "space-summary") and fault != "disable summary activation":
        return not opened
    return opened


register(WORKSTREAM, "workstream-native-summary", (
    '<details className="wb-assistant-workstream__content" open>',
    '<summary className="wb-assistant-workstream__head">', "{workstreamOverviewText(activeLanes)}",
), (("initially-open", False, True, "start collapsed"),), toggle_details, actions=("mount",))
for activation in ("click-summary", "enter-summary", "space-summary"):
    register(WORKSTREAM, "workstream-native-toggle", (
        '<details className="wb-assistant-workstream__content" open>',
        '<summary className="wb-assistant-workstream__head">',
    ), ((activation, True, False, "disable summary activation"),), toggle_details, actions=(activation,))


def focus_effect(state, event, fault):
    current, saved, close_exists, connected, focused = state
    if event == "open":
        saved = saved or current
        return current, saved, close_exists, connected, "close" if close_exists else focused
    if event == "close":
        return current, None, close_exists, connected, saved if saved and (connected or fault == "restore detached focus") else focused
    return state


register(SHORTCUTS, "shortcut-focus-return", (
    "if (open) {",
    "if (!restoreFocusRef.current && document.activeElement instanceof HTMLElement) restoreFocusRef.current = document.activeElement;",
    "closeButtonRef.current?.focus();", "const target = restoreFocusRef.current;",
    "restoreFocusRef.current = null;", "if (target?.isConnected) target.focus({ preventScroll: true });",
), (
    (f"{current}-{saved or 'uncaptured'}-{close}", (current, saved, close, False, "outside"),
     (current, None, close, False, "close" if close else "outside"), "restore detached focus")
    for current, saved, close in product(("search", "message", "room-list"), (None, "trigger"), (True, False))
), focus_effect, actions=("open", "close"))


def shortcut_view(state, event, fault):
    group, key, description = state
    if fault == "flatten slash contexts" and key == "/":
        return "常去的地方", key, description
    return group, key if fault != "omit displayed key" else "", description


SHORTCUT_GROUPS = (
    ("home", "常去的地方", (
        ("G 然后 H", "回到房间首页"), ("G 然后 P", "去看待审批"), ("G 然后 A", "去助手页"),
        ("G 然后 U", "去第一件等你处理的事"), ("N", "新建房间"), ("?", "查看快捷键"), ("/", "在首页找房间"),
    )),
    ("rooms", "换房间", (
        ("J 或 ]", "去下一个房间（助手页只用 ]）"), ("K 或 [", "去上一个房间（助手页只用 [）"),
        ("Alt + ↓", "去下一个房间"), ("Alt + ↑", "去上一个房间"), ("↑ / ↓", "在左栏选房间"),
    )),
    ("room", "在房间里", (
        ("⌘ / Ctrl + K", "搜索房间或找操作"), ("/", "查看房间里能做的事"), ("@", "写消息时选一位助手"),
        ("⌘ / Ctrl + .", "打开或收起房间详情"), ("Alt + M", "在聊天和交办之间切换"),
        ("Enter", "发送消息"), ("Shift + Enter", "换一行"), ("Esc", "关掉当前弹窗"),
    )),
    ("agents", "查找助手", (
        ("/", "在助手页搜索"), ("J / K", "选下一位或上一位助手"), ("Enter", "进入选中助手的房间"),
    )),
    ("approvals", "处理审批", (
        ("J 或 ↓", "选中下一条申请"), ("K 或 ↑", "选中上一条申请"), ("A", "同意当前选中的申请"),
        ("R", "先看拒绝后果，再确认拒绝"), ("Enter / Esc", "确认拒绝或返回列表"),
    )),
    ("regions", "在页面里移动", (
        ("F6 / Shift + F6", "在左栏、页面中间和右栏之间移动"),
    )),
)
for slug, group, shortcuts in SHORTCUT_GROUPS:
    for index, (key, description) in enumerate(shortcuts, 1):
        register(SHORTCUTS, f"shortcut-group-{slug}", (
            f'title: "{group}"', f'{{ keys: "{key}", description: "{description}" }}',
            "{SHORTCUT_GROUPS.map((group, index) => (", "{shortcut.description}", "{shortcut.keys}",
            "打字时，换房间和页面跳转的按键会暂停。",
        ), (
            (str(index), (group, key, description), (group, key, description),
             "flatten slash contexts" if key == "/" and slug != "home" else "omit displayed key"),
        ), shortcut_view, gap=2900)


def modal_open_change(next_open, event, fault):
    if fault == "ignore close request":
        return False
    return not next_open or fault == "notify close on every change"


register(SHORTCUTS, "shortcut-close-callback", (
    "open={open}", "onOpenChange={(next) => { if (!next) onClose(); }}",
    'aria-label="关闭快捷键帮助"',
), (
    ("open-change-to-open", True, False, "notify close on every change"),
    ("open-change-to-closed", False, True, "ignore close request"),
), modal_open_change)


def start_card(state, event, fault):
    room_done, dismiss, compact = state
    return ("assistant" if room_done else "room", dismiss, compact,
            not room_done or fault == "show create after room completion", "/agents")


register(START, "home-start-card", (
    "compact = false", 'compact ? " wb-home-start--compact" : ""', "{onDismiss && (",
    'aria-label="收起上手卡" onClick={onDismiss}', 'roomStepDone ? "is-done" : "is-current"',
    "{!roomStepDone && (", "onClick={onCreateRoom}", 'roomStepDone ? "is-current" : ""', '<Link to="/agents"',
), (
    (f"room-complete-{dismiss}-{compact}", (True, dismiss, compact), ("assistant", dismiss, compact, False, "/agents"),
     "show create after room completion")
    for dismiss, compact in product((False, True), repeat=2)
), start_card)


def home_onboarding(state, event, fault):
    room_count, loading, error, dismissed, complete, has_agent, pending, waiting, done = state
    if loading or error:
        return "none", False, False
    show = not dismissed and not complete
    if room_count == 0:
        return ("start" if show or fault != "hide empty home card" else "none"), show, False
    if not show:
        return ("start", True, False) if fault == "ignore dismiss or completion" else ("none", False, False)
    collapse = (pending or waiting or done >= 2) and fault != "always expand onboarding"
    return "progress" if has_agent else "compact-start", True, bool(collapse)


register(HOME, "home-onboarding-boundaries", (
    "!roomsLoading && !roomsError && !onboardingDismissed && !onboardingProgress.allComplete;",
    "const showFirstTimeOnboarding = showOnboarding && rooms.length === 0;",
    "const needsAssistantStart = showOnboarding && rooms.length > 0 && !onboardingProgress.hasAgentSeat;",
    "totalPending > 0 || homeStatusSummary.waitingCount > 0 || onboardingDoneCount >= 2;",
    "{!roomsLoading && !roomsError && rooms.length === 0 && (",
    "onDismiss={showFirstTimeOnboarding ? dismissOnboarding : undefined}",
    "{!roomsLoading && !roomsError && rooms.length > 0 && (",
    "{showOnboarding && (shouldCollapseOnboarding ? (",
    '<details className="wb-onb-collapsible">',
    "{needsAssistantStart ? (", "<HomeStartCard compact roomStepDone",
), (
    *((f"empty-{dismissed}-{complete}-{agent}", (0, False, False, dismissed, complete, agent, 0, 0, 0),
       ("start", False, False), "hide empty home card")
      for (dismissed, complete), agent in product(((True, False), (False, True), (True, True)), (False, True))),
    *((f"existing-hidden-{count}-{dismissed}-{complete}-{agent}",
       (count, False, False, dismissed, complete, agent, 0, 0, 0),
       ("none", False, False), "ignore dismiss or completion")
      for count, (dismissed, complete), agent in product(
          (1, 3), ((True, False), (False, True), (True, True)), (False, True))),
    *((f"existing-collapse-{count}-{agent}-{pending}-{waiting}-{done}",
       (count, False, False, False, False, agent, pending, waiting, done),
       ("progress" if agent else "compact-start", True, True), "always expand onboarding")
      for count, agent, (pending, waiting, done) in product(
          (1, 3), (False, True), ((1, 0, 0), (0, 1, 0), (0, 0, 2), (1, 1, 2)))),
), home_onboarding, gap=4200)


def dock_view(state, event, fault):
    undo, selection = state
    if undo is None and selection is None:
        return None if fault != "render empty dock" else ()
    controls = None
    if selection is not None:
        approvals, deferrable = selection
        controls = deferrable > 0, (approvals > 0 or fault == "enable unavailable approvals"), approvals > 0
    return undo, controls


register(DOCK, "home-triage-dock", (
    "if (!undo && !selection) return null;", "{undo && (",
    "triageUndoMessage(undo.action, undo.count)", "onClick={onUndo}", "{selection && (",
    "disabled={selection.deferrableCount === 0}", 'onClick={() => onBatchAction?.("snooze")}',
    "disabled={selection.approvalCount === 0}", 'onClick={() => onBatchAction?.("deny")}',
    "disabled={selection.approvalCount === 0}", 'onClick={() => onBatchAction?.("approve")}',
), (
    ("no-undo-or-selection", (None, None), None, "render empty dock"),
    *((f"{action or 'none'}-{count}-{deferrable}", (None if action is None else (action, count), (0, deferrable)),
       (None if action is None else (action, count), (deferrable > 0, False, False)), "enable unavailable approvals")
      for action, count, deferrable in product((None, "snooze", "approve", "deny"), (1, 3), (0, 1, 3))
      if action is not None or count == 1),
), dock_view)


def undo_latest(state, event, fault):
    stack, snoozes, now, bar = state
    for kind, batch, expiry, item_ids in reversed(stack):
        if expiry <= now and fault != "restore expired batch":
            continue
        if kind == "snooze":
            remaining = tuple(item for item in snoozes if item not in item_ids)
            if len(remaining) < len(snoozes):
                return remaining, None if bar == batch else bar, batch
    return snoozes, bar, None


register(HOME, "home-snooze-undo-expiry", (
    "const restorable = itemIds.filter((itemId) => Boolean(attentionSnoozes[itemId]));",
    "if (restorable.length === 0) return false;",
    "for (const itemId of restorableSet) delete next[itemId];",
    "if (action.undoableUntilMs <= Date.now())", "undoStackRef.current.pop();",
    'if (action.type === "snooze" && restoreSnoozedItems(action.itemIds))',
    "removeUndoAction(action.batchId);", "clearTriageUndo(action.batchId);",
), (
    (f"{offset}-{bar}-{older}", ((("snooze", "older", 110, ("a",)),) * older +
                                 (("snooze", "latest", 100 + offset, ("b",)),), ("a", "b", "c"), 100, bar),
     (("b", "c") if older else ("a", "b", "c"), None if older and bar == "older" else bar, "older" if older else None),
     "restore expired batch")
    for offset, bar, older in product((-2, -1, 0), ("older", "latest", None), (0, 1))
), undo_latest, gap=800)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
