// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as fc from "fast-check";
import { act, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HomeAttention } from "../components/home/HomeAttention";
import { RoomCard } from "../components/rooms/RoomCard";
import { homeRoomStatusFrom } from "../components/home/plainStatus";
import type { AttentionItemVm } from "../lib/domain/attentionQueue";
import { ApprovalsPage } from "../pages/ApprovalsPage";
import { useApprovalCenter, useApprovalDecisionQueue } from "../hooks/useApprovalCenter";
import type { Room } from "../types/chat";
import { printableUnicodeText, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

vi.mock("../components/layout/AppShell", () => ({
  AppShell: ({ children }: { children?: ReactNode }) => children ?? null,
}));
vi.mock("../hooks/useApprovalCenter", async (importOriginal) => ({
  ...await importOriginal<typeof import("../hooks/useApprovalCenter")>(),
  useApprovalCenter: vi.fn(),
  useApprovalDecisionQueue: vi.fn(),
}));

const jargon = /XMTP|EIP-191|redemption|scope|webhook|token|\b0x[0-9a-f]{6,}\b/iu;
const nameText = printableUnicodeText(1, 36);

function stripInputs(text: string, inputs: readonly string[]): string {
  let out = text;
  for (const input of inputs) {
    if (input.trim()) out = out.split(input).join("");
  }
  return out;
}

function expectChromePlain(text: string) {
  expect(text).not.toMatch(jargon);
  expect(text).not.toMatch(/正在干活|待验收(?![记条果])/u);
}

function attentionItem(kind: AttentionItemVm["kind"], roomName: string, actorName: string): AttentionItemVm {
  const base = {
    id: `${kind}-1`,
    roomId: "room-1",
    roomName,
    title: kind === "approval"
      ? `${actorName}想进入「${roomName}」`
      : kind === "blocked"
        ? `「${roomName}」里的${actorName}卡住了`
        : `「${roomName}」里有 1 项等你验收`,
    detail: "通过邀请链接 · 等你决定",
    createdAt: null,
    priority: 0,
    href: "/rooms/room-1?panel=members",
  };
  if (kind === "approval") return { ...base, kind, primaryLabel: "去拍板", redemptionId: "r1" };
  if (kind === "blocked") return { ...base, kind, primaryLabel: "看看" };
  return { ...base, kind, primaryLabel: "去验收" };
}

async function render(node: ReactNode) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(node));
    await act(async () => Promise.resolve());
    return host.cloneNode(true) as HTMLElement;
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.mocked(useApprovalDecisionQueue).mockReturnValue({
    entries: {},
    errors: {},
    schedule: vi.fn(),
    scheduleMany: vi.fn(),
    undo: vi.fn(),
    flush: vi.fn(),
    undoWindowMs: 5000,
  } as never);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("home and approvals triage plain-language properties", () => {
  it("arbitrary home room and assistant names render the four plain states without implementation jargon in default chrome", async () => {
    await fc.assert(
      fc.asyncProperty(nameText, nameText, async (roomName, actorName) => {
        const items = [
          attentionItem("approval", roomName, actorName),
          attentionItem("blocked", roomName, actorName),
          attentionItem("needsReview", roomName, actorName),
        ];
        const host = await render(
          <MemoryRouter>
            <HomeAttention
              items={items}
              snoozedItems={[]}
              highlightedItemId={null}
              onHighlight={() => {}}
              onDecide={() => {}}
              onSnooze={() => {}}
              onRestoreSnoozed={() => {}}
              onRestoreAllSnoozed={() => {}}
              onUndo={() => {}}
            />
          </MemoryRouter>,
        );
        const text = stripInputs(host.textContent ?? "", [roomName, actorName]);
        expectChromePlain(text);
        expect(text).toContain("等你拍板");
        expect(text).toContain("等你验收");
        expect(text).not.toContain("卡住了");
      }),
      { seed: propertySeed(71), numRuns: 30 },
    );
  }, 20000);

  it("arbitrary room-card inputs expose only the unified four-state label set in status chrome", async () => {
    await fc.assert(
      fc.asyncProperty(nameText, nameText, fc.constantFrom("decide", "blocked", "review", "working", "idle") as fc.Arbitrary<"decide" | "blocked" | "review" | "working" | "idle">, async (roomName, actorName, sourceKind) => {
        const room: Room = {
          id: "room-1",
          name: roomName,
          description: "",
          created_by: "user-1",
          created_at: "2026-11-30T00:00:00.000Z",
          transport: "xmtp",
          xmtp_group_id: "group-1",
          settings_version: 0,
        };
        const attention = homeRoomStatusFrom({ roomId: room.id, kind: sourceKind, label: null, count: 1 });
        const host = await render(
          <MemoryRouter>
            <RoomCard
              room={room}
              currentUserId="user-1"
              currentUserName="我"
              pendingCount={0}
              attention={attention}
              seats={[]}
              activity={null}
              confirmingDelete={false}
              deleting={false}
              onEnter={() => {}}
              onRequestDelete={() => {}}
              onCancelDelete={() => {}}
              onConfirmDelete={() => {}}
            />
          </MemoryRouter>,
        );
        const pill = host.querySelector(".wb-room-status-pill");
        expect(["等你拍板", "等你验收", "干活中", "空闲"]).toContain(pill?.textContent?.replace(/ \d+$/u, ""));
        const text = stripInputs(host.textContent ?? "", [roomName, actorName]);
        expect(text).not.toMatch(jargon);
      }),
      { seed: propertySeed(72), numRuns: 30 },
    );
  }, 20000);

  it("arbitrary approval applicant and room names do not make the default decision card echo jargon or hidden technical fields", async () => {
    await fc.assert(
      fc.asyncProperty(nameText, nameText, fc.boolean(), async (roomName, applicantName, agent) => {
        const item = {
          id: "approval-1",
          roomId: "room-1",
          kind: agent ? "agent" as const : "human" as const,
          displayName: applicantName,
          username: applicantName,
          actionLabel: agent ? "申请接入助手" as const : "想加入房间" as const,
          createdAt: "2026-11-30T00:00:00.000Z",
          redemption: {
            id: "approval-1",
            token: "0xabcdef123456",
            kind: agent ? "agent" : "human",
            status: "pending",
            redeemer_user_id: "user-2",
            redeemer_address: "0xabcdef123456",
            agent_user_id: null,
            seat_id: null,
            approved_scopes: ["secret-scope"],
            decided_by: null,
            decided_at: null,
            deny_reason: null,
            expires_at: null,
            created_at: "2026-11-30T00:00:00.000Z",
          },
        };
        vi.mocked(useApprovalCenter).mockReturnValue({
          rooms: [{ id: "room-1", name: roomName, description: "", created_by: "user-1", created_at: "", transport: "xmtp", xmtp_group_id: "group", settings_version: 0 }],
          groups: [{ room: { id: "room-1", name: roomName, description: "", created_by: "user-1", created_at: "", transport: "xmtp", xmtp_group_id: "group", settings_version: 0 }, items: [item] }],
          totalCount: 1,
          isPending: false,
          isError: false,
          reload: vi.fn(),
        } as never);
        const client = new QueryClient();
        const host = await render(
          <QueryClientProvider client={client}>
            <MemoryRouter initialEntries={["/approvals"]}>
              <ApprovalsPage />
            </MemoryRouter>
          </QueryClientProvider>,
        );
        const text = stripInputs(host.textContent ?? "", [roomName, applicantName]);
        expect(text).not.toMatch(jargon);
        expect(text).toContain("等你拍板");
        expect(text).not.toContain("secret-scope");
        client.clear();
      }),
      { seed: propertySeed(73), numRuns: PROPERTY_RUNS },
    );
  }, 30000);
});
