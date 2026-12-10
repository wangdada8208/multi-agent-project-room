import type { AriaAttributes } from "react";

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

export function FormFieldError({ inputId, message, className = "" }: { inputId: string; message?: string; className?: string }) {
  if (!message) return null;
  return <p className={className} id={fieldErrorId(inputId)} role="alert">{message}</p>;
}
