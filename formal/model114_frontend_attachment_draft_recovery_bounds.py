"""Bounded encrypted-attachment, room status, and decision contracts from Wave 177A."""

from collections import defaultdict
from dataclasses import dataclass, replace

from model67util import SourceCase, TransitionCase

MODEL = "wave177a-frontend-attachment-draft-recovery"
ROOM = "frontend/src/components/room/"
MESSAGE = ROOM + "EncryptedAttachmentMessage.tsx"
PREVIEW = ROOM + "EncryptedAttachmentPreview.tsx"
DOCK = ROOM + "ComposerAttachmentDock.tsx"
COMPOSER = ROOM + "Composer.tsx"
STALLED = ROOM + "StalledRecoveryCard.tsx"
STATUS = ROOM + "RoomStatusCard.tsx"
STRIP = ROOM + "AssistantStatusStrip.tsx"
DECISION = ROOM + "InlineDecisionCard.tsx"
PAGE = "frontend/src/pages/RoomPage.tsx"
LIB = "frontend/src/lib/"
FORMAT = LIB + "encryptedAttachmentChunkFormat.ts"
CRYPTO = LIB + "encryptedAttachmentChunkCrypto.ts"
TRANSFERS = LIB + "encryptedAttachmentChunkTransfers.ts"
STREAM_ITEMS = LIB + "domain/streamItems.ts"
REQUESTS = "frontend/src/hooks/room/useRoomRequestDecisions.ts"


def cases(path, fragments, step, rows, *, actions=("evaluate",), gap=350):
    for name, initial, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap)
        yield TransitionCase(path, source, initial, actions, transition, expected)


MAX_BYTES = 10 * 1024 * 1024
CHUNK_THRESHOLD = 240 * 1024


def file_selection(state, _, mutation):
    size, disabled = state
    if size is None or (disabled and mutation != "ignore disabled"):
        return "ignore"
    if size > MAX_BYTES and mutation != "remove size cap":
        return "error without retry"
    if size == MAX_BYTES and mutation == "exclusive cap":
        return "error without retry"
    if CHUNK_THRESHOLD < size <= MAX_BYTES or (size == CHUNK_THRESHOLD and mutation == "inclusive threshold"):
        return "chunked" if mutation != "disable chunking" else "single"
    return "single"


@dataclass(frozen=True)
class Preparation:
    generation: int = 1
    active: int | None = 1
    phase: str = "encrypting"
    prepared: tuple[str, ...] = ()
    registered: tuple[str, ...] = ()


def prepare(state, action, mutation):
    if action in ("cancel", "unmount"):
        return replace(state, generation=state.generation + 1, active=None,
                       phase="idle" if action == "cancel" else state.phase)
    if action == "new selection":
        return replace(state, generation=state.generation + 1, active=state.generation + 1, phase="encrypting")
    generation, event = action.split(":")
    generation = int(generation)
    if event == "finally":
        return replace(state, active=None) if state.active == generation or mutation == "clear newer controller" else state
    if generation != state.generation and mutation != "publish stale":
        return state
    if event == "aborted":
        return replace(state, phase="error") if mutation == "surface abort" else state
    if event == "failed":
        return replace(state, phase="error")
    if event == "chunked":
        payload = "raw bytes" if mutation == "register raw" else "encrypted chunks"
        return replace(state, phase="idle", prepared=(*state.prepared, "envelope and key"),
                       registered=(*state.registered, payload))
    payload = "raw bytes" if mutation == "publish raw" else "envelope and key"
    return replace(state, phase="idle", prepared=(*state.prepared, payload))


def attachment_send(state, action, mutation):
    pending, sent = state
    if action == "send manifest":
        return pending, (*sent, "encrypted manifest")
    if not pending:
        return pending, sent
    content = "plain text" if mutation == "serialize plaintext" else pending[0]
    return pending[1:], (*sent, content)


def composer_cases():
    for name, state, expected, mutation, path, fragments in (
        ("disabled-file", (0, True), "ignore", "ignore disabled", DOCK, ("if (!file || disabled) return;",)),
        ("disabled-oversize", (MAX_BYTES + 1, True), "ignore", "ignore disabled", DOCK, ("if (!file || disabled) return;",)),
        ("one-byte-over-cap", (MAX_BYTES + 1, False), "error without retry", "remove size cap", DOCK,
         ("if (file.size > MAX_ENCRYPTED_ATTACHMENT_BYTES)", "retryFile: null", "return;")),
        ("double-cap", (2 * MAX_BYTES, False), "error without retry", "remove size cap", DOCK,
         ("if (file.size > MAX_ENCRYPTED_ATTACHMENT_BYTES)", "retryFile: null", "return;")),
        ("exact-cap", (MAX_BYTES, False), "chunked", "exclusive cap", DOCK,
         ("if (file.size > MAX_ENCRYPTED_ATTACHMENT_BYTES)", "void startEncryption(file)")),
        ("exact-single-threshold", (CHUNK_THRESHOLD, False), "single", "inclusive threshold", FORMAT,
         ("export function shouldUseChunkedAttachment(", "byteSize > 240 * 1024")),
        ("first-chunked-byte", (CHUNK_THRESHOLD + 1, False), "chunked", "disable chunking", FORMAT,
         ("export function shouldUseChunkedAttachment(", "byteSize > 240 * 1024")),
        ("last-byte-below-cap", (MAX_BYTES - 1, False), "chunked", "disable chunking", FORMAT,
         ("byteSize > 240 * 1024 && byteSize <= MAX_ENCRYPTED_ATTACHMENT_BYTES",)),
    ):
        yield from cases(path, fragments, file_selection, ((f"file-{name}", state, expected, mutation),))
    for event in ("single", "chunked", "failed"):
        for invalidator in ("cancel", "unmount", "new selection"):
            guard = "generationRef.current !== generation || controller.signal.aborted"
            fragments = ("} catch (error) {", guard) if event == "failed" else (
                ("await encryptChunkedXmtpAttachment", guard, "registerOutboundChunkedAttachment") if event == "chunked"
                else ("await encryptXmtpAttachment", guard, "onReady({")
            )
            expected = Preparation(2, 2 if invalidator == "new selection" else None,
                                   "idle" if invalidator == "cancel" else "encrypting")
            yield from cases(DOCK, fragments, prepare, (
                (f"prepare-{invalidator.replace(' ', '-')}-drops-stale-{event}", Preparation(), expected, "publish stale"),
            ), actions=(invalidator, f"1:{event}"))
    yield from cases(DOCK, ("} finally {", "if (controllerRef.current === controller) controllerRef.current = null;"), prepare, (
        ("prepare-older-finally-preserves-new-controller", Preparation(), Preparation(2, 2), "clear newer controller"),
    ), actions=("new selection", "1:finally"))
    for error in ("XmtpAttachmentError", "ChunkedAttachmentError"):
        yield from cases(DOCK, (f'if (error instanceof {error} && error.code === "aborted") return;',), prepare, (
            (f"prepare-ignores-aborted-{error}", Preparation(), Preparation(active=None), "surface abort"),
        ), actions=("1:aborted", "1:finally"))
    yield from cases(DOCK, ("const encrypted = await encryptChunkedXmtpAttachment",
                            "registerOutboundChunkedAttachment({", "chunks: encrypted.chunks,"), prepare, (
        ("prepare-registers-ciphertext-chunks", Preparation(),
         Preparation(active=None, phase="idle", prepared=("envelope and key",), registered=("encrypted chunks",)), "register raw"),
    ), actions=("1:chunked", "1:finally"))
    yield from cases(DOCK, ("const encrypted = await encryptXmtpAttachment(common);", "envelope = encrypted.envelope;",
                            "key = encrypted.key;", "onReady({", "envelope,", "key,"), prepare, (
        ("prepare-single-publishes-only-encrypted-transfer", Preparation(),
         Preparation(active=None, phase="idle", prepared=("envelope and key",)), "publish raw"),
    ), actions=("1:single", "1:finally"))
    for count in (1, 2, 3):
        chunks = tuple(f"ciphertext {index}" for index in range(count))
        yield from cases(TRANSFERS, ('await input.send(input.manifestContent, { kind: "manifest" })',
                                     "const content = serializeChunkedAttachmentFrame({", "ciphertext:",
                                     'await input.send(content, { kind: "chunk", index })'), attachment_send, (
            (f"send-{count}-ciphertext-frames-after-manifest", (chunks, ()), ((), ("encrypted manifest", *chunks)), "serialize plaintext"),
        ), actions=("send manifest", *("send chunk" for _ in chunks)), gap=700)


@dataclass(frozen=True)
class Preview:
    active: bool = True
    phase: str = "decrypting"
    started: int = 0
    subscribed: bool = False
    controller: bool = True
    has_url: bool = False
    revoked: int = 0


def preview(state, action, mutation):
    if action == "open manifest":
        return replace(state, subscribed=True)
    if action == "close":
        return replace(state, active=False, phase="idle", subscribed=state.subscribed if mutation == "keep listener" else False,
                       controller=mutation == "keep controller",
                       has_url=state.has_url and mutation == "skip revoke",
                       revoked=state.revoked + (state.has_url and mutation != "skip revoke"))
    if not state.active and mutation != "accept late completion":
        return state
    if action.startswith("receive"):
        if state.started and mutation != "assemble again":
            return state
        if action == "receive conflict" and mutation != "ignore conflict":
            return replace(state, phase="error", started=1)
        if action == "receive partial" and mutation != "assemble partial":
            return replace(state, phase="receiving")
        return replace(state, phase="decrypting", started=state.started + 1)
    if action == "success image":
        return replace(state, phase="ready", has_url=True)
    if action == "success text":
        return replace(state, phase="ready")
    if action == "aborted":
        return replace(state, phase="cancelled" if mutation != "abort as error" else "error")
    return replace(state, phase="error" if mutation != "show failed bytes" else "ready")


def decrypt_checks(state, _, mutation):
    faults = state
    for fault, outcome in (
        ("manifest", "invalid_manifest"),
        ("conflict", "integrity"),
        ("count", "incomplete"),
        ("key", "decryption_failed"),
        ("chunk index", "incomplete"),
        ("ciphertext length", "integrity"),
        ("ciphertext digest", "integrity"),
        ("authentication", "integrity"),
        ("plaintext length", "integrity"),
        ("plaintext digest", "integrity"),
    ):
        if fault in faults and fault != mutation:
            return outcome
    return "plaintext"


def preview_cases():
    for event, expected, mutation, fragments in (
        ("receive partial", Preview(phase="receiving", subscribed=True), "assemble partial",
         ("if (reception.receivedCount >= manifest.chunkCount)", "assembleChunked(manifest)", 'kind: "receiving"')),
        ("receive conflict", Preview(phase="error", started=1, subscribed=True), "ignore conflict",
         ("if (reception.conflicted)", "assemblyStarted = true", 'setState({ kind: "error"')),
    ):
        yield from cases(PREVIEW, fragments, preview, (
            (event.replace(" ", "-"), Preview(), expected, mutation),
        ), actions=("open manifest", event))
    for event in ("receive full", "receive conflict"):
        phase = "decrypting" if event == "receive full" else "error"
        yield from cases(PREVIEW, ("if (!active || assemblyStarted) return;", "getChunkedAttachmentReception"), preview, (
            (f"{event.replace(' ', '-')}-ignores-later-reception",
             Preview(), Preview(phase=phase, started=1, subscribed=True), "assemble again"),
        ), actions=("open manifest", event, "receive full"))
    for event in ("success image", "success text", "decrypt failure", "aborted"):
        callback = "const finishWithPlaintext" if event.startswith("success") else "const failWith"
        yield from cases(PREVIEW, (callback, "if (!active) return;"), preview, (
            (f"preview-close-ignores-late-{event.replace(' ', '-')}", Preview(),
             Preview(active=False, phase="idle", controller=False), "accept late completion"),
        ), actions=("close", event))
    for mutation, fragment in (
        ("keep listener", "unsubscribeReception?.();"),
        ("keep controller", "if (controllerRef.current === controller) controllerRef.current = null;"),
        ("skip revoke", "URL.revokeObjectURL(objectUrl)"),
    ):
        yield from cases(PREVIEW, ("active = false;", "controller.abort();", fragment), preview, (
            (f"preview-cleanup-{mutation.replace(' ', '-')}", Preview(),
             Preview(active=False, phase="idle", controller=False, revoked=1), mutation),
        ), actions=("open manifest", "success image", "close"))
    yield from cases(PREVIEW, ('error.code === "aborted"', 'setState({ kind: "cancelled" })', 'setState({ kind: "error"'),
                     preview, (("preview-abort-is-cancelled", Preview(), Preview(phase="cancelled"), "abort as error"),),
                     actions=("aborted",))
    yield from cases(PREVIEW, ("const failWith", 'setState({ kind: "error", message: errorMessage(error) })'), preview, (
        ("preview-decryption-error-exposes-no-bytes", Preview(), Preview(phase="error"), "show failed bytes"),
    ), actions=("decrypt failure",))
    for name, outcome, fragment in (
        ("manifest", "invalid_manifest", "if (!manifest) throw new ChunkedAttachmentError"),
        ("conflict", "integrity", "if (entry?.conflicted) throw integrityMismatch();"),
        ("count", "incomplete", "entry.chunks.size < manifest.chunkCount)) throw incomplete();"),
        ("key", "decryption_failed", "encodedKey = parseXmtpAttachmentKey(input.key);"),
        ("chunk index", "incomplete", "if (!ciphertext) throw incomplete();"),
        ("ciphertext length", "integrity", "if (ciphertext.byteLength !== expectedPlaintextBytes + AES_GCM_TAG_BYTES) throw integrityMismatch();"),
        ("ciphertext digest", "integrity", "if (actualDigest !== expectedDigest) throw integrityMismatch();"),
        ("authentication", "integrity", "subtle.decrypt("),
        ("plaintext length", "integrity", "if (decrypted.byteLength !== expectedPlaintextBytes) throw integrityMismatch();"),
        ("plaintext digest", "integrity", "if (actualPlaintextDigest !== manifest.plaintextSha256) throw integrityMismatch();"),
    ):
        yield from cases(CRYPTO, ("export async function decryptStoredChunkedXmtpAttachment", fragment),
                         decrypt_checks, ((f"decrypt-rejects-{name.replace(' ', '-')}", (name,), outcome, name),), gap=3900)


def resolve_message(state, _, mutation):
    stored, parsed_type = state
    if stored and mutation != "prefer content":
        return "stored"
    return "parsed" if parsed_type == "attachment" or mutation == "accept any message" else None


def open_message(state, action, mutation):
    room_matches, attachment_matches, opened = state
    if action == "focus":
        valid = (room_matches or mutation == "ignore room") and (attachment_matches or mutation == "ignore attachment")
    else:
        valid = action in ("Enter", " ") if mutation != "keyboard guard flipped" else action not in ("Enter", " ")
    return room_matches, attachment_matches, opened or valid


def message_cases():
    yield from cases(MESSAGE, ("const stored = encryptedAttachmentForMessage(message.id);", "if (stored) return stored;",
                              'return parsed.kind === "attachment" ? parsed.message.attachment : null;'), resolve_message, (
        ("message-store-takes-precedence", (True, "attachment"), "stored", "prefer content"),
        ("message-rejects-text-fallback", (False, "text"), None, "accept any message"),
    ))
    yield from cases(MESSAGE, ("if (detail?.roomId !== message.room_id || detail.attachmentId !== attachment.id) return;",
                              "setOpen(true);"), open_message, (
        ("focus-ignores-other-room", (False, True, False), (False, True, False), "ignore room"),
        ("focus-ignores-other-attachment", (True, False, False), (True, False, False), "ignore attachment"),
    ), actions=("focus",))
    for label, key, opened in (("enter", "Enter", True), ("space", " ", True), ("escape", "Escape", False), ("tab", "Tab", False)):
        yield from cases(MESSAGE, ('if (event.key !== "Enter" && event.key !== " ") return;',
                                  "event.preventDefault();", "openPreview();"), open_message, (
            (f"message-keyboard-{label}", (True, True, False), (True, True, opened), "keyboard guard flipped"),
        ), actions=(key,))


def stalled_click(state, action, mutation):
    available, calls = state
    if action not in available and mutation != "drop optional guard":
        return available, calls
    if mutation == "dedupe clicks" and action in calls:
        return available, calls
    return available, (*calls, action)


def recovery(state, action, mutation):
    send_ready, prefill, reminders = state
    text = {
        "continue": "@A 继续刚才那一步。",
        "retry": "@A 重试这一步，刚才停在哪就从哪继续。",
        "answer": "@A ",
    }
    if action == "later":
        return send_ready, prefill, reminders + (mutation != "omit toast")
    if send_ready or mutation == "ignore send readiness":
        prefill = prefill + text[action] if mutation == "accumulate prefill" else text[action]
    return send_ready, prefill, reminders


def apply_prefill(draft, text, mutation):
    has_text = bool(draft.strip()) if mutation != "keep whitespace" else bool(draft)
    if has_text and mutation != "overwrite draft":
        return f"{draft}\n{text}"
    return text


def recovery_cases():
    for action in ("continue", "retry", "switch", "answer", "later"):
        prop = "on" + action.title()
        yield from cases(STALLED, (f"onClick={{() => {prop}?.(lane)}}",), stalled_click, (
            (f"stalled-{action}-without-callback-is-inert", ((), ()), ((), ()), "drop optional guard"),
            (f"stalled-{action}-forwards-each-click", ((action,), ()), ((action,), (action, action)), "dedupe clicks"),
        ), actions=(action, action))
    for action, text in (
        ("continue", "@A 继续刚才那一步。"),
        ("retry", "@A 重试这一步，刚才停在哪就从哪继续。"),
        ("answer", "@A "),
    ):
        fragment = f'action === "{action}") onPrefill?.('
        yield from cases(PAGE, (fragment,), recovery, (
            (f"room-stalled-{action}-sets-prefill-request", (True, "old request", 0), (True, text, 0), "accumulate prefill"),
        ), actions=(action, action))
        yield from cases(PAGE, ("const onPrefill = workspace.canSendNow ?", "setPrefill({ text });", "} : undefined;", fragment),
                         recovery, ((f"room-stalled-{action}-without-prefill", (False, "existing", 0),
                                     (False, "existing", 0), "ignore send readiness"),), actions=(action,), gap=16000)
        fragments = ("if (!prefill) return;", "previous.text.trim()", "return { text: next, cursor: next.length };",
                     "}, [prefill]);")
        yield from cases(COMPOSER, fragments, apply_prefill, (
            (f"composer-{action}-appends-each-applied-prefill",
             "draft", f"draft\n{text}\n{text}", "overwrite draft"),
        ), actions=(text, text))
        yield from cases(COMPOSER, fragments, apply_prefill, (
            (f"composer-{action}-replaces-whitespace-only-draft", "  ", text, "keep whitespace"),
        ), actions=(text,))
    yield from cases(PAGE, ('if (action === "later") toast(', 'else if (action === "continue")', 'else if (action === "answer")'),
                     recovery, (
        ("room-stalled-later-shows-toast-each-time", (False, "existing", 0), (False, "existing", 2), "omit toast"),
    ), actions=("later", "later"))


def status_card(state, _, mutation):
    kind, reason, binding, can_bind, owner, accepted, members, retry, starters, address = state
    if kind == "locked":
        return "unlock", (accepted and mutation != "hide notice",)
    if kind == "connecting":
        return "connecting", ("status" if mutation != "hide status" else "",)
    if kind in ("enableGroup", "waitForGroup"):
        enable = kind == "enableGroup" or mutation == "enable for guest"
        action = enable and not binding
        return "enable" if enable else "wait", (action, action and can_bind and mutation != "disable bind")
    if kind in ("awaitingApproval", "awaitingAdd"):
        return ("approval" if kind == "awaitingApproval" else "device key"), (address and mutation != "hide address",)
    if kind == "notInGroup":
        owner_view = owner or mutation == "owner view for guest"
        return "owner rejoin" if owner_view else "guest rejoin", (owner_view and not members and mutation != "hide sole-member hint",)
    if kind in ("inviteError", "error"):
        bind_failed = kind == "error" and (reason == "bind" or mutation == "always retry bind")
        return "alert", (bind_failed and mutation != "retry connection instead",
                         kind == "inviteError" and retry and mutation != "hide invite retry")
    return "ready", (starters and mutation != "hide starters",)


def relay_steps(state, _, mutation):
    flags, checking = state
    result = []
    for index, done in enumerate(flags):
        current = not done and (all(flags[:index]) or mutation == "all pending steps current")
        if done:
            result.append("done")
        elif current:
            result.append("checking" if checking else "waiting")
        else:
            result.append("future")
    return tuple(result)


def room_status_cases():
    for kind, flags, expected, mutation, fragments in (
        ("locked", {"accepted": True}, ("unlock", (True,)), "hide notice", ('case "locked":', "{accepted &&", "<XmtpUnlock onUnlock={onUnlock}")),
        ("connecting", {}, ("connecting", ("status",)), "hide status", ('case "connecting":', 'role="status"', "正在连接加密对话")),
        ("enableGroup", {"can_bind": True}, ("enable", (True, True)), "disable bind", ('case "enableGroup":', 'disabled={!canBind} onClick={onBind}')),
        ("waitForGroup", {}, ("wait", (False, False)), "enable for guest", ('case "waitForGroup":', 'view.kind === "enableGroup" &&')),
        ("awaitingApproval", {"address": True}, ("approval", (True,)), "hide address", ('case "awaitingApproval":', "labels[view.kind][0]", "{addressDetails}")),
        ("awaitingAdd", {"address": True}, ("device key", (True,)), "hide address", ('case "awaitingAdd":', "labels[view.kind][1]", "{addressDetails}")),
        ("notInGroup", {"owner": True}, ("owner rejoin", (True,)), "hide sole-member hint", ('case "notInGroup":', "if (isOwner)", "!hasOtherMembers")),
        ("notInGroup", {}, ("guest rejoin", (False,)), "owner view for guest", ('case "notInGroup":', "if (isOwner)", "labels.notInGroup[0]")),
        ("inviteError", {"retry": True}, ("alert", (False, True)), "hide invite retry", ('case "inviteError":', 'view.kind === "inviteError" && onRetryInvite &&')),
        ("error", {"reason": "bind"}, ("alert", (True, False)), "retry connection instead", ('view.reason === "bind"', 'disabled={!canBind} onClick={onBind}>重试开启')),
        ("error", {}, ("alert", (False, False)), "always retry bind", ('view.reason === "bind"', 'onClick={onReconnect}>{view.kind === "error" ? "重试连接"')),
        ("ready", {"starters": True}, ("ready", (True,)), "hide starters", ('case "ready":', "onStarter && starters.length > 0")),
    ):
        inputs = tuple(flags.get(field, False) for field in ("binding", "can_bind", "owner", "accepted", "members", "retry", "starters", "address"))
        yield from cases(STATUS, fragments, status_card, (
            (f"status-{kind}-{mutation.replace(' ', '-')}", (kind, flags.get("reason"), *inputs), expected, mutation),
        ), gap=1500)
    for flags, expected in (
        ((False, False, False), ("waiting", "future", "future")),
        ((True, False, False), ("done", "waiting", "future")),
        ((False, True, False), ("waiting", "done", "future")),
    ):
        for checking in (False, True):
            rendered = tuple("checking" if checking and item == "waiting" else item for item in expected)
            yield from cases(STATUS, ("const current = !step.done && steps.slice(0, index).every((item) => item.done);",
                                      'current && relay.checking ? "：正在检查"'), relay_steps, (
                (f"relay-first-incomplete-{''.join(str(int(flag)) for flag in flags)}-checking-{checking}",
                 (flags, checking), rendered, "all pending steps current"),
            ), gap=950)


def assistant_access(state, _, mutation):
    badge, locking, peek, count = state
    locked = badge is not None and (locking or badge != "ready")
    if mutation == "leak summary":
        locked = False
    unlocked = badge == "ready" and (not locking or mutation == "ignore lock class")
    fetch = (peek and mutation != "require unlock for fetch") or unlocked
    visible = min(count, 2) if mutation != "ignore cap" else count
    return locked, fetch, peek, visible


def strip_cases():
    for name, state, expected, mutation, fragments in (
        ("locked-hides-summary", ("locked", False, False, 1), (True, False, False, 1), "leak summary",
         ("if (encryptedSummariesLocked(document))", "activity: undefined")),
        ("connecting-hides-summary", ("connecting", False, False, 1), (True, False, False, 1), "leak summary",
         ("if (encryptedSummariesLocked(document))", "activity: undefined")),
        ("manual-lock-overrides-ready-badge", ("ready", True, False, 2), (True, False, False, 2), "ignore lock class",
         ('encryptionBadgeState(doc) === "ready" && !doc.body.classList.contains("parlor-room-locking")',)),
        ("peek-fetches-without-unlock", (None, False, True, 1), (False, True, True, 1), "require unlock for fetch",
         ("useRoomWorkstreams(roomId, access.levelOneOpen || access.unlocked, access.levelOneOpen)",)),
        ("legacy-visible-two-of-three", (None, False, False, 3), (False, False, False, 2), "ignore cap",
         ("const visible = activity.rows.slice(0, 2);", "const overflow = activity.rows.length - visible.length;")),
        ("legacy-visible-two-of-four", ("ready", False, False, 4), (False, True, False, 2), "ignore cap",
         ("const visible = activity.rows.slice(0, 2);", "const overflow = activity.rows.length - visible.length;")),
    ):
        yield from cases(STRIP, fragments, assistant_access, ((name, state, expected, mutation),))
    for work_state, label, action in (
        ("working", "干活中", "打开现在概览"),
        ("blocked", "等你拍板", "定位到最后一条消息"),
        ("needs_review", "等你验收", "去看验收"),
    ):
        yield from cases(STREAM_ITEMS, (f'{work_state}: "{label}"', "assistantWorkStateActionLabel", f'{work_state}: "{action}"'),
                         assistant_copy, ((f"assistant-label-{work_state}", work_state, (label, action), "show raw state"),))


def assistant_copy(state, _, mutation):
    labels = {"working": ("干活中", "打开现在概览"), "blocked": ("等你拍板", "定位到最后一条消息"),
              "needs_review": ("等你验收", "去看验收")}
    return labels[state] if mutation != "show raw state" else (state, "")


def decision_key(state, _, mutation):
    request_id, name, redemption, sync = state
    key = (redemption.strip() if redemption else "") or request_id
    if mutation == "no trim":
        return sync in (key, request_id, name)
    sync = sync.strip() if sync else ""
    if not sync:
        return False
    return sync == key or (sync == request_id and mutation != "drop request id") or (sync == name and mutation != "drop display name")


def decision_card(state, action, mutation):
    can_decide, busy, syncing, marked, submitted = state
    if action == "busy":
        return can_decide, True, syncing, marked, submitted
    if (busy and mutation != "ignore busy"
        or syncing and mutation != "show syncing buttons"
        or not can_decide and mutation != "show member buttons"):
        return state
    return can_decide, busy, syncing, action == "approve" if mutation != "retain denied key" else marked, (*submitted, action)


def guard_submissions(state, action, mutation):
    busy, submitted, approved = state
    event, room, key = action.split(":")
    if event == "settle":
        return busy - {room} if mutation != "leak room lock" else busy, submitted, approved
    if event == "approved":
        return busy, submitted, (*approved, key)
    if room in busy and mutation != "allow parallel room decisions":
        return state
    return busy | {room}, (*submitted, key), approved


def decision_cases():
    for label, sync, expected, mutation in (
        ("redemption-trims", " red ", True, "no trim"),
        ("request-id-matches", "req", True, "drop request id"),
        ("display-name-matches", "Applicant", True, "drop display name"),
    ):
        yield from cases(STREAM_ITEMS, ("const syncing = syncingName?.trim();", "syncing === redemptionRequestKey(request)",
                                       "syncing === request.id", "syncing === request.displayName"), decision_key, (
            (f"decision-sync-{label}", ("req", "Applicant", "red", sync), expected, mutation),
        ))
    for action in ("approve", "deny"):
        for name, state, mutation in (
            ("busy", (True, True, False, False, ()), "ignore busy"),
            ("syncing", (True, False, True, False, ()), "show syncing buttons"),
            ("viewer", (False, False, False, False, ()), "show member buttons"),
        ):
            yield from cases(DECISION, ("{!syncing && (canDecide ?", "disabled={busy}", "disabled={busy}"), decision_card, (
                (f"decision-{name}-blocks-{action}", state, state, mutation),
            ), actions=(action,), gap=450)
    for first in ("approve", "deny"):
        second = "deny" if first == "approve" else "approve"
        yield from cases(DECISION, ("{!syncing && (canDecide ?", "disabled={busy}", "disabled={busy}"), decision_card, (
            (f"decision-{first}-disables-subsequent-{second}-when-busy",
             (True, False, False, False, ()), (True, True, False, first == "approve", (first,)), "ignore busy"),
        ), actions=(first, "busy", second))
    yield from cases(DECISION, ("if (allow) rememberApprovedDecisionKey(request);",
                                "else clearApprovedDecisionKey(request);", "onDecide(request, allow);"), decision_card, (
        ("decision-denial-clears-matching-marker", (True, False, False, True, ()), (True, False, False, False, ("deny",)), "retain denied key"),
    ), actions=("deny",))
    initial = (frozenset(), (), ())
    for request in ("first", "second"):
        yield from cases(REQUESTS, ("if (busyRooms.current.has(decisionRoomId)) return;", "busyRooms.current.add(decisionRoomId);",
                                    "await decide.mutateAsync"), guard_submissions, (
            (f"decision-room-ref-blocks-{request}-while-pending", initial,
             (frozenset({"room"}), ("first",), ()), "allow parallel room decisions"),
        ), actions=("submit:room:first", f"submit:room:{request}"))
    for outcome in ("approved", "failed"):
        actions = ("submit:room:first", "approved:room:first") if outcome == "approved" else ("submit:room:first",)
        approved = ("first",) if outcome == "approved" else ()
        yield from cases(REQUESTS, ("} finally {", "busyRooms.current.delete(decisionRoomId);"), guard_submissions, (
            (f"decision-{outcome}-releases-room-ref", initial, (frozenset({"room"}), ("first", "second"), approved), "leak room lock"),
        ), actions=(*actions, "settle:room:first", "submit:room:second"))


TRANSITIONS = (
    *composer_cases(), *preview_cases(), *message_cases(), *recovery_cases(),
    *room_status_cases(), *strip_cases(), *decision_cases(),
)
SOURCE_CASES = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_CASES[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
