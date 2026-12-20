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

function appendInspectorMessage({ id, name, content, actor = "cloud" }: {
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

function appendComposerFixture() {
  const wrap = document.createElement("div");
  const input = document.createElement("textarea");
  input.className = "wb-composer__input";
  const handoff = document.createElement("button");
  handoff.type = "button";
  handoff.dataset.intent = "handoff";
  handoff.textContent = "交办";
  handoff.addEventListener("click", () => handoff.setAttribute("aria-pressed", "true"));
  const intent = document.createElement("div");
  intent.className = "composer-intent";
  intent.append(handoff);
  wrap.append(input, intent);
  document.body.append(wrap);
  return { wrap, input, handoff };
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
      <ActivityTab roomId="room" encrypted={encrypted} agents={[]} />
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
    expect(host.querySelector(".wb-inspector-status-pill__glass")).toBeNull();
    expect(host.querySelector(".wb-inspector-status-pill-wrap")?.firstElementChild?.className).toContain("wb-inspector-status-pill");
    act(() => host.querySelector<HTMLButtonElement>(".wb-inspector-status-pill")?.click());
    expect(open).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("expands the quiet overview into plain-language assistant states", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [
      { seatId: "seat-working", label: "小林", workState: "working", updatedAt: null },
      { seatId: "seat-blocked", label: "阿澈", workState: "blocked", updatedAt: null },
      { seatId: "seat-review", label: "Muse", workState: "needs_review", updatedAt: null },
    ],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}}><p>完整内容</p></RoomInspector>));

    expect(host.textContent).toContain("干活中");
    expect(host.textContent).toContain("等你拍板");
    expect(host.textContent).toContain("等你验收");
    expect(host.textContent).not.toMatch(/XMTP|SHA256|blob|AES|payload|stack|http/iu);
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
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
    expect(host.querySelector(".wb-peek-assistant")?.textContent).toContain("等你验收");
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

it("turns peek into an acceptance and replay bench with in-place review actions", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const stream = appendInspectorMessage({ id: "m-review", name: "Muse", content: "已经完成验收稿。细节已附在房间里。" });
  const composer = appendComposerFixture();
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const passClick = vi.fn();
  const checklist = document.createElement("section");
  checklist.className = "wb-checklist-card";
  checklist.innerHTML = `<button type="button" class="wb-checklist-card__summary" aria-expanded="true">验收清单</button>
    <div class="wb-checklist-card__body"><ul><li class="wb-checklist-item wb-checklist-item--needs_review" data-checklist-assignee="Muse">
      <div class="wb-checklist-item__main"><strong>写报告</strong><small>交给 Muse</small></div>
      <div class="wb-checklist-item__actions"><button type="button" class="wb-checklist-item__action" data-checklist-action="advance" aria-label="通过验收：写报告"></button></div>
    </li></ul></div>`;
  checklist.querySelector(".wb-checklist-item__action")?.addEventListener("click", passClick);
  document.body.append(checklist);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [{ seatId: "seat-review", label: "Muse", workState: "needs_review", updatedAt: null }],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}} onChecklist={() => {}}><p>完整内容</p></RoomInspector>));

    expect(host.textContent).toContain("助手状态");
    expect(host.textContent).toContain("已经完成验收稿。");
    const pass = [...host.querySelectorAll("button")].find((button) => button.textContent === "通过");
    const sendBack = [...host.querySelectorAll("button")].find((button) => button.textContent === "打回补充");
    expect(pass).toBeDefined();
    expect(sendBack).toBeDefined();

    act(() => pass?.click());
    expect(passClick).toHaveBeenCalledOnce();

    act(() => sendBack?.click());
    expect(composer.input.value).toBe("@Muse ");
    expect(composer.handoff.getAttribute("aria-pressed")).toBe("true");
  } finally {
    act(() => root.unmount());
    host.remove();
    stream.remove();
    composer.wrap.remove();
    checklist.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("uses semantic checklist and composer controls instead of visible Chinese copy", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const stream = appendInspectorMessage({ id: "m-semantic", name: "Muse", content: "已经写好验收稿。" });
  const composer = appendComposerFixture();
  composer.handoff.textContent = "派单";
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const passClick = vi.fn();
  const checklist = document.createElement("section");
  checklist.className = "wb-checklist-card";
  checklist.innerHTML = `<button type="button" class="wb-checklist-card__summary" aria-expanded="true">验收清单</button>
    <div class="wb-checklist-card__body"><ul><li class="wb-checklist-item wb-checklist-item--needs_review" data-checklist-assignee="Muse">
      <div class="wb-checklist-item__main"><strong>写报告</strong><small>负责人：Muse</small></div>
      <div class="wb-checklist-item__actions"><button type="button" class="wb-checklist-item__action" data-checklist-action="advance" aria-label="换个验收动作：写报告"></button></div>
    </li></ul></div>`;
  checklist.querySelector(".wb-checklist-item__action")?.addEventListener("click", passClick);
  document.body.append(checklist);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [{ seatId: "seat-review", label: "Muse", workState: "needs_review", updatedAt: null }],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}} onChecklist={() => {}}><p>完整内容</p></RoomInspector>));

    const pass = [...host.querySelectorAll("button")].find((button) => button.textContent === "通过");
    const sendBack = [...host.querySelectorAll("button")].find((button) => button.textContent === "打回补充");
    act(() => pass?.click());
    expect(passClick).toHaveBeenCalledOnce();

    act(() => sendBack?.click());
    expect(composer.input.value).toBe("@Muse ");
    expect(composer.handoff.getAttribute("aria-pressed")).toBe("true");
  } finally {
    act(() => root.unmount());
    host.remove();
    stream.remove();
    composer.wrap.remove();
    checklist.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("offers blocked assistants a direct replay jump and handoff takeover", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const stream = appendInspectorMessage({ id: "m-blocked", name: "Muse", content: "我卡在迁移脚本这里。" });
  const composer = appendComposerFixture();
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [{ seatId: "seat-blocked", label: "Muse", workState: "blocked", updatedAt: null }],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}}><p>完整内容</p></RoomInspector>));

    expect(host.textContent).toContain("我卡在迁移脚本这里。");
    const locate = [...host.querySelectorAll("button")].find((button) => button.textContent === "定位到最后一条");
    const takeover = [...host.querySelectorAll("button")].find((button) => button.textContent === "发指令接手");
    expect(locate).toBeDefined();
    expect(takeover).toBeDefined();

    act(() => locate?.click());
    const target = stream.querySelector('[data-message-id="m-blocked"]');
    expect(target?.classList.contains("wb-search-hit")).toBe(true);

    act(() => takeover?.click());
    expect(composer.input.value).toBe("@Muse ");
    expect(composer.handoff.getAttribute("aria-pressed")).toBe("true");
  } finally {
    act(() => root.unmount());
    host.remove();
    stream.remove();
    composer.wrap.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("keeps Level 1 summaries and write actions locked behind the encrypted-room zero-plaintext boundary", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const stream = appendInspectorMessage({ id: "m-secret", name: "Muse", content: "锁房态绝不能复述这句明文。" });
  const composer = appendComposerFixture();
  const badge = document.createElement("div");
  badge.className = "wb-encryption__badge";
  badge.dataset.state = "locked";
  badge.textContent = "加密未解锁";
  document.body.append(badge);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [{ seatId: "seat-review", label: "Muse", workState: "needs_review", updatedAt: null }],
  };

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}}><p>完整内容</p></RoomInspector>));

    expect(host.textContent).toContain("解锁后查看助手成果摘要");
    expect(host.textContent).not.toContain("锁房态绝不能复述");
    for (const button of [...host.querySelectorAll("button")].filter((item) => ["通过", "打回补充"].includes(item.textContent ?? ""))) {
      expect(button.disabled).toBe(true);
    }
    expect(composer.input.value).toBe("");
  } finally {
    act(() => root.unmount());
    host.remove();
    stream.remove();
    composer.wrap.remove();
    badge.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("gives the desktop focus inspector a close control, initial focus, and Escape dismissal", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onClose = vi.fn();

  try {
    act(() => root.render(<RoomInspector level="focus" tab="members" pending={0} peek={emptyPeek}
      onTab={() => {}} onClose={onClose}><p>成员内容</p></RoomInspector>));
    const close = host.querySelector<HTMLButtonElement>('[aria-label="关闭房间信息"]');
    expect(close).not.toBeNull();
    act(() => close?.focus());
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onClose).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("moves focus into the desktop inspector when it opens", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);

  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={emptyPeek}
      onTab={() => {}} onClose={() => {}}><p>成员内容</p></RoomInspector>));
    await act(async () => new Promise((resolve) => window.requestAnimationFrame(() => resolve())));
    expect(document.activeElement).toBe(host.querySelector('[aria-label="关闭现在概览"]'));
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("restores focus when the inline inspector is unmounted", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const trigger = () => host.querySelector<HTMLButtonElement>('[data-testid="inspector-trigger"]')!;

  try {
    act(() => root.render(<>
      <button type="button" data-testid="inspector-trigger">更多房间操作</button>
      <RoomInspector level="status" tab="members" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}><p>成员内容</p></RoomInspector>
    </>));
    trigger().focus();
    act(() => root.render(<>
      <button type="button" data-testid="inspector-trigger">更多房间操作</button>
      <RoomInspector level="peek" tab="members" pending={0} peek={emptyPeek} onTab={() => {}} onClose={() => {}}><p>成员内容</p></RoomInspector>
    </>));
    host.querySelector<HTMLButtonElement>('[aria-label="关闭现在概览"]')?.focus();
    act(() => root.render(<button type="button" data-testid="inspector-trigger">更多房间操作</button>));

    expect(document.activeElement).toBe(trigger());
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("moves inspector tabs with left and right arrow keys", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onTab = vi.fn();

  try {
    act(() => root.render(<RoomInspector level="focus" tab="members" pending={0} peek={emptyPeek}
      onTab={onTab} onClose={() => {}}><p>成员内容</p></RoomInspector>));
    const members = host.querySelector<HTMLButtonElement>("#wb-inspector-tab-members");
    expect(members?.getAttribute("role")).toBe("tab");
    expect(members?.getAttribute("aria-selected")).toBe("true");
    expect(host.querySelector("#wb-inspector-panel")?.getAttribute("aria-labelledby")).toBe("wb-inspector-tab-members");

    act(() => members?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })));
    expect(onTab).toHaveBeenCalledWith("invite");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("shows the room lock state in plain language and routes to details", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onTab = vi.fn();
  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={emptyPeek}
      encryption={{ ready: true, groupId: "group", address: "0x1111111111111111111111111111111111111111", onLock: () => {} }}
      onTab={onTab} onClose={() => {}}><p>完整内容</p></RoomInspector>));
    expect(host.textContent).toContain("房间锁已解锁");
    expect(host.textContent).toContain("消息只在你和成员设备上解开，服务器看不见内容。");
    const details = [...host.querySelectorAll("button")].find((button) => button.textContent === "加密细节");
    act(() => details?.click());
    expect(onTab).toHaveBeenCalledWith("rules");
    expect(host.textContent).toContain("邀请成员或助手");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("offers a direct unlock action while the room lock is locked", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(390);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onUnlock = vi.fn();
  try {
    act(() => root.render(<RoomInspector level="focus" tab="members" pending={0} peek={emptyPeek}
      encryption={{ ready: false }} onUnlock={onUnlock}
      onTab={() => {}} onClose={() => {}}><p>成员内容</p></RoomInspector>));
    expect(host.textContent).toContain("房间锁已锁定");
    const unlock = [...host.querySelectorAll("button")].find((button) => button.textContent === "去解锁");
    act(() => unlock?.click());
    expect(onUnlock).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("uses local attachments in a ready encrypted room and takes the panel down when it locks", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  const render = (ready: boolean) => act(() => root.render(
    <ActivityTab roomId="room" encrypted agents={[]} attachmentMessages={ready ? [] : undefined} />,
  ));
  const files = () => [...host.querySelectorAll("button")].find((button) => button.textContent === "文件");

  try {
    render(true);
    expect(files()).toBeDefined();
    act(() => files()?.click());
    expect(host.textContent).toContain("还没有收到附件");
    expect(host.textContent).not.toContain("文件内容");
    render(false);
    expect(files()).toBeUndefined();
    expect(host.querySelector(".wb-files")).toBeNull();
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("shows a quiet health summary in peek when nothing requires attention", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={emptyPeek}
      onTab={() => {}} onClose={() => {}}><p>内容</p></RoomInspector>));
    const health = host.querySelector<HTMLElement>(".wb-inspector__health");
    expect(health?.dataset.tone).toBe("quiet");
    expect(health?.textContent).toContain("目前没有待处理事项");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("shows a working health summary when assistants are actively progressing", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    assistantRows: [{ seatId: "seat-1", label: "小林", workState: "working", updatedAt: null }],
  };
  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={0} peek={peek}
      onTab={() => {}} onClose={() => {}}><p>内容</p></RoomInspector>));
    const health = host.querySelector<HTMLElement>(".wb-inspector__health");
    expect(health?.dataset.tone).toBe("working");
    expect(health?.textContent).toContain("1 位助手正在推进中");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("shows an attn health summary when join requests are pending", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const peek: InspectorPeekModel = {
    ...emptyPeek,
    pendingCount: 3,
    pendingNames: ["林溪"],
  };
  try {
    act(() => root.render(<RoomInspector level="peek" tab="members" pending={3} peek={peek}
      onTab={() => {}} onClose={() => {}}><p>内容</p></RoomInspector>));
    const health = host.querySelector<HTMLElement>(".wb-inspector__health");
    expect(health?.dataset.tone).toBe("attn");
    expect(health?.textContent).toContain("3 件入房申请等你拍板");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("normalizes inspector tab badges by hiding zero/negative values and capping over 99", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    act(() => root.render(<RoomInspector level="focus" tab="members" pending={0} peek={emptyPeek}
      counts={{ members: 0, rules: -2, tasks: 120, activity: 7 }}
      onTab={() => {}} onClose={() => {}}><p>内容</p></RoomInspector>));
    expect(host.querySelector("#wb-inspector-tab-members .wb-inspector__count")).toBeNull();
    expect(host.querySelector("#wb-inspector-tab-rules .wb-inspector__count")).toBeNull();
    expect(host.querySelector("#wb-inspector-tab-tasks .wb-inspector__count")?.textContent).toBe("99+");
    expect(host.querySelector("#wb-inspector-tab-activity .wb-inspector__count")?.textContent).toBe("7");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("moves focus to the last tab on End and first tab on Home", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const width = renderWidth(1440);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const onTab = vi.fn();
  try {
    act(() => root.render(<RoomInspector level="focus" tab="rules" pending={0} peek={emptyPeek}
      onTab={onTab} onClose={() => {}}><p>内容</p></RoomInspector>));
    const rules = host.querySelector<HTMLButtonElement>("#wb-inspector-tab-rules");
    act(() => rules?.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true, cancelable: true })));
    expect(onTab).toHaveBeenCalledWith("knowledge");
    act(() => rules?.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true, cancelable: true })));
    expect(onTab).toHaveBeenCalledWith("members");
  } finally {
    act(() => root.unmount());
    host.remove();
    width.mockRestore();
    vi.unstubAllGlobals();
  }
});
