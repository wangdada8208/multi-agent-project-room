// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { RoutinesPanel } from "./RoutinesPanel";

const assistants = [{ id: "seat-1", name: "云端助手小云", source: "cloud" as const }];

it("keeps routines hidden when disabled and exposes the enabled presets as native radios for the owner", () => {
  expect(renderToStaticMarkup(<RoutinesPanel enabled={false} />)).toBe("");
  const doc = new DOMParser().parseFromString(
    renderToStaticMarkup(<RoutinesPanel enabled isOwner assistants={assistants} />),
    "text/html",
  );
  const presets = doc.querySelector('[role="radiogroup"][aria-label="预置模板"]');
  expect(presets?.querySelectorAll('input[type="radio"]')).toHaveLength(4);
  expect(presets?.querySelector<HTMLInputElement>("input:checked")?.value).toBe("morning-brief");
  expect(doc.querySelector("#routines-title")?.textContent).toBe("定时帮忙");
  expect(doc.body.textContent).toContain("保存这个定时帮忙");
  expect(doc.body.textContent).toContain("云端助手（关机也能帮忙）");
});

it("shows only the plain owner hint to non-owners", () => {
  const doc = new DOMParser().parseFromString(renderToStaticMarkup(<RoutinesPanel enabled />), "text/html");
  expect(doc.body.textContent).toContain("只有房主可以新建、暂停或试跑定时帮忙");
  expect(doc.querySelector('[role="radiogroup"][aria-label="预置模板"]')).toBeNull();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("loads real state, then posts an immediate test run and reports the plain result", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const stateItem = {
    id: "routine-morning-brief", name: "每日晨间摘要", seat_ref: "seat-1", preset_id: "morning_digest",
    cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true,
    max_runs_per_day: 1, output_kind: "conclusion",
    last_run_at: null, last_status: null, next_run_at: "2026-12-12T01:00:00Z", runs_today: 0,
  };
  const calls: string[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push(`${init?.method ?? "GET"} ${url}`);
    if (url.includes("/run-now")) {
      return new Response(JSON.stringify({ routine_id: stateItem.id, status: "dispatched", task_id: "task-1" }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify({ room_id: "room-1", routines: [stateItem] }), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => {
      root.render(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />);
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    expect(host.textContent).toContain("每日晨间摘要");
    expect(host.textContent).toContain("运行中");
    expect(host.textContent).toContain("今天运行了 0 次");
    expect(calls.some((call) => call.includes("/api/v1/rooms/room-1/routines/state"))).toBe(true);
    const runButton = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("立即试跑一次"));
    if (!runButton) throw new Error("Missing run-now button");
    await act(async () => {
      runButton.click();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    expect(calls.some((call) => call.startsWith("POST") && call.includes("/routines/routine-morning-brief/run-now"))).toBe(true);
    expect(host.textContent).toContain("已交给助手，正在干活");
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});

it.each([
  [false, 0, "房主还没有安排定时帮忙。", false],
  [false, 1, "房主还没有安排定时帮忙。", false],
  [true, 0, "选一个模板", false],
  [true, 1, "选一个模板", true],
] as const)("shows empty guidance and the right save state (owner %s, assistants %s)", (isOwner, count, guidance, canSave) => {
  const markup = renderToStaticMarkup(<RoutinesPanel enabled roomId="room-1" isOwner={isOwner} assistants={assistants.slice(0, count)} />);
  const doc = new DOMParser().parseFromString(markup, "text/html");
  expect(doc.querySelector(".wb-routines__empty")?.textContent).toContain(guidance);
  const save = doc.querySelector<HTMLButtonElement>(".wb-routines__actions button");
  expect(Boolean(save && !save.disabled)).toBe(canSave);
});
