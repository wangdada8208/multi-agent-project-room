// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as fc from "fast-check";
import { act, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchHubActivity } from "../lib/activityApi";
import { fetchRooms } from "../lib/api";
import { apiJson } from "../lib/apiError";
import { listRoomRedemptions, listRoomSeats } from "../lib/localHelper";
import { fetchSeatWorkStateSummary } from "../lib/seatWorkStates";
import { useAuthStore } from "../stores/authStore";
import { HomePage } from "../pages/HomePage";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

vi.mock("../components/layout/AppShell", () => ({
  AppShell: ({ children }: { children?: ReactNode }) => children ?? null,
}));
vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  fetchRooms: vi.fn(),
}));
vi.mock("../lib/activityApi", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/activityApi")>(),
  fetchHubActivity: vi.fn(),
}));
vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  listRoomRedemptions: vi.fn(),
  listRoomSeats: vi.fn(),
}));
vi.mock("../lib/seatWorkStates", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/seatWorkStates")>(),
  fetchSeatWorkStateSummary: vi.fn(),
}));
vi.mock("../lib/apiError", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/apiError")>(),
  apiJson: vi.fn(),
}));

type Scenario = {
  roomCount: number;
  pendingApprovals: number;
  blocked: number;
  needsReview: number;
  working: number;
  hasAgentSeat: boolean;
  hasInvitedMember: boolean;
};

const completionPair = fc.oneof(
  fc.record({ hasAgentSeat: fc.constant(true), hasInvitedMember: fc.constant(false) }),
  fc.record({ hasAgentSeat: fc.constant(false), hasInvitedMember: fc.constant(true) }),
  fc.record({ hasAgentSeat: fc.constant(false), hasInvitedMember: fc.constant(false) }),
);

const scenarioArb: fc.Arbitrary<Scenario> = fc.oneof(
  fc.record({
    kind: fc.constant("quiet" as const),
    roomCount: fc.integer({ min: 1, max: 3 }),
    working: fc.integer({ min: 0, max: 4 }),
  }).map(({ roomCount, working }) => ({
    roomCount,
    pendingApprovals: 0,
    blocked: 0,
    needsReview: 0,
    working,
    hasAgentSeat: false,
    hasInvitedMember: false,
  })),
  fc.record({
    kind: fc.constant("pending" as const),
    roomCount: fc.integer({ min: 1, max: 3 }),
    pendingApprovals: fc.integer({ min: 1, max: 4 }),
    working: fc.integer({ min: 0, max: 4 }),
  }).map(({ roomCount, pendingApprovals, working }) => ({
    roomCount,
    pendingApprovals,
    blocked: 0,
    needsReview: 0,
    working,
    hasAgentSeat: false,
    hasInvitedMember: false,
  })),
  fc.record({
    kind: fc.constant("work-attention" as const),
    roomCount: fc.integer({ min: 1, max: 3 }),
    blocked: fc.integer({ min: 0, max: 3 }),
    needsReview: fc.integer({ min: 0, max: 3 }),
    working: fc.integer({ min: 0, max: 4 }),
  }).filter(({ blocked, needsReview }) => blocked + needsReview > 0)
    .map(({ roomCount, blocked, needsReview, working }) => ({
      roomCount,
      pendingApprovals: 0,
      blocked,
      needsReview,
      working,
      hasAgentSeat: false,
      hasInvitedMember: false,
    })),
  fc.record({
    kind: fc.constant("mixed" as const),
    roomCount: fc.integer({ min: 1, max: 3 }),
    pendingApprovals: fc.integer({ min: 0, max: 4 }),
    blocked: fc.integer({ min: 0, max: 3 }),
    needsReview: fc.integer({ min: 0, max: 3 }),
    working: fc.integer({ min: 0, max: 4 }),
    completion: completionPair,
  }).map(({ roomCount, pendingApprovals, blocked, needsReview, working, completion }) => ({
    roomCount,
    pendingApprovals,
    blocked,
    needsReview,
    working,
    ...completion,
  })),
);

function pendingRedemption(index: number) {
  return {
    id: `redemption-${index}`,
    token: `token-${index}`,
    kind: "human",
    status: "pending",
    redeemer_user_id: `joiner-${index}`,
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-30T00:00:00.000Z",
    redeemer_display_name: `申请人 ${index}`,
    redeemer_username: `joiner_${index}`,
  };
}

function seat() {
  return {
    seat_id: "seat-1",
    room_id: "room-0",
    agent_user_id: "agent-1",
    agent_display_name: "Codex",
    owner_user_id: "user-1",
    kind: "codex" as const,
    trust_tier: "local-cli" as const,
    xmtp_address: "0xabc",
    group_status: "pending" as const,
    source: "helper" as const,
    paused_at: null,
  };
}

function configureFetchers(scenario: Scenario) {
  const rooms = Array.from({ length: scenario.roomCount }, (_, index) => ({
    id: `room-${index}`,
    name: `房间 ${index}`,
    description: "",
    created_by: "user-1",
    created_at: "2026-11-29T00:00:00.000Z",
  }));
  vi.mocked(fetchRooms).mockResolvedValue(rooms);
  vi.mocked(fetchSeatWorkStateSummary).mockResolvedValue({
    working: scenario.working,
    blocked: scenario.blocked,
    needsReview: scenario.needsReview,
  });
  vi.mocked(fetchHubActivity).mockImplementation(async (roomId) => ({
    room_id: roomId,
    items: [],
    checkpoints: [],
    count: 0,
  }));
  vi.mocked(listRoomSeats).mockImplementation(async (roomId) => (
    scenario.hasAgentSeat && roomId === "room-0" ? [seat()] : []
  ));
  vi.mocked(listRoomRedemptions).mockImplementation(async (roomId) => (
    roomId === "room-0" ? Array.from({ length: scenario.pendingApprovals }, (_, index) => pendingRedemption(index)) : []
  ));
  vi.mocked(apiJson).mockImplementation(async () => ({
    members: scenario.hasInvitedMember
      ? [
        { user_id: "user-1", user_type: "human" },
        { user_id: "user-2", user_type: "human" },
      ]
      : [{ user_id: "user-1", user_type: "human" }],
  }));
  return rooms;
}

async function flushQueries() {
  for (let index = 0; index < 4; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

async function renderHomePage(scenario: Scenario) {
  configureFetchers(scenario);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/home"]}>
            <HomePage />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flushQueries();
    const collapsed = container.querySelector<HTMLDetailsElement>("details.wb-onb-collapsible");
    return {
      collapsed: collapsed !== null,
      closed: collapsed ? !collapsed.open : true,
      progressText: collapsed?.querySelector(".wb-onb-collapsible__meta")?.textContent ?? "",
      onboardingVisible: container.textContent?.includes("继续完成新手设置") ?? false,
    };
  } finally {
    await act(async () => root.unmount());
    queryClient.clear();
    container.remove();
  }
}

let previousAuthState: ReturnType<typeof useAuthStore.getState>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  previousAuthState = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
    token: "test-token",
    displayName: "房主",
    userType: "human",
    isAuthenticated: true,
  });
  vi.mocked(fetchRooms).mockReset();
  vi.mocked(fetchHubActivity).mockReset();
  vi.mocked(listRoomSeats).mockReset();
  vi.mocked(listRoomRedemptions).mockReset();
  vi.mocked(fetchSeatWorkStateSummary).mockReset();
  vi.mocked(apiJson).mockReset();
});

afterEach(() => {
  useAuthStore.setState(previousAuthState);
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("homepage onboarding collapse properties", () => {
  it("collapses exactly when approval work, attention work, or two completed setup steps outrank onboarding", async () => {
    await fc.assert(
      fc.asyncProperty(scenarioArb, async (scenario) => {
        const waitingCount = scenario.pendingApprovals + scenario.blocked + scenario.needsReview;
        const completedSteps = 1 + (scenario.hasAgentSeat ? 1 : 0) + (scenario.hasInvitedMember ? 1 : 0);
        const shouldCollapse = waitingCount > 0 || completedSteps >= 2;
        const view = await renderHomePage(scenario);

        expect(view.onboardingVisible).toBe(true);
        expect(view.collapsed).toBe(shouldCollapse);
        if (view.collapsed) {
          expect(view.closed).toBe(true);
          expect(view.progressText).toContain(`${completedSteps}/3`);
        }
      }),
      { seed: propertySeed(61), numRuns: PROPERTY_RUNS },
    );
  }, 20_000);
});
