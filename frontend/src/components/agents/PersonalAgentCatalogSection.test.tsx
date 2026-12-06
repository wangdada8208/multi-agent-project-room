// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { listAgentIntegrations, type HelperProbe } from "../../lib/localHelper";
import type { useLocalAgents } from "../../hooks/agents/useLocalAgents";
import { PersonalAgentCatalogSection } from "./LocalAgentSection";

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  listAgentIntegrations: vi.fn(),
  listRoomSeats: vi.fn().mockResolvedValue([]),
}));

function localWithProbe(probe: HelperProbe | null): ReturnType<typeof useLocalAgents> {
  return { probe } as ReturnType<typeof useLocalAgents>;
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
