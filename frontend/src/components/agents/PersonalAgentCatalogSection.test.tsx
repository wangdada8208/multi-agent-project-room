// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getAgentIntegrationSnippet, listAgentIntegrations, type HelperProbe } from "../../lib/localHelper";
import type { useLocalAgents } from "../../hooks/agents/useLocalAgents";
import { PersonalAgentCatalogSection } from "./LocalAgentSection";

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  getAgentIntegrationSnippet: vi.fn(),
  listAgentIntegrations: vi.fn(),
  listRoomSeats: vi.fn().mockResolvedValue([]),
}));

function localWithProbe(probe: HelperProbe | null): ReturnType<typeof useLocalAgents> {
  return { probe } as ReturnType<typeof useLocalAgents>;
}


const redactedSnippet = {
  key: "openclaw",
  displayName: "OpenClaw",
  format: "json" as const,
  configLabel: "OpenClaw MCP 配置",
  snippet: "{\n  \"mcp\": {\n    \"url\": \"<PARLOR_MCP_URL>\"\n  }\n}\n",
  instructions: "把 <PARLOR_MCP_URL> 替换为本机地址。",
  triggerMode: "persistent-mcp-client" as const,
};

async function flush(times = 4) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

function snippetButtons() {
  return [...container.querySelectorAll<HTMLButtonElement>("button")]
    .filter((button) => button.textContent?.trim() === "查看脱敏示例");
}

function runningHelper(): HelperProbe {
  return { state: "running", hello: { app: "mapr-helper", version: "new", paired: true, hub_origin: null, owner_display_name: null } };
}

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;

async function render(probe: HelperProbe | null) {
  await act(async () => root.render(<QueryClientProvider client={queryClient}><MemoryRouter>
    <PersonalAgentCatalogSection local={localWithProbe(probe)} />
  </MemoryRouter></QueryClientProvider>));
  await act(async () => Promise.resolve());
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it("shows the full local catalog and manual-open notes for GUI IDE agents even when helper is absent", async () => {
  await render({ state: "not-running" });
  expect(container.textContent).toContain("没有检测到本机助手");
  for (const name of ["OpenClaw", "Hermes", "PicoClaw", "ZeroClaw", "IronClaw", "NanoClaw", "Open Instinct", "Letta", "Pi", "Claude Desktop", "Claude Code", "Codex", "Gemini CLI", "OpenCode", "Goose", "Cursor", "Windsurf", "Cline", "Roo Code", "Devin", "Antigravity", "Orca"]) {
    expect(container.textContent).toContain(name);
  }
  expect(container.textContent).toContain("需要手动打开对应应用后生效");
});

it("distinguishes browser blocking from a stopped helper", async () => {
  await render({ state: "blocked" });
  expect(container.textContent).toContain("浏览器拦截了本机状态读取");
});

it("reports an old helper that cannot expose integrations", async () => {
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "unsupported", reason: "helper-too-old" });
  await render({ state: "running", hello: { app: "mapr-helper", version: "old", paired: true, hub_origin: null, owner_display_name: null } });
  for (let index = 0; index < 3; index += 1) await act(async () => { await Promise.resolve(); await new Promise((resolve) => window.setTimeout(resolve, 0)); });
  expect(container.textContent).toContain("本机助手版本较旧");
});

it("uses live read-only integration state when the helper supports it", async () => {
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "ready", integrations: [{
    key: "claude-code", displayName: "Claude Code", detected: true, loginState: "likely-ready",
    integrationState: "configured", supportedActions: ["install-mcp"], configFormat: "json",
  }] });
  await render({ state: "running", hello: { app: "mapr-helper", version: "new", paired: true, hub_origin: null, owner_display_name: null } });
  for (let index = 0; index < 3; index += 1) await act(async () => { await Promise.resolve(); await new Promise((resolve) => window.setTimeout(resolve, 0)); });
  expect(container.textContent).toContain("已配置");
  expect(container.textContent).toContain("已检测到");
});


it("offers one-click enable for a detected but unconfigured assistant, and not after it is configured", async () => {
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "ready", integrations: [{
    key: "claude-code", displayName: "Claude Code", detected: true, loginState: "likely-ready",
    integrationState: "not-configured", supportedActions: ["install-mcp"], configFormat: "json",
  }] });
  await render({ state: "running", hello: { app: "mapr-helper", version: "new", paired: true, hub_origin: null, owner_display_name: null } });
  await flush();
  const enable = [...container.querySelectorAll<HTMLAnchorElement>("a")]
    .find((link) => link.textContent?.trim() === "一键启用");
  expect(enable).toBeTruthy();
  expect(enable?.getAttribute("aria-label")).toContain("一键启用 Claude Code");
  expect(enable?.getAttribute("href") ?? "").not.toBe("");
});

it("does not offer one-click enable after the assistant is already configured", async () => {
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "ready", integrations: [{
    key: "claude-code", displayName: "Claude Code", detected: true, loginState: "likely-ready",
    integrationState: "configured", supportedActions: ["install-mcp"], configFormat: "json",
  }] });
  await render({ state: "running", hello: { app: "mapr-helper", version: "new", paired: true, hub_origin: null, owner_display_name: null } });
  await flush();
  const enableAfter = [...container.querySelectorAll<HTMLAnchorElement>("a")]
    .find((link) => link.textContent?.trim() === "一键启用");
  expect(enableAfter).toBeUndefined();
  expect(container.textContent).toContain("已配置");
});

it("loads a redacted snippet only after the user asks and copies it with feedback", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "ready", integrations: [] });
  vi.mocked(getAgentIntegrationSnippet).mockResolvedValue({ state: "ready", snippet: redactedSnippet });
  await render(runningHelper());
  await flush();

  expect(snippetButtons().length).toBeGreaterThanOrEqual(20);
  expect(getAgentIntegrationSnippet).not.toHaveBeenCalled();

  await act(async () => snippetButtons()[0].click());
  await flush();

  expect(getAgentIntegrationSnippet).toHaveBeenCalledTimes(1);
  expect(getAgentIntegrationSnippet).toHaveBeenCalledWith("openclaw");
  expect(container.textContent).toContain("示例不含真实密钥与电脑路径，仅用于手动粘贴参考");
  expect(container.textContent).toContain("<PARLOR_MCP_URL>");

  const copy = [...container.querySelectorAll<HTMLButtonElement>("button")]
    .find((button) => button.textContent?.trim() === "复制示例");
  expect(copy).toBeTruthy();
  await act(async () => copy?.click());
  await flush(1);

  expect(writeText).toHaveBeenCalledWith(redactedSnippet.snippet);
  expect(copy?.textContent).toContain("已复制");
  expect(JSON.stringify(queryClient.getQueryCache().getAll())).not.toContain("<PARLOR_MCP_URL>");
  expect(JSON.stringify(localStorage)).not.toContain("<PARLOR_MCP_URL>");
  expect(JSON.stringify(sessionStorage)).not.toContain("<PARLOR_MCP_URL>");
  expect(window.location.href).not.toContain("<PARLOR_MCP_URL>");
});

it.each([
  { state: "not-running" as const },
  { state: "blocked" as const },
  { state: "unsupported" as const, reason: "helper-too-old" },
])("degrades a snippet request cleanly when the helper is unavailable: %o", async (result) => {
  vi.mocked(listAgentIntegrations).mockResolvedValue({ state: "unsupported", reason: "helper-too-old" });
  vi.mocked(getAgentIntegrationSnippet).mockResolvedValue(result);
  await render({ state: "not-running" });

  expect(getAgentIntegrationSnippet).not.toHaveBeenCalled();
  await act(async () => snippetButtons()[0].click());
  await flush();

  expect(getAgentIntegrationSnippet).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain("请先启动或更新最新版桌面小助手后再查看示例");
  expect(container.querySelector("[role='alert'], [role='status']")).not.toBeNull();
});
