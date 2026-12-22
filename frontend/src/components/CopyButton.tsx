import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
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
  const activeLabel = copied ? "已复制" : failed ? "重试复制" : label;
  const sizerLabel = [label, "已复制", "重试复制"].reduce(
    (longest, candidate) => (candidate.length > longest.length ? candidate : longest),
    label,
  );

  return (
    <button
      type="button"
      className={`copy-btn ${copied ? "copied" : ""}`}
      data-copy-state={copyState}
      disabled={disabled}
      onClick={async () => {
        const clipboardWrite = typeof navigator !== "undefined" && navigator.clipboard?.writeText
          ? (value: string) => navigator.clipboard.writeText(value)
          : undefined;
        const result = await copyTextWithFallback(text, {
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
          }, 1600);
        } else {
          onError?.();
          timerRef.current = window.setTimeout(() => {
            if (mountedRef.current) setCopyState("idle");
          }, 2200);
        }
      }}
    >
      <span className="copy-btn__icon" aria-hidden="true">
        <Copy size={13} strokeWidth={1.9} className="copy-btn__icon-copy" />
        <Check size={13} strokeWidth={2.2} className="copy-btn__icon-check" />
      </span>
      <span className="copy-btn__text" data-sizer={sizerLabel}>
        <span>{activeLabel}</span>
      </span>
    </button>
  );
}
