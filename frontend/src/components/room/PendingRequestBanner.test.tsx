// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { PendingRequestBanner, RequestActions } from "./PendingRequestBanner";
import type { PendingRequest } from "../../lib/domain/pendingRequests";

const agent: PendingRequest = {
  id: "agent", token: "invite-agent", kind: "agent", status: "pending", displayName: "Muse",
  redeemer_address: "0x1", redeemer_user_id: null, agent_user_id: null, seat_id: null,
  approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
};

const human: PendingRequest = {
  ...agent,
  id: "human",
  token: "invite-human",
  kind: "human",
  displayName: "林溪",
};

function withDom(run: (host: HTMLDivElement, root: ReturnType<typeof createRoot>) => void) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    run(host, root);
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
}

describe("PendingRequestBanner and RequestActions", () => {
  it("keeps RequestActions available for management surfaces", () => {
    const onDecide = vi.fn();
    withDom((container, root) => {
      act(() => root.render(<RequestActions request={agent} busy={false} onDecide={onDecide} />));
      const approve = [...container.querySelectorAll("button")].find((button) => button.textContent === "批准入房");
      act(() => approve?.click());
      expect(onDecide).toHaveBeenCalledWith(agent, true);
    });
  });

  it("renders agent request banner with 等你拍板 badge and plain copy", () => {
    withDom((host, root) => {
      act(() => root.render(<PendingRequestBanner request={agent} busy={false} error="" onDecide={vi.fn()} />));
      expect(host.querySelector('[role="region"]')?.getAttribute("aria-label")).toBe("待处理的入房申请：Muse");
      expect(host.textContent).toContain("等你拍板");
      expect(host.textContent).toContain("助手申请加入");
      expect(host.textContent).toContain("这位助手才能进入本房加密对话");
      expect(host.querySelector("[style]")).toBeNull();
    });
  });

  it("renders human request banner copy cleanly", () => {
    withDom((host, root) => {
      act(() => root.render(<PendingRequestBanner request={human} busy={false} error="" onDecide={vi.fn()} />));
      expect(host.textContent).toContain("林溪");
      expect(host.textContent).toContain("成员申请加入");
      expect(host.textContent).toContain("这位成员才能进入本房加密对话");
    });
  });

  it("calls onDecide with false when clicking 拒绝 and true when clicking 批准入房", () => {
    const onDecide = vi.fn();
    withDom((host, root) => {
      act(() => root.render(<PendingRequestBanner request={human} busy={false} error="" onDecide={onDecide} />));
      const buttons = [...host.querySelectorAll<HTMLButtonElement>("button")];
      act(() => buttons.find((button) => button.textContent === "拒绝")?.click());
      act(() => buttons.find((button) => button.textContent === "批准入房")?.click());
      expect(onDecide).toHaveBeenNthCalledWith(1, human, false);
      expect(onDecide).toHaveBeenNthCalledWith(2, human, true);
    });
  });

  it("disables both decision buttons while busy", () => {
    withDom((host, root) => {
      act(() => root.render(<PendingRequestBanner request={agent} busy error="" onDecide={vi.fn()} />));
      const buttons = [...host.querySelectorAll<HTMLButtonElement>("button")];
      expect(buttons).toHaveLength(2);
      expect(buttons.every((button) => button.disabled)).toBe(true);
    });
  });

  it("shows error feedback in an alert role when provided", () => {
    withDom((host, root) => {
      act(() => root.render(<PendingRequestBanner request={agent} busy={false} error="暂时无法提交审批，请稍后再试。" onDecide={vi.fn()} />));
      expect(host.querySelector('[role="alert"]')?.textContent).toBe("暂时无法提交审批，请稍后再试。");
    });
  });

  it("supports minimal ghost styling on the reject button in RequestActions", () => {
    withDom((host, root) => {
      act(() => root.render(<RequestActions request={agent} busy={false} onDecide={vi.fn()} minimal />));
      const reject = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "拒绝");
      expect(reject?.className).toContain("ui-button--ghost");
    });
  });
});
