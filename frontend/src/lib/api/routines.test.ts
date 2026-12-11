import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  buildRoutineDefinition,
  formatRoutineTime,
  fetchRoutineState,
  routinesSettings,
  routineRunStatusLabel,
  runRoutineNow,
  toRoutineDefinition,
  type RoutineStateItem,
} from "./routines";

describe("buildRoutineDefinition", () => {
  it("maps the morning preset to the backend preset id and daily cadence", () => {
    const definition = buildRoutineDefinition({ uiPresetId: "morning-brief", seatRef: "seat-1" });
    expect(definition.preset_id).toBe("morning_digest");
    expect(definition.prompt_template).toBeUndefined();
    expect(definition.cadence).toEqual({ kind: "daily", hour: 9 });
    expect(definition.mode).toBe("execute");
    expect(definition.enabled).toBe(true);
  });

  it("maps friday review to weekly Friday 17:00 and keyword watch to a short monitor template", () => {
    expect(buildRoutineDefinition({ uiPresetId: "friday-review", seatRef: "s" }).cadence)
      .toEqual({ kind: "weekly", weekday: 5, hour: 17 });
    const keyword = buildRoutineDefinition({ uiPresetId: "keyword-watch", seatRef: "s" });
    expect(keyword.preset_id).toBeUndefined();
    expect(keyword.prompt_template?.length).toBeLessThanOrEqual(240);
    expect(keyword.mode).toBe("monitor");
    expect(keyword.cadence).toEqual({ kind: "interval_hours", interval_hours: 2 });
  });

  it("rejects a missing seat and clamps daily runs into 1..24", () => {
    expect(() => buildRoutineDefinition({ uiPresetId: "morning-brief", seatRef: "  " }))
      .toThrow("先选一位帮手");
    expect(buildRoutineDefinition({ uiPresetId: "morning-brief", seatRef: "s", maxRunsPerDay: 99 }).max_runs_per_day).toBe(24);
    expect(buildRoutineDefinition({ uiPresetId: "morning-brief", seatRef: "s", maxRunsPerDay: 0 }).max_runs_per_day).toBe(1);
  });

  it("applies an hour override only to clock-based cadences", () => {
    expect(buildRoutineDefinition({ uiPresetId: "morning-brief", seatRef: "s", hourOverride: 7 }).cadence)
      .toEqual({ kind: "daily", hour: 7 });
    expect(buildRoutineDefinition({ uiPresetId: "keyword-watch", seatRef: "s", hourOverride: 7 }).cadence)
      .toEqual({ kind: "interval_hours", interval_hours: 2 });
  });
});

describe("settings merge and projection", () => {
  it("preserves unrelated settings keys and strips derived state fields when writing back", () => {
    const item = {
      id: "r1", name: "每日晨间摘要", seat_ref: "seat-1", preset_id: "morning_digest",
      cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true,
      max_runs_per_day: 1, output_kind: "conclusion",
      last_run_at: "2026-12-11T01:00:00Z", last_status: "dispatched",
      next_run_at: "2026-12-12T01:00:00Z", runs_today: 2,
    } as unknown as RoutineStateItem;
    const projected = toRoutineDefinition(item);
    expect(Object.keys(projected).sort()).not.toContain("last_run_at");
    const next = routinesSettings({ house_rules: { scopes: {}, notes: [] }, template_key: "t" }, [item]);
    expect(next.template_key).toBe("t");
    expect(next.house_rules).toEqual({ scopes: {}, notes: [] });
    expect(Array.isArray(next.routines)).toBe(true);
  });
});

describe("plain-language labels", () => {
  it("translates run statuses and times without engineering terms", () => {
    expect(routineRunStatusLabel("dispatched")).toContain("助手");
    expect(routineRunStatusLabel("quiet")).toContain("不用你看");
    expect(routineRunStatusLabel(null)).toBe("还没有运行结果");
    // 本地时间构造，避免 CI(UTC) 与本地(+08) 时区不一致时“今天 HH:MM”漂移。
    const now = new Date(2026, 11, 11, 10, 0, 0).getTime();
    const localIso = (h: number, mi: number, s = 0) => new Date(2026, 11, 11, h, mi, s).toISOString();
    expect(formatRoutineTime(localIso(9, 59, 30), now)).toBe("刚刚");
    expect(formatRoutineTime(localIso(9, 30), now)).toBe("30 分钟前");
    expect(formatRoutineTime(localIso(8, 0), now)).toBe("今天 08:00");
    expect(formatRoutineTime(null, now)).toBe("还没有");
  });
});

describe("HTTP client", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("reads routine state from the 128B endpoint", async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({
      room_id: "room-1",
      routines: [{ id: "r1", name: "每日晨间摘要", seat_ref: "s", cadence: { kind: "daily", hour: 9 }, mode: "execute", enabled: true, max_runs_per_day: 1, output_kind: "conclusion", last_run_at: null, last_status: null, next_run_at: null, runs_today: 0 }],
    }), { status: 200, headers: { "Content-Type": "application/json" } }));
    const items = await fetchRoutineState("room 1");
    expect(items).toHaveLength(1);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain("/api/v1/rooms/room%201/routines/state");
  });

  it("posts run-now and surfaces a plain 403 message", async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: "forbidden" }), { status: 403 }));
    await expect(runRoutineNow("room-1", "r1")).rejects.toThrow("只有房主可以立即试跑");
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain("/routines/r1/run-now");
  });
});
