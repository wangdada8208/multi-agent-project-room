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

it("shows the quota pill and Apple Shortcuts cadence pills on preset cards", () => {
  const doc = new DOMParser().parseFromString(
    renderToStaticMarkup(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />),
    "text/html",
  );
  expect(doc.querySelector(".wb-routines__quota")?.textContent).toBe("已设 0/4 条 · 还能加 4 条");
  const cadences = [...doc.querySelectorAll(".wb-routines__cadence")].map((el) => el.textContent);
  expect(cadences).toEqual([
    "每天早上 9 点",
    "工作日早上 10 点",
    "每周五下午 5 点",
    "每 2 小时看看有没有新动静",
  ]);
});

it("renders mode cards with plain descriptions for execute and monitor choices", () => {
  const doc = new DOMParser().parseFromString(
    renderToStaticMarkup(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />),
    "text/html",
  );
  const cards = [...doc.querySelectorAll(".wb-routines__mode-card")].map((el) => el.textContent);
  expect(cards[0]).toContain("到点就做");
  expect(cards[0]).toContain("按安排直接汇总结果放到房间里");
  expect(cards[1]).toContain("有变化才提醒");
  expect(cards[1]).toContain("安静巡查，只在出现新动静时叫你");
});

it("sorts active routines ahead of paused routines and updates the quota badge to full at 4/4", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const items = [
    { id: "r-paused", name: "周五复盘", seat_ref: "seat-1", cadence: { kind: "weekly", weekday: 5, hour: 17 }, mode: "execute", enabled: false, max_runs_per_day: 1, output_kind: "conclusion", last_run_at: null, last_status: null, next_run_at: null, runs_today: 0 },
    { id: "r-a", name: "每日晨间摘要", seat_ref: "seat-1", cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true, max_runs_per_day: 1, output_kind: "conclusion", last_run_at: null, last_status: null, next_run_at: null, runs_today: 1 },
    { id: "r-b", name: "停滞清单提醒", seat_ref: "seat-1", cadence: { kind: "weekdays", hour: 10 }, mode: "execute", enabled: true, max_runs_per_day: 1, output_kind: "conclusion", last_run_at: null, last_status: null, next_run_at: null, runs_today: 0 },
    { id: "r-c", name: "关键词触发", seat_ref: "seat-1", cadence: { kind: "interval_hours", interval_hours: 2 }, mode: "monitor", enabled: true, max_runs_per_day: 3, output_kind: "conclusion", last_run_at: null, last_status: null, next_run_at: null, runs_today: 0 },
  ];
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ room_id: "room-1", routines: items }), { status: 200, headers: { "Content-Type": "application/json" } })));
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => {
      root.render(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />);
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    expect(host.querySelector(".wb-routines__quota")?.textContent).toBe("已设满 4/4 条");
    expect(host.querySelector(".wb-routines__quota")?.getAttribute("data-full")).toBe("true");
    const renderedNames = [...host.querySelectorAll(".wb-routines__item-title strong")].map((el) => el.textContent);
    expect(renderedNames.at(-1)).toBe("周五复盘");
    expect(host.querySelectorAll(".wb-routines__item")[3].getAttribute("data-paused")).toBe("true");
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});

it("asks for confirmation before deleting a routine and lets the owner cancel", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const stateItem = {
    id: "routine-morning-brief", name: "每日晨间摘要", seat_ref: "seat-1", preset_id: "morning_digest",
    cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true,
    max_runs_per_day: 1, output_kind: "conclusion",
    last_run_at: null, last_status: null, next_run_at: null, runs_today: 0,
  };
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ room_id: "room-1", routines: [stateItem] }), { status: 200, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => {
      root.render(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />);
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    const deleteBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.trim() === "删除")!;
    await act(async () => deleteBtn.click());
    expect(host.textContent).toContain("确认删除");
    const keepBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.trim() === "留着")!;
    await act(async () => keepBtn.click());
    expect(host.textContent).not.toContain("确认删除");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});

it("shows a readable error when loading routine state fails", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 500 })));
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => {
      root.render(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} />);
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("暂时读不到定时帮忙");
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});

it("pauses an active routine through the merged settings patch endpoint", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const stateItem = {
    id: "routine-morning-brief", name: "每日晨间摘要", seat_ref: "seat-1", preset_id: "morning_digest",
    cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true,
    max_runs_per_day: 1, output_kind: "conclusion",
    last_run_at: null, last_status: null, next_run_at: null, runs_today: 0,
  };
  let patchBody: Record<string, unknown> | null = null;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      patchBody = JSON.parse(String(init.body));
      return new Response(JSON.stringify({ settings_json: patchBody?.settings_json ?? {} }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify({ room_id: "room-1", routines: [stateItem] }), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    await act(async () => {
      root.render(<RoutinesPanel enabled roomId="room-1" isOwner assistants={assistants} settings={{ keep_me: true }} />);
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    const pauseBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.trim() === "暂停")!;
    await act(async () => {
      pauseBtn.click();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
    expect(host.textContent).toContain("已暂停自动运行");
    expect(patchBody).toMatchObject({
      settings: {
        keep_me: true,
        routines: [expect.objectContaining({ id: "routine-morning-brief", enabled: false })],
      },
    });
    expect(JSON.stringify(patchBody)).not.toContain("last_run_at");
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});
