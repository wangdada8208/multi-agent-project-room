"""Wave 179A frontend encryption, command palette, unlock, and onboarding boundary facts."""

from collections import defaultdict

from model67util import SourceCase, run_source_cases

MODEL = "wave179a-frontend173c-e2ee-palette-onboarding"
FRONTEND = "frontend/src/"
PALETTE = FRONTEND + "components/layout/CommandPalette.tsx"
PALETTE_CSS = FRONTEND + "components/layout/CommandPalette.css"
UNLOCK = FRONTEND + "components/XmtpUnlock.tsx"
UNLOCK_CSS = FRONTEND + "components/XmtpUnlock.css"
BADGE = FRONTEND + "components/room/E2eeBadge.tsx"
STATUS = FRONTEND + "components/room/RoomStatusCard.tsx"
ONBOARDING = FRONTEND + "pages/OnboardingPage.tsx"
PRACTICE = FRONTEND + "components/PracticeRoom.tsx"
PRACTICE_CSS = FRONTEND + "components/PracticeRoom.css"


def sc(name, invariant, fragments, gap=450):
    return SourceCase(name, invariant, f"mutation breaks {name}", tuple(fragments), gap)


PALETTE_CASES = (
    sc("palette-entry-kind-union-closed", "palette entries are exactly attention command room-action room and theme", (
        '| { kind: "attention"; key: string; label: string; hint: string; keywords: string; item: AttentionItemVm }',
        '| { kind: "theme"; key: string; theme: ThemePreference; label: string; hint: string; keywords: string }',
    ), 1200),
    sc("palette-group-titles-fixed-order", "palette groups keep quick rooms attention assistants then actions in fixed order", (
        '{ id: "rooms", title: "快速切房" }',
        '{ id: "attention", title: "等你处理" }',
        '{ id: "assistants", title: "助手总览" }',
        '{ id: "actions", title: "常用操作" }',
    )),
    sc("palette-home-command-priority-zero", "home command keeps priority zero and plain Chinese/pinyin keywords", (
        'id: "home",', 'priority: 0,'), 180),
    sc("palette-create-command-priority-one", "create-room command keeps priority one and plain Chinese/pinyin keywords", (
        'id: "create-room",', 'priority: 1,'), 180),
    sc("palette-needs-you-command-priority-two", "needs-you command keeps priority two and approval blocked review keywords", (
        'id: "needs-you",', 'priority: 2,'), 420),
    sc("palette-agents-command-priority-three", "agents command keeps priority three and assistant-page keywords", (
        'id: "agents",', 'priority: 3,'), 180),
    sc("palette-pairing-command-priority-four", "pairing-guide command keeps priority four and install/pairing keywords", (
        'id: "pairing-guide",', 'priority: 4,'), 420),
    sc("palette-settings-command-priority-five", "settings command keeps priority five and account/security/appearance keywords", (
        'id: "settings",', 'priority: 5,'), 180),
    sc("palette-shortcuts-command-priority-six", "shortcuts command keeps priority six and keyboard-help keywords", (
        'id: "shortcuts",', 'priority: 6,'), 420),
    sc("palette-approvals-command-live-count", "approvals command shows the exact pending count only when positive", (
        'label: pendingApprovalCount > 0 ? `待我拍板 ${pendingApprovalCount} 条` : "待我拍板",', 'priority: 7,'), 180),
    sc("palette-working-command-live-count", "working-assistants command shows the exact working count only when positive", (
        'label: workingCount > 0 ? `正在干活的助手 ${workingCount} 位` : "正在干活的助手",', 'priority: 8,'), 420),
    sc("palette-theme-toggle-next-theme", "theme command label follows the opposite of the current document theme", (
        'const themeLabel = nextTheme === "dark" ? "切换到深色外观" : "切换到浅色外观";', 'priority: 9,'), 3300),
    sc("palette-rescan-command-priority-ten", "assistant rescan command keeps priority ten and rescan keywords", (
        'id: "rescan-assistants",', 'priority: 10,'), 420),
    sc("palette-theme-entries-closed-three", "theme entries are exactly light dark and system", (
        'theme: "light"', 'theme: "dark"', 'theme: "system"'), 300),
    sc("palette-room-status-pinyin-closed", "room status search aliases cover decide review working and idle", (
        'decide: "dengnipaiban dnpb",', 'review: "dengniyanshou dnys",', 'working: "ganhuozhong ghz",', 'idle: "kongxian kx",'), 200),
    sc("palette-home-summary-shape-runtime-checked", "cached home summary is accepted only when rooms and room_summaries have the runtime shape", (
        'return isRecord(value) && Array.isArray(value.rooms) && isRecord(value.room_summaries);',)),
    sc("palette-room-id-decoded-with-malformed-fallback", "room ids are decoded from /rooms paths and malformed escapes fall back to the raw id", (
        'const match = /^\\/rooms\\/([^/]+)/.exec(pathname);', 'return decodeURIComponent(match[1]);', 'return match[1];'), 180),
    sc("palette-attention-keywords-kind-specific", "attention keywords add approval blocked or review terms by item kind", (
        'if (item.kind === "approval") return `${common} 审批 拍板 加入 接入 qupaiban qpb`;',
        'if (item.kind === "blocked") return `${common} 卡住 助手 看看 kankan kk`;',
        'return `${common} 验收 完成 quyanshou qys`;'), 180),
    sc("palette-room-entry-status-keywords", "room entries derive status from attention and include Chinese plus pinyin status keywords", (
        'const status = attention ? homeRoomStatusFrom(attention).kind : "idle";',
        'keywords: `房间 进入 ${HOME_STATUS_LABELS[status]} ${ROOM_STATUS_PINYIN[status]}`,'), 180),
    sc("palette-working-assistants-exclude-viewers", "working assistant targets ignore rooms whose summary role is viewer", (
        'if (!roomSummary || roomSummary.role === "viewer") return [];',)),
    sc("palette-working-assistants-newest-first", "working assistant targets sort by descending update time with invalid times as zero", (
        'return Number.isFinite(parsed) ? parsed : 0;',
        '.sort((left, right) => workStateTime(right.updatedAt) - workStateTime(left.updatedAt));'), 1000),
    sc("palette-room-actions-base-order", "room actions keep search invite rules activity order", (
        'id: "room-search"', 'id: "room-invite"', 'id: "room-rules"', 'id: "room-activity"'), 300),
    sc("palette-xmtp-lock-action-unshifted-first", "XMTP rooms unshift the lock action ahead of every other room action", (
        'if (room.transport === "xmtp") {',
        'entries.unshift({ kind: "room-action", key: "room-action:lock", id: "room-lock"',), 180),
    sc("palette-fuzzy-normalize-nfkc-lowercase-nowhitespace", "fuzzy text is NFKC normalized lowercased and whitespace stripped", (
        'return value.normalize("NFKC").toLowerCase().replace(/\\s+/gu, "");',)),
    sc("palette-score-exact-minus-one", "exact fuzzy matches score minus one", (
        'if (haystack === needle) return -1;',)),
    sc("palette-score-prefix-zero", "prefix fuzzy matches score zero", (
        'if (index === 0) return 0;',)),
    sc("palette-score-substring-one", "non-prefix substring fuzzy matches score one", (
        'if (index > 0) return 1;',)),
    sc("palette-score-subsequence-four-or-null", "subsequence fuzzy matches score four and missing characters return null", (
        'if (position < 0) return null;', 'return 4;'), 250),
    sc("palette-empty-query-score-zero", "empty queries keep every scoreable entry at score zero", (
        'if (!needle) return 0;', 'if (!query) return 0;'), 520),
    sc("palette-triage-query-attention-boost", "triage terms boost matching attention rows ahead of commands", (
        'const triageQuery = ["等", "审批", "卡住", "验收"].some((term) => query.includes(term) || term.includes(query));',
        'if (entry.kind === "attention" && triageQuery && entry.keywords.includes(query)) return -2;'), 180),
    sc("palette-kind-rank-total-order", "entry kind ranks are attention command room-action room theme", (
        'case "attention": return 0;', 'case "command": return 1;', 'case "room-action": return 2;', 'case "room": return 3;', 'case "theme": return 4;'), 220),
    sc("palette-room-priority-plain-status", "room priority uses the shared plain-status rank while commands use their declared priority", (
        'if (entry.kind === "room") return homePlainStatusRank(entry.status);',
        'return entry.kind === "command" ? entry.priority : 0;'), 120),
    sc("palette-default-rank-rooms-first", "without a query rooms rank before commands and other kinds use kind order", (
        'if (entry.kind === "room") return -1;', 'if (entry.kind === "command") return 0;', 'return entryKindRank(entry) + 1;'), 150),
    sc("palette-keyed-timer-replaced-before-new", "scheduling a keyed palette timer clears the existing key before installing the replacement", (
        'if (key !== null) clearPaletteTimer(registry, key);',
        'const timeout = window.setTimeout(() => {'), 150),
    sc("palette-fired-timer-removes-itself", "fired palette timers remove their active and keyed registrations before running the callback", (
        'registry.active.delete(timeout);',
        'if (key !== null && registry.keyed.get(key) === timeout) registry.keyed.delete(key);',
        'callback();'), 180),
    sc("palette-clear-timers-clears-active-and-keyed", "clearing the palette registry clears every active timeout and both timer indexes", (
        'for (const timeout of registry.active) window.clearTimeout(timeout);',
        'registry.active.clear();',
        'registry.keyed.clear();'), 150),
    sc("palette-focus-target-tabindex-scroll-class", "attention targets receive a tabindex when needed then scroll focus and a temporary focus class", (
        'element.setAttribute("tabindex", "-1");',
        'element.scrollIntoView?.({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });',
        'element.classList.add("parlor-command-focus");',
        'element.focus({ preventScroll: true });'), 220),
    sc("palette-focus-class-expires", "attention focus styling is removed by a bounded timer", (
        'schedulePaletteTimer(timers, null, () => element.classList.remove("parlor-command-focus"), 1600);',)),
    sc("palette-approval-focus-decision-card", "approval attention focus searches decision cards by applicant before falling back to the first card", (
        'const cards = [...document.querySelectorAll<HTMLElement>(\'[data-stream-kind="decision"]\')];',
        'target = cards.find((card) => applicant && card.getAttribute("aria-label")?.includes(applicant)) ?? cards[0] ?? null;'), 180),
    sc("palette-blocked-focus-assistant-row", "blocked-assistant attention focus searches assistant rows by name before falling back to the first row", (
        'const rows = [...document.querySelectorAll<HTMLElement>(".wb-assistant-strip__row")];',
        'target = rows.find((row) => assistant && row.textContent?.includes(assistant)) ?? rows[0] ?? null;'), 180),
    sc("palette-review-focus-checklist-card", "review attention focus targets the checklist card", (
        'target = document.querySelector<HTMLElement>(".wb-checklist-card");',)),
    sc("palette-attention-focus-bounded-retry", "attention focus retries at most forty times every one hundred milliseconds after an initial sixty millisecond schedule", (
        'if (attempts < 40) schedulePaletteTimer(timers, timerKey, tryFocus, 100);',
        'schedulePaletteTimer(timers, timerKey, tryFocus, 60);'), 250),
    sc("palette-later-read-invalid-fails-closed", "invalid or absent later records read as an empty session map", (
        'if (!raw) return {};', 'return parseAttentionSnoozeRecords(JSON.parse(raw), Date.now());', 'return {};'), 220),
    sc("palette-later-write-session-storage", "later records persist only serialized snooze metadata in session storage", (
        'window.sessionStorage.setItem(COMMAND_PALETTE_LATER_STORAGE_KEY, serializeAttentionSnoozeRecords(records));',)),
    sc("palette-later-removal-exact-ids", "undoing a later batch deletes exactly its item ids", (
        'for (const itemId of itemIds) delete next[itemId];',)),
    sc("palette-pairing-guide-bounded-open", "pairing-guide continuation waits only on /agents up to three seconds and focuses the install summary", (
        'const deadline = performance.now() + 3000;',
        'if (window.location.pathname !== "/agents") return;',
        'details.open = true;',
        'focusableTarget(summary, timers);'), 300),
    sc("palette-rescan-disabled-never-clicked", "assistant rescan continuation waits only on /agents up to three seconds and never clicks a disabled control", (
        'const deadline = performance.now() + 3000;',
        'if (window.location.pathname !== "/agents") return;',
        'if (button && !button.disabled) {',
        'button.click();'), 300),
    sc("palette-summary-query-approvals-only", "the palette fetches home summary itself only when opened on /approvals", (
        'enabled: open && location.pathname === "/approvals",', 'staleTime: 30_000,', 'retry: false,'), 150),
    sc("palette-cached-summary-falls-back-props", "valid cached summary supplies rooms otherwise the palette uses its room props", (
        'const paletteRooms = cachedSummary ? cachedRooms : rooms;',)),
    sc("palette-visible-attention-excludes-later", "visible attention is the active split after applying later records at the current clock", (
        'return splitAttentionItems(workspaceAttention.items, paletteLaterRecords, nowMs).activeItems;',)),
    sc("palette-all-entries-fixed-concatenation", "all palette entries concatenate attention room-actions commands rooms then themes", (
        '...visibleAttentionItems.map(attentionEntry),',
        '...(currentRoom ? roomActionEntries(currentRoom) : []),',
        '...commandEntries,',
        '...roomEntries(paletteRooms, workspaceAttention?.byRoomId),',
        '...THEME_ENTRIES,'), 250),
    sc("palette-cmdk-filtering-disabled", "cmdk filtering is disabled so the modeled palette filter is the only filter", (
        '<Command className="pd-cmdk" shouldFilter={false}',)),
    sc("palette-sort-score-rank-priority-zh", "palette rows sort by score then rank then priority then Chinese label collation", (
        'left.score - right.score', '|| rank(left.entry) - rank(right.entry)', '|| entryPriority(left.entry) - entryPriority(right.entry)', '|| left.entry.label.localeCompare(right.entry.label, "zh-CN")'), 180),
    sc("palette-empty-groups-omitted", "palette groups with no rows are filtered out before flattening", (
        '.filter((group) => group.rows.length > 0)',)),
    sc("palette-active-index-clamped", "an unknown active key clamps to the first row instead of a negative index", (
        'const active = Math.max(0, entries.findIndex((entry) => entry.key === activeKey));',)),
    sc("palette-unmount-clears-timers", "unmounting the palette clears its complete timer registry", (
        'useEffect(() => () => clearPaletteTimers(paletteTimers), [paletteTimers]);',)),
    sc("palette-close-restores-opening-focus", "closing the palette restores focus to the still-connected opening control before running any continuation", (
        'if (target?.isConnected && (active === document.body || dialog.contains(active))) target.focus({ preventScroll: true });',
        'continuation?.();'), 180),
    sc("palette-open-resets-query-selection-and-focus", "opening the palette clears query active hotkeys and selection then focuses the input", (
        'setQuery("");', 'setActiveKey(null);', 'setHotkeysArmed(false);', 'setSelectedAttentionIds([]);', 'inputRef.current?.focus()'), 260),
    sc("palette-selection-pruned-to-visible", "selected attention ids are pruned to currently visible items", (
        'setSelectedAttentionIds((current) => current.filter((itemId) => visibleIds.has(itemId)));',)),
    sc("palette-query-scrolls-list-top", "changing query or opening the palette scrolls the result list to the top", (
        'if (typeof list.scrollTo === "function") list.scrollTo({ top: 0 });', 'else list.scrollTop = 0;'), 160),
    sc("palette-active-row-scrolls-into-view", "moving the active row scrolls that exact command index into the bounded list", (
        'const item = list?.querySelector<HTMLElement>(`[data-command-index="${active}"]`);',
        'if (list && item) scrollCommandOptionIntoView(list, item);'), 150),
    sc("palette-busy-approval-not-decision-target", "an approval already present in the decision queue cannot be selected for another decision", (
        'if (item.kind !== "approval" || approvalIsBusy(item)) return [];',)),
    sc("palette-batch-advances-unprocessed-unbusy", "after a batch the palette advances to the next attention row that was not processed and is not busy", (
        'const next = ordered.find((entry) => entry.key !== fromKey && !processed.has(entry.item.id) && !attentionIsBusy(entry.item));',)),
    sc("palette-approval-batch-undo-window", "approval batches record the item ids action and exact undo deadline returned by the scheduler", (
        'const undoableUntilMs = Date.now() + approvalUndoWindowMs;',
        'itemIds: pairs.map(({ target }) => target.id),',
        'undoableUntilMs,'), 240),
    sc("palette-later-batch-exact-undo-window", "later batches use the shared command-palette later undo window and exact item ids", (
        'undoableUntilMs: startedAtMs + COMMAND_PALETTE_LATER_UNDO_MS,',)),
    sc("palette-busy-selection-toggle-ignored", "busy attention rows cannot be toggled into batch selection", (
        'if (attentionIsBusy(item)) return;',)),
    sc("palette-attention-state-queue-exact", "attention rows use exact undo submitting succeeded failed selected and primary labels", (
        'if (entry?.status === "undo") return { label: "已选好 · 可撤销", tone: "undo" };',
        'if (entry?.status === "submitting") return { label: "正在提交", tone: "working" };',
        'if (entry?.status === "succeeded") return { label: "已处理", tone: "done" };',
        'if (approvalDecisionErrors[item.redemptionId]) return { label: "未成功 · 可重试", tone: "failed" };'), 260),
    sc("palette-create-and-shortcuts-continue-after-close", "create-room and shortcuts run only as close continuations after focus restoration is installed", (
        'continueAfterClose(onCreateRoom);', 'continueAfterClose(onShowShortcuts);'), 1400),
    sc("palette-room-command-events-exact", "lock search and invite palette actions dispatch exact room command events", (
        'dispatchRoomCommand({ type: "room.lock" });', 'dispatchRoomCommand({ type: "room.search" });', 'dispatchRoomCommand({ type: "room.invite" });'), 180),
    sc("palette-attention-execute-navigates-and-focuses", "executing attention both navigates to its href and schedules focus on the matching surface", (
        'navigate(entry.item.href);', 'scheduleAttentionFocus(entry.item, paletteTimers);'), 120),
    sc("palette-ime-input-never-executes", "IME composition in the search input stops propagation before arrows Enter Escape or hotkeys", (
        'if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {', 'event.stopPropagation();', 'return;'), 140),
    sc("palette-arrow-keys-wrap-active-row", "arrow keys arm hotkeys and wrap the active row through the filtered entries", (
        'const direction = event.key === "ArrowDown" ? 1 : -1;',
        'setActiveKey(entries[(active + direction + entries.length) % entries.length].key);'), 150),
    sc("palette-enter-executes-only-existing-active", "Enter executes only when an active filtered entry exists", (
        'if (event.key === "Enter" && entries[active]) {', 'execute(entries[active]);'), 120),
    sc("palette-escape-closes-and-stops-propagation", "Escape prevents default stops propagation and closes the palette", (
        'if (event.key === "Escape") {', 'event.preventDefault();', 'event.stopPropagation();', 'onClose();'), 130),
    sc("palette-star-toggles-active-attention", "the star key toggles only the active attention item", (
        'if (event.key === "*" && activeAttentionItem) {', 'toggleAttentionSelection(activeAttentionItem);'), 120),
    sc("palette-triage-hotkeys-require-armed-target", "A R and S triage hotkeys require arrow-key arming and a selected or active attention target", (
        'const canUseTriageHotkeys = hotkeysArmed && (selectedAttentionItems.length > 0 || activeAttentionItem !== null);',
        'if (!canUseTriageHotkeys) return;'), 150),
    sc("palette-undo-later-restores-records", "undoing a later batch removes its snooze records locally", (
        'setPaletteLaterRecords((current) => removeLaterRecords(current, batch.itemIds));',)),
    sc("palette-undo-approval-delegates-batch", "undoing an approval batch delegates the exact batch id to the approval queue", (
        'onUndoApprovalDecisionBatch(batch.id);',)),
    sc("palette-combobox-aria-active-descendant", "the search input exposes combobox list semantics and the active descendant id", (
        'role="combobox"', 'aria-autocomplete="list"', 'aria-controls="command-palette-list"', 'aria-activedescendant={activeOptionId}'), 200),
    sc("palette-empty-result-plain-copy", "an empty filtered result shows plain no-match copy", (
        '<p className="command-palette__empty">没有找到匹配操作</p>',)),
    sc("palette-batch-feedback-live-counts", "batch feedback exposes exact processed failed undoable and in-progress counts in a live status", (
        'role="status" aria-live="polite"', '已处理 <strong>{batchCounts.processed}</strong>', '失败 <strong>{batchCounts.failed}</strong>', '可撤销 <strong>{batchCounts.undoable}</strong>'), 250),
    sc("palette-css-opaque-no-backdrop-filter", "the palette dialog is opaque and explicitly disables backdrop blur", (
        'background: var(--bg-surface);', 'background-image: none;', '-webkit-backdrop-filter: none;', 'backdrop-filter: none;'), 120),
    sc("palette-css-mobile-touch-floor", "compact palette rows and close controls keep at least a 44 pixel touch floor", (
        '.command-palette__search > button, .shortcut-help__header > button { width: 44px; height: 44px; }',
        '.command-palette__item { min-height: 44px; }'), 180),
    sc("palette-css-reduced-motion-freeze", "reduced motion disables palette row transition and press transform", (
        '.command-palette__item { transition: none; }', '.command-palette__item:active { transform: none; }'), 120),
)

UNLOCK_CASES = (
    sc("unlock-handoff-shape-complete", "an unlock handoff must expose thenable done callable cancel and callable subscribeStage", (
        'if (!("done" in value) || !("cancel" in value) || !("subscribeStage" in value)) return false;',
        'typeof done.then === "function"', 'typeof cancel === "function"', 'typeof subscribeStage === "function"'), 220),
    sc("unlock-constants-exact", "local unlock uses three seconds slow handoff recovery at eight seconds and hard handoff timeout at twenty seconds", (
        'const LOCAL_UNLOCK_TIMEOUT_MS = 3_000;', 'const HANDOFF_RECOVERY_HINT_MS = 8_000;', 'const HANDOFF_TIMEOUT_MS = 20_000;'), 120),
    sc("unlock-local-timeout-race-clears-timer", "the local unlock timeout races the work promise and always clears its timer", (
        'timer = setTimeout(() => reject(new LocalUnlockTimeoutError()), LOCAL_UNLOCK_TIMEOUT_MS);',
        'return await Promise.race([work, timeout]);', 'if (timer) clearTimeout(timer);'), 180),
    sc("unlock-handoff-slow-then-hard-timeout", "handoff waiting arms the slow recovery hint before the hard timeout", (
        'const slowTimer = window.setTimeout(() => {', 'HANDOFF_RECOVERY_HINT_MS);', 'const timeoutTimer = window.setTimeout(() => finish({ kind: "timeout" }), HANDOFF_TIMEOUT_MS);'), 180),
    sc("unlock-handoff-single-settle", "handoff waiting settles only once and clears both timers before resolving", (
        'if (finished) return;', 'finished = true;', 'window.clearTimeout(slowTimer);', 'window.clearTimeout(timeoutTimer);'), 160),
    sc("unlock-handoff-rejection-safe-message", "a rejected handoff becomes a failed result with the plain handoff failure message", (
        '() => finish({ kind: "settled", result: { kind: "failed", message: HANDOFF_FAILURE_MESSAGE } }),',)),
    sc("unlock-clipboard-copy-failure-false", "clipboard copy failure or absence is reported as false without throwing", (
        'if (!navigator.clipboard?.writeText) return false;', 'await navigator.clipboard.writeText(text);', 'return true;', 'return false;'), 180),
    sc("unlock-draft-detection-prefixed", "encrypted draft detection scans only mapr-draft-v1 local-storage keys", (
        'if (localStorage.key(index)?.startsWith("mapr-draft-v1:")) return true;',)),
    sc("unlock-room-path-decoded-fallback", "the waiting-draft room id is URI decoded with malformed escapes falling back to the raw id", (
        'const match = /^\\/rooms\\/([^/]+)/.exec(window.location.pathname);', 'return decodeURIComponent(match[1]);', 'return match[1];'), 160),
    sc("unlock-first-draft-empty-noop", "an empty first draft needs no encrypted write and is treated as already preserved", (
        'if (!text.trim()) return true;',)),
    sc("unlock-first-draft-merge-close-finally", "first draft handoff merges existing ciphertext and always closes the encrypted draft store", (
        'draft.save([...new Set([draft.text, text].filter(Boolean))].join("\\n\\n"));', 'draft.close();'), 250),
    sc("unlock-existing-vault-single-derivation", "an existing vault finishes legacy cleanup then uses the normal single unlock derivation path", (
        'if (loadEncryptedVault(storage)) {', 'finishLegacyXmtpMigration(storage);', 'return unlockPrivateKey(password, storage);'), 140),
    sc("unlock-new-password-minimum-ten", "new vault creation rejects a password shorter than ten characters before key generation", (
        'if (password.length < 10) throw new XmtpIdentityError("password-too-short");',)),
    sc("unlock-legacy-key-exact-hex", "legacy migration accepts only an exact 0x plus sixty-four hex private key", (
        'if (legacy && !/^0x[0-9a-fA-F]{64}$/.test(legacy)) {', 'throw new XmtpIdentityError("invalid-legacy-identity");'), 120),
    sc("unlock-legacy-interrupted-fails-closed", "a missing legacy key with migration state is an interrupted migration failure", (
        'if (!legacy && hasLegacyXmtpMigration(storage)) throw new XmtpIdentityError("legacy-migration-interrupted");',)),
    sc("unlock-vault-write-readback", "vault creation serializes writes and reads back the exact bytes before finishing migration", (
        'storage.setItem(VAULT_STORAGE_KEY, serialized);',
        'if (storage.getItem(VAULT_STORAGE_KEY) !== serialized) throw new XmtpIdentityError("identity-save-failed");',
        'finishLegacyXmtpMigration(storage);'), 180),
    sc("unlock-vault-error-never-leaks-wrong-password", "vault save errors rethrow non-incorrect-password identity errors and collapse all other failures to identity-save-failed", (
        'if (error instanceof XmtpIdentityError && error.code !== "incorrect-password") throw error;',
        'throw new XmtpIdentityError("identity-save-failed");'), 140),
    sc("unlock-prewarm-not-on-mount", "unlock prewarm starts only from explicit type focus or submit intent and is latched once", (
        'if (prewarmStarted.current) return;', 'prewarmStarted.current = true;'), 300),
    sc("unlock-unmount-generation-cancels-handoff", "unmounting increments the attempt generation and detaches or cancels the active handoff", (
        'attemptSequence.current += 1;', '(handoff?.detach ?? handoff?.cancel)?.();', 'activeHandoff.current = null;'), 140),
    sc("unlock-session-invalidation-scrubs-inputs", "session invalidation increments generation clears passwords field errors waiting draft handoff state and returns to idle", (
        'unlockAttempt.current = null;', 'setPassword("");', 'setConfirmation("");', 'setPasswordError("");', 'setConfirmationError("");', 'setWaitingDraft("");', 'setWorkState({ kind: "idle" });'), 260),
    sc("unlock-escape-ignores-ime", "unlock Escape handling ignores IME composition and keyCode 229", (
        'if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;',)),
    sc("unlock-escape-reset-then-unlock", "Escape cancels reset confirmation first and otherwise cancels active unlock work", (
        'if (confirmingReset) {', 'cancelReset();', 'return;', 'cancelUnlock();'), 160),
    sc("unlock-visible-error-focuses-password", "a visible unlock error moves focus back to the password field", (
        'if (!currentVisibleError) return;', 'focusInput(passwordInputRef.current);'), 120),
    sc("unlock-reset-panel-autofocus", "opening reset confirmation focuses the confirmation input in one cancellable animation frame", (
        'const frame = window.requestAnimationFrame(() => resetInputRef.current?.focus({ preventScroll: true }));',
        'return () => window.cancelAnimationFrame(frame);'), 130),
    sc("unlock-attempt-dedupes-unsettled", "beginUnlockAttempt returns the existing promise while an attempt is unsettled", (
        'if (existing && !existing.settled) return existing.promise;',)),
    sc("unlock-attempt-settled-both-outcomes", "unlock attempt records settle on success and failure", (
        'attempt.promise.then(', '() => { attempt.settled = true; },', '() => { attempt.settled = true; },'), 140),
    sc("unlock-waiting-draft-local-memory", "editing the waiting draft updates local state and the first-unlock draft memory", (
        'setWaitingDraft(text);', 'rememberFirstUnlockDraft(text);'), 100),
    sc("unlock-draft-cleared-only-after-save", "the waiting first draft clears only after encrypted persistence succeeds", (
        'if (!saved) return;', 'clearFirstUnlockDraft();', 'setWaitingDraft("");'), 120),
    sc("unlock-perform-singleflight", "performUnlock refuses overlapping work unless explicitly forced by retry", (
        'if (unlockInFlight.current && !force) return;', 'unlockInFlight.current = true;'), 100),
    sc("unlock-attempt-generation-stale-guard", "performUnlock increments the attempt generation and uses isCurrent before every asynchronous continuation", (
        'const attemptId = attemptSequence.current + 1;', 'attemptSequence.current = attemptId;', 'const isCurrent = () => attemptSequence.current === attemptId;'), 130),
    sc("unlock-opening-stage-before-submit-prewarm", "unlock visibly enters the opening stage then warms the submit path", (
        'setWorkState({ kind: "working", stage: "opening", offerRecovery: false });', 'startPrewarm("submit");'), 100),
    sc("unlock-key-set-before-handoff", "the unlocked key is installed before connecting and before invoking the handoff", (
        'setUnlockedXmtpKey(key);', 'markXmtpUnlockStage("connecting");', 'const handoff = onUnlock(key);'), 180),
    sc("unlock-no-handoff-ready-clears-password", "a void handoff completes the draft handoff and clears both password fields before idle", (
        'markXmtpUnlockStage("ready");', 'await handoffFirstDraft(key);', 'setPassword("");', 'setConfirmation("");', 'setWorkState({ kind: "idle" });'), 260),
    sc("unlock-stage-subscription-marks-current-stage", "handoff stage subscription records progress and updates only the current attempt", (
        'handoffStage = stage;', 'markXmtpUnlockStage(stage);', 'if (!isCurrent()) return;', 'setWorkState((current) => current.kind === "working" ? { ...current, stage } : current);'), 220),
    sc("unlock-slow-handoff-offers-recovery", "a slow handoff flips only the current working attempt into recovery-offering state", (
        'setWorkState((current) => current.kind === "working" ? { ...current, offerRecovery: true } : current);',)),
    sc("unlock-timeout-cancels-exact-stage", "handoff timeout cancels the handoff and reports timeout at the latest subscribed stage", (
        'handoff.cancel();', 'finishXmtpUnlockTiming(handoffStage, "timeout");', 'setWorkState({ kind: "failed", stage: handoffStage, reason: "timeout"'), 160),
    sc("unlock-ready-clears-secrets-after-draft", "a ready handoff saves the waiting draft before clearing password and confirmation", (
        'if (wait.result.kind === "ready") {', 'await handoffFirstDraft(key);', 'setPassword("");', 'setConfirmation("");'), 220),
    sc("unlock-cancelled-idles-with-notice", "a cancelled handoff returns to idle and shows the plain cancellation notice", (
        'if (wait.result.kind === "cancelled") {', 'setWorkState({ kind: "idle" });', 'setNotice(UNLOCK_CANCELLED_MESSAGE);'), 160),
    sc("unlock-failure-stage-copy-distinct", "connecting and syncing failures have distinct plain-language recovery copy", (
        'message: "这次连接没有完成。还没有连上私密房间；你的口令和已加密的草稿还在。检查网络后可以重新尝试连接，或取消并返回锁屏。"',
        'message: "这次连接没有完成。已经连上私密房间，但历史消息还没有同步完；你的口令和已加密的草稿还在。可以重新尝试同步，或取消并返回锁屏。"'), 500),
    sc("unlock-local-timeout-opening-failure", "a local unlock timeout is an opening timeout failure rather than a network failure", (
        'if (err instanceof LocalUnlockTimeoutError) {', 'finishXmtpUnlockTiming("opening", "timeout");', 'setWorkState({ kind: "failed", stage: "opening", reason: "timeout"'), 180),
    sc("unlock-wrong-password-field-error-focus", "wrong-password and short-password errors stay on the password field and select it", (
        'if (err instanceof XmtpIdentityError && (err.code === "incorrect-password" || err.code === "password-too-short")) {',
        'setPasswordError(message);', 'focusInput(passwordInputRef.current, true);'), 170),
    sc("unlock-finally-singleflight-reset-current-only", "the unlock singleflight flag is reset in finally only for the current generation", (
        'if (isCurrent()) unlockInFlight.current = false;',)),
    sc("unlock-submit-creating-minimum-before-mismatch", "creating a vault validates the ten-character minimum before password confirmation", (
        'if (creating && password.length < 10) {', 'setPasswordError("新口令至少需要 10 个字符");', 'if (creating && password !== confirmation) {'), 220),
    sc("unlock-mismatch-links-error-and-focus", "mismatched creation passwords produce a linked field error and focus the confirmation input", (
        'setConfirmationError("两次输入的口令不一致，请重新输入");', 'focusInput(confirmationInputRef.current, true);'), 130),
    sc("unlock-retry-cancels-before-force", "retry cancels and clears the active handoff before forcing one fresh unlock", (
        'activeHandoff.current?.cancel();', 'activeHandoff.current = null;', 'void performUnlock({ force: true });'), 120),
    sc("unlock-cancel-generation-handoff-idle", "cancel increments generation clears the in-flight flag cancels handoff and returns to idle", (
        'attemptSequence.current += 1;', 'unlockInFlight.current = false;', 'activeHandoff.current?.cancel();', 'setWorkState({ kind: "idle" });'), 180),
    sc("unlock-diagnostics-sanitized-copy", "diagnostics copy only the timing snapshot formatted with a coarse network signal", (
        'formatXmtpUnlockDiagnosticText(snapshot, readXmtpNetworkSignal())',)),
    sc("unlock-reset-exact-trimmed-word", "destructive reset requires the exact trimmed confirmation word", (
        'if (resetConfirmation.trim() !== RESET_CONFIRMATION_WORD) {', 'setResetError(`先输入「${RESET_CONFIRMATION_WORD}」确认。`);'), 130),
    sc("unlock-reset-clears-draft-and-inputs", "destructive reset clears local identity first draft waiting draft passwords errors and confirmation state", (
        'resetLocalXmtpIdentity();', 'clearFirstUnlockDraft();', 'setWaitingDraft("");', 'setPassword("");', 'setConfirmation("");', 'setError("");'), 300),
    sc("unlock-reset-enter-ignores-ime", "IME-composed Enter never triggers destructive reset", (
        'if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;',)),
    sc("unlock-reset-danger-disabled-until-exact", "the dangerous reset button remains disabled until the exact confirmation word is present", (
        'disabled={resetConfirmation.trim() !== RESET_CONFIRMATION_WORD}',)),
    sc("unlock-password-accessibility-contract", "password inputs expose autocomplete minLength invalid description and disabled contracts", (
        'aria-invalid={passwordError ? true : undefined}', 'autoComplete={creating ? "new-password" : "current-password"}', 'minLength={creating ? 10 : undefined}', 'disabled={pending}'), 260),
    sc("unlock-first-draft-copy-local-only", "the waiting draft copy says it stays on this device and is not sent to the platform", (
        '<p className="unlock-help">只保存在这台设备，不会发给平台。</p>',)),
    sc("unlock-recovery-copy-actions", "recovery offers retry cancel and sanitized diagnostics actions", (
        'recoveryCopy?.retryLabel ?? "重新尝试"', '取消并返回锁屏', '复制脱敏诊断信息'), 180),
    sc("unlock-paper-css-44px-targets", "unlock paper inputs submit eye and reset controls keep a 44 pixel target floor", (
        '.unlock-card .unlock-field .input,', '.unlock-card .unlock-eye { width: 44px; height: 44px; }', '.unlock-card .unlock-reset-link {', 'min-height: 44px;'), 320),
)

BADGE_CASES = (
    sc("badge-lock-exit-ms-exact", "the tactile room lock animation is bounded at 170 milliseconds", (
        'const LOCK_EXIT_MS = 170;',)),
    sc("badge-status-copy-exact-three-states", "the encryption badge uses exact plain labels for ready connecting and locked states", (
        'if (ready) return "已端到端加密";', 'if (connecting) return "正在连接加密…";', 'return "加密未解锁";'), 150),
    sc("badge-short-copy-exact-three-states", "the compact badge uses exact short labels for ready connecting and locked states", (
        'if (ready) return "已加密";', 'if (connecting) return "连接中";', 'return "未解锁";'), 150),
    sc("badge-draft-detection-identity-scoped", "the lock toast checks only encrypted draft keys ending at the current lowercase identity", (
        'const suffix = `:${address.toLowerCase()}`;', 'key?.startsWith(DRAFT_KEY_PREFIX)', 'key.split(":revision:")[0].endsWith(suffix)'), 180),
    sc("badge-lock-toast-draft-cue", "the lock toast adds only the ciphertext draft preservation cue when a draft exists", (
        'return hasEncryptedDraftForIdentity(address) ? `${base}。草稿已安全保留` : base;',)),
    sc("badge-begin-lock-singleflight", "the tactile lock cannot begin twice while sealing", (
        'if (!onLock || sealingRef.current) return;', 'sealingRef.current = true;'), 100),
    sc("badge-lock-order-toast-after-lock", "tactile locking invokes the real lock before showing the calm toast", (
        'onLock();', 'toast(message, "ok");'), 80),
    sc("badge-reduced-motion-finishes-immediately", "reduced motion skips the lock animation body class and timer", (
        'if (prefersReducedMotion()) {', 'finishLock();', 'return;'), 120),
    sc("badge-finish-lock-clears-timer-class-ref", "finishLock clears the timer body class ref and React state together", (
        'window.clearTimeout(timerRef.current);', 'document.body.classList.remove(LOCKING_CLASS);', 'sealingRef.current = false;', 'setSealing(false);'), 180),
    sc("badge-unmount-settles-lock", "unmounting during tactile exit settles the lock cleanup", (
        'useEffect(() => () => finishLock(), [finishLock]);',)),
    sc("badge-details-plain-promises", "encryption details state only the three plain user-visible encryption promises", (
        '只有房间里的人能解开，平台看不到聊天内容。', '图片和文件也会先在这台设备上加锁，再发给房间里的人。', '新成员或助手进入前，需要房主邀请。'), 180),
    sc("badge-immediate-lock-visible-in-details", "the details card keeps an immediate lock action when an unlocked address and lock handler exist", (
        'className="wb-privacy__lock-action" title="锁定同一浏览器中的所有标签页" onClick={onLock}>立即锁定</button>',)),
    sc("badge-advanced-identifiers-folded", "full room and device identifiers are hidden behind the advanced disclosure", (
        '高级：完整标识', '{technicalOpen && <dl id={detailsId}>', '<dt>房间完整标识</dt>', '<dt>这台设备完整标识</dt>'), 180),
    sc("badge-session-copy-state-exact", "session key copy distinguishes unlocked preparing and locked states", (
        'if (ready) return "已在这台设备解锁；只保存在本机加密保管箱";',
        'if (connecting) return "正在准备；准备好前不会解开聊天";',
        'return "已收起；重新解锁后才能阅读";'), 160),
    sc("badge-room-lock-event-capture-first", "the badge handles room.lock in capture phase before workspace fallback", (
        'event.stopImmediatePropagation();', 'beginLockRef.current();', 'window.addEventListener("parlor:room-command", listener, true);'), 220),
    sc("badge-escape-composition-safe-refocus", "popover Escape ignores IME closes and returns focus to the badge", (
        'if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;',
        'setOpen(false);', '.wb-encryption__badge")?.focus();'), 180),
    sc("badge-outside-pointer-closes", "pressing outside the encryption popover closes it", (
        'if (target instanceof Node && rootRef.current?.contains(target)) return;', 'setOpen(false);'), 120),
    sc("badge-dialog-aria-contract", "the tactile badge exposes dialog popup expanded controls and state metadata", (
        'aria-haspopup="dialog"', 'aria-expanded={open}', 'aria-controls={open ? id : undefined}', 'data-state={details.ready ? "ready" : details.connecting ? "connecting" : "locked"}'), 160),
)

STATUS_CASES = (
    sc("status-relay-three-step-order", "invite relay progress uses approval key registration then group confirmation in order", (
        '{ label: "审批通过", done: relay.approvalPassed },', '{ label: "设备钥匙已登记", done: relay.deviceKeyRegistered },', '{ label: "等待加密群确认", done: relay.groupConfirmed },'), 150),
    sc("status-relay-current-only-after-prior-done", "a relay step is current only when every earlier step is done", (
        'const current = !step.done && steps.slice(0, index).every((item) => item.done);',)),
    sc("status-relay-error-alert-and-manual-check", "relay failure is exposed as an alert and manual checking uses a 44 pixel control", (
        '<p role="alert"', 'style={{ minHeight: 44 }}>立即检查</Button>'), 420),
    sc("status-locked-shows-unlock-notice", "a locked accepted room explains permission is open before rendering XmtpUnlock", (
        '房间权限已开通。用口令打开这台设备上的房间锁后，系统会为你登记入房。', '<XmtpUnlock onUnlock={onUnlock} />'), 120),
    sc("status-connecting-bounded-plain-copy", "connecting copy honestly bounds the wait at fifteen seconds and offers retry", (
        '通常只需要几秒。如果 15 秒内没有成功，页面会给出原因和“重试连接”。你的口令只留在这台浏览器。',)),
    sc("status-enable-binding-automatic-copy", "automatic group enabling is status copy rather than a second manual decision", (
        'binding ? "正在开启端到端加密…" : "这个房间还没开启加密对话"', '如果 15 秒内没有成功，页面会给出原因和“重试开启”'), 180),
    sc("status-enable-manual-action-canbind", "manual enablement is disabled when binding is unavailable and links to the full setup wizard", (
        '<Button size="sm" loading={binding} disabled={!canBind} onClick={onBind}>立即启用</Button>',
        '<Link to={`/setup/${encodeURIComponent(roomId)}`}>打开完整配置向导</Link>'), 160),
    sc("status-awaiting-labels-exact", "awaiting approval and add use exact noncircular plain labels", (
        'awaitingApproval: ["入房申请已提交，等待房主批准", "批准后，房主这里会自动让你看到加密聊天。"],',
        'awaitingAdd: ["这台设备的钥匙已登记", "房主在线时会自动把你加入私密对话（约 5 秒）。"],'), 120),
    sc("status-owner-notingroup-honest-recovery", "an owner outside the group sees honest key-replacement recovery rather than circular member copy", (
        '这台设备的钥匙已更换，暂时无法解密原来的对话', '如果没有其他已解锁设备，原有加密对话无法恢复。你可以新建一个房间继续。'), 160),
    sc("status-owner-single-member-note", "an owner with no other members is told the room currently has only that member", (
        '{!hasOtherMembers && <p>这个房间目前只有你一名成员。</p>}',)),
    sc("status-member-notingroup-copy", "a non-owner outside the group receives the member-facing invitation copy", (
        '<strong>{labels.notInGroup[0]}</strong>', '<p>{labels.notInGroup[1]}</p>', '重新检查入群'), 160),
    sc("status-error-preserves-local-data-copy", "connection failure explains local data remains safe and names the immediate-lock exit", (
        '你的口令和本机数据还在。平台服务器看不到聊天正文；如果需要退出，点页面顶部的“立即锁定”，这台浏览器会立刻清除已解密内容。',)),
    sc("status-bind-failure-retry-exact", "binding failure uses the exact open-failure title and retries binding rather than reconnecting", (
        'bindFailed ? "端到端加密开启失败" : "加密连接中断"', '<Button size="sm" loading={binding} disabled={!canBind} onClick={onBind}>重试开启</Button>'), 420),
    sc("status-ready-first-actions-direct", "a ready empty room leads with connect assistant and invite actions", (
        '<strong>端到端加密对话已就绪</strong>', '>接入助手</Link>', '邀请同事'), 420),
    sc("status-ready-starters-prefill-exact", "starter suggestions prefill through onStarter with their exact text", (
        '{starters.map((text) =>', 'onClick={() => onStarter(text)}'), 120),
)

ONBOARDING_CASES = (
    sc("onboarding-invite-empty-rejected", "empty onboarding invite input is rejected before parsing", (
        'const trimmed = raw.trim();', 'if (!trimmed) return null;'), 100),
    sc("onboarding-invite-only-path-or-http", "onboarding invite input accepts only root-relative paths or HTTP(S) URLs", (
        'if (trimmed.startsWith("/")) {', '} else if (/^https?:\\/\\//i.test(trimmed)) {', '} else {', 'return null;'), 260),
    sc("onboarding-invite-room-path-exact", "onboarding invite parsing requires an exact /rooms/:id path", (
        'const match = pathname.match(/^\\/rooms\\/([^/?#]+)\\/?$/);', 'if (!match) return null;'), 100),
    sc("onboarding-invite-dot-segment-rejected", "dot and dot-dot room ids are rejected after URI decoding", (
        'if (/^\\.{1,2}$/.test(decodeURIComponent(roomId))) return null;',)),
    sc("onboarding-invite-canonicalized-encoded", "valid invite targets are rebuilt with encoded room id and invite token rather than trusting raw text", (
        'const basePath = `/rooms/${encodeURIComponent(decodeURIComponent(roomId))}`;',
        'return invite ? `${basePath}?invite=${encodeURIComponent(invite)}` : basePath;'), 120),
    sc("onboarding-dismissed-key-explicit", "onboarding dismissal uses the explicit mapr-onboarding-dismissed flag", (
        'const ONBOARDING_DISMISSED_KEY = "mapr-onboarding-dismissed";', 'localStorage.setItem(ONBOARDING_DISMISSED_KEY, "1");'), 320),
    sc("onboarding-agent-seat-excludes-removed", "agent onboarding progress ignores seats whose group status is removed", (
        '(query.data ?? []).some((seat) => seat.group_status !== "removed"),',)),
    sc("onboarding-invited-member-human-count", "invite completion requires more than one human member after excluding agents", (
        'const humans = (query.data?.members ?? []).filter((member) => member.user_type !== "agent");', 'return humans.length > 1;'), 140),
    sc("onboarding-all-complete-conjunction", "onboarding completes only when room agent and invited member are all true", (
        'const allComplete = roomCount > 0 && hasAgentSeat && hasInvitedMember;',)),
    sc("onboarding-step-order-exact", "onboarding steps are room then agent then invite", (
        '{ key: "room", index: 1, label: "开第一个房间", done: progress.roomCount > 0 },',
        '{ key: "agent", index: 2, label: "接入一个助手", done: progress.hasAgentSeat },',
        '{ key: "invite", index: 3, label: "邀请一位同事", done: progress.hasInvitedMember },'), 150),
    sc("onboarding-invalid-invite-refocus-select", "an invalid pasted invite explains the problem then refocuses and selects the input", (
        'setInviteError("请粘贴有效的房间邀请链接（直接粘贴同事发给你的完整链接）");',
        'inviteInputRef.current?.focus();', 'inviteInputRef.current?.select();'), 150),
    sc("onboarding-valid-invite-navigates-target", "a valid pasted invite clears the error and navigates only to the canonical target", (
        'setInviteError("");', 'navigate(target);'), 100),
    sc("onboarding-scenario-copy-switchable", "solo and team mental models are explicit radio choices with plain copy", (
        'role="radiogroup" aria-label="选择使用方式"', '一个人先开始', '和同事一起', 'scenarioCopy[scenario].hint'), 1000),
    sc("onboarding-primary-template-action", "the empty onboarding view has one primary template action", (
        '<Button type="button" variant="primary" size="lg" onClick={handleTemplateClick}>', '用模板开第一个房间'), 120),
    sc("onboarding-practice-lazy-null-fallback", "the practice room is lazy and never blocks onboarding copy while loading", (
        '<Suspense fallback={null}><PracticeRoom /></Suspense>',)),
)

PRACTICE_CASES = (
    sc("practice-local-demo-disclaimer-exact", "the practice room states that it is a demo and the substitute assistant does not really work", (
        'const PRACTICE_DEMO_DISCLAIMER = "这是演示，替身助手不会真的干活，连上真助手后就由它接手。";',)),
    sc("practice-zero-network-scripted", "practice turns are produced by a local assistantReplyFor function rather than a send path", (
        'function assistantReplyFor(prompt: string): string {', 'const reply = assistantReplyFor(prompt);'), 600),
    sc("practice-done-storage-key", "practice completion persists only the dedicated local done key", (
        'const PRACTICE_DONE_KEY = "mapr-practice-done-v1";', 'localStorage.setItem(PRACTICE_DONE_KEY, "1");'), 750),
    sc("practice-finish-once", "finishing practice writes storage updates state and invokes completion only once", (
        'if (!done) {', 'markPracticeDone();', 'setDone(true);', 'onComplete?.();'), 140),
    sc("practice-reduced-motion-full-reply", "reduced motion appends the complete assistant reply immediately", (
        'if (prefersReducedMotion()) {', 'setTurns((prev) => [...prev, { role: "assistant", text: reply }]);'), 150),
    sc("practice-stream-two-chars-18ms", "normal motion streams two characters per eighteen-millisecond timer", (
        'index += 2;', 'timerRef.current = window.setTimeout(step, 18);'), 160),
    sc("practice-timer-cleanup-unmount", "the practice streaming timer is cleared on unmount", (
        'useEffect(() => () => window.clearTimeout(timerRef.current), []);',)),
    sc("practice-chips-real-buttons-keyboard", "prompt chips are real buttons and Enter outside IME composition activates them", (
        '<button', 'className="wb-practice__chip"', 'if (event.key === "Enter" && !(event.nativeEvent as KeyboardEvent).isComposing) {'), 240),
    sc("practice-empty-draft-not-sent", "blank practice drafts are ignored without adding a turn", (
        'const value = draft.trim();', 'if (!value) return;'), 100),
    sc("practice-completion-cta-helper", "completion shows exact done copy and routes to connect a real assistant", (
        '<span>{PRACTICE_DONE} · {PRACTICE_DEMO_DISCLAIMER}</span>', 'to="/helper"', '{PRACTICE_CTA}'), 220),
)

GROUPS = {
    PALETTE: PALETTE_CASES,
    PALETTE_CSS: tuple(case for case in PALETTE_CASES if case.name.startswith("palette-css-")),
    UNLOCK: UNLOCK_CASES,
    UNLOCK_CSS: tuple(case for case in UNLOCK_CASES if case.name == "unlock-paper-css-44px-targets"),
    BADGE: BADGE_CASES,
    STATUS: STATUS_CASES,
    ONBOARDING: ONBOARDING_CASES,
    PRACTICE: PRACTICE_CASES,
}
# CSS cases are anchored only to their stylesheets; remove their duplicates from the TSX groups.
GROUPS[PALETTE] = tuple(case for case in PALETTE_CASES if not case.name.startswith("palette-css-"))
GROUPS[UNLOCK] = tuple(case for case in UNLOCK_CASES if case.name != "unlock-paper-css-44px-targets")

SOURCE_CASES = defaultdict(list, GROUPS)


def run_checks(*, mutate=False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)
