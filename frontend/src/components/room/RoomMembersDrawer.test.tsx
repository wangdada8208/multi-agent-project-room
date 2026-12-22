// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PROPERTY_RUNS, printableUnicodeText, propertySeed } from "../../__properties__/propertyTestUtils";
import type { SeatWorkState } from "../../lib/seatWorkStates";
import { RoomHeader } from "./RoomHeader";
import {
  RoomMembersDrawer,
  assistantWorkHint,
  assistantWorkLabel,
  assistantWorkTone,
  canMentionAssistant,
  mentionText,
  roomMembersSummary,
  type RoomDrawerAssistant,
  type RoomDrawerHuman,
} from "./RoomMembersDrawer";

const HUMAN_ME: RoomDrawerHuman = { id: "me", name: "我自己", isMe: true, isOwner: true, online: true };
const HUMAN_ONLINE: RoomDrawerHuman = { id: "u2", name: "小林", roleLabel: "协作者", online: true };
const HUMAN_OFFLINE: RoomDrawerHuman = { id: "u3", name: "阿周", roleLabel: "观察者", online: false };

function assistant(id: string, over: Partial<RoomDrawerAssistant> = {}): RoomDrawerAssistant {
  return {
    id,
    name: `助手${id}`,
    origin: "local",
    originLabel: "电脑端助手",
    workState: "idle",
    paused: false,
    editable: true,
    ...over,
  };
}

describe("RoomMembersDrawer", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    document.body.style.overflow = "";
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function render(props: Partial<Parameters<typeof RoomMembersDrawer>[0]> = {}) {
    const onClose = props.onClose ?? vi.fn();
    act(() => root.render(
      <RoomMembersDrawer
        open
        humans={[HUMAN_ME, HUMAN_ONLINE, HUMAN_OFFLINE]}
        assistants={[assistant("a1")]}
        onClose={onClose}
        {...props}
      />,
    ));
    return { onClose };
  }

  function buttonByLabel(label: string): HTMLButtonElement {
    const button = [...document.querySelectorAll<HTMLButtonElement>("button")]
      .find((candidate) => candidate.getAttribute("aria-label") === label);
    if (!button) throw new Error(`missing button ${label}`);
    return button;
  }

  function dialogText(): string {
    return document.querySelector('[role="dialog"]')?.textContent ?? "";
  }

  it("renders nothing when closed", () => {
    act(() => root.render(<RoomMembersDrawer open={false} humans={[]} assistants={[]} onClose={vi.fn()} />));
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(host.textContent).toBe("");
  });

  it("opens as a modal dialog labelled 房间成员与助手", () => {
    render();
    const dialog = document.querySelector('[role="dialog"]');
    expect(dialog?.getAttribute("aria-modal")).toBe("true");
    expect(dialogText()).toContain("房间成员与助手");
    expect(dialog?.getAttribute("aria-labelledby")).toBeTruthy();
  });

  it("summarises human and assistant counts in the header line", () => {
    render({ assistants: [assistant("a1"), assistant("a2", { origin: "cloud", originLabel: "云端助手" })] });
    expect(document.querySelector(".wb-members-drawer__summary")?.textContent).toContain("3 位真人 · 2 位助手");
  });

  it("adds a working count when an assistant is working", () => {
    render({ assistants: [assistant("a1", { workState: "working" })] });
    expect(document.querySelector(".wb-members-drawer__summary")?.textContent).toContain("1 位正在干活");
  });

  it("adds a needs-attention count for blocked and review assistants", () => {
    render({ assistants: [assistant("a1", { workState: "blocked" }), assistant("a2", { workState: "needs_review" })] });
    expect(document.querySelector(".wb-members-drawer__summary")?.textContent).toContain("2 件等你处理");
  });

  it("marks the owner and the current user on human rows", () => {
    render();
    expect(dialogText()).toContain("房主");
    expect(document.querySelector(".wb-members-drawer__me")?.textContent).toBe("你");
  });

  it("shows online for online humans and the me row", () => {
    render();
    expect(dialogText()).toContain("在线");
  });

  it("shows offline plus the plain role for an offline observer", () => {
    render();
    expect(dialogText()).toContain("离线 · 观察者");
    expect(dialogText()).toContain("协作者");
  });

  it("shows a plain empty line when there are no humans", () => {
    render({ humans: [] });
    expect(dialogText()).toContain("暂无成员信息");
    expect(dialogText()).toContain("真人成员 0");
  });

  it("shows a plain empty line when there are no assistants", () => {
    render({ assistants: [] });
    expect(dialogText()).toContain("还没有助手，邀请后会在这里显示。");
  });

  it("labels an idle assistant as 空闲", () => {
    render({ assistants: [assistant("a1", { workState: "idle" })] });
    expect(document.querySelector("[data-status-label]")?.getAttribute("data-status-label")).toBe("空闲");
  });

  it("labels a working assistant as 正在干活", () => {
    render({ assistants: [assistant("a1", { workState: "working" })] });
    expect(document.querySelector("[data-status-label]")?.getAttribute("data-status-label")).toBe("正在干活");
  });

  it("labels a blocked assistant as 等你拍板", () => {
    render({ assistants: [assistant("a1", { workState: "blocked" })] });
    expect(document.querySelector("[data-status-label]")?.getAttribute("data-status-label")).toBe("等你拍板");
  });

  it("labels a review assistant as 等你验收", () => {
    render({ assistants: [assistant("a1", { workState: "needs_review" })] });
    expect(document.querySelector("[data-status-label]")?.getAttribute("data-status-label")).toBe("等你验收");
  });

  it("paused overrides the work state label", () => {
    render({ assistants: [assistant("a1", { workState: "working", paused: true })] });
    expect(document.querySelector("[data-status-label]")?.getAttribute("data-status-label")).toBe("已暂停");
  });

  it("uses the ok tone only for needs_review", () => {
    render({ assistants: [assistant("a1", { workState: "needs_review" })] });
    expect(document.querySelector(".wb-members-drawer__status")?.classList.contains("wb-members-drawer__status--ok")).toBe(true);
  });

  it("uses the warn tone for blocked assistants", () => {
    render({ assistants: [assistant("a1", { workState: "blocked" })] });
    expect(document.querySelector(".wb-members-drawer__status")?.classList.contains("wb-members-drawer__status--warn")).toBe(true);
  });

  it("uses the paused tone for paused assistants", () => {
    render({ assistants: [assistant("a1", { paused: true })] });
    expect(document.querySelector(".wb-members-drawer__status")?.classList.contains("wb-members-drawer__status--paused")).toBe(true);
  });

  it("shows cloud and local origins and the pending marker in plain words", () => {
    render({
      assistants: [
        assistant("c1", { origin: "cloud", originLabel: "云端助手" }),
        assistant("l1", { pending: true }),
      ],
    });
    expect(dialogText()).toContain("云端助手");
    expect(dialogText()).toContain("电脑端助手 · 待入房");
  });

  it("shows the latest activity summary on the assistant row", () => {
    render({ assistants: [assistant("a1", { activitySummary: "刚交回一页说明" })] });
    expect(dialogText()).toContain("最近：刚交回一页说明");
  });

  it("hides the activity summary behind the locked wording while encrypted", () => {
    render({ assistants: [assistant("a1", { activitySummary: "刚交回一页说明", activityLocked: true })] });
    expect(dialogText()).toContain("最近：解锁后查看最近摘要");
    expect(dialogText()).not.toContain("刚交回一页说明");
  });

  it("falls back to 还没有看到回复 when there is no activity", () => {
    render({ assistants: [assistant("a1")] });
    expect(dialogText()).toContain("最近：还没有看到回复");
  });

  it("mention fills @name into the composer via onMention", async () => {
    const onMention = vi.fn();
    render({ assistants: [assistant("a1", { name: "小明助手" })], onMention });
    await act(async () => buttonByLabel("点名 小明助手").click());
    expect(onMention).toHaveBeenCalledWith("@小明助手 ");
  });

  it("disables mention for a paused assistant with an explanation title", () => {
    render({ assistants: [assistant("a1", { name: "停用助手", paused: true })], onMention: vi.fn() });
    const button = buttonByLabel("点名 停用助手");
    expect(button.disabled).toBe(true);
    expect(button.getAttribute("aria-disabled")).toBe("true");
    expect(button.title).toContain("已暂停");
  });

  it("disables mention while an assistant is still pending entry", () => {
    render({ assistants: [assistant("a1", { name: "待入房助手", pending: true })], onMention: vi.fn() });
    expect(buttonByLabel("点名 待入房助手").disabled).toBe(true);
  });

  it("disables mention when no composer handler is wired", () => {
    render({ assistants: [assistant("a1", { name: "无入口助手" })] });
    expect(buttonByLabel("点名 无入口助手").disabled).toBe(true);
  });

  it("expands the plain-language detail for one assistant only", async () => {
    render({
      assistants: [
        assistant("a1", { name: "甲助手", workState: "working" }),
        assistant("a2", { name: "乙助手", workState: "idle" }),
      ],
    });
    await act(async () => buttonByLabel("查看 甲助手 的说明").click());
    expect(buttonByLabel("收起 甲助手 的说明").getAttribute("aria-expanded")).toBe("true");
    expect(dialogText()).toContain("正在处理你交代的事");
    expect(document.querySelectorAll(".wb-members-drawer__detail")).toHaveLength(1);
    await act(async () => buttonByLabel("收起 甲助手 的说明").click());
    expect(document.querySelectorAll(".wb-members-drawer__detail")).toHaveLength(0);
  });

  it("adds the loop-guard reassurance inside the detail", async () => {
    render({ assistants: [assistant("a1", { name: "话痨助手", loopGuardPaused: true })] });
    await act(async () => buttonByLabel("查看 话痨助手 的说明").click());
    expect(dialogText()).toContain("已自动停下，你发消息后会恢复");
  });

  it("pause button delegates the assistant to onTogglePause", async () => {
    const onTogglePause = vi.fn();
    const target = assistant("a1", { name: "甲助手" });
    render({ assistants: [target], onTogglePause });
    await act(async () => buttonByLabel("暂停 甲助手").click());
    expect(onTogglePause).toHaveBeenCalledWith(target);
  });

  it("paused assistants offer resume instead of pause", () => {
    render({ assistants: [assistant("a1", { name: "乙助手", paused: true })], onTogglePause: vi.fn() });
    expect(buttonByLabel("恢复 乙助手").textContent).toContain("恢复");
    expect([...document.querySelectorAll("button")].some((b) => b.getAttribute("aria-label") === "暂停 乙助手")).toBe(false);
  });

  it("hides pause and remove for assistants the user cannot edit", () => {
    render({
      assistants: [assistant("a1", { name: "别人的助手", editable: false })],
      onTogglePause: vi.fn(),
      onRemove: vi.fn(),
    });
    expect([...document.querySelectorAll("button")].some((b) => b.getAttribute("aria-label") === "暂停 别人的助手")).toBe(false);
    expect([...document.querySelectorAll("button")].some((b) => b.getAttribute("aria-label") === "移出 别人的助手")).toBe(false);
  });

  it("remove needs an inline confirmation before calling onRemove", async () => {
    const onRemove = vi.fn();
    render({ assistants: [assistant("a1", { name: "甲助手" })], onRemove });
    await act(async () => buttonByLabel("移出 甲助手").click());
    expect(onRemove).not.toHaveBeenCalled();
    expect(dialogText()).toContain("移出后，甲助手 就不能再看新消息了。");
    const confirm = [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "移出房间");
    await act(async () => confirm?.click());
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("canceling the remove confirmation keeps the assistant and skips onRemove", async () => {
    const onRemove = vi.fn();
    render({ assistants: [assistant("a1", { name: "甲助手" })], onRemove });
    await act(async () => buttonByLabel("移出 甲助手").click());
    const keep = [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "留下");
    await act(async () => keep?.click());
    expect(onRemove).not.toHaveBeenCalled();
    expect(dialogText()).not.toContain("移出后，甲助手");
  });

  it("shows busy wording and disables actions for the busy assistant", () => {
    render({
      assistants: [assistant("a1", { name: "忙助手" })],
      busyAssistantId: "a1",
      onMention: vi.fn(),
      onTogglePause: vi.fn(),
      onRemove: vi.fn(),
    });
    expect(buttonByLabel("暂停 忙助手").disabled).toBe(true);
    expect(buttonByLabel("暂停 忙助手").textContent).toContain("更新中…");
  });

  it("renders the parent error as an alert", () => {
    render({ error: "没能暂停，稍后再试。" });
    const alert = document.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("没能暂停，稍后再试。");
  });

  it("closes on Escape", async () => {
    const { onClose } = render();
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not close on Escape while IME composition is ending", async () => {
    const { onClose } = render();
    const event = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    Object.defineProperty(event, "isComposing", { value: true });
    await act(async () => { document.dispatchEvent(event); });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes when the overlay itself is pressed", async () => {
    const { onClose } = render();
    const overlay = document.querySelector<HTMLElement>(".wb-members-drawer__overlay");
    await act(async () => {
      overlay?.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true, button: 0 }));
      overlay?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not close when pressing inside the panel", async () => {
    const { onClose } = render();
    const panel = document.querySelector<HTMLElement>(".wb-members-drawer");
    await act(async () => {
      panel?.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true }));
    });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes from the header close button", async () => {
    const { onClose } = render();
    await act(async () => buttonByLabel("关闭成员列表").click());
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("states who can see messages in the footer", () => {
    render();
    expect(document.querySelector(".wb-members-drawer__foot")?.textContent)
      .toContain("只有这里列出的成员和已批准的助手能看到房间里的消息。");
  });

  it("keeps engineering jargon out of all drawer chrome", () => {
    render({ assistants: [assistant("a1", { name: "小助手" })], onMention: vi.fn(), onTogglePause: vi.fn(), onRemove: vi.fn() });
    expect(dialogText()).not.toMatch(/XMTP|MLS|groupId|seat[_ ]?id|windsock|cipher|0x[0-9a-f]{6,}/iu);
  });

  it("assistantWorkLabel covers every work state in plain words", () => {
    expect(assistantWorkLabel("idle", false)).toBe("空闲");
    expect(assistantWorkLabel("working", false)).toBe("正在干活");
    expect(assistantWorkLabel("blocked", false)).toBe("等你拍板");
    expect(assistantWorkLabel("needs_review", false)).toBe("等你验收");
    expect(assistantWorkLabel("working", true)).toBe("已暂停");
  });

  it("assistantWorkHint gives a distinct plain hint per state", () => {
    const hints = (["idle", "working", "blocked", "needs_review"] as SeatWorkState[]).map((s) => assistantWorkHint(s, false));
    expect(new Set(hints).size).toBe(4);
    expect(hints.every((hint) => hint.length > 0)).toBe(true);
    expect(assistantWorkHint("working", true)).toContain("停下");
  });

  it("assistantWorkTone maps review to ok, blocked to warn, paused to paused", () => {
    expect(assistantWorkTone("needs_review", false)).toBe("ok");
    expect(assistantWorkTone("blocked", false)).toBe("warn");
    expect(assistantWorkTone("blocked", true)).toBe("paused");
    expect(assistantWorkTone("idle", false)).toBe("neutral");
    expect(assistantWorkTone("working", false)).toBe("neutral");
  });

  it("mentionText trims and collapses whitespace in names", () => {
    expect(mentionText("  小明  助手 ")).toBe("@小明 助手 ");
  });

  it("mentionText falls back to 助手 for blank names", () => {
    expect(mentionText("   ")).toBe("@助手 ");
    expect(mentionText("")).toBe("@助手 ");
  });

  it("canMentionAssistant is false only when paused or pending", () => {
    expect(canMentionAssistant({ paused: false, pending: false })).toBe(true);
    expect(canMentionAssistant({ paused: true, pending: false })).toBe(false);
    expect(canMentionAssistant({ paused: false, pending: true })).toBe(false);
    expect(canMentionAssistant({ paused: true, pending: true })).toBe(false);
  });

  it("roomMembersSummary counts paused separately from working", () => {
    const summary = roomMembersSummary(
      [HUMAN_ME],
      [
        assistant("a1", { workState: "working" }),
        assistant("a2", { workState: "working", paused: true }),
        assistant("a3", { workState: "needs_review" }),
      ],
    );
    expect(summary).toEqual({ humans: 1, assistants: 3, working: 1, needsAttention: 1, paused: 1 });
  });

  it("roomMembersSummary of empty lists is all zero", () => {
    expect(roomMembersSummary([], [])).toEqual({ humans: 0, assistants: 0, working: 0, needsAttention: 0, paused: 0 });
  });

  it("keeps drawer actions at 44px on touch widths and 40px on desktop", async () => {
    const fsSpecifier = ["node", "fs"].join(":");
    const fs = await import(fsSpecifier);
    const proc = (globalThis as { process?: { cwd(): string } }).process;
    if (!proc) throw new Error("missing node process");
    const source: unknown = fs.readFileSync(`${proc.cwd()}/src/components/room/RoomMembersDrawer.css`, "utf8");
    if (typeof source !== "string") throw new Error("could not read drawer css");
    expect(source).toMatch(/\.wb-members-drawer__action \{[^}]*min-height:\s*40px/);
    expect(source).toMatch(/@media \(max-width: 1023px\) \{[\s\S]*?\.wb-members-drawer__action \{ min-height:\s*44px/);
    expect(source).toMatch(/@media \(max-width: 767px\)/);
    expect(source).toContain("max-height: 92dvh");
  });

  it("room header members button is no longer desktop-only and advertises a dialog", () => {
    const html = renderToStaticMarkup(<MemoryRouter><RoomHeader
      name="产品讨论" avatars={[]} pending={0} inspector={false} notifications={false} searchOpen={false}
      membersOpen={false}
      onSearch={vi.fn()} onNotify={vi.fn()} onInvite={vi.fn()} onMembers={vi.fn()} onInspector={vi.fn()}
    /></MemoryRouter>);
    expect(html).toContain('aria-label="打开成员"');
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toMatch(/wb-head-members[^"]*wb-desktop/);
  });

  it("room header members button omits aria-expanded until the drawer state is known", () => {
    const html = renderToStaticMarkup(<MemoryRouter><RoomHeader
      name="产品讨论" avatars={[]} pending={0} inspector={false} notifications={false} searchOpen={false}
      onSearch={vi.fn()} onNotify={vi.fn()} onInvite={vi.fn()} onMembers={vi.fn()} onInspector={vi.fn()}
    /></MemoryRouter>);
    expect(html).not.toContain("aria-expanded");
  });

  it("property: mentionText always yields a single-line @mention ending in one space", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 24), (name) => {
        const text = mentionText(name);
        expect(text.startsWith("@")).toBe(true);
        expect(text.endsWith(" ")).toBe(true);
        expect(text).not.toMatch(/[\n\r\t]/u);
        expect(text.slice(1, -1)).toBe(text.slice(1, -1).trim().replace(/\s+/gu, " "));
      }),
      { seed: propertySeed(18401), numRuns: PROPERTY_RUNS },
    );
  });

  it("property: assistantWorkLabel only returns the five plain labels", () => {
    const states = fc.constantFrom("idle", "working", "blocked", "needs_review") as fc.Arbitrary<SeatWorkState>;
    fc.assert(
      fc.property(states, fc.boolean(), (state, paused) => {
        expect(["空闲", "正在干活", "等你拍板", "等你验收", "已暂停"]).toContain(assistantWorkLabel(state, paused));
        if (paused) expect(assistantWorkLabel(state, paused)).toBe("已暂停");
      }),
      { seed: propertySeed(18402), numRuns: PROPERTY_RUNS },
    );
  });

  it("property: roomMembersSummary tallies never exceed the list lengths", () => {
    const human = fc.record({ id: fc.string({ minLength: 1, maxLength: 6 }), name: fc.string({ minLength: 0, maxLength: 6 }), online: fc.boolean() });
    const member = fc.record({
      id: fc.string({ minLength: 1, maxLength: 6 }),
      name: fc.string({ minLength: 0, maxLength: 6 }),
      origin: fc.constantFrom("cloud", "local") as fc.Arbitrary<"cloud" | "local">,
      originLabel: fc.string({ minLength: 0, maxLength: 6 }),
      workState: fc.constantFrom("idle", "working", "blocked", "needs_review") as fc.Arbitrary<SeatWorkState>,
      paused: fc.boolean(),
      editable: fc.boolean(),
    });
    fc.assert(
      fc.property(fc.array(human, { maxLength: 8 }), fc.array(member, { maxLength: 8 }), (humans, members) => {
        const summary = roomMembersSummary(humans, members);
        expect(summary.humans).toBe(humans.length);
        expect(summary.assistants).toBe(members.length);
        expect(summary.working + summary.needsAttention + summary.paused).toBeLessThanOrEqual(members.length);
        expect(summary.paused).toBe(members.filter((m) => m.paused).length);
      }),
      { seed: propertySeed(18403), numRuns: PROPERTY_RUNS },
    );
  });

  it("property: canMentionAssistant matches the paused/pending rule for any flags", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (paused, pending) => {
        expect(canMentionAssistant({ paused, pending })).toBe(!paused && !pending);
      }),
      { seed: propertySeed(18404), numRuns: PROPERTY_RUNS },
    );
  });

  it("renders role and attention summary pills when relevant counts are non-zero", () => {
    render({
      assistants: [
        assistant("a1", { workState: "blocked" }),
        assistant("a2", { pending: true }),
        assistant("a3", { paused: true }),
      ],
    });
    const pills = document.querySelector(".wb-members-drawer__pills")?.textContent ?? "";
    expect(pills).toContain("2 人在线");
    expect(pills).toContain("1 件待处理");
    expect(pills).toContain("1 位待入房");
    expect(pills).toContain("1 位已暂停");
  });

  it("hides summary pills completely when no humans or assistants exist", () => {
    render({ humans: [], assistants: [] });
    expect(document.querySelector(".wb-members-drawer__pills")).toBeNull();
  });

  it("orders owner first and needs-attention assistants ahead of idle or paused", () => {
    render({
      humans: [HUMAN_OFFLINE, HUMAN_ONLINE, HUMAN_ME],
      assistants: [
        assistant("paused", { name: "暂停甲", paused: true }),
        assistant("idle", { name: "空闲乙", workState: "idle" }),
        assistant("blocked", { name: "拍板丙", workState: "blocked" }),
      ],
    });
    const assistantRows = [...document.querySelectorAll<HTMLElement>(".wb-members-drawer__row--assistant")];
    expect(assistantRows.map((row) => row.getAttribute("data-work-state"))).toEqual(["blocked", "idle", "idle"]);
    expect(assistantRows[2]?.getAttribute("data-paused")).toBe("true");
    const firstHuman = document.querySelector(".wb-members-drawer__row strong")?.textContent ?? "";
    expect(firstHuman).toContain("房主");
  });

  it("traps focus inside the modal dialog and marks background room siblings inert", async () => {
    const background = document.createElement("div");
    const bgButton = document.createElement("button");
    bgButton.type = "button";
    bgButton.textContent = "背景按钮";
    background.appendChild(bgButton);
    document.body.appendChild(background);
    try {
      render();
      await vi.waitFor(() => {
        expect(document.activeElement).toBe(buttonByLabel("关闭成员列表"));
      });
      expect(
        background.hasAttribute("inert") || background.getAttribute("aria-hidden") === "true",
      ).toBe(true);
      expect(document.querySelectorAll("[data-base-ui-focus-guard]").length).toBeGreaterThanOrEqual(2);
    } finally {
      background.remove();
    }
  });

  it("restores focus to the desktop members button on close", async () => {
    const header = document.createElement("header");
    const membersBtn = document.createElement("button");
    membersBtn.type = "button";
    membersBtn.setAttribute("aria-label", "打开成员");
    header.appendChild(membersBtn);
    document.body.appendChild(header);

    try {
      let isOpen = true;
      const renderControlled = () => {
        act(() => root.render(
          <RoomMembersDrawer
            open={isOpen}
            humans={[HUMAN_ME]}
            assistants={[assistant("a1")]}
            onClose={() => {
              isOpen = false;
              renderControlled();
            }}
          />,
        ));
      };
      renderControlled();
      await vi.waitFor(() => {
        expect(document.activeElement).toBe(buttonByLabel("关闭成员列表"));
      });
      await act(async () => buttonByLabel("关闭成员列表").click());
      await vi.waitFor(() => {
        expect(document.activeElement).toBe(membersBtn);
      });
    } finally {
      header.remove();
    }
  });

  it("restores focus to the compact mobile overflow trigger when the desktop members button is unmounted", async () => {
    const header = document.createElement("header");
    const overflowBtn = document.createElement("button");
    overflowBtn.type = "button";
    overflowBtn.setAttribute("aria-label", "更多房间功能");
    header.appendChild(overflowBtn);
    document.body.appendChild(header);

    try {
      let isOpen = true;
      const renderControlled = () => {
        act(() => root.render(
          <RoomMembersDrawer
            open={isOpen}
            humans={[HUMAN_ME]}
            assistants={[assistant("a1")]}
            onClose={() => {
              isOpen = false;
              renderControlled();
            }}
          />,
        ));
      };
      renderControlled();
      await vi.waitFor(() => {
        expect(document.activeElement).toBe(buttonByLabel("关闭成员列表"));
      });
      await act(async () => {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
      });
      await vi.waitFor(() => {
        expect(document.activeElement).toBe(overflowBtn);
      });
    } finally {
      header.remove();
    }
  });

  it("uses no bare hex colors in RoomMembersDrawer.css", async () => {
    const fsSpecifier = ["node", "fs"].join(":");
    const fs = await import(fsSpecifier);
    const proc = (globalThis as { process?: { cwd(): string } }).process;
    if (!proc) throw new Error("missing node process");
    const css: unknown = fs.readFileSync(`${proc.cwd()}/src/components/room/RoomMembersDrawer.css`, "utf8");
    if (typeof css !== "string") throw new Error("could not read drawer css");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/i);
    expect(css).toMatch(/\.wb-members-drawer__overlay\s*\{[^}]*pointer-events:\s*auto/);
  });
});
