// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HubSeatView, SeatViewLocal } from "../../../lib/localHelper";
import type { PendingRequest } from "../../../lib/domain/pendingRequests";
import type { SeatWorkStateView } from "../../../lib/seatWorkStates";
import type { AssistantActivity } from "../../../lib/domain/streamItems";
import { MembersTab } from "./MembersTab";

vi.mock("../../panels/PermissionsPanel", () => ({
  PermissionsPanel: () => <div>权限详情</div>,
}));

const address = (letter: string) => `0x${letter.repeat(40)}`;
function hubSeat(id: string, name: string, over: Partial<HubSeatView> = {}): HubSeatView {
  return {
    seat_id: id,
    room_id: "room-1",
    agent_user_id: `agent-${id}`,
    agent_display_name: name,
    owner_user_id: "me",
    kind: "codex",
    trust_tier: "local-cli",
    xmtp_address: address(id.padEnd(1, "a").slice(0, 1)),
    group_status: "added",
    source: "helper",
    paused_at: null,
    ...over,
  };
}
function localSeat(id: string, over: Partial<SeatViewLocal> = {}): SeatViewLocal {
  return {
    seatId: id,
    agentKey: "codex",
    roomId: "room-1",
    roomName: "房间",
    xmtpAddress: address("a"),
    consolePort: 8791,
    status: "running",
    lastError: null,
    pausedAt: null,
    responseMode: "active",
    loopGuardPaused: false,
    consecutiveAgentTurns: 0,
    loopGuardLimit: 6,
    ...over,
  };
}

function makeActions() {
  return {
    removingId: null,
    removeError: "",
    pausingId: null,
    pauseError: "",
    modeChangingId: null,
    modeError: "",
    handleRemoveSeat: vi.fn(async () => {}),
    handleSetPaused: vi.fn(async () => {}),
    handleSetResponseMode: vi.fn(async () => {}),
  };
}

describe("MembersTab assistant response modes and loop guard", () => {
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

  function render({ seats, locals, actions = makeActions(), requests = [], seatWorkStates, onMarkWorkIdle, onPrefill, assistantActivities, activityLocked }: {
    seats: HubSeatView[];
    locals: SeatViewLocal[];
    actions?: ReturnType<typeof makeActions>;
    requests?: PendingRequest[];
    seatWorkStates?: ReadonlyMap<string, SeatWorkStateView>;
    onMarkWorkIdle?: (seatId: string) => void;
    onPrefill?: (text: string) => void;
    assistantActivities?: readonly AssistantActivity[];
    activityLocked?: boolean;
  }) {
    act(() => root.render(<MemoryRouter><MembersTab
      requests={requests}
      requestActions={{ busy: false, error: "", onDecide: vi.fn() }}
      seats={seats}
      localSeats={locals}
      seatActions={actions}
      permissions={{ roomId: "room-1", isOwner: true, permissionsQuery: { data: { members: [] }, isPending: false } as never }}
      currentUserId="me"
      online={new Set()}
      onInvite={vi.fn()}
      seatWorkStates={seatWorkStates}
      updatingWorkSeatId={null}
      workStateError=""
      onMarkWorkIdle={onMarkWorkIdle}
      onPrefill={onPrefill}
      assistantActivities={assistantActivities}
      activityLocked={activityLocked}
    /></MemoryRouter>));
    return actions;
  }

  it("renders active, watch, and stopped as plain Chinese states", () => {
    render({
      seats: [
        hubSeat("s-active", "小积极"),
        hubSeat("s-watch", "小安静"),
        hubSeat("s-paused", "小停用", { paused_at: "2026-11-29T00:00:00Z" }),
      ],
      locals: [
        localSeat("s-active", { responseMode: "active" }),
        localSeat("s-watch", { responseMode: "watch" }),
        localSeat("s-paused", { responseMode: "watch", pausedAt: "2026-11-29T00:00:00Z", status: "stopped" }),
      ],
    });

    expect(host.textContent).toContain("积极发言 · 由你接入");
    expect(host.textContent).toContain("安静旁听 · 由你接入");
    expect(host.textContent).toContain("已停用 · 由你接入");
    expect(host.textContent).not.toContain("responseMode");
    expect(host.textContent).not.toContain("active");
  });

  it("switches a local assistant to watch in one click", async () => {
    const seat = hubSeat("s-active", "小积极");
    const actions = render({ seats: [seat], locals: [localSeat("s-active", { responseMode: "active" })] });
    const watch = [...host.querySelectorAll("button")].find((button) => button.textContent === "安静旁听");
    expect(watch).toBeDefined();
    await act(async () => watch?.click());
    expect(actions.handleSetResponseMode).toHaveBeenCalledWith(seat, "watch");
  });

  it("shows the real human applicant identity in the pending approval row", () => {
    const pendingHuman = {
      id: "join-real-human",
      token: "invite-token",
      kind: "human",
      status: "pending",
      redeemer_user_id: "user-2",
      redeemer_address: null,
      agent_user_id: null,
      seat_id: null,
      approved_scopes: null,
      decided_by: null,
      decided_at: null,
      deny_reason: null,
      expires_at: null,
      created_at: "2026-11-28T12:00:00Z",
      displayName: "协作者",
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    };
    render({ seats: [], locals: [], requests: [pendingHuman] });

    const pendingRow = host.querySelector(".wb-seat--pending");
    expect(pendingRow?.textContent).toContain("林小满");
    expect(pendingRow?.textContent).not.toContain("协作者 通过邀请链接");
  });

  it("shows the six-turn guard notice and removes it when helper state clears", () => {
    const seat = hubSeat("s-guard", "小护栏");
    const guarded = localSeat("s-guard", { loopGuardPaused: true, consecutiveAgentTurns: 6 });
    const actions = render({ seats: [seat], locals: [guarded] });
    expect(host.textContent).toContain("助手已暂时停止主动发言");
    expect(host.textContent).toContain("连续助手对话已达 6 轮");
    expect(host.textContent).toContain("你发任意消息即可恢复");

    act(() => root.render(<MemoryRouter><MembersTab
      requests={[]}
      requestActions={{ busy: false, error: "", onDecide: vi.fn() }}
      seats={[seat]}
      localSeats={[localSeat("s-guard")]}
      seatActions={actions}
      permissions={{ roomId: "room-1", isOwner: true, permissionsQuery: { data: { members: [] }, isPending: false } as never }}
      currentUserId="me"
      online={new Set()}
      onInvite={vi.fn()}
    /></MemoryRouter>));
    expect(host.textContent).not.toContain("助手已暂时停止主动发言");
  });
  it("shows the three non-idle work states as plain badges and marks review complete in one click", async () => {
    const onMarkWorkIdle = vi.fn();
    const seats = [
      hubSeat("s-working", "小干"),
      hubSeat("s-blocked", "小卡"),
      hubSeat("s-review", "小验"),
    ];
    render({
      seats,
      locals: [],
      onMarkWorkIdle,
      seatWorkStates: new Map([
        ["s-working", { seatId: "s-working", workState: "working", updatedAt: null }],
        ["s-blocked", { seatId: "s-blocked", workState: "blocked", updatedAt: null }],
        ["s-review", { seatId: "s-review", workState: "needs_review", updatedAt: null }],
      ]),
    });

    expect(host.textContent).toContain("干活中");
    expect(host.textContent).toContain("等你拍板");
    expect(host.textContent).toContain("等你验收");
    const review = [...host.querySelectorAll("button")].find((button) => button.textContent === "已验收");
    expect(review).toBeDefined();
    await act(async () => review?.click());
    expect(onMarkWorkIdle).toHaveBeenCalledWith("s-review");
  });

  it("fills the composer with a mention-ready quick command without sending it", async () => {
    const onPrefill = vi.fn();
    render({ seats: [hubSeat("s-codex", "Codex")], locals: [], onPrefill });

    expect(host.textContent).toContain("不知道怎么开口？");
    expect(host.textContent).toContain("擅长补边界、拆步骤、修小问题");
    const command = [...host.querySelectorAll("button")].find((button) => button.textContent === "补边界检查");
    expect(command).toBeDefined();
    await act(async () => command?.click());
    expect(onPrefill).toHaveBeenCalledWith("@Codex 帮我补一组边界检查");
  });

  it("shows the latest assistant activity summary and a plain locked fallback", () => {
    const seat = hubSeat("s-activity", "小回报");
    const activity: AssistantActivity = {
      messageId: "m-activity",
      senderId: "s-activity",
      senderName: "小回报",
      actor: "local",
      summary: "已经修好登录页，正在等你验收。",
      createdAt: "2026-11-30T12:00:00.000Z",
    };

    render({ seats: [seat], locals: [], assistantActivities: [activity] });
    expect(host.textContent).toContain("空闲");
    expect(host.textContent).toContain("最近：已经修好登录页，正在等你验收。");

    render({ seats: [seat], locals: [], assistantActivities: [activity], activityLocked: true });
    expect(host.textContent).toContain("最近：解锁后查看最近摘要");
    expect(host.textContent).not.toContain("已经修好登录页");
  });

});
