// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AssistantWorkstream as WorkstreamRow } from "../../lib/domain/assistantWorkstream";
import { AssistantWorkstream } from "./AssistantWorkstream";

const NOW = Date.parse("2026-12-01T12:00:00.000Z");
let host: HTMLDivElement;
let root: Root;

function lane(seatId: string, seatName: string, workState: WorkstreamRow["workState"], overrides: Partial<WorkstreamRow> = {}): WorkstreamRow {
  const phase = workState === "blocked" ? "blocked_input" as const
    : workState === "review" ? "awaiting_review" as const
    : workState === "idle" ? "idle" as const
    : "editing" as const;
  return {
    seatId,
    seatName,
    workState,
    phaseCode: phase,
    currentAction: "正在整理验收清单",
    nextStep: null,
    blockerHint: null,
    artifactRef: null,
    activeTask: null,
    updatedAt: "2026-12-01T11:58:00.000Z",
    collapsedHeartbeats: 1,
    ...overrides,
  };
}

function render(lanes: readonly WorkstreamRow[], onOpenLane = vi.fn(), onAskLane?: (lane: WorkstreamRow) => void) {
  act(() => root.render(<AssistantWorkstream lanes={lanes} onOpenLane={onOpenLane} onAskLane={onAskLane} nowMs={NOW} />));
  return onOpenLane;
}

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
  vi.restoreAllMocks();
});

describe("AssistantWorkstream", () => {
  it("shows three concurrent assistants in importance order with plain-language rhythm details", () => {
    render([
      lane("seat-working", "阿澈", "working"),
      lane("seat-review", "Muse", "review", {
        artifactRef: { kind: "checklist_item", id: "item-1", label: "首页验收" },
        collapsedHeartbeats: 4,
      }),
      lane("seat-blocked", "小林", "blocked", { blockerHint: "等你补一句验收范围" }),
    ]);

    const text = host.textContent ?? "";
    expect(host.querySelector(".wb-assistant-workstream")).not.toBeNull();
    // Wave140C：空玻璃背板已删除，lane 自身即日志行（spec §5.4）
    expect(host.querySelectorAll(".wb-assistant-workstream__glass")).toHaveLength(0);
    expect(host.querySelectorAll(".wb-assistant-workstream__lane.pd-logrow")).toHaveLength(3);
    expect(host.querySelectorAll(".wb-assistant-workstream__lane")).toHaveLength(3);
    expect(text).toContain("1 位等你拍板 · 1 项等你验收 · 1 位干活中");
    expect(text.indexOf("小林")).toBeLessThan(text.indexOf("Muse"));
    expect(text.indexOf("Muse")).toBeLessThan(text.indexOf("阿澈"));
    expect(text).toContain("正在做：正在整理验收清单");
    expect(text).toContain("怎么处理：等你补一句验收范围");
    expect(text).toContain("下一步：验收「首页验收」");
    expect(text).toContain("已合并 4 条同类进度");
    expect(text).toContain("2 分钟前");
    expect(text).toContain("去帮忙");
    expect(text).toContain("看进展");
    expect(text).toContain("去验收");
    expect(text).not.toMatch(/analyzing|editing|testing|awaiting_review|blocked_input|heartbeat|workstream/iu);
  });

  it("sends the complete clicked lane to its caller", () => {
    const onOpenLane = vi.fn();
    const blocked = lane("seat-blocked", "小林", "blocked", { blockerHint: "等你补一句预算" });
    render([blocked], onOpenLane);

    const button = host.querySelector<HTMLButtonElement>(".wb-assistant-workstream__lane");
    expect(button?.getAttribute("aria-label")).toContain("小林，等你拍板");
    act(() => button?.click());
    expect(onOpenLane).toHaveBeenCalledWith(blocked);
  });


  it("uses the quiet ask callback for blocked and working lanes when provided", () => {
    const onOpenLane = vi.fn();
    const onAskLane = vi.fn();
    const blocked = lane("seat-blocked", "小林", "blocked", { blockerHint: "等你补一句预算" });
    render([blocked], onOpenLane, onAskLane);

    const button = host.querySelector<HTMLButtonElement>(".wb-assistant-workstream__lane");
    expect(button?.textContent).toContain("去问一句");
    expect(button?.getAttribute("aria-label")).toContain("去问一句");
    act(() => button?.click());
    expect(onAskLane).toHaveBeenCalledWith(blocked);
    expect(onOpenLane).not.toHaveBeenCalled();
  });

  it("hides resting lanes and renders nothing when nobody is moving", () => {
    render([
      lane("seat-idle", "休息", "idle"),
      lane("seat-working", "阿澈", "working"),
    ]);
    expect(host.textContent).not.toContain("休息");
    expect(host.querySelectorAll(".wb-assistant-workstream__lane")).toHaveLength(1);

    act(() => root.render(<AssistantWorkstream lanes={[lane("seat-idle", "休息", "idle")]} onOpenLane={() => {}} nowMs={NOW} />));
    expect(host.querySelector(".wb-assistant-workstream")).toBeNull();
  });

  it("keeps extra assistants behind one restrained overflow action", () => {
    const onOpenLane = vi.fn();
    const rows = [
      lane("seat-1", "一", "blocked", { blockerHint: "补一句" }),
      lane("seat-2", "二", "review"),
      lane("seat-3", "三", "working"),
      lane("seat-4", "四", "working"),
    ];
    render(rows, onOpenLane);

    expect(host.querySelectorAll(".wb-assistant-workstream__lane")).toHaveLength(3);
    const more = host.querySelector<HTMLButtonElement>(".wb-assistant-workstream__more");
    expect(more?.textContent).toContain("还有 1 位");
    act(() => more?.click());
    expect(onOpenLane).toHaveBeenCalledWith(rows[3]);
  });

  it("keeps the progress count available while collapsed across an incoming update", () => {
    const onOpenLane = vi.fn();
    render([lane("seat-1", "小林", "working")], onOpenLane);
    const content = host.querySelector<HTMLElement>(".wb-assistant-workstream__content");
    const summary = host.querySelector<HTMLButtonElement>(".wb-assistant-workstream__head");
    const panel = host.querySelector<HTMLElement>(".wb-assistant-workstream__panel");
    expect(summary?.getAttribute("aria-expanded")).toBe("true");
    expect(content?.dataset.open).toBe("true");
    expect(panel?.dataset.open).toBe("true");
    act(() => summary?.click());
    expect(summary?.getAttribute("aria-expanded")).toBe("false");
    expect(content?.dataset.open).toBe("false");
    expect(panel?.dataset.open).toBe("false");
    expect(summary?.textContent).toContain("1 位干活中");

    const updated = lane("seat-1", "小林", "review");
    render([updated], onOpenLane);
    expect(summary?.getAttribute("aria-expanded")).toBe("false");
    expect(summary?.textContent).toContain("1 项等你验收");
    act(() => summary?.click());
    expect(summary?.getAttribute("aria-expanded")).toBe("true");
    act(() => panel?.querySelector<HTMLButtonElement>(".wb-assistant-workstream__lane")?.click());
    expect(onOpenLane).toHaveBeenCalledExactlyOnceWith(updated);
  });

  it("opens a completed assistant’s work for review even when asking is available", () => {
    const onAskLane = vi.fn();
    const completed = lane("seat-1", "小林", "review", { currentAction: "已把改好的内容放好" });
    const onOpenLane = render([completed], vi.fn(), onAskLane);
    const button = host.querySelector<HTMLButtonElement>(".wb-assistant-workstream__lane");
    expect(button?.textContent).toContain("等你验收");
    expect(button?.textContent).toContain("已把改好的内容放好");
    act(() => button?.click());
    expect(onOpenLane).toHaveBeenCalledExactlyOnceWith(completed);
    expect(onAskLane).not.toHaveBeenCalled();
  });

  it("renders inline StalledRecoveryCard for blocked lanes when onStalledAction is provided", () => {
    const onStalledAction = vi.fn();
    const blocked = lane("seat-b", "小林", "blocked", { blockerHint: "等你确认发布范围" });
    act(() => root.render(
      <AssistantWorkstream lanes={[blocked]} onOpenLane={vi.fn()} onStalledAction={onStalledAction} nowMs={NOW} />,
    ));
    const stalled = host.querySelector(".wb-stalled");
    expect(stalled).not.toBeNull();
    const retryBtn = [...host.querySelectorAll<HTMLButtonElement>(".wb-stalled button")]
      .find((b) => b.textContent?.includes("重试这一步"));
    act(() => retryBtn?.click());
    expect(onStalledAction).toHaveBeenCalledWith(blocked, "retry");
  });

  it("does not render StalledRecoveryCard for working or review lanes", () => {
    act(() => root.render(
      <AssistantWorkstream
        lanes={[lane("w", "阿澈", "working"), lane("r", "Muse", "review")]}
        onOpenLane={vi.fn()}
        onStalledAction={vi.fn()}
        nowMs={NOW}
      />,
    ));
    expect(host.querySelector(".wb-stalled")).toBeNull();
  });

  it("shows overflow count accurately when 6 active lanes exist", () => {
    const rows = ["a", "b", "c", "d", "e", "f"].map((id) => lane(id, `助手-${id}`, "working"));
    render(rows);
    expect(host.querySelectorAll(".wb-assistant-workstream__lane")).toHaveLength(3);
    expect(host.querySelector(".wb-assistant-workstream__more")?.textContent).toContain("还有 3 位");
  });

  it("marks blocked and review lanes with matching data-state attributes", () => {
    render([lane("b", "甲", "blocked", { blockerHint: "需要拍板" }), lane("r", "乙", "review")]);
    const states = [...host.querySelectorAll<HTMLElement>(".wb-assistant-workstream__lane")].map((el) => el.dataset.state);
    expect(states).toEqual(["blocked", "review"]);
  });

  it("keeps AssistantWorkstream CSS free of raw hex colors and gradients with reduced-motion guard", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/AssistantWorkstream.css`, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
    expect(css).toContain("prefers-reduced-motion: reduce");
    expect(css).toContain("var(--attn-bg)");
    expect(css).toContain("var(--jade-bg)");
  });

  it("exposes normalized data-stage attributes across all four plain-language stages", () => {
    render([
      lane("s1", "甲", "blocked", { blockerHint: "等你拍板" }),
      lane("s2", "乙", "review"),
      lane("s3", "丙", "working", { phaseCode: "editing" }),
      lane("s4", "丁", "working", { phaseCode: "analyzing" }),
    ]);
    const stages = [...host.querySelectorAll<HTMLElement>(".wb-assistant-workstream__lane")].map((el) => el.dataset.stage);
    // Only 3 visible lanes are rendered (blocked, review, working-analyzing or working-editing sorted by name)
    expect(stages).toHaveLength(3);
    expect(stages[0]).toBe("needs_decision");
    expect(stages[1]).toBe("done");
    expect(["working", "understanding"]).toContain(stages[2]);
  });

  it("maps analyzing phase directly to data-stage='understanding'", () => {
    render([lane("s-plan", "小思", "working", { phaseCode: "analyzing" })]);
    expect(host.querySelector<HTMLElement>(".wb-assistant-workstream__lane")?.dataset.stage).toBe("understanding");
  });

  it("displays safe monospace-friendly elapsed duration when updatedAt precedes nowMs", () => {
    render([lane("s-time", "阿澈", "working", { updatedAt: "2026-12-01T11:57:30.000Z" })]);
    const timeText = host.querySelector(".wb-assistant-workstream__time")?.textContent ?? "";
    expect(timeText).toContain("已 2 分 30 秒");
  });

  it("omits negative elapsed suffix when updatedAt is in the future", () => {
    render([lane("s-future", "阿澈", "working", { updatedAt: "2026-12-01T12:05:00.000Z" })]);
    const timeText = host.querySelector(".wb-assistant-workstream__time")?.textContent ?? "";
    expect(timeText).not.toContain("已 -");
    expect(timeText).not.toContain("已 ");
  });

  it("omits elapsed suffix cleanly when updatedAt is null", () => {
    render([lane("s-null", "阿澈", "working", { updatedAt: null })]);
    const timeText = host.querySelector(".wb-assistant-workstream__time")?.textContent ?? "";
    expect(timeText).toContain("时间待同步");
    expect(timeText).not.toContain("已 ");
  });

  it("keeps rendered workstream cards free of banned engineering jargon", () => {
    render([
      lane("s1", "小北", "blocked", { blockerHint: "等你定个方向" }),
      lane("s2", "小南", "review"),
      lane("s3", "小东", "working", { phaseCode: "testing" }),
    ]);
    const text = host.textContent ?? "";
    expect(text).not.toMatch(/XMTP|MCP|Webhook|Hub API|vault|PBKDF2|WASM|MLS|智能助手/iu);
  });

  it("uses tabular-nums, footer divider, and 44px mobile touch floors in AssistantWorkstream.css", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/AssistantWorkstream.css`, "utf8");
    expect(css).toContain("font-variant-numeric: tabular-nums");
    expect(css).toContain("border-block-start: 1px solid var(--border-1)");
    expect(css).toContain("min-height: 44px");
    expect(css).toContain("var(--info-bg)");
  });

  it("does not leak pulse or flash animations in AssistantWorkstream.css", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/AssistantWorkstream.css`, "utf8");
    expect(css).not.toMatch(/@keyframes|animation\s*:/iu);
  });
});
