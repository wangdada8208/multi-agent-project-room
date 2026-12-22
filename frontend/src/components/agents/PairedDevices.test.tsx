// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deviceLastUsedLabel, pairedDeviceTitle, PairedDevices } from "./PairedDevices";
import { PermissionReceipt } from "./PermissionReceipt";
import type { HelperDevice } from "../../lib/localHelper";

// 本地时间构造，避免 CI(UTC) 与本地(+08) 时区不一致时日期标签漂移。
const NOW = new Date(2026, 11, 11, 10, 0, 0).getTime();
const localIso = (y: number, mo: number, d: number, h: number, mi: number, s = 0) =>
  new Date(y, mo, d, h, mi, s).toISOString();

describe("deviceLastUsedLabel", () => {
  it("speaks in plain relative time", () => {
    expect(deviceLastUsedLabel(localIso(2026, 11, 11, 9, 59, 40), NOW)).toBe("刚刚用过");
    expect(deviceLastUsedLabel(localIso(2026, 11, 11, 9, 30), NOW)).toBe("30 分钟前用过");
    expect(deviceLastUsedLabel(localIso(2026, 11, 11, 7, 0), NOW)).toBe("3 小时前用过");
    expect(deviceLastUsedLabel(localIso(2026, 11, 9, 7, 0), NOW)).toBe("12 月 9 日用过");
    expect(deviceLastUsedLabel(null, NOW)).toBe("从未用过");
    expect(pairedDeviceTitle({ device_name: "我的电脑", last_seen_at: localIso(2026, 11, 11, 9, 59, 40) }, NOW))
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

it("marks the device row with data-device-state=stopping during the undo window", async () => {
  const root = renderDevices();
  await flushMicrotasks();
  expect(host.querySelector(".wb-seat")?.getAttribute("data-device-state")).toBe("active");
  act(() => { buttonByText("不是你？立即停用")?.click(); });
  expect(host.querySelector(".wb-seat")?.getAttribute("data-device-state")).toBe("stopping");
  act(() => { buttonByText("撤销停用")?.click(); });
  expect(host.querySelector(".wb-seat")?.getAttribute("data-device-state")).toBe("active");
  act(() => root.unmount());
});

it("handles malformed or future last_seen_at values calmly", () => {
  expect(deviceLastUsedLabel("not-a-date", NOW)).toBe("从未用过");
  expect(deviceLastUsedLabel(undefined, NOW)).toBe("从未用过");
  expect(deviceLastUsedLabel(new Date(NOW + 120_000).toISOString(), NOW)).toBe("刚刚用过");
});

it("shows empty state message when no paired devices exist", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([]), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  })));
  const root = renderDevices();
  vi.useRealTimers();
  await act(async () => {
    await vi.waitFor(() => expect(host.textContent).toContain("暂无已配对设备"), { timeout: 2_000, interval: 10 });
  });
  act(() => root.unmount());
});

it("renders revoked devices without a stop button and marks data-device-state=revoked", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([device({ revoked: true })]), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  })));
  const root = renderDevices();
  vi.useRealTimers();
  await act(async () => {
    await vi.waitFor(() => expect(host.textContent).toContain("已停用"), { timeout: 2_000, interval: 10 });
  });
  expect(host.querySelector(".wb-seat")?.getAttribute("data-device-state")).toBe("revoked");
  expect(buttonByText("不是你？立即停用")).toBeUndefined();
  act(() => root.unmount());
});

it("surfaces a plain error alert when loading paired devices fails", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("server error", { status: 500 })));
  const root = renderDevices();
  vi.useRealTimers();
  await act(async () => {
    await vi.waitFor(() => expect(host.querySelector('[role="alert"]')).not.toBeNull(), { timeout: 2_000, interval: 10 });
  });
  act(() => root.unmount());
});

it("disables stopping a second device while the first device undo window is active", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([
    device({ id: "dev-1", device_name: "我的电脑" }),
    device({ id: "dev-2", device_name: "办公室电脑" }),
  ]), { status: 200, headers: { "Content-Type": "application/json" } })));
  const root = renderDevices();
  await flushMicrotasks();
  act(() => { buttonByText("不是你？立即停用")?.click(); });
  const otherStop = host.querySelector<HTMLButtonElement>('button[aria-label="解除配对 办公室电脑"]');
  expect(otherStop?.disabled).toBe(true);
  act(() => root.unmount());
});

it("counts down remaining seconds during the 5-second stop undo window", async () => {
  const root = renderDevices();
  await flushMicrotasks();
  act(() => { buttonByText("不是你？立即停用")?.click(); });
  expect(host.textContent).toContain("还剩 5 秒");
  await act(async () => { vi.advanceTimersByTime(2_100); });
  expect(host.textContent).toContain("还剩 3 秒");
  act(() => root.unmount());
});

it("renders PermissionReceipt install and room contexts with clear capability badges", () => {
  const root = createRoot(host);
  act(() => root.render(<PermissionReceipt context="install" />));
  expect(host.querySelector(".wb-permission-receipt")?.getAttribute("data-receipt-context")).toBe("install");
  expect(host.textContent).toContain("先看清楚，这台电脑会做什么");
  expect(host.querySelectorAll(".wb-permission-receipt__badge")).toHaveLength(3);
  expect(host.querySelector('[role="group"]')?.getAttribute("aria-label")).toBe("这间房里助手能做到的权限");

  act(() => root.render(<PermissionReceipt context="room" />));
  expect(host.querySelector(".wb-permission-receipt")?.getAttribute("data-receipt-context")).toBe("room");
  expect(host.textContent).toContain("先看清楚，助手在房间里会做什么");
  expect(host.textContent).toContain("能动手（动手前问我）");
  act(() => root.unmount());
});
