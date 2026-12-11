// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ROOM_QUIET_UNTIL_OPEN_SENTINEL } from "../../lib/domain/roomQuiet";
import { RoomHeader } from "./RoomHeader";

let container: HTMLDivElement;
let root: Root;

function renderHeader(quietUntil: number | null, onQuietUntilChange = vi.fn()) {
  act(() => root.render(<MemoryRouter><RoomHeader
    name="产品讨论"
    avatars={[]}
    pending={2}
    inspector={false}
    notifications={false}
    searchOpen={false}
    quietUntil={quietUntil}
    onQuietUntilChange={onQuietUntilChange}
    onSearch={vi.fn()}
    onNotify={vi.fn()}
    onInvite={vi.fn()}
    onMembers={vi.fn()}
    onInspector={vi.fn()}
  /></MemoryRouter>));
  return onQuietUntilChange;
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

describe("RoomHeader room quiet menu", () => {
  it("offers quiet for one hour or until the room is opened again", () => {
    const onChange = renderHeader(null);
    const trigger = container.querySelector<HTMLButtonElement>("button[aria-label='房间安静设置']");
    expect(trigger).not.toBeNull();
    act(() => trigger?.click());
    const items = [...container.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")];
    expect(items.map((item) => item.textContent?.trim())).toEqual(["安静 1 小时", "安静到我打开它"]);
    const before = Date.now();
    act(() => items[0].click());
    expect(onChange).toHaveBeenCalledTimes(1);
    const until = (onChange as ReturnType<typeof vi.fn>).mock.calls[0][0] as number;
    expect(until).toBeGreaterThanOrEqual(before + 3_600_000 - 1000);
    expect(until).toBeLessThanOrEqual(Date.now() + 3_600_000 + 1000);
  });

  it("sends the until-open sentinel and keeps the pending-approval dot visible", () => {
    const onChange = renderHeader(ROOM_QUIET_UNTIL_OPEN_SENTINEL);
    // 高风险待拍板红点在安静时仍然显示。
    expect(container.querySelector(".wb-room-more__dot")).not.toBeNull();
    const trigger = container.querySelector<HTMLButtonElement>("button[aria-label^='房间安静设置']");
    act(() => trigger?.click());
    expect(container.textContent).toContain("等你拍板的高风险事项仍会提醒");
    const untilOpen = [...container.querySelectorAll<HTMLButtonElement>(".wb-room-quiet__item")]
      .find((item) => item.textContent?.trim() === "安静到我打开它");
    act(() => untilOpen?.click());
    expect(onChange).toHaveBeenCalledWith(ROOM_QUIET_UNTIL_OPEN_SENTINEL);
  });

  it("hides the quiet entry entirely when no change handler is wired (locked room)", () => {
    act(() => root.render(<MemoryRouter><RoomHeader
      name="产品讨论" avatars={[]} pending={0} inspector={false} notifications={false} searchOpen={false}
      onSearch={vi.fn()} onNotify={vi.fn()} onInvite={vi.fn()} onMembers={vi.fn()} onInspector={vi.fn()}
    /></MemoryRouter>));
    expect(container.querySelector(".wb-room-quiet")).toBeNull();
  });
});
