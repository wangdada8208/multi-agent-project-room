// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSeatWorkStates } from "./useSeatWorkStates";

const fetcher = vi.fn<typeof fetch>();
let host: HTMLDivElement;
let root: Root;
let client: QueryClient;

function Probe() {
  const workStates = useSeatWorkStates("room-1", true);
  return <>
    <output data-testid="state">{workStates.bySeatId.get("seat-1")?.workState ?? "missing"}</output>
    <button type="button" onClick={() => void workStates.markSeatIdle("seat-1")}>已验收</button>
  </>;
}

async function flush(times = 5) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  fetcher.mockReset();
  vi.stubGlobal("fetch", fetcher);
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

it("updates the badge to idle immediately and sends only the state enum", async () => {
  let finishPost: () => void = () => {};
  fetcher.mockImplementation(async (_input, init) => {
    if (init?.method === "POST") {
      return new Promise<Response>((resolve) => {
        finishPost = () => resolve(new Response(null, { status: 204 }));
      });
    }
    return Response.json([{ seat_id: "seat-1", work_state: "needs_review", updated_at: null }]);
  });
  act(() => root.render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>));
  await flush();
  expect(host.querySelector("output")?.textContent).toBe("needs_review");

  const button = host.querySelector("button");
  await act(async () => button?.click());
  expect(host.querySelector("output")?.textContent).toBe("idle");
  const postBody = fetcher.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body;
  expect(JSON.parse(String(postBody))).toEqual({ work_state: "idle" });

  finishPost();
  await flush();
  expect(host.querySelector("output")?.textContent).toBe("idle");
});
