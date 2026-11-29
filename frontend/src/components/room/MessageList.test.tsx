// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { MessageList } from "./MessageList";

function message(input: {
  id: string;
  senderId?: string;
  senderName?: string;
  actor?: DisplayMessage["actor"];
  senderType?: DisplayMessage["sender_type"];
  createdAt: string;
  content?: string;
  msgType?: DisplayMessage["msg_type"];
}): DisplayMessage {
  return {
    id: input.id,
    room_id: "room-1",
    sender_id: input.senderId ?? "sender-1",
    sender_type: input.senderType ?? "agent",
    sender_name: input.senderName ?? "助手",
    content: input.content ?? `消息 ${input.id}`,
    msg_type: input.msgType ?? "text",
    created_at: input.createdAt,
    actor: input.actor ?? "local",
    sourceSubtitle: "电脑端 Agent",
  };
}

function byId(messages: readonly DisplayMessage[]) {
  return new Map(messages.map((item) => [item.id, item]));
}

describe("MessageList grouping", () => {
  it("groups same-sender messages within five minutes and keeps later senders separate", () => {
    const messages = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z", content: "第一段" }),
      message({ id: "m2", createdAt: "2026-11-29T10:03:00.000Z", content: "第二段" }),
      message({ id: "m3", senderId: "human-1", senderName: "林溪", actor: "human", senderType: "human", createdAt: "2026-11-29T10:04:00.000Z" }),
      message({ id: "m4", createdAt: "2026-11-29T10:10:01.000Z" }),
    ];
    const html = renderToStaticMarkup(<MessageList messages={messages} byId={byId(messages)} />);

    expect(html.match(/wb-message--continued/gu) ?? []).toHaveLength(1);
    expect(html.match(/wb-message__cont-time/gu) ?? []).toHaveLength(1);
    expect(html.match(/role="img"/gu) ?? []).toHaveLength(3);
    expect(html).toContain('<span class="sr-only">助手</span>');
  });

  it("does not group across a system message", () => {
    const messages = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" }),
      message({ id: "sys", senderId: "system", senderType: "system", actor: "human", msgType: "system", createdAt: "2026-11-29T10:01:00.000Z", content: "房间已加密" }),
      message({ id: "m2", createdAt: "2026-11-29T10:02:00.000Z" }),
    ];
    const html = renderToStaticMarkup(<MessageList messages={messages} byId={byId(messages)} />);

    expect(html).not.toContain("wb-message--continued");
  });
});

describe("MessageList bottom control", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows a bottom pill after scrolling up, counts appended messages, and returns to bottom", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const base = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" }),
      message({ id: "m2", createdAt: "2026-11-29T10:01:00.000Z" }),
    ];

    try {
      act(() => root.render(<MessageList messages={base} byId={byId(base)} />));
      const stream = host.querySelector<HTMLDivElement>(".wb-stream");
      if (!stream) throw new Error("Missing message stream");
      Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
      Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });
      stream.scrollTop = 100;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));

      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("回到底部");

      const extended = [...base, message({ id: "m3", createdAt: "2026-11-29T10:02:00.000Z", content: "新回复" })];
      act(() => root.render(<MessageList messages={extended} byId={byId(extended)} />));
      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("有 1 条新消息");

      act(() => host.querySelector<HTMLButtonElement>(".wb-stream-jump")?.click());
      expect(host.querySelector(".wb-stream-jump")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});
