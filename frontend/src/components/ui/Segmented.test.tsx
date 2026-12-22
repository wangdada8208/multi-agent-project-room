// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Segmented } from "./Segmented";

describe("Segmented", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("forwards and enforces disabled options while allowing enabled options", () => {
    const onChange = vi.fn();
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      act(() => {
        root.render(
          <Segmented
            label="视图切换"
            value="active"
            onChange={onChange}
            options={[
              { value: "active", label: "进行中" },
              { value: "archived", label: "已归档", disabled: true },
              { value: "all", label: "全部" },
            ]}
          />,
        );
      });

      const buttons = [...host.querySelectorAll<HTMLButtonElement>(".lg-tab-labels:not(.lg-tab-lensed) > button.lg-tab")];
      expect(buttons).toHaveLength(3);
      expect(buttons[0]?.disabled).toBe(false);
      expect(buttons[1]?.disabled).toBe(true);
      expect(buttons[1]?.getAttribute("aria-disabled")).toBe("true");
      expect(buttons[2]?.disabled).toBe(false);

      act(() => {
        buttons[1]?.click();
      });
      expect(onChange).not.toHaveBeenCalled();

      act(() => {
        buttons[2]?.click();
      });
      expect(onChange).toHaveBeenCalledWith("all");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});
