// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FormFieldError, fieldErrorProps, useErrorShake } from "./formErrors";

function Harness() {
  const [error, setError] = useState("");
  const [shakeKey, setShakeKey] = useState(0);
  const shakeRef = useErrorShake(Boolean(error), shakeKey);

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setError("新密码至少需要 8 位字符。");
        setShakeKey((count) => count + 1);
      }}
    >
      <div ref={shakeRef} className="t-error-shake" data-testid="shake-wrap">
        <input id="test-pw" {...fieldErrorProps("test-pw", error)} />
      </div>
      <FormFieldError inputId="test-pw" message={error} className="settings-field-error" />
      <button type="submit">提交</button>
    </form>
  );
}

describe("formErrors alert reveal and replayable shake", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("reveals FormFieldError with t-alert-reveal and replays .is-shaking on repeated invalid submits", () => {
    act(() => {
      root.render(<Harness />);
    });

    const submit = container.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    const wrap = container.querySelector<HTMLDivElement>('[data-testid="shake-wrap"]')!;
    const input = container.querySelector<HTMLInputElement>("#test-pw")!;

    expect(wrap.classList.contains("is-shaking")).toBe(false);
    expect(input.getAttribute("aria-invalid")).toBeNull();

    // First invalid submission
    act(() => submit.click());
    const alert = container.querySelector<HTMLElement>('[role="alert"]');
    expect(alert?.textContent).toBe("新密码至少需要 8 位字符。");
    expect(alert?.classList.contains("t-alert-reveal")).toBe(true);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(wrap.classList.contains("is-shaking")).toBe(true);

    // Shake finishes via animationend while aria-invalid stays true
    act(() => {
      wrap.dispatchEvent(new Event("animationend"));
    });
    expect(wrap.classList.contains("is-shaking")).toBe(false);
    expect(input.getAttribute("aria-invalid")).toBe("true");

    // Second consecutive invalid submission replays shake cleanly
    act(() => submit.click());
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(wrap.classList.contains("is-shaking")).toBe(true);

    // Auto-cleanup timer also clears .is-shaking
    act(() => {
      vi.advanceTimersByTime(450);
    });
    expect(wrap.classList.contains("is-shaking")).toBe(false);
  });
});
