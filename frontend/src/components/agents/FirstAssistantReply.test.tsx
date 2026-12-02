// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { sendXmtpMessage } from "../../lib/xmtpSend";
import { FirstAssistantReply } from "./FirstAssistantReply";

const history = vi.hoisted(() => ({
  rawXmtpMessages: [] as Array<{ senderInboxId: string; content: string; createdAt: string }>,
  inboxAddresses: { unrelated: "0xother", intended: "0x123" },
}));

vi.mock("../../hooks/room/useXmtpSession", () => ({
  useXmtpSession: () => ({ session: { kind: "ready" }, xmtpClient: {}, draftKeyMaterial: {} }),
}));
vi.mock("../../hooks/room/useXmtpMessages", () => ({
  useXmtpMessages: () => history,
}));
vi.mock("../../lib/xmtpSend", () => ({ sendXmtpMessage: vi.fn() }));

it.each(["Codex", "Gemini CLI"])("verifies %s only from the matching sender and challenge", async (name) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  history.rawXmtpMessages = [];
  vi.mocked(sendXmtpMessage).mockReset().mockResolvedValue();
  const container = document.createElement("div");
  const root = createRoot(container);
  const room = { id: "room", name: "Room", description: "", created_at: "", xmtp_group_id: "group" };
  const seat = {
    seat_id: "seat", room_id: "room", owner_user_id: "owner", agent_user_id: "agent",
    xmtp_address: "0x123", agent_display_name: name, kind: "codex", group_status: "added",
  } as const;
  const render = () => act(() => root.render(<MemoryRouter>
    <FirstAssistantReply room={room} seat={seat} step={({ status, children, done }) =>
      <section data-done={done}><p>{status}</p>{children}</section>} />
  </MemoryRouter>));
  try {
    await render();
    await act(() => container.querySelector("button")?.click());
    await act(async () => container.querySelector("button")?.click());
    const sent = vi.mocked(sendXmtpMessage).mock.calls[0]?.[0];
    expect(sent.groupId).toBe("group");
    expect(sent.content).toContain(`@${name}`);
    const code = sent.content.match(/PARLOR-[a-f0-9-]{36}$/u)?.[0];
    if (!code) throw new Error("the test request omitted its challenge");
    const createdAt = new Date().toISOString();
    history.rawXmtpMessages = [
      { senderInboxId: "unrelated", content: code, createdAt },
      { senderInboxId: "intended", content: "old or unrelated message", createdAt },
    ];
    await render();
    expect(container.querySelector("section")?.dataset.done).toBe("false");
    history.rawXmtpMessages.push({ senderInboxId: "intended", content: code, createdAt });
    await render();
    expect(container.querySelector("section")?.dataset.done).toBe("true");
    expect(container.textContent).toContain(`已收到 ${name}`);
  } finally {
    await act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
