// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearUnlockedXmtpKey,
  hasUnlockedXmtpKey,
  lockXmtpIdentity,
  rememberUnlockedXmtpKey,
  SESSION_UNLOCK_STORAGE_KEY,
} from "../../lib/xmtpLocalIdentity";
import { useXmtpSession } from "./useXmtpSession";
import { useXmtpMessages } from "./useXmtpMessages";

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

describe("useXmtpSession", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    sessionStorage.clear();
    lockXmtpIdentity();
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
    lockXmtpIdentity();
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

  it("restores the remembered session after a simulated refresh and manual lock clears it immediately", async () => {
    mocks.createClient.mockImplementation(async () => clientWithGroup(vi.fn()));
    rememberUnlockedXmtpKey(key, true);

    await renderSession({ groupId: "group" });
    expect(mocks.createClient).toHaveBeenCalledTimes(1);
    expect(latest.draftKeyMaterial).toBe(key);

    act(() => root.unmount());
    clearUnlockedXmtpKey();
    root = createRoot(host);
    await renderSession({ groupId: "group" });

    expect(mocks.createClient).toHaveBeenCalledTimes(2);
    expect(latest.draftKeyMaterial).toBe(key);

    await act(async () => latest.lock());
    await flush();
    expect(sessionStorage.getItem(SESSION_UNLOCK_STORAGE_KEY)).toBeNull();
    expect(hasUnlockedXmtpKey()).toBe(false);
    expect(latest.draftKeyMaterial).toBeNull();
    expect(latest.xmtpClient).toBeNull();
    expect(latest.session.kind).toBe("locked");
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
    expect(refreshRoom).toHaveBeenCalledTimes(2);
    await flush(4);
    expect(createGroup).toHaveBeenCalledTimes(1);
  });

  it("does not create a second group when a refresh shows another owner already bound the room", async () => {
    const createGroup = vi.fn(async () => ({ id: "created-group" }));
    const refreshRoom = vi.fn(async () => ({ data: { xmtp_group_id: "already-bound-group" } }));
    mocks.createClient.mockImplementation(async () => clientWithGroup(createGroup));
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
    rememberUnlockedXmtpKey(key, true);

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
});
