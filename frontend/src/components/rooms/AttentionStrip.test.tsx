// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AttentionItemVm } from "../../lib/domain/attentionQueue";
import { AttentionStrip } from "./AttentionStrip";

function item(index: number, kind: AttentionItemVm["kind"] = "approval"): AttentionItemVm {
  const labels = {
    approval: "去拍板",
    blocked: "看看",
    needsReview: "去验收",
  } as const;
  return {
    id: `${kind}-${index}`,
    kind,
    roomId: `room ${index}`,
    roomName: `房间 ${index}`,
    title: kind === "blocked" ? `「房间 ${index}」里的Muse卡住了` : `林小满想进入「房间 ${index}」`,
    detail: "通过邀请链接 · 等你决定",
    createdAt: null,
    priority: kind === "approval" ? 0 : kind === "blocked" ? 1 : 2,
    href: `/rooms/room%20${index}?panel=members`,
    primaryLabel: labels[kind],
  };
}

describe("AttentionStrip", () => {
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

  async function render(items: AttentionItemVm[]) {
    await act(async () => {
      root.render(
        <MemoryRouter>
          <AttentionStrip items={items} />
        </MemoryRouter>,
      );
    });
  }

  it("disappears completely when nothing needs attention", async () => {
    await render([]);

    expect(host.querySelector(".wb-attention")).toBeNull();
    expect(host.textContent).toBe("");
  });

  it("renders plain-language actions and encoded room destinations", async () => {
    await render([item(1)]);

    const strip = host.querySelector(".wb-attention");
    expect(strip?.textContent).toContain("等你处理");
    expect(strip?.textContent).toContain("林小满想进入「房间 1」");
    const action = strip?.querySelector<HTMLAnchorElement>(".wb-attention__action");
    expect(action?.textContent).toContain("去拍板");
    expect(action?.getAttribute("href")).toBe("/rooms/room%201?panel=members");
    expect(action?.className).toContain("ui-button--sm");
    expect(strip?.textContent).not.toMatch(/XMTP|payload|token|hash|RPC|WebSocket|智能体/u);
  });

  it("shows at most five items and folds the rest into a quiet count", async () => {
    await render(Array.from({ length: 7 }, (_, index) => item(index + 1)));

    expect(host.querySelectorAll(".wb-attention__item")).toHaveLength(5);
    expect(host.querySelector(".wb-attention__more")?.textContent).toBe("还有 2 件");
  });

  it("uses the review and blocked labels without turning working work into queue noise", async () => {
    await render([item(1, "blocked"), item(2, "needsReview")]);

    const actions = [...host.querySelectorAll(".wb-attention__action")].map((node) => node.textContent);
    expect(actions[0]).toContain("看看");
    expect(actions[1]).toContain("去验收");
  });
});
