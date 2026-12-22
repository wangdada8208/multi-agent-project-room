import { useEffect, useId, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from "react";
import { FileCode2, FileText, Image as ImageIcon, LoaderCircle, Lock, Paperclip, RefreshCw, Slash, UserRound, Users, X } from "lucide-react";
import { PaperIcon } from "../ui/PaperIcon";
import "../ui/glisseCompat";
import type { SenderType } from "../../types/chat";
import { openEncryptedDraft } from "../../lib/encryptedDrafts";
import { subscribeSessionInvalidation } from "../../lib/xmtpUnlockSession";
import { filterMentionCandidates, parseMentionQuery, type MentionCandidate } from "../../lib/domain/mentions";
import {
  extractComposerCommand,
  isStandaloneComposerCommand,
  parseComposerActionQuery,
  removeComposerCommandLine,
  serializeComposerSubmission,
  type ComposerCommandMatch,
  type ComposerIntent,
  type RecipientRef,
} from "../../lib/domain/composerCommands";
import {
  COMPOSER_CAPSULE_LABELS,
  computeComposerCapsuleState,
  describeComposerAttachment,
  describeComposerDraft,
  describeRecipientPill,
  formatComposerHint,
  planSlashQuickTrigger,
  summarizePendingAttachments,
} from "../../lib/domain/composerCapsules";
import { filterComposerMenuActions, type ComposerMenuAction } from "./composerMenuActions";
import { MentionPicker, groupMentionCandidates, mentionOptionId, recipientRefFromMentionCandidate, type MentionWorkStateMap } from "./MentionPicker";
import { ComposerCommandMenu, composerCommandOptionId } from "./ComposerCommandMenu";
import { composerMenuKey, moveComposerOption } from "./composerMenuKeys";
import { ComposerAttachmentDock, type PreparedEncryptedAttachment } from "./ComposerAttachmentDock";
import { EncryptedAttachmentPreview } from "./EncryptedAttachmentPreview";
import { addItemToActiveRoomChecklist, useRoomChecklist } from "../../hooks/room/useRoomChecklist";
import { discardWaitingDraftForRoom, peekWaitingDraftForRoom } from "../../hooks/room/waitingDraftRoomSlots";
import type { AttachmentChecklistDraft } from "../../lib/domain/attachmentReview";
import type { CodeChangeRequestContext } from "./CodeChangeReview";
import { serializeEncryptedAttachmentMessage, XmtpAttachmentMessageError } from "../../lib/xmtp/attachmentMessages";
import { buildMidTaskSteeringDraft } from "../../lib/domain/agentSteeringAutonomyTrust";
import { ROOM_COMPOSER_WRITE_EVENT } from "./roomComposerWrite";
import { focusRoomChecklistItem, openRoomChecklist } from "./roomChecklistFocus";
import "./Composer.css";

export interface ReplyTargetInfo {
  id: string;
  senderInboxId?: string;
  senderName: string;
  excerpt: string;
}

export interface ComposerShortcuts {
  open: (menu: "slash" | "mention") => boolean;
}

interface ChatInputProps {
  ref?: Ref<ComposerShortcuts>;
  disabled: boolean;
  onlineAgents: string[];
  pausedAgents?: readonly string[];
  onSend: (content: string, senderType: SenderType) => boolean | Promise<boolean>;
  roomId?: string;
  identityAddress?: string | null;
  draftKeyMaterial?: string | null;
  replyTarget?: ReplyTargetInfo | null;
  onCancelReply?: () => void;
  candidates?: readonly MentionCandidate[];
  seatWorkStates?: MentionWorkStateMap;
  prefill?: { text: string };
  encrypted?: boolean;
  onRequestFocus?: () => void;
}

interface InputState {
  text: string;
  cursor: number;
}

const EMPTY_INPUT: InputState = { text: "", cursor: 0 };

type ComposerRecoveryKind = "none" | "send-failed" | "offline" | "online-returned";

type ComposerRecovery = { kind: ComposerRecoveryKind };

const COMPOSER_RECOVERY_COPY = {
  "send-failed": {
    tone: "warn",
    title: "这条消息没有发出去",
    body: "内容已保留在输入框里，可以重新发送。",
  },
  offline: {
    tone: "warn",
    title: "网络已断开",
    body: "你写的内容会保留在这里。恢复连接后，可以一键重新发送。",
  },
  "online-returned": {
    tone: "ok",
    title: "网络已恢复",
    body: "草稿还在输入框里，现在可以重新发送。",
  },
} satisfies Record<Exclude<ComposerRecoveryKind, "none">, { tone: "warn" | "ok"; title: string; body: string }>;

/**
 * Enter 发送、Shift+Enter 换行；IME 输入法合成期间（isComposing）绝不发送。
 */
export function isSubmitKeyDown(e: {
  key: string;
  shiftKey?: boolean;
  nativeEvent?: { isComposing?: boolean };
}): boolean {
  return e.key === "Enter" && !e.shiftKey && !e.nativeEvent?.isComposing;
}

/**
 * 一次发送尝试：sent=成功（可清空草稿），failed=失败（保留文字可重试），skipped=空内容。
 */
export async function attemptSend(input: {
  text: string;
  onSend: (content: string) => boolean | Promise<boolean>;
}): Promise<"sent" | "failed" | "skipped"> {
  const pending = input.text.trim();
  if (!pending) return "skipped";
  try {
    const ok = await Promise.resolve(input.onSend(pending));
    return ok ? "sent" : "failed";
  } catch {
    return "failed";
  }
}

function removeTextRange(text: string, start: number, end: number): string {
  return text.slice(0, start) + text.slice(end);
}

export function Composer({
  ref,
  disabled,
  onlineAgents,
  pausedAgents = [],
  onSend,
  roomId,
  identityAddress,
  draftKeyMaterial,
  replyTarget,
  onCancelReply,
  candidates,
  seatWorkStates,
  prefill,
  encrypted,
  onRequestFocus,
}: ChatInputProps) {
  const [inputState, setInputState] = useState<InputState>(EMPTY_INPUT);
  const { text, cursor } = inputState;
  const [intent, setIntent] = useState<ComposerIntent>("chat");
  const [recipients, setRecipients] = useState<RecipientRef[]>([]);
  const [sending, setSending] = useState(false);
  const [recovery, setRecovery] = useState<ComposerRecovery>(() => navigator.onLine ? { kind: "none" } : { kind: "offline" });
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const composerRef = useRef<HTMLDivElement>(null);
  const attachmentTriggerRef = useRef<HTMLButtonElement | null>(null);
  const draftRef = useRef<ReturnType<typeof openEncryptedDraft>>(null);
  const draftTextRef = useRef("");
  const [draftConflict, setDraftConflict] = useState(false);
  const [draftSaveFailed, setDraftSaveFailed] = useState(false);
  const [online, setOnline] = useState(() => navigator.onLine);
  const sendInFlight = useRef(false);
  const pickerId = useId();
  const commandMenuId = useId();
  const [dismissed, setDismissed] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [commandDismissed, setCommandDismissed] = useState(false);
  const [commandActiveIndex, setCommandActiveIndex] = useState(0);
  const [pendingAttachment, setPendingAttachment] = useState<PreparedEncryptedAttachment | null>(null);
  const pendingAttachmentRef = useRef<PreparedEncryptedAttachment | null>(null);
  const offlineSinceRef = useRef<number | null>(navigator.onLine ? null : Date.now());
  const [attachmentPreviewOpen, setAttachmentPreviewOpen] = useState(false);
  const [attachmentSendError, setAttachmentSendError] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const [menuDismissedAt, setMenuDismissedAt] = useState<{ text: string; cursor: number } | null>(null);
  const roomKey = roomId ?? "";
  const activeRoomKey = useRef(roomKey);
  const finishSend = (key: string) => {
    if (activeRoomKey.current !== key) return;
    sendInFlight.current = false;
    setSending(false);
  };
  const [previousRoomKey, setPreviousRoomKey] = useState(roomKey);
  const checklist = useRoomChecklist({ roomId: roomKey, identityAddress, keyMaterial: draftKeyMaterial });
  const checklistReady = checklist.state === "ready";

  if (previousRoomKey !== roomKey) {
    activeRoomKey.current = roomKey;
    sendInFlight.current = false;
    setSending(false);
    setPreviousRoomKey(roomKey);
    setInputState(EMPTY_INPUT);
    setRecipients([]);
    setIntent("chat");
    setDismissed(false);
    setActiveIndex(0);
    setCommandDismissed(false);
    setCommandActiveIndex(0);
    setPendingAttachment(null);
    setAttachmentPreviewOpen(false);
    setAttachmentSendError(null);
    setComposing(false);
    setMenuDismissedAt(null);
    setRecovery(navigator.onLine ? { kind: "none" } : { kind: "offline" });
  }

  const pickerItems = candidates ?? [
    ...(onlineAgents.length > 1 ? [{ id: "all", name: "全体", actor: "shortcut", disabled: false } satisfies MentionCandidate] : []),
    ...onlineAgents.map((name): MentionCandidate => ({ id: name, name, actor: "local", disabled: false })),
    ...pausedAgents.map((name): MentionCandidate => ({ id: name, name, actor: "local", disabled: true })),
  ];
  const mentionSuppressed = dismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);
  const mention = mentionSuppressed ? null : parseMentionQuery(text, cursor);
  const matches = mention ? filterMentionCandidates(pickerItems, mention.query) : [];
  const mentionGroups = groupMentionCandidates(matches);
  const selectable = mentionGroups.flatMap((group) => group.items.filter((item) => !item.disabled));
  const active = selectable[activeIndex % (selectable.length || 1)];
  const hasPicker = Boolean(mention && !disabled);

  const commandSuppressed = commandDismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);
  const actionQuery = commandSuppressed ? null : parseComposerActionQuery(text, cursor);
  const commandMatches = actionQuery ? filterComposerMenuActions(actionQuery.query, intent) : [];
  const activeCommand = commandMatches[commandActiveIndex % (commandMatches.length || 1)];
  const hasCommandMenu = Boolean(actionQuery && commandMatches.length > 0 && !disabled);

  useEffect(() => {
    const onWrite = (event: Event) => {
      const detail = (event as CustomEvent<{ roomId?: string; text?: string }>).detail;
      if (detail?.roomId !== roomKey || typeof detail.text !== "string" || !detail.text.trim()) return;
      onRequestFocus?.();
      const base = inputRef.current?.value ?? draftTextRef.current;
      const next = base.trim() ? `${base}\n${detail.text}` : detail.text;
      updateText(next, next.length);
      setDismissed(true);
      setCommandDismissed(true);
      focusAt(next.length);
    };
    window.addEventListener(ROOM_COMPOSER_WRITE_EVENT, onWrite);
    return () => window.removeEventListener(ROOM_COMPOSER_WRITE_EVENT, onWrite);
  }, [roomKey, onRequestFocus]);

  useEffect(() => {
    if (!prefill) return;
    setInputState((previous) => {
      const m = /^@([^\s]+)(?:\s+([\s\S]*))?$/u.exec(prefill.text.trim());
      const next = m ? buildMidTaskSteeringDraft({ assistantName: m[1], existingDraft: previous.text, hint: m[2] || undefined }) : previous.text.trim() ? `${previous.text}\n${prefill.text}` : prefill.text;
      return { text: next, cursor: next.length };
    });
    setDismissed(true);
    setCommandDismissed(true);
    inputRef.current?.focus();
  }, [prefill]);

  useLayoutEffect(() => {
    if (!roomId || !identityAddress || !draftKeyMaterial) return;
    try {
      const draft = openEncryptedDraft({ roomId, identityAddress }, draftKeyMaterial);
      if (!draft) return;
      draftRef.current = draft;
      const waiting = peekWaitingDraftForRoom(roomId);
      const restored = [...new Set([draft.text, waiting].filter(Boolean))].join("\n\n");
      draftTextRef.current = restored;
      setDraftConflict(draft.conflicted);
      setDraftSaveFailed(false);
      setInputState({ text: restored, cursor: restored.length });
      if (waiting) {
        draft.save(restored);
        discardWaitingDraftForRoom(roomId);
      }
    } catch {
      setDraftSaveFailed(true);
    }
    function flush() {
      try {
        draftRef.current?.save(draftTextRef.current);
      } catch {
        setDraftSaveFailed(true);
      }
    }
    function close() {
      flush();
      draftRef.current?.close();
      draftRef.current = null;
    }
    const unsubscribe = subscribeSessionInvalidation(close);
    window.addEventListener("pagehide", flush);
    window.addEventListener("beforeunload", flush);
    return () => {
      close();
      unsubscribe();
      window.removeEventListener("pagehide", flush);
      window.removeEventListener("beforeunload", flush);
    };
  }, [roomId, identityAddress, draftKeyMaterial]);

  function saveDraft(next: string) {
    draftTextRef.current = next;
    try {
      draftRef.current?.save(next);
      if (draftRef.current) setDraftSaveFailed(false);
      return true;
    } catch {
      setDraftSaveFailed(true);
      return false;
    }
  }

  useLayoutEffect(() => {
    // The draft opened above owns its restored text until React commits it.
    if (inputState !== EMPTY_INPUT) saveDraft(text);
  }, [text]);

  useEffect(() => {
    pendingAttachmentRef.current = pendingAttachment;
  }, [pendingAttachment]);

  useEffect(() => {
    const update = () => {
      const nextOnline = navigator.onLine;
      setOnline(nextOnline);
      if (!nextOnline) {
        offlineSinceRef.current ??= Date.now();
        setRecovery({ kind: "offline" });
        return;
      }
      const wasOffline = offlineSinceRef.current !== null;
      offlineSinceRef.current = null;
      if (wasOffline && (draftTextRef.current.trim() || pendingAttachmentRef.current)) {
        setRecovery({ kind: "online-returned" });
        return;
      }
      setRecovery((current) => current.kind === "offline" ? { kind: "none" } : current);
    };
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  // 多行输入框随内容自适应高度（封顶后内部滚动）。
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    const nextHeight = Math.min(el.scrollHeight, 160);
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > 160 ? "auto" : "hidden";
  }, [text]);

  const updateText = (next: string, selection: number) => {
    saveDraft(next);
    setAttachmentSendError(null);
    setInputState((previous) => (
      previous.text === next && previous.cursor === selection ? previous : { text: next, cursor: selection }
    ));
    setActiveIndex(0);
    setDismissed(false);
    setCommandActiveIndex(0);
    setCommandDismissed(false);
    setMenuDismissedAt(null);
  };

  const syncInputElement = (element: HTMLTextAreaElement) => {
    window.dispatchEvent(new CustomEvent("parlor:composer-typing"));
    updateText(element.value, element.selectionStart ?? element.value.length);
  };

  const scheduleInputSync = () => {
    const element = inputRef.current;
    if (!element) return;
    window.setTimeout(() => {
      if (inputRef.current === element) syncInputElement(element);
    }, 0);
  };

  const focusAt = (position: number) => {
    inputRef.current?.focus();
    requestAnimationFrame(() => inputRef.current?.setSelectionRange(position, position));
  };

  const addRecipient = (recipient: RecipientRef) => {
    setRecipients((previous) => (
      previous.some((item) => item.key === recipient.key) ? previous : [...previous, recipient]
    ));
  };

  const choose = (item: MentionCandidate) => {
    if (!mention || item.disabled) return;
    addRecipient(recipientRefFromMentionCandidate(item));
    const next = removeTextRange(text, mention.start, mention.end);
    updateText(next, mention.start);
    setDismissed(true);
    focusAt(mention.start);
  };

  const openMentions = () => {
    const selection = inputRef.current?.selectionStart ?? text.length;
    if (parseMentionQuery(text, selection)) {
      setInputState((previous) => ({ ...previous, cursor: selection }));
      setDismissed(false);
      setActiveIndex(0);
      setMenuDismissedAt(null);
      focusAt(selection);
      return;
    }
    const token = selection && !/\s/u.test(text[selection - 1]) ? " @" : "@";
    updateText(text.slice(0, selection) + token + text.slice(selection), selection + token.length);
    focusAt(selection + token.length);
  };

  const insertMention = (name: string) => {
    addRecipient({ key: `quick:${name}`, label: name, kind: "assistant" });
    inputRef.current?.focus();
  };

  const removeRecipient = (key: string) => {
    setRecipients((previous) => previous.filter((recipient) => recipient.key !== key));
    inputRef.current?.focus();
  };

  const attachmentReady = (attachment: PreparedEncryptedAttachment) => {
    setPendingAttachment(attachment);
    setAttachmentSendError(null);
    setAttachmentPreviewOpen(false);
    inputRef.current?.focus();
  };

  const removePendingAttachment = () => {
    setPendingAttachment(null);
    setAttachmentPreviewOpen(false);
    inputRef.current?.focus();
  };

  const addAttachmentToChecklist = (draft: AttachmentChecklistDraft) => {
    const result = roomKey && checklistReady ? addItemToActiveRoomChecklist(roomKey, { title: draft.title, assigneeLabel: draft.assigneeLabel }, { dedupeKey: pendingAttachment?.id ?? draft.title }) : null;
    if (!result) return false;
    return {
      state: result.kind,
      openChecklist: () => focusRoomChecklistItem(roomKey, result.item.id),
    };
  };

  const writeChangeRejection = (context: CodeChangeRequestContext) => {
    const base = inputRef.current?.value ?? text;
    const next = base.trim() ? `${base}\n${context.draftMessage}` : context.draftMessage;
    updateText(next, next.length);
    setDismissed(true);
    setCommandDismissed(true);
    focusAt(next.length);
    return true;
  };

  const cleanupCommandInput = (input: {
    original: string;
    start: number;
    end: number;
    match?: ComposerCommandMatch;
  }) => {
    setInputState((previous) => {
      if (previous.text !== input.original) return previous;
      const remaining = input.match
        ? removeComposerCommandLine(input.original, input.match)
        : removeTextRange(input.original, input.start, input.end);
      return { text: remaining, cursor: Math.min(input.start, remaining.length) };
    });
    setCommandDismissed(true);
    focusAt(input.start);
  };

  const runLocalCommand = (input: {
    commandText: string;
    clearDraft: boolean;
    cleanup: () => void;
  }) => {
    if (disabled || sendInFlight.current) return;
    sendInFlight.current = true;
    setSending(true);
    setRecovery({ kind: "none" });
    const commandRoomKey = roomKey;
    void attemptSend({ text: input.commandText, onSend: (content) => onSend(content, "human") })
      .then((result) => {
        if (activeRoomKey.current !== commandRoomKey) return;
        if (result === "sent") {
          input.cleanup();
          if (input.clearDraft) saveDraft("");
        } else if (result === "failed") {
          setRecovery({ kind: "send-failed" });
        }
      })
      .finally(() => finishSend(commandRoomKey));
  };

  const chooseCommand = (action: ComposerMenuAction) => {
    if (!actionQuery) return;
    const queryStart = actionQuery.start;
    const queryEnd = actionQuery.end;

    if (action.id === "open-checklist") {
      cleanupCommandInput({ original: text, start: queryStart, end: queryEnd });
      if (roomKey) openRoomChecklist(roomKey);
      return;
    }
    if (action.id === "attachment") {
      cleanupCommandInput({ original: text, start: queryStart, end: queryEnd });
      attachmentTriggerRef.current?.click();
      return;
    }

    const replacement = action.insertText;
    const replaced = text.slice(0, queryStart) + replacement + text.slice(queryEnd);
    const caret = queryStart + replacement.length;
    updateText(replaced, caret);
    setCommandDismissed(true);
    focusAt(caret);
    if (action.id === "checklist" || action.id === "search") return;

    const end = queryStart + replacement.length;
    const cleanup = () => cleanupCommandInput({ original: replaced, start: queryStart, end });
    if (action.id === "handoff") {
      setIntent((current) => current === "handoff" ? "chat" : "handoff");
      cleanup();
      return;
    }
    const standalone = !replaced.slice(0, queryStart).trim() && !replaced.slice(end).trim();
    runLocalCommand({ commandText: replacement, clearDraft: standalone, cleanup });
  };

  const submit = () => {
    const visibleText = inputRef.current?.value ?? text;
    const attachment = pendingAttachment;
    if ((!visibleText.trim() && !attachment) || disabled || sendInFlight.current) return;
    if (!navigator.onLine) {
      setRecovery({ kind: "offline" });
      return;
    }

    const commandMatch = extractComposerCommand(visibleText);
    if (commandMatch) {
      const commandText = visibleText.slice(commandMatch.start, commandMatch.end);
      const cleanup = () => cleanupCommandInput({
        original: visibleText,
        start: commandMatch.start,
        end: commandMatch.end,
        match: commandMatch,
      });
      if (commandMatch.command.type === "intent.handoff") {
        setIntent((current) => current === "handoff" ? "chat" : "handoff");
        cleanup();
        return;
      }
      runLocalCommand({
        commandText,
        clearDraft: isStandaloneComposerCommand(visibleText, commandMatch),
        cleanup,
      });
      return;
    }

    const serialized = serializeComposerSubmission({ text: visibleText.trim(), intent, recipients });
    let outbound = serialized;
    if (attachment) {
      if (!encrypted) {
        setAttachmentSendError("这间房间还没有完成私密连接，附件暂时不能发送。请稍后再试。");
        return;
      }
      try {
        outbound = serializeEncryptedAttachmentMessage({ text: serialized, attachment });
      } catch (error) {
        setAttachmentSendError(error instanceof XmtpAttachmentMessageError ? error.message : "附件暂时不能发送。请再试一次。");
        return;
      }
    }
    const sendingDraft = draftRef.current;
    const sendRoomKey = roomKey;
    sendInFlight.current = true;
    setSending(true);
    setRecovery({ kind: "none" });
    void attemptSend({ text: outbound, onSend: (content) => onSend(content, "human") })
      .then((result) => {
        if (activeRoomKey.current !== sendRoomKey) return;
        if (result === "sent" && sendingDraft === draftRef.current) {
          if (draftTextRef.current === visibleText) {
            saveDraft("");
            setInputState(EMPTY_INPUT);
          }
          setRecipients([]);
          setPendingAttachment(null);
          setAttachmentPreviewOpen(false);
          setAttachmentSendError(null);
        } else if (result === "failed") {
          setRecovery({ kind: "send-failed" });
        }
      })
      .finally(() => finishSend(sendRoomKey));
  };

  const openActions = () => {
    const selection = inputRef.current?.selectionStart ?? text.length;
    const plan = planSlashQuickTrigger(text, selection);
    if (plan.kind === "focus-existing") {
      setInputState((previous) => ({ ...previous, cursor: plan.nextCursor }));
      setCommandDismissed(false);
      setCommandActiveIndex(0);
      setMenuDismissedAt(null);
      focusAt(plan.nextCursor);
      return;
    }
    updateText(plan.nextText, plan.nextCursor);
    focusAt(plan.nextCursor);
  };

  const closeRecovery = () => {
    if (saveDraft(inputRef.current?.value ?? text)) setRecovery({ kind: "none" });
  };

  useImperativeHandle(ref, () => ({
    open(menu) {
      const input = inputRef.current;
      if (!input || input.disabled || composing) return false;
      if (menu === "mention") openMentions();
      else if (!input.value) {
        updateText("/", 1);
        focusAt(1);
      } else {
        input.focus({ preventScroll: true });
      }
      return true;
    },
  }));

  const draftSummary = describeComposerDraft({ text, hasAttachment: Boolean(pendingAttachment) });
  const canSend = Boolean(text.trim() || pendingAttachment);
  const sendState = sending ? "sending" : canSend ? "ready" : "empty";
  const capsuleState = computeComposerCapsuleState({
    disabled,
    hasMentionMenu: hasPicker,
    hasCommandMenu,
    intent,
  });
  const hintCopy = formatComposerHint(intent);
  const pendingAttachmentView = pendingAttachment
    ? describeComposerAttachment({
        fileName: pendingAttachment.fileName,
        byteSize: pendingAttachment.byteSize,
        mimeType: pendingAttachment.mimeType,
      })
    : null;
  const attachmentSummary = pendingAttachment
    ? summarizePendingAttachments([{ byteSize: pendingAttachment.byteSize }])
    : null;
  const controls = [
    hasCommandMenu ? commandMenuId : "",
    hasPicker ? pickerId : "",
  ].filter(Boolean).join(" ") || undefined;
  const activeDescendant = hasCommandMenu && activeCommand
    ? composerCommandOptionId(commandMenuId, activeCommand.id)
    : hasPicker && active
      ? mentionOptionId(pickerId, active.id)
      : undefined;
  const exactCommand = extractComposerCommand(text);
  const exactStandaloneCommand = exactCommand && isStandaloneComposerCommand(text, exactCommand);
  const recoveryCopy = recovery.kind === "none" ? null : COMPOSER_RECOVERY_COPY[recovery.kind];

  const AttachmentIcon = pendingAttachmentView?.kind === "image"
    ? ImageIcon
    : pendingAttachmentView?.kind === "code"
      ? FileCode2
      : pendingAttachmentView?.kind === "document"
        ? FileText
        : Paperclip;

  return (
    <div className="wb-composer-wrap">
      {pendingAttachment && pendingAttachmentView && attachmentSummary && (
        <section className="composer-attachment-strip" aria-label={COMPOSER_CAPSULE_LABELS.attachmentTitle}>
          <div className="composer-attachment-strip__head">
            <span className="composer-attachment-strip__lock">
              <Lock size={12} strokeWidth={2.2} aria-hidden="true" />
              <span>{pendingAttachmentView.privacyNote}</span>
            </span>
            <span className="composer-attachment-strip__count">{attachmentSummary.label}</span>
          </div>
          <div className="composer-attachment-strip__list">
            <span className="composer-pill composer-attachment-pill" data-kind={pendingAttachmentView.kind}>
              <button
                type="button"
                className="composer-attachment-pill__open"
                onClick={() => setAttachmentPreviewOpen(true)}
                aria-label={pendingAttachmentView.openAriaLabel}
              >
                <span className={`composer-attachment-pill__icon composer-attachment-pill__icon--${pendingAttachmentView.kind}`} aria-hidden="true">
                  <AttachmentIcon size={15} strokeWidth={1.9} />
                </span>
                <span className="composer-attachment-pill__copy">
                  <strong>{pendingAttachmentView.displayName}</strong>
                  <small>{pendingAttachmentView.kindLabel} · {pendingAttachmentView.sizeLabel} · {pendingAttachmentView.statusLabel}</small>
                </span>
              </button>
              <button
                type="button"
                className="composer-attachment-pill__remove"
                onClick={removePendingAttachment}
                aria-label={pendingAttachmentView.removeAriaLabel}
              >
                <X size={13} strokeWidth={2} aria-hidden="true" />
              </button>
            </span>
          </div>
        </section>
      )}
      {(recipients.length > 0 || replyTarget) && (
        <div className="composer-pills" aria-label="这条消息的上下文">
          {recipients.map((recipient) => {
            const pill = describeRecipientPill(recipient);
            const RecipientIcon = pill.isAllShortcut ? Users : UserRound;
            return (
              <span
                className={`composer-pill composer-pill--recipient composer-pill--${pill.isAllShortcut ? "all" : pill.kind}`}
                key={pill.key}
              >
                <span className="composer-pill__icon" aria-hidden="true">
                  <RecipientIcon size={12} strokeWidth={2} />
                </span>
                <span className="composer-pill__label">{pill.displayText}</span>
                {!pill.isAllShortcut && <span className="composer-pill__kind" aria-hidden="true">{pill.kindLabel}</span>}
                <button
                  type="button"
                  className="composer-pill__remove"
                  onClick={() => removeRecipient(recipient.key)}
                  aria-label={pill.removeAriaLabel}
                  disabled={disabled}
                >
                  <X size={13} strokeWidth={2} aria-hidden="true" />
                </button>
              </span>
            );
          })}
          {replyTarget && (
            <div className="chat-input__reply-banner composer-pill composer-pill--reply">
              <span className="chat-input__reply-text composer-pill__label">
                回复 {replyTarget.senderName}：{replyTarget.excerpt}
              </span>
              <button
                type="button"
                className="icon-btn composer-pill__remove"
                onClick={onCancelReply}
                title="取消回复"
                aria-label="取消回复"
              >
                <X size={13} strokeWidth={2} aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
      )}
      {attachmentSendError && (
        <div className="chat-input__send-error" role="alert">
          <span className="chat-input__send-error-text">{attachmentSendError}</span>
        </div>
      )}
      {recoveryCopy && (
        <div
          className={`composer-recovery composer-recovery--${recoveryCopy.tone}`}
          role={recovery.kind === "send-failed" ? "alert" : "status"}
        >
          <div className="composer-recovery__copy">
            <strong>{recoveryCopy.title}</strong>
            <span>{recoveryCopy.body}</span>
          </div>
          <div className="composer-recovery__actions">
            <button
              type="button"
              className="composer-recovery__action composer-recovery__action--primary"
              onClick={submit}
              disabled={disabled || sending || !online || !canSend}
            >
              <RefreshCw size={13} strokeWidth={2} aria-hidden />
              <span>重新发送</span>
            </button>
            <button
              type="button"
              className="composer-recovery__action"
              onClick={closeRecovery}
              disabled={sending}
            >
              保存草稿并关闭
            </button>
          </div>
        </div>
      )}
      {!candidates && (onlineAgents.length > 0 || pausedAgents.length > 0) && (
        <div className="chat-input__mentions">
          {onlineAgents.length >= 2 && (
            <button
              type="button"
              className="mention-btn mention-btn--all"
              onClick={() => insertMention("全体")}
              disabled={disabled}
            >
              <PaperIcon name="at" size={12} />
              <span>全体</span>
            </button>
          )}
          {onlineAgents.map((agent) => (
            <button
              key={agent}
              type="button"
              className="mention-btn"
              onClick={() => insertMention(agent)}
              disabled={disabled}
            >
              <PaperIcon name="at" size={12} />
              <span>{agent}</span>
            </button>
          ))}
          {pausedAgents.map((agent) => (
            <button key={agent} type="button" className="mention-btn" title="已暂停" disabled>
              <PaperIcon name="at" size={12} />
              <span>{agent}</span>
            </button>
          ))}
        </div>
      )}

      <div
        ref={composerRef}
        className={`wb-composer${intent === "handoff" ? " wb-composer--handoff" : ""}`}
        data-composer-menu-open={hasCommandMenu || hasPicker ? "true" : undefined}
      >
        {hasCommandMenu && (
          <ComposerCommandMenu id={commandMenuId} items={commandMatches} activeId={activeCommand?.id} onChoose={chooseCommand} anchorRef={composerRef} />
        )}
        {hasPicker && <MentionPicker id={pickerId} groups={mentionGroups} activeId={active?.id} onChoose={choose} seatWorkStates={seatWorkStates} anchorRef={composerRef} />}
        <textarea
          ref={inputRef}
          className="wb-composer__input"
          aria-label="输入消息"
          aria-autocomplete="list"
          aria-controls={controls}
          aria-haspopup="listbox"
          aria-activedescendant={activeDescendant}
          aria-keyshortcuts="Alt+M"
          rows={1}
          value={text}
          onInput={(event) => syncInputElement(event.currentTarget)}
          onChange={(event) => syncInputElement(event.currentTarget)}
          onPaste={scheduleInputSync}
          onCompositionStart={() => setComposing(true)}
          onCompositionEnd={(event) => {
            setComposing(false);
            syncInputElement(event.currentTarget);
            scheduleInputSync();
          }}
          onSelect={(event) => {
            const selection = event.currentTarget.selectionStart;
            setInputState((previous) => previous.cursor === selection ? previous : { ...previous, cursor: selection });
          }}
          onBlur={() => {
            setComposing(false);
            setDismissed(true);
            setCommandDismissed(true);
          }}
          onKeyDown={(e) => {
            if (e.defaultPrevented || composing || e.nativeEvent.isComposing || e.keyCode === 229) return;
            if (e.code === "KeyM" && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
              e.preventDefault();
              setIntent((current) => current === "chat" ? "handoff" : "chat");
              return;
            }
            if (hasCommandMenu || hasPicker) {
              const action = composerMenuKey(e);
              if (!action && e.key === "Enter") return;
              if (action === "dismiss") {
                e.preventDefault();
                if (hasPicker && e.key === "Escape") setDismissed(true);
                setMenuDismissedAt({ text: e.currentTarget.value, cursor: e.currentTarget.selectionStart });
                return;
              }
              if (action === "next" || action === "previous") {
                if (hasCommandMenu) {
                  e.preventDefault();
                  const direction = action === "next" ? 1 : -1;
                  setCommandActiveIndex((commandActiveIndex + direction + commandMatches.length) % commandMatches.length);
                  return;
                }
                if (selectable.length > 0) {
                  e.preventDefault();
                  setActiveIndex((index) => moveComposerOption(index, selectable.length, action));
                  return;
                }
              }
              if (action === "confirm" && hasCommandMenu && exactStandaloneCommand) {
                e.preventDefault();
                setCommandDismissed(true);
                submit();
                return;
              }
              if ((action === "confirm" || action === "complete") && (activeCommand || active)) {
                e.preventDefault();
                if (activeCommand) chooseCommand(activeCommand);
                else if (active) choose(active);
                return;
              }
            }
            if (
              e.key === "Backspace"
              && recipients.length > 0
              && e.currentTarget.selectionStart === 0
              && e.currentTarget.selectionEnd === 0
            ) {
              e.preventDefault();
              setRecipients((previous) => previous.slice(0, -1));
              return;
            }
            if (isSubmitKeyDown(e)) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder={disabled
            ? "等待加密连接就绪…"
            : intent === "handoff"
              ? "说清要助手做成什么样…"
              : "发消息，输入 @ 呼叫助手…"}
          disabled={disabled}
        />
        <div className="wb-composer__bar">
          <ComposerAttachmentDock key={roomKey || "roomless"} disabled={disabled || !encrypted} onReady={attachmentReady} triggerRef={attachmentTriggerRef} />
          <button
            type="button"
            className={`wb-mention-trigger wb-composer-capsule${capsuleState.mentionActive ? " wb-composer-capsule--active" : ""}`}
            aria-label={COMPOSER_CAPSULE_LABELS.mentionAria}
            aria-expanded={capsuleState.mentionActive}
            aria-controls={hasPicker ? pickerId : undefined}
            data-active={capsuleState.mentionActive ? "true" : undefined}
            onClick={openMentions}
            disabled={disabled}
          >
            <PaperIcon name="at" size={14} />
            <span className="wb-composer-capsule__label">{COMPOSER_CAPSULE_LABELS.mention}</span>
          </button>
          <button
            type="button"
            className={`wb-action-trigger wb-composer-capsule${capsuleState.actionsActive ? " wb-composer-capsule--active" : ""}`}
            aria-label={COMPOSER_CAPSULE_LABELS.actionsAria}
            aria-expanded={capsuleState.actionsActive}
            aria-controls={hasCommandMenu ? commandMenuId : undefined}
            data-active={capsuleState.actionsActive ? "true" : undefined}
            onClick={openActions}
            disabled={disabled}
          >
            <Slash size={13} strokeWidth={2.2} aria-hidden="true" />
            <span className="wb-composer-capsule__label">{COMPOSER_CAPSULE_LABELS.actions}</span>
          </button>
          <div className="wb-composer__bar-break" aria-hidden="true" />
          <div className="composer-intent" role="radiogroup" aria-label="选择发送方式" title="Alt+M 切换聊天与交办"
            onKeyDown={(event) => {
              if (event.key !== "ArrowLeft" && event.key !== "ArrowRight" && event.key !== "Home" && event.key !== "End") return;
              event.preventDefault();
              const next: ComposerIntent = event.key === "Home" || event.key === "ArrowLeft" ? "chat" : "handoff";
              setIntent(next);
              event.currentTarget.querySelector<HTMLButtonElement>(`[data-intent="${next}"]`)?.focus();
            }}>
            <button type="button" role="radio" data-intent="chat" aria-checked={intent === "chat"} aria-pressed={intent === "chat"} onClick={() => setIntent("chat")} disabled={disabled}>{COMPOSER_CAPSULE_LABELS.chat}</button>
            <button type="button" role="radio" data-intent="handoff" aria-checked={intent === "handoff"} aria-pressed={intent === "handoff"} onClick={() => setIntent("handoff")} disabled={disabled}>{COMPOSER_CAPSULE_LABELS.handoff}</button>
          </div>
          <span className="composer-sr-only" role="status" aria-live="polite">当前是{intent === "chat" ? "聊天" : "交办"}方式</span>
          <span className="composer-mode-note">{intent === "handoff" ? "交给助手做" : "只聊天"}</span>
          <button
            type="button"
            className={`wb-send wb-send--${sendState}${intent === "handoff" ? " wb-send--handoff" : ""}`}
            data-state={sendState}
            aria-label={sending ? "发送中" : intent === "handoff" ? "交办" : "发送"}
            aria-busy={sending || undefined}
            onClick={submit}
            disabled={disabled || !online || sending || !canSend}
          >
            {sending
              ? <LoaderCircle size={15} strokeWidth={2.2} className="wb-send__spinner wb-spin" />
              : intent === "handoff"
                ? <span className="wb-send__label">交办</span>
                : <><PaperIcon name="up" size={14} /><span className="wb-send__label">发送</span></>}
          </button>
        </div>
      </div>
      <div className="wb-composer__meta">
        <span className={`wb-composer__draft-stat${draftSummary.isLong ? " wb-composer__draft-stat--long" : ""}`}>
          {draftSummary.metaLabel ?? ""}
        </span>
        <span className="wb-composer__hint" title={hintCopy.secondary}>
          <kbd className="pd-kbd">/</kbd> 快捷动作 · <kbd className="pd-kbd">@</kbd> 喊助手 · <kbd className="pd-kbd">Enter</kbd> {intent === "handoff" ? "交办" : "发送"} · <kbd className="pd-kbd">Shift+Enter</kbd> 换行
        </span>
      </div>
      {draftSaveFailed && <p className="composer-draft-status" role="status">草稿未能保存，离开房间前请保留这段文字。</p>}
      {draftConflict && <p className="composer-draft-status" role="status">已恢复多个标签页中的草稿，请检查后再发送。</p>}
      {pendingAttachment && (
        <EncryptedAttachmentPreview
          open={attachmentPreviewOpen}
          onOpenChange={setAttachmentPreviewOpen}
          envelope={pendingAttachment.envelope}
          attachmentKey={pendingAttachment.key}
          onAddToChecklist={addAttachmentToChecklist}
          onRequestChanges={writeChangeRejection}
          requestSuccessLabel="已在输入框写好，可以补充后发送。"
        />
      )}
    </div>
  );
}
