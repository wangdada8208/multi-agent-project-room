// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { RequestActions } from "./PendingRequestBanner";
import type { PendingRequest } from "../../lib/domain/pendingRequests";

const agent: PendingRequest = {
  id: "agent", token: "invite-agent", kind: "agent", status: "pending", displayName: "Muse",
  redeemer_address: "0x1", redeemer_user_id: null, agent_user_id: null, seat_id: null,
  approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
};

it("keeps RequestActions available for management surfaces", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  const onDecide = vi.fn();

  try {
    act(() => root.render(<RequestActions request={agent} busy={false} onDecide={onDecide} />));
    const approve = [...container.querySelectorAll("button")].find((button) => button.textContent === "批准入房");
    act(() => approve?.click());
    expect(onDecide).toHaveBeenCalledWith(agent, true);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
