import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import * as fc from "fast-check";
import { readOpenedOutboxTextBounded } from "../bot-bridge.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { verifyLedger } from "../ledger.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { createStreamRestartSupervisor } from "../runtime/streamRestart.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE131D_SEED = 13100;

test("固定种子属性：发件箱重试闸门在时钟回拨与坏时钟下保持单调且延迟有界", async () => {
  const inputArb = fc.record({
    suffix: hexText(6),
    failures: fc.integer({ min: 1, max: 40 }),
    regressionMs: fc.integer({ min: 1, max: 120_000 }),
    jitter: fc.double({ min: 0, max: 0.999999, noNaN: true }),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      let now = 100_000 + input.failures;
      const policy = new OutboxRetryPolicy({ now: () => now, random: () => input.jitter, baseDelayMs: 1_000, capDelayMs: 30_000 });
      for (let index = 0; index < input.failures; index += 1) {
        policy.failure();
        assert.equal(Number.isFinite(policy.nextRetryAt()), true, "retryAt 必须是有限数");
        assert.ok(policy.nextRetryAt() - now <= 30_000, "延迟不得超过上限");
        now = policy.nextRetryAt();
      }
      const retryAt = policy.nextRetryAt();
      now = retryAt;
      assert.equal(policy.canRun(), true, "到达重试时刻后立即可跑");
      now = Math.max(0, now - input.regressionMs);
      assert.equal(Number.isFinite(policy.nextRetryAt()), true);
      assert.equal(policy.nextRetryAt(), retryAt, "时钟回拨不得改动已排定的重试时刻");
      assert.equal(policy.canRun(), true, "单调高水位时钟在回拨后仍保持已到期状态");
      policy.success();
      assert.equal(policy.canRun(), true, "成功清零后立即可跑");
      const broken = new OutboxRetryPolicy({ now: () => Number.NaN, random: () => input.jitter, baseDelayMs: 1_000, capDelayMs: 30_000 });
      broken.failure();
      assert.equal(Number.isFinite(broken.nextRetryAt()), true, "NaN 时钟不得产生 NaN retryAt");
      assert.ok(broken.nextRetryAt() > 0);
      assert.equal(broken.canRun(), false, "坏时钟下不得立即重试");
      void input.suffix;
    }),
    { seed: propertySeed(WAVE131D_SEED), numRuns: 16 }
  );
});

test("固定种子属性：流重启监督在 sleep 拒绝与观察回调抛错时仍收口而不逃逸", async () => {
  const inputArb = fc.record({
    sleepThrows: fc.boolean(),
    stopThrows: fc.boolean(),
    callbackThrows: fc.boolean(),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      let starts = 0;
      let stops = 0;
      const supervisor = createStreamRestartSupervisor({
        start: async () => { starts += 1; },
        stop: async () => {
          stops += 1;
          // stop 替身只在首次调用抛错：监督器既有语义会对持续停止失败无限退避重试，测试不得用恒抛替身。
          if (input.stopThrows && stops === 1) throw new Error("stop failed");
        },
        isStopped: () => false,
        baseDelayMs: 1,
        capDelayMs: 2,
        random: () => 0.5,
        sleep: input.sleepThrows
          ? async () => { throw new Error("sleep aborted"); }
          : undefined,
        onStopFailure: input.callbackThrows ? () => { throw new Error("callback boom"); } : undefined,
      });
      await supervisor.noteStreamError();
      supervisor.stop();
      if (!input.stopThrows) {
        assert.equal(starts, 1, "停止成功时必须恰好启动一次");
      } else if (input.callbackThrows) {
        assert.equal(starts, 1, "回调抛错被隔离后仍在退避重试后启动一次");
        assert.ok(stops >= 1, "停止失败必须被观察");
      } else {
        assert.equal(starts, 1, "停止先失败后成功时必须在退避重试后启动一次");
        assert.ok(stops >= 2, "停止失败必须被观察并触发退避重试");
      }
    }),
    { seed: propertySeed(WAVE131D_SEED + 1), numRuns: 12 }
  );
});

test("固定种子属性：有界状态读在 fstat.size 与真实内容不一致时不返回残缺前缀", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 256, max: 4096 }), async (maxBytes) => {
      const text = await readStateFileNoFollow("/proc/version", "wave131d-probe", maxBytes);
      assert.notEqual(text, null, "size=0 的类文件系统文件必须可读");
      assert.equal(text!.startsWith("Linux version "), true, "不得返回空或残缺内容冒充完整读取");
      assert.ok(Buffer.byteLength(text!, "utf8") <= maxBytes);
    }),
    { seed: propertySeed(WAVE131D_SEED + 2), numRuns: 6 }
  );
});

test("固定种子属性：发件箱已开句柄在读阶段抛错时仍被关闭", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 6 }), async (attempt) => {
      let closed = false;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async () => { throw new Error(`read boom ${attempt}`); },
        close: async () => { closed = true; },
      };
      await assert.rejects(readOpenedOutboxTextBounded(handle, 1024), /read boom/);
      assert.equal(closed, true, "读失败也必须经 finally 关闭句柄，防 fd 泄漏");
    }),
    { seed: propertySeed(WAVE131D_SEED + 3), numRuns: 6 }
  );
});

test("固定种子属性：有界 JSONL 压缩后文件有界且尾部记录完整可解析", async () => {
  const inputArb = fc.record({
    maxBytes: fc.integer({ min: 80, max: 400 }),
    oversizedPad: fc.integer({ min: 500, max: 900 }),
    recordCount: fc.integer({ min: 2, max: 5 }),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      await withTmp("mapr-wave131d-jsonl-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        // 与既有属性测试一致的语义：单条超限记录追加后触发压缩，装不下的尾部被整表淘汰，
        // 文件必须回到字节预算内且每行都是完整可解析的 JSON（禁止半截残片）。
        await appendJsonLineBounded(file, { big: "x".repeat(input.oversizedPad) }, { maxLines: 1, maxBytes: input.maxBytes });
        const afterOversized = await readFile(file, "utf8");
        assert.ok(Buffer.byteLength(afterOversized, "utf8") <= input.maxBytes, "压缩后文件必须回到字节预算内");
        for (const line of afterOversized.trim().split("\n").filter(Boolean)) JSON.parse(line);
        const small = { pad: "a".repeat(24) };
        for (let index = 0; index < input.recordCount; index += 1) {
          await appendJsonLineBounded(file, { ...small, index }, { maxLines: 100, maxBytes: input.maxBytes });
        }
        const content = await readFile(file, "utf8");
        const lines = content.trim().split("\n").filter(Boolean);
        assert.ok(lines.length >= 1, "压缩后至少保留最新记录");
        assert.equal(lines[lines.length - 1].includes(`"index":${input.recordCount - 1}`), true, "最新记录不得被压缩丢弃");
        for (const line of lines) JSON.parse(line);
      });
    }),
    { seed: propertySeed(WAVE131D_SEED + 4), numRuns: 10 }
  );
});

test("固定种子属性：两进程并发追加账本形成单一验证通过的链", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 6, max: 15 }), async (perProcess) => {
      await withTmp("mapr-wave131d-ledger-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const srcDir = path.dirname(fileURLToPath(import.meta.url));
        const ledgerModule = path.join(srcDir, "..", "ledger.ts");
        const childFile = path.join(dir, "child.mts");
        await writeFile(childFile, [
          `const { appendLedger, buildLedgerEntry } = await import(${JSON.stringify(ledgerModule)});`,
          `for (let i = 0; i < ${perProcess}; i += 1) {`,
          `  await appendLedger(${JSON.stringify(file)}, buildLedgerEntry({ now: new Date(), kind: "request_sent", requestId: "wave131d-" + i }));`,
          `}`,
          "",
        ].join("\n"), "utf8");
        const run = () => new Promise<void>((resolve, reject) => {
          const child = spawn(process.execPath, ["--experimental-strip-types", childFile], { stdio: ["ignore", "pipe", "pipe"] });
          let stderr = "";
          child.stderr.on("data", (chunk: Buffer) => { stderr += chunk.toString("utf8"); });
          child.on("error", reject);
          child.on("exit", (code) => code === 0 ? resolve() : reject(new Error(`child exit ${code}: ${stderr.slice(0, 400)}`)));
        });
        await Promise.all([run(), run()]);
        const result = await verifyLedger(file);
        assert.equal(result.ok, true, `跨进程链必须验证通过（issues=${result.issues.map((issue) => issue.code).join(",")}）`);
        assert.equal(result.chained_entries, perProcess * 2);
      });
    }),
    { seed: propertySeed(WAVE131D_SEED + 5), numRuns: 3 }
  );
});
