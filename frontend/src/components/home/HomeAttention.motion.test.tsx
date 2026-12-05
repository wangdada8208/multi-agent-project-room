// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AttentionItemVm } from "../../lib/domain/attentionQueue";
import { buildActivityRhythm } from "../motion";
import { HomeAttention } from "./HomeAttention";

function approvalItem(id: string, title: string): AttentionItemVm {
  return {
    id,
    kind: "approval",
    roomId: "room-1",
    roomName: "产品评审",
    title,
    detail: "通过邀请链接 · 等你决定",
    createdAt: "2026-12-04T12:00:00.000Z",
    priority: 0,
    href: "/rooms/room-1?panel=members",
    primaryLabel: "去拍板",
    redemptionId: `redemption-${id}`,
  };
}

describe("home attention motion interactions", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  it("expands one approval in place and collapses it again", async () => {
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[approvalItem("approval-one", "林小舟想进入「产品评审」"), approvalItem("approval-two", "陈一然想进入「产品评审」")]}
          snoozedItems={[]}
          highlightedItemId={null}
          onHighlight={() => {}}
          onDecide={() => {}}
          onSnooze={() => {}}
          onRestoreSnoozed={() => {}}
          onRestoreAllSnoozed={() => {}}
          onUndo={() => {}}
        />
      </MemoryRouter>,
    ));

    const trigger = host.querySelector<HTMLButtonElement>(".wb-attention__expand");
    expect(trigger?.getAttribute("aria-expanded")).toBe("false");
    await act(async () => trigger?.click());
    expect(trigger?.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector(".wb-attention__details")?.textContent).toContain("协作者，可以阅读和发言");
    expect(host.querySelectorAll(".wb-attention__details")).toHaveLength(1);

    const second = host.querySelectorAll<HTMLButtonElement>(".wb-attention__expand")[1];
    await act(async () => second.click());
    expect(trigger?.getAttribute("aria-expanded")).toBe("false");
    expect(second.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelectorAll(".wb-attention__details")).toHaveLength(1);
    await act(async () => second.click());
    expect(second.getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector(".wb-attention__details")).toBeNull();
  });
});

describe("activity rhythm data", () => {
  it("bins only real activity items into visible day cells and leaves missing days empty", () => {
    const nowMs = new Date("2026-12-04T12:00:00.000Z").getTime();
    const cells = buildActivityRhythm([
      { created_at: "2026-12-04T10:00:00.000Z" },
      { created_at: "2026-12-02T10:00:00.000Z" },
      { created_at: "2026-12-02T11:00:00.000Z" },
    ], { days: 7, nowMs });
    expect(cells).toHaveLength(7);
    expect(cells.map((cell) => cell.count)).toEqual([0, 0, 0, 0, 2, 0, 1]);
    expect(cells[4]?.level).toBe(2);
    expect(cells[5]?.level).toBe(0);
    expect(cells[6]?.level).toBe(1);
  });
});
