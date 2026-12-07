// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMessageSearch } from "./useMessageSearch";

vi.mock("../../lib/api", () => ({ searchMessages: vi.fn(async () => []) }));

type Search = ReturnType<typeof useMessageSearch>;
let latest: Search;

function Probe({ roomId }: { roomId: string }) {
  latest = useMessageSearch({
    roomId,
    transport: "hub",
    groupId: null,
    rawMessages: [],
    displayById: new Map(),
  });
  return null;
}

describe("useMessageSearch room scoping", () => {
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

  it("does not carry an open search or its query across a room switch", () => {
    const view = (roomId: string) => <Probe roomId={roomId} />;
    act(() => root.render(view("room-1")));
    act(() => {
      latest.setSearchQuery("甲房间关键词");
      latest.setSearchSender("sender-1");
      latest.setShowSearch(true);
    });
    expect(latest.showSearch).toBe(true);
    expect(latest.searchQuery).toBe("甲房间关键词");

    act(() => root.render(view("room-2")));

    expect(latest.showSearch).toBe(false);
    expect(latest.searchQuery).toBe("");
    expect(latest.searchSender).toBe("");
    expect(latest.searchResults).toEqual([]);
  });
});
