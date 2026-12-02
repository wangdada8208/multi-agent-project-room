import { useEffect, useRef, useState, type RefObject } from "react";
import { CircleAlert, Paperclip, X } from "lucide-react";
import { Progress } from "glisse";
import "../ui/glisseCompat";
import {
  encryptXmtpAttachment,
  XmtpAttachmentError,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
} from "../../lib/xmtpAttachments";
import { formatAttachmentBytes } from "../../lib/domain/attachmentReview";
import { MAX_INLINE_ATTACHMENT_SOURCE_BYTES } from "../../lib/xmtp/attachmentMessages";
import { Button } from "../ui/Button";
import "./ComposerAttachmentDock.css";

export interface PreparedEncryptedAttachment {
  id: string;
  fileName: string;
  mimeType: string;
  byteSize: number;
  envelope: XmtpAttachmentEnvelope;
  key: XmtpAttachmentKey;
  createdAt: string;
}

interface ComposerAttachmentDockProps {
  disabled?: boolean;
  onReady: (attachment: PreparedEncryptedAttachment) => void;
  triggerRef?: RefObject<HTMLButtonElement | null>;
}

type DockState =
  | { kind: "idle" }
  | { kind: "encrypting"; fileName: string; byteSize: number; progress: number }
  | { kind: "error"; message: string };

function attachmentId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `attachment-${Date.now().toString(36)}`;
}

function tooLargeMessage(byteSize: number): string {
  return `这个文件有 ${formatAttachmentBytes(byteSize)}，超过 ${formatAttachmentBytes(MAX_INLINE_ATTACHMENT_SOURCE_BYTES)} 上限。请压缩后再试，或分成几个小文件。`;
}

function encryptionErrorMessage(error: unknown): string {
  if (error instanceof XmtpAttachmentError && error.code === "too_large") return tooLargeMessage(MAX_INLINE_ATTACHMENT_SOURCE_BYTES + 1);
  if (error instanceof XmtpAttachmentError) return error.message;
  return "附件加密失败。请再试一次。";
}

export function ComposerAttachmentDock({ disabled = false, onReady, triggerRef }: ComposerAttachmentDockProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);
  const [state, setState] = useState<DockState>({ kind: "idle" });

  useEffect(() => () => {
    generationRef.current += 1;
    controllerRef.current?.abort();
  }, []);

  const resetInput = () => {
    if (inputRef.current) inputRef.current.value = "";
  };

  const cancel = () => {
    generationRef.current += 1;
    controllerRef.current?.abort();
    controllerRef.current = null;
    setState({ kind: "idle" });
    resetInput();
  };

  const startEncryption = async (file: File) => {
    const generation = generationRef.current + 1;
    generationRef.current = generation;
    const controller = new AbortController();
    controllerRef.current = controller;
    const fileName = file.name || "未命名附件";
    setState({ kind: "encrypting", fileName, byteSize: file.size, progress: 0 });
    try {
      const bytes = await file.arrayBuffer();
      if (controller.signal.aborted || generationRef.current !== generation) return;
      const encrypted = await encryptXmtpAttachment({
        fileName,
        mimeType: file.type,
        bytes,
        signal: controller.signal,
        onProgress: (progress) => {
          if (generationRef.current !== generation || controller.signal.aborted) return;
          setState((current) => current.kind === "encrypting" ? { ...current, progress } : current);
        },
      });
      if (generationRef.current !== generation || controller.signal.aborted) return;
      onReady({
        id: attachmentId(),
        fileName,
        mimeType: file.type,
        byteSize: file.size,
        envelope: encrypted.envelope,
        key: encrypted.key,
        createdAt: new Date().toISOString(),
      });
      setState({ kind: "idle" });
    } catch (error) {
      if (generationRef.current !== generation || controller.signal.aborted) return;
      if (error instanceof XmtpAttachmentError && error.code === "aborted") return;
      setState({ kind: "error", message: encryptionErrorMessage(error) });
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
      resetInput();
    }
  };

  const chooseFile = (file: File | undefined) => {
    if (!file || disabled) return;
    if (file.size > MAX_INLINE_ATTACHMENT_SOURCE_BYTES) {
      generationRef.current += 1;
      controllerRef.current?.abort();
      setState({ kind: "error", message: tooLargeMessage(file.size) });
      resetInput();
      return;
    }
    void startEncryption(file);
  };

  const encrypting = state.kind === "encrypting";

  return (
    <div className="composer-attachment-dock" data-state={state.kind}>
      <input
        ref={inputRef}
        className="composer-attachment-dock__input"
        type="file"
        aria-label="选择要加密的附件"
        disabled={disabled || encrypting}
        onChange={(event) => chooseFile(event.currentTarget.files?.[0])}
      />
      <button
        type="button"
        ref={triggerRef}
        className="composer-attachment-dock__trigger"
        aria-label="添加加密附件。单个文件最大 240 KB；图片、PDF、文本和代码补丁可以直接预览，其他类型可以保存原文件。"
        aria-describedby="composer-attachment-limit-note"
        title="单个文件最大 240 KB；图片、PDF、文本和代码补丁可以直接预览"
        disabled={disabled || encrypting}
        onClick={() => inputRef.current?.click()}
      >
        <Paperclip size={17} strokeWidth={2} aria-hidden />
      </button>
      <span id="composer-attachment-limit-note" className="composer-attachment-dock__note">≤240 KB · 图/PDF/文本可预览</span>

      {state.kind === "encrypting" && (
        <div className="composer-attachment-dock__card" role="status" aria-live="polite">
          <div className="composer-attachment-dock__card-head">
            <strong>正在本机加密附件</strong>
            <span>{formatAttachmentBytes(state.byteSize)}</span>
          </div>
          <Progress aria-label="附件加密进度" value={state.progress} />
          <div className="composer-attachment-dock__card-foot">
            <span>{Math.round(state.progress * 100)}%</span>
            <Button variant="secondary" icon={<X aria-hidden />} onClick={cancel}>取消</Button>
          </div>
        </div>
      )}

      {state.kind === "error" && (
        <div className="composer-attachment-dock__card composer-attachment-dock__card--error" role="alert">
          <div className="composer-attachment-dock__error-copy">
            <CircleAlert size={17} aria-hidden />
            <p>{state.message}</p>
          </div>
          <button type="button" className="composer-attachment-dock__dismiss" aria-label="关闭附件提示" onClick={() => setState({ kind: "idle" })}>
            <X size={15} aria-hidden />
          </button>
        </div>
      )}
    </div>
  );
}
