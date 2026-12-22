// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import * as uiGeneration from "../../lib/ui-generation/ui-generation";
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
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);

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
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);

    expect(html).not.toContain("wb-message--continued");
  });
});

describe("MessageList bottom control", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the liquid pill only beyond 240px from the bottom", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const base = [message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" })];

    try {
      act(() => root.render(<MessageList roomId="room-1" messages={base} byId={byId(base)} />));
      const stream = host.querySelector<HTMLDivElement>(".wb-stream");
      if (!stream) throw new Error("Missing message stream");
      Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
      Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });

      stream.scrollTop = 360;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));
      expect(host.querySelector(".wb-stream-jump")).toBeNull();

      stream.scrollTop = 359;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));
      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("回到最新消息 ↓");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("returns to the latest message when the room identity changes", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const firstRoom = [message({ id: "room-a-last", createdAt: "2026-11-29T10:00:00.000Z" })];
    const secondRoom = [{ ...message({ id: "room-b-last", createdAt: "2026-11-29T11:00:00.000Z" }), room_id: "room-2" }];

    try {
      act(() => root.render(<MessageList roomId="room-1" messages={firstRoom} byId={byId(firstRoom)} />));
      const stream = host.querySelector<HTMLDivElement>(".wb-stream");
      if (!stream) throw new Error("Missing message stream");
      Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
      Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });
      stream.scrollTop = 100;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));
      expect(host.querySelector(".wb-stream-jump")).not.toBeNull();

      act(() => root.render(<MessageList roomId="room-2" messages={secondRoom} byId={byId(secondRoom)} />));

      expect(stream.scrollTop).toBe(1000);
      expect(host.querySelector(".wb-stream-jump")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("counts appended messages while away, clears the count on click, and fades out after reaching bottom", () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const base = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" }),
      message({ id: "m2", createdAt: "2026-11-29T10:01:00.000Z" }),
    ];

    try {
      act(() => root.render(<MessageList roomId="room-1" messages={base} byId={byId(base)} />));
      const stream = host.querySelector<HTMLDivElement>(".wb-stream");
      if (!stream) throw new Error("Missing message stream");
      Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
      Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });
      stream.scrollTop = 100;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));

      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("回到最新消息 ↓");

      const extended = [...base, message({ id: "m3", createdAt: "2026-11-29T10:02:00.000Z", content: "新回复" })];
      act(() => root.render(<MessageList roomId="room-1" messages={extended} byId={byId(extended)} />));
      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("1 条新消息 ↓");

      act(() => host.querySelector<HTMLButtonElement>(".wb-stream-jump")?.click());
      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("回到最新消息 ↓");
      expect(host.querySelector(".wb-stream-jump")?.textContent).not.toContain("1 条新消息");

      stream.scrollTop = 600;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));
      expect(host.querySelector(".wb-stream-jump")?.className).toContain("wb-stream-jump--leaving");
      act(() => vi.advanceTimersByTime(180));
      expect(host.querySelector(".wb-stream-jump")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });
});

describe("MessageList stream items", () => {
  it("renders decision cards after the latest message without treating them as grouped messages", () => {
    const messages = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z", content: "第一段" }),
      message({ id: "m2", createdAt: "2026-11-29T10:03:00.000Z", content: "第二段" }),
    ];
    const pending = {
      id: "request-1", token: "invite", kind: "human", status: "pending", displayName: "林溪",
      redeemer_user_id: null, redeemer_address: null, agent_user_id: null, seat_id: null,
      approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
    };
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)}
      items={[
        { type: "message", id: "m1", message: messages[0] },
        { type: "message", id: "m2", message: messages[1] },
        { type: "decision", id: "decision-request-1", request: pending, canDecide: true },
      ]}
      decisionActions={{ busy: false, encrypted: false, error: "", onDecide: () => {} }} />);

    expect(html.indexOf("第二段")).toBeLessThan(html.indexOf("林溪 想加入房间"));
    expect(html.match(/wb-message--continued/gu) ?? []).toHaveLength(1);
    expect(html).toContain("等你拍板");
    expect(html).toContain("同意");
  });

  it("adds pending decisions to the compact bottom jump label when the reader is away", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const messages = [message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" })];
    const pending = {
      id: "request-1", token: "invite", kind: "human", status: "pending", displayName: "林溪",
      redeemer_user_id: null, redeemer_address: null, agent_user_id: null, seat_id: null,
      approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
    };

    try {
      act(() => root.render(<MessageList roomId="room-1" messages={messages} byId={byId(messages)}
        items={[
          { type: "message", id: "m1", message: messages[0] },
          { type: "decision", id: "decision-request-1", request: pending, canDecide: true },
        ]}
        decisionActions={{ busy: false, encrypted: false, error: "", onDecide: () => {} }} />));
      const stream = host.querySelector<HTMLDivElement>(".wb-stream");
      if (!stream) throw new Error("Missing message stream");
      Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
      Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });
      stream.scrollTop = 100;
      act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));

      expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("1 件等你拍板");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});

describe("MessageList virtualization", () => {
  it("mounts only a bounded window for a long conversation instead of every message", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const messages = Array.from({ length: 200 }, (_, index) => message({
      id: `long-${index}`,
      createdAt: new Date(Date.UTC(2026, 10, 29, 10, index)).toISOString(),
      content: index % 17 === 0 ? `代码块 ${index}\n\`\`\`ts\nconst value = ${index};\n\`\`\`` : `长会话消息 ${index}`,
    }));

    try {
      act(() => root.render(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />));
      const canvas = host.querySelector<HTMLElement>(".wb-stream__virtual-canvas");
      expect(canvas).not.toBeNull();
      const rendered = Number(canvas?.dataset.renderedCount ?? "999");
      expect(rendered).toBeGreaterThan(0);
      expect(rendered).toBeLessThan(50);
      expect(host.querySelectorAll("[data-message-id]").length).toBeLessThan(50);
      expect(host.textContent).not.toContain("长会话消息 120");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});

describe("MessageList reading flow dividers", () => {
  it("labels today and yesterday messages with plain Chinese dividers", () => {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 10, 0).toISOString();
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 10, 0).toISOString();
    const messages = [
      message({ id: "y1", createdAt: yesterday, content: "昨天消息" }),
      message({ id: "t1", createdAt: today, content: "今天消息" }),
    ];
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);
    expect(html).toContain(">昨天<");
    expect(html).toContain(">今天<");
  });

  it("does not merge same-sender messages across calendar midnight even within 5 minutes", () => {
    const late = new Date(2026, 10, 29, 23, 58, 0).toISOString();
    const early = new Date(2026, 10, 30, 0, 1, 0).toISOString();
    const messages = [
      message({ id: "m1", createdAt: late }),
      message({ id: "m2", createdAt: early }),
    ];
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);
    expect(html).not.toContain("wb-message--continued");
    expect(html.match(/wb-stream-day/gu) ?? []).toHaveLength(2);
  });

  it("marks group leader with wb-message--group-next when followed by a continuation", () => {
    const messages = [
      message({ id: "m1", createdAt: "2026-11-29T10:00:00.000Z" }),
      message({ id: "m2", createdAt: "2026-11-29T10:02:00.000Z" }),
    ];
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);
    expect(html.match(/wb-message--group-next/gu) ?? []).toHaveLength(1);
    expect(html.match(/wb-message--continued/gu) ?? []).toHaveLength(1);
  });

  it("skips invalid timestamps without throwing or rendering Invalid Date", () => {
    const messages = [
      message({ id: "bad", createdAt: "invalid-date", content: "异常时间" }),
      message({ id: "ok", createdAt: "2026-11-29T10:00:00.000Z", content: "正常时间" }),
    ];
    const html = renderToStaticMarkup(<MessageList roomId="room-1" messages={messages} byId={byId(messages)} />);
    expect(html).not.toContain("Invalid Date");
    expect(html).toContain("异常时间");
    expect(html).toContain("正常时间");
  });

  it("triggers generation reveal only for newly appended live ConclusionCards, not initial history or scrollback", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const cancel = vi.fn();
    const generateSpy = vi.spyOn(uiGeneration, "generate").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel,
      element: el as Element,
    }));
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    const historyConclusion = message({
      id: "hist-1",
      createdAt: "2026-11-29T10:00:00.000Z",
      msgType: "consensus",
      content: "# 历史结论\n\n已按计划完成。",
    });
    const scrollbackConclusion = message({
      id: "older-0",
      createdAt: "2026-11-29T09:00:00.000Z",
      msgType: "consensus",
      content: "# 更早的历史结论\n\n已按计划完成。",
    });
    const liveConclusion = message({
      id: "live-2",
      createdAt: "2026-11-29T10:05:00.000Z",
      msgType: "consensus",
      content: "# 实时新结论\n\n已按计划完成。",
    });

    try {
      // 1. Initial history load: no animation.
      act(() => root.render(<MessageList roomId="room-1" messages={[historyConclusion]} byId={byId([historyConclusion])} />));
      await act(async () => {
        await Promise.resolve();
      });
      expect(generateSpy).not.toHaveBeenCalled();

      // 2. Older history scrollback prepended: still no animation.
      const withOlder = [scrollbackConclusion, historyConclusion];
      act(() => root.render(<MessageList roomId="room-1" messages={withOlder} byId={byId(withOlder)} />));
      await act(async () => {
        await Promise.resolve();
      });
      expect(generateSpy).not.toHaveBeenCalled();

      // 3. New live conclusion appended at the end: triggers generation variant once.
      const withLive = [scrollbackConclusion, historyConclusion, liveConclusion];
      act(() => root.render(<MessageList roomId="room-1" messages={withLive} byId={byId(withLive)} />));
      await act(async () => {
        await Promise.resolve();
      });
      expect(generateSpy).toHaveBeenCalledTimes(1);
      const liveCard = host.querySelector('[data-message-id="live-2"] .wb-conclusion');
      expect(generateSpy).toHaveBeenCalledWith(liveCard, { variant: "generation", mode: "skeleton" });
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.restoreAllMocks();
      vi.unstubAllGlobals();
    }
  });
});
