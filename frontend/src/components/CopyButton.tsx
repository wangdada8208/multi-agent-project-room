import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import {
  cleanCodeCopyPayload,
  formatCopyStatusLabel,
  resolveCopyFeedbackDurationMs,
} from "../domain/streamingMarkdownAndComposerUx";
import { copyTextWithFallback, type ClipboardCopyState } from "../lib/domain/workstreamOnboardingFlow";
import "./CopyButton.css";

function execCommandCopy(text: string): boolean {
  if (typeof document === "undefined" || typeof document.execCommand !== "function") {
    return false;
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.className = "sr-only";
  document.body.appendChild(textarea);
  textarea.select();
  try {
    return document.execCommand("copy");
  } finally {
    textarea.remove();
  }
}

/** 复制按钮：优先使用剪贴板接口，不可用时自动回退；成功后短暂显示「已复制」。 */
export function CopyButton({ text, label = "复制", onCopied, onError, disabled = false }: { text: string; label?: string; onCopied?: () => void; onError?: () => void; disabled?: boolean }) {
  const [copyState, setCopyState] = useState<ClipboardCopyState>("idle");
  const [lockedWidth, setLockedWidth] = useState<number | undefined>(undefined);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const idleWidthRef = useRef<number | null>(null);
  const timerRef = useRef<number | undefined>(undefined);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      window.clearTimeout(timerRef.current);
    };
  }, []);

  const copied = copyState === "copied" || copyState === "fallback_copied";
  const failed = copyState === "failed";
  const buttonLabel = formatCopyStatusLabel(copyState, label);
  const sizerLabel = [label, "已复制", "重试复制", buttonLabel].reduce(
    (longest, candidate) => (candidate.length > longest.length ? candidate : longest),
    label,
  );

  useLayoutEffect(() => {
    const el = buttonRef.current;
    if (!el) return;
    if (copied || failed) {
      if (idleWidthRef.current != null && idleWidthRef.current > 0) {
        setLockedWidth(idleWidthRef.current);
      }
      return;
    }
    const measured = Math.ceil(el.getBoundingClientRect().width || el.offsetWidth || 0);
    if (measured > 0) {
      idleWidthRef.current = measured;
    }
    setLockedWidth(undefined);
  }, [copied, failed, label]);

  const activeLabel = copied ? "已复制" : failed ? "重试复制" : label;

  return (
    <button
      ref={buttonRef}
      type="button"
      className={`copy-btn ${copied ? "copied" : ""}`}
      data-copy-state={copyState}
      disabled={disabled}
      style={lockedWidth != null ? { minWidth: `${lockedWidth}px` } : undefined}
      onClick={async () => {
        const payload = cleanCodeCopyPayload(text);
        const clipboardWrite = typeof navigator !== "undefined" && navigator.clipboard?.writeText
          ? (value: string) => navigator.clipboard.writeText(value)
          : undefined;
        const result = await copyTextWithFallback(payload, {
          clipboardWrite,
          execCopy: execCommandCopy,
        });
        if (!mountedRef.current) return;
        window.clearTimeout(timerRef.current);
        setCopyState(result.state);
        if (result.ok) {
          onCopied?.();
          timerRef.current = window.setTimeout(() => {
            if (mountedRef.current) setCopyState("idle");
          }, resolveCopyFeedbackDurationMs(result.state === "fallback_copied" ? "fallback_copied" : "copied", 1600));
        } else {
          onError?.();
          timerRef.current = window.setTimeout(() => {
            if (mountedRef.current) setCopyState("idle");
          }, resolveCopyFeedbackDurationMs("failed", 2200));
        }
      }}
    >
      <span className="copy-btn__icon" aria-hidden="true">
        <Copy size={13} strokeWidth={1.9} className="copy-btn__icon-copy" />
        <Check size={13} strokeWidth={2.2} className="copy-btn__icon-check" />
      </span>
      <span className="copy-btn__text" data-sizer={sizerLabel}>
        <span>{buttonLabel || (failed ? "重试复制" : label)}</span>
      </span>
    </button>
  );
}
