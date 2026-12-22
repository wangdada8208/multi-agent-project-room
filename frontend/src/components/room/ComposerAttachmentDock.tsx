import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import { CircleAlert, Paperclip, X } from "lucide-react";
import { Progress } from "glisse";
import "../ui/glisseCompat";
import {
  encryptXmtpAttachment,
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
  XmtpAttachmentError,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
} from "../../lib/xmtpAttachments";
import {
  cancelOutboundChunkedAttachmentSend,
  ChunkedAttachmentError,
  encryptChunkedXmtpAttachment,
  getChunkedAttachmentSendProgress,
  registerOutboundChunkedAttachment,
  shouldUseChunkedAttachment,
  subscribeChunkedAttachmentSendProgress,
} from "../../lib/encryptedAttachmentChunks";
import { formatAttachmentBytes } from "../../lib/domain/attachmentReview";
import {
  describeEncryptedAttachmentTrust,
  formatSafeByteSize,
  sanitizeDisplayFileName,
} from "../../domain/roomWorkstreamAndAttachmentUx";
import { Button } from "../ui/Button";
import { renderBodyPortal, useAnchoredOverlay } from "./roomOverlayPortal";
import { StepCheckIcon } from "../motion/StepCheckIcon";
import "./ComposerAttachmentDock.css";

export interface PreparedEncryptedAttachment {
  id: string;
  fileName: string;
  mimeType: string;
  byteSize: number;
  envelope: XmtpAttachmentEnvelope;
  key: XmtpAttachmentKey;
  createdAt: string;
  chunkCount?: number;
}

interface ComposerAttachmentDockProps {
  disabled?: boolean;
  onReady: (attachment: PreparedEncryptedAttachment) => void;
  triggerRef?: RefObject<HTMLButtonElement | null>;
}

type DockState =
  | { kind: "idle" }
  | { kind: "encrypting"; fileName: string; byteSize: number; progress: number }
  | { kind: "complete"; fileName: string; byteSize: number; exiting: boolean }
  | { kind: "error"; message: string; retryFile: File | null; exiting?: boolean };

const COMPLETE_HOLD_MS = 650;
const CARD_EXIT_MS = 160;

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function attachmentId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `attachment-${Date.now().toString(36)}`;
}

function tooLargeMessage(byteSize: number): string {
  return `这个文件有 ${formatAttachmentBytes(byteSize)}，超过 ${formatAttachmentBytes(MAX_ENCRYPTED_ATTACHMENT_BYTES)} 上限。请压缩后再试，或分成几个小文件。`;
}

function encryptionErrorMessage(error: unknown): string {
  if (error instanceof ChunkedAttachmentError) return `${error.message} 原文件没有发出。`;
  if (error instanceof XmtpAttachmentError && error.code === "too_large") return tooLargeMessage(MAX_ENCRYPTED_ATTACHMENT_BYTES + 1);
  if (error instanceof XmtpAttachmentError) return `${error.message} 原文件没有发出。`;
  return "附件加密失败，原文件没有发出。请再试一次。";
}

export function ComposerAttachmentDock({ disabled = false, onReady, triggerRef }: ComposerAttachmentDockProps) {
  const dockRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const completeTimerRef = useRef<number | null>(null);
  const exitTimerRef = useRef<number | null>(null);
  const generationRef = useRef(0);
  const [state, setState] = useState<DockState>({ kind: "idle" });
  const [preparedId, setPreparedId] = useState<string | null>(null);
  const sendProgress = useSyncExternalStore(
    subscribeChunkedAttachmentSendProgress,
    () => preparedId ? getChunkedAttachmentSendProgress(preparedId) : null,
    () => null,
  );

  const encrypting = state.kind === "encrypting";
  const sending = sendProgress && (sendProgress.status === "sending" || sendProgress.status === "cancelling")
    ? sendProgress
    : null;
  const hasCard = encrypting || state.kind === "complete" || Boolean(sending) || state.kind === "error";

  const syncCardPosition = useCallback((anchor: HTMLElement, card: HTMLElement) => {
    const isMobile = window.innerWidth <= 767;
    const reference = (isMobile ? anchor.closest<HTMLElement>(".wb-room-dock") : anchor.closest<HTMLElement>(".wb-composer")) ?? anchor;
    const rect = reference.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) return;
    const gap = isMobile ? 8 : 10;
    const bottom = Math.max(12, Math.round(window.innerHeight - rect.top + gap));
    card.style.setProperty("--wb-attachment-card-bottom", `${bottom}px`);
    if (!isMobile) {
      const anchorRect = anchor.getBoundingClientRect();
      const maxLeft = Math.max(12, window.innerWidth - 356);
      const left = Math.max(12, Math.min(maxLeft, Math.round(anchorRect.left)));
      card.style.setProperty("--wb-attachment-card-left", `${left}px`);
    }
  }, []);

  useAnchoredOverlay(hasCard, dockRef, cardRef, syncCardPosition);

  const clearTimers = () => {
    if (completeTimerRef.current !== null) {
      window.clearTimeout(completeTimerRef.current);
      completeTimerRef.current = null;
    }
    if (exitTimerRef.current !== null) {
      window.clearTimeout(exitTimerRef.current);
      exitTimerRef.current = null;
    }
  };

  useEffect(() => () => {
    generationRef.current += 1;
    clearTimers();
    controllerRef.current?.abort();
  }, []);

  const resetInput = () => {
    if (inputRef.current) inputRef.current.value = "";
  };

  const restoreTriggerFocus = () => {
    window.requestAnimationFrame(() => triggerRef?.current?.focus({ preventScroll: true }));
  };

  const cancelEncryption = () => {
    generationRef.current += 1;
    clearTimers();
    controllerRef.current?.abort();
    controllerRef.current = null;
    setState({ kind: "idle" });
    resetInput();
    restoreTriggerFocus();
  };

  const dismissError = () => {
    clearTimers();
    restoreTriggerFocus();
    if (prefersReducedMotion()) {
      setState({ kind: "idle" });
      return;
    }
    setState((current) => current.kind === "error" ? { ...current, exiting: true } : current);
    exitTimerRef.current = window.setTimeout(() => {
      exitTimerRef.current = null;
      setState((current) => current.kind === "error" && current.exiting ? { kind: "idle" } : current);
    }, CARD_EXIT_MS);
  };

  const startEncryption = async (file: File) => {
    const generation = generationRef.current + 1;
    generationRef.current = generation;
    clearTimers();
    const controller = new AbortController();
    controllerRef.current = controller;
    const fileName = file.name || "未命名附件";
    const id = attachmentId();
    setState({ kind: "encrypting", fileName, byteSize: file.size, progress: 0 });
    try {
      const bytes = await file.arrayBuffer();
      if (controller.signal.aborted || generationRef.current !== generation) return;
      const progress = (ratio: number) => {
        if (generationRef.current !== generation || controller.signal.aborted) return;
        setState((current) => current.kind === "encrypting" ? { ...current, progress: ratio } : current);
      };
      const common = {
        fileName,
        mimeType: file.type,
        bytes,
        signal: controller.signal,
        onProgress: progress,
      };
      const chunked = shouldUseChunkedAttachment(file.size);
      let envelope;
      let key;
      let chunkCount: number | undefined;
      if (chunked) {
        const encrypted = await encryptChunkedXmtpAttachment({ attachmentId: id, ...common });
        if (generationRef.current !== generation || controller.signal.aborted) return;
        registerOutboundChunkedAttachment({
          attachmentId: id,
          fileName,
          byteSize: file.size,
          chunks: encrypted.chunks,
        });
        envelope = encrypted.envelope;
        key = encrypted.key;
        chunkCount = encrypted.manifest.chunkCount;
      } else {
        const encrypted = await encryptXmtpAttachment(common);
        envelope = encrypted.envelope;
        key = encrypted.key;
      }
      if (generationRef.current !== generation || controller.signal.aborted) return;
      onReady({
        id,
        fileName,
        mimeType: file.type,
        byteSize: file.size,
        envelope,
        key,
        createdAt: new Date().toISOString(),
        ...(chunkCount === undefined ? {} : { chunkCount }),
      });
      setPreparedId(id);
      setState({ kind: "complete", fileName, byteSize: file.size, exiting: false });
      completeTimerRef.current = window.setTimeout(() => {
        completeTimerRef.current = null;
        if (generationRef.current !== generation) return;
        if (prefersReducedMotion()) {
          setState({ kind: "idle" });
          return;
        }
        setState((current) => current.kind === "complete" ? { ...current, exiting: true } : current);
        exitTimerRef.current = window.setTimeout(() => {
          exitTimerRef.current = null;
          if (generationRef.current !== generation) return;
          setState((current) => current.kind === "complete" ? { kind: "idle" } : current);
        }, CARD_EXIT_MS);
      }, COMPLETE_HOLD_MS);
    } catch (error) {
      if (generationRef.current !== generation || controller.signal.aborted) return;
      if (error instanceof XmtpAttachmentError && error.code === "aborted") return;
      if (error instanceof ChunkedAttachmentError && error.code === "aborted") return;
      setState({ kind: "error", message: encryptionErrorMessage(error), retryFile: file });
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
      resetInput();
    }
  };

  const chooseFile = (file: File | undefined) => {
    if (!file || disabled) return;
    if (file.size > MAX_ENCRYPTED_ATTACHMENT_BYTES) {
      generationRef.current += 1;
      controllerRef.current?.abort();
      setState({ kind: "error", message: tooLargeMessage(file.size), retryFile: null });
      resetInput();
      return;
    }
    void startEncryption(file);
  };

  const chooseAgain = () => {
    resetInput();
    inputRef.current?.click();
  };

  const retryEncryption = () => {
    if (state.kind !== "error" || !state.retryFile) return;
    restoreTriggerFocus();
    void startEncryption(state.retryFile);
  };

  const encTrust = encrypting ? describeEncryptedAttachmentTrust({ byteSize: state.byteSize }) : null;
  const encName = encrypting ? sanitizeDisplayFileName(state.fileName, "未命名附件", 60) : "";

  const card = state.kind === "encrypting" ? (
    <div ref={cardRef} className="composer-attachment-dock__card composer-attachment-dock__card--portaled" data-phase="entering" role="status" aria-live="polite" data-trust-badge={encTrust?.badge}>
      <div className="composer-attachment-dock__card-head">
        <strong>正在本机加密附件</strong>
        <span>{formatSafeByteSize(state.byteSize)}</span>
      </div>
      <p className="composer-attachment-dock__card-meta" title={encName}>{encName} · {encTrust?.badge}</p>
      <Progress aria-label="附件加密进度" value={state.progress > 0 ? state.progress : undefined} />
      <div className="composer-attachment-dock__card-foot">
        <span>{Math.round(state.progress * 100)}%</span>
        <Button variant="secondary" icon={<X aria-hidden />} onClick={cancelEncryption}>取消</Button>
      </div>
    </div>
  ) : state.kind === "complete" && !sending ? (
    <div
      ref={cardRef}
      className="composer-attachment-dock__card composer-attachment-dock__card--complete composer-attachment-dock__card--portaled"
      data-phase={state.exiting ? "exiting" : "entering"}
      role="status"
      aria-live="polite"
    >
      <div className="composer-attachment-dock__card-head">
        <strong>附件已加密</strong>
        <span>{formatSafeByteSize(state.byteSize)}</span>
      </div>
      <div className="composer-attachment-dock__progress-row">
        <Progress aria-label="附件加密完成" value={1} />
        <span className="composer-attachment-dock__ready-pill">
          <StepCheckIcon done size={14} idleSlot={null} />
          <span>已就绪</span>
        </span>
      </div>
    </div>
  ) : sending ? (
    <div ref={cardRef} className="composer-attachment-dock__card composer-attachment-dock__card--portaled" data-phase="entering" role="status" aria-live="polite">
      <div className="composer-attachment-dock__card-head">
        <strong>{sending.status === "cancelling" ? "正在停止发送" : "正在发送加密附件"}</strong>
        <span>已发出 {sending.sentChunks}/{sending.totalChunks} 块</span>
      </div>
      <Progress aria-label="附件发送进度" value={sending.totalChunks === 0 ? 1 : sending.sentChunks > 0 ? sending.sentChunks / sending.totalChunks : undefined} />
      <div className="composer-attachment-dock__card-foot">
        <span>{sending.totalChunks === 0 ? 100 : Math.round((sending.sentChunks / sending.totalChunks) * 100)}%</span>
        <Button variant="secondary" icon={<X aria-hidden />} disabled={sending.status === "cancelling"} onClick={() => {
          restoreTriggerFocus();
          if (preparedId) void cancelOutboundChunkedAttachmentSend(preparedId);
        }}>取消</Button>
      </div>
    </div>
  ) : state.kind === "error" ? (
    <div
      ref={cardRef}
      className="composer-attachment-dock__card composer-attachment-dock__card--error composer-attachment-dock__card--portaled"
      data-phase={state.exiting ? "exiting" : "entering"}
      role="alert"
    >
      <div className="composer-attachment-dock__error-copy">
        <CircleAlert size={17} aria-hidden />
        <div>
          <p>{state.message}</p>
          <div className="composer-attachment-dock__error-actions">
            {state.retryFile && <button type="button" className="composer-attachment-dock__error-action" onClick={retryEncryption}>重试加密</button>}
            <button type="button" className="composer-attachment-dock__error-action" onClick={chooseAgain}>{state.retryFile ? "换一个文件" : "选择其他文件"}</button>
          </div>
        </div>
      </div>
      <button type="button" className="composer-attachment-dock__dismiss" aria-label="关闭附件提示" onClick={dismissError}>
        <X size={15} aria-hidden />
      </button>
    </div>
  ) : null;

  return (
    <div ref={dockRef} className="composer-attachment-dock" data-state={state.kind}>
      <input
        ref={inputRef}
        className="composer-attachment-dock__input"
        type="file"
        aria-hidden="true"
        tabIndex={-1}
        disabled={disabled || encrypting}
        onChange={(event) => chooseFile(event.currentTarget.files?.[0])}
      />
      <button
        type="button"
        ref={triggerRef}
        className="composer-attachment-dock__trigger"
        aria-label="添加加密附件。支持图片与常见文件，单个文件最大 10 MB，端到端加密直传。"
        aria-describedby="composer-attachment-limit-note"
        title="支持图片与常见文件，单个文件最大 10 MB，端到端加密直传"
        disabled={disabled || encrypting}
        onClick={() => inputRef.current?.click()}
      >
        <Paperclip size={17} strokeWidth={2} aria-hidden />
      </button>
      <span id="composer-attachment-limit-note" className="composer-attachment-dock__note">最大 10 MB · 端到端加密直传</span>
      {card && renderBodyPortal(card)}
    </div>
  );
}
