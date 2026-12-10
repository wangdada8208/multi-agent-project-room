import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { chmod, readFile, stat, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import * as fc from "fast-check";
import { runCli } from "../cli.ts";
import { atomicEditTextFile } from "../configWrite/atomic.ts";
import { upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { upsertTomlServer } from "../configWrite/tomlConfig.ts";
import { removeYamlServer, upsertYamlServer } from "../configWrite/yamlConfig.ts";
import { assistantSearchDirs, detectAssistants } from "../helper/detectedAssistants.ts";
import { discoverAssistants } from "../helper/discoverAssistants.ts";
import { buildExpandedPath, detectLocalAgents } from "../helper/knownAgents.ts";
import { createSeatStore, createSeatSupervisor, SEAT_PORT_BASE, type SupervisorDeps } from "../helper/seats.ts";
import type { SeatRecord } from "../helper/types.ts";
import type { EngineConfig } from "../engines/types.ts";
import { detectOnePersonalAgent } from "../personalAgents/detect.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE129D_SEED = 12900;

async function until(predicate: () => boolean | Promise<boolean>, timeoutMs = 700): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "等候的行为未发生");
    await sleep(5);
  }
}

async function runJsonCli(args: readonly string[], deps: Parameters<typeof runCli>[2] = {}) {
  const stdout: string[] = [];
  const stderr: string[] = [];
  const code = await runCli([...args, "--json"], {
    stdout: (line) => stdout.push(line),
    stderr: (line) => stderr.push(line),
  }, deps);
  return { code, stdout: stdout.join(""), stderr: stderr.join("") };
}

test("固定种子属性：CLI 多余位置参数在任何命令副作用前被拒绝", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("discover-extra", "consents-extra", "identity-extra"), async (hazard) => {
      await withTmp("mapr-wave129d-cli-positional-", async (dir) => {
        let discoveryCalls = 0;
        const originalFetch = globalThis.fetch;
        let fetchCalls = 0;
        globalThis.fetch = (async () => {
          fetchCalls += 1;
          throw new Error("network must not be reached");
        }) as typeof fetch;
        try {
          const result = hazard === "discover-extra"
            ? await runJsonCli(["discover", "stray-positional"], {
              discoverAssistants: async () => {
                discoveryCalls += 1;
                return { assistants: [], checkedAt: "2026-12-10T00:00:00.000Z" };
              },
            })
            : hazard === "consents-extra"
              ? await runJsonCli(["consents", "stray-positional", "--port", "1"])
              : await runJsonCli(["identity", "create", "stray-positional", "--dir", dir]);
          assert.equal(result.code, 1);
          assert.deepEqual(JSON.parse(result.stderr), { ok: false, reason: "unexpected_positional" });
          assert.equal(discoveryCalls, 0);
          assert.equal(fetchCalls, 0);
          assert.equal(existsSync(path.join(dir, ".env")), false);
        } finally {
          globalThis.fetch = originalFetch;
        }
      });
    }),
    { seed: propertySeed(WAVE129D_SEED), numRuns: 3 },
  );
});

test("固定种子属性：CLI 本机参数错误在机器模式保持结构化错误码", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(
      { args: ["agent-mcp", "snippet"], reason: "agent_required" },
      { args: ["agent-mcp", "install", "--agent", "openclaw"], reason: "seat_id_required" },
      { args: ["agent-mcp", "inspect"], reason: "invalid_agent_mcp_action" },
      { args: ["mcp-approve-send", "--seat", "seat-a", "--room", "room-a"], reason: "text_required" },
    ), async ({ args, reason }) => {
      const result = await runJsonCli(args);
      assert.equal(result.code, 1);
      assert.deepEqual(JSON.parse(result.stderr), { ok: false, reason });
    }),
    { seed: propertySeed(WAVE129D_SEED + 1), numRuns: 4 },
  );

  const originalFetch = globalThis.fetch;
  let fetchCalls = 0;
  globalThis.fetch = (async () => {
    fetchCalls += 1;
    return Response.json({});
  }) as typeof fetch;
  try {
    const missing = await runJsonCli(["approve", "--port", "1"]);
    assert.equal(missing.code, 1);
    assert.deepEqual(JSON.parse(missing.stderr), { ok: false, reason: "consent_id_required" });
    const conflicting = await runJsonCli(["deny", "req-a", "--id", "req-b", "--port", "1"]);
    assert.equal(conflicting.code, 1);
    assert.deepEqual(JSON.parse(conflicting.stderr), { ok: false, reason: "conflicting_consent_id" });
    assert.equal(fetchCalls, 0);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("固定种子属性：CLI 请求与任务输入在本地按协议错误码拒绝，不触网", async () => {
  const peer = `0x${"a".repeat(40)}`;
  const validRequest = ["request", "--port", "1", "--to", peer, "--scope", "calendar.free_busy", "--from", "2026-12-01", "--to-date", "2026-12-02", "--purpose", "fixed purpose"];
  const validTask = ["task", "--port", "1", "--to", peer, "--goal", "fixed goal", "--acceptance", "done"];
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(
      { args: [...validRequest.slice(0, 4), "not-an-address", ...validRequest.slice(5)], reason: "bad_address" },
      { args: validRequest.map((value) => value === "calendar.free_busy" ? "email.all" : value), reason: "unknown_scope" },
      { args: validRequest.map((value) => value === "2026-12-01" ? "2026-02-30" : value), reason: "bad_range" },
      { args: validRequest.map((value) => value === "2026-12-01" ? "2026-12-09" : value), reason: "bad_range" },
      { args: validRequest.map((value) => value === "fixed purpose" ? "x".repeat(281) : value), reason: "purpose_too_long" },
      { args: validRequest.map((value) => value === "fixed purpose" ? "bad\0purpose" : value), reason: "bad_purpose" },
      { args: validTask.map((value) => value === peer ? "not-an-address" : value), reason: "invalid_to" },
      { args: validTask.filter((_, index) => index < 5 || index > 6), reason: "invalid_goal" },
      { args: validTask.filter((_, index) => index < 7), reason: "invalid_acceptance" },
      { args: validTask.map((value) => value === "done" ? "a,b,c,d,e,f" : value), reason: "invalid_acceptance" },
      { args: validTask.map((value) => value === "done" ? "ok,,bad" : value), reason: "invalid_acceptance" },
      { args: validTask.map((value) => value === "done" ? "x".repeat(201) : value), reason: "invalid_acceptance" },
      { args: validTask.map((value) => value === "fixed goal" ? "bad\0goal" : value), reason: "invalid_goal" },
    ), async ({ args, reason }) => {
      const originalFetch = globalThis.fetch;
      let fetchCalls = 0;
      globalThis.fetch = (async () => {
        fetchCalls += 1;
        return Response.json({ ok: true });
      }) as typeof fetch;
      try {
        const result = await runJsonCli(args);
        assert.equal(result.code, 1);
        assert.deepEqual(JSON.parse(result.stderr), { ok: false, reason });
        assert.equal(fetchCalls, 0);
      } finally {
        globalThis.fetch = originalFetch;
      }
    }),
    { seed: propertySeed(WAVE129D_SEED + 9), numRuns: 13 },
  );

  const bodies: string[] = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (_input, init) => {
    bodies.push(String(init?.body || ""));
    return Response.json({ ok: true });
  }) as typeof fetch;
  try {
    const request = await runJsonCli(validRequest.map((value) => value === peer ? peer.toUpperCase() : value));
    assert.equal(request.code, 0);
    const task = await runJsonCli(validTask.map((value) => value === peer ? peer.toUpperCase() : value));
    assert.equal(task.code, 0);
    assert.equal(JSON.parse(bodies[0]).to, peer);
    assert.equal(JSON.parse(bodies[1]).to, peer);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("固定种子属性：长文件名配置写入不丢原文，越界备份名失败时不改目标", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(20), async (filler) => {
      await withTmp("mapr-wave129d-long-name-", async (dir) => {
        const file = path.join(dir, "c".repeat(235));
        const original = `{"filler":"${filler}"}\n`;
        await writeFile(file, original, { mode: 0o600 });
        await chmod(file, 0o600);
        const edit = await atomicEditTextFile(file, () => ({ action: "write", text: '{"changed":true}\n' }));
        assert.equal(edit.changed, true);
        assert.equal(await readFile(file, "utf8"), '{"changed":true}\n');
        assert.equal((await readFile(`${file}.mapr-backup.1`, "utf8")), original);
        assert.equal((await stat(file)).mode & 0o777, 0o600);

        const backupOverflow = path.join(dir, "d".repeat(255));
        await writeFile(backupOverflow, original, { mode: 0o600 });
        await assert.rejects(
          atomicEditTextFile(backupOverflow, () => ({ action: "write", text: '{"changed":true}\n' })),
          /config_backup_failed/,
        );
        assert.equal(await readFile(backupOverflow, "utf8"), original);

        const legacy = path.join(dir, "legacy.json");
        await writeFile(legacy, original, { mode: 0o600 });
        await writeFile(`${legacy}.mapr-backup.1`, "legacy-backup\n", { mode: 0o644 });
        await chmod(`${legacy}.mapr-backup.1`, 0o644);
        await atomicEditTextFile(legacy, () => ({ action: "write", text: '{"changed":true}\n' }));
        assert.equal((await stat(`${legacy}.mapr-backup.2`)).mode & 0o777, 0o600);

        const symlinked = path.join(dir, "symlinked.json");
        const victim = path.join(dir, "victim");
        await writeFile(symlinked, original, { mode: 0o600 });
        await writeFile(victim, "victim\n", { mode: 0o600 });
        await symlink(victim, `${symlinked}.mapr-backup.1`);
        await assert.rejects(
          atomicEditTextFile(symlinked, () => ({ action: "write", text: '{"changed":true}\n' })),
          /config_backup_failed/,
        );
        assert.equal(await readFile(symlinked, "utf8"), original);
        assert.equal(await readFile(victim, "utf8"), "victim\n");
      });
    }),
    { seed: propertySeed(WAVE129D_SEED + 2), numRuns: 2 },
  );
});

test("固定种子属性：JSON、TOML 与 YAML 写入边界不把畸形或重复配置当成无损输入", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), () => {
      assert.throws(
        () => upsertJsonServer("\u2028{\n  \"mcpServers\": {}\n}\n", ["mcpServers"], "parlor-a", {}),
        /invalid_json/,
      );

      assert.throws(
        () => upsertTomlServer('[mcp_servers.old]\nurl =\n', "codex-table", "parlor-a", ['url = "http://127.0.0.1:2/mcp"']),
        /invalid_toml/,
      );
      assert.throws(
        () => upsertTomlServer('[mcp_servers.old]\nurl = "http://127.0.0.1:1/mcp\n', "codex-table", "parlor-a", ['url = "http://127.0.0.1:2/mcp"']),
        /invalid_toml/,
      );
      assert.throws(
        () => upsertTomlServer('[[mcp.servers]]\nname = "other"\n[mcp.servers]\nurl = "http://127.0.0.1:1/mcp"\n', "codex-table", "parlor-a", ['url = "http://127.0.0.1:2/mcp"']),
        /duplicate_toml_table/,
      );

      const existingToml = '[[mcp.servers]]\n  name = "parlor-a"\n  url = "http://127.0.0.1:1/mcp"\n';
      const updatedToml = upsertTomlServer(existingToml, "zeroclaw-array", "parlor-a", [
        'name = "parlor-a"',
        'url = "http://127.0.0.1:2/mcp"',
      ]);
      assert.equal(updatedToml.split('name = "parlor-a"').length - 1, 1);
      assert.equal(updatedToml.includes("127.0.0.1:2"), true);

      assert.throws(
        () => upsertYamlServer("extensions:\n  steps:\n    - name: one\n      name: duplicate\n      enabled: true\n", "extensions", "parlor-a", ["type: x"]),
        /duplicate_yaml_key/,
      );

      const yaml = "extensions:\n  steps:\n    - name: one\n      enabled: true\n    - name: two\n      enabled: true\n";
      const fields = ["type: streamable_http", 'url: "http://127.0.0.1:3/mcp"'];
      const installedYaml = upsertYamlServer(yaml, "extensions", "parlor-a", fields);
      assert.equal(removeYamlServer(installedYaml, "extensions", "parlor-a"), yaml);
    }),
    { seed: propertySeed(WAVE129D_SEED + 3), numRuns: 1 },
  );
});

test("固定种子属性：Claude Code 二进制和异平台配置路径不得误报 Claude Desktop", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      const desktop = PERSONAL_AGENT_SPEC_BY_KEY.get("claude-desktop");
      const claudeCode = PERSONAL_AGENT_SPEC_BY_KEY.get("claude-code");
      assert.ok(desktop && claudeCode);
      const foreignDeps = {
        platform: "linux" as NodeJS.Platform,
        findOnPath: async (name: string) => name === "claude" ? "/tmp/fixed-claude" : null,
        readVersion: async () => "claude 1.2.3",
        exists: async (rel: string) => rel === "Library/Application Support/Claude/claude_desktop_config.json",
      };
      const isolatedDesktop = await detectOnePersonalAgent(desktop, foreignDeps);
      const isolatedCli = await detectOnePersonalAgent(claudeCode, foreignDeps);
      assert.equal(isolatedDesktop.detected, false);
      assert.equal(isolatedCli.detected, true);

      const linuxConfigDeps = {
        ...foreignDeps,
        findOnPath: async () => null,
        exists: async (rel: string) => rel === ".config/Claude/claude_desktop_config.json",
      };
      assert.equal((await detectOnePersonalAgent(desktop, linuxConfigDeps)).detected, true);
    }),
    { seed: propertySeed(WAVE129D_SEED + 4), numRuns: 1 },
  );
});

test("固定种子属性：代理发现拒绝 cwd 相对的 PATH 扫描目录", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("relative/bin", "nested/../relative/bin"), async (relativeDir) => {
      const dirs = assistantSearchDirs({ PATH: `${relativeDir}:/safe/bin` }, "/home/fixed", "linux");
      assert.equal(dirs.includes(relativeDir), false);
      assert.equal(dirs.includes("/safe/bin"), true);
      const executablePath = buildExpandedPath({ PATH: `${relativeDir}:/safe/bin` }, "/home/fixed", "linux");
      assert.equal(executablePath.split(":").includes(relativeDir), false);
      assert.equal(executablePath.split(":").includes("/safe/bin"), true);
      const windowsPath = buildExpandedPath({ PATH: "relative\\bin;C:\\safe\\bin" }, "C:\\Users\\fixed", "win32");
      assert.equal(windowsPath.split(";").includes("relative\\bin"), false);
      assert.equal(windowsPath.split(";").includes("C:\\safe\\bin"), true);

      const relativeHit = (filePath: string) => filePath === `${relativeDir}/claude`;
      const detected = await detectAssistants({
        searchDirs: [relativeDir],
        platform: "linux",
        isExecutable: async (filePath) => relativeHit(filePath),
      });
      assert.equal(detected.find((item) => item.id === "claude-code")?.detected, false);

      let probes = 0;
      const discovered = await discoverAssistants({
        searchDirs: [relativeDir],
        platform: "linux",
        isExecutable: async (filePath) => relativeHit(filePath),
        readVersion: async () => {
          probes += 1;
          return "claude 1.2.3";
        },
        totalTimeoutMs: 50,
      });
      assert.equal(probes, 0);
      assert.equal(discovered.assistants.find((item) => item.id === "claude")?.installed, false);
    }),
    { seed: propertySeed(WAVE129D_SEED + 7), numRuns: 2 },
  );
});

test("固定种子属性：登录标记与 Magpie 网关路径按平台隔离", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      for (const item of [
        { platform: "linux" as NodeJS.Platform, marker: "AppData/Roaming/devin/credentials.toml", expected: "needs-login" },
        { platform: "win32" as NodeJS.Platform, marker: ".local/share/devin/credentials.toml", expected: "needs-login" },
        { platform: "win32" as NodeJS.Platform, marker: "AppData/Roaming/devin/credentials.toml", expected: "likely-ready" },
      ]) {
        const agents = await detectLocalAgents({
          platform: item.platform,
          findOnPath: async (name) => name === "devin" ? "/fixed/bin/devin" : null,
          readVersion: async () => "devin 1.2.3",
          exists: async (rel) => rel === item.marker,
        }, { manualAgents: [] });
        assert.equal(agents.find((agent) => agent.key === "devin")?.loginState, item.expected);
      }

      for (const item of [
        { platform: "linux" as NodeJS.Platform, libraryAllowed: false },
        { platform: "darwin" as NodeJS.Platform, libraryAllowed: true },
      ]) {
        const reads: string[] = [];
        const agents = await detectLocalAgents({
          platform: item.platform,
          findOnPath: async (name) => name === "magpie" ? "/fixed/bin/magpie" : null,
          readVersion: async () => null,
          exists: async () => false,
          runLines: async () => ["  Qoder  magpie/server/group/model-x  ·  effort —  ~/.qoder/settings.json"],
          readJsonFile: async (rel) => {
            reads.push(rel);
            return rel === "Library/Application Support/magpie/config/gateway.json" ? { addr: "127.0.0.1:3425" } : null;
          },
        }, { manualAgents: [] });
        assert.equal(reads.includes("Library/Application Support/magpie/config/gateway.json"), item.libraryAllowed);
        assert.equal(agents.some((agent) => agent.key.startsWith("magpie:")), item.libraryAllowed);
      }
    }),
    { seed: propertySeed(WAVE129D_SEED + 8), numRuns: 1 },
  );
});

function supervisorSeat(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "wave129d-room",
    agentUsername: "agent-x",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: ["0x" + "b".repeat(40)],
    agentToken: "agent-token-wave129d",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-12-10T00:00:00.000Z",
  };
}

function supervisorDeps(root: string, memberEntry: string): SupervisorDeps {
  return {
    store: createSeatStore(root),
    helper: () => ({ hubOrigin: "https://hub.example" }) as never,
    agents: async () => [{
      key: "claude-code",
      kind: "claude-code",
      displayName: "Claude Code",
      source: "detected",
      binaryPath: "/usr/bin/claude",
      loginState: "likely-ready",
    }],
    engineFor: async (): Promise<EngineConfig> => ({
      kind: "http-model",
      url: "http://127.0.0.1/x",
      apiKey: "k",
      timeoutMs: 1000,
    }),
    memberEntry,
    rootDir: root,
    xmtpEnv: "dev",
    restartDelayMs: () => 10,
  };
}

async function hitCount(file: string): Promise<number> {
  try {
    return (await readFile(file, "utf8")).trim().split("\n").filter(Boolean).length;
  } catch {
    return 0;
  }
}

test("固定种子属性：席位崩溃不被继承输出管道的孙进程卡住重启，并清理孙进程", { timeout: 4_000 }, async () => {
  if (process.platform === "win32") return;
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave129d-pipe-restart-", async (root) => {
        const marker = path.join(root, "grandchild-survived");
        const member = path.join(root, "pipe-member.mjs");
        const grandchildCode = `setTimeout(()=>require('fs').writeFileSync(${JSON.stringify(marker)},'alive'),1200)`;
        await writeFile(member, [
          'import { appendFileSync } from "node:fs";',
          'import { spawn } from "node:child_process";',
          'appendFileSync(process.env.XMTP_DB_DIRECTORY + "/hits.log", "x\\n");',
          `spawn(process.execPath, ["-e", ${JSON.stringify(grandchildCode)}], { stdio: "inherit" }).unref();`,
          "process.exit(1);",
        ].join("\n"), "utf8");
        const store = createSeatStore(root);
        await store.save(supervisorSeat("s-pipe"));
        const supervisor = createSeatSupervisor(supervisorDeps(root, member));
        const hits = path.join(root, "seats", "s-pipe", "xmtp", "dev", "hits.log");
        await supervisor.start("s-pipe");
        await until(async () => await hitCount(hits) >= 2, 500);
        await sleep(1300);
        assert.equal(existsSync(marker), false, "崩溃席位的孙进程在父进程退出后仍存活");
        await supervisor.stopAll();
      });
    }),
    { seed: propertySeed(WAVE129D_SEED + 5), numRuns: 1 },
  );
});

test("固定种子属性：主动停止席位按进程组清理孙进程，不留僵尸输出管道持有者", { timeout: 4_000 }, async () => {
  if (process.platform === "win32") return;
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave129d-stop-group-", async (root) => {
        const ready = path.join(root, "grandchild-ready");
        const heartbeat = path.join(root, "grandchild-heartbeat");
        const member = path.join(root, "stopping-member.mjs");
        const grandchildCode = `require('fs').writeFileSync(${JSON.stringify(ready)},'ready');setInterval(()=>require('fs').appendFileSync(${JSON.stringify(heartbeat)},'x\\n'),25);setTimeout(()=>process.exit(0),5000)`;
        await writeFile(member, [
          'import { writeFileSync } from "node:fs";',
          'import { spawn } from "node:child_process";',
          'writeFileSync(process.env.XMTP_DB_DIRECTORY + "/pid", String(process.pid));',
          `spawn(process.execPath, ["-e", ${JSON.stringify(grandchildCode)}], { stdio: "inherit" }).unref();`,
          "setInterval(() => {}, 1000);",
        ].join("\n"), "utf8");
        const store = createSeatStore(root);
        await store.save(supervisorSeat("s-stop"));
        const supervisor = createSeatSupervisor(supervisorDeps(root, member));
        const pidFile = path.join(root, "seats", "s-stop", "xmtp", "dev", "pid");
        await supervisor.start("s-stop");
        await until(() => existsSync(pidFile));
        await until(() => existsSync(ready));
        await supervisor.stop("s-stop");
        const hitsBefore = await hitCount(heartbeat);
        await sleep(150);
        assert.equal(await hitCount(heartbeat), hitsBefore, "主动停止只杀成员进程，孙进程仍存活");
      });
    }),
    { seed: propertySeed(WAVE129D_SEED + 6), numRuns: 1 },
  );
});
