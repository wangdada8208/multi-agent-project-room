// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { redemptionsKey } from "./useRoomData";
import { usePendingRequests } from "./usePendingRequests";

type Pending = ReturnType<typeof usePendingRequests>;
let latest: Pending;

function Probe() {
  latest = usePendingRequests("room-1", true);
  return null;
}

describe("usePendingRequests bootstrap cache", () => {
  let client: QueryClient;
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    client.clear();
    host.remove();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("reads fresh hydrated pending redemptions without an immediate duplicate request", async () => {
    const redemption = {
      id: "redemption-1", token: "token-1", kind: "human", status: "pending", redeemer_user_id: "user-2",
      redeemer_address: null, agent_user_id: null, seat_id: null, approved_scopes: null, decided_by: null,
      decided_at: null, deny_reason: null, expires_at: null, created_at: "2026-01-01T00:00:00Z",
      redeemer_display_name: "申请者", redeemer_username: "applicant",
    };
    client.setQueryData([...redemptionsKey("room-1"), "pending"], [redemption]);
    const fetcher = vi.fn(async () => Response.json({ redemptions: [] }));
    vi.stubGlobal("fetch", fetcher);

    act(() => root.render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>));
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });

    expect(latest.requests).toEqual([expect.objectContaining({ id: "redemption-1", displayName: "申请者" })]);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
