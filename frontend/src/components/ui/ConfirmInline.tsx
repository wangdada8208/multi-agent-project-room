import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";
import {
  CONFIRM_INLINE_DEFAULT_TIMEOUT_MS,
  clampConfirmResetTimeoutMs,
  computeConfirmCountdownSeconds,
  nextConfirmInlineState,
  resolveConfirmInlineCopy,
  shouldDismissOnEscape,
  type ConfirmActionKind,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import { Button } from "./Button";

export function ConfirmInline({
  children,
  onCancel,
  onConfirm,
  confirmLabel,
  confirmVariant = "danger",
  loading = false,
  kind = "generic",
  autoResetMs = CONFIRM_INLINE_DEFAULT_TIMEOUT_MS,
}: {
  children: ReactNode;
  onCancel: () => void;
  onConfirm: () => void;
  confirmLabel?: string;
  confirmVariant?: "primary" | "danger";
  loading?: boolean;
  kind?: ConfirmActionKind;
  autoResetMs?: number;
}) {
  const copy = resolveConfirmInlineCopy(kind);
  const timeoutMs = clampConfirmResetTimeoutMs(autoResetMs);
  const [remainingMs, setRemainingMs] = useState(timeoutMs);

  useEffect(() => {
    setRemainingMs(timeoutMs);
  }, [timeoutMs]);

  useEffect(() => {
    if (timeoutMs <= 0 || loading) return;
    const deadline = Date.now() + timeoutMs;
    const tick = window.setInterval(() => {
      const left = Math.max(0, deadline - Date.now());
      setRemainingMs(left);
      if (left <= 0) {
        window.clearInterval(tick);
        const next = nextConfirmInlineState({ armed: true, loading: false }, "timeout");
        if (!next.armed) onCancel();
      }
    }, 250);
    return () => window.clearInterval(tick);
  }, [loading, onCancel, timeoutMs]);

  const countdownSec = timeoutMs > 0 && !loading ? computeConfirmCountdownSeconds(remainingMs) : 0;

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (loading) return;
    if (shouldDismissOnEscape(event.nativeEvent)) {
      event.preventDefault();
      event.stopPropagation();
      const next = nextConfirmInlineState({ armed: true, loading: false }, "cancel");
      if (!next.armed) onCancel();
    }
  }

  function handleConfirm() {
    const next = nextConfirmInlineState({ armed: true, loading }, "confirm");
    if (next.triggerConfirm) onConfirm();
  }

  return (
    <div
      className="ui-confirm"
      role="alertdialog"
      aria-live="polite"
      data-confirm-kind={kind}
      onKeyDown={handleKeyDown}
    >
      <div>{children}</div>
      {countdownSec > 0 && (
        <small className="ui-confirm__hint">{`${copy.pendingHint}（${countdownSec} 秒后复位）`}</small>
      )}
      <div className="ui-confirm__actions">
        <Button variant="secondary" size="sm" onClick={onCancel} disabled={loading}>{copy.cancelLabel}</Button>
        <Button variant={confirmVariant} size="sm" onClick={handleConfirm} loading={loading}>
          {confirmLabel ?? copy.confirmLabel}
        </Button>
      </div>
    </div>
  );
}
