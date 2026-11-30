// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AttentionDecisionState, AttentionItemVm } from "../../lib/domain/attentionQueue";
import { AttentionStrip } from "./AttentionStrip";

async function textSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read text source ${path}`);
  return source;
}

function item(index: number, kind: AttentionItemVm["kind"] = "approval"): AttentionItemVm {
  const base = {
    id: `${kind}-${index}`,
    roomId: `room ${index}`,
    roomName: `房间 ${index}`,
    title: kind === "blocked" ? `「房间 ${index}」里的Muse卡住了` : `林小满想进入「房间 ${index}」`,
    detail: "通过邀请链接 · 等你决定",
    createdAt: null,
    priority: kind === "approval" ? 0 : kind === "blocked" ? 1 : 2,
    href: `/rooms/room%20${index}?panel=members`,
  };
  if (kind === "approval") return { ...base, kind, primaryLabel: "去拍板", redemptionId: `redemption-${index}` };
  if (kind === "blocked") return { ...base, kind, primaryLabel: "看看" };
  return { ...base, kind, primaryLabel: "去验收" };
}

describe("AttentionStrip", () => {
  let host: HTMLDivElement;
  let root: Root;
  let onHighlight: (itemId: string) => void;
  let onDecide: (item: Extract<AttentionItemVm, { kind: "approval" }>, decision: "approve" | "deny") => void;
  let onSnooze: (item: AttentionItemVm) => void;
  let onRestoreSnoozed: (item: AttentionItemVm) => void;
  let onUndo: () => void;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    onHighlight = vi.fn<(itemId: string) => void>();
    onDecide = vi.fn<(item: Extract<AttentionItemVm, { kind: "approval" }>, decision: "approve" | "deny") => void>();
    onSnooze = vi.fn<(item: AttentionItemVm) => void>();
    onRestoreSnoozed = vi.fn<(item: AttentionItemVm) => void>();
    onUndo = vi.fn<() => void>();
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  async function render(
    items: AttentionItemVm[],
    options: {
      snoozedItems?: AttentionItemVm[];
      highlightedItemId?: string | null;
      decisionStates?: ReadonlyMap<string, AttentionDecisionState>;
      undoLabel?: string | null;
    } = {},
  ) {
    await act(async () => {
      root.render(
        <MemoryRouter>
          <AttentionStrip
            items={items}
            snoozedItems={options.snoozedItems}
            highlightedItemId={options.highlightedItemId ?? null}
            decisionStates={options.decisionStates}
            undoLabel={options.undoLabel}
            onHighlight={onHighlight}
            onDecide={onDecide}
            onSnooze={onSnooze}
            onRestoreSnoozed={onRestoreSnoozed}
            onUndo={onUndo}
          />
        </MemoryRouter>,
      );
    });
  }

  it("disappears completely when nothing needs attention", async () => {
    await render([]);

    expect(host.querySelector(".wb-attention")).toBeNull();
    expect(host.textContent).toBe("");
  });

  it("renders in-place approval decisions, a room entry, and plain-language keyboard hints", async () => {
    await render([item(1)], { highlightedItemId: "approval-1" });

    const strip = host.querySelector(".wb-attention");
    expect(strip?.textContent).toContain("林小满想进入「房间 1」");
    expect(strip?.textContent).toContain("J/K");
    expect(strip?.textContent).toContain("Enter");
    expect(strip?.textContent).toContain("同意");
    expect(strip?.textContent).toContain("拒绝");
    const roomLink = strip?.querySelector<HTMLAnchorElement>(".wb-attention__action");
    expect(roomLink?.textContent).toContain("进房看");
    expect(roomLink?.getAttribute("href")).toBe("/rooms/room%201?panel=members");
    expect(strip?.querySelector(".wb-attention__item--active")).not.toBeNull();
    expect(strip?.textContent).not.toMatch(/XMTP|payload|token|hash|RPC|WebSocket|智能体/u);
  });

  it("keeps every active item reachable instead of hiding overflow behind a count", async () => {
    await render(Array.from({ length: 7 }, (_, index) => item(index + 1)));

    expect(host.querySelectorAll(".wb-attention__item")).toHaveLength(7);
    expect(host.querySelector(".wb-attention__more")).toBeNull();
  });

  it("hides desktop keyboard hints on small or touch screens without removing them from desktop markup", async () => {
    await render([item(1)]);

    expect(host.querySelector(".wb-attention__keys")).not.toBeNull();
    const css = await textSource("./AttentionStrip.css");
    const media = /@media\s+\(max-width:\s*767px\),\s*\(hover:\s*none\)\s*\{(?<body>[\s\S]*?)\n\}/u.exec(css)?.groups?.body;
    expect(media).toContain(".wb-rooms-page .wb-attention__keys");
    expect(media).toMatch(/display:\s*none/u);
  });

  it("offers quiet snoozing for blocked and review items without offering it on approvals", async () => {
    await render([item(1), item(2, "blocked"), item(3, "needsReview")]);

    const rows = [...host.querySelectorAll(".wb-attention__item")];
    expect(rows[0].textContent).not.toContain("稍后");
    expect(rows[1].textContent).toContain("看看");
    expect(rows[1].textContent).toContain("稍后");
    expect(rows[2].textContent).toContain("去验收");
    expect(rows[2].textContent).toContain("稍后");
  });

  it("shows the five-second undo buffer and routes clicks to the owner callbacks", async () => {
    const approval = item(1);
    await render([approval], {
      decisionStates: new Map([[approval.id, { status: "waiting", decision: "approve" }]]),
      undoLabel: "已选好「同意」· 5 秒内可撤销",
    });

    expect(host.textContent).toContain("已选好「同意」· 5 秒内可撤销");
    const undoButtons = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .filter((button) => button.textContent?.includes("撤销"));
    expect(undoButtons.length).toBeGreaterThan(0);
    await act(async () => undoButtons[0].click());
    expect(onUndo).toHaveBeenCalledTimes(1);
  });

  it("lists snoozed items quietly and restores one in place", async () => {
    const blocked = item(1, "blocked");
    await render([], { snoozedItems: [blocked] });

    expect(host.querySelector(".wb-attention")).toBeNull();
    expect(host.textContent).not.toContain("等你处理");
    expect(host.textContent).toContain("稍后提醒 1 件");
    const details = host.querySelector<HTMLDetailsElement>(".wb-attention__snoozed");
    if (!details) throw new Error("missing snoozed details");
    details.open = true;
    const restore = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "恢复");
    if (!restore) throw new Error("missing restore button");
    await act(async () => restore.click());
    expect(onRestoreSnoozed).toHaveBeenCalledWith(blocked);
  });
});
