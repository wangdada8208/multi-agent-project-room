// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Room } from "../../types/chat";
import { HomeRoomCard } from "./HomeRoomCard";
import type { HomeRoomStatusVm } from "./plainStatus";
import { isPlainHomeCopy } from "../../lib/domain/homeWorkspace";

const ROOM: Room = {
  id: "room-archive-card",
  name: "验收房间",
  description: "",
  created_by: "user-1",
  created_at: "2026-12-11T08:00:00Z",
  transport: "xmtp",
  xmtp_group_id: "group-1",
  settings_version: 1,
};

let container: HTMLDivElement;
let root: Root;

function renderCard(props: {
  archived?: boolean;
  onToggleArchived?: () => void;
  pendingCount?: number;
  attention?: HomeRoomStatusVm;
  room?: Room;
}) {
  const { room = ROOM, pendingCount = 0, ...rest } = props;
  act(() => root.render(
    <MemoryRouter>
      <HomeRoomCard
        room={room}
        currentUserId="user-1"
        currentUserName="我"
        pendingCount={pendingCount}
        confirmingDelete={false}
        deleting={false}
        onRequestDelete={vi.fn()}
        onCancelDelete={vi.fn()}
        onConfirmDelete={vi.fn()}
        {...rest}
      />
    </MemoryRouter>,
  ));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe("HomeRoomCard archive action", () => {
  it("offers 收进已完成 separately from delete and fires the callback", () => {
    const onToggle = vi.fn();
    renderCard({ onToggleArchived: onToggle });
    const archive = container.querySelector<HTMLButtonElement>("button[aria-label='收进已完成 验收房间']");
    expect(archive?.textContent).toContain("收进已完成");
    act(() => archive?.click());
    expect(onToggle).toHaveBeenCalledTimes(1);
    // 删除入口仍在，两者互不替代。
    expect(container.querySelector("button[aria-label='删除房间 验收房间']")).not.toBeNull();
  });

  it("offers restore when archived", () => {
    renderCard({ archived: true, onToggleArchived: vi.fn() });
    expect(container.querySelector("button[aria-label='恢复房间 验收房间']")?.textContent).toContain("恢复");
    expect(container.querySelector(".wb-room-card--archived")).not.toBeNull();
  });

  it("hides the archive action when no handler is wired", () => {
    renderCard({});
    expect(container.querySelector(".wb-room-card__archive")).toBeNull();
  });
});

describe("HomeRoomCard Direction C status polish", () => {
  it("marks decide cards with amber tone and attention status badge", () => {
    renderCard({ pendingCount: 3 });
    const card = container.querySelector(".wb-room-card");
    const status = container.querySelector(".wb-room-card__status");
    expect(card?.getAttribute("data-room-status")).toBe("decide");
    expect(card?.classList.contains("wb-room-card--decide")).toBe(true);
    expect(status?.getAttribute("data-tone")).toBe("decide");
    expect(status?.textContent).toBe("等你拍板 3");
  });

  it("caps high pending counts at 99+ on the card badge", () => {
    renderCard({ pendingCount: 140 });
    expect(container.querySelector(".wb-room-card__status")?.textContent).toBe("等你拍板 99+");
  });

  it("marks working rooms with jade tone class and data attribute", () => {
    renderCard({
      attention: { roomId: ROOM.id, kind: "working", sourceKind: "working", label: "正在处理", count: 2 },
    });
    const card = container.querySelector(".wb-room-card");
    const status = container.querySelector(".wb-room-card__status");
    expect(card?.getAttribute("data-room-status")).toBe("working");
    expect(card?.classList.contains("wb-room-card--working")).toBe(true);
    expect(status?.getAttribute("data-tone")).toBe("working");
    expect(status?.textContent).toBe("正在处理 2");
  });

  it("marks review rooms with review tone class and plain label", () => {
    renderCard({
      attention: { roomId: ROOM.id, kind: "review", sourceKind: "review", label: "已完成", count: 1 },
    });
    const card = container.querySelector(".wb-room-card");
    expect(card?.getAttribute("data-room-status")).toBe("review");
    expect(card?.classList.contains("wb-room-card--review")).toBe(true);
    expect(container.querySelector(".wb-room-card__status")?.textContent).toBe("已完成");
  });

  it("renders the jade encryption lock marker when the room group is ready", () => {
    renderCard({ room: ROOM });
    expect(container.querySelector(".wb-room-card__lock")).not.toBeNull();
  });

  it("hides the lock icon and uses plain-language fallback copy before group setup", () => {
    renderCard({ room: { ...ROOM, xmtp_group_id: null } });
    expect(container.querySelector(".wb-room-card__lock")).toBeNull();
    const summary = container.querySelector(".wb-room-card__last")?.textContent ?? "";
    expect(summary).toContain("还没有消息");
    expect(isPlainHomeCopy(summary)).toBe(true);
  });

  it("defaults idle rooms to the calm idle card state", () => {
    renderCard({});
    expect(container.querySelector(".wb-room-card")?.getAttribute("data-room-status")).toBe("idle");
    expect(container.querySelector(".wb-room-card")?.classList.contains("wb-room-card--idle")).toBe(true);
  });

  it("keeps card summary text free of engineering jargon", () => {
    renderCard({ room: { ...ROOM, description: "产品发布准备讨论" } });
    const text = container.textContent ?? "";
    expect(isPlainHomeCopy(text)).toBe(true);
  });
});
