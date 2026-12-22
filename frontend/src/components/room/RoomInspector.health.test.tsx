// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RoomInspector, type InspectorPeekModel } from "./RoomInspector";

let container: HTMLDivElement;
let root: Root;

function peekWithRow(updatedAt: string): InspectorPeekModel {
  return {
    pendingCount: 0,
    pendingNames: [],
    assistantRows: [{
      seatId: "seat-health",
      label: "小蓝",
      workState: "working",
      updatedAt,
    }],
    checklist: null,
    onlineMembers: [],
  };
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(window, "innerWidth", "get").mockReturnValue(1280);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("RoomInspector assistant health", () => {
  it("shows 刚刚汇报过 for a fresh heartbeat timestamp", () => {
    act(() => root.render(
      <RoomInspector level="peek" tab="members" pending={0}
        peek={peekWithRow(new Date(Date.now() - 30_000).toISOString())}
        onTab={vi.fn()} onClose={vi.fn()}><span /></RoomInspector>,
    ));
    expect(container.querySelector(".wb-peek-assistant__health")?.textContent).toBe("刚刚汇报过");
  });

  it("shows 超过 3 分钟未响应 for a stale timestamp", () => {
    act(() => root.render(
      <RoomInspector level="peek" tab="members" pending={0}
        peek={peekWithRow(new Date(Date.now() - 10 * 60_000).toISOString())}
        onTab={vi.fn()} onClose={vi.fn()}><span /></RoomInspector>,
    ));
    expect(container.querySelector(".wb-peek-assistant__health")?.textContent).toBe("超过 3 分钟未响应");
  });

  it("renders no health line without a timestamp", () => {
    const peek = peekWithRow("");
    peek.assistantRows = [{ seatId: "seat-health", label: "小蓝", workState: "working", updatedAt: null }];
    act(() => root.render(
      <RoomInspector level="peek" tab="members" pending={0} peek={peek} onTab={vi.fn()} onClose={vi.fn()}><span /></RoomInspector>,
    ));
    expect(container.querySelector(".wb-peek-assistant__health")).toBeNull();
  });
});
