// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PendingRequest } from "../../lib/domain/pendingRequests";
import { InlineDecisionCard } from "./InlineDecisionCard";

function request(overrides: Partial<PendingRequest> = {}): PendingRequest {
  return {
    id: "request-1",
    token: "invite-token",
    kind: "human",
    status: "pending",
    displayName: "林小满",
    redeemer_user_id: null,
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: null,
    ...overrides,
  };
}

describe("InlineDecisionCard", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keeps both approval surfaces actionable and reserves the beam for the pending dock", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    const root = createRoot(host);
    const onDecide = vi.fn();
    const human = request();
    const props = { request: human, canDecide: true, busy: false, encrypted: true, onDecide };
    try {
      act(() => root.render(<><InlineDecisionCard {...props} /><InlineDecisionCard {...props} variant="dock" /></>));
      const timeline = host.querySelector(".wb-decision-card--timeline");
      const dock = host.querySelector('[role="region"][aria-label="等你拍板"]');
      expect(dock?.getAttribute("data-beam")).toBe("true");
      expect(timeline?.getAttribute("data-beam")).toBe("false");
      act(() => timeline?.querySelector<HTMLButtonElement>('[aria-label="同意林小满加入"]')?.click());
      act(() => dock?.querySelector<HTMLButtonElement>('[aria-label="拒绝林小满加入"]')?.click());
      expect(onDecide.mock.calls).toEqual([[human, true], [human, false]]);
      act(() => root.render(<InlineDecisionCard {...props} variant="dock" syncingName="林小满" />));
      expect(host.querySelector('[role="region"]')?.getAttribute("data-beam")).toBe("false");
      expect(host.querySelector(".wb-decision-card__actions")).toBeNull();
    } finally {
      act(() => root.unmount());
    }
  });

  it("lets an owner approve or reject in place and explains both consequences", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onDecide = vi.fn();
    const human = request();

    try {
      act(() => root.render(<InlineDecisionCard request={human} canDecide busy={false} encrypted error="" onDecide={onDecide} />));
      expect(host.textContent).toContain("林小满 想加入房间");
      expect(host.textContent).toContain("同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。");
      expect(host.textContent).not.toMatch(/XMTP|payload|token|hash|RPC|WebSocket/iu);

      const reject = [...host.querySelectorAll("button")].find((button) => button.textContent === "拒绝");
      const approve = [...host.querySelectorAll("button")].find((button) => button.textContent === "同意");
      expect(reject).toBeDefined();
      expect(approve).toBeDefined();
      act(() => reject?.click());
      expect(onDecide).toHaveBeenLastCalledWith(human, false);
      act(() => approve?.click());
      expect(onDecide).toHaveBeenLastCalledWith(human, true);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });


  it("uses progressive disclosure for consequences with keyboard-readable state", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<InlineDecisionCard request={request()} canDecide busy={false} encrypted onDecide={() => {}} />));
      const toggle = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "看详情");
      expect(toggle).toBeDefined();
      expect(toggle?.getAttribute("aria-expanded")).toBe("false");
      expect(host.textContent).not.toContain("房主设备完成确认前");
      expect(host.querySelector(".wb-decision-card__details")).toBeNull();

      act(() => toggle?.click());
      const expanded = [...host.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "收起详情");
      expect(expanded?.getAttribute("aria-expanded")).toBe("true");
      const region = host.querySelector<HTMLElement>(`#${expanded?.getAttribute("aria-controls")}`);
      expect(region?.textContent).toContain("房主设备完成确认前，对方看不到加密聊天");
      expect(region?.textContent).toContain("谁能进来");
      expect(region?.textContent).toContain("能看到什么");
      expect(region?.textContent).toContain("之后怎么改");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("uses seat language for a cloud assistant request", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<InlineDecisionCard request={request({ kind: "agent", displayName: "Muse" })}
        canDecide busy={false} encrypted={false} onDecide={() => {}} />));
      expect(host.textContent).toContain("Muse 想使用助手席位");
      expect(host.textContent).toContain("同意后会占用一个助手席位；拒绝后不会进入。");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("is read-only for non-owners and shows calm syncing feedback after approval", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<InlineDecisionCard request={request()} canDecide={false} busy={false} encrypted onDecide={() => {}} />));
      expect(host.textContent).toContain("正在等房主处理");
      expect([...host.querySelectorAll("button")].some((button) => button.textContent === "同意" || button.textContent === "拒绝")).toBe(false);

      act(() => root.render(<InlineDecisionCard request={request()} canDecide busy={false} encrypted syncingName="林小满" onDecide={() => {}} />));
      expect(host.textContent).toContain("正在让对方进入加密房间…");
      expect(host.textContent).toContain("为 林小满 准备好后，这张卡片会自动消失。");
      expect(host.querySelector("button")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("keeps the card visible with a plain error after a failed decision", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<InlineDecisionCard request={request()} canDecide busy={false} encrypted={false}
        error="网络刚才断开了，请再试一次。" onDecide={() => {}} />));
      expect(host.textContent).toContain("林小满 想加入房间");
      expect(host.querySelector('[role="alert"]')?.textContent).toBe("网络刚才断开了，请再试一次。");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("uses redemption_id before legacy id or displayName for syncing identity", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const first = { ...request({ id: "legacy-1", displayName: "同名申请人" }), redemption_id: "red-1" };
    const second = { ...request({ id: "legacy-2", displayName: "同名申请人" }), redemption_id: "red-2" };

    try {
      act(() => root.render(<InlineDecisionCard request={first} canDecide busy={false} encrypted syncingName="red-2" onDecide={() => {}} />));
      expect(host.textContent).toContain("同名申请人 想加入房间");
      expect(host.textContent).not.toContain("正在让对方进入加密房间");
      expect(host.querySelector<HTMLElement>("[data-redemption-key]")?.dataset.redemptionKey).toBe("red-1");

      act(() => root.render(<InlineDecisionCard request={second} canDecide busy={false} encrypted syncingName="red-2" onDecide={() => {}} />));
      expect(host.textContent).toContain("正在让对方进入加密房间");
      expect(host.querySelector<HTMLElement>("[data-redemption-key]")?.dataset.redemptionKey).toBe("red-2");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("renders a clean in-place approved receipt while preserving expandable context", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(
        <InlineDecisionCard
          request={request({ displayName: "林小满" })}
          canDecide
          busy={false}
          encrypted
          resolution={{ outcome: "approved", resolvedBy: "我", resolvedAt: "2026-12-19T10:12:00.000Z" }}
          onDecide={() => {}}
        />,
      ));
      const card = host.querySelector<HTMLElement>('[data-stream-kind="decision-receipt"]');
      expect(card?.dataset.decisionOutcome).toBe("approved");
      expect(card?.textContent).toContain("林小满 已获准加入房间");
      expect(card?.textContent).toContain("已同意");
      expect(card?.textContent).toContain("我 处理");
      expect(card?.querySelector(".wb-decision-card__actions")).toBeNull();
      expect(card?.querySelectorAll("[style]")).toHaveLength(0);

      const toggle = card?.querySelector<HTMLButtonElement>(".wb-decision-card__details-toggle");
      expect(toggle?.getAttribute("aria-expanded")).toBe("false");
      act(() => toggle?.click());
      expect(toggle?.getAttribute("aria-expanded")).toBe("true");
      expect(card?.querySelector(".wb-decision-card__details")?.textContent).toContain("房主设备完成确认前");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("renders denied and expired receipt states cleanly without action buttons", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(
        <InlineDecisionCard
          request={request({ displayName: "阿明" })}
          canDecide
          busy={false}
          encrypted={false}
          resolution={{ outcome: "denied", note: "暂时不对外开放" }}
          onDecide={() => {}}
        />,
      ));
      expect(host.querySelector('[data-decision-outcome="denied"]')?.textContent).toContain("阿明 的申请已拒绝，未进入房间");
      expect(host.textContent).toContain("已拒绝");
      expect(host.textContent).toContain("暂时不对外开放");
      expect(host.querySelector(".wb-decision-card__actions")).toBeNull();

      act(() => root.render(
        <InlineDecisionCard
          request={request({ displayName: "阿明" })}
          canDecide
          busy={false}
          encrypted={false}
          resolution={{ outcome: "expired" }}
          onDecide={() => {}}
        />,
      ));
      expect(host.querySelector('[data-decision-outcome="expired"]')?.textContent).toContain("阿明 的申请已过期");
      expect(host.textContent).toContain("已过期");
      expect(host.textContent).toContain("请重新发送邀请链接");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("renders an approved cloud assistant receipt with seat language", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(
        <InlineDecisionCard
          request={request({ kind: "agent", displayName: "小助手" })}
          canDecide
          busy={false}
          encrypted
          resolution={{ outcome: "approved" }}
          onDecide={() => {}}
        />,
      ));
      expect(host.textContent).toContain("小助手 已获得助手席位");
      expect(host.textContent).toContain("已保留记录");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("prioritizes syncing feedback over a receipt while still entering the encrypted room", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(
        <InlineDecisionCard
          request={request({ displayName: "林小满" })}
          canDecide
          busy={false}
          encrypted
          syncingName="林小满"
          resolution={{ outcome: "approved" }}
          onDecide={() => {}}
        />,
      ));
      expect(host.querySelector('[data-stream-kind="decision"]')).not.toBeNull();
      expect(host.textContent).toContain("正在让对方进入加密房间…");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("scrubs engineering jargon from applicant names inside decision cards", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(
        <InlineDecisionCard
          request={request({ displayName: "Muse XMTP webhook" })}
          canDecide
          busy={false}
          encrypted
          onDecide={() => {}}
        />,
      ));
      expect(host.textContent).not.toMatch(/XMTP|webhook/iu);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("keeps zero inline styles across pending, syncing, approved, denied and expired states", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const states = [
      { syncingName: undefined, resolution: undefined },
      { syncingName: "林小满", resolution: undefined },
      { syncingName: undefined, resolution: { outcome: "approved" as const } },
      { syncingName: undefined, resolution: { outcome: "denied" as const } },
      { syncingName: undefined, resolution: { outcome: "expired" as const } },
    ];
    try {
      for (const state of states) {
        act(() => root.render(
          <InlineDecisionCard
            request={request()}
            canDecide
            busy={false}
            encrypted
            syncingName={state.syncingName}
            resolution={state.resolution}
            onDecide={() => {}}
          />,
        ));
        expect(host.querySelectorAll("[style]")).toHaveLength(0);
      }
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("disables approve and reject controls while busy so double-click cannot submit twice", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onDecide = vi.fn();
    try {
      act(() => root.render(
        <InlineDecisionCard request={request()} canDecide busy encrypted={false} onDecide={onDecide} />,
      ));
      const approve = host.querySelector<HTMLButtonElement>('[aria-label="同意林小满加入"]');
      const reject = host.querySelector<HTMLButtonElement>('[aria-label="拒绝林小满加入"]');
      expect(approve?.disabled).toBe(true);
      expect(reject?.disabled).toBe(true);
      act(() => {
        approve?.click();
        reject?.click();
      });
      expect(onDecide).not.toHaveBeenCalled();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("applies distinct semantic outcome classes for approved, denied and expired receipts", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      for (const outcome of ["approved", "denied", "expired"] as const) {
        act(() => root.render(
          <InlineDecisionCard
            request={request()}
            canDecide
            busy={false}
            encrypted={false}
            resolution={{ outcome }}
            onDecide={() => {}}
          />,
        ));
        expect(host.querySelector(`.wb-decision-card--${outcome}`)).not.toBeNull();
        expect(host.querySelector(`.wb-decision-card__outcome-pill--${outcome}`)).not.toBeNull();
      }
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});
