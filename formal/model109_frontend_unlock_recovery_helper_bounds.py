"""Wave 172A unlock, recovery, and helper surface boundaries."""

from model67util import SourceCase, run_source_cases

MODEL = "wave172a-frontend-unlock-recovery-helper-boundary"

SOURCE_CASES = {
    "frontend/src/components/XmtpUnlock.tsx": (
        SourceCase(
            "unlock-validates-handoff-shape",
            "An async handoff has a promise-like completion and callable lifecycle hooks",
            "Malformed handoff values enter subscription handling",
            (
                "if (!(\"done\" in value)",
                "typeof done.then === \"function\"",
                "typeof cancel === \"function\"",
                "typeof subscribeStage === \"function\"",
            ),
            gap=410,
        ),
        SourceCase(
            "unlock-local-deadline",
            "Local cryptographic unlock races a deadline and clears its timer",
            "A stalled local unlock holds the form pending indefinitely",
            (
                "reject(new LocalUnlockTimeoutError()), LOCAL_UNLOCK_TIMEOUT_MS",
                "return await Promise.race([work, timeout]);",
                "if (timer) clearTimeout(timer);",
            ),
            gap=160,
        ),
        SourceCase(
            "unlock-handoff-settles-once",
            "Handoff completion is single-settlement and cancels both timers",
            "A late timeout rewrites the outcome of a completed handoff",
            (
                "if (finished) return;",
                "finished = true;",
                "window.clearTimeout(slowTimer);",
                "window.clearTimeout(timeoutTimer);",
            ),
            gap=120,
        ),
        SourceCase(
            "unlock-handoff-safe-rejection-message",
            "A rejected handoff promise maps to a generic failure message",
            "Raw handoff failure data enters the unlock UI",
            (
                "handoff.done.then(",
                "() => finish({ kind: \"settled\", result: { kind: \"failed\", message: HANDOFF_FAILURE_MESSAGE } })",
            ),
            gap=100,
        ),
        SourceCase(
            "unlock-room-draft-scope",
            "First-draft persistence requires a room and opens an encrypted draft scoped to room and identity",
            "An unscoped draft is written under a different identity or room",
            (
                "const roomId = roomIdFromLocation();",
                "if (!roomId) return false;",
                "const draft = openEncryptedDraft({ roomId, identityAddress: inboxAddress(privateKey) }, privateKey);",
            ),
            gap=95,
        ),
        SourceCase(
            "unlock-draft-saves-and-closes",
            "Encrypted draft persistence merges distinct text and closes the handle even on failure",
            "The draft remains open after an unsuccessful save",
            (
                "draft.save([...new Set([draft.text, text].filter(Boolean))].join(\"\\n\\n\"));",
                "finally {",
                "draft.close();",
            ),
            gap=140,
        ),
        SourceCase(
            "unlock-existing-vault-decrypts",
            "A vault already present uses the existing private key unlock path",
            "Existing encrypted identity is overwritten at unlock",
            (
                "if (loadEncryptedVault(storage)) {",
                "finishLegacyXmtpMigration(storage);",
                "return unlockPrivateKey(password, storage);",
            ),
            gap=100,
        ),
        SourceCase(
            "unlock-new-key-password-minimum",
            "Vault creation requires a passphrase of at least ten characters",
            "A new encrypted vault accepts a shorter passphrase",
            (
                "if (password.length < 10) throw new XmtpIdentityError(\"password-too-short\");",
            ),
        ),
        SourceCase(
            "unlock-validates-legacy-key",
            "Migration checks the legacy key shape and validates its derived address",
            "Malformed legacy key material is migrated",
            (
                "if (legacy && !/^0x[0-9a-fA-F]{64}$/.test(legacy)) {",
                "const key = legacy || generatePrivateKey();",
                "inboxAddress(key);",
            ),
            gap=420,
        ),
        SourceCase(
            "unlock-interrupted-migration-fails",
            "A pending migration without a legacy key fails before generating a replacement",
            "Interrupted migration silently replaces the original identity",
            (
                "if (!legacy && hasLegacyXmtpMigration(storage)) throw new XmtpIdentityError(\"legacy-migration-interrupted\");",
                "const key = legacy || generatePrivateKey();",
            ),
            gap=80,
        ),
        SourceCase(
            "unlock-encrypts-before-storage",
            "Vault creation stores serialized encryption output",
            "Raw identity material reaches vault storage",
            (
                "const vault = await encryptPrivateKey(key, password);",
                "const serialized = JSON.stringify(vault);",
                "storage.setItem(VAULT_STORAGE_KEY, serialized);",
            ),
            gap=80,
        ),
        SourceCase(
            "unlock-verifies-write-before-migration-cleanup",
            "Vault creation checks storage readback before clearing migration state",
            "Failed vault storage makes legacy identity recovery impossible",
            (
                "if (storage.getItem(VAULT_STORAGE_KEY) !== serialized) throw new XmtpIdentityError(\"identity-save-failed\");",
                "finishLegacyXmtpMigration(storage);",
                "return key;",
            ),
            gap=100,
        ),
        SourceCase(
            "unlock-session-invalidation-clears-secrets",
            "Session invalidation fences pending attempts and clears secret and draft UI state",
            "A prior session's input remains available after invalidation",
            (
                "subscribeSessionInvalidation(() => {",
                "attemptSequence.current += 1;",
                "setPassword(\"\");",
                "setConfirmation(\"\");",
                "setWaitingDraft(\"\");",
            ),
            gap=260,
        ),
        SourceCase(
            "unlock-shares-pending-decryption",
            "An unsettled local decryption is reused across retries",
            "A retry starts concurrent local decryption work",
            (
                "const existing = unlockAttempt.current;",
                "if (existing && !existing.settled) return existing.promise;",
                "promise: Promise.resolve().then(() => unlock(secret)),",
            ),
            gap=120,
        ),
        SourceCase(
            "unlock-draft-clears-only-after-save",
            "The first draft is cleared only after encrypted draft persistence succeeds",
            "A failed encrypted save drops the local draft",
            (
                "const saved = await persistFirstUnlockDraft(key, draft);",
                "if (!saved) return;",
                "clearFirstUnlockDraft();",
            ),
            gap=65,
        ),
        SourceCase(
            "unlock-stale-decryption-fenced",
            "A resolved unlock publishes its key only for the current attempt",
            "An obsolete attempt publishes its local key after invalidation",
            (
                "const key = await withLocalUnlockTimeout(beginUnlockAttempt(password));",
                "if (!isCurrent()) return;",
                "setUnlockedXmtpKey(key);",
            ),
            gap=75,
        ),
        SourceCase(
            "unlock-handoff-timeout-cancels",
            "A timed-out handoff is canceled before reporting failure",
            "Timed-out handoff work keeps mutating unlock state",
            (
                "if (wait.kind === \"timeout\") {",
                "handoff.cancel();",
                "finishXmtpUnlockTiming(handoffStage, \"timeout\");",
            ),
            gap=110,
        ),
        SourceCase(
            "unlock-ready-clears-password",
            "A ready handoff persists the draft then clears both passphrase fields for the current attempt",
            "Successful unlock leaves the passphrase visible in form state",
            (
                "if (wait.result.kind === \"ready\") {",
                "await handoffFirstDraft(key);",
                "if (!isCurrent()) return;",
                "setPassword(\"\");",
                "setConfirmation(\"\");",
            ),
            gap=230,
        ),
        SourceCase(
            "unlock-form-suppresses-native-submit",
            "Passphrase submit prevents native form submission and blocks reentry while pending",
            "Browser form submission bypasses the local unlock lifecycle",
            (
                "function handleSubmit(event: FormEvent<HTMLFormElement>) {",
                "event.preventDefault();",
                "if (pending) return;",
            ),
            gap=100,
        ),
        SourceCase(
            "unlock-creation-confirms-password",
            "Creating a vault rejects mismatched confirmation before local unlock runs",
            "A typo creates a vault under an unintended passphrase",
            (
                "if (creating && password !== confirmation) {",
                "focusInput(confirmationInputRef.current, true);",
                "return;",
                "void performUnlock();",
            ),
            gap=220,
        ),
        SourceCase(
            "unlock-cancel-fences-attempt",
            "Cancel invalidates the attempt and cancels its active handoff",
            "Canceled work still completes the active unlock UI",
            (
                "attemptSequence.current += 1;",
                "activeHandoff.current?.cancel();",
                "activeHandoff.current = null;",
                "setError(\"\");",
            ),
            gap=100,
        ),
        SourceCase(
            "unlock-diagnostics-copies-projection",
            "Diagnostic copying uses timing and network projection",
            "Clipboard copy takes raw unlock input",
            (
                "const snapshot = xmtpUnlockTimingSnapshot();",
                "copyTextToClipboard(formatXmtpUnlockDiagnosticText(snapshot, readXmtpNetworkSignal()));",
            ),
            gap=140,
        ),
        SourceCase(
            "unlock-reset-explicit-confirmation",
            "Identity reset requires the confirmation word and clears the first draft",
            "An unconfirmed reset destroys local identity and draft",
            (
                "if (resetConfirmation.trim() !== RESET_CONFIRMATION_WORD) {",
                "return;",
                "resetLocalXmtpIdentity();",
                "clearFirstUnlockDraft();",
            ),
            gap=200,
        ),
        SourceCase(
            "unlock-password-hidden-by-default",
            "Password input type derives from an explicit reveal toggle",
            "The passphrase is rendered as visible text without reveal",
            (
                "const [showPassword, setShowPassword] = useState(false);",
                "const passwordType = showPassword ? \"text\" : \"password\";",
                "id=\"xmtp-unlock-password\"",
                "type={passwordType}",
            ),
            gap=14000,
        ),
    ),
    "frontend/src/lib/xmtpUnlockSession.ts": (
        SourceCase(
            "unlock-waiting-draft-stays-in-memory",
            "The pre-unlock draft setter stores text in session module memory",
            "Waiting draft text persists in plaintext browser storage",
            (
                "export function rememberFirstUnlockDraft(text: string): void {\n  waitingFirstDraft = text;\n}",
            ),
        ),
    ),
    "frontend/src/components/RecoveryDrill.tsx": (
        SourceCase(
            "recovery-reads-identity-settings",
            "Recovery lookup is scoped to the current identity's settings and reads a recovery record",
            "Recovery status is taken from an unrelated identity or preference",
            (
                "prefs.getLocalPrefs({ roomId: \"__settings__\", identityAddress }, material)",
                "if (cancelled) return;",
                "const passed = records.find((record) => record.kind === \"recovery\");",
            ),
            gap=215,
        ),
        SourceCase(
            "recovery-no-identity-skips-write",
            "Recovery confirmation without an identity invokes the callback without persisting",
            "Identity-less confirmation writes shared state",
            (
                "if (!identityAddress) { onFamilyConfirmed(); return; }",
            ),
        ),
        SourceCase(
            "recovery-persist-timestamp-only",
            "The stored recovery record contains settings metadata and timestamps",
            "Recovery persistence includes password or key fields",
            (
                "{ v: 1, kind: \"recovery\", roomId: \"__settings__\", dueAt: passedAt, at: passedAt },",
                "await prefs.putLocalPref(scope, material, records);",
            ),
            gap=100,
        ),
        SourceCase(
            "recovery-replaces-old-stamp",
            "Saving a recovery timestamp preserves other preferences and replaces prior recovery entries",
            "A drill retry loses nonrecovery preferences or appends stale stamps",
            (
                "...existing.filter((record) => record.kind !== \"recovery\"),",
                "{ v: 1, kind: \"recovery\", roomId: \"__settings__\"",
            ),
            gap=130,
        ),
        SourceCase(
            "recovery-try-requires-saved",
            "The recovery try handler requires a saved backup acknowledgment",
            "Recovery can be marked tried before saving",
            (
                "function markTried() {",
                "if (!saved) return;",
                "setTried(true);",
                "onTryPassed();",
            ),
            gap=100,
        ),
        SourceCase(
            "recovery-family-requires-try",
            "Family confirmation requires the try step before persisting completion",
            "Recovery completion persists without the try step",
            (
                "function markFamily() {",
                "if (!tried) return;",
                "setFamily(true);",
                "void persistPassed();",
            ),
            gap=100,
        ),
        SourceCase(
            "recovery-badge-requires-progress",
            "A previous timestamp alone does not mark the current drill passed",
            "A fresh drill immediately displays a passed badge",
            (
                "const badge = recoveryBadge(step === \"passed\" ? \"passed\" : \"write\", persistedPassedAt",
            ),
        ),
    ),
    "frontend/src/components/PracticeRoom.tsx": (
        SourceCase(
            "practice-stores-only-completion-flag",
            "Practice completion stores a fixed flag",
            "A practice message is written to the completion record",
            (
                "function markPracticeDone(): void {",
                "localStorage.setItem(PRACTICE_DONE_KEY, \"1\");",
            ),
            gap=100,
        ),
        SourceCase(
            "practice-form-remains-local",
            "Practice submit prevents native submission and routes only nonempty text to the demo handler",
            "Practice text is submitted by the browser or blank text starts a turn",
            (
                "event.preventDefault();",
                "const value = draft.trim();",
                "if (!value) return;",
                "setDraft(\"\");",
                "askUser(value);",
            ),
            gap=150,
        ),
        SourceCase(
            "practice-reply-uses-local-state",
            "Practice reply derives from the local script and appends to local turns",
            "Practice replies dispatch a real task to a connected agent",
            (
                "const reply = assistantReplyFor(prompt);",
                "setTurns((prev) => [...prev, { role: \"user\", text: prompt }]);",
            ),
            gap=95,
        ),
        SourceCase(
            "practice-prompt-is-text",
            "Practice log renders user and assistant turns as text interpolation",
            "Practice input is treated as executable markup",
            (
                "{turns.map((turn, index) => (",
                "<span>{turn.text}</span>",
            ),
            gap=280,
        ),
        SourceCase(
            "practice-ime-guard",
            "Enter on a practice chip does not trigger while an IME is composing",
            "Composing a character unexpectedly submits a practice prompt",
            (
                "if (event.key === \"Enter\" && !(event.nativeEvent as KeyboardEvent).isComposing) {",
                "event.preventDefault();",
                "askUser(chip);",
            ),
            gap=120,
        ),
        SourceCase(
            "practice-reduced-motion-no-stream",
            "Reduced-motion mode adds a complete reply before returning from local simulation",
            "Reduced-motion users still get an animated reply",
            (
                "if (prefersReducedMotion()) {",
                "setTurns((prev) => [...prev, { role: \"assistant\", text: reply }]);",
                "return;",
            ),
            gap=120,
        ),
        SourceCase(
            "practice-unmount-clears-timer",
            "Leaving practice clears the recorded animation timer",
            "The active demo timer updates state after unmount",
            (
                "useEffect(() => () => window.clearTimeout(timerRef.current), []);",
            ),
        ),
    ),
    "frontend/src/components/HelperLink.tsx": (
        SourceCase(
            "helper-link-special-cases-local-console",
            "Console links use the fixed helper origin or the approval console URL builder",
            "A caller chooses an arbitrary console origin",
            (
                "if (action === \"console\") return",
                "if (\"approvalPort\" in action) return ownerConsolePageUrl(action.approvalPort);",
                "return helperHandoffUrl(action);",
            ),
            gap=100,
        ),
        SourceCase(
            "helper-popup-mobile-and-opener-fence",
            "Programmatic helper opening blocks mobile and disables opener and referrer",
            "The linked page inherits the opener or referrer",
            (
                "if (isMobileBrowser()) return null;",
                "return window.open(urlFor(action), \"_blank\", \"noopener,noreferrer\");",
            ),
            gap=60,
        ),
        SourceCase(
            "helper-rendered-url-derived",
            "A rendered helper link calculates the href from the action after applying props",
            "A spread prop replaces the calculated helper destination",
            (
                "if (isMobileBrowser()) return null;",
                "{...props} href={urlFor(action)}",
            ),
            gap=70,
        ),
    ),
    "frontend/src/lib/localHelper.ts": (
        SourceCase(
            "helper-uses-fixed-loopback-origin",
            "The local helper handoff uses a fixed loopback origin",
            "Local helper handoff can send its URL to another origin",
            (
                "export const HELPER_ORIGIN = \"http://127.0.0.1:8790\";",
            ),
        ),
        SourceCase(
            "helper-pairing-code-and-expiry-validated",
            "The pairing API validates token syntax and timestamp before returning the code",
            "An unvalidated pairing token or timestamp reaches the link builder",
            (
                "export async function createPairingCode(): Promise<PairingCode>",
                "typeof data.code !== \"string\" || !/^mpc_[\\w-]+\\.[\\w-]+$/u.test(data.code)",
                "typeof data.expires_at !== \"string\" || !Number.isFinite(Date.parse(data.expires_at))",
                "return { code: data.code, expires_at: data.expires_at };",
            ),
            gap=350,
        ),
        SourceCase(
            "helper-pairing-fragment-encodes-code",
            "The local handoff places an encoded pairing code in a fragment",
            "A pairing code becomes a sent query parameter or can add fragment parameters",
            (
                "if (\"pair\" in action) {",
                "/#pair=${encodeURIComponent(action.pair)}",
            ),
            gap=80,
        ),
        SourceCase(
            "helper-ticket-fragment-encodes-fields",
            "The ticket handoff encodes both values and leaves them in the fragment",
            "A join ticket reaches the HTTP request URL",
            (
                "const params = new URLSearchParams({ ticket: action.ticket, agent: action.agentKey });",
                "/#${params.toString()}",
            ),
            gap=90,
        ),
        SourceCase(
            "helper-preset-omits-empty-scope",
            "Preset handoff includes optional pairing and room fields only when trimmed values exist",
            "Blank scope or pair parameters shadow the local default",
            (
                "if (action.pairCode && action.pairCode.trim()) {",
                "params.set(\"pair\", action.pairCode.trim());",
                "if (action.roomId && action.roomId.trim()) {",
                "params.set(\"room\", action.roomId.trim());",
            ),
            gap=190,
        ),
    ),
    "frontend/src/lib/ownerConsole.ts": (
        SourceCase(
            "helper-approval-console-loopback",
            "Owner console URL construction pins the host to IPv4 loopback",
            "Approval console navigation can use a remote host",
            (
                "export function ownerConsoleUrl(port: number, path: string): string {",
                "http://127.0.0.1:",
            ),
            gap=70,
        ),
    ),
    "frontend/src/components/agents/PairingGuide.tsx": (
        SourceCase(
            "helper-pairing-link-requires-live-code",
            "Direct pairing handoff requires an unexpired code on desktop with a running helper",
            "An expired code or unavailable helper gets a direct pairing action",
            (
                "{!expired && !mobile && helperRunning && <HelperLink",
            ),
        ),
        SourceCase(
            "helper-pairing-fallback-excludes-expired-code",
            "The generic desktop helper link falls back to console when the pairing code is expired",
            "Generic navigation embeds an expired pairing token",
            (
                "{!mobile && <HelperLink className=\"wb-pairing__link\"",
                "pairing && !expired ? { pair: pairing.code } : \"console\"",
            ),
            gap=100,
        ),
    ),
    "frontend/src/components/HelperIntroDemo.tsx": (
        SourceCase(
            "helper-demo-motion-sets-static-stage",
            "Reduced-motion preference switches the demo to a stopped final stage",
            "Animated playback continues after a reduced-motion change",
            (
                "if (!reducedMotion) return;",
                "setActiveStep(DEMO_STEPS[2]);",
                "setPlaying(false);",
            ),
            gap=95,
        ),
        SourceCase(
            "helper-demo-cancels-playback-timer",
            "Demo playback schedules only when playing and disposes of its timer on effect cleanup",
            "Paused or unmounted demo leaves autoplay scheduled",
            (
                "if (!playing || reducedMotion) return;",
                "const timer = window.setTimeout(() => {",
                "return () => window.clearTimeout(timer);",
            ),
            gap=130,
        ),
        SourceCase(
            "helper-demo-manual-step-stops-playback",
            "Manual step selection stops autoplay and uses the selected sample step",
            "The demo instantly advances away from a manually selected step",
            (
                "setActiveStep(step);",
                "setPlaying(false);",
            ),
            gap=75,
        ),
    ),
    "frontend/src/components/PeekDrawer.tsx": (
        SourceCase(
            "peek-no-ime-intercept",
            "Space peek ignores active composition",
            "A keyboard shortcut interrupts text composition",
            (
                "if (event.isComposing || event.keyCode === 229) return false;",
            ),
        ),
        SourceCase(
            "peek-no-editable-intercept",
            "Space peek ignores editable controls and native form inputs",
            "Typing space opens the drawer over an active input",
            (
                "if (target.isContentEditable || target.closest(\"[contenteditable]\")) return false;",
                "if (tag === \"INPUT\" || tag === \"TEXTAREA\" || tag === \"SELECT\") return false;",
            ),
            gap=110,
        ),
        SourceCase(
            "peek-no-native-activation-intercept",
            "Space peek defers to focused links and buttons",
            "Space opens a drawer instead of activating the focused control",
            (
                "if (target.closest(\"button, a, [role=\\\"button\\\"]\")) return false;",
            ),
        ),
        SourceCase(
            "peek-locked-gates-facts",
            "The locked branch displays the unlock prompt before the alternate branch with task facts",
            "Locked preview shows the task actor or action",
            (
                "{item.locked ? (",
                "{PEER_LOCKED_TEXT}",
                ") : (",
                "<dd>{item.who}</dd>",
                "<dd>{item.what}</dd>",
            ),
            gap=340,
        ),
        SourceCase(
            "peek-locked-gates-summary-and-actions",
            "Summary and approval actions belong to the unlocked branch",
            "A locked preview discloses summary or enables approval actions",
            (
                "{PEER_LOCKED_TEXT}",
                ") : (",
                "{item.summary ? <p className=\"wb-peek__summary\">{item.summary}</p> : null}",
                "onClick={() => onApprove?.(item)}",
            ),
            gap=880,
        ),
    ),
    "frontend/src/components/ShortcutHelpModal.tsx": (
        SourceCase(
            "shortcut-modal-saves-focused-element",
            "Opening captures the previous active element and focuses the close control",
            "Opening loses keyboard focus placement",
            (
                "if (!restoreFocusRef.current && document.activeElement instanceof HTMLElement)",
                "closeButtonRef.current?.focus();",
            ),
            gap=140,
        ),
        SourceCase(
            "shortcut-modal-restores-connected-focus",
            "Closing clears the saved target and restores focus only to a still-connected element",
            "Focus restoration targets a detached or previously used element",
            (
                "const target = restoreFocusRef.current;",
                "restoreFocusRef.current = null;",
                "if (target?.isConnected) target.focus({ preventScroll: true });",
            ),
            gap=110,
        ),
        SourceCase(
            "shortcut-modal-forwards-close",
            "A modal close state calls its owner close handler",
            "The parent remains open after the modal requests close",
            (
                "onOpenChange={(next) => { if (!next) onClose(); }}",
            ),
        ),
    ),
    "frontend/src/pages/HelperPage.tsx": (
        SourceCase(
            "helper-page-mobile-probe-gate",
            "Desktop helper probing is disabled for mobile layouts and browsers",
            "The mobile pairing flow probes the current device's loopback service",
            (
                "const mobile = useViewportWidth() < 768 || isMobileBrowser();",
                "const helper = useLocalHelper(!mobile, {",
            ),
            gap=125,
        ),
        SourceCase(
            "helper-page-paired-from-probe",
            "Paired state requires the running helper's paired hello",
            "Reachability alone unlocks the paired UI",
            (
                "const paired = helper.probe?.state === \"running\" && helper.probe.hello.paired;",
            ),
        ),
        SourceCase(
            "helper-page-mobile-public-link",
            "Phone handoff uses the public helper route from the API URL origin",
            "Phone handoff includes private pairing material or a loopback URL",
            (
                "const hubOrigin = new URL(apiUrl(\"\"), window.location.href).origin;",
                "<PairingPhone url={`${hubOrigin}/helper`} />",
            ),
            gap=3300,
        ),
        SourceCase(
            "helper-page-desktop-download",
            "Download and copy actions share the configured helper package URL in the desktop branch",
            "Mobile renders desktop install actions or copy points at a different package",
            (
                "{!mobile && (",
                "href={helperPackageUrl(hubOrigin)} download",
                "<CopyButton text={helperPackageUrl(hubOrigin)}",
            ),
            gap=790,
        ),
    ),
    "frontend/src/pages/AgentsPage.tsx": (
        SourceCase(
            "fleet-deep-link-encodes-room",
            "Fleet navigation encodes room identifiers inside the route",
            "A room ID injects additional path or query syntax",
            (
                "const base = `/rooms/${encodeURIComponent(row.roomId)}`;",
            ),
        ),
        SourceCase(
            "fleet-deep-link-encodes-seat",
            "Assistant deep links encode the seat key when targeting work or blocked states",
            "Seat keys alter the assistant deep-link query",
            (
                "if (row.state === \"blocked\" || row.state === \"working\") {",
                "return `${base}?focus=assistant&seat=${encodeURIComponent(row.key)}`;",
            ),
            gap=100,
        ),
        SourceCase(
            "fleet-excludes-removed-seats",
            "Fleet rows omit removed seats from each room summary",
            "Revoked seats reappear in the active fleet",
            (
                ".filter((seat) => seat.group_status !== \"removed\")",
            ),
        ),
        SourceCase(
            "fleet-paused-state-wins",
            "Paused seat state overrides its prior work state",
            "A paused assistant appears eligible to keep working",
            (
                "state: seat.paused_at ? \"paused\" as const : stateBySeat.get(seat.seat_id) ?? \"idle\" as const,",
            ),
        ),
        SourceCase(
            "fleet-restore-matches-row-key",
            "Focus restoration matches a rendered row key and removes the saved key after focus",
            "An old fleet visit moves focus to an unrelated control",
            (
                ".find((link) => link.dataset.agentFleetKey === wanted);",
                "target.focus({ preventScroll: true });",
                "window.sessionStorage.removeItem(AGENT_FLEET_RETURN_KEY)",
            ),
            gap=190,
        ),
        SourceCase(
            "fleet-keyboard-scope",
            "Fleet keyboard navigation only handles events from fleet row links",
            "Fleet navigation steals keyboard input from unrelated controls",
            (
                "if (!(event.target instanceof HTMLElement) || !event.target.matches(\"[data-agent-fleet-link]\")) return;",
            ),
        ),
        SourceCase(
            "agents-setup-uses-selected-room",
            "Local assistant setup receives the selected room and the canonical hub origin",
            "Desktop setup uses an unrelated room or caller-supplied origin",
            (
                "const room = target.rooms.find(({ id }) => id === target.roomId);",
                "const hubOrigin = new URL(apiUrl(\"\"), window.location.href).origin;",
                "const local = useLocalAgents({ roomId: target.roomId, hubOrigin, mobile: phone });",
            ),
            gap=145,
        ),
        SourceCase(
            "agents-device-management-explicit",
            "Paired device management mounts on explicit action and closes via drawer state",
            "Device management mounts before an operator opens it",
            (
                "onClick={() => setManaging(true)}",
                "{managing && <Drawer open",
                "onClose={() => setManaging(false)}",
            ),
            gap=150,
        ),
    ),
    "frontend/src/pages/ConnectDemoPage.tsx": (
        SourceCase(
            "connect-demo-uses-freebusy-scope",
            "Calendar demo requests only the free-busy grant scope",
            "Calendar demo requests a broader calendar grant",
            (
                "appId=\"skytrip-app\"",
                "scope=\"calendar.free_busy\"",
            ),
            gap=90,
        ),
        SourceCase(
            "connect-demo-calendar-projects-count",
            "Calendar result displays the grant ID and busy interval count",
            "Calendar demo renders payload details beyond its user-facing summary",
            (
                "{calendarResult.grant?.grant_id}",
                "{calendarResult.payload?.busy?.length || 0}",
            ),
            gap=120,
        ),
        SourceCase(
            "connect-demo-receipt-scope-constrained",
            "Receipt demo limits its grant to the receipt scope with sender and date constraints",
            "Demo requests a wider mailbox scope",
            (
                "scope=\"email.receipt\"",
                "constraints={{ query: \"from:12306\", date_from: \"2026-10-01\", date_to: \"2026-10-10\" }}",
            ),
            gap=150,
        ),
        SourceCase(
            "connect-demo-receipt-projects-text",
            "Receipt demo renders the returned subject and excerpt as text",
            "Receipt payload is rendered as executable markup",
            (
                "{receiptResult.payload?.subject}",
                "{receiptResult.payload?.body_excerpt}",
            ),
            gap=100,
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)
