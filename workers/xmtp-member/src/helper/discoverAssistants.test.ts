import assert from "node:assert/strict";
import { chmod, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  ASSISTANT_DISCOVERY_SPECS,
  DISCOVERY_PROBE_TIMEOUT_MS,
  DISCOVERY_TOTAL_TIMEOUT_MS,
  discoverAssistants,
  extractSemanticVersion,
  formatAssistantDiscoveryReport,
  sanitizeAssistantDiscoveryReport,
  type AssistantDiscoveryDeps,
} from "./discoverAssistants.ts";

const CHECKED_AT = "2026-12-02T00:00:00.000Z";
const IDS = ["claude", "codex", "gemini", "devin", "cursor"];

function injectedDeps(files: Set<string>, versions: Record<string, string | null>, over: Partial<AssistantDiscoveryDeps> = {}): AssistantDiscoveryDeps {
  return {
    searchDirs: ["/home/alice/private-bin"],
    platform: "linux",
    nowIso: () => CHECKED_AT,
    async isExecutable(filePath) {
      return files.has(filePath);
    },
    async readVersion(executablePath) {
      return versions[path.posix.basename(executablePath)] ?? null;
    },
    ...over,
  };
}

test("助手发现规格表固定覆盖五类核心助手", () => {
  assert.deepEqual(
    ASSISTANT_DISCOVERY_SPECS.map((spec) => [spec.id, spec.displayName]),
    [
      ["claude", "Claude Code"],
      ["codex", "Codex"],
      ["gemini", "Gemini CLI"],
      ["devin", "Devin CLI"],
      ["cursor", "Cursor CLI"],
    ]
  );
  assert.equal(DISCOVERY_PROBE_TIMEOUT_MS, 1500);
  assert.equal(DISCOVERY_TOTAL_TIMEOUT_MS, 2500);
});

test("discoverAssistants：全部找到时返回固定白名单结构、白话状态和净化版本", async () => {
  const files = new Set([
    "/home/alice/private-bin/claude",
    "/home/alice/private-bin/codex",
    "/home/alice/private-bin/gemini",
    "/home/alice/private-bin/devin",
    "/home/alice/private-bin/cursor-agent",
  ]);
  const report = await discoverAssistants(injectedDeps(files, {
    claude: "Claude Code 1.2.3",
    codex: "v0.4.5",
    gemini: "gemini 0.0.1-beta.1",
    devin: "devin 3000.15.14",
    "cursor-agent": "cursor-agent 2.0.0+build.7",
  }));

  assert.deepEqual(report.assistants.map((item) => item.id), IDS);
  assert.equal(report.checkedAt, CHECKED_AT);
  assert.deepEqual(
    report.assistants.map((item) => [item.installed, item.status, item.statusLabel]),
    IDS.map(() => [true, "ready", "已安装，可直接接入"])
  );
  assert.deepEqual(
    report.assistants.map((item) => item.installed ? item.version : undefined),
    ["1.2.3", "0.4.5", "0.0.1-beta.1", "3000.15.14", "2.0.0+build.7"]
  );
  const wire = JSON.stringify(report);
  assert.equal(wire.includes("/home/alice"), false);
  assert.equal(wire.includes("private-bin"), false);
  assert.equal(wire.includes("cursor-agent 2.0.0+build.7"), false);
});

test("discoverAssistants：部分找到与 cursor 的 agent 别名都如实标记", async () => {
  const files = new Set(["/home/alice/private-bin/codex", "/home/alice/private-bin/agent"]);
  const report = await discoverAssistants(injectedDeps(files, { codex: "codex 2.3.4", agent: "cursor 5.6.7" }));
  const byId = new Map(report.assistants.map((item) => [item.id, item]));

  assert.equal(byId.get("claude")?.installed, false);
  assert.equal(byId.get("codex")?.installed, true);
  assert.equal(byId.get("codex")?.version, "2.3.4");
  assert.equal(byId.get("gemini")?.status, "not_installed");
  assert.equal(byId.get("devin")?.statusLabel, "未安装");
  assert.equal(byId.get("cursor")?.installed, true);
  assert.equal(byId.get("cursor")?.version, "5.6.7");
});

test("discoverAssistants：全部未找到时仍返回完整目录且没有 version 字段", async () => {
  const report = await discoverAssistants(injectedDeps(new Set(), {}));

  assert.deepEqual(report.assistants.map((item) => item.id), IDS);
  for (const item of report.assistants) {
    assert.equal(item.installed, false);
    assert.equal(item.status, "not_installed");
    assert.equal(item.statusLabel, "未安装");
    assert.equal("version" in item, false);
  }
});

test("discoverAssistants：单个探针超时降级，不阻塞其他探针", async () => {
  const files = new Set(["/probe/claude", "/probe/codex"]);
  const startedAt = Date.now();
  const report = await discoverAssistants({
    searchDirs: ["/probe"],
    platform: "linux",
    probeTimeoutMs: 40,
    totalTimeoutMs: 500,
    nowIso: () => CHECKED_AT,
    async isExecutable(filePath) {
      if (filePath.endsWith("/claude")) return new Promise<boolean>(() => {});
      return files.has(filePath);
    },
    async readVersion() {
      return "codex 2.3.4";
    },
  });
  const elapsedMs = Date.now() - startedAt;
  const byId = new Map(report.assistants.map((item) => [item.id, item]));

  assert.equal(byId.get("claude")?.installed, false);
  assert.equal(byId.get("codex")?.installed, true);
  assert.equal(byId.get("codex")?.version, "2.3.4");
  assert.ok(elapsedMs < 300, `probe should degrade quickly, took ${elapsedMs}ms`);
});

test("discoverAssistants：全部扫描卡住时总时长仍受总预算限制", async () => {
  const startedAt = Date.now();
  const report = await discoverAssistants({
    searchDirs: ["/probe"],
    platform: "linux",
    probeTimeoutMs: 1500,
    totalTimeoutMs: 40,
    nowIso: () => CHECKED_AT,
    async isExecutable() {
      return new Promise<boolean>(() => {});
    },
  });
  const elapsedMs = Date.now() - startedAt;

  assert.ok(report.assistants.every((item) => item.installed === false));
  assert.ok(elapsedMs < 300, `total discovery should be capped, took ${elapsedMs}ms`);
});

test("extractSemanticVersion：非法版本、密钥、宿主路径和控制字符一律被过滤", () => {
  const secret = "sk-live-1234567890abcdef";
  const hostPath = "/home/alice/private";
  const longVersion = `${"1".repeat(30)}.2.3`;
  for (const raw of [
    "not a version",
    "01.2.3",
    "1.2.3-alpha..1",
    "1.2.3+",
    longVersion,
    `${secret}\n${hostPath}\nwithout-version`,
    "1.2.\x003",
    "\x1b[31m no semver \x1b[0m",
  ]) {
    assert.equal(extractSemanticVersion(raw), undefined, raw);
  }
  assert.equal(extractSemanticVersion(`prefix ${secret} v1.2.3 ${hostPath}`), "1.2.3");
});

test("sanitizeAssistantDiscoveryReport：恶意字段被规格表重写，输出不含路径、密钥或控制字符", () => {
  const secret = "sk-live-1234567890abcdef";
  const hostPath = "/home/alice/private";
  const fallback = "2026-12-02T00:00:01.000Z";
  const report = sanitizeAssistantDiscoveryReport({
    assistants: [
      {
        id: "claude",
        displayName: hostPath,
        installed: true,
        status: "not_installed",
        statusLabel: secret,
        version: `${secret}\n${hostPath}\nnot-a-version\x00`,
      },
      { id: "unknown", displayName: secret, installed: true },
      { id: "codex", installed: "yes", version: "1.2.3" },
    ],
    checkedAt: `${hostPath}\n${secret}`,
  }, fallback);

  assert.deepEqual(Object.keys(report), ["assistants", "checkedAt"]);
  assert.equal(report.checkedAt, fallback);
  assert.deepEqual(report.assistants.map((item) => item.id), IDS);
  assert.equal(report.assistants[0].displayName, "Claude Code");
  assert.equal(report.assistants[0].installed, true);
  assert.equal(report.assistants[0].status, "ready");
  assert.equal(report.assistants[0].statusLabel, "已安装，可直接接入");
  assert.equal("version" in report.assistants[0], false);
  assert.equal(report.assistants[1].installed, false);
  const wire = JSON.stringify(report);
  assert.equal(wire.includes(secret), false);
  assert.equal(wire.includes(hostPath), false);
  assert.doesNotMatch(wire, /[\x00-\x1f\x7f-\x9f]/);

  const invalidFallback = sanitizeAssistantDiscoveryReport({ assistants: [], checkedAt: "bad" }, `${hostPath}\x00${secret}`);
  assert.equal(invalidFallback.checkedAt, "1970-01-01T00:00:00.000Z");
});

test("discoverAssistants：真实可执行文件用无 shell 子进程读版本，超时只影响版本不影响已安装结论", async (t) => {
  if (process.platform === "win32") {
    t.skip("POSIX executable bits are required by this integration test");
    return;
  }
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-discover-real-"));
  try {
    const claude = path.join(dir, "claude");
    const codex = path.join(dir, "codex");
    await writeFile(claude, "#!/bin/sh\nprintf 'claude 9.8.7\\n'\n", { mode: 0o755 });
    await writeFile(codex, "#!/bin/sh\nsleep 5\n", { mode: 0o755 });
    await chmod(claude, 0o755);
    await chmod(codex, 0o755);

    const startedAt = Date.now();
    const report = await discoverAssistants({
      searchDirs: [dir],
      platform: "linux",
      probeTimeoutMs: 200,
      totalTimeoutMs: 500,
      nowIso: () => CHECKED_AT,
    });
    const elapsedMs = Date.now() - startedAt;
    const byId = new Map(report.assistants.map((item) => [item.id, item]));

    assert.equal(byId.get("claude")?.installed, true);
    assert.equal(byId.get("claude")?.version, "9.8.7");
    assert.equal(byId.get("codex")?.installed, true);
    assert.equal(byId.get("codex")?.version, undefined);
    assert.ok(elapsedMs < 1000, `real probes should honor timeout, took ${elapsedMs}ms`);
    assert.equal(JSON.stringify(report).includes(dir), false);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("formatAssistantDiscoveryReport：人类输出只有白话状态与净化版本", async () => {
  const report = await discoverAssistants(injectedDeps(new Set(["/home/alice/private-bin/claude"]), {
    claude: "claude 1.2.3",
  }));
  const text = formatAssistantDiscoveryReport(report);

  assert.match(text, /Claude Code：已安装，可直接接入，版本 1\.2\.3/);
  assert.match(text, /Codex：未安装/);
  assert.match(text, /未安装的助手可以先安装/);
  assert.equal(text.includes("/home/alice"), false);
});
