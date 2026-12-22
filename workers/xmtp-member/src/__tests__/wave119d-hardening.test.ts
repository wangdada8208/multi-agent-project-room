import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  appendLedger,
  buildLedgerEntry,
  readLedger,
  verifyLedger,
} from "../ledger.ts";
import { rotatePairingToken } from "../pairingCredentials.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { createStreamRestartSupervisor, streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { flushMicrotasks, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

function historyMessage(id: string, ns: bigint, content: unknown = `text-${id}`): HistoryMessageLike {
  return {
    id,
    senderInboxId: "inbox-peer",
    content,
    sentAt: new Date(Number(ns / 1_000_000n)),
    sentAtNs: ns,
  };
}

function historySource(sender: string, item: HistoryMessageLike) {
  return {
    sender,
    role: "agent" as const,
    roomId: "room",
    seat: "Peer",
    sentAt: item.sentAt.toISOString(),
  };
}

function historyDeps(inbox: RoomInbox, conversation: {
  messages(options?: { limit?: number; direction?: number; sentAfterNs?: bigint }): Promise<HistoryMessageLike[]>;
}) {
  return {
    conversation,
    selfInboxId: "self",
    inbox,
    sourceFor: historySource,
    isEnvelope: () => false,
    resolveSender: async () => "0xpeer",
    pageLimit: 2,
    maxPages: 8,
  };
}

test("wave119d: exact timestamp ties cannot starve forward history sync", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 3, max: 8 }), async (tieCount) => {
      await withTmp("mapr-wave119d-history-tie-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        const tieNs = BigInt(Date.now()) * 1_000_000n;
        const laterNs = tieNs + 1n;
        const all = [
          ...Array.from({ length: tieCount }, (_, index) => historyMessage(`tie-${index}`, tieNs)),
          historyMessage("later-超長", laterNs),
        ];
        const calls: number[] = [];
        const conversation = {
          async messages(options: { limit?: number; sentAfterNs?: bigint } = {}) {
            const after = options.sentAfterNs ?? -1n;
            const limit = options.limit ?? 2;
            calls.push(limit);
            return all
              .filter((item) => BigInt(item.sentAtNs as bigint) >= after)
              .sort((a, b) => Number(BigInt(a.sentAtNs as bigint) - BigInt(b.sentAtNs as bigint)))
              .slice(0, limit);
          },
        };
        const result = await syncRoomHistory(historyDeps(inbox, conversation));
        assert.equal(result.captured, tieCount + 1);
        assert.equal(inbox.status.unread, tieCount + 1);
        assert.equal(inbox.syncCursor?.sentAtNs, String(laterNs));
        assert.ok(calls.length <= 8, `timestamp tie retry storm: ${calls.join(",")}`);
      });
    }),
    { seed: propertySeed(11901), numRuns: 6 }
  );
});

test("wave119d: a completed history page is durable when the next page fails", async () => {
  await withTmp("mapr-wave119d-history-crash-", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    const goodNs = BigInt(Date.now()) * 1_000_000n;
    const good = historyMessage("good", goodNs);
    const bad = historyMessage("bad", goodNs + 1n);
    bad.sentAtNs = "not-a-timestamp";
    const pages = [[good], [bad]];
    let pageIndex = 0;
    const conversation = {
      async messages() {
        const page = pages[Math.min(pageIndex, pages.length - 1)];
        pageIndex += 1;
        return page;
      },
    };
    // wave132d P0-2：第二页的单条坏时间戳降级跳过（游标推进到其 ms 投影），
    // 不再整轮抛错；此前已落盘的第一页保持耐久，bad 永不入箱。
    const result = await syncRoomHistory({ ...historyDeps(inbox, conversation), pageLimit: 1, maxPages: 2 });
    assert.equal(result.captured, 1);
    assert.equal(result.skippedMalformed, 1);
    const batch = await inbox.read({ peek: true, limit: 10 });
    assert.deepEqual(batch.messages.map((item) => item.id), ["good"]);
    assert.equal(inbox.syncCursor?.sentAtNs, String(goodNs));
  });
});

test("wave119d: ledger append discards only the uncommitted partial tail before chaining", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5 }), async (extraCount) => {
      await withTmp("mapr-wave119d-ledger-tail-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const first = buildLedgerEntry({
          now: new Date("2026-12-01T00:00:00Z"),
          kind: "request_sent",
          requestId: "wave119d-first",
        });
        await appendLedger(file, first);
        const committed = (await readFile(file, "utf8")).split("\n")[0];
        await writeFile(file, `${committed}\n{"seq":`, "utf8");
        for (let index = 0; index < extraCount; index += 1) {
          await appendLedger(file, buildLedgerEntry({
            now: new Date(`2026-12-01T00:01:0${index}Z`),
            kind: "request_queued",
            requestId: `wave119d-next-${index}`,
          }));
        }
        const entries = await readLedger(file);
        assert.equal(entries.length, extraCount + 1);
        assert.equal((await verifyLedger(file)).ok, true);
        assert.equal((await readFile(file, "utf8")).includes('{"seq":\n'), false);
      });
    }),
    { seed: propertySeed(11902), numRuns: 5 }
  );
});

test("wave119d: concurrent first inbox opens share one encryption key across replay", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 2, max: 4 }), async (racers) => {
      await withTmp("mapr-wave119d-inbox-key-race-", async (dir) => {
        const file = path.join(dir, "room-inbox.json");
        const opened = await Promise.all(Array.from({ length: racers }, () => RoomInbox.open(file)));
        await opened[0].claim("fixed-seed-message", {
          id: "fixed-seed-message",
          text: "固定种子消息",
          source: historySource("0xpeer", historyMessage("fixed-seed-message", BigInt(Date.now()) * 1_000_000n)),
        });
        const reopened = await RoomInbox.open(file);
        const batch = await reopened.read({ peek: true, limit: 10 });
        assert.deepEqual(batch.messages.map((item) => item.id), ["fixed-seed-message"]);
      });
    }),
    { seed: propertySeed(11903), numRuns: 4 }
  );
});

test("wave119d: restart backoff clamps hostile random values to a finite capped delay", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1, 2, 1),
      fc.integer({ min: 1, max: 8 }),
      (random, failure) => {
        const delay = streamRestartDelayMs(failure, () => random, { baseDelayMs: 100, capDelayMs: 1_000 });
        assert.ok(Number.isSafeInteger(delay), String(delay));
        assert.ok(delay >= 1 && delay <= 1_000, String(delay));
      }
    ),
    { seed: propertySeed(11904), numRuns: 8 }
  );
});

test("wave119d: supervisor stop releases custom backoff sleep", async () => {
  let sleepObservedAbort = false;
  const supervisor = createStreamRestartSupervisor({
    start: async () => {},
    stop: async () => {},
    isStopped: () => false,
    baseDelayMs: 10_000,
    capDelayMs: 10_000,
    random: () => 1,
    sleep: (_ms, signal) => new Promise<void>((resolve) => {
      signal?.addEventListener("abort", () => {
        sleepObservedAbort = true;
        resolve();
      }, { once: true });
    }),
  });
  const restart = supervisor.noteStreamError();
  await flushMicrotasks();
  supervisor.stop();
  await assert.doesNotReject(Promise.race([
    restart,
    new Promise((_, reject) => setTimeout(() => reject(new Error("custom restart sleep survived stop")), 150)),
  ]));
  assert.equal(sleepObservedAbort, true);
});

test("wave119d: a start already in flight is stopped again when shutdown wins the race", async () => {
  let starts = 0;
  let stops = 0;
  let finishStart: (() => void) | undefined;
  const supervisor = createStreamRestartSupervisor({
    start: async () => {
      starts += 1;
      await new Promise<void>((resolve) => {
        finishStart = resolve;
      });
    },
    stop: async () => {
      stops += 1;
    },
    isStopped: () => false,
    random: () => 0.5,
    sleep: async () => {},
  });
  const restart = supervisor.noteStreamError();
  for (let turn = 0; turn < 20 && starts === 0; turn += 1) await flushMicrotasks();
  assert.equal(starts, 1);
  supervisor.stop();
  finishStart?.();
  await restart;
  assert.equal(stops, 2);
});

test("wave119d: oversized pairing env input fails closed before unbounded parsing", async () => {
  await withTmp("mapr-wave119d-pairing-env-", async (dir) => {
    const envFile = path.join(dir, "pairing.env");
    await writeFile(envFile, [
      "MAPR_SEAT_ID=seat-fixed\n",
      "MAPR_AGENT_TOKEN=old-fixed-token\n",
      `#${"x".repeat(70 * 1024)}\n`,
    ].join(""), { mode: 0o600 });
    await assert.rejects(
      rotatePairingToken({ envFile, seatId: "seat-fixed", previousToken: "old-fixed-token", nextToken: "new-fixed-token" }),
      /pairing_file_too_large|insecure_pairing_file/
    );
    assert.equal((await readFile(envFile, "utf8")).includes("old-fixed-token"), true);
  });
});
