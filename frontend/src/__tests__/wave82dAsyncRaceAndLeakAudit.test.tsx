// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Composer } from "../components/room/Composer";
import { useRoomRequestDecisions } from "../hooks/room/useRoomRequestDecisions";
import { useSeatWorkStates } from "../hooks/room/useSeatWorkStates";
import {
  clearChunkedAttachmentTransferState,
  getChunkedAttachmentSendProgress,
  registerOutboundChunkedAttachment,
  sendOutboundChunkedAttachment,
} from "../lib/encryptedAttachmentChunks";
import type { PendingRequest } from "../lib/domain/pendingRequests";
import { useChatStore } from "../stores/chatStore";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function flush(times = 4) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

function request(id: string, displayName: string): PendingRequest {
  return {
    id,
    token: `token-${id}`,
    kind: "human",
    status: "pending",
    redeemer_user_id: `user-${id}`,
    redeemer_address: `0x${id.padStart(40, "0")}`.slice(0, 42),
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-01-01T00:00:00.000Z",
    displayName,
  };
}

describe("Wave 82D room-switch async race reproductions", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("keeps approval decision progress, errors, and busy state inside the room that started them", async () => {
    type Decide = Parameters<typeof useRoomRequestDecisions>[0];
    type Decisions = ReturnType<typeof useRoomRequestDecisions>;
    const latest: { current: Decisions | null } = { current: null };
    const first = deferred<unknown>();
    const firstDecide = {
      mutateAsync: vi.fn(() => first.promise),
      isPending: true,
    } as unknown as Decide;
    const secondDecide = {
      mutateAsync: vi.fn(async () => ({})),
      isPending: false,
    } as unknown as Decide;

    function Probe({ roomId, decide }: { roomId: string; decide: Decide }) {
      latest.current = useRoomRequestDecisions(decide, {}, true, roomId);
      return null;
    }

    act(() => root.render(<Probe roomId="room-a" decide={firstDecide} />));
    const approved = request("red-a", "甲房间成员");
    await act(async () => {
      const pending = latest.current?.onDecide(approved, true);
      first.resolve({});
      await pending;
    });
    expect(latest.current?.syncing).toBe("甲房间成员");

    act(() => root.render(<Probe roomId="room-b" decide={secondDecide} />));
    expect(latest.current?.syncing).toBeUndefined();

    const failing = deferred<unknown>();
    const failingDecide = {
      mutateAsync: vi.fn(() => failing.promise),
      isPending: true,
    } as unknown as Decide;
    act(() => root.render(<Probe roomId="room-a" decide={failingDecide} />));
    void latest.current?.onDecide(request("red-a2", "甲房间第二个成员"), true);
    act(() => root.render(<Probe roomId="room-b" decide={secondDecide} />));
    failing.reject(new Error("甲房间网络失败"));
    await flush();

    expect(latest.current?.error).toBe("");
    await act(async () => {
      await latest.current?.onDecide(request("red-b", "乙房间成员"), true);
    });
    expect(secondDecide.mutateAsync).toHaveBeenCalled();
  });

  it("does not publish a delayed seat-work-state failure into the next room or block that room", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);
    const post = deferred<Response>();
    fetcher.mockImplementation(async (input, init) => {
      if (init?.method === "POST") return post.promise;
      const room = String(input).includes("room-b") ? [] : [{ seat_id: "seat-1", work_state: "needs_review", updated_at: null }];
      return Response.json(room);
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    type WorkStates = ReturnType<typeof useSeatWorkStates>;
    const latest: { current: WorkStates | null } = { current: null };
    function Probe({ roomId }: { roomId: string }) {
      latest.current = useSeatWorkStates(roomId, true);
      return null;
    }
    const view = (roomId: string) => <QueryClientProvider client={client}><Probe roomId={roomId} /></QueryClientProvider>;

    act(() => root.render(view("room-a")));
    await flush();
    void latest.current?.markSeatIdle("seat-1");
    act(() => root.render(view("room-b")));
    await flush();
    post.reject(new Error("room-a failed"));
    await flush();

    expect(latest.current?.updateError).toBe("");
    expect(latest.current?.updatingSeatId).toBeNull();
    client.clear();
  });

  it("resets composer sending state on room switch and keeps a late send failure out of the next room", async () => {
    const send = deferred<boolean>();
    const onSend = vi.fn(() => send.promise);
    const render = (roomId: string) => <Composer disabled={false} onlineAgents={[]} onSend={onSend} roomId={roomId} />;
    act(() => root.render(render("room-a")));
    const input = host.querySelector<HTMLTextAreaElement>("textarea");
    if (!input) throw new Error("missing composer textarea");
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
    act(() => {
      setter?.call(input, "房间 A 待发消息");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const button = host.querySelector<HTMLButtonElement>(".wb-send");
    if (!button) throw new Error("missing send button");
    await act(async () => button.click());
    expect(onSend).toHaveBeenCalled();

    act(() => root.render(render("room-b")));
    const switchedButton = host.querySelector<HTMLButtonElement>(".wb-send");
    expect(switchedButton?.dataset.state).toBe("empty");
    expect(switchedButton?.disabled).toBe(true);
    expect(switchedButton?.getAttribute("aria-busy")).not.toBe("true");

    send.resolve(false);
    await flush();
    expect(host.textContent).not.toContain("这条消息没有发出去");
  });
});

describe("Wave 82D long-running memory bound reproductions", () => {
  afterEach(() => {
    clearChunkedAttachmentTransferState();
    useChatStore.setState(useChatStore.getInitialState());
  });

  it("bounds terminal chunked-attachment send progress entries instead of keeping one object per attachment forever", async () => {
    clearChunkedAttachmentTransferState();
    for (const id of ["progress-a", "progress-b", "progress-c"]) {
      registerOutboundChunkedAttachment({
        attachmentId: id,
        fileName: `${id}.bin`,
        byteSize: 1,
        chunks: [new Uint8Array(16)],
      });
      await sendOutboundChunkedAttachment({
        attachmentId: id,
        manifestContent: `manifest-${id}`,
        send: async () => {},
      });
    }
    expect(getChunkedAttachmentSendProgress("progress-a")).toBeNull();
    expect(getChunkedAttachmentSendProgress("progress-c")?.status).toBe("sent");
  });

  it("bounds hub messages retained per room while preserving the newest live messages", () => {
    useChatStore.setState({ messages: [], participants: [], tasks: [], connectionStatus: "open" });
    for (let index = 0; index < 2001; index += 1) {
      useChatStore.getState().addMessage({
        id: `m-${index}`,
        room_id: "room-long-run",
        sender_id: "agent-1",
        sender_type: "agent",
        sender_name: "助手",
        content: `message ${index}`,
        msg_type: "text",
        created_at: new Date(Date.UTC(2026, 0, 1, 0, 0, index)).toISOString(),
      });
    }
    const messages = useChatStore.getState().messages.filter((message) => message.room_id === "room-long-run");
    expect(messages.length).toBeLessThanOrEqual(2000);
    expect(messages.some((message) => message.id === "m-2000")).toBe(true);
    expect(messages.some((message) => message.id === "m-0")).toBe(false);
  });
});
