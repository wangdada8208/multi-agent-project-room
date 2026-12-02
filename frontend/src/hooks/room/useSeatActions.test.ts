import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { removeSeatFromRoom } from "./useSeatActions";
import type { HubSeatView } from "../../lib/localHelper";

const address = "0x" + "ab".repeat(20);
const seat: HubSeatView = {
  seat_id: "seat", room_id: "room", agent_user_id: "agent", owner_user_id: "owner",
  agent_display_name: "Codex", kind: "codex", xmtp_address: address, group_status: "added",
};
const revocation = {
  id: "rev-1", room_id: "room", target_type: "seat", target_user_id: "agent", target_seat_id: "seat",
  target_xmtp_address: address, xmtp_group_id: "group", generation: 1, status: "revoking", reason: "seat_removed",
};
const fetcher = vi.fn<typeof fetch>();
const remove = vi.fn<() => Promise<void>>();
const group = {
  sync: vi.fn(async () => undefined),
  members: vi.fn(async () => [{ accountIdentifiers: [{ identifier: address }] }]),
  addMembersByIdentifiers: vi.fn(),
  removeMembersByIdentifiers: remove,
  send: vi.fn(async () => undefined),
};
const client = { conversations: { getConversationById: vi.fn(async () => group), syncAll: vi.fn(async () => undefined) } };
const calls: string[] = [];

beforeEach(() => {
  vi.clearAllMocks();
  calls.length = 0;
  group.members.mockImplementation(async () => [{ accountIdentifiers: [{ identifier: address }] }]);
  remove.mockResolvedValue();
  fetcher.mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/seats/seat") && init?.method === "DELETE") {
      calls.push("hub-delete");
      return new Response(null, { status: 204 });
    }
    if (url.endsWith("/revocations")) {
      calls.push("list-revocations");
      return Response.json({ revocations: [revocation] });
    }
    if (url.endsWith("/revocations/rev-1/confirm")) {
      calls.push("confirm");
      return Response.json({ revocation: { ...revocation, status: "revoked" } });
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetcher);
});
afterEach(() => vi.unstubAllGlobals());

it("deletes Hub authorization first, then finishes the durable XMTP revocation", async () => {
  let finish: () => void = () => {};
  remove.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  const removing = removeSeatFromRoom(seat, client, "group");
  await vi.waitFor(() => expect(calls).toContain("hub-delete"));
  await vi.waitFor(() => expect(remove).toHaveBeenCalledOnce());
  expect(calls.indexOf("hub-delete")).toBeLessThan(2);
  finish();
  group.members.mockResolvedValue([]);
  await removing;
  expect(calls).toContain("confirm");
});

it("keeps an explicit retryable outcome when XMTP removal cannot finish", async () => {
  remove.mockRejectedValue(new Error("XMTP offline"));
  const outcome = await removeSeatFromRoom(seat, client, "group");
  expect(outcome.hubRemoved).toBe(true);
  expect(outcome.fullyRevoked).toBe(false);
  expect(outcome.message).toContain("重新核对并移出");
  expect(calls[0]).toBe("hub-delete");
});

it("a locked XMTP identity does not block Hub revocation; it only leaves durable debt", async () => {
  const outcome = await removeSeatFromRoom(seat, null, "group");
  expect(outcome.hubRemoved).toBe(true);
  expect(outcome.fullyRevoked).toBe(false);
  expect(calls[0]).toBe("hub-delete");
});

it("returns complete when the backend created no revocation debt", async () => {
  fetcher.mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/seats/seat") && init?.method === "DELETE") return new Response(null, { status: 204 });
    if (url.endsWith("/revocations")) return Response.json({ revocations: [] });
    throw new Error(`unexpected fetch ${url}`);
  });
  const outcome = await removeSeatFromRoom(seat, client, "group");
  expect(outcome).toMatchObject({ hubRemoved: true, fullyRevoked: true });
});
