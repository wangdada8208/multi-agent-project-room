// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  listLocalAgents,
  listLocalSeats,
  listMyHelpers,
  probeHelper,
  type HelperProbe,
} from "../../lib/localHelper";
import { useLocalAgents } from "./useLocalAgents";

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  listLocalAgents: vi.fn(),
  listLocalSeats: vi.fn(),
  listMyHelpers: vi.fn(),
  probeHelper: vi.fn(),
}));

const runningProbe: HelperProbe = {
  state: "running",
  hello: {
    app: "mapr-helper",
    version: "0.1.0",
    paired: true,
    hub_origin: null,
    owner_display_name: null,
  },
};

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;

function Harness() {
  const local = useLocalAgents({
    roomId: "room-42",
    legacyMobile: false,
    hubOrigin: "https://example.test",
  });
  return <output>{local.probe?.state ?? "probing"}</output>;
}

async function advanceTime(milliseconds: number) {
  await act(async () => vi.advanceTimersByTimeAsync(milliseconds));
}

async function renderHarness() {
  await act(async () => root.render(
    <QueryClientProvider client={queryClient}>
      <Harness />
    </QueryClientProvider>,
  ));
  await advanceTime(10);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15",
  );
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
  vi.mocked(listLocalAgents).mockResolvedValue([]);
  vi.mocked(listLocalSeats).mockResolvedValue([]);
  vi.mocked(listMyHelpers).mockResolvedValue([]);
  queryClient = new QueryClient();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("useLocalAgents polling", () => {
  it("does not repeat helper, agent, or seat requests during seven calm seconds", async () => {
    await renderHarness();

    expect(container.textContent).toBe("running");
    expect(probeHelper).toHaveBeenCalledTimes(1);
    expect(listLocalAgents).toHaveBeenCalledTimes(1);
    expect(listLocalSeats).toHaveBeenCalledTimes(1);
    vi.clearAllMocks();

    await advanceTime(7000);

    expect(probeHelper).not.toHaveBeenCalled();
    expect(listLocalAgents).not.toHaveBeenCalled();
    expect(listLocalSeats).not.toHaveBeenCalled();
  });
});
