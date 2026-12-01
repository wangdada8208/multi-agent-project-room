import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AGENT_PROMPT_CLIENTS } from "../AgentPromptSetupPicker";
import {
  compactAssistantVersion,
  fetchLocalAssistantDiscovery,
  installedAssistantBadgeLabel,
  installedLocalAssistants,
  parseLocalAssistantDiscoveryReport,
  type LocalAssistantDiscoveryReport,
} from "./localAssistantDiscovery";

const names = {
  claude: "Claude Code",
  codex: "Codex",
  gemini: "Gemini CLI",
  devin: "Devin CLI",
  cursor: "Cursor CLI",
} as const;

type Id = keyof typeof names;

function entry(id: Id, installed = false, version?: string) {
  return installed
    ? {
        id,
        displayName: names[id],
        installed: true,
        status: "ready",
        statusLabel: "已安装，可直接接入",
        ...(version ? { version } : {}),
      }
    : {
        id,
        displayName: names[id],
        installed: false,
        status: "not_installed",
        statusLabel: "未安装",
      };
}

function payload(installed: Partial<Record<Id, string | true>> = {}) {
  return {
    assistants: (Object.keys(names) as Id[]).map((id) => {
      const marker = installed[id];
      return entry(id, marker !== undefined, typeof marker === "string" ? marker : undefined);
    }),
    checkedAt: "2026-12-02T00:00:00.000Z",
  };
}

describe("local assistant preset card positions", () => {
  it("keeps the scoped badge selectors aligned with the picker order", () => {
    expect(AGENT_PROMPT_CLIENTS.map((client) => client.id)).toEqual([
      "claude-code",
      "codex",
      "gemini-cli",
      "mcp-local",
      "cloud-webhook",
    ]);
    const mobileOrder = ["cloud-webhook", ...AGENT_PROMPT_CLIENTS.filter((client) => client.id !== "cloud-webhook").map((client) => client.id)];
    expect(mobileOrder.slice(1, 4)).toEqual(["claude-code", "codex", "gemini-cli"]);
  });
});

describe("parseLocalAssistantDiscoveryReport", () => {
  it("parses a fixed whitelist report and keeps the canonical order", () => {
    const input = payload({ cursor: "5.6.7", claude: "2.1.332", codex: true });
    input.assistants.reverse();

    const report = parseLocalAssistantDiscoveryReport(input);

    expect(report).not.toBeNull();
    expect(report?.assistants.map((assistant) => assistant.id)).toEqual(["claude", "codex", "gemini", "devin", "cursor"]);
    expect(installedLocalAssistants(report).map((assistant) => assistant.id)).toEqual(["claude", "codex", "cursor"]);
    expect(report?.assistants[0]).toMatchObject({ installed: true, version: "2.1.332" });
    expect(report?.assistants[1]).toMatchObject({ installed: true });
    expect(report?.assistants[1]).not.toHaveProperty("version");
  });

  it("parses partial and zero installation states distinctly", () => {
    const partial = parseLocalAssistantDiscoveryReport(payload({ gemini: "1.2.3" }));
    expect(installedLocalAssistants(partial).map((assistant) => assistant.id)).toEqual(["gemini"]);

    const empty = parseLocalAssistantDiscoveryReport(payload());
    expect(empty?.assistants).toHaveLength(5);
    expect(installedLocalAssistants(empty)).toEqual([]);
  });

  it("filters dirty assistant entries and fills their slots as not installed", () => {
    const input: { assistants: unknown[]; checkedAt: string } = payload({ claude: "2.1.332", codex: "0.172.0" });
    input.assistants[1] = {
      id: "codex",
      displayName: "Codex",
      installed: true,
      status: "ready",
      statusLabel: "已安装，可直接接入",
      version: "/Users/alice/private/codex",
    };
    input.assistants[2] = {
      id: "gemini",
      displayName: "Gemini CLI",
      installed: false,
      status: "not_installed",
      statusLabel: "未安装",
      unexpected: "dirty",
    };
    input.assistants.push({ id: "evil", displayName: "evil", installed: true, status: "ready", statusLabel: "已安装，可直接接入" });

    const report = parseLocalAssistantDiscoveryReport(input);

    expect(report?.assistants[0]).toMatchObject({ id: "claude", installed: true, version: "2.1.332" });
    expect(report?.assistants[1]).toMatchObject({ id: "codex", installed: false });
    expect(report?.assistants[2]).toMatchObject({ id: "gemini", installed: false });
    expect(JSON.stringify(report)).not.toContain("/Users/alice");
    expect(JSON.stringify(report)).not.toContain("evil");
  });

  it("rejects malformed top-level payloads instead of trusting them", () => {
    expect(parseLocalAssistantDiscoveryReport(null)).toBeNull();
    expect(parseLocalAssistantDiscoveryReport({ ...payload(), extra: true })).toBeNull();
    expect(parseLocalAssistantDiscoveryReport({ ...payload(), checkedAt: "/tmp/secret" })).toBeNull();
    expect(parseLocalAssistantDiscoveryReport({ ...payload(), assistants: {} })).toBeNull();
  });

  it("rejects overlong or non-semantic versions", () => {
    for (const version of ["2.1", "not-a-version", `1.2.3${"x".repeat(40)}`, "/tmp/2.1.3"]) {
      const report = parseLocalAssistantDiscoveryReport(payload({ claude: version }));
      expect(report?.assistants[0]).toMatchObject({ installed: false });
    }
  });

  it("formats concise version labels", () => {
    expect(compactAssistantVersion("2.1.332")).toBe("2.1");
    expect(compactAssistantVersion("3000.15.14")).toBe("3000.15");
    const report = parseLocalAssistantDiscoveryReport(payload({ claude: "2.1.332" }));
    const claude = report?.assistants[0];
    expect(claude ? installedAssistantBadgeLabel(claude) : "").toBe("已安装 · 2.1");
  });
});

describe("fetchLocalAssistantDiscovery", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  function responseWith(body: unknown, init?: ResponseInit): Response {
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  }

  it("requests the loopback discovery endpoint without credentials and parses the result", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(responseWith(payload({ claude: "2.1.332" })));

    const promise = fetchLocalAssistantDiscovery(fetcher);
    await vi.runAllTimersAsync();
    const report = await promise;

    expect(report?.assistants[0]).toMatchObject({ id: "claude", installed: true });
    expect(fetcher).toHaveBeenCalledExactlyOnceWith("http://127.0.0.1:8790/api/discover", expect.objectContaining({
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "no-referrer",
    }));
  });

  it("adds fresh=1 only for a manual fresh scan", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(responseWith(payload({ codex: "0.172.0" })));

    await expect(fetchLocalAssistantDiscovery(fetcher, { fresh: true })).resolves.not.toBeNull();

    expect(fetcher).toHaveBeenCalledExactlyOnceWith("http://127.0.0.1:8790/api/discover?fresh=1", expect.objectContaining({
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "no-referrer",
    }));
  });

  it("gives an explicit fresh scan enough time for a cold real scan", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation((_input, init) => new Promise<Response>((resolve, reject) => {
      const timer = setTimeout(() => resolve(responseWith(payload({ codex: "0.172.0" }))), 2200);
      init?.signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        reject(new DOMException("aborted", "AbortError"));
      });
    }));

    const promise = fetchLocalAssistantDiscovery(fetcher, { fresh: true });
    await vi.advanceTimersByTimeAsync(2200);

    await expect(promise).resolves.not.toBeNull();
  });

  it("accepts the unchanged response shape from an older helper that ignores fresh=1", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      expect(String(input)).toBe("http://127.0.0.1:8790/api/discover?fresh=1");
      return responseWith(payload({ claude: "2.1.332" }));
    });

    const report = await fetchLocalAssistantDiscovery(fetcher, { fresh: true });

    expect(report?.assistants[0]).toMatchObject({ id: "claude", installed: true });
  });

  it.each([
    ["network failure", new TypeError("Failed to fetch")],
    ["browser blockage", new DOMException("blocked", "NotAllowedError")],
  ])("silently returns null for %s without console errors", async (_label, error) => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const fetcher = vi.fn<typeof fetch>().mockRejectedValue(error);

    await expect(fetchLocalAssistantDiscovery(fetcher)).resolves.toBeNull();
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("silently returns null for non-200, invalid JSON and dirty payloads", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const nonOk = vi.fn<typeof fetch>().mockResolvedValue(responseWith(payload(), { status: 500 }));
    await expect(fetchLocalAssistantDiscovery(nonOk)).resolves.toBeNull();

    const invalidJson = vi.fn<typeof fetch>().mockResolvedValue(new Response("not json", { status: 200 }));
    await expect(fetchLocalAssistantDiscovery(invalidJson)).resolves.toBeNull();

    const dirty = vi.fn<typeof fetch>().mockResolvedValue(responseWith({ ...payload(), extra: true }));
    await expect(fetchLocalAssistantDiscovery(dirty)).resolves.toBeNull();
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("times out quietly after the short probe budget", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const fetcher = vi.fn<typeof fetch>().mockImplementation((_input, init) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      }),
    );

    const promise = fetchLocalAssistantDiscovery(fetcher);
    await vi.advanceTimersByTimeAsync(1500);
    await expect(promise).resolves.toBeNull();
    expect(consoleError).not.toHaveBeenCalled();
  });
});
