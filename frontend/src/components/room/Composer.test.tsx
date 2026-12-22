// @vitest-environment jsdom
import { act } from "react";
import type { ComponentProps } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { attemptSend, Composer, isSubmitKeyDown } from "./Composer";
import { ROOM_CHECKLIST_FOCUS_EVENT } from "./roomChecklistFocus";
import { draftStorageKey, openEncryptedDraft } from "../../lib/encryptedDrafts";
import { rememberFirstUnlockDraft } from "../../lib/xmtpUnlockSession";
import {
  parseEncryptedAttachmentMessage,
  serializeEncryptedAttachmentMessage,
  XmtpAttachmentMessageError,
} from "../../lib/xmtp/attachmentMessages";
import {
  activateWaitingDraftRoom,
  clearWaitingDraftRoomSlots,
  peekWaitingDraftForRoom,
} from "../../hooks/room/waitingDraftRoomSlots";

vi.mock("../../lib/xmtp/attachmentMessages", async () => {
  const actual = await vi.importActual<typeof import("../../lib/xmtp/attachmentMessages")>("../../lib/xmtp/attachmentMessages");
  return {
    ...actual,
    serializeEncryptedAttachmentMessage: vi.fn(actual.serializeEncryptedAttachmentMessage),
  };
});

function typeText(input: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
  if (!setter) throw new Error("Missing textarea value setter");
  act(() => {
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("isSubmitKeyDown", () => {
  it("sends on plain Enter", () => {
    expect(isSubmitKeyDown({ key: "Enter" })).toBe(true);
  });

  it("does not send on Shift+Enter", () => {
    expect(isSubmitKeyDown({ key: "Enter", shiftKey: true })).toBe(false);
  });

  it("does not send while an IME composition is active", () => {
    expect(
      isSubmitKeyDown({ key: "Enter", nativeEvent: { isComposing: true } }),
    ).toBe(false);
  });

  it("ignores other keys", () => {
    expect(isSubmitKeyDown({ key: "a" })).toBe(false);
    expect(isSubmitKeyDown({ key: "Tab" })).toBe(false);
  });
});

describe("attemptSend", () => {
  it("skips empty text without calling onSend", async () => {
    const onSend = vi.fn();
    expect(await attemptSend({ text: "   ", onSend })).toBe("skipped");
    expect(onSend).not.toHaveBeenCalled();
  });

  it("trims and sends, reporting sent on truthy result", async () => {
    const onSend = vi.fn(async () => true);
    expect(await attemptSend({ text: "  你好  ", onSend })).toBe("sent");
    expect(onSend).toHaveBeenCalledWith("你好");
  });

  it("reports failed when the send resolves false (retry keeps draft)", async () => {
    const onSend = vi.fn(async () => false);
    expect(await attemptSend({ text: "稍后再发", onSend })).toBe("failed");
  });

  it("reports failed when the send throws", async () => {
    const onSend = vi.fn(async () => {
      throw new Error("network down");
    });
    expect(await attemptSend({ text: "x", onSend })).toBe("failed");
  });
});

describe("Composer static markup", () => {
  it("renders the input paper without a glass wrapper", () => {
    const html = renderToStaticMarkup(<Composer disabled={false} onlineAgents={[]} onSend={() => true} />);
    expect(html).toContain('<div class="wb-composer">');
    expect(html).not.toContain("data-glass-scope");
  });

  it("renders a multiline textarea instead of a single-line input", () => {
    const html = renderToStaticMarkup(
      <Composer disabled={false} onlineAgents={[]} onSend={() => true} />,
    );
    expect(html).toContain("<textarea");
    expect(html).toContain("type=\"file\"");
    expect(html).toContain("aria-label=\"添加加密附件。支持图片与常见文件，单个文件最大 10 MB");
    expect(html).not.toContain("chat-input__send-error");
    expect(html).not.toContain("chat-input__reply-banner");
  });

  it("shows the replying banner with cancel affordance when a reply target is set", () => {
    const html = renderToStaticMarkup(
      <Composer
        disabled={false}
        onlineAgents={[]}
        onSend={() => true}
        replyTarget={{ id: "m1", senderName: "Alice", excerpt: "原消息摘录" }}
        onCancelReply={() => {}}
      />,
    );
    expect(html).toContain("chat-input__reply-banner");
    expect(html).toContain("回复 Alice：原消息摘录");
    expect(html).toContain("aria-label=\"取消回复\"");
  });

  it("renders mention chips for online agents", () => {
    const html = renderToStaticMarkup(
      <Composer disabled={false} onlineAgents={["agent-a", "agent-b"]} onSend={() => true} />,
    );
    expect(html).toContain("agent-a");
    expect(html).toContain("全体");
  });
});

describe("Composer adaptive height", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("grows with multiline content and caps at 160px with internal scrolling", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      if (!input) throw new Error("Missing composer textarea");
      let measuredHeight = 96;
      Object.defineProperty(input, "scrollHeight", { configurable: true, get: () => measuredHeight });

      typeText(input, "第一行\n第二行\n第三行");
      expect(input.style.height).toBe("96px");
      expect(input.style.overflowY).toBe("hidden");

      measuredHeight = 220;
      typeText(input, "第一行\n第二行\n第三行\n第四行\n第五行\n第六行\n第七行\n第八行");
      expect(input.style.height).toBe("160px");
      expect(input.style.overflowY).toBe("auto");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});

describe("Composer send state", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("moves from empty to ready to sending and resets after a successful send", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    let finishSend: ((value: boolean) => void) | undefined;
    const send = vi.fn(() => new Promise<boolean>((resolve) => { finishSend = resolve; }));

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");

      expect(button.dataset.state).toBe("empty");
      expect(button.disabled).toBe(true);

      typeText(input, "请总结这条讨论");
      expect(button.dataset.state).toBe("ready");
      expect(button.disabled).toBe(false);

      act(() => button.click());
      expect(send).toHaveBeenCalledWith("请总结这条讨论", "human");
      expect(button.dataset.state).toBe("sending");
      expect(button.getAttribute("aria-busy")).toBe("true");
      expect(button.querySelector(".wb-send__spinner")).not.toBeNull();
      expect(button.disabled).toBe(true);

      await act(async () => {
        finishSend?.(true);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(input.value).toBe("");
      expect(button.dataset.state).toBe("empty");
      expect(button.querySelector(".wb-send__spinner")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});


async function flushAsync(rounds = 4) {
  for (let index = 0; index < rounds; index += 1) {
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

async function flushUntil(check: () => boolean, description: string, timeoutMs = 2000) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started >= timeoutMs) throw new Error(`Timed out waiting for ${description}`);
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

describe("Composer recovery center", () => {
  function renderComposer(send: ComponentProps<typeof Composer>["onSend"]) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() => root.render(<Composer disabled={false} onlineAgents={[]} candidates={[]} onSend={send} />));
    const input = host.querySelector<HTMLTextAreaElement>("textarea");
    const sendButton = host.querySelector<HTMLButtonElement>(".wb-send");
    if (!input || !sendButton) throw new Error("Missing composer controls");
    return { host, root, input, sendButton };
  }

  function enter(input: HTMLTextAreaElement) {
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  }

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("keeps the draft after a failed send, explains it plainly, and retries the same message", async () => {
    const send = vi.fn()
      .mockImplementationOnce(() => false)
      .mockImplementationOnce(() => true);
    const { host, root, input, sendButton } = renderComposer(send);
    try {
      typeText(input, "这句话发送失败后也不能丢");
      await act(async () => { sendButton.click(); });
      await flushUntil(() => host.textContent?.includes("这条消息没有发出去") === true, "send failure recovery bar");

      expect(input.value).toBe("这句话发送失败后也不能丢");
      expect(host.textContent).toContain("内容已保留在输入框里，可以重新发送。");
      expect(host.textContent).toContain("保存草稿并关闭");
      expect(host.textContent).not.toMatch(/network|offline|token|RPC|WebSocket/iu);

      const retry = [...host.querySelectorAll<HTMLButtonElement>(".composer-recovery__action")]
        .find((button) => button.textContent?.includes("重新发送"));
      expect(retry?.disabled).toBe(false);
      await act(async () => { retry?.click(); });
      await flushUntil(() => send.mock.calls.length === 2, "retry send");
      expect(send.mock.calls[1]?.[0]).toBe("这句话发送失败后也不能丢");
      await flushUntil(() => input.value === "", "successful retry clears only the unchanged draft");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("closes the recovery bar only after keeping the draft in the composer", async () => {
    const send = vi.fn(() => false);
    const { host, root, input, sendButton } = renderComposer(send);
    try {
      typeText(input, "先存下来，稍后继续写");
      await act(async () => { sendButton.click(); });
      await flushUntil(() => host.textContent?.includes("这条消息没有发出去") === true, "send failure recovery bar");
      const close = [...host.querySelectorAll<HTMLButtonElement>(".composer-recovery__action")]
        .find((button) => button.textContent?.includes("保存草稿并关闭"));
      await act(async () => { close?.click(); });
      expect(host.querySelector(".composer-recovery")).toBeNull();
      expect(input.value).toBe("先存下来，稍后继续写");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("protects an offline draft and offers one-click resend when connectivity returns", async () => {
    let online = true;
    vi.spyOn(navigator, "onLine", "get").mockImplementation(() => online);
    const send = vi.fn(() => true);
    const { host, root, input } = renderComposer(send);
    try {
      online = false;
      act(() => { window.dispatchEvent(new Event("offline")); });
      expect(host.textContent).toContain("网络已断开");

      typeText(input, "离线时写下的重要草稿");
      await act(async () => { enter(input); });
      expect(send).not.toHaveBeenCalled();
      expect(input.value).toBe("离线时写下的重要草稿");
      expect(host.textContent).toContain("你写的内容会保留在这里");
      const disabledRetry = host.querySelector<HTMLButtonElement>(".composer-recovery__action--primary");
      expect(disabledRetry?.disabled).toBe(true);

      online = true;
      act(() => { window.dispatchEvent(new Event("online")); });
      await flushUntil(() => host.textContent?.includes("网络已恢复") === true, "online recovery notice");
      expect(host.textContent).toContain("草稿还在输入框里，现在可以重新发送。");
      const retry = host.querySelector<HTMLButtonElement>(".composer-recovery__action--primary");
      expect(retry?.disabled).toBe(false);
      await act(async () => { retry?.click(); });
      await flushUntil(() => send.mock.calls.length === 1, "offline draft resend");
      expect(send).toHaveBeenCalledWith("离线时写下的重要草稿", "human");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});

describe("Composer input synchronization", () => {
  afterEach(() => {
    localStorage.clear();
    clearWaitingDraftRoomSlots();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("keeps pasted long text, send state, and auto height in sync even when the controlled change event is swallowed", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const longText = `## 上线检查\n\n${"这是一段需要粘贴的长文本。".repeat(12)}`;

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");
      Object.defineProperty(input, "scrollHeight", { configurable: true, get: () => 96 });

      act(() => {
        input.dispatchEvent(new Event("paste", { bubbles: true }));
        input.value = longText;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });

      expect(input.value).toBe(longText);
      expect(button.dataset.state).toBe("ready");
      expect(button.disabled).toBe(false);
      expect(input.style.height).toBe("96px");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("restores an encrypted draft into a ready send state", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const roomId = "room-draft-restore";
    const identityAddress = "0xabc0000000000000000000000000000000000001";
    const material = "draft-key-material";
    const draft = "这是上次没有发出的草稿";
    openEncryptedDraft({ roomId, identityAddress }, material)?.save(draft);

    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true}
        roomId={roomId} identityAddress={identityAddress} draftKeyMaterial={material} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");
      await flushUntil(() => input.value === draft, "encrypted draft restoration");
      expect(input.value).toBe(draft);
      expect(button.dataset.state).toBe("ready");
      expect(button.disabled).toBe(false);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("restores a room-scoped waiting draft, consumes the plaintext memory copy, and stores only ciphertext", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const roomId = "room-waiting-draft-restore";
    const identityAddress = "0xabc00000000000000000000000000000000000aa";
    const material = "waiting-draft-key-material";
    const draft = "解锁等待期间不能丢的草稿";
    activateWaitingDraftRoom(roomId);
    rememberFirstUnlockDraft(draft);

    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true}
        roomId={roomId} identityAddress={identityAddress} draftKeyMaterial={material} encrypted />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      if (!input) throw new Error("Missing composer textarea");
      await flushUntil(() => input.value === draft, "waiting draft restoration");
      expect(peekWaitingDraftForRoom(roomId)).toBe("");
      await flushUntil(() => Boolean(Object.keys(localStorage).find((key) => key.startsWith(draftStorageKey({ roomId, identityAddress })))), "waiting draft ciphertext autosave");
      const stored = Object.values(localStorage).join("\n");
      expect(stored).toBeTruthy();
      expect(stored).not.toContain(draft);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("does not restore a waiting draft into a different room", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const draft = "只属于房间 B 的等待草稿";
    activateWaitingDraftRoom("room-b");
    rememberFirstUnlockDraft(draft);
    activateWaitingDraftRoom("room-a");

    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true}
        roomId="room-a" identityAddress="0xabc00000000000000000000000000000000000ab" draftKeyMaterial="material" encrypted />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      if (!input) throw new Error("Missing composer textarea");
      await flushAsync(3);
      expect(input.value).toBe("");
      expect(input.value).not.toContain(draft);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("immediately replaces an old draft and leaves no draft after a successful send", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const roomId = "room-draft-send-race";
    const identityAddress = "0xabc0000000000000000000000000000000000002";
    const material = "draft-key-material-race";
    openEncryptedDraft({ roomId, identityAddress }, material)?.save("不应恢复的旧草稿");

    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true}
        roomId={roomId} identityAddress={identityAddress} draftKeyMaterial={material} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");
      expect(input.value).toBe("不应恢复的旧草稿");
      typeText(input, "先发出这条新消息");
      expect(openEncryptedDraft({ roomId, identityAddress }, material)?.text).toBe("先发出这条新消息");
      await act(async () => { button.click(); });
      await flushAsync(2);
      expect(input.value).toBe("");
      expect(button.dataset.state).toBe("empty");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("does not send during IME composition and becomes ready at composition end", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const send = vi.fn(() => true);
    const key = (input: HTMLTextAreaElement, isComposing: boolean) => input.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Enter", isComposing, bubbles: true, cancelable: true }),
    );

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");

      typeText(input, "拼音输入");
      act(() => { key(input, true); });
      expect(send).not.toHaveBeenCalled();
      expect(button.dataset.state).toBe("ready");

      act(() => {
        input.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true, data: "拼音输入" }));
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });
      expect(input.value).toBe("拼音输入");
      expect(button.dataset.state).toBe("ready");

      await act(async () => { key(input, false); });
      expect(send).toHaveBeenCalledWith("拼音输入", "human");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("clears the previous room input when the room scope changes", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true} roomId="room-a" />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");
      typeText(input, "房间 A 的草稿");
      expect(button.dataset.state).toBe("ready");

      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true} roomId="room-b" />));
      expect(input.value).toBe("");
      expect(button.dataset.state).toBe("empty");
      expect(button.disabled).toBe(true);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});

describe("Composer 2.0 pills intents and actions", () => {
  function key(input: HTMLTextAreaElement, name: string, init: KeyboardEventInit = {}) {
    input.dispatchEvent(new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true, ...init }));
  }

  function renderComposer(send = vi.fn(() => true), options: { encrypted?: boolean; roomId?: string; candidates?: ComponentProps<typeof Composer>["candidates"] } = {}) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() => root.render(<Composer disabled={false} onlineAgents={[]} candidates={options.candidates ?? [
      { id: "muse", name: "Muse", actor: "cloud", disabled: false },
      { id: "lin", name: "林溪", actor: "human", disabled: false },
    ]} onSend={send} encrypted={options.encrypted} roomId={options.roomId} />));
    const input = host.querySelector<HTMLTextAreaElement>("textarea");
    if (!input) throw new Error("Missing composer textarea");
    return { host, root, input, send };
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("turns selected mentions into removable pills and serializes them as mention prefixes", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "@");
      act(() => key(input, "Enter"));
      expect(input.value).toBe("");
      expect(host.textContent).toContain("给 Muse");

      typeText(input, "@林");
      act(() => key(input, "Enter"));
      expect(host.textContent).toContain("给 林溪");

      act(() => key(input, "Backspace"));
      expect(host.textContent).not.toContain("给 林溪");
      const remove = [...host.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.getAttribute("aria-label") === "不再发给 Muse");
      act(() => remove?.click());
      expect(host.textContent).not.toContain("给 Muse");

      typeText(input, "@");
      act(() => key(input, "Enter"));
      typeText(input, "请整理成结果");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenLastCalledWith("@Muse 请整理成结果", "human");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("preserves reverse Tab and toggles chat and handoff with Alt+M and sends plain Chinese handoff framing", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      expect(input.placeholder).toContain("发消息");
      act(() => key(input, "Tab", { shiftKey: true }));
      expect(input.placeholder).toContain("发消息");
      expect(host.textContent).toContain("只聊天");
      expect(host.querySelector('button[aria-label="发送"]')?.textContent).toContain("发送");
      act(() => key(input, "m", { code: "KeyM", altKey: true }));
      expect(input.placeholder).toBe("说清要助手做成什么样…");
      expect(host.textContent).toContain("当前是交办方式");
      expect(host.textContent).toContain("交给助手做");
      expect(host.querySelector('button[aria-label="交办"]')).not.toBeNull();
      expect(host.querySelector('button[aria-label="交办"]')?.textContent).toContain("交办");

      typeText(input, "请把这三项整理成今天能验收的结果");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith(
        "【交办】请把这三项整理成今天能验收的结果。\n完成后请告诉我：做成了什么、还需要我决定什么、下一步是什么。",
        "human",
      );
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("does not trap Enter when every matching mention is paused", async () => {
    const { host, root, input, send } = renderComposer(vi.fn(() => true), {
      candidates: [{ id: "codex", name: "Codex", actor: "local", disabled: true }],
    });
    try {
      typeText(input, "@Codex");
      expect(document.body.querySelector('.wb-mentions [role="option"][disabled]')?.textContent).toContain("已暂停");
      expect(input.getAttribute("aria-activedescendant")).toBeNull();

      await act(async () => key(input, "Enter"));

      expect(send).toHaveBeenCalledWith("@Codex", "human");
      expect(input.value).toBe("");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("keeps focus in the input after Escape closes the mention picker", async () => {
    const { host, root, input } = renderComposer();
    try {
      input.focus();
      typeText(input, "@");
      expect(document.body.querySelector(".wb-mentions")).not.toBeNull();

      act(() => key(input, "Escape"));

      expect(document.body.querySelector(".wb-mentions")).toBeNull();
      expect(document.activeElement).toBe(input);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("opens the plain-Chinese action menu on slash and supports arrows Enter and Escape", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "/");
      const menuShell = document.body.querySelector(".composer-command-menu-shell");
      expect(menuShell?.parentElement).toBe(document.body);
      expect(host.querySelector(".composer-command-menu-shell")).toBeNull();
      const menuText = document.body.querySelector(".composer-command-menu")?.textContent ?? "";
      expect(input.getAttribute("role")).toBeNull();
      expect(input.getAttribute("aria-autocomplete")).toBe("list");
      expect(input.getAttribute("aria-haspopup")).toBe("listbox");
      expect(input.getAttribute("aria-controls")).toBe(document.body.querySelector(".composer-command-menu")?.id);
      expect(input.getAttribute("aria-activedescendant")).toBe(document.body.querySelector('.composer-command-menu [aria-selected="true"]')?.id);
      expect(menuText).toContain("叫所有助手报进度");
      expect(menuText).toContain("打开核对清单");
      expect(menuText).toContain("传加密文件");
      expect(menuText).toContain("切到交办模式");
      expect(menuText).toContain("记为待办");
      expect(document.body.querySelector(".composer-command-menu-shell .lg-drawn")).toBeNull();
      expect(host.querySelector(".wb-composer__hint")?.textContent).toContain("/ 快捷动作 · @ 喊助手 · Enter 发送");
      act(() => key(input, "Enter", { ctrlKey: true }));
      expect(input.value).toBe("/");
      expect(send).not.toHaveBeenCalled();
      expect(menuText).not.toMatch(/slash|command|intent|protocol|XMTP|payload|token|RPC|WebSocket/iu);

      for (let index = 0; index < 5; index += 1) act(() => key(input, "ArrowDown"));
      act(() => key(input, "Enter"));
      expect(input.value).toBe("/搜索 ");
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();

      typeText(input, "/");
      input.focus();
      act(() => key(input, "Escape"));
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();
      expect(input.getAttribute("aria-controls")).toBeNull();
      expect(input.getAttribute("aria-activedescendant")).toBeNull();
      expect(document.activeElement).toBe(input);

      typeText(input, "/");
      for (let index = 0; index < 7; index += 1) act(() => key(input, "ArrowDown"));
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("/锁定", "human");
      expect(input.value).toBe("");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("sends the all-assistant progress prompt directly from the slash menu", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "/");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("@全体 请用两句话报进度：做完了什么、卡在哪里、下一步是什么。", "human");
      expect(input.value).toBe("");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });


  it("opens the checklist and reaches the encrypted attachment picker from slash actions", async () => {
    const { host, root, input } = renderComposer(vi.fn(() => true), { encrypted: true, roomId: "room-slash" });
    const focuses: Array<{ roomId?: string; itemId?: string }> = [];
    const onFocus = (event: Event) => focuses.push((event as CustomEvent).detail);
    window.addEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocus);
    try {
      typeText(input, "/清单");
      const openChecklist = [...document.body.querySelectorAll<HTMLButtonElement>(".composer-command-menu [role=option]")]
        .find((button) => button.textContent?.includes("打开核对清单"));
      await act(async () => openChecklist?.click());
      expect(input.value).toBe("");
      expect(focuses).toEqual([{ roomId: "room-slash" }]);
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();

      const trigger = host.querySelector<HTMLButtonElement>(".composer-attachment-dock__trigger");
      const triggerClicks = vi.fn();
      trigger?.addEventListener("click", triggerClicks);
      typeText(input, "/文件");
      const attachment = [...document.body.querySelectorAll<HTMLButtonElement>(".composer-command-menu [role=option]")]
        .find((button) => button.textContent?.includes("传加密文件"));
      await act(async () => attachment?.click());
      expect(input.value).toBe("");
      expect(triggerClicks).toHaveBeenCalledTimes(1);
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();
    } finally {
      window.removeEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocus);
      act(() => root.unmount());
      host.remove();
    }
  });

  it("toggles handoff back to chat from the slash action", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      act(() => key(input, "Tab", { shiftKey: true }));
      expect(input.placeholder).toContain("发消息");
      act(() => key(input, "m", { code: "KeyM", altKey: true }));
      expect(input.placeholder).toBe("说清要助手做成什么样…");
      typeText(input, "/交办");
      await act(async () => key(input, "Enter"));
      expect(send).not.toHaveBeenCalled();
      expect(input.value).toBe("");
      expect(input.placeholder).toContain("发消息，输入 @ 呼叫助手");
      expect(host.textContent).toContain("当前是聊天方式");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("passes exact slash actions through and never eats unknown slash text", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "/待办 确认价格");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("/待办 确认价格", "human");
      expect(input.value).toBe("");

      typeText(input, "/foo 不要丢");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("/foo 不要丢", "human");

      typeText(input, "请看 https://example.com/a/b 和 2026/11/30");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("请看 https://example.com/a/b 和 2026/11/30", "human");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("switches into handoff mode when the exact handoff action is typed", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "/交办");
      await act(async () => key(input, "Enter"));
      expect(send).not.toHaveBeenCalled();
      expect(input.value).toBe("");
      expect(input.placeholder).toBe("说清要助手做成什么样…");
      expect(host.textContent).toContain("当前是交办方式");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("executes a command on a later line without swallowing the rest of the draft", async () => {
    const { host, root, input, send } = renderComposer();
    try {
      typeText(input, "前面要保留\n/搜索 价格\n后面也要保留");
      await act(async () => key(input, "Enter"));
      expect(send).toHaveBeenCalledWith("/搜索 价格", "human");
      expect(input.value).toBe("前面要保留\n后面也要保留");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});


describe("Composer encrypted attachments", () => {
  function attachmentFile(name: string, text: string) {
    const file = new File([text], name, { type: "text/plain" });
    const bytes = new TextEncoder().encode(text);
    Object.defineProperty(file, "arrayBuffer", {
      configurable: true,
      value: async () => {
        const copy = new ArrayBuffer(bytes.byteLength);
        new Uint8Array(copy).set(bytes);
        return copy;
      },
    });
    return file;
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("stages a local encrypted attachment, previews it, and writes request-changes text without sending secrets", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const send = vi.fn(() => true);
    const patch = "--- a/a.ts\n+++ b/a.ts\n@@ -1 +1 @@\n-old value\n+new value\n";

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} encrypted />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!input || !fileInput) throw new Error("Missing composer inputs");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("change.diff", patch)] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.textContent?.includes("已在这台设备加密") === true, "pending attachment pill");
      expect(send).not.toHaveBeenCalled();
      expect(host.textContent).toContain("change.diff");

      const open = [...host.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.getAttribute("aria-label") === "查看加密附件 change.diff");
      act(() => open?.click());
      await flushUntil(() => document.body.textContent?.includes("这份代码变更涉及 1 个文件") === true, "local attachment review");
      expect(document.body.textContent).toContain("old value");
      expect(document.body.textContent).toContain("new value");

      const reject = [...document.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.textContent === "打回修改");
      await act(async () => reject?.click());
      await flushUntil(() => input.value.includes("请修改这份代码变更：change.diff"), "request changes draft");
      expect(send).not.toHaveBeenCalled();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("releases the send gate after an oversized attachment validation failure so a smaller message can send", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const send = vi.fn((_content: string) => true);

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} encrypted />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!input || !fileInput) throw new Error("Missing composer inputs");
      act(() => {
        Object.defineProperty(fileInput, "files", {
          configurable: true,
          value: [attachmentFile("too-large.bin", "small local content")],
        });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.textContent?.includes("已在这台设备加密") === true, "oversized attachment staging");
      vi.mocked(serializeEncryptedAttachmentMessage).mockImplementationOnce(() => {
        throw new XmtpAttachmentMessageError("transport_too_large", "这条消息连同附件太大，暂时不能保证送达。请把附件分成几个小文件，或把文字缩短后再试。");
      });
      const sendButton = [...host.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.getAttribute("aria-label") === "发送");
      await act(async () => sendButton?.click());
      await flushUntil(() => host.textContent?.includes("不能保证送达") === true, "oversized attachment validation error");
      expect(send).not.toHaveBeenCalled();
      expect(sendButton?.dataset.state).not.toBe("sending");

      const remove = [...host.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.getAttribute("aria-label") === "移除附件 too-large.bin");
      act(() => remove?.click());
      typeText(input, "删减后的普通消息");
      await act(async () => sendButton?.click());
      await flushUntil(() => send.mock.calls.length === 1, "smaller message send after validation failure");
      expect(send.mock.calls[0]?.[0]).toBe("删减后的普通消息");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("sends an attachment-only message as one protected envelope and clears the staged file", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const send = vi.fn((_content: string) => true);
    const patch = "--- a/a.ts\n+++ b/a.ts\n@@ -1 +1 @@\n-old value\n+new value\n";

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} encrypted />));
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("change.diff", patch)] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.textContent?.includes("已在这台设备加密") === true, "pending attachment pill");
      const sendButton = [...host.querySelectorAll<HTMLButtonElement>("button")]
        .find((button) => button.getAttribute("aria-label") === "发送");
      expect(sendButton?.disabled).toBe(false);
      await act(async () => sendButton?.click());
      await flushUntil(() => send.mock.calls.length === 1, "attachment send");

      const outbound = String(send.mock.calls[0]?.[0] ?? "");
      expect(outbound).not.toContain("old value");
      expect(outbound).not.toContain("new value");
      expect(outbound).not.toContain("change.diff\n");
      const parsed = parseEncryptedAttachmentMessage(outbound);
      expect(parsed.kind).toBe("attachment");
      if (parsed.kind !== "attachment") throw new Error("Missing attachment envelope");
      expect(parsed.message.text).toBe("");
      expect(parsed.message.attachment.fileName).toBe("change.diff");
      expect(host.textContent).not.toContain("已在这台设备加密");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});

describe("Composer Wave118C keyboard polish", () => {
  function key118(input: HTMLTextAreaElement, name: string, init: KeyboardEventInit = {}) {
    input.dispatchEvent(new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true, ...init }));
  }
  function render118(send = vi.fn(() => true)) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() => root.render(<Composer disabled={false} onlineAgents={[]} candidates={[
      { id: "muse", name: "Muse", actor: "cloud", disabled: false },
    ]} onSend={send} />));
    const input = host.querySelector<HTMLTextAreaElement>("textarea");
    if (!input) throw new Error("Missing composer textarea");
    return { host, root, input, send };
  }
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it("stays on the same slash query after Escape until text or cursor changes", async () => {
    const { host, root, input } = render118();
    try {
      typeText(input, "/");
      expect(document.body.querySelector(".composer-command-menu")).not.toBeNull();
      act(() => key118(input, "Escape"));
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();
      // A plain re-render without a text/cursor change must not reopen it.
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} candidates={[
        { id: "muse", name: "Muse", actor: "cloud", disabled: false },
      ]} onSend={vi.fn(() => true)} />));
      expect(document.body.querySelector(".composer-command-menu")).toBeNull();
      typeText(input, "/搜");
      expect(document.body.querySelector(".composer-command-menu")).not.toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("exposes intent as a radiogroup and moves with Home/End arrows", async () => {
    const { host, root, input } = render118();
    try {
      const group = host.querySelector('[role="radiogroup"]');
      expect(group?.getAttribute("aria-label")).toBe("选择发送方式");
      const chat = host.querySelector<HTMLButtonElement>('[data-intent="chat"]');
      const handoff = host.querySelector<HTMLButtonElement>('[data-intent="handoff"]');
      expect(chat?.getAttribute("aria-checked")).toBe("true");
      expect(handoff?.getAttribute("aria-checked")).toBe("false");
      expect(input.placeholder).toContain("发消息");
      act(() => handoff?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true, cancelable: true })));
      expect(input.placeholder).toContain("发消息");
      act(() => chat?.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true, cancelable: true })));
      expect(input.placeholder).toBe("说清要助手做成什么样…");
      act(() => handoff?.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true, cancelable: true })));
      expect(input.placeholder).toContain("发消息，输入 @ 呼叫助手");
      expect(host.textContent).toContain("当前是聊天方式");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("does not choose a slash action while IME composition is active", async () => {
    const { host, root, input, send } = render118();
    try {
      typeText(input, "/");
      const before = input.value;
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true, cancelable: true })));
      expect(input.value).toBe(before);
      expect(send).not.toHaveBeenCalled();
      expect(document.body.querySelector(".composer-command-menu")).not.toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it.each([
    { name: "Enter", options: { shiftKey: true }, label: "Shift+Enter" },
    { name: "Enter", options: { isComposing: true }, label: "Enter during composition" },
    { name: "Escape", options: {}, label: "Escape without a menu" },
  ])("keeps the handoff draft and focus on $label", ({ name, options }) => {
    const { host, root, input, send } = render118();
    try {
      input.focus();
      act(() => key118(input, "m", { code: "KeyM", altKey: true }));
      typeText(input, "请再核对手机上的登录提示");
      act(() => key118(input, name, options));
      expect(send).not.toHaveBeenCalled();
      expect(input.value).toBe("请再核对手机上的登录提示");
      expect(document.activeElement).toBe(input);
      expect(host.querySelector('[role="status"]')?.textContent).toBe("当前是交办方式");
    } finally { act(() => root.unmount()); host.remove(); }
  });
});

describe("Composer Wave188C capsules and attachment strip", () => {
  function attachmentFile(name: string, text: string, type = "text/plain") {
    const file = new File([text], name, { type });
    const bytes = new TextEncoder().encode(text);
    Object.defineProperty(file, "arrayBuffer", {
      configurable: true,
      value: async () => {
        const copy = new ArrayBuffer(bytes.byteLength);
        new Uint8Array(copy).set(bytes);
        return copy;
      },
    });
    return file;
  }

  function render188(props: Partial<ComponentProps<typeof Composer>> = {}) {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const send = vi.fn(() => true);
    act(() => root.render(
      <Composer
        disabled={false}
        onlineAgents={[]}
        candidates={[
          { id: "all", name: "全体", actor: "shortcut", disabled: false },
          { id: "muse", name: "Muse", actor: "cloud", disabled: false },
          { id: "lin", name: "林溪", actor: "human", disabled: false },
        ]}
        onSend={send}
        {...props}
      />,
    ));
    const input = host.querySelector<HTMLTextAreaElement>("textarea");
    if (!input) throw new Error("Missing composer textarea");
    return { host, root, input, send };
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("renders plain-Chinese @ 选助手 and / 常用动作 capsules with closed aria-expanded state", () => {
    const { host, root } = render188();
    try {
      const mentionBtn = host.querySelector<HTMLButtonElement>(".wb-mention-trigger");
      const actionBtn = host.querySelector<HTMLButtonElement>(".wb-action-trigger");
      expect(mentionBtn?.textContent).toContain("选助手");
      expect(mentionBtn?.getAttribute("aria-label")).toBe("提及成员");
      expect(mentionBtn?.getAttribute("aria-expanded")).toBe("false");
      expect(actionBtn?.textContent).toContain("常用动作");
      expect(actionBtn?.getAttribute("aria-label")).toBe("常用动作");
      expect(actionBtn?.getAttribute("aria-expanded")).toBe("false");
      expect(host.textContent).not.toMatch(/\b(?:AES|XMTP|vault|blob|payload|MIME)\b/iu);
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("opens the mention picker via the @ 选助手 capsule and toggles aria-expanded", () => {
    const { host, root, input } = render188();
    try {
      const mentionBtn = host.querySelector<HTMLButtonElement>(".wb-mention-trigger");
      act(() => mentionBtn?.click());
      expect(input.value).toBe("@");
      expect(mentionBtn?.getAttribute("aria-expanded")).toBe("true");
      expect(mentionBtn?.dataset.active).toBe("true");
      expect(mentionBtn?.getAttribute("aria-controls")).toBe(document.body.querySelector(".wb-mentions")?.id);
      expect(host.querySelector(".wb-action-trigger")?.getAttribute("aria-expanded")).toBe("false");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("opens the slash menu via the / 常用动作 capsule without losing an existing draft", () => {
    const { host, root, input } = render188();
    try {
      typeText(input, "先保留这段讨论内容");
      const actionBtn = host.querySelector<HTMLButtonElement>(".wb-action-trigger");
      act(() => actionBtn?.click());
      expect(input.value).toBe("先保留这段讨论内容\n/");
      expect(actionBtn?.getAttribute("aria-expanded")).toBe("true");
      expect(actionBtn?.dataset.active).toBe("true");
      expect(document.body.querySelector(".composer-command-menu")).not.toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("re-focuses an already open slash query instead of inserting a second slash", () => {
    const { host, root, input } = render188();
    try {
      typeText(input, "/搜");
      const actionBtn = host.querySelector<HTMLButtonElement>(".wb-action-trigger");
      act(() => actionBtn?.click());
      expect(input.value).toBe("/搜");
      expect(document.body.querySelector(".composer-command-menu")).not.toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("disables both quick capsules when composer is disabled", () => {
    const { host, root } = render188({ disabled: true });
    try {
      expect(host.querySelector<HTMLButtonElement>(".wb-mention-trigger")?.disabled).toBe(true);
      expect(host.querySelector<HTMLButtonElement>(".wb-action-trigger")?.disabled).toBe(true);
      expect(host.querySelector<HTMLButtonElement>(".wb-mention-trigger")?.getAttribute("aria-expanded")).toBe("false");
      expect(host.querySelector<HTMLButtonElement>(".wb-action-trigger")?.getAttribute("aria-expanded")).toBe("false");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("shows Shift+Enter newline hint and updates Enter verb for handoff mode", () => {
    const { host, root } = render188();
    try {
      const hint = host.querySelector(".wb-composer__hint");
      expect(hint?.textContent).toContain("/ 快捷动作 · @ 喊助手 · Enter 发送");
      expect(hint?.textContent).toContain("Shift+Enter 换行");

      act(() => host.querySelector<HTMLButtonElement>('[data-intent="handoff"]')?.click());
      expect(hint?.textContent).toContain("Enter 交办");
      expect(hint?.textContent).toContain("Shift+Enter 换行");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("shows a calm line counter for multiline drafts and flags long drafts", () => {
    const { host, root, input } = render188();
    try {
      expect(host.querySelector(".wb-composer__draft-stat")?.textContent).toBe("");
      typeText(input, "第一行\n第二行\n第三行");
      expect(host.querySelector(".wb-composer__draft-stat")?.textContent).toBe("3 行");
      expect(host.querySelector(".wb-composer__draft-stat--long")).toBeNull();

      typeText(input, "长".repeat(420));
      expect(host.querySelector(".wb-composer__draft-stat--long")?.textContent).toBe("1 行 · 420 字");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("labels assistant, human, and all-shortcut recipient pills distinctly", () => {
    const { host, root, input } = render188();
    try {
      typeText(input, "@全体");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
      typeText(input, "@Muse");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
      typeText(input, "@林溪");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));

      expect(host.querySelector(".composer-pill--all")?.textContent).toContain("给 全体");
      expect(host.querySelector(".composer-pill--assistant")?.textContent).toContain("助手");
      expect(host.querySelector(".composer-pill--human")?.textContent).toContain("成员");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("renders the encrypted attachment strip with filename, size, kind label, and exact plain-language privacy note", async () => {
    const { host, root } = render188({ encrypted: true });
    try {
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      const content = "--- a/demo.ts\n+++ b/demo.ts\n@@ -1 +1 @@\n-old\n+new\n".repeat(40);
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("plan.diff", content)] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.querySelector(".composer-attachment-strip") !== null, "encrypted attachment strip");

      const stripText = host.querySelector(".composer-attachment-strip")?.textContent ?? "";
      expect(stripText).toContain("文件会先在这台电脑上加锁，再发给房间里的人");
      expect(stripText).toContain("plan.diff");
      expect(stripText).toContain("改动");
      expect(stripText).toContain("已在这台设备加密 · 点击查看");
      expect(stripText).toMatch(/\d+(?:\.\d+)?\s*(?:B|KB|MB)/u);
      expect(stripText).not.toMatch(/\b(?:AES|XMTP|vault|blob|payload|MIME)\b/iu);
      expect(host.querySelector('.composer-attachment-pill[data-kind="code"]')).not.toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("classifies image attachments in the strip and removes cleanly on one click", async () => {
    const { host, root } = render188({ encrypted: true });
    try {
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("mockup.png", "png-data", "image/png")] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.querySelector('.composer-attachment-pill[data-kind="image"]') !== null, "image attachment chip");
      expect(host.querySelector(".composer-attachment-strip")?.textContent).toContain("图片");

      const remove = host.querySelector<HTMLButtonElement>('button[aria-label="移除附件 mockup.png"]');
      act(() => remove?.click());
      expect(host.querySelector(".composer-attachment-strip")).toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("removes the encrypted attachment strip after switching rooms", async () => {
    const { host, root } = render188({ encrypted: true, roomId: "room-one" });
    try {
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("secret.pdf", "pdf-bytes", "application/pdf")] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.querySelector(".composer-attachment-strip") !== null, "attachment strip before room switch");

      act(() => root.render(
        <Composer disabled={false} onlineAgents={[]} encrypted roomId="room-two" onSend={vi.fn(() => true)} />,
      ));
      expect(host.querySelector(".composer-attachment-strip")).toBeNull();
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("renders zero inline style attributes outside the autosized textarea across composer states", async () => {
    const { host, root, input } = render188({ encrypted: true });
    try {
      expect(host.querySelectorAll("[style]:not(textarea)")).toHaveLength(0);
      act(() => host.querySelector<HTMLButtonElement>(".wb-action-trigger")?.click());
      expect(host.querySelectorAll("[style]:not(textarea)")).toHaveLength(0);
      typeText(input, "");
      act(() => host.querySelector<HTMLButtonElement>('[data-intent="handoff"]')?.click());
      expect(host.querySelectorAll("[style]:not(textarea)")).toHaveLength(0);
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("disables the attachment dock trigger when the room is not encrypted", () => {
    const { host, root } = render188({ encrypted: false });
    try {
      expect(host.querySelector<HTMLButtonElement>(".composer-attachment-dock__trigger")?.disabled).toBe(true);
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("keeps a staged encrypted attachment visible after a failed send attempt", async () => {
    const send = vi.fn(() => false);
    const { host, root } = render188({ encrypted: true, onSend: send });
    try {
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("report.txt", "encrypted body")] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.querySelector(".composer-attachment-strip") !== null, "staged attachment before failure");
      const sendButton = host.querySelector<HTMLButtonElement>(".wb-send");
      await act(async () => { sendButton?.click(); });
      await flushUntil(() => host.textContent?.includes("这条消息没有发出去") === true, "send failure bar");
      expect(host.querySelector(".composer-attachment-strip")).not.toBeNull();
      expect(host.querySelector(".composer-attachment-strip")?.textContent).toContain("report.txt");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("removes recipients in LIFO order on Backspace at position zero", () => {
    const { host, root, input } = render188();
    try {
      typeText(input, "@Muse");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
      typeText(input, "@林溪");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
      expect(host.querySelectorAll(".composer-pill--recipient")).toHaveLength(2);
      input.setSelectionRange(0, 0);
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true })));
      expect(host.querySelectorAll(".composer-pill--recipient")).toHaveLength(1);
      expect(host.textContent).toContain("给 Muse");
      expect(host.textContent).not.toContain("给 林溪");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("keeps existing reply target alongside recipient pills and attachment strip", async () => {
    const { host, root, input } = render188({
      encrypted: true,
      replyTarget: { id: "r1", senderName: "林溪", excerpt: "请附上最新截图" },
      onCancelReply: vi.fn(),
    });
    try {
      typeText(input, "@Muse");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      act(() => {
        Object.defineProperty(fileInput, "files", { configurable: true, value: [attachmentFile("ui.png", "png", "image/png")] });
        fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      await flushUntil(() => host.querySelector(".composer-attachment-strip") !== null, "combined attachment strip");
      expect(host.querySelector(".composer-attachment-strip")?.textContent).toContain("ui.png");
      expect(host.querySelector(".composer-pill--recipient")?.textContent).toContain("给 Muse");
      expect(host.querySelector(".composer-pill--reply")?.textContent).toContain("回复 林溪：请附上最新截图");
    } finally { act(() => root.unmount()); host.remove(); }
  });

  it("closes an open @ menu via Escape and resets aria-expanded on the capsule", () => {
    const { host, root, input } = render188();
    try {
      const mentionBtn = host.querySelector<HTMLButtonElement>(".wb-mention-trigger");
      act(() => mentionBtn?.click());
      expect(mentionBtn?.getAttribute("aria-expanded")).toBe("true");
      act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })));
      expect(mentionBtn?.getAttribute("aria-expanded")).toBe("false");
      expect(mentionBtn?.dataset.active).toBeUndefined();
    } finally { act(() => root.unmount()); host.remove(); }
  });
});
