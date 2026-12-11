// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deviceLastUsedLabel, pairedDeviceTitle, PairedDevices } from "./PairedDevices";
import type { HelperDevice } from "../../lib/localHelper";

const NOW = Date.parse("2026-12-11T10:00:00+08:00");

describe("deviceLastUsedLabel", () => {
  it("speaks in plain relative time", () => {
    expect(deviceLastUsedLabel("2026-12-11T09:59:40+08:00", NOW)).toBe("刚刚用过");
    expect(deviceLastUsedLabel("2026-12-11T09:30:00+08:00", NOW)).toBe("30 分钟前用过");
    expect(deviceLastUsedLabel("2026-12-11T07:00:00+08:00", NOW)).toBe("3 小时前用过");
    expect(deviceLastUsedLabel("2026-12-09T07:00:00+08:00", NOW)).toBe("12 月 9 日用过");
    expect(deviceLastUsedLabel(null, NOW)).toBe("从未用过");
    expect(pairedDeviceTitle({ device_name: "我的电脑", last_seen_at: "2026-12-11T09:59:40+08:00" }, NOW))
      .toBe("我的电脑 · 刚刚用过");
  });
});

function device(overrides: Partial<HelperDevice> = {}): HelperDevice {
  return {
    id: "dev-1",
    device_name: "我的电脑",
    platform: "Windows",
    created_at: "2026-12-01T00:00:00+08:00",
    last_seen_at: new Date(Date.now() - 20_000).toISOString(),
    revoked: false,
    ...overrides,
  };
}

let host: HTMLDivElement;
let deleteCalls = 0;

async function flushMicrotasks() {
  // fake timers 下 QueryClient 的轮询 tick 不会跑完，先走真实时间让列表落下，
  // 再切回 fake timers 控制 5 秒撤销窗口（不碰全局 vi.useFakeTimers 的隐藏时序）。
  vi.useRealTimers();
  await act(async () => {
    await Promise.resolve();
    await vi.waitFor(() => expect(host.textContent).toContain("我的电脑"), { timeout: 2_000, interval: 10 });
  });
  vi.useFakeTimers();
}

function renderDevices() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const root = createRoot(host);
  act(() => {
    root.render(
      <QueryClientProvider client={client}>
        <PairedDevices />
      </QueryClientProvider>,
    );
  });
  return root;
}

function buttonByText(text: string): HTMLButtonElement | undefined {
  return [...host.querySelectorAll("button")].find((button) => button.textContent?.includes(text));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  deleteCalls = 0;
  host = document.createElement("div");
  document.body.append(host);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if ((init?.method ?? "GET") === "DELETE") {
      deleteCalls += 1;
      return new Response(null, { status: 200 });
    }
    void url;
    return new Response(JSON.stringify([device()]), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  host.remove();
});

it("shows the plain device line and only revokes after the 5 second window", async () => {
  const root = renderDevices();
  await flushMicrotasks();
  expect(host.textContent).toContain("我的电脑 · 刚刚用过");
  expect(host.textContent).toContain("不是你配对的这台电脑");
  act(() => { buttonByText("不是你？立即停用")?.click(); });
  expect(host.textContent).toContain("马上停");
  expect(host.textContent).toContain("还没真停");
  expect(deleteCalls).toBe(0);
  await act(async () => { vi.advanceTimersByTime(5_000); });
  await flushMicrotasks();
  expect(deleteCalls).toBe(1);
  act(() => root.unmount());
});

it("undo within 5 seconds cancels the stop without any server call", async () => {
  const root = renderDevices();
  await flushMicrotasks();
  act(() => { buttonByText("不是你？立即停用")?.click(); });
  expect(host.textContent).toContain("还没真停");
  act(() => { buttonByText("撤销停用")?.click(); });
  expect(host.textContent).not.toContain("还没真停");
  await act(async () => { vi.advanceTimersByTime(10_000); });
  await flushMicrotasks();
  expect(deleteCalls).toBe(0);
  expect(buttonByText("不是你？立即停用")).toBeDefined();
  act(() => root.unmount());
});
