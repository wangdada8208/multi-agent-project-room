import assert from "node:assert/strict";
import { mkdir, readdir, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import { PassThrough } from "node:stream";
import test from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import * as fc from "fast-check";
import { parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { loadCalendar } from "../calendar.ts";
import { loadHubRoomSettings } from "../rulesEngine.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory } from "../roomHistorySync.ts";
import { propertySeed, unicodeText, withTmp } from "../__properties__/propertyTestUtils.ts";

const HISTORY_SEED_OFFSET = 125;

test("固定种子属性：本地 JSON 状态边界拒绝符号链接，不跟随读取机外文件", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 24), async (title) => {
      await withTmp("mapr-wave125d-json-", async (dir) => {
        const outside = path.join(dir, "outside.json");
        const calendarLink = path.join(dir, "calendar.json");
        const settingsLink = path.join(dir, "hub-room-settings.json");
        await writeFile(outside, JSON.stringify([{ start: "2026-01-01T00:00:00Z", end: "2026-01-01T01:00:00Z", title }]), { mode: 0o600 });
        await symlink(outside, calendarLink);
        await assert.rejects(loadCalendar(calendarLink), /insecure|symlink|nofollow/i);

        await writeFile(outside, JSON.stringify({ settings_version: 1 }), { mode: 0o600 });
        await symlink(outside, settingsLink);
        assert.equal(await loadHubRoomSettings(settingsLink), null);
      });
    }),
    { seed: propertySeed(HISTORY_SEED_OFFSET), numRuns: 8 },
  );
});

test("固定种子属性：席位取消后，历史回填不再写本地收件箱", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 32), async (text) => {
      await withTmp("mapr-wave125d-history-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        const controller = new AbortController();
        const sentAtNs = BigInt(Date.now()) * 1_000_000n;
        let calls = 0;
        const deps: Parameters<typeof syncRoomHistory>[0] & { signal?: AbortSignal } = {
          conversation: {
            async messages() {
              calls += 1;
              controller.abort();
              return [{
                id: "late-history",
                senderInboxId: "peer-inbox",
                content: text,
                sentAt: new Date(Number(sentAtNs / 1_000_000n)),
                sentAtNs,
              }];
            },
          },
          selfInboxId: "self-inbox",
          inbox,
          sourceFor: (sender, item) => ({ roomId: "room", sender, role: "agent", sentAt: item.sentAt.toISOString() }),
          isEnvelope: () => false,
          resolveSender: async () => "0xpeer",
          pageLimit: 1,
          maxPages: 1,
          signal: controller.signal,
        };
        await assert.rejects(syncRoomHistory(deps), /abort|cancel/i);
        assert.equal(calls, 1);
        assert.equal(inbox.status.unread, 0);
      });
    }),
    { seed: propertySeed(HISTORY_SEED_OFFSET + 1), numRuns: 8 },
  );
});

type BridgeDeps = NonNullable<Parameters<typeof runBridge>[2]>;
type BridgeAgent = Awaited<ReturnType<NonNullable<BridgeDeps["createAgent"]>>>;

async function until(predicate: () => boolean | Promise<boolean>): Promise<void> {
  const deadline = Date.now() + 4_000;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "等候的桥接行为未发生");
    await sleep(10);
  }
}

test("发件箱读取失败会进入有界退避，不形成高频重试循环", async (t) => {
  await withTmp("mapr-wave125d-bridge-", async (stateDir) => {
    const log: string[] = [];
    const input = new PassThrough();
    const createAgent = async (): Promise<BridgeAgent> => ({
      start: async () => {},
      stop: async () => {},
      syncGroup: async () => true,
      onText: () => {},
      sendText: async () => {},
    });
    const options = parseBridgeArgs(["--state-dir", stateDir, "--poll-ms", "20", "--group", "group-1"], {});
    const run = runBridge(options, { stdout: (line) => log.push(line), stderr: (line) => log.push(line) }, {
      createAgent,
      input,
      outboxRetryBaseDelayMs: 10_000,
      outboxRetryRandom: () => 0,
      outboxReadImpl: async () => { throw new Error("injected read failure"); },
    });
    void run.catch(() => {});
    let stopped = false;
    const stopBridge = async () => {
      if (!stopped && process.listenerCount("SIGTERM")) {
        stopped = true;
        process.emit("SIGTERM");
      }
      await run.catch(() => {});
      input.destroy();
    };
    t.after(stopBridge);

    await until(() => log.some((line) => line.includes("开始收发")));
    const outboxDir = path.join(stateDir, "mailbox", "outbox");
    await mkdir(outboxDir, { recursive: true });
    const unreadable = path.join(outboxDir, "stuck.txt");
    await writeFile(unreadable, "queued outbound", { mode: 0o600 });
    await until(() => log.some((line) => line.includes("读取发件箱失败")));
    log.length = 0;
    await sleep(1_650);
    assert.equal(log.filter((line) => line.includes("读取发件箱失败")).length, 0);
    assert.deepEqual(await readdir(outboxDir), ["stuck.txt"]);
    await stopBridge();
  });
});
