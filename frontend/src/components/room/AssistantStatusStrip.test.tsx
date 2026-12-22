// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AssistantStatusRow } from "../../lib/domain/streamItems";
import { AssistantStatusStrip } from "./AssistantStatusStrip";
import { ROOM_COMPOSER_WRITE_EVENT } from "./roomComposerWrite";
import { ROOM_CHECKLIST_FOCUS_EVENT } from "./roomChecklistFocus";

function row(seatId: string, label: string, workState: AssistantStatusRow["workState"]): AssistantStatusRow {
  return { seatId, label, workState, updatedAt: null };
}

function stripElement(
  rows: readonly AssistantStatusRow[],
  onSelect: (row: AssistantStatusRow) => void,
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  return <QueryClientProvider client={client}><AssistantStatusStrip rows={rows} onSelect={onSelect} /></QueryClientProvider>;
}

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

function workstreamPayload() {
  const rows = [
    ["a", "小林", "blocked", "blocked_input", "等你补一句验收范围", null, 3],
    ["b", "Muse", "review", "awaiting_review", null, { kind: "checklist_item", id: "item-1", label: "首页验收" }, 4],
    ["c", "阿澈", "working", "editing", null, null, 1],
  ] as const;
  return {
    room_id: "room-1",
    count: rows.length,
    workstreams: rows.map(([seatId, seatName, workState, phaseCode, blockerHint, artifactRef, collapsed]) => ({
      seat_id: seatId,
      seat_name: seatName,
      work_state: workState,
      phase_code: phaseCode,
      current_action: "正在整理验收清单",
      next_step: null,
      blocker_hint: blockerHint,
      artifact_ref: artifactRef,
      active_task: null,
      updated_at: "2026-12-01T11:58:00.000Z",
      collapsed_heartbeats: collapsed,
    })),
  };
}

function appendRenderedAssistantMessage({ id, name, content, actor = "cloud" }: {
  id: string;
  name: string;
  content: string;
  actor?: "cloud" | "local";
}) {
  const stream = document.createElement("div");
  stream.className = "wb-stream__inner";
  const article = document.createElement("article");
  article.className = `wb-message wb-message--${actor}`;
  article.dataset.messageId = id;
  const contentBox = document.createElement("div");
  contentBox.className = "wb-message__content";
  const header = document.createElement("header");
  const strong = document.createElement("strong");
  strong.textContent = name;
  const time = document.createElement("time");
  time.setAttribute("datetime", "2026-11-29T10:02:00Z");
  header.append(strong, time);
  const markdown = document.createElement("div");
  markdown.className = "wb-markdown";
  const paragraph = document.createElement("p");
  paragraph.textContent = content;
  markdown.append(paragraph);
  contentBox.append(header, markdown);
  article.append(contentBox);
  stream.append(article);
  document.body.append(stream);
  return stream;
}

describe("AssistantStatusStrip", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows at most two assistants and one overflow count", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const rows = [row("a", "小林", "working"), row("b", "Muse", "blocked"), row("c", "Review", "needs_review")];

    try {
      act(() => root.render(stripElement(rows, () => {})));
      const text = host.textContent ?? "";
      expect(text).toContain("小林");
      expect(text).toContain("干活中");
      expect(text).toContain("Muse");
      expect(text).toContain("等你拍板");
      expect(text).toContain("还有 1 位");
      expect(text).not.toContain("Review");
      expect(host.querySelectorAll(".wb-assistant-strip__row")).toHaveLength(2);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("sends the clicked row to the caller without exposing task details", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onSelect = vi.fn();
    const review = row("review", "Muse", "needs_review");

    try {
      act(() => root.render(stripElement([review], onSelect)));
      const button = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
      expect(button?.textContent).toContain("等你验收");
      act(() => button?.click());
      expect(onSelect).toHaveBeenCalledWith(review);
      expect(host.textContent).not.toMatch(/error|query|http|\/tmp|stack/iu);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("disappears when every assistant is idle", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([], () => {})));
      expect(host.querySelector(".wb-assistant-strip")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("shows the same one-line local assistant result summary derived from rendered plaintext", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const stream = appendRenderedAssistantMessage({ id: "m1", name: "Muse", content: "已经完成初稿。第二句不出现" });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("review", "Muse", "needs_review")], () => {})));
      expect(host.textContent).toContain("已经完成初稿。");
      expect(host.textContent).not.toContain("第二句不出现");
      expect(host.querySelector(".wb-assistant-strip__row")?.getAttribute("aria-label")).toContain("去看验收");
    } finally {
      act(() => root.unmount());
      host.remove();
      stream.remove();
    }
  });

  it("keeps plaintext summaries hidden while the encrypted room is locked", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const stream = appendRenderedAssistantMessage({ id: "m-secret", name: "Muse", content: "这是一句不能出现在锁房态的明文。" });
    const badge = document.createElement("div");
    badge.className = "wb-encryption__badge";
    badge.dataset.state = "locked";
    badge.textContent = "加密未解锁";
    document.body.append(badge);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("review", "Muse", "needs_review")], () => {})));
      expect(host.textContent).toContain("解锁后查看助手成果摘要");
      expect(host.textContent).not.toContain("不能出现在锁房态");
    } finally {
      act(() => root.unmount());
      host.remove();
      stream.remove();
      badge.remove();
    }
  });

  it.each([
    ["missing", null],
    ["unknown", "connecting"],
  ])("keeps plaintext summaries hidden when the encryption badge data-state is %s", (stateName, state) => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const stream = appendRenderedAssistantMessage({ id: `m-secret-${stateName}`, name: "Muse", content: "这是一句状态不明时不能露出的明文。" });
    const badge = document.createElement("div");
    badge.className = "wb-encryption__badge";
    if (state !== null) badge.dataset.state = state;
    document.body.append(badge);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("review", "Muse", "needs_review")], () => {})));
      expect(host.textContent).toContain("解锁后查看助手成果摘要");
      expect(host.textContent).not.toContain("状态不明时不能露出");
    } finally {
      act(() => root.unmount());
      host.remove();
      stream.remove();
      badge.remove();
    }
  });

  it("does not spend a room-entry request before Level 1 opens or the encrypted room unlocks", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    window.history.replaceState({}, "", "/rooms/room-1");
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(workstreamPayload()));
    vi.stubGlobal("fetch", fetcher);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("a", "小林", "blocked")], () => {})));
      await flush();
      expect(fetcher).not.toHaveBeenCalled();
      expect(host.querySelector(".wb-assistant-workstream")).toBeNull();
      expect(host.querySelector(".wb-assistant-strip")).not.toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      window.history.replaceState({}, "", "/");
    }
  });

  it("swaps to the concurrent rhythm bar after Level 1 opens and preserves row selection", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    window.history.replaceState({}, "", "/rooms/room-1");
    const peek = document.createElement("aside");
    peek.className = "wb-inspector wb-inspector--peek";
    document.body.append(peek);
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(workstreamPayload()));
    vi.stubGlobal("fetch", fetcher);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onSelect = vi.fn();
    const blocked = row("a", "小林", "blocked");

    try {
      act(() => root.render(stripElement([
        blocked,
        row("b", "Muse", "needs_review"),
        row("c", "阿澈", "working"),
      ], onSelect)));
      await flush();

      expect(fetcher).toHaveBeenCalledTimes(1);
      expect(String(fetcher.mock.calls[0]?.[0])).toBe("/api/v1/rooms/room-1/workstreams");
      expect(host.querySelector(".wb-assistant-strip")).toBeNull();
      expect(host.querySelector(".wb-assistant-workstream")).not.toBeNull();
      const text = host.textContent ?? "";
      expect(text).toContain("1 位等你拍板 · 1 项等你验收 · 1 位干活中");
      expect(text).toContain("怎么处理：等你补一句验收范围");
      expect(text).toContain("下一步：验收「首页验收」");
      expect(text).toContain("已合并 4 条同类进度");

      const composerWrites: Array<{ roomId?: string; text?: string }> = [];
      const checklistFocuses: Array<{ roomId?: string; itemId?: string }> = [];
      const onComposerWrite = (event: Event) => composerWrites.push((event as CustomEvent).detail);
      const onChecklistFocus = (event: Event) => checklistFocuses.push((event as CustomEvent).detail);
      window.addEventListener(ROOM_COMPOSER_WRITE_EVENT, onComposerWrite);
      window.addEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onChecklistFocus);

      const laneButtons = [...host.querySelectorAll<HTMLButtonElement>(".wb-assistant-workstream__lane")];
      act(() => laneButtons[0]?.click());
      expect(onSelect).not.toHaveBeenCalled();
      expect(composerWrites).toEqual([{ roomId: "room-1", text: "@小林 " }]);

      const review = row("b", "Muse", "needs_review");
      act(() => laneButtons[1]?.click());
      await flush(2);
      expect(onSelect).toHaveBeenLastCalledWith(review);
      expect(onSelect.mock.calls[0]?.[0]?.workState).toBe("needs_review");
      expect(checklistFocuses).toEqual([{ roomId: "room-1", itemId: "item-1" }]);
      window.removeEventListener(ROOM_COMPOSER_WRITE_EVENT, onComposerWrite);
      window.removeEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onChecklistFocus);
    } finally {
      act(() => root.unmount());
      host.remove();
      peek.remove();
      window.history.replaceState({}, "", "/");
    }
  });

  it("starts loading after the encrypted room is already unlocked, without waiting for Level 1", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    window.history.replaceState({}, "", "/rooms/room-1");
    const badge = document.createElement("div");
    badge.className = "wb-encryption__badge";
    badge.dataset.state = "ready";
    badge.textContent = "只有房间里的人能看到已加密";
    document.body.append(badge);
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(workstreamPayload()));
    vi.stubGlobal("fetch", fetcher);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("a", "小林", "blocked")], () => {})));
      await flush();
      expect(fetcher).toHaveBeenCalledTimes(1);
      expect(host.querySelector(".wb-assistant-workstream")).not.toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      badge.remove();
      window.history.replaceState({}, "", "/");
    }
  });

  it("reuses the workstream cache when Level 1 closes and reopens", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    window.history.replaceState({}, "", "/rooms/room-1");
    const roomRoot = document.createElement("div");
    roomRoot.className = "wb-room";
    const peek = document.createElement("aside");
    peek.className = "wb-inspector wb-inspector--peek";
    roomRoot.append(peek);
    document.body.append(roomRoot);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(workstreamPayload()));
    vi.stubGlobal("fetch", fetcher);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("a", "小林", "blocked")], () => {}, client)));
      await flush();
      expect(fetcher).toHaveBeenCalledTimes(1);

      peek.remove();
      await flush();
      roomRoot.append(peek);
      await flush();

      expect(fetcher).toHaveBeenCalledTimes(1);
      expect(host.querySelector(".wb-assistant-workstream")).not.toBeNull();
    } finally {
      act(() => root.unmount());
      client.clear();
      host.remove();
      roomRoot.remove();
      window.history.replaceState({}, "", "/");
    }
  });

  it("polls workstreams only while the access gate is open", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    window.history.replaceState({}, "", "/rooms/room-1");
    const roomRoot = document.createElement("div");
    roomRoot.className = "wb-room";
    const peek = document.createElement("aside");
    peek.className = "wb-inspector wb-inspector--peek";
    roomRoot.append(peek);
    document.body.append(roomRoot);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(workstreamPayload()));
    vi.stubGlobal("fetch", fetcher);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const flushTimers = async () => {
      for (let index = 0; index < 5; index += 1) {
        await act(async () => {
          await Promise.resolve();
          await vi.advanceTimersByTimeAsync(0);
        });
      }
    };

    try {
      act(() => root.render(stripElement([row("a", "小林", "blocked")], () => {}, client)));
      await flushTimers();
      expect(fetcher).toHaveBeenCalledTimes(1);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000);
      });
      await flushTimers();
      expect(fetcher).toHaveBeenCalledTimes(2);

      peek.remove();
      await flushTimers();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15_000);
      });
      await flushTimers();
      expect(fetcher).toHaveBeenCalledTimes(2);
    } finally {
      act(() => root.unmount());
      client.clear();
      host.remove();
      roomRoot.remove();
      window.history.replaceState({}, "", "/");
      vi.useRealTimers();
    }
  });

  it("renders a done status dot for needs_review rows and strips control characters from labels", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("rev", "小\u0000林\u202e", "needs_review")], () => {})));
      const button = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
      expect(button?.className).toContain("wb-assistant-strip__row--needs_review");
      expect(button?.querySelector(".pd-status-dot")?.getAttribute("data-kind")).toBe("done");
      expect(button?.textContent).not.toContain("\u0000");
      expect(button?.textContent).not.toContain("\u202e");
      expect(button?.getAttribute("aria-label")).toContain("等你验收");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("handles overflow button click by selecting the first hidden row", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onSelect = vi.fn();
    const hidden = row("c", "第三位", "needs_review");

    try {
      act(() => root.render(stripElement([row("a", "一", "working"), row("b", "二", "blocked"), hidden], onSelect)));
      const more = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__more");
      act(() => more?.click());
      expect(onSelect).toHaveBeenCalledWith(hidden);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("keeps assistant status strip CSS tokenized with 40px desktop and 44px mobile targets", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/AssistantStatusStrip.css`, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
    expect(css).toContain("min-height: 40px");
    expect(css).toContain("min-height: 44px");
    expect(css).toContain("var(--attn-bg)");
    expect(css).toContain("var(--jade-bg)");
  });

  it("displays an attention dot and attn class for blocked rows", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("blk", "阿澈", "blocked")], () => {})));
      const button = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
      expect(button?.className).toContain("wb-assistant-strip__row--blocked");
      expect(button?.querySelector(".pd-status-dot")?.getAttribute("data-kind")).toBe("attention");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("displays a working dot and shimmer text for working rows", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(stripElement([row("wrk", "小林", "working")], () => {})));
      const button = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
      expect(button?.querySelector(".pd-status-dot")?.getAttribute("data-kind")).toBe("working");
      expect(button?.querySelector(".sr-only")?.textContent).toBe("干活中");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("preserves semantic attn and jade backgrounds on hover instead of washing out", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/AssistantStatusStrip.css`, "utf8");
    expect(css).toMatch(/\.wb-assistant-strip__row--blocked:hover\s*\{[^}]*background:\s*var\(--attn-bg\)/u);
    expect(css).toMatch(/\.wb-assistant-strip__row--needs_review:hover\s*\{[^}]*background:\s*var\(--jade-bg\)/u);
    expect(css).toContain(":active");
  });

});
