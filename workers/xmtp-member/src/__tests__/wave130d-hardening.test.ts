import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { chmod, mkdir, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { AccountStore } from "../accounts.ts";
import { expireDue } from "../consentActions.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { bwrapWrap, codexEngine, minimalEnv, type CliRun } from "../engines/cliEngines.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { normalizePolicy } from "../policy.ts";
import { acquirePairingEnvLock } from "../pairingCredentials.ts";
import { TriggerEngine, TriggerStore, type TriggerConfig } from "../triggers.ts";
import {
  containsHeartbeatSecretLikeText,
  sanitizeWorkstreamArtifactRef,
} from "../workstreamHeartbeat.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE130D_SEED = 13000;
const TRIGGER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
const SELF = privateKeyToAccount(TRIGGER_KEY).address.toLowerCase();
const FIXED_NOW = new Date("2026-12-12T12:00:00.000Z");

function mountPairs(argv: readonly string[], flag: string): [string, string][] {
  const pairs: [string, string][] = [];
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === flag) pairs.push([argv[index + 1], argv[index + 2]]);
  }
  return pairs;
}

async function makeToolchain(dir: string): Promise<{ binary: string; vendor: string }> {
  const toolRoot = path.join(dir, "toolpkg");
  const binDir = path.join(toolRoot, "bin");
  const vendor = path.join(toolRoot, "vendor");
  await mkdir(binDir, { recursive: true });
  await mkdir(vendor, { recursive: true });
  const binary = path.join(binDir, "codex");
  await writeFile(binary, "#!/bin/sh\n", { mode: 0o700 });
  await writeFile(path.join(vendor, "apply_patch"), "helper\n", { mode: 0o700 });
  return { binary, vendor };
}

test("固定种子属性：CLI 子进程 PATH 白名单在 POSIX 与 Windows 形状下都不接受相对目录", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(8), async (suffix) => {
      const posixEnv = minimalEnv(
        { PATH: `relative-${suffix}:/safe-${suffix}`, HOME: "" },
        `relative-tools-${suffix}/codex`,
        "linux"
      );
      const posixParts = (posixEnv.PATH ?? "").split(":").filter(Boolean);
      assert.equal(posixParts.every((part) => path.posix.isAbsolute(part)), true);
      assert.equal(posixParts.some((part) => part.startsWith(`relative-${suffix}`)), false);
      assert.equal(posixParts.some((part) => part.startsWith(`relative-tools-${suffix}`)), false);

      const windowsEnv = minimalEnv(
        { PATH: `relative\\bin-${suffix};C:\\safe-${suffix}\\bin` },
        `relative-tools-${suffix}\\codex.cmd`,
        "win32"
      );
      const windowsParts = (windowsEnv.PATH ?? "").split(";").filter(Boolean);
      assert.ok(windowsParts.length > 0);
      assert.equal(windowsParts.every((part) => path.win32.isAbsolute(part)), true);
      assert.equal(windowsParts.some((part) => part.startsWith("relative\\")), false);
      assert.equal(windowsParts.some((part) => part.startsWith(`relative-tools-${suffix}`)), false);
    }),
    { seed: propertySeed(WAVE130D_SEED), numRuns: 8 }
  );
});

test("固定种子属性：bwrap 只补挂工具链或官方 vendor 边界内的 arg0 辅助目录，不放大可写 CODEX_HOME 的软链", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(6), async (suffix) => {
      await withTmp("mapr-wave130d-arg0-", async (dir) => {
        const { binary } = await makeToolchain(dir);
        const home = path.join(dir, "home");
        const codexHome = path.join(home, ".codex");
        const argDir = path.join(codexHome, "tmp", "arg0", `codex-arg0${suffix}`);
        const outside = path.join(dir, `outside-${suffix}`);
        const vendor = path.join(dir, "runtime", "node_modules", "@openai", "codex-linux-x64", "vendor", "x86_64-unknown-linux-musl", "bin");
        const sandboxDir = path.join(dir, "sandbox");
        await mkdir(argDir, { recursive: true });
        await mkdir(outside, { recursive: true });
        await mkdir(vendor, { recursive: true });
        await mkdir(sandboxDir, { recursive: true });
        await writeFile(path.join(outside, "apply_patch"), "outside helper\n");
        await writeFile(path.join(vendor, "apply_patch"), "vendor helper\n", { mode: 0o700 });
        await symlink(path.join(outside, "apply_patch"), path.join(argDir, "outside_helper"), "file");
        await symlink(path.join(vendor, "apply_patch"), path.join(argDir, "vendor_helper"), "file");

        const argv = bwrapWrap([binary], {
          bwrapPath: "/usr/bin/bwrap",
          binaryPath: binary,
          homeDir: home,
          sandboxDir,
          codexHome,
        });
        const roPairs = mountPairs(argv, "--ro-bind");
        assert.equal(roPairs.some(([source]) => source === outside), false, "可写 CODEX_HOME 里的随意外部目录不得被挂回");
        assert.equal(roPairs.some(([source]) => source === vendor), true, "官方 codex vendor 辅助目录仍必须可用");
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 1), numRuns: 4 }
  );
});

test("固定种子属性：bwrap 同时遮住家目录软链路径与真实目标", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(6), async (suffix) => {
      await withTmp("mapr-wave130d-home-realpath-", async (dir) => {
        const { binary } = await makeToolchain(dir);
        const realHome = path.join(dir, `real-home-${suffix}`);
        const linkHome = path.join(dir, `link-home-${suffix}`);
        const sandboxDir = path.join(dir, "sandbox");
        await mkdir(realHome, { recursive: true });
        await mkdir(sandboxDir, { recursive: true });
        await symlink(realHome, linkHome, "dir");

        const argv = bwrapWrap([binary], {
          bwrapPath: "/usr/bin/bwrap",
          binaryPath: binary,
          homeDir: linkHome,
          sandboxDir,
          codexHome: null,
        });
        const tmpfsTargets = argv.flatMap((value, index) => value === "--tmpfs" ? [argv[index + 1]] : []);
        assert.equal(tmpfsTargets.includes(linkHome), true, "软链路径本身仍要遮住");
        assert.equal(tmpfsTargets.includes(realHome), true, "真实家目录目标也必须遮住，否则可经原路径绕过");
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 2), numRuns: 4 }
  );
});

test("固定种子属性：Linux codex 在 HOME 缺失时仍遮住系统真实家目录", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(6), async (suffix) => {
      await withTmp("mapr-wave130d-codex-home-fallback-", async (dir) => {
        const hostHome = path.join(dir, `host-home-${suffix}`);
        const sandboxDir = path.join(dir, "sandbox");
        await mkdir(path.join(hostHome, ".codex"), { recursive: true });
        await mkdir(sandboxDir, { recursive: true });
        let seenArgv: string[] = [];
        const engine = codexEngine(
          {
            kind: "codex",
            binaryPath: "/bin/echo",
            sandboxDir,
            timeoutMs: 5_000,
          },
          {
            platform: "linux",
            findBwrapImpl: () => "/usr/bin/bwrap",
            env: { PATH: "/usr/bin:/bin" },
            hostHomeDir: hostHome,
            runCliImpl: async (run: CliRun) => {
              seenArgv = [...run.argv];
              const outputIndex = run.argv.indexOf("-o");
              assert.ok(outputIndex > 0);
              await writeFile(run.argv[outputIndex + 1], "fixed reply\n", "utf8");
              return { code: 0, stdout: "", stderr: "", truncated: false };
            },
          }
        );
        assert.equal(await engine.reply({ prompt: "fixed", signal: AbortSignal.timeout(1_000) }), "fixed reply");
        const tmpfsTargets = seenArgv.flatMap((value, index) => value === "--tmpfs" ? [seenArgv[index + 1]] : []);
        assert.equal(tmpfsTargets.includes(hostHome), true, "HOME 缺失时不得把系统真实家目录留在只读根文件系统里");
        const writablePairs = mountPairs(seenArgv, "--bind");
        assert.equal(writablePairs.some(([source]) => source === path.join(hostHome, ".codex")), true, "系统家目录里的 CODEX_HOME 仍应按既有行为可写");
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 8), numRuns: 4 }
  );
});

test("固定种子属性：触发器首轮基线落盘失败不会在下一轮把存量邮件当成新事件", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (oldCount) => {
      await withTmp("mapr-wave130d-trigger-baseline-", async (dir) => {
        const credDir = path.join(dir, "credentials");
        await mkdir(credDir, { recursive: true });
        const credFile = path.join(credDir, "work.json");
        await writeFile(credFile, JSON.stringify({ access_token: "tok-work" }), { mode: 0o600 });
        await chmod(credFile, 0o600);

        const accounts = new AccountStore(path.join(dir, "accounts.json"));
        await accounts.load();
        await accounts.add({ id: "work-mail", service: "gmail", label: "工作邮箱", cred_path: "work.json" });
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const triggers = new TriggerStore(path.join(dir, "triggers.json"));
        const oldIds = Array.from({ length: oldCount }, (_, index) => `old-${index}`);
        const fetchImpl = (async (url: any) => {
          const value = String(url);
          if (/messages\/[^/?]+\?format=metadata/.test(value)) {
            const id = decodeURIComponent(value.match(/messages\/([^/?]+)/)![1]);
            return Response.json({ id, historyId: `hist-${id}` });
          }
          if (value.includes("/messages?")) return Response.json({ messages: oldIds.map((id) => ({ id })) });
          if (value.includes("/history?")) return Response.json({ history: [], historyId: "H-empty" });
          return Response.json({});
        }) as typeof fetch;
        const engine = new TriggerEngine({
          store: triggers,
          accounts,
          credDir,
          selfAddress: SELF,
          policy: normalizePolicy({ allow: {}, rules: {} }),
          queue,
          appendLedger: async () => {},
          approve: async () => ({ ok: false, reason: "not_pending" }),
          fetchImpl,
          now: () => FIXED_NOW,
        });
        const config: TriggerConfig = {
          id: "invoice-watch",
          enabled: true,
          account_id: "work-mail",
          query: "label:invoice",
          action: "gmail.send",
          action_params_template: { to: ["owner@example.com"] },
          max_per_hour: 5,
          poll_interval_ms: 60_000,
        };
        await triggers.add(config);

        const durableUpdate = triggers.updateState.bind(triggers);
        let failBaselineCommit = true;
        triggers.updateState = async (id, patch) => {
          if (failBaselineCommit) {
            failBaselineCommit = false;
            throw new Error("fixed durable write failure");
          }
          return durableUpdate(id, patch);
        };
        const first = await engine.pollDue();
        assert.equal(first.failures, 1);
        await durableUpdate(config.id, { next_poll_at: undefined });

        const second = await engine.pollDue();
        assert.equal(second.candidates, 0, "首轮基线没有成功落盘时必须重新建基线，不得把存量邮件当新事件");
        assert.equal(queue.list().length, 0);
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 3), numRuns: 3 }
  );
});

test("固定种子属性：审批过期清理不被单条账本失败卡住，后续条目仍会被处理", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave130d-consent-expiry-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const created = new Date(FIXED_NOW.getTime() - 20 * 60_000).toISOString();
        const expired = new Date(FIXED_NOW.getTime() - 1_000).toISOString();
        for (const id of ["expired-a", "expired-b"]) {
          const added = await queue.add({
            request_id: id,
            requester: "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
            conversation_id: "",
            scope: "calendar.free_busy",
            purpose: "fixed expiry cleanup",
            constraints: { date_from: "", date_to: "" },
            created_at: created,
            expires_at: expired,
          });
          assert.equal(added, "added");
        }
        let ledgerCalls = 0;
        const expiredCount = await expireDue({
          selfAddress: SELF,
          privateKey: TRIGGER_KEY,
          queue,
          send: async () => {},
          appendLedger: async () => {
            ledgerCalls += 1;
            if (ledgerCalls === 1) throw new Error("fixed ledger failure");
          },
          now: () => FIXED_NOW,
        });
        assert.equal(expiredCount, 2, "账本失败不否定已经 durable 落盘的过期状态");
        assert.equal(queue.get("expired-a")?.status, "expired");
        assert.equal(queue.get("expired-b")?.status, "expired", "第一条账本失败不得让第二条永远留在待批状态");
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 4), numRuns: 1 }
  );
});

test("固定种子属性：裸 256 位十六进制密钥材料不能借 artifact id 进入工作流心跳", async () => {
  const lowercaseHex64 = fc.array(fc.constantFrom(..."abcdef0123456789"), { minLength: 64, maxLength: 64 }).map((chars) => chars.join(""));
  await fc.assert(
    fc.asyncProperty(lowercaseHex64, (keyMaterial) => {
      assert.equal(containsHeartbeatSecretLikeText(keyMaterial), true, "裸 secp256k1/哈希长度密钥材料必须按秘密处理");
      assert.equal(
        sanitizeWorkstreamArtifactRef({ kind: "encrypted_attachment", id: keyMaterial, label: "x" }),
        null,
        "秘密形状的 artifact id 必须整体省略，不得截断泄露"
      );
    }),
    { seed: propertySeed(WAVE130D_SEED + 5), numRuns: 12 }
  );
});

test("固定种子属性：时钟回拨不会让同阶段工作流心跳重复轰炸 Hub", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5_000 }), async (backwardsMs) => {
      let clock = 1_000_000;
      let posts = 0;
      const reporter = createWorkstreamHeartbeatReporter({
        credentials: () => ({ hubOrigin: "http://hub.invalid", helperToken: "helper-token" }),
        fetchImpl: (async () => {
          posts += 1;
          return Response.json({});
        }) as typeof fetch,
        now: () => clock,
        debounceMs: 0,
        samePhaseMs: 12_000,
        timeoutMs: 50,
        scheduleTimer: (callback, ms) => {
          if (ms <= 5_000) queueMicrotask(callback);
          return () => {};
        },
      });
      try {
        const target = { roomId: "room-fixed", seatId: "seat-fixed" };
        await reporter.report(target, { kind: "assistant_started" });
        await reporter.flush();
        assert.equal(posts, 1);
        clock -= backwardsMs;
        await reporter.report(target, { kind: "assistant_started" });
        await reporter.flush();
        assert.equal(posts, 1, "时钟回拨不得绕过同阶段节流");
      } finally {
        reporter.stop();
      }
    }),
    { seed: propertySeed(WAVE130D_SEED + 6), numRuns: 8 }
  );
});

test("固定种子属性：配对轮换锁用随机拥有者令牌识别，不能只看设备号与 inode", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(8), async (suffix) => {
      await withTmp("mapr-wave130d-pairing-lock-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, `FIXED=${suffix}\n`, { mode: 0o600 });
        const release = await acquirePairingEnvLock(envFile);
        const lockFile = `${envFile}.rotate-lock`;
        const ownedToken = (await readFile(lockFile, "utf8")).trim();
        assert.match(ownedToken, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);

        const foreignToken = `00000000-0000-4000-8000-${`${suffix}0000`.slice(0, 12)}`;
        await writeFile(lockFile, `${foreignToken}\n`, { mode: 0o600 });
        await release();
        assert.equal(existsSync(lockFile), true, "同一 inode 上的外来内容不得被当成自己的锁删除");
      });
    }),
    { seed: propertySeed(WAVE130D_SEED + 7), numRuns: 3 }
  );
});
