// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HomeStatusSummary } from "../../lib/domain/homeStatus";
import { HomeStatusStrip } from "./HomeStatusStrip";

function summary(overrides: Partial<HomeStatusSummary> = {}): HomeStatusSummary {
  return {
    totalRooms: 2,
    activeRooms: 1,
    assistantCount: 3,
    activeAssistantCount: 2,
    pendingAssistantCount: 0,
    pausedAssistantCount: 0,
    workingAssistantCount: 1,
    blockedAssistantCount: 1,
    needsReviewCount: 2,
    pendingApprovals: 1,
    issueEventCount: 0,
    waitingCount: 4,
    firstAttentionRoomId: "room-1",
    waitingDetail: "1 条审批 · 1 位卡住 · 2 项待验收",
    activeRoomsDetail: "24 小时内有动静",
    assistantsDetail: "2 位在协作 · 1 位正在干活",
    ...overrides,
  };
}

describe("HomeStatusStrip", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  async function render(value: HomeStatusSummary) {
    await act(async () => {
      root.render(
        <MemoryRouter>
          <HomeStatusStrip summary={value} />
        </MemoryRouter>,
      );
    });
  }

  it("disappears for a zero-room first-run account", async () => {
    await render(summary({ totalRooms: 0 }));

    expect(host.querySelector(".wb-home-status")).toBeNull();
  });

  it("keeps the overview readable in plain language with real destinations", async () => {
    await render(summary());

    const strip = host.querySelector(".wb-home-status");
    expect(strip?.textContent).toContain("等你处理");
    expect(strip?.textContent).toContain("2 件等你拍板 · 2 项等你验收");
    expect(strip?.textContent).toContain("1 位干活中 · 1 位等你拍板 · 2 项等你验收");
    expect(strip?.querySelector('a[href="/approvals"]')).not.toBeNull();
    expect(strip?.querySelector('a[href="/agents"]')).not.toBeNull();
    expect(strip?.textContent).not.toMatch(/XMTP|payload|token|hash|RPC|WebSocket|智能体/u);
  });
});
