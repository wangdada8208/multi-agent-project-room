import { Modal } from "glisse";
import { useEffect, useId, useRef, useState } from "react";
import { useAuthStore } from "../../stores/authStore";
import { Button } from "../ui/Button";
import "../ui/glisseCompat";

type DialogStep = "confirm" | "pending" | "success" | "error";

const copy: Record<DialogStep, string> = {
  confirm: "让其他电脑或手机上的登录立刻失效，当前浏览器保持登录。",
  pending: "正在让其他电脑或手机上的登录失效，请稍等。",
  success: "其他电脑或手机上的登录已经失效。当前浏览器仍保持登录。",
  error: "其他浏览器可能还在登录。请检查网络后重试；当前浏览器仍保持登录。",
};

function focusElementSafely(element: HTMLElement | null): void {
  if (!element || !element.isConnected || element === document.body) return;
  element.focus({ preventScroll: true });
}

export function SignOutOtherBrowsersDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const revokeOtherSessions = useAuthStore((state) => state.revokeOtherSessions);
  const [step, setStep] = useState<DialogStep>("confirm");
  const copyId = useId();
  const pending = step === "pending";
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const wasOpenRef = useRef(false);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const restoreTimerCleanupRef = useRef<(() => void) | null>(null);
  const inFlightRef = useRef(false);

  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setStep("confirm");
  }

  useEffect(() => {
    restoreTimerCleanupRef.current?.();
    restoreTimerCleanupRef.current = null;

    if (open) {
      if (!wasOpenRef.current) {
        const active = document.activeElement;
        previousFocusRef.current = active instanceof HTMLElement && active !== document.body ? active : null;
        wasOpenRef.current = true;
      }
      if (pending) return;
      const selector = step === "success"
        ? "[data-signout-other-browsers-done]"
        : step === "error"
          ? "[data-signout-other-browsers-confirm]"
          : "[data-signout-other-browsers-cancel]";
      const dialog = dialogRef.current;
      const target = dialog?.querySelector<HTMLElement>(selector) ?? document.querySelector<HTMLElement>(selector);
      focusElementSafely(target);
      return;
    }

    if (!wasOpenRef.current) return;
    wasOpenRef.current = false;
    const target = previousFocusRef.current;
    previousFocusRef.current = null;
    const dialog = dialogRef.current;
    const restoreFocus = () => focusElementSafely(target);
    restoreFocus();
    if (dialog?.open) {
      const onCloseRestore = () => {
        const current = document.activeElement;
        if (!current || current === document.body || dialog.contains(current)) {
          restoreFocus();
        }
      };
      dialog.addEventListener("close", onCloseRestore, { once: true });
      restoreTimerCleanupRef.current = () => dialog.removeEventListener("close", onCloseRestore);
    }
  }, [open, pending, step]);

  useEffect(() => {
    return () => {
      restoreTimerCleanupRef.current?.();
      restoreTimerCleanupRef.current = null;
      if (wasOpenRef.current) {
        wasOpenRef.current = false;
        const target = previousFocusRef.current;
        previousFocusRef.current = null;
        focusElementSafely(target);
      }
    };
  }, []);

  async function confirm() {
    if (pending || inFlightRef.current) return;
    inFlightRef.current = true;
    setStep("pending");
    try {
      const confirmed = await revokeOtherSessions();
      setStep(confirmed ? "success" : "error");
    } finally {
      inFlightRef.current = false;
    }
  }

  const title = step === "success"
    ? "其他浏览器已退出"
    : step === "error"
      ? "没有退出成功"
      : "退出其他浏览器？";
  const liveRole = step === "success" ? "status" : step === "error" ? "alert" : undefined;

  const actions = step === "success" ? (
    <Button
      variant="primary"
      size="sm"
      onClick={onClose}
      data-signout-other-browsers-done=""
    >
      好，知道了
    </Button>
  ) : (
    <>
      <Button
        variant="secondary"
        size="sm"
        onClick={onClose}
        disabled={pending}
        data-signout-other-browsers-cancel=""
      >
        先不退
      </Button>
      <Button
        variant="primary"
        size="sm"
        onClick={() => void confirm()}
        loading={pending}
        data-signout-other-browsers-confirm=""
      >
        {step === "error" ? "重试" : "确认退出其他浏览器"}
      </Button>
    </>
  );

  return (
    <Modal
      ref={dialogRef}
      open={open}
      onOpenChange={(next) => {
        if (!next && !pending) onClose();
      }}
      dismissible={!pending}
      title={title}
      footer={actions}
      closeButton={false}
      className="signout-other-browsers"
      aria-describedby={copyId}
    >
      <p className="signout-other-browsers__copy" id={copyId}>
        <span role={liveRole}>{copy[step]}</span>
      </p>
    </Modal>
  );
}
