import { useSyncExternalStore } from "react";
import "./Toast.css";

function CloseIcon() {
  return (
    <svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </svg>
  );
}

interface ToastMessage {
  id: number;
  message: string;
  tone: "info" | "ok" | "danger";
}

let nextId = 0;
let messages: ToastMessage[] = [];
const listeners = new Set<() => void>();
const timers = new Map<number, ReturnType<typeof setTimeout>>();
const empty: ToastMessage[] = [];

function publish(next: ToastMessage[]) {
  messages = next;
  listeners.forEach((listener) => listener());
}

function dismiss(id: number) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  publish(messages.filter((item) => item.id !== id));
}

export function toast(message: string, tone: ToastMessage["tone"] = "info") {
  const id = ++nextId;
  publish([...messages, { id, message, tone }]);
  timers.set(id, setTimeout(() => dismiss(id), tone === "danger" ? 8e3 : 5e3));
  return () => dismiss(id);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function ToastContainer() {
  const items = useSyncExternalStore(subscribe, () => messages, () => empty);
  return (
    <div className="ui-toast-list">
      {items.map((item) => (
        <div key={item.id} className={`ui-toast ui-toast--${item.tone}`}>
          <span className="ui-toast__message" role={item.tone === "danger" ? "alert" : "status"}>{item.message}</span>
          <button type="button" className="ui-toast__close" aria-label="关闭通知" onClick={() => dismiss(item.id)}>
            <CloseIcon />
          </button>
        </div>
      ))}
    </div>
  );
}
