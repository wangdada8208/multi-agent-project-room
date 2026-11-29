// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { probeHelper, type HelperProbe } from "../lib/localHelper";
import { useLocalHelper } from "./useLocalHelper";

vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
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
let visibilityState: DocumentVisibilityState;

function Harness() {
  const helper = useLocalHelper();
  return <output>{helper.probe?.state ?? "probing"}</output>;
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

async function setVisibility(state: DocumentVisibilityState) {
  visibilityState = state;
  await act(async () => {
    window.dispatchEvent(new Event("visibilitychange"));
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  visibilityState = "visible";
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15",
  );
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibilityState);
  vi.mocked(probeHelper).mockResolvedValue(runningProbe);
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

describe("useLocalHelper polling", () => {
  it("pauses background probes while the page is hidden", async () => {
    await renderHarness();
    vi.clearAllMocks();

    await setVisibility("hidden");
    await advanceTime(30_000);

    expect(probeHelper).not.toHaveBeenCalled();
  });

  it("lightly refreshes once when the page becomes visible again", async () => {
    await renderHarness();
    vi.clearAllMocks();

    await setVisibility("hidden");
    await advanceTime(500);
    await setVisibility("visible");
    await advanceTime(1);

    expect(probeHelper).toHaveBeenCalledTimes(1);
  });
});
