// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useXmtpMessages } from "./useXmtpMessages";

type HookResult = ReturnType<typeof useXmtpMessages>;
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

async function flush() {
  await act(async () => {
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
    vi.unstubAllGlobals();
  });

  it("loads history that arrives after the first empty local read", async () => {
    const message = {
      id: "m1", conversationId: "group-1", senderInboxId: "inbox", content: "恢复的历史",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const group = {
      sync: vi.fn(async () => {}),
      members: vi.fn(async () => []),
      messages: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([message]),
    };
    const stream = (async function* () { await new Promise(() => {}); })();
    (stream as any).return = vi.fn(async () => {});
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages).toEqual([]);
    expect(client.conversations.syncAll.mock.invocationCallOrder[0]).toBeLessThan(
      client.conversations.streamAllMessages.mock.invocationCallOrder[0],
    );
    expect(client.sendSyncRequest).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(901);
      await Promise.resolve();
    });
    await flush();
    expect(latest.rawXmtpMessages.map((entry) => entry.content)).toEqual(["恢复的历史"]);
    expect(dispatch).toHaveBeenCalledWith({ type: "ready", groupId: "group-1" });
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
    const stream = (async function* () { await new Promise(() => {}); })();
    (stream as any).return = vi.fn(async () => {});
    const firstClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => stream),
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
    const emptyStream = (async function* () { await new Promise(() => {}); })();
    (emptyStream as any).return = vi.fn(async () => {});
    const freshClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => emptyStream),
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
      messages: vi.fn()
        .mockResolvedValueOnce([])
        .mockImplementationOnce(() => lateRead)
        .mockResolvedValue([]),
    };
    const stream = (async function* () { await new Promise(() => {}); })();
    (stream as any).return = vi.fn(async () => {});
    const client = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => stream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
      },
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<Probe client={client} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages).toEqual([]);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(901);
      await Promise.resolve();
    });
    expect(group.messages).toHaveBeenCalledTimes(2);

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
    const emptyStream = (async function* () { await new Promise(() => {}); })();
    (emptyStream as any).return = vi.fn(async () => {});
    const freshClient = {
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        streamAllMessages: vi.fn(async () => emptyStream),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => emptyGroup),
      },
    };
    await act(async () => root.render(<Probe client={freshClient} dispatch={dispatch} />));
    await flush();
    expect(latest.rawXmtpMessages).toEqual([]);
    expect(latest.rawXmtpMessages.some((entry) => entry.content.includes("锁定后才到达"))).toBe(false);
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
});
