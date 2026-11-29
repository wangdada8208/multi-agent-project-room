// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { attemptSend, Composer, isSubmitKeyDown } from "./Composer";
import { saveEncryptedDraft, setDraftSessionKeyMaterial } from "../../lib/encryptedDrafts";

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
  it("renders a multiline textarea instead of a single-line input", () => {
    const html = renderToStaticMarkup(
      <Composer disabled={false} onlineAgents={[]} onSend={() => true} />,
    );
    expect(html).toContain("<textarea");
    expect(html).not.toContain("<input");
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

describe("Composer input synchronization", () => {
  afterEach(() => {
    localStorage.clear();
    setDraftSessionKeyMaterial(null);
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
    setDraftSessionKeyMaterial(material);
    expect(await saveEncryptedDraft({ roomId, identityAddress, text: draft })).toBe(true);
    setDraftSessionKeyMaterial(null);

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

  it("does not resurrect an old draft when a fast send wins the hydration race", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const roomId = "room-draft-send-race";
    const identityAddress = "0xabc0000000000000000000000000000000000002";
    const material = "draft-key-material-race";
    setDraftSessionKeyMaterial(material);
    expect(await saveEncryptedDraft({ roomId, identityAddress, text: "不应恢复的旧草稿" })).toBe(true);
    setDraftSessionKeyMaterial(null);

    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const originalDecrypt = crypto.subtle.decrypt.bind(crypto.subtle);
    let releaseDecrypt: () => void = () => {};
    let finishDecrypt: () => void = () => {};
    const decryptionHeld = new Promise<void>((resolve) => { releaseDecrypt = resolve; });
    const decryptionFinished = new Promise<void>((resolve) => { finishDecrypt = resolve; });
    const decryptSpy = vi.spyOn(crypto.subtle, "decrypt").mockImplementation(async (algorithm, key, data) => {
      await decryptionHeld;
      const plaintext = await originalDecrypt(algorithm, key, data);
      finishDecrypt();
      return plaintext;
    });
    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true}
        roomId={roomId} identityAddress={identityAddress} draftKeyMaterial={material} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");
      await flushUntil(() => decryptSpy.mock.calls.length > 0, "encrypted draft decryption to start");
      typeText(input, "先发出这条新消息");
      await act(async () => { button.click(); });
      expect(input.value).toBe("");
      releaseDecrypt();
      await act(async () => { await decryptionFinished; });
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
