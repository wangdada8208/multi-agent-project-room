// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { PendingRequestBanner, RequestActions } from "./PendingRequestBanner";
import type { PendingRequest } from "../../lib/domain/pendingRequests";

const agent: PendingRequest = {
  id: "agent", token: "invite-agent", kind: "agent", status: "pending", displayName: "Muse",
  redeemer_address: "0x1", redeemer_user_id: null, agent_user_id: null, seat_id: null,
  approved_scopes: null, decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
};
const human: PendingRequest = { ...agent, id: "human", kind: "human", displayName: "林溪" };

it("keeps only a compact jump affordance in the legacy banner path", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  const onDecide = vi.fn();
  const onOpen = vi.fn();

  try {
    act(() => root.render(<PendingRequestBanner requests={[agent, human]} isOwner={false} busy={false} error="" onDecide={onDecide} onOpen={onOpen} />));
    expect(container.querySelector(".wb-pending")).toBeNull();

    act(() => root.render(<PendingRequestBanner requests={[agent, human]} isOwner busy={false} error="" onDecide={onDecide} onOpen={onOpen} />));
    expect(container.textContent).toContain("2 件等你拍板");
    expect(container.textContent).not.toContain("批准入房");
    expect(container.textContent).not.toContain("查看全部申请");
    act(() => container.querySelector<HTMLButtonElement>(".wb-pending__jump")?.click());
    expect(onOpen).toHaveBeenCalledOnce();

    act(() => root.render(<PendingRequestBanner requests={[]} syncing="Muse" isOwner busy={false} error="" onDecide={onDecide} onOpen={onOpen} />));
    expect(container.textContent).toContain("正在让对方进入加密房间…");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});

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
