// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AttentionItemVm } from "../../lib/domain/attentionQueue";
import { HomeAttention, HomeTriagePulse } from "./HomeAttention";
import { HomeSnoozeUndoBar } from "./HomeSnoozeUndoBar";
import { HomeStartCard } from "./HomeStartCard";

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

  it.each([
    ["blocked", "等你拍板"],
    ["needsReview", "等你验收"],
  ] as const)("shows %s in the queue with a direct reminder action", async (kind, statusLabel) => {
    const base = approvalItem("one", "准备会议纪要");
    const item: AttentionItemVm = kind === "blocked"
      ? { ...base, kind, primaryLabel: "看看" }
      : { ...base, kind, primaryLabel: "去验收" };
    const onSnooze = vi.fn();
    const onHighlight = vi.fn();
    await act(async () => root.render(
      <MemoryRouter><HomeAttention
        items={[item]}
        snoozedItems={[]}
        highlightedItemId={null}
        onHighlight={onHighlight}
        onDecide={vi.fn()}
        onSnooze={onSnooze}
        onRestoreSnoozed={vi.fn()}
        onRestoreAllSnoozed={vi.fn()}
        onUndo={vi.fn()}
      /></MemoryRouter>,
    ));
    const row = host.querySelector(".wb-attention__row");
    expect(row?.textContent).toContain(statusLabel);
    const action = row?.querySelector<HTMLButtonElement>(".wb-attention__snooze");
    action?.focus();
    expect(document.activeElement).toBe(action);
    await act(async () => action?.click());
    expect(onSnooze).toHaveBeenCalledExactlyOnceWith(item);
    expect(onHighlight).not.toHaveBeenCalled();
    expect(row?.querySelector(".wb-attention__expand")?.getAttribute("aria-expanded")).toBe("false");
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

  it("returns null for HomeTriagePulse when all three lanes are empty", async () => {
    await act(async () => root.render(
      <MemoryRouter>
        <HomeTriagePulse waitingCount={0} workingItems={[]} completedItems={[]} />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention-pulse")).toBeNull();
  });

  it("marks empty triage lanes with data-empty=true and active lanes with data-empty=false", async () => {
    await act(async () => root.render(
      <MemoryRouter>
        <HomeTriagePulse
          waitingCount={0}
          workingItems={[{
            id: "w1",
            roomId: "r1",
            seatId: "s1",
            name: "Codex",
            roomName: "发布冲刺",
            updatedAt: "2026-12-20T10:00:00Z",
            href: "/rooms/r1",
          }]}
          completedItems={[]}
        />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention-triage__lane--waiting")?.getAttribute("data-empty")).toBe("true");
    expect(host.querySelector(".wb-attention-triage__lane--working")?.getAttribute("data-empty")).toBe("false");
    expect(host.querySelector(".wb-attention-triage__lane--done")?.getAttribute("data-empty")).toBe("true");
  });

  it("caps working and recent activity lanes to at most two rendered rows each", async () => {
    const working = [1, 2, 3].map((n) => ({
      id: `w${n}`,
      roomId: `r${n}`,
      seatId: `s${n}`,
      name: `助手${n}`,
      roomName: `房间${n}`,
      updatedAt: "2026-12-20T10:00:00Z",
      href: `/rooms/r${n}`,
    }));
    const completed = [1, 2, 3].map((n) => ({
      id: `c${n}`,
      roomId: `c${n}`,
      roomName: `动态房${n}`,
      actorName: "Codex",
      text: `完成事项 ${n}`,
      createdAt: "2026-12-20T10:00:00Z",
      href: `/rooms/c${n}?panel=activity`,
    }));
    await act(async () => root.render(
      <MemoryRouter>
        <HomeTriagePulse waitingCount={2} waitingTitle="等你确认发布" workingItems={working} completedItems={completed} />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention-triage__lane--waiting")?.getAttribute("data-empty")).toBe("false");
    expect(host.querySelectorAll(".wb-attention-triage__lane--working li")).toHaveLength(2);
    expect(host.querySelectorAll(".wb-attention-triage__lane--done li")).toHaveLength(2);
  });

  it("truncates overly long waiting titles and activity summaries inside triage pulse", async () => {
    await act(async () => root.render(
      <MemoryRouter>
        <HomeTriagePulse
          waitingCount={1}
          waitingTitle={"超长待拍板标题".repeat(20)}
          completedItems={[{
            id: "c-long",
            roomId: "d1",
            roomName: "设计评审",
            actorName: "Gemini",
            text: "超长动态摘要".repeat(20),
            createdAt: "2026-12-20T10:00:00Z",
            href: "/rooms/d1?panel=activity",
          }]}
        />
      </MemoryRouter>,
    ));
    const waitingCopy = host.querySelector(".wb-attention-triage__lane--waiting p")?.textContent ?? "";
    const doneCopy = host.querySelector(".wb-attention-triage__lane--done li span")?.textContent ?? "";
    expect(waitingCopy.endsWith("…")).toBe(true);
    expect(doneCopy.endsWith("…")).toBe(true);
  });

  it("hides batch toggle when fewer than two items exist and shows it for two or more", async () => {
    const props = {
      snoozedItems: [] as AttentionItemVm[],
      highlightedItemId: null,
      onHighlight: vi.fn(),
      onDecide: vi.fn(),
      onSnooze: vi.fn(),
      onRestoreSnoozed: vi.fn(),
      onRestoreAllSnoozed: vi.fn(),
      onUndo: vi.fn(),
    };
    await act(async () => root.render(
      <MemoryRouter><HomeAttention {...props} items={[approvalItem("only-one", "单个申请")]} /></MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention__batch-toggle")).toBeNull();

    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention {...props} items={[approvalItem("a1", "申请一"), approvalItem("a2", "申请二")]} />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention__batch-toggle")).not.toBeNull();
  });

  it("shows semantic review tone chip for needsReview and attention tone for approval/blocked", async () => {
    const base = approvalItem("base", "待办");
    const items: AttentionItemVm[] = [
      base,
      { ...base, id: "blk", kind: "blocked", primaryLabel: "看看" },
      { ...base, id: "rev", kind: "needsReview", primaryLabel: "去验收" },
    ];
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={items}
          snoozedItems={[]}
          highlightedItemId="rev"
          onHighlight={vi.fn()}
          onDecide={vi.fn()}
          onSnooze={vi.fn()}
          onRestoreSnoozed={vi.fn()}
          onRestoreAllSnoozed={vi.fn()}
          onUndo={vi.fn()}
        />
      </MemoryRouter>,
    ));
    const chips = [...host.querySelectorAll(".wb-attention__kind-chip")].map((el) => el.getAttribute("data-tone"));
    expect(chips).toEqual(["attention", "attention", "review"]);
    expect(host.querySelector('[data-attention-item-id="rev"]')?.classList.contains("wb-attention__item--active")).toBe(true);
  });

  it("opens and closes the snoozed shelf and restores single or all snoozed items", async () => {
    const snoozed = approvalItem("sn-1", "稍后提醒事项");
    const onRestoreSnoozed = vi.fn();
    const onRestoreAllSnoozed = vi.fn();
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[]}
          snoozedItems={[snoozed]}
          highlightedItemId={null}
          onHighlight={vi.fn()}
          onDecide={vi.fn()}
          onSnooze={vi.fn()}
          onRestoreSnoozed={onRestoreSnoozed}
          onRestoreAllSnoozed={onRestoreAllSnoozed}
          onUndo={vi.fn()}
        />
      </MemoryRouter>,
    ));
    const capsule = host.querySelector<HTMLButtonElement>(".wb-attention__snooze-capsule")!;
    expect(capsule.getAttribute("aria-expanded")).toBe("false");
    await act(async () => capsule.click());
    expect(capsule.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector("#home-snoozed-list")?.textContent).toContain("稍后提醒事项");

    const buttons = [...host.querySelectorAll<HTMLButtonElement>("#home-snoozed-list button")];
    const restoreAll = buttons.find((btn) => btn.textContent?.includes("恢复全部"));
    const restoreOne = buttons.find((btn) => btn.textContent?.trim() === "恢复");
    await act(async () => restoreOne?.click());
    await act(async () => restoreAll?.click());
    expect(onRestoreSnoozed).toHaveBeenCalledExactlyOnceWith(snoozed);
    expect(onRestoreAllSnoozed).toHaveBeenCalledTimes(1);
  });

  it("triggers approve and deny callbacks for an expanded approval item", async () => {
    const item = approvalItem("ap-decide", "陈一然想进入「产品评审」");
    const onDecide = vi.fn();
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[item]}
          snoozedItems={[]}
          highlightedItemId={null}
          onHighlight={vi.fn()}
          onDecide={onDecide}
          onSnooze={vi.fn()}
          onRestoreSnoozed={vi.fn()}
          onRestoreAllSnoozed={vi.fn()}
          onUndo={vi.fn()}
        />
      </MemoryRouter>,
    ));
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__expand")?.click());
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__decide--approve")?.click());
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__decide--deny")?.click());
    expect(onDecide).toHaveBeenNthCalledWith(1, item, "approve");
    expect(onDecide).toHaveBeenNthCalledWith(2, item, "deny");
  });

  it("returns null for HomeAttention when both active and snoozed lists are empty", async () => {
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[]}
          snoozedItems={[]}
          highlightedItemId={null}
          onHighlight={vi.fn()}
          onDecide={vi.fn()}
          onSnooze={vi.fn()}
          onRestoreSnoozed={vi.fn()}
          onRestoreAllSnoozed={vi.fn()}
          onUndo={vi.fn()}
        />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-attention")).toBeNull();
  });

  it("shows waiting undo bar with countdown label and triggers onUndo on HomeSnoozeUndoBar", async () => {
    const onUndo = vi.fn();
    await act(async () => root.render(
      <HomeSnoozeUndoBar
        undo={{ batchId: "b1", action: "snooze", count: 2, startedAtMs: 10_000 }}
        nowMs={12_000}
        onUndo={onUndo}
      />,
    ));
    const bar = host.querySelector(".wb-home-snooze-undo");
    expect(bar?.getAttribute("data-undo-action")).toBe("snooze");
    expect(bar?.textContent).toContain("已暂缓 2 条提醒");
    expect(host.querySelector(".wb-home-snooze-undo__countdown")?.textContent).toBe("3 秒内可撤销");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-home-triage-dock__undo button")?.click());
    expect(onUndo).toHaveBeenCalledTimes(1);
  });

  it("hides HomeSnoozeUndoBar when neither undo nor selection is active", async () => {
    await act(async () => root.render(<HomeSnoozeUndoBar undo={null} selection={null} onUndo={vi.fn()} />));
    expect(host.querySelector(".wb-home-snooze-undo")).toBeNull();
  });

  it("disables batch approval buttons when selected items are only deferrable", async () => {
    const onBatchAction = vi.fn();
    await act(async () => root.render(
      <HomeSnoozeUndoBar
        undo={null}
        selection={{
          selectedCount: 2,
          approvalCount: 0,
          deferrableCount: 2,
          breakdown: "2 条可稍后",
          consequence: "稍后会先从首页收起。",
        }}
        onUndo={vi.fn()}
        onBatchAction={onBatchAction}
        onExitSelection={vi.fn()}
      />,
    ));
    const buttons = [...host.querySelectorAll<HTMLButtonElement>(".wb-home-triage-dock__actions button")];
    const snoozeBtn = buttons.find((b) => b.textContent?.includes("稍后"));
    const approveBtn = buttons.find((b) => b.textContent?.includes("同意"));
    const denyBtn = buttons.find((b) => b.textContent?.includes("拒绝"));
    expect(snoozeBtn?.disabled).toBe(false);
    expect(approveBtn?.disabled).toBe(true);
    expect(denyBtn?.disabled).toBe(true);
    await act(async () => snoozeBtn?.click());
    expect(onBatchAction).toHaveBeenCalledExactlyOnceWith("snooze");
  });

  it("renders HomeStartCard step transitions cleanly and invokes create/dismiss callbacks", async () => {
    const onCreateRoom = vi.fn();
    const onDismiss = vi.fn();
    await act(async () => root.render(
      <MemoryRouter>
        <HomeStartCard roomStepDone={false} onCreateRoom={onCreateRoom} onDismiss={onDismiss} />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-home-start")?.getAttribute("data-step-state")).toBe("step1");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-home-start__action")?.click());
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-home-start__dismiss")?.click());
    expect(onCreateRoom).toHaveBeenCalledTimes(1);
    expect(onDismiss).toHaveBeenCalledTimes(1);

    await act(async () => root.render(
      <MemoryRouter>
        <HomeStartCard compact roomStepDone onCreateRoom={onCreateRoom} />
      </MemoryRouter>,
    ));
    expect(host.querySelector(".wb-home-start")?.getAttribute("data-step-state")).toBe("step2");
    expect(host.querySelector(".wb-home-start--compact")).not.toBeNull();
    expect(host.textContent).toContain("房间开好了，下一步接助手");
  });

  it("displays failed decision error alerts inline with retry buttons visible", async () => {
    const item = approvalItem("ap-fail", "林小舟想进入「产品评审」");
    const decisionStates = new Map([[item.id, { status: "failed" as const, decision: "approve" as const, message: "网络不太稳定，请再试一次。" }]]);
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[item]}
          snoozedItems={[]}
          highlightedItemId={null}
          decisionStates={decisionStates}
          onHighlight={vi.fn()}
          onDecide={vi.fn()}
          onSnooze={vi.fn()}
          onRestoreSnoozed={vi.fn()}
          onRestoreAllSnoozed={vi.fn()}
          onUndo={vi.fn()}
        />
      </MemoryRouter>,
    ));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("网络不太稳定");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__expand")?.click());
    expect(host.querySelector(".wb-attention__decide--approve")).not.toBeNull();
  });

  it("shows waiting undo state inline for single-item approval decisions", async () => {
    const item = approvalItem("ap-wait", "林小舟想进入「产品评审」");
    const decisionStates = new Map([[item.id, { status: "waiting" as const, decision: "approve" as const }]]);
    const onUndo = vi.fn();
    await act(async () => root.render(
      <MemoryRouter>
        <HomeAttention
          items={[item]}
          snoozedItems={[]}
          highlightedItemId={null}
          decisionStates={decisionStates}
          onHighlight={vi.fn()}
          onDecide={vi.fn()}
          onSnooze={vi.fn()}
          onRestoreSnoozed={vi.fn()}
          onRestoreAllSnoozed={vi.fn()}
          onUndo={onUndo}
        />
      </MemoryRouter>,
    ));
    expect(host.querySelector('[role="status"]')?.textContent).toContain("已选好「同意」· 5 秒内可撤销");
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__pending button")?.click());
    expect(onUndo).toHaveBeenCalledTimes(1);
  });

  it("collapses expanded details cleanly when selectionMode is enabled", async () => {
    const items = [approvalItem("ap-1", "申请一"), approvalItem("ap-2", "申请二")];
    const props = {
      items,
      snoozedItems: [] as AttentionItemVm[],
      highlightedItemId: null,
      onHighlight: vi.fn(),
      onDecide: vi.fn(),
      onSnooze: vi.fn(),
      onRestoreSnoozed: vi.fn(),
      onRestoreAllSnoozed: vi.fn(),
      onUndo: vi.fn(),
    };
    await act(async () => root.render(<MemoryRouter><HomeAttention {...props} selectionMode={false} /></MemoryRouter>));
    await act(async () => host.querySelector<HTMLButtonElement>(".wb-attention__expand")?.click());
    expect(host.querySelector(".wb-attention__details")).not.toBeNull();

    await act(async () => root.render(<MemoryRouter><HomeAttention {...props} selectionMode /></MemoryRouter>));
    expect(host.querySelector(".wb-attention__details")).toBeNull();
    expect(host.querySelectorAll('input[type="checkbox"]')).toHaveLength(2);
  });
});
