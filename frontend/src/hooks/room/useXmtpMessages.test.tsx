// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useXmtpMessages, XMTP_LOAD_OLDER_MESSAGES_EVENT } from "./useXmtpMessages";
import { markXmtpGroupCreatedLocally } from "./useXmtpSession";
import {
  encryptedAttachmentForMessage,
  serializeEncryptedAttachmentMessage,
  type XmtpAttachmentTransfer,
} from "../../lib/xmtp/attachmentMessages";
import { serializeRoomChecklistEvent, type RoomChecklistEvent } from "../../lib/domain/roomChecklist";
import { subscribeRoomChecklistEvents } from "../../lib/encryptedRoomChecklist";

type HookResult = ReturnType<typeof useXmtpMessages>;
type TestMessage = {
  id: string;
  conversationId: string;
  senderInboxId: string;
  content: string;
  sentAt: Date;
};
type StreamResolution = { value?: TestMessage; done: boolean };

let latest: HookResult;
function Probe({ client, dispatch, identityUnlocked = true, plaintextVisible = true }: {
  client: any;
  dispatch: any;
  identityUnlocked?: boolean;
  plaintextVisible?: boolean;
}) {
  latest = useXmtpMessages({
    client, groupId: "group-1", retry: 0, dispatch, identityUnlocked, plaintextVisible,
  });
  return null;
}

function controlledStream() {
  const queued: TestMessage[] = [];
  const waiting: Array<(result: StreamResolution) => void> = [];
  let closed = false;
  const stream = {
    next(): Promise<StreamResolution> {
      if (closed) return Promise.resolve({ done: true });
      const value = queued.shift();
      if (value) return Promise.resolve({ value, done: false });
      return new Promise((resolve) => waiting.push(resolve));
    },
    return: vi.fn(async (): Promise<StreamResolution> => {
      closed = true;
      while (waiting.length) waiting.shift()?.({ done: true });
      return { done: true };
    }),
    [Symbol.asyncIterator]() {
      return this;
    },
  };
  return {
    stream,
    push(message: TestMessage) {
      if (closed) return;
      const resolve = waiting.shift();
      if (resolve) resolve({ value: message, done: false });
      else queued.push(message);
    },
  };
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe("useXmtpMessages history catch-up", () => {
  let host: HTMLDivElement;
  let root: Root;
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.useFakeTimers();
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("subscribes before one catch-up read, then receives streamed history without another full scan", async () => {
    const message = {
      id: "m1", conversationId: "group-1", senderInboxId: "mine", content: "恢复的历史",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        sync: vi.fn(async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();

    expect(latest.rawXmtpMessages).toEqual([]);
    expect(client.conversations.streamAllMessages.mock.invocationCallOrder[0]).toBeLessThan(
      group.messages.mock.invocationCallOrder[0],
    );
    expect(group.messages).toHaveBeenCalledTimes(1);
    expect(client.conversations.sync).not.toHaveBeenCalled();
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
    expect(client.sendSyncRequest).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith({ type: "ready", groupId: "group-1" });

    await act(async () => live.push(message));
    await flush();
    expect(latest.rawXmtpMessages.map((entry) => entry.content)).toEqual(["恢复的历史"]);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(7_200);
      await Promise.resolve();
    });
    await flush();
    expect(group.messages).toHaveBeenCalledTimes(1);
    expect(client.conversations.sync).not.toHaveBeenCalled();
    expect(group.sync).toHaveBeenCalledTimes(1);
    expect(latest.rawXmtpMessages.map((entry) => entry.id)).toEqual(["m1"]);
  });

  it("deduplicates overlap between the initial catch-up and the live stream", async () => {
    const overlap = {
      id: "overlap", conversationId: "group-1", senderInboxId: "mine", content: "重叠消息",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const fresh = {
      id: "fresh", conversationId: "group-1", senderInboxId: "mine", content: "新消息",
      sentAt: new Date("2026-01-01T00:00:01Z"),
    };
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [overlap]),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    await act(async () => root.render(<Probe client={client} dispatch={vi.fn()} />));
    await flush();
    expect(latest.rawXmtpMessages.map((entry) => entry.id)).toEqual(["overlap"]);

    await act(async () => {
      live.push(overlap);
      live.push(fresh);
    });
    await flush();

    expect(latest.rawXmtpMessages.map((entry) => entry.id)).toEqual(["overlap", "fresh"]);
    expect(group.messages).toHaveBeenCalledTimes(1);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
  });

  it("resyncs once for a stream restart or visibility resume instead of polling while healthy", async () => {
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async (_options?: { disableSync?: boolean; onRestart?: () => void }) => live.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    await act(async () => root.render(<Probe client={client} dispatch={vi.fn()} />));
    await flush();
    expect(group.messages).toHaveBeenCalledTimes(1);

    const streamOptions = client.conversations.streamAllMessages.mock.calls[0]?.[0];
    if (!streamOptions) throw new Error("missing stream options");
    expect(streamOptions).toMatchObject({ disableSync: true });
    await act(async () => {
      streamOptions.onRestart?.();
    });
    await flush();
    expect(group.messages).toHaveBeenCalledTimes(2);
    expect(group.sync).toHaveBeenCalledTimes(2);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();

    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await flush();
    expect(group.messages).toHaveBeenCalledTimes(3);
    expect(group.sync).toHaveBeenCalledTimes(3);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
  });

  it("clears decrypted history on lock and does not restore it before a fresh sync", async () => {
    const secret = {
      id: "secret-before-lock", conversationId: "group-1", senderInboxId: "inbox", content: "锁定前的明文",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const firstGroup = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [secret]),
    };
    const firstLive = controlledStream();
    const firstClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => firstLive.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => firstGroup),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={firstClient} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages.map((entry) => entry.content)).toEqual(["锁定前的明文"]);

    await act(async () => root.render(<Probe client={null} dispatch={dispatch} identityUnlocked={false} plaintextVisible={false} />));
    expect(latest.rawXmtpMessages).toEqual([]);

    const emptyGroup = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const emptyLive = controlledStream();
    const freshClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => emptyLive.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => emptyGroup),
      },
    };
    await act(async () => root.render(<Probe client={freshClient} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages).toEqual([]);
  });

  it("ignores a catch-up read that resolves after lock", async () => {
    const lateSecret = {
      id: "late-secret", conversationId: "group-1", senderInboxId: "inbox", content: "锁定后才到达的明文",
      sentAt: new Date("2026-01-01T00:00:01Z"),
    };
    let resolveLate!: (messages: Array<typeof lateSecret>) => void;
    const lateRead = new Promise<Array<typeof lateSecret>>((resolve) => {
      resolveLate = resolve;
    });
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(() => lateRead),
    };
    const live = controlledStream();
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();
    expect(group.messages).toHaveBeenCalledTimes(1);
    expect(latest.rawXmtpMessages).toEqual([]);

    await act(async () => root.render(<Probe client={null} dispatch={dispatch} identityUnlocked={false} plaintextVisible={false} />));
    await act(async () => {
      resolveLate([lateSecret]);
      await Promise.resolve();
    });
    expect(latest.rawXmtpMessages).toEqual([]);

    const emptyGroup = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const emptyLive = controlledStream();
    const freshClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => emptyLive.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => emptyGroup),
      },
    };
    await act(async () => root.render(<Probe client={freshClient} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages).toEqual([]);
    expect(latest.rawXmtpMessages.some((entry) => entry.content.includes("锁定后才到达"))).toBe(false);
  });

  it("uses conversation-list sync only when the target group is missing locally", async () => {
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        sync: vi.fn(async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn()
          .mockResolvedValueOnce(null)
          .mockResolvedValueOnce(group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();

    expect(client.conversations.sync).toHaveBeenCalledTimes(1);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
    expect(client.conversations.getConversationById).toHaveBeenCalledTimes(2);
    expect(dispatch).toHaveBeenCalledWith({ type: "ready", groupId: "group-1" });
  });

  it("skips discovery sync and history catch-up for a group created by this client", async () => {
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        sync: vi.fn(async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    markXmtpGroupCreatedLocally(client as never, "group-1");
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();

    expect(dispatch).toHaveBeenCalledWith({ type: "ready", groupId: "group-1" });
    expect(client.conversations.streamAllMessages).toHaveBeenCalledTimes(1);
    expect(client.conversations.sync).not.toHaveBeenCalled();
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
    expect(group.sync).not.toHaveBeenCalled();
    expect(group.messages).not.toHaveBeenCalled();
    expect(group.members).toHaveBeenCalledTimes(1);
    expect(client.sendSyncRequest).not.toHaveBeenCalled();
  });

  it("times out a never-settling group sync and closes the stalled client", async () => {
    const client = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => (async function* () {})()),
        syncAll: vi.fn(() => new Promise(() => {})),
        getConversationById: vi.fn(async () => null),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(dispatch).not.toHaveBeenCalledWith(expect.objectContaining({ type: "failed" }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(client.close).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({
      type: "failed",
      reason: "stream",
    }));
    const failure = dispatch.mock.calls.map(([event]) => event).find((event) => event.type === "failed");
    expect(failure.message).toContain("重试连接");
    expect(failure.message).not.toMatch(/XMTP|WASM|OPFS|Hub|0x/i);
  });

  it.each([
    "sync",
    "getConversationById",
    "streamAllMessages",
    "group.sync",
    "group.messages",
    "group.members",
  ] as const)("times out a never-settling startup stage: %s", async (stage) => {
    const pending = () => new Promise(() => {});
    const group = {
      sync: vi.fn(stage === "group.sync" ? pending : async () => {}),
      members: vi.fn(stage === "group.members" ? pending : async () => []),
      messages: vi.fn(stage === "group.messages" ? pending : async () => []),
    };
    const client = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(stage === "streamAllMessages" ? pending : async () => controlledStream().stream),
        sync: vi.fn(stage === "sync" ? pending : async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(stage === "getConversationById" ? pending : stage === "sync" ? async () => null : async () => group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(dispatch).not.toHaveBeenCalledWith(expect.objectContaining({ type: "failed" }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(client.close).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ type: "failed", reason: "stream" }));
  });

  it("keeps attachment secrets out of rendered text and clears their local handle on lock", async () => {
    const transfer: XmtpAttachmentTransfer = {
      id: "attachment-stream",
      fileName: "change.diff",
      mimeType: "text/plain",
      byteSize: 42,
      createdAt: "2026-01-01T00:00:00.000Z",
      envelope: {
        version: 1,
        ciphertextSizeBucket: 4096,
        ciphertextSha256: "0".repeat(64),
        encryptedMetadata: { iv: "A".repeat(16), ciphertext: "A".repeat(5462) },
      },
      key: "A".repeat(43) as XmtpAttachmentTransfer["key"],
    };
    const encoded = serializeEncryptedAttachmentMessage({ text: "请核对这份改动", attachment: transfer });
    const incoming = {
      id: "attachment-message", conversationId: "group-1", senderInboxId: "inbox", content: encoded,
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => []),
    };
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    await act(async () => root.render(<Probe client={client} dispatch={vi.fn()} />));
    await flush();
    await act(async () => live.push(incoming));
    await flush();

    expect(latest.rawXmtpMessages).toHaveLength(1);
    expect(latest.rawXmtpMessages[0]?.content).toBe("请核对这份改动");
    expect(latest.rawXmtpMessages[0]?.content).not.toContain(transfer.key);
    expect(JSON.stringify(latest.rawXmtpMessages)).not.toContain(transfer.envelope.encryptedMetadata.ciphertext.slice(0, 64));
    expect(encryptedAttachmentForMessage("attachment-message")?.fileName).toBe("change.diff");

    await act(async () => root.render(<Probe client={null} dispatch={vi.fn()} identityUnlocked={false} plaintextVisible={false} />));
    expect(latest.rawXmtpMessages).toEqual([]);
    expect(encryptedAttachmentForMessage("attachment-message")).toBeNull();
  });
});


describe("useXmtpMessages pagination and checklist envelopes", () => {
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
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("reads the newest page first, hides machine checklist envelopes, and loads older pages on demand", async () => {
    const wireEvent: RoomChecklistEvent = {
      v: 1,
      kind: "room-checklist-item",
      roomId: "room-wire",
      eventId: "event-wire-1",
      itemId: "item-wire-1",
      sourceMessageId: null,
      title: "验收加密同步",
      assignee: "队友",
      status: "review",
      actor: "0xdef",
      version: 4,
      createdAt: "2026-12-01T00:00:00.000Z",
      updatedAt: "2026-12-01T00:01:00.000Z",
      deleted: false,
    };
    const firstPage = [
      {
        id: "wire-checklist", conversationId: "group-1", senderInboxId: "peer",
        content: serializeRoomChecklistEvent(wireEvent), sentAt: new Date("2026-01-02T00:00:01Z"), sentAtNs: 2000n,
      },
      {
        id: "normal", conversationId: "group-1", senderInboxId: "peer", content: "正常消息",
        sentAt: new Date("2026-01-02T00:00:00Z"), sentAtNs: 1000n,
      },
    ];
    const olderPage = [{
      id: "older", conversationId: "group-1", senderInboxId: "peer", content: "更早消息",
      sentAt: new Date("2026-01-01T23:59:59Z"), sentAtNs: 900n,
    }];
    const live = controlledStream();
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      sendText: vi.fn(async () => "sent"),
      messages: vi.fn()
        .mockResolvedValueOnce(firstPage)
        .mockResolvedValueOnce(olderPage),
    };
    const client = {
      inboxId: "mine",
      conversations: {
        streamAllMessages: vi.fn(async () => live.stream),
        sync: vi.fn(async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    const received: RoomChecklistEvent[] = [];
    const unsubscribe = subscribeRoomChecklistEvents("room-wire", (event) => received.push(event));
    await act(async () => root.render(<Probe client={client} dispatch={vi.fn()} />));
    await flush();
    await flush();

    expect(group.messages).toHaveBeenNthCalledWith(1, expect.objectContaining({ limit: 120n, direction: 1 }));
    expect(received).toEqual([wireEvent]);
    expect(latest.rawXmtpMessages.map((entry) => entry.id)).toEqual(["normal"]);

    act(() => window.dispatchEvent(new Event(XMTP_LOAD_OLDER_MESSAGES_EVENT)));
    await flush();
    await flush();
    expect(group.messages).toHaveBeenNthCalledWith(2, expect.objectContaining({ limit: 120n, direction: 1, sentBeforeNs: 1000n }));
    expect(latest.rawXmtpMessages.map((entry) => entry.id)).toEqual(["older", "normal"]);
    unsubscribe();
  });
});
