// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Room } from "../../types/chat";
import { HomeRoomCard } from "./HomeRoomCard";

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

function renderCard(props: { archived?: boolean; onToggleArchived?: () => void }) {
  act(() => root.render(
    <MemoryRouter>
      <HomeRoomCard
        room={ROOM}
        currentUserId="user-1"
        currentUserName="我"
        pendingCount={0}
        confirmingDelete={false}
        deleting={false}
        onRequestDelete={vi.fn()}
        onCancelDelete={vi.fn()}
        onConfirmDelete={vi.fn()}
        {...props}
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
