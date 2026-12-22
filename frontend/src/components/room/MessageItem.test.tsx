// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { encryptXmtpAttachment } from "../../lib/xmtpAttachments";
import { serializeEncryptedAttachmentMessage } from "../../lib/xmtp/attachmentMessages";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { MessageItem } from "./MessageItem";

function fixture(content = "纯文本 **不解析**", overrides: Partial<DisplayMessage> = {}): DisplayMessage {
  return {
    id: "m1",
    room_id: "room-1",
    sender_id: "agent-1",
    sender_type: "agent",
    sender_name: "助手",
    content,
    msg_type: "text",
    created_at: "2026-11-29T10:00:00.000Z",
    actor: "local",
    sourceSubtitle: "电脑端 Agent",
    ...overrides,
  };
}

function pointerEvent(type: string, x: number, y: number) {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.defineProperties(event, {
    pointerType: { value: "touch" },
    clientX: { value: x },
    clientY: { value: y },
  });
  return event;
}

describe("MessageItem", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it.each([
    ["local", "电脑端 Agent", "电脑端助手"],
    ["cloud", "云端 Agent", "云端助手"],
  ] as const)("shows a plain-language %s source badge", (actor, legacySubtitle, expectedSubtitle) => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("徽标测试", { actor, sourceSubtitle: legacySubtitle })} />));
      const article = host.querySelector("article");
      expect(article?.textContent).toContain(expectedSubtitle);
      expect(article?.textContent).not.toContain("Agent");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });


  it("renders legacy English room join events in plain Chinese", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("A participant joined the room.", {
        sender_id: "system",
        sender_type: "system",
        msg_type: "system",
      })} />));
      expect(host.textContent).toContain("有新成员加入了房间");
      expect(host.textContent).not.toContain("A participant joined the room.");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("copies the plain message text and shows copied feedback for 1.5 seconds", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const content = "纯文本 **不解析**";

    try {
      act(() => root.render(<MessageItem message={fixture(content)} />));
      const button = host.querySelector<HTMLButtonElement>('button[aria-label="复制消息"]');
      if (!button) throw new Error("Missing message copy button");

      await act(async () => {
        button.click();
        await Promise.resolve();
      });
      expect(writeText).toHaveBeenCalledWith(content);
      expect(button.textContent).toContain("已复制");

      act(() => vi.advanceTimersByTime(1499));
      expect(button.textContent).toContain("已复制");
      act(() => vi.advanceTimersByTime(1));
      expect(button.textContent).toContain("复制");
      expect(button.textContent).not.toContain("已复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("announces a clipboard rejection without claiming the result was copied", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn().mockRejectedValue(new Error("Clipboard unavailable"));
    const clipboard = Object.getOwnPropertyDescriptor(window.navigator, "clipboard");
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("修改已经整理好了")} />));
      await act(async () => host.querySelector<HTMLButtonElement>('[aria-label="复制消息"]')?.click());
      expect(writeText).toHaveBeenCalledWith("修改已经整理好了");
      expect(host.querySelector('[role="status"]')?.textContent).toBe("没能复制，请重试");
      expect(host.textContent).not.toContain("已复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
      if (clipboard) Object.defineProperty(window.navigator, "clipboard", clipboard);
      else Reflect.deleteProperty(window.navigator, "clipboard");
    }
  });

  it("offers a quiet remember-as-todo action without sending anything", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const remember = vi.fn();
    const message = fixture("记得核对待办入口");

    try {
      act(() => root.render(<MessageItem message={message} onAddToChecklist={remember} />));
      const button = host.querySelector<HTMLButtonElement>('button[aria-label="记为待办"]');
      expect(button).not.toBeNull();
      act(() => button?.click());
      expect(remember).toHaveBeenCalledWith(message);
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("opens the action row after a light touch on the message body", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture()} />));
      const article = host.querySelector("article");
      if (!article) throw new Error("Missing message article");
      act(() => article.dispatchEvent(pointerEvent("pointerdown", 24, 24)));
      act(() => article.dispatchEvent(pointerEvent("pointerup", 25, 25)));

      expect(article.className).toContain("wb-message--actions-open");
      expect(host.querySelector('button[aria-label="复制消息"]')).not.toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders readable caption text instead of raw MAPRA1 payload on unstripped attachment messages", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const bytes = new TextEncoder().encode("hello attachment");
    const buffer = new ArrayBuffer(bytes.byteLength);
    new Uint8Array(buffer).set(bytes);
    const encrypted = await encryptXmtpAttachment({
      fileName: "notes.txt",
      mimeType: "text/plain",
      bytes: buffer,
    });
    const rawPayload = serializeEncryptedAttachmentMessage({
      text: "请先查看这份需求说明",
      attachment: {
        id: "att-raw-1",
        fileName: "notes.txt",
        mimeType: "text/plain",
        byteSize: bytes.byteLength,
        createdAt: "2026-12-03T10:00:00.000Z",
        envelope: encrypted.envelope,
        key: encrypted.key,
      },
    });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture(rawPayload)} />));
      expect(host.textContent).toContain("请先查看这份需求说明");
      expect(host.textContent).toContain("notes.txt");
      expect(host.textContent).not.toContain("MAPRA1|");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders approval and denial system messages as compact receipt pills", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("审批已批准：林小满 加入房间", {
        sender_id: "system",
        sender_type: "system",
        msg_type: "system",
      })} />));
      const approved = host.querySelector<HTMLElement>(".wb-system--receipt-approved");
      expect(approved?.dataset.receiptKind).toBe("approved");
      expect(approved?.querySelector(".wb-system__badge--approved")?.textContent).toBe("已同意");

      act(() => root.render(<MessageItem message={fixture("审批已拒绝：阿明", {
        sender_id: "system",
        sender_type: "system",
        msg_type: "system",
      })} />));
      const denied = host.querySelector<HTMLElement>(".wb-system--receipt-denied");
      expect(denied?.dataset.receiptKind).toBe("denied");
      expect(denied?.querySelector(".wb-system__badge--denied")?.textContent).toBe("已拒绝");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders structured assistant progress blocks as collapsed action cards with expandable steps", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const content = [
      "```progress 核对房间文案",
      "- [x] 检查欢迎说明",
      "- [~] 复核深浅色对比度",
      "- [ ] 汇总修改摘要",
      "```",
      "完成后会直接发在房内。",
    ].join("\n");

    try {
      act(() => root.render(<MessageItem message={fixture(content, { actor: "cloud" })} />));
      const toggle = host.querySelector<HTMLButtonElement>(".wb-action-card__summary");
      expect(toggle).not.toBeNull();
      expect(toggle?.getAttribute("aria-expanded")).toBe("false");
      expect(host.textContent).toContain("核对房间文案");
      expect(host.textContent).toContain("完成后会直接发在房内。");
      const panel = host.querySelector<HTMLElement>(".wb-action-card__panel");
      expect(panel?.dataset.open).toBe("false");
      expect(panel?.getAttribute("aria-hidden")).toBe("true");

      act(() => toggle?.click());
      expect(toggle?.getAttribute("aria-expanded")).toBe("true");
      expect(panel?.dataset.open).toBe("true");
      expect(panel?.getAttribute("aria-hidden")).toBe("false");
      expect(host.querySelectorAll(".wb-action-card__step")).toHaveLength(3);
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("does not turn human messages containing progress fences into assistant action cards", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const content = "```progress 示例\n- [x] 第一步\n- [ ] 第二步\n```";

    try {
      act(() => root.render(<MessageItem message={fixture(content, { actor: "human", sender_type: "human" })} />));
      expect(host.querySelector('[data-stream-kind="action-card"]')).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders invalid timestamps safely without emitting Invalid Date", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("时间容错", { created_at: "not-a-timestamp" })} />));
      expect(host.textContent).not.toContain("Invalid Date");
      expect(host.querySelector("time")?.textContent).toBe("");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders compact continued message chrome with screen-reader sender name", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("连续消息")} continued nextContinued />));
      const article = host.querySelector("article");
      expect(article?.className).toContain("wb-message--continued");
      expect(article?.className).toContain("wb-message--group-next");
      expect(host.querySelector(".wb-message__cont-time")).not.toBeNull();
      expect(host.querySelector(".sr-only")?.textContent).toBe("助手");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("invokes reply, pin, and later reminder actions", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onReply = vi.fn();
    const onPin = vi.fn();
    const onLater = vi.fn();
    const message = fixture("可操作消息");

    try {
      act(() => root.render(<MessageItem message={message} onReply={onReply} onPin={onPin} onLater={onLater} />));
      act(() => host.querySelector<HTMLButtonElement>('[aria-label="回复此消息"]')?.click());
      act(() => host.querySelector<HTMLButtonElement>('[aria-label="钉到房顶（只对我）"]')?.click());
      act(() => host.querySelector<HTMLButtonElement>('[aria-label="稍后再看"]')?.click());
      const halfHour = [...host.querySelectorAll<HTMLButtonElement>(".wb-message-later__btn")]
        .find((button) => button.textContent === "30 分钟后");
      act(() => halfHour?.click());
      expect(onReply).toHaveBeenCalledWith(message);
      expect(onPin).toHaveBeenCalledWith(message);
      expect(onLater).toHaveBeenCalledTimes(1);
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("renders consensus messages as a ConclusionCard with plain-language status", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture("[CONSENSUS]\n# 发布总结\n\n已按计划完成。", { msg_type: "consensus" })} />));
      expect(host.querySelector(".wb-conclusion--completed")).not.toBeNull();
      expect(host.textContent).toContain("发布总结");
      expect(host.textContent).toContain("已按计划完成");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});
