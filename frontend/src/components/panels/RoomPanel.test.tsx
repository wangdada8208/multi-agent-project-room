// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fc from "fast-check";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RoomTask } from "../../types/chat";
import { KnowledgePanel, knowledgeDate, knowledgeDraft, useRoomKnowledge } from "./KnowledgePanel";
import { roomPanelText, roomPersonLabel } from "./roomPanelText";
import { TasksPanel, taskProgress, taskStatus } from "./TasksPanel";

const baseTask: RoomTask = {
  id: "task-1", source_agent: "小墨", target_agent: "小笺", created_at: "2026-12-17T00:00:00Z",
  query: "核对访谈记录", status: "working", room_id: "room",
};
const documentSummary = { id: "doc/1", title: "发布规范", updated_at: "2026-12-17T00:00:00Z" };
const documentDetail = { ...documentSummary, content: "请先复核摘要。", author_id: "person-1" };
const names = new Map([["person-1", "林芷"]]);
const fetcher = vi.fn<typeof fetch>();
let host: HTMLDivElement;
let root: Root;
let client: QueryClient;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", fetcher);
  fetcher.mockReset().mockImplementation(async (input, init) => {
    const path = String(input);
    if (path.includes("/docs/doc%2F1") || init?.method === "POST") return Response.json({ doc: documentDetail });
    return Response.json({ docs: [documentSummary], has_more: false });
  });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});

afterEach(() => {
  act(() => root.unmount());
  client.clear();
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function render(node: ReactNode) {
  act(() => root.render(<QueryClientProvider client={client}>{node}</QueryClientProvider>));
}

async function until(assertion: () => void) {
  await vi.waitFor(async () => {
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    assertion();
  });
}

function button(label: string) {
  return [...host.querySelectorAll("button")].find((element) => element.textContent?.trim() === label);
}

function click(label: string) {
  const target = button(label);
  expect(target).toBeDefined();
  act(() => target!.click());
}

function KnowledgeFixture({ encrypted = false, canCreate = true, onQuote }: {
  encrypted?: boolean; canCreate?: boolean; onQuote?: (text: string) => void;
}) {
  const knowledge = useRoomKnowledge("room", "owner", !encrypted);
  return <KnowledgePanel roomId="room" userId="owner" knowledge={knowledge} names={names}
    encrypted={encrypted} canCreate={canCreate} onQuote={onQuote} />;
}

describe("task display states", () => {
  it.each([
    ["input_required", 0, "待确认"],
    ["submitted", 1, "已提交"],
    ["queued", 1, "等待开始"],
    ["working", 1, "处理中"],
    ["completed", 2, "已完成"],
    ["failed", 2, "未完成"],
    ["canceled", 2, "已取消"],
    ["__proto__", 1, "状态待更新"],
    ["", 1, "状态待更新"],
  ])("maps %j to a room-reader label", (value, group, label) => {
    expect(taskStatus(value)).toMatchObject({ group, label });
  });

  it.each([0, 100, -1, 101, Infinity, NaN, "42", null])("omits invalid or terminal progress %j", (value) => {
    expect(taskProgress(value)).toBeNull();
  });

  it("preserves finite intermediate progress with no inline style", () => {
    render(<TasksPanel tasks={[{ ...baseTask, progress: { phase: "running", percent: 37 } }]} />);
    expect(host.querySelector("progress")?.value).toBe(37);
    expect(host.querySelector("[style]")).toBeNull();
  });

  it("orders review, current work, and completed independently of input order", () => {
    render(<TasksPanel tasks={[
      { ...baseTask, id: "done", status: "completed" },
      baseTask,
      { ...baseTask, id: "review", status: "input_required" },
    ]} />);
    expect([...host.querySelectorAll("h3")].map((heading) => heading.childNodes[1]?.textContent)).toEqual([
      "等你验收", "进行中", "已完成",
    ]);
  });

  it("focuses the conversation from the empty state via the room action", () => {
    const onStart = vi.fn();
    render(<TasksPanel tasks={[]} onStart={onStart} />);
    click("去对话");
    expect(onStart).toHaveBeenCalledOnce();
  });

  it("uses the mapped assistant name for a follow-up draft", () => {
    const onFollow = vi.fn();
    render(<TasksPanel tasks={[baseTask]} names={new Map([["小笺", "资料助手"]])} onFollow={onFollow} />);
    click("跟进");
    expect(onFollow).toHaveBeenCalledWith("@资料助手 请跟进这项任务：核对访谈记录");
  });

  it("copies the human summary without reading the machine result", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    render(<TasksPanel tasks={[{ ...baseTask, result: { token: "private-result" } }]} />);
    click("复制要点");
    await until(() => expect(host.textContent).toContain("已复制要点"));
    expect(writeText).toHaveBeenCalledWith(baseTask.query);
    expect(host.textContent).not.toContain("private-result");
  });

  it("omits linked approval actions when the viewer cannot decide", () => {
    render(<TasksPanel tasks={[{ ...baseTask, status: "input_required", approval_id: "approval" }]}
      roomId="room" userId="viewer" canApprove={false} />);
    expect(button("通过")).toBeUndefined();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each(["low", "medium", "high"])("applies the appropriate confirmation and endpoint for %s risk", async (risk) => {
    fetcher.mockImplementation(async (_input, init) => init?.method === "POST" ? Response.json({}) : Response.json({
      approvals: [{ id: "approval", room_id: "room", title: "确认范围", description: "整理共享纪要", status: "pending", risk_level: risk, metadata: { task_id: baseTask.id } }],
    }));
    render(<TasksPanel tasks={[{ ...baseTask, status: "input_required", approval_id: "approval" }]}
      roomId="room" userId="owner" canApprove />);
    await until(() => expect(button("通过")).toBeDefined());
    click("通过");
    if (risk !== "low") {
      expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
      click("确认通过");
    }
    await until(() => expect(host.textContent).toContain("已通过"));
    const request = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
    expect(String(request?.[0])).toContain(risk === "low" ? "/batch-decide" : "/approval/approve");
    expect(request?.[1]?.body).toContain('"decision":"approved"');
  });

  it.each([["another", baseTask.id], ["room", "another-task"]])("does not offer approval for the wrong room or task", async (roomId, taskId) => {
    fetcher.mockResolvedValue(Response.json({ approvals: [{
      id: "approval", room_id: roomId, title: "别处请求", status: "pending", description: null, risk_level: "low",
      metadata: { task_id: taskId },
    }] }));
    render(<TasksPanel tasks={[{ ...baseTask, status: "input_required", approval_id: "approval" }]}
      roomId="room" userId="owner" canApprove />);
    await until(() => expect(client.getQueryState(["room-task-approvals", "room", "owner"])?.status).toBe("success"));
    expect(button("通过")).toBeUndefined();
  });
});

describe("knowledge cards", () => {
  it("does not fetch or offer writes in encrypted rooms", () => {
    render(<KnowledgeFixture encrypted />);
    expect(host.textContent).toContain("加密房间的资料");
    expect(button("新建资料")).toBeUndefined();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("loads the author and full text only when opened, and allows closing the card", async () => {
    render(<KnowledgeFixture />);
    await until(() => expect(button("发布规范")).toBeDefined());
    expect(fetcher).toHaveBeenCalledTimes(1);
    click("发布规范");
    await until(() => expect(host.textContent).toContain("林芷"));
    expect(host.textContent).toContain(documentDetail.content);
    expect(button("发布规范")?.getAttribute("aria-expanded")).toBe("true");
    click("发布规范");
    expect(button("发布规范")?.getAttribute("aria-expanded")).toBe("false");
    expect(host.textContent).not.toContain(documentDetail.content);
  });

  it("inserts the title and text into the draft on request", async () => {
    const onQuote = vi.fn();
    render(<KnowledgeFixture onQuote={onQuote} />);
    await until(() => expect(button("引用到输入框")).toBeDefined());
    click("引用到输入框");
    await until(() => expect(onQuote).toHaveBeenCalledWith("引用《发布规范》\n请先复核摘要。"));
  });

  it("copies document text and gives feedback", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    render(<KnowledgeFixture />);
    await until(() => expect(button("复制")).toBeDefined());
    click("复制");
    await until(() => expect(host.textContent).toContain("已复制资料"));
    expect(writeText).toHaveBeenCalledWith(documentDetail.content);
  });

  it("does not quote a document after leaving its room panel", async () => {
    const onQuote = vi.fn();
    let finish: ((response: Response) => void) | undefined;
    fetcher.mockImplementation(async (input) => String(input).includes("doc%2F1")
      ? new Promise<Response>((resolve) => { finish = resolve; })
      : Response.json({ docs: [documentSummary], has_more: false }));
    render(<KnowledgeFixture onQuote={onQuote} />);
    await until(() => expect(button("引用到输入框")).toBeDefined());
    click("引用到输入框");
    render(null);
    await act(async () => finish?.(Response.json({ doc: documentDetail })));
    expect(onQuote).not.toHaveBeenCalled();
  });

  it("offers a direct creation form from an empty list", async () => {
    fetcher.mockImplementation(async () => Response.json({ docs: [], has_more: false }));
    render(<KnowledgeFixture />);
    await until(() => expect(host.textContent).toContain("还没有资料"));
    click("新建资料");
    expect(host.querySelector("input")?.labels?.item(0)?.textContent).toBe("标题");
    expect(host.querySelector("textarea")?.labels?.item(0)?.textContent).toBe("正文");
  });

  it("submits the document without supplying an author identity", async () => {
    render(<KnowledgeFixture />);
    click("新建资料");
    host.querySelector("input")!.value = " 发布规范 ";
    host.querySelector("textarea")!.value = " 请先复核摘要。 ";
    click("保存资料");
    await until(() => expect(host.textContent).toContain("资料已保存"));
    const request = fetcher.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(request?.[1]?.body))).toEqual({ title: "发布规范", content: "请先复核摘要。" });
  });

  it("keeps a failed submission in the form for correction", async () => {
    fetcher.mockImplementation(async (_input, init) => init?.method === "POST"
      ? Response.json({ detail: "technical-error" }, { status: 422 })
      : Response.json({ docs: [], has_more: false }));
    render(<KnowledgeFixture />);
    click("新建资料");
    host.querySelector("input")!.value = "发布规范";
    host.querySelector("textarea")!.value = "请先复核摘要。";
    click("保存资料");
    await until(() => expect(host.textContent).toContain("未能保存资料，请重试。"));
    expect(host.querySelector("textarea")?.value).toBe("请先复核摘要。");
    expect(host.textContent).not.toContain("technical-error");
  });

  it("keeps reading available to viewers without showing create or inaccessible composer actions", async () => {
    render(<KnowledgeFixture canCreate={false} />);
    await until(() => expect(button("发布规范")).toBeDefined());
    expect(button("新建资料")).toBeUndefined();
    expect(button("引用到输入框")).toBeUndefined();
  });

  it("uses the documented offset for the next page", async () => {
    fetcher.mockImplementation(async (input) => Response.json({
      docs: String(input).includes("offset=10") ? [{ ...documentSummary, id: "second", title: "第二页" }] : [documentSummary],
      has_more: !String(input).includes("offset=10"),
    }));
    render(<KnowledgeFixture />);
    await until(() => expect(button("查看更多资料")).toBeDefined());
    click("查看更多资料");
    await until(() => expect(button("第二页")).toBeDefined());
    expect(button("查看更多资料")).toBeUndefined();
  });

  it("does not expose a raw author identifier when a room member has no known name", async () => {
    fetcher.mockImplementation(async (input) => String(input).includes("doc%2F1")
      ? Response.json({ doc: { ...documentDetail, author_id: baseTask.id } })
      : Response.json({ docs: [documentSummary], has_more: false }));
    render(<KnowledgeFixture />);
    await until(() => expect(button("发布规范")).toBeDefined());
    click("发布规范");
    await until(() => expect(host.textContent).toContain("房间成员"));
    expect(host.textContent).not.toContain(baseTask.id);
  });

  it("keeps invalid dates out of the room", () => {
    expect(knowledgeDate("invalid")).toBeNull();
  });

  it("rejects blank and oversized titles and bodies", () => {
    expect(knowledgeDraft("　", "body")).toBeNull();
    expect(knowledgeDraft("title", " \n ")).toBeNull();
    expect(knowledgeDraft("题".repeat(257), "body")).toBeNull();
    expect(knowledgeDraft("title", "文".repeat(65537))).toBeNull();
  });
});

describe("room panel properties", () => {
  it("never echoes a machine status into the label", () => {
    fc.assert(fc.property(fc.string(), (input) => {
      const state = taskStatus(input);
      expect(state.label).toMatch(/^[\p{Script=Han}]+$/u);
      expect([0, 1, 2]).toContain(state.group);
    }), { seed: 183301, numRuns: 150 });
  });

  it("preserves only finite progress between the endpoints", () => {
    fc.assert(fc.property(fc.double(), (input) => {
      expect(taskProgress(input)).toBe(Number.isFinite(input) && input > 0 && input < 100 ? input : null);
    }), { seed: 183302, numRuns: 150 });
  });

  it("redacts identifiers wherever they appear in task copy and suppresses ID-only person names", () => {
    fc.assert(fc.property(fc.uuid(), (id) => {
      expect(roomPanelText(`请查看 ${id} 的记录`)).toBe("请查看 〔编号已隐藏〕 的记录");
      expect(roomPersonLabel(id)).toBe("");
    }), { seed: 183303, numRuns: 150 });
  });

  it("omits structured JSON from task summaries", () => {
    fc.assert(fc.property(fc.dictionary(fc.string(), fc.jsonValue()), (payload) => {
      expect(roomPanelText(JSON.stringify(payload))).toBe("");
      expect(roomPanelText(JSON.stringify([payload]))).toBe("");
    }), { seed: 183304, numRuns: 100 });
  });

  it("cleans valid note boundaries without removing meaningful internal line breaks", () => {
    fc.assert(fc.property(fc.string({ minLength: 1, maxLength: 50 }), (part) => {
      const content = `背景\n${part}\n要求`;
      expect(knowledgeDraft(" 规范 ", ` \n${content}\n `)).toEqual({ title: "规范", content });
    }), { seed: 183305, numRuns: 100 });
  });
});
