// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { InspectorStatusPill, RoomInspector, type InspectorPeekModel } from "./RoomInspector";
import { ActivityTab } from "./tabs/ActivityTab";

vi.mock("../panels/ActivityPanel", () => ({ ActivityPanel: () => <p>账本完整性</p> }));
vi.mock("../panels/FilesPanel", () => ({ FilesPanel: () => <p>文件内容</p> }));

const emptyPeek: InspectorPeekModel = {
  pendingCount: 0,
  pendingNames: [],
  assistantRows: [],
  checklist: null,
  onlineMembers: [],
};

function renderWidth(widthPx: number) {
  return vi.spyOn(window, "innerWidth", "get").mockReturnValue(widthPx);
}

it("uses the plain-language room information title on the mobile sheet", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(390);
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);

  try {
    act(() => root.render(
      <RoomInspector level="focus" tab="members" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}>
        <p>成员内容</p>
      </RoomInspector>,
    ));

    expect(host.textContent).toContain("房间信息");
    expect(host.textContent).not.toContain("房间检查器");
    expect(host.querySelector(".wb-inspector__tabs")?.getAttribute("aria-label")).toBe("房间信息");
    const heading = host.querySelector(".ui-drawer__header h2");
    expect(heading?.textContent).toBe("房间信息");
    const dialog = host.querySelector("dialog");
    expect(dialog?.getAttribute("aria-labelledby")).toBe(heading?.id);
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("hides the files filter and clears a prior file selection when the room is encrypted", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  const root = createRoot(host);
  const render = (encrypted: boolean) => act(() => root.render(
    <RoomInspector level="focus" tab="activity" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}>
      <ActivityTab roomId="room" encrypted={encrypted} tasks={[]} agents={[]} />
    </RoomInspector>,
  ));
  const files = () => [...host.querySelectorAll("button")].find((button) => button.textContent === "文件");

  try {
    render(false);
    expect(files()).toBeDefined();
    act(() => files()?.click());
    expect(host.textContent).toContain("文件内容");
    render(true);
    expect(files()).toBeUndefined();
    expect(host.textContent).not.toContain("文件内容");
    expect(host.textContent).toContain("账本完整性");
  } finally {
    act(() => root.unmount());
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("renders nothing at status level and shows a quiet status pill only when there is attention", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const open = vi.fn();

  try {
    act(() => root.render(<>
      <RoomInspector level="status" tab="members" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}><p>隐藏内容</p></RoomInspector>
      <InspectorStatusPill text={null} onOpen={open} />
    </>));
    expect(host.textContent).toBe("");

    act(() => root.render(<>
      <RoomInspector level="status" tab="members" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}><p>隐藏内容</p></RoomInspector>
      <InspectorStatusPill text="1 件等你处理" onOpen={open} />
    </>));
    expect(host.textContent).toContain("1 件等你处理");
    expect(host.textContent).not.toContain("隐藏内容");
    act(() => host.querySelector<HTMLButtonElement>(".wb-inspector-status-pill")?.click());
    expect(open).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("peek answers what needs attention without logs and can escalate to focus or checklist", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onTab = vi.fn();
  const onChecklist = vi.fn();
  const peek: InspectorPeekModel = {
    pendingCount: 2,
    pendingNames: ["林溪", "Muse"],
    assistantRows: [{ seatId: "seat-review", label: "Muse", workState: "needs_review", updatedAt: null }],
    checklist: { total: 2, doing: 1, needsReview: 1, done: 0 },
    onlineMembers: ["房主", "林溪"],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={2} peek={peek}
      onTab={onTab} onClose={() => {}} onChecklist={onChecklist}><p>完整内容</p></RoomInspector>));

    expect(host.textContent).toContain("等你拍板");
    expect(host.textContent).toContain("2 件加入申请");
    expect(host.textContent).toContain("Muse");
    expect(host.textContent).toContain("待验收");
    expect(host.textContent).toContain("1 进行中 · 1 等你验收");
    expect(host.textContent).toContain("2 位在线：房主、林溪");
    expect(host.textContent).toContain("完整管理");
    expect(host.textContent).not.toContain("完整内容");
    expect(host.textContent).not.toMatch(/query|payload|http|stack|\/tmp/iu);

    const decide = [...host.querySelectorAll("button")].find((button) => button.textContent === "去拍板");
    act(() => decide?.click());
    expect(onTab).toHaveBeenCalledWith("members");

    const review = [...host.querySelectorAll("button")].find((button) => button.getAttribute("aria-label")?.includes("去看验收"));
    act(() => review?.click());
    expect(onChecklist).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});
