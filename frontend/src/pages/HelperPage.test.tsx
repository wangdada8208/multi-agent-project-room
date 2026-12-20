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

it("shows the three privacy promises on desktop helper setup page", async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  const strip = container.querySelector<HTMLElement>(".helper-page__promises");
  expect(strip).toBeTruthy();
  expect(strip?.textContent).toContain("消息先在本机加密");
  expect(strip?.textContent).toContain("服务器不看明文");
  expect(strip?.textContent).toContain("随时暂停或撤销");
});

it("marks step 1 done and step 2 current when helper is running but not yet paired", async () => {
  vi.mocked(probeHelper).mockResolvedValue({
    state: "running",
    hello: { app: "mapr-helper", version: "1.0.0", paired: false, hub_origin: "http://localhost", owner_display_name: "房主" },
  });
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  await flush();
  const steps = [...container.querySelectorAll(".helper-page__steps > li")];
  expect(steps).toHaveLength(3);
  expect(steps[0].className).toBe("is-done");
  expect(steps[1].className).toBe("is-current");
  expect(steps[2].className).toBe("");
  expect(container.querySelector(".helper-page__next")).toBeNull();
});

it("keeps step 1 current and hides the room-selection link when helper is not running", async () => {
  vi.mocked(probeHelper).mockResolvedValue({ state: "not-running" });
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  const steps = [...container.querySelectorAll(".helper-page__steps > li")];
  expect(steps[0].className).toBe("is-current");
  expect(steps[1].className).toBe("");
  expect(steps[2].className).toBe("");
  expect(container.querySelector(".helper-page__next")).toBeNull();
});

it("renders the detected platform pill and OS badge on desktop", async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  const pill = container.querySelector(".helper-page__platform-pill");
  const badge = container.querySelector(".helper-page__os-badge");
  expect(pill?.textContent).toContain("已识别为");
  expect(badge?.textContent?.trim()).toMatch(/^(macOS|Windows|Linux)$/u);
});

it("keeps helper page visible copy free of engineering jargon", async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  const visible = [
    container.querySelector(".helper-page__hero")?.textContent ?? "",
    container.querySelector(".helper-page__steps")?.textContent ?? "",
    container.querySelector(".helper-page__promises")?.textContent ?? "",
    container.querySelector(".helper-page__footer")?.textContent ?? "",
  ].join(" ");
  expect(visible).not.toMatch(/\b(?:XMTP|vault|MCP|CLI|token|endpoint|payload)\b|0x[0-9a-fA-F]{4,}/i);
});

it("renders the mobile platform pill without a download button or OS badge", async () => {
  vi.mocked(isMobileBrowser).mockReturnValue(true);
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  expect(container.querySelector(".helper-page__platform-pill")?.getAttribute("data-platform")).toBe("mobile");
  expect(container.querySelector(".helper-page__os-badge")).toBeNull();
  expect(container.querySelector(".helper-page__promises")?.textContent).toContain("消息先在本机加密");
});

it("keeps HelperPage CSS purely tokenized with zero hardcoded hex colors", async () => {
  const nodeFs = await import(["node", "fs"].join(":"));
  const css: string = nodeFs.readFileSync("src/pages/HelperPage.css", "utf8");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}/iu);
  expect(css).toContain(".helper-page__steps li.is-current");
  expect(css).toContain(".helper-page__download-first .ui-button:focus-visible");
});

it("keeps SharedRoomPage CSS tokenized and mobile topbar single-row safe", async () => {
  const nodeFs = await import(["node", "fs"].join(":"));
  const css: string = nodeFs.readFileSync("src/pages/SharedRoomPage.css", "utf8");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}/iu);
  expect(css).toContain("white-space: nowrap;");
  expect(css).toContain("min-height: 44px;");
});

it("keeps PracticeRoom CSS tokenized with calm jade recommended chip", async () => {
  const nodeFs = await import(["node", "fs"].join(":"));
  const css: string = nodeFs.readFileSync("src/components/PracticeRoom.css", "utf8");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}/iu);
  expect(css).toContain("background: var(--jade-bg);");
  expect(css).toContain("box-shadow: var(--sh-card);");
});

it("preserves the 3-step current marker and room-selection link when helper is paired", async () => {
  vi.mocked(probeHelper).mockResolvedValue({
    state: "running",
    hello: { app: "mapr-helper", version: "1.0.0", paired: true, hub_origin: "http://localhost", owner_display_name: "房主" },
  });
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  await flush();
  const steps = [...container.querySelectorAll(".helper-page__steps > li")];
  expect(steps[0].className).toBe("is-done");
  expect(steps[1].className).toBe("is-done");
  expect(steps[2].className).toBe("is-current");
  expect(container.querySelector('.helper-page__next a[href="/agents"]')).toBeTruthy();
});

it("preserves the install link and footer fallback route before pairing completes", async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={["/helper"]}><HelperPage /></MemoryRouter>));
  await flush();
  expect(container.querySelector('.helper-page__footer a[href="/agents"]')).toBeTruthy();
  expect(container.querySelector(".helper-page__card--primary")?.textContent).toContain("下载并打开电脑助手");
});
