import { Modal } from "glisse";
import { useEffect, useId, useState } from "react";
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

export function SignOutOtherBrowsersDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const revokeOtherSessions = useAuthStore((state) => state.revokeOtherSessions);
  const [step, setStep] = useState<DialogStep>("confirm");
  const copyId = useId();
  const pending = step === "pending";

  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setStep("confirm");
  }

  useEffect(() => {
    if (!open || pending) return;
    const selector = step === "success"
      ? "[data-signout-other-browsers-done]"
      : step === "error"
        ? "[data-signout-other-browsers-confirm]"
        : "[data-signout-other-browsers-cancel]";
    const frame = window.requestAnimationFrame(() => {
      document.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [open, pending, step]);

  async function confirm() {
    if (pending) return;
    setStep("pending");
    const confirmed = await revokeOtherSessions();
    setStep(confirmed ? "success" : "error");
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
