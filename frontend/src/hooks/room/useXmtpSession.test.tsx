// @vitest-environment jsdom
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearUnlockedXmtpKey,
  hasUnlockedXmtpKey,
  lockXmtpIdentity,
  setUnlockedXmtpKey,
  SESSION_UNLOCK_STORAGE_KEY,
} from "../../lib/xmtpLocalIdentity";
import {
  currentFirstUnlockDraft,
  rememberFirstUnlockDraft,
} from "../../lib/xmtpUnlockSession";
import { useXmtpSession, wasXmtpGroupCreatedLocally } from "./useXmtpSession";
import { useXmtpMessages } from "./useXmtpMessages";
import { clearWaitingDraftRoomSlots } from "./waitingDraftRoomSlots";

const mocks = vi.hoisted(() => ({
  createClient: vi.fn(),
  createClientTask: vi.fn(),
  bindGroup: vi.fn(),
}));

vi.mock("../../lib/xmtpLocalIdentity", async (getOriginal) => ({
  ...await getOriginal<typeof import("../../lib/xmtpLocalIdentity")>(),
  createLocalXmtpClientTask: mocks.createClientTask,
}));

vi.mock("../../lib/api", async (getOriginal) => ({
  ...await getOriginal<typeof import("../../lib/api")>(),
  bindXmtpGroup: mocks.bindGroup,
}));

const key = `0x${"cd".repeat(32)}`;
type HookProps = Parameters<typeof useXmtpSession>[0];
type HookResult = ReturnType<typeof useXmtpSession>;

let latest: HookResult;
function Probe(props: HookProps) {
  latest = useXmtpSession(props);
  return null;
}

function CombinedProbe(props: HookProps) {
  const session = useXmtpSession(props);
  useXmtpMessages({
    client: session.xmtpClient,
    groupId: props.groupId,
    retry: session.listenRetry,
    dispatch: session.dispatch,
    identityUnlocked: Boolean(session.draftKeyMaterial),
    plaintextVisible: true,
  });
  latest = session;
  return null;
}

let activeHandoffCancel: (() => void) | null = null;

function CancelOnUnmountProbe(props: HookProps) {
  latest = useXmtpSession(props);
  useEffect(() => () => {
    activeHandoffCancel?.();
    activeHandoffCancel = null;
  }, []);
  return null;
}

async function flush(times = 6) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

function clientWithGroup(createGroup: ReturnType<typeof vi.fn>) {
  return {
    close: vi.fn(),
    conversations: { createGroup },
  };
}

function idleStream() {
  return {
    next: vi.fn(() => new Promise(() => {})),
    return: vi.fn(async () => ({ done: true })),
    [Symbol.asyncIterator]() {
      return this;
    },
  };
}

function readyGroup() {
  return {
    sync: vi.fn(async () => {}),
    messages: vi.fn(async () => []),
    members: vi.fn(async () => []),
  };
}


let latestMessages: ReturnType<typeof useXmtpMessages> | undefined;
function MessagesProbe({ client, dispatch }: { client: any; dispatch: any }) {
  latestMessages = useXmtpMessages({
    client,
    groupId: "group",
    retry: 0,
    dispatch,
    identityUnlocked: true,
    plaintextVisible: true,
  });
  return null;
}

function xmtpClientWithGroup(group: any, stream = idleStream()) {
  return {
    inboxId: "mine",
    close: vi.fn(),
    conversations: {
      streamAllMessages: vi.fn(async () => stream),
      sync: vi.fn(async () => {}),
      syncAll: vi.fn(async () => {}),
      getConversationById: vi.fn(async () => group),
    },
  };
}

describe("useXmtpSession", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    sessionStorage.clear();
    clearWaitingDraftRoomSlots();
    lockXmtpIdentity();
    activeHandoffCancel = null;
    mocks.createClient.mockReset();
    mocks.createClientTask.mockReset().mockImplementation((privateKey: string) => ({
      promise: mocks.createClient(privateKey),
      cancel: vi.fn(),
    }));
    mocks.bindGroup.mockReset().mockResolvedValue(undefined);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    localStorage.clear();
    sessionStorage.clear();
    clearWaitingDraftRoomSlots();
    lockXmtpIdentity();
    activeHandoffCancel = null;
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function renderSession(props: Partial<HookProps> = {}) {
    const finalProps: HookProps = {
      roomId: "room",
      groupId: null,
      enabled: true,
      refreshRoom: vi.fn(async () => undefined),
      ...props,
    };
    await act(async () => root.render(<Probe {...finalProps} />));
    await flush();
    return finalProps;
  }

  it("requires unlock after a page refresh and clears a new unlock on manual lock", async () => {
    mocks.createClient.mockImplementation(async () => clientWithGroup(vi.fn()));
    setUnlockedXmtpKey(key);

    await renderSession({ groupId: "group" });
    expect(mocks.createClient).toHaveBeenCalledTimes(1);
    expect(latest.draftKeyMaterial).toBe(key);

    act(() => root.unmount());
    clearUnlockedXmtpKey();
    root = createRoot(host);
    await renderSession({ groupId: "group" });

    expect(mocks.createClient).toHaveBeenCalledTimes(1);
    expect(latest.session.kind).toBe("locked");

    await act(async () => { latest.setUnlockedKey(key); });
    expect(latest.draftKeyMaterial).toBe(key);
    await act(async () => latest.lock());
    await flush();
    expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(latest.draftKeyMaterial).toBeNull();
    expect(latest.xmtpClient).toBeNull();
    expect(latest.session.kind).toBe("locked");
  });

  it("spends one startup budget across keyed room remounts until an explicit retry", async () => {
    vi.useFakeTimers();
    setUnlockedXmtpKey(key);
    mocks.createClientTask.mockImplementation(() => ({ promise: new Promise(() => {}), cancel: vi.fn() }));
    const refreshRoom = vi.fn(async () => undefined);
    const renderRoom = (roomId: string) => act(async () => {
      root.render(<Probe key={roomId} roomId={roomId} userId="same-user" groupId="group" enabled refreshRoom={refreshRoom} />);
    });
    await renderRoom("first");
    await act(async () => { await vi.advanceTimersByTimeAsync(8_000); });
    await renderRoom("second");
    expect(mocks.createClientTask.mock.calls[1]?.[1]).toBe(7_000);
    await act(async () => { await vi.advanceTimersByTimeAsync(6_999); });
    expect(latest.session.kind).toBe("connecting");
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(latest.session).toMatchObject({ kind: "error", reason: "connect" });
    await renderRoom("third");
    expect(latest.session).toMatchObject({ kind: "error", reason: "connect" });
    expect(mocks.createClientTask).toHaveBeenCalledTimes(2);
    await act(async () => { latest.reconnect(); });
    expect(latest.session.kind).toBe("connecting");
    expect(mocks.createClientTask.mock.calls[2]?.[1]).toBe(15_000);
  });

  it("automatically creates and binds the missing XMTP group once for an owner", async () => {
    const createGroup = vi.fn(async () => ({ id: "created-group" }));
    const refreshRoom = vi.fn(async () => undefined);
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));

    await renderSession({ groupId: null, autoBind: true, refreshRoom });
    expect(createGroup).not.toHaveBeenCalled();
    await act(async () => latest.setUnlockedKey(key));
    await flush(8);

    expect(createGroup).toHaveBeenCalledTimes(1);
    expect(mocks.bindGroup).toHaveBeenCalledTimes(1);
    expect(mocks.bindGroup).toHaveBeenCalledWith("room", "created-group");
    expect(wasXmtpGroupCreatedLocally(latest.xmtpClient as never, "created-group")).toBe(true);
    expect(refreshRoom).toHaveBeenCalledTimes(2);
    await flush(4);
    expect(createGroup).toHaveBeenCalledTimes(1);
  });

  it("does not create a second group when a refresh shows another owner already bound the room", async () => {
    const createGroup = vi.fn(async () => ({ id: "created-group" }));
    const refreshRoom = vi.fn(async () => ({ data: { xmtp_group_id: "already-bound-group" } }));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    setUnlockedXmtpKey(key);

    await renderSession({ groupId: null, autoBind: true, refreshRoom });
    await flush(8);

    expect(refreshRoom).toHaveBeenCalled();
    expect(createGroup).not.toHaveBeenCalled();
    expect(mocks.bindGroup).not.toHaveBeenCalled();
    expect(latest.session.kind).not.toBe("error");
  });

  it("does not auto-create the group when the member cannot bind it", async () => {
    const createGroup = vi.fn(async () => ({ id: "created-group" }));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    setUnlockedXmtpKey(key);

    await renderSession({ groupId: null, autoBind: false });
    await flush(8);

    expect(createGroup).not.toHaveBeenCalled();
    expect(mocks.bindGroup).not.toHaveBeenCalled();
    expect(latest.session.kind).toBe("noGroup");
  });

  it("surfaces a retryable Chinese bind failure without exposing the raw network exception", async () => {
    const createGroup = vi.fn(async () => {
      throw new Error("network exploded upstream");
    });
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    setUnlockedXmtpKey(key);

    await renderSession({ groupId: null, autoBind: true });
    await flush(8);

    expect(latest.session).toMatchObject({
      kind: "error",
      reason: "bind",
      message: "第一次开启端到端加密没有成功。你的口令和本机数据还在。请点“重试开启”；如果需要退出，点页面顶部的“立即锁定”。",
    });
    expect(latest.session.kind === "error" && latest.session.message).not.toContain("network exploded");
  });

  it("times out a never-settling client creation and retry builds a fresh client", async () => {
    vi.useFakeTimers();
    const firstCancel = vi.fn();
    mocks.createClientTask.mockReset()
      .mockImplementationOnce(() => ({
        promise: new Promise(() => {}),
        cancel: firstCancel,
      }));
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<Probe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(firstCancel).toHaveBeenCalledTimes(1);
    expect(latest.session).toMatchObject({ kind: "error", reason: "connect" });
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("重试连接");
    expect(message).not.toMatch(/XMTP|WASM|OPFS|Hub|0x/i);

    const secondClient = clientWithGroup(vi.fn());
    let resolveSecond!: (client: typeof secondClient) => void;
    mocks.createClientTask.mockImplementationOnce(() => ({
      promise: new Promise((resolve) => {
        resolveSecond = resolve;
      }),
      cancel: vi.fn(),
    }));

    await act(async () => {
      latest.reconnect();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(mocks.createClientTask).toHaveBeenCalledTimes(2);
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      resolveSecond(secondClient);
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.xmtpClient).toBe(secondClient);
    expect(latest.session.kind).toBe("connecting");
  });

  it("shares one 15-second recovery budget across client creation and the first sync", async () => {
    vi.useFakeTimers();
    const stalledClient = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        syncAll: vi.fn(() => new Promise(() => {})),
        getConversationById: vi.fn(async () => null),
        streamAllMessages: vi.fn(async () => (async function* () {})()),
      },
    };
    mocks.createClientTask.mockImplementationOnce(() => ({
      promise: new Promise((resolve) => {
        window.setTimeout(() => resolve(stalledClient), 14_500);
      }),
      cancel: vi.fn(),
    }));
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_499);
    });
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.xmtpClient).toBe(stalledClient);
    expect(stalledClient.conversations.syncAll).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(499);
    });
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session).toMatchObject({ kind: "error", reason: "stream" });
    expect(stalledClient.close).toHaveBeenCalled();
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("重试连接");
    expect(message).not.toMatch(/XMTP|WASM|OPFS|Hub|0x/i);
  });

  it("times out a never-settling first-time group bind inside the same 15-second budget", async () => {
    vi.useFakeTimers();
    const createGroup = vi.fn(() => new Promise(() => {}));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<Probe
      roomId="room"
      groupId={null}
      enabled
      autoBind
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 6; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(createGroup).toHaveBeenCalledTimes(1);
    expect(latest.session.kind).not.toBe("error");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(latest.session.kind).not.toBe("error");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session).toMatchObject({ kind: "error", reason: "bind" });
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("第一次开启端到端加密");
    expect(message).toContain("重试开启");
    expect(message).not.toMatch(/XMTP|WASM|OPFS|Hub|0x/i);
  });

  it("times out a never-settling Hub group bind inside the same 15-second budget", async () => {
    vi.useFakeTimers();
    const createGroup = vi.fn(async () => ({ id: "created-group" }));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    mocks.bindGroup.mockImplementation(() => new Promise(() => {}));
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<Probe
      roomId="room"
      groupId={null}
      enabled
      autoBind
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 6; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(mocks.bindGroup).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(latest.session).toMatchObject({ kind: "error", reason: "bind" });
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("重试开启");
  });

  it("gives a manual bind retry a fresh bounded budget", async () => {
    vi.useFakeTimers();
    const createGroup = vi.fn()
      .mockImplementationOnce(() => new Promise(() => {}))
      .mockImplementationOnce(async () => ({ id: "retry-group" }));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<Probe
      roomId="room"
      groupId={null}
      enabled
      autoBind
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 6; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(latest.session).toMatchObject({ kind: "error", reason: "bind" });

    await act(async () => {
      await latest.bindGroup();
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(createGroup).toHaveBeenCalledTimes(2);
    expect(mocks.bindGroup).toHaveBeenCalledWith("room", "retry-group");
  });

  it("gives a late group listener restart a fresh bounded budget", async () => {
    vi.useFakeTimers();
    let groupVisible = false;
    const group = readyGroup();
    const stream = idleStream();
    const client = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        sync: vi.fn(async () => {}),
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => groupVisible ? group : null),
        streamAllMessages: vi.fn(async () => stream),
      },
    };
    mocks.createClient.mockImplementation(async () => client);
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 10; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(latest.session).toMatchObject({ kind: "notInGroup", groupId: "group" });
    expect(client.conversations.sync).toHaveBeenCalledTimes(1);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(16_000);
    });
    expect(latest.session.kind).toBe("notInGroup");

    groupVisible = true;
    await act(async () => {
      latest.restartListener();
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 10; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }

    expect(client.conversations.sync).toHaveBeenCalledTimes(1);
    expect(client.conversations.syncAll).not.toHaveBeenCalled();
    expect(latest.session).toMatchObject({ kind: "ready", groupId: "group" });
    expect(client.close).not.toHaveBeenCalled();
  });

  it("closes the old client on lock and reaches ready again after re-unlock", async () => {
    vi.useFakeTimers();
    const firstStream = idleStream();
    const secondStream = idleStream();
    const makeClient = (stream: ReturnType<typeof idleStream>) => ({
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => readyGroup()),
        streamAllMessages: vi.fn(async () => stream),
      },
    });
    const firstClient = makeClient(firstStream);
    const secondClient = makeClient(secondStream);
    mocks.createClient
      .mockImplementationOnce(async () => firstClient)
      .mockImplementationOnce(async () => secondClient);
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 10; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(latest.session).toMatchObject({ kind: "ready", groupId: "group" });

    await act(async () => latest.lock());
    expect(firstClient.close).toHaveBeenCalledTimes(1);
    expect(latest.session.kind).toBe("locked");
    expect(latest.xmtpClient).toBeNull();

    await act(async () => latest.setUnlockedKey(key));
    for (let index = 0; index < 12; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }

    expect(mocks.createClientTask).toHaveBeenCalledTimes(2);
    expect(latest.xmtpClient).toBe(secondClient);
    expect(latest.session).toMatchObject({ kind: "ready", groupId: "group" });
    expect(firstClient.close).toHaveBeenCalledTimes(1);
    expect(secondClient.close).not.toHaveBeenCalled();
  });

  it("times out a hung sync within 15 seconds after lock and re-unlock", async () => {
    vi.useFakeTimers();
    const firstGroup = readyGroup();
    const firstClient = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => firstGroup),
        streamAllMessages: vi.fn(async () => idleStream()),
      },
    };
    let hangGroupSync = false;
    firstGroup.sync.mockImplementation(() => hangGroupSync ? new Promise(() => {}) : Promise.resolve());
    const stalledClient = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => firstGroup),
        streamAllMessages: vi.fn(async () => idleStream()),
      },
    };
    mocks.createClient
      .mockImplementationOnce(async () => firstClient)
      .mockImplementationOnce(async () => stalledClient);
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    for (let index = 0; index < 10; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(latest.session.kind).toBe("ready");
    hangGroupSync = true;
    await act(async () => latest.lock());
    expect(firstClient.close).toHaveBeenCalledTimes(1);

    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
    });
    for (let index = 0; index < 8; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(firstGroup.sync).toHaveBeenCalled();
    expect(stalledClient.conversations.syncAll).not.toHaveBeenCalled();
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(latest.session.kind).toBe("connecting");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
      await vi.advanceTimersByTimeAsync(0);
    });

    await expect(handoff.done).resolves.toMatchObject({ kind: "failed" });
    expect(latest.session).toMatchObject({ kind: "error", reason: "stream" });
    expect(stalledClient.close).toHaveBeenCalledTimes(1);
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("重试连接");
  });


  it("falls back to a bounded error if no connecting phase starts", async () => {
    vi.useFakeTimers();
    const client = { close: vi.fn() };
    mocks.createClient.mockImplementation(async () => client);
    setUnlockedXmtpKey(key);

    await act(async () => root.render(<Probe roomId="room" groupId="group" enabled refreshRoom={vi.fn(async () => undefined)} />));
    for (let index = 0; index < 5; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(latest.xmtpClient).toBe(client);
    expect(latest.session.kind).toBe("connecting");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(14_999);
    });
    expect(latest.session.kind).toBe("connecting");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(latest.session).toMatchObject({ kind: "error", reason: "connect" });
    expect(client.close).toHaveBeenCalledTimes(1);
    const message = latest.session.kind === "error" ? latest.session.message : "";
    expect(message).toContain("重试连接");
  });

  it("keeps an interactive unlock on the lock screen until the first sync reaches a visible result", async () => {
    vi.useFakeTimers();
    const stream = idleStream();
    let resolveSync!: () => void;
    const group = {
      ...readyGroup(),
      sync: vi.fn(() => new Promise<void>((resolve) => {
        resolveSync = resolve;
      })),
    };
    const client = {
      close: vi.fn(),
      inboxId: "mine",
      sendSyncRequest: vi.fn(async () => {}),
      conversations: {
        syncAll: vi.fn(async () => {}),
        getConversationById: vi.fn(async () => group),
        streamAllMessages: vi.fn(async () => stream),
      },
    };
    let resolveClient!: (value: typeof client) => void;
    mocks.createClient.mockImplementation(() => new Promise((resolve) => {
      resolveClient = resolve;
    }));

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    const stages: string[] = [];
    let unsubscribe = () => {};
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
      unsubscribe = handoff.subscribeStage((stage) => stages.push(stage));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session.kind).toBe("locked");
    expect(stages).toContain("connecting");

    await act(async () => {
      resolveClient(client);
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 8; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(latest.xmtpClient).toBe(client);
    expect(group.sync).toHaveBeenCalled();
    expect(latest.session.kind).toBe("locked");
    expect(stages).toContain("syncing");

    await act(async () => {
      resolveSync();
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 8; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    await expect(handoff.done).resolves.toEqual({ kind: "ready" });
    expect(latest.session).toMatchObject({ kind: "ready", groupId: "group" });
    unsubscribe();
  });

  it("canceling an interactive unlock closes the client, clears the key, and allows a clean re-unlock", async () => {
    vi.useFakeTimers();
    const firstStream = idleStream();
    const secondStream = idleStream();
    const makeClient = (stream: ReturnType<typeof idleStream>, groupSync: () => Promise<void>) => {
      const group = readyGroup();
      group.sync.mockImplementation(groupSync);
      return {
        close: vi.fn(),
        inboxId: "mine",
        sendSyncRequest: vi.fn(async () => {}),
        conversations: {
          syncAll: vi.fn(async () => {}),
          getConversationById: vi.fn(async () => group),
          streamAllMessages: vi.fn(async () => stream),
        },
      };
    };
    const firstClient = makeClient(firstStream, () => new Promise(() => {}));
    const secondClient = makeClient(secondStream, async () => {});
    mocks.createClient
      .mockImplementationOnce(async () => firstClient)
      .mockImplementationOnce(async () => secondClient);

    await act(async () => root.render(<CombinedProbe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    let firstHandoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      firstHandoff = latest.setUnlockedKey(key);
      firstHandoff.subscribeStage(() => {});
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 4; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(firstClient.conversations.streamAllMessages).toHaveBeenCalledTimes(1);
    expect(firstClient.conversations.syncAll).not.toHaveBeenCalled();
    expect(latest.session.kind).toBe("locked");

    await act(async () => {
      firstHandoff.cancel();
      await vi.advanceTimersByTimeAsync(0);
    });
    await expect(firstHandoff.done).resolves.toEqual({ kind: "cancelled" });
    expect(firstClient.close).toHaveBeenCalledTimes(1);
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(latest.session.kind).toBe("locked");
    expect(latest.xmtpClient).toBeNull();

    let secondHandoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      secondHandoff = latest.setUnlockedKey(key);
      secondHandoff.subscribeStage(() => {});
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 11; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    await expect(secondHandoff.done).resolves.toEqual({ kind: "ready" });
    expect(latest.xmtpClient).toBe(secondClient);
    expect(latest.session).toMatchObject({ kind: "ready", groupId: "group" });
    expect(secondClient.close).not.toHaveBeenCalled();
  });

  it("rolls an interactive unlock back without hanging when the network is offline", async () => {
    vi.useFakeTimers();
    let rejectCreation!: (error: Error) => void;
    const cancelCreation = vi.fn();
    mocks.createClientTask.mockReset().mockImplementationOnce(() => ({
      promise: new Promise((_resolve, reject) => {
        rejectCreation = reject;
      }),
      cancel: cancelCreation,
    }));

    await act(async () => root.render(<Probe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
      handoff.subscribeStage(() => {});
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session.kind).toBe("locked");

    await act(async () => {
      rejectCreation(new Error("network exploded upstream"));
      await vi.advanceTimersByTimeAsync(0);
    });
    for (let index = 0; index < 4; index += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
    }

    const result = await handoff.done;
    expect(result.kind).toBe("failed");
    expect(result.kind === "failed" ? result.message : "").toContain("加密网络连接不上或连接中断");
    expect(result.kind === "failed" ? result.message : "").not.toContain("network exploded");
    expect(cancelCreation).toHaveBeenCalled();
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(latest.session.kind).toBe("locked");
    expect(latest.xmtpClient).toBeNull();
  });

  it("rolls an interactive unlock back to locked input when the bounded connection fails", async () => {
    vi.useFakeTimers();
    const cancelCreation = vi.fn();
    mocks.createClientTask.mockReset().mockImplementationOnce(() => ({
      promise: new Promise(() => {}),
      cancel: cancelCreation,
    }));

    await act(async () => root.render(<Probe
      roomId="room"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));
    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
      handoff.subscribeStage(() => {});
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(latest.session.kind).toBe("locked");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
      await vi.advanceTimersByTimeAsync(0);
    });

    await expect(handoff.done).resolves.toMatchObject({ kind: "failed" });
    expect(cancelCreation).toHaveBeenCalled();
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(latest.session.kind).toBe("locked");
    expect(latest.xmtpClient).toBeNull();
  });

  it("keeps a same-room waiting draft available after interactive unlock cancellation", async () => {
    mocks.createClient.mockImplementation(() => new Promise(() => {}));
    await act(async () => root.render(<Probe
      roomId="room-a"
      groupId="group"
      enabled
      refreshRoom={vi.fn(async () => undefined)}
    />));

    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
      handoff.subscribeStage(() => {});
      rememberFirstUnlockDraft("取消后仍要保留的房间 A 草稿");
    });
    await act(async () => {
      handoff.cancel();
    });

    await expect(handoff.done).resolves.toEqual({ kind: "cancelled" });
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(currentFirstUnlockDraft()).toBe("取消后仍要保留的房间 A 草稿");
  });

  it("keeps in-flight waiting drafts isolated across keyed room switches and destroys them on explicit lock", async () => {
    mocks.createClient.mockImplementation(() => new Promise(() => {}));
    const refreshRoom = vi.fn(async () => undefined);
    await act(async () => root.render(<CancelOnUnmountProbe
      key="room-a"
      roomId="room-a"
      groupId="group"
      enabled
      refreshRoom={refreshRoom}
    />));

    let handoff!: ReturnType<HookResult["setUnlockedKey"]>;
    await act(async () => {
      handoff = latest.setUnlockedKey(key);
      handoff.subscribeStage(() => {});
      activeHandoffCancel = handoff.cancel;
      rememberFirstUnlockDraft("room-a waiting draft");
    });

    await act(async () => root.render(<CancelOnUnmountProbe
      key="room-b"
      roomId="room-b"
      groupId="group"
      enabled
      refreshRoom={refreshRoom}
    />));
    await flush(2);

    await expect(handoff.done).resolves.toEqual({ kind: "cancelled" });
    expect(currentFirstUnlockDraft()).toBe("");
    expect(currentFirstUnlockDraft()).not.toContain("room-a waiting draft");

    await act(async () => {
      rememberFirstUnlockDraft("room-b waiting draft");
    });
    await act(async () => root.render(<CancelOnUnmountProbe
      key="room-a"
      roomId="room-a"
      groupId="group"
      enabled
      refreshRoom={refreshRoom}
    />));
    await flush(2);

    expect(currentFirstUnlockDraft()).toBe("room-a waiting draft");
    expect(currentFirstUnlockDraft()).not.toContain("room-b waiting draft");

    await act(async () => root.render(<CancelOnUnmountProbe
      key="room-b"
      roomId="room-b"
      groupId="group"
      enabled
      refreshRoom={refreshRoom}
    />));
    await flush(2);
    expect(currentFirstUnlockDraft()).toBe("room-b waiting draft");

    const storedText = [localStorage, sessionStorage].flatMap((storage) => (
      Array.from({ length: storage.length }, (_, index) => storage.getItem(storage.key(index) ?? "") ?? "")
    )).join("\n");
    expect(storedText).not.toContain("room-a waiting draft");
    expect(storedText).not.toContain("room-b waiting draft");

    await act(async () => latest.lock());
    await act(async () => root.render(<CancelOnUnmountProbe
      key="room-a"
      roomId="room-a"
      groupId="group"
      enabled
      refreshRoom={refreshRoom}
    />));
    await flush(2);
    expect(currentFirstUnlockDraft()).toBe("");
  });

  it("keeps the first cache read fail-closed when the reconnected group is inactive", async () => {
    const secret = {
      id: "cached-secret", conversationId: "group", senderInboxId: "peer", content: "撤权前的本地明文缓存",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    const stream = idleStream();
    const group = {
      sync: vi.fn(async () => {}),
      isActive: vi.fn(async () => false),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [secret]),
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<MessagesProbe client={xmtpClientWithGroup(group, stream)} dispatch={dispatch} />));
    await flush(8);

    expect(group.sync).toHaveBeenCalled();
    expect(group.messages).not.toHaveBeenCalled();
    expect(latestMessages?.rawXmtpMessages).toEqual([]);
    expect(dispatch).toHaveBeenCalledWith({ type: "notInGroup", groupId: "group" });
    expect(stream.return).toHaveBeenCalled();
  });

  it("discards an in-flight cache read when revocation lands before the read resolves", async () => {
    const secret = {
      id: "late-cache-secret", conversationId: "group", senderInboxId: "peer", content: "在途读取到的撤权前明文",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    let active = true;
    let resolveMessages!: (messages: Array<typeof secret>) => void;
    const messagesPromise = new Promise<Array<typeof secret>>((resolve) => {
      resolveMessages = resolve;
    });
    const stream = idleStream();
    const group = {
      sync: vi.fn(async () => {}),
      isActive: vi.fn(async () => active),
      members: vi.fn(async () => []),
      messages: vi.fn(() => messagesPromise),
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<MessagesProbe client={xmtpClientWithGroup(group, stream)} dispatch={dispatch} />));
    await flush(4);
    expect(group.messages).toHaveBeenCalledTimes(1);

    active = false;
    await act(async () => {
      resolveMessages([secret]);
      await Promise.resolve();
    });
    await flush(8);

    expect(latestMessages?.rawXmtpMessages).toEqual([]);
    expect(dispatch).toHaveBeenCalledWith({ type: "notInGroup", groupId: "group" });
    expect(stream.return).toHaveBeenCalled();
  });

  it("does not resurrect retained plaintext on an offline reconnect after revocation", async () => {
    const secret = {
      id: "offline-cache-secret", conversationId: "group", senderInboxId: "peer", content: "离线前已经解密的明文",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    let active = true;
    const firstStream = idleStream();
    const onlineGroup = {
      sync: vi.fn(async () => {}),
      isActive: vi.fn(async () => active),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [secret]),
    };
    const dispatch = vi.fn();
    await act(async () => root.render(<MessagesProbe client={xmtpClientWithGroup(onlineGroup, firstStream)} dispatch={dispatch} />));
    await flush(8);
    expect(latestMessages?.rawXmtpMessages.map((entry) => entry.content)).toEqual(["离线前已经解密的明文"]);

    active = false;
    await act(async () => root.render(<MessagesProbe client={null} dispatch={dispatch} />));
    await flush(4);
    expect(latestMessages?.rawXmtpMessages).toEqual([]);

    const reconnectStream = idleStream();
    const revokedCacheGroup = {
      sync: vi.fn(async () => {}),
      isActive: vi.fn(async () => active),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [secret]),
    };
    dispatch.mockClear();
    await act(async () => root.render(<MessagesProbe client={xmtpClientWithGroup(revokedCacheGroup, reconnectStream)} dispatch={dispatch} />));
    await flush(8);

    expect(revokedCacheGroup.messages).not.toHaveBeenCalled();
    expect(latestMessages?.rawXmtpMessages).toEqual([]);
    expect(dispatch).toHaveBeenCalledWith({ type: "notInGroup", groupId: "group" });
    expect(reconnectStream.return).toHaveBeenCalled();
  });

  it("terminates plaintext and the stream when a visibility resync discovers revocation", async () => {
    const secret = {
      id: "visible-before-revoke", conversationId: "group", senderInboxId: "peer", content: "后台恢复前可见的明文",
      sentAt: new Date("2026-01-01T00:00:00Z"),
    };
    let active = true;
    const stream = idleStream();
    const group = {
      sync: vi.fn(async () => {}),
      isActive: vi.fn(async () => active),
      members: vi.fn(async () => []),
      messages: vi.fn(async () => [secret]),
    };
    const client = xmtpClientWithGroup(group, stream);
    const dispatch = vi.fn();
    await act(async () => root.render(<MessagesProbe client={client} dispatch={dispatch} />));
    await flush(8);
    expect(latestMessages?.rawXmtpMessages.map((entry) => entry.content)).toEqual(["后台恢复前可见的明文"]);

    active = false;
    dispatch.mockClear();
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await flush(8);

    expect(latestMessages?.rawXmtpMessages).toEqual([]);
    expect(stream.return).toHaveBeenCalled();
    expect(client.close).toHaveBeenCalled();
    expect(dispatch).toHaveBeenCalledWith({ type: "notInGroup", groupId: "group" });
  });

});
