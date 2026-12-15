// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fetchRooms, getHomeSummary } from "../lib/api";
import { createPairingCode, isMobileBrowser, probeHelper } from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import { HelperPage } from "./HelperPage";

vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));

vi.mock("../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/localHelper")>(),
  createPairingCode: vi.fn(),
  probeHelper: vi.fn(),
  isMobileBrowser: vi.fn(() => false),
}));

let container: HTMLDivElement;
let root: Root;
let priorAuth: ReturnType<typeof useAuthStore.getState>;

async function flush() {
  await act(async () => Promise.resolve());
}

beforeEach(() => {
  priorAuth = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
    token: "test-token", displayName: "房主", userType: "human", isAuthenticated: true,
  });
  vi.clearAllMocks();
  vi.mocked(isMobileBrowser).mockReturnValue(false);
  vi.mocked(fetchRooms).mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockResolvedValue(null);
  vi.mocked(createPairingCode).mockResolvedValue({ code: "mpc_test.test", expires_at: new Date(Date.now() + 600_000).toISOString() });
  vi.mocked(probeHelper).mockResolvedValue({ state: "not-running" });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  useAuthStore.setState(priorAuth);
  container.remove();
  Reflect.deleteProperty(navigator, "clipboard");
  vi.unstubAllGlobals();
});

it("explains computer-helper onboarding in three plain-language steps", async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  expect(container.textContent).toContain("三步，把这台电脑接进来");
  expect(container.textContent).toContain("下载并打开");
  expect(container.textContent).toContain("确认配对");
  expect(container.textContent).toContain("进房帮忙");
  expect(container.textContent).toContain("先看一遍会发生什么");
  expect(container.textContent).toContain("复制配对码");
  expect(container.textContent).not.toContain("一键复制终端配对命令");
  expect(createPairingCode).toHaveBeenCalled();
});

it("shows the paired state and next action when the computer helper is bound", async () => {
  vi.mocked(probeHelper).mockResolvedValue({
    state: "running",
    hello: { app: "mapr-helper", version: "1.0.0", paired: true, hub_origin: "http://localhost", owner_display_name: "房主" },
  });
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  await flush();
  expect(container.textContent).toContain("这台电脑已配对");
  expect(container.textContent).toContain("去选择房间");
});

it("copies the one-time code and keeps installation commands folded", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();

  const copy = [...container.querySelectorAll("button")].find((button) => button.textContent === "复制配对码");
  expect(copy).toBeTruthy();
  expect(copy?.closest("details")).toBeNull();
  await act(async () => copy?.click());
  expect(writeText).toHaveBeenCalledWith("mpc_test.test");

  const installer = container.querySelector('a[download]');
  expect(installer?.getAttribute("href")).toMatch(/\/downloads\/xmtp-member-latest\.tar\.gz$/u);
  expect(container.querySelector("pre code")?.closest("details")?.open).toBe(false);
});

it("lets a phone copy its handoff link without requesting a pairing code", async () => {
  vi.mocked(isMobileBrowser).mockReturnValue(true);
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  expect(container.textContent).toContain("复制接入链接");
  expect(container.querySelector("a[download]")).toBeNull();
  expect(createPairingCode).not.toHaveBeenCalled();
  expect(probeHelper).not.toHaveBeenCalled();
});
