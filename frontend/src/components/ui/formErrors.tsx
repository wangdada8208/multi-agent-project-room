import { useEffect, useRef, type AriaAttributes, type RefObject } from "react";
import "./ButtonAsync.css";

const SHAKE_CLEANUP_MS = 420;

export function fieldErrorId(inputId: string): string {
  return `${inputId}-error`;
}

export function fieldErrorProps(inputId: string, message?: string, describedBy = ""): Pick<AriaAttributes, "aria-invalid" | "aria-describedby"> {
  const ids = [describedBy, message ? fieldErrorId(inputId) : ""].filter(Boolean).join(" ");
  return {
    "aria-invalid": message ? true : undefined,
    "aria-describedby": ids || undefined,
  };
}

export function replayErrorShake(element: HTMLElement | null): () => void {
  if (!element) return () => {};
  element.classList.remove("is-shaking");
  void element.offsetWidth;
  element.classList.add("is-shaking");
  const clear = () => element.classList.remove("is-shaking");
  element.addEventListener("animationend", clear, { once: true });
  const timer = window.setTimeout(clear, SHAKE_CLEANUP_MS);
  return () => {
    element.removeEventListener("animationend", clear);
    window.clearTimeout(timer);
  };
}

export function useErrorShake<T extends HTMLElement = HTMLDivElement>(active: boolean, replayKey: number): RefObject<T | null> {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    if (!active || replayKey <= 0) {
      element.classList.remove("is-shaking");
      return;
    }
    return replayErrorShake(element);
  }, [active, replayKey]);
  return ref;
}

export function FormFieldError({ inputId, message, className = "" }: { inputId: string; message?: string; className?: string }) {
  if (!message) return null;
  const classes = className ? `${className} t-alert-reveal` : "t-alert-reveal";
  return <p className={classes} id={fieldErrorId(inputId)} role="alert">{message}</p>;
}
