import { useEffect, useRef } from "react";
import { Toaster, toast as sonnerToast } from "sonner";
import type { ToastMessage } from "../Toast";
import "sonner/dist/styles.css";
import "../Toast.css";

function CloseIcon() {
  return (
    <svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </svg>
  );
}

function ToastBody({ item, onDismiss }: { item: ToastMessage; onDismiss: (id: number) => void }) {
  return (
    <div className={`ui-toast ui-toast--${item.tone}`}>
      <span className="ui-toast__mark" aria-hidden="true" />
      <span className="ui-toast__message" role={item.tone === "danger" ? "alert" : "status"}>{item.message}</span>
      <button type="button" className="ui-toast__close" aria-label="关闭通知" onClick={() => onDismiss(item.id)}>
        <CloseIcon />
      </button>
    </div>
  );
}

export interface SonnerToasterProps {
  items: ToastMessage[];
  onDismiss: (id: number) => void;
}

export default function SonnerToaster({ items, onDismiss }: SonnerToasterProps) {
  const known = useRef<Set<number>>(new Set());

  useEffect(() => {
    const current = new Set(items.map((item) => item.id));
    for (const item of items) {
      if (!known.current.has(item.id)) {
        sonnerToast.custom(() => <ToastBody item={item} onDismiss={onDismiss} />, {
          id: item.id,
          duration: item.tone === "danger" ? 8000 : 5000,
          onDismiss: () => onDismiss(item.id),
          onAutoClose: () => onDismiss(item.id),
        });
      }
    }
    for (const id of known.current) {
      if (!current.has(id)) sonnerToast.dismiss(id);
    }
    known.current = current;
  }, [items, onDismiss]);

  return <Toaster className="ui-toast-list" position="top-center" expand={false} gap={8} offset={{ top: 72 }} mobileOffset={{ top: 64 }} />;
}
