import { Suspense, lazy, useEffect, useState, useSyncExternalStore } from "react";

export interface ToastMessage {
  id: number;
  message: string;
  tone: "info" | "ok" | "danger";
}

let nextId = 0;
let messages: ToastMessage[] = [];
const listeners = new Set<() => void>();
const empty: ToastMessage[] = [];

function publish(next: ToastMessage[]) {
  messages = next;
  listeners.forEach((listener) => listener());
}

function dismiss(id: number) {
  if (!messages.some((item) => item.id === id)) return;
  publish(messages.filter((item) => item.id !== id));
}

export function toast(message: string, tone: ToastMessage["tone"] = "info") {
  const id = ++nextId;
  publish([...messages, { id, message, tone }]);
  return () => dismiss(id);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

const SonnerToaster = lazy(() => import("./toast/SonnerToaster"));

export function ToastContainer() {
  const items = useSyncExternalStore(subscribe, () => messages, () => empty);
  const [armed, setArmed] = useState(false);
  useEffect(() => { if (items.length > 0) setArmed(true); }, [items.length]);
  return armed ? <Suspense fallback={null}><SonnerToaster items={items} onDismiss={dismiss} /></Suspense> : null;
}
