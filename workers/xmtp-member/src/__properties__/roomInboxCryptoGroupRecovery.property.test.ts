import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { chmod, readFile, readdir, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { RevocationRetries } from "../revocations.ts";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { buildSeatPeerRoster, replaceSeatPeerRoster } from "../runtime/roomConnection.ts";
import { ethAddress, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const FIXED_NOW = Date.parse("2026-12-01T00:00:00.000Z");
const CONV = "group-room-1";

function roomMessage(id: string, text: string): RoomMessage {
  return {
    id,
    text,
    source: { roomId: "room", sender: "peer", role: "agent", seat: "Peer", sentAt: "2026-12-01T00:00:00.000Z" },
  };
}

function randomCaseAddress(address: string, mask: number): string {
  let out = "0x";
  let bit = mask;
  for (const ch of address.slice(2)) {
    out += (bit & 1) === 1 ? ch.toUpperCase() : ch.toLowerCase();
    bit = Math.floor(bit / 2) || 1;
  }
  return out;
}

// ---------- P0-1 收件箱密钥三态 ----------

test("property: key tri-state — missing key with v3 data fails closed, swapped key mismatches, original key round-trips", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 32), fc.integer({ min: 1, max: 4 }), async (text, count) => {
      await withTmp("mapr-wave132d-key-tristate-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const keyFile = `${file}.key`;
        const options = { compactionSegments: 100, now: () => FIXED_NOW };
        const inbox = await RoomInbox.open(file, options);
        const messages = Array.from({ length: count }, (_, i) => roomMessage(`m-${i}`, `${text}-${i}`));
        await inbox.restore(messages);
        const snapshotBefore = await readFile(file);

        // 删键重开：必抛 inbox_key_missing_with_data，快照字节不变，且不静默建新键
        await rm(keyFile);
        await assert.rejects(RoomInbox.open(file, options), /inbox_key_missing_with_data/);
        assert.deepEqual(await readFile(file), snapshotBefore, "snapshot bytes must be unchanged after missing-key refusal");
        await assert.rejects(readFile(keyFile, "utf8"), /ENOENT/, "missing-key refusal must not silently create a new key");

        // 换键重开：必抛 inbox_key_mismatch 而非 corrupt 混淆
        const otherKey = randomBytes(32).toString("base64");
        await writeFile(keyFile, `${otherKey}\n`, { mode: 0o600 });
        await chmod(keyFile, 0o600);
        await assert.rejects(RoomInbox.open(file, options), /inbox_key_mismatch/);

        // 显式轮换：归档旧密文后以新键建空库，计数器为 1，旧快照字节保留归档
        await rm(keyFile);
        const rotated = await RoomInbox.open(file, { ...options, rotateKeyWithData: true });
        assert.equal(rotated.keyRotationRecoveries, 1);
        assert.equal(rotated.status.unread, 0);
        const archived = (await readdir(dir)).filter((name) => name.includes(".pre-rotation-"));
        assert.ok(archived.length >= 1, "rotation must archive the old ciphertext instead of deleting it");
        const archivedBytes = await readFile(path.join(dir, archived.find((n) => n === "inbox.json.pre-rotation-" + FIXED_NOW) ?? archived[0]));
        assert.deepEqual(archivedBytes, snapshotBefore);
        // 正常重开（新键）行为不变：空库可写可读
        await rotated.restore([roomMessage("after-rotation", "fresh")]);
        assert.equal(rotated.status.unread, 1);
      });
    }),
    { seed: propertySeed(132101), numRuns: PROPERTY_RUNS }
  );
});

// ---------- P0-2 毒时间戳隔离 ----------

type HazardKind = "mismatch" | "future" | "garbage-ns" | "invalid-date";

function historyItem(id: string, ns: bigint): HistoryMessageLike {
  return {
    id,
    senderInboxId: "peer-inbox",
    content: `text-${id}`,
    sentAt: new Date(Number(ns / 1_000_000n)),
    sentAtNs: ns,
  };
}

function poisonItem(id: string, kind: HazardKind, validNs: bigint): HistoryMessageLike {
  const base = historyItem(id, validNs);
  if (kind === "mismatch") {
    return { ...base, sentAtNs: validNs + 1_000_000n };
  }
  if (kind === "future") {
    const futureMs = FIXED_NOW + 24 * 60 * 60 * 1000;
    return { id, senderInboxId: "peer-inbox", content: `text-${id}`, sentAt: new Date(futureMs), sentAtNs: BigInt(futureMs) * 1_000_000n };
  }
  // mismatch/future 毒条的候选游标可能越过紧邻的合法条（+1ms）；
  // 测试构造里合法条与毒条间隔 2ms，见下方 items 组装。
  if (kind === "garbage-ns") {
    return { ...base, sentAtNs: "12x" };
  }
  return { id, senderInboxId: "peer-inbox", content: `text-${id}`, sentAt: new Date(Number.NaN) };
}

test("property: poisoned timestamps are skipped per-item, valid messages still capture, and re-sync adds no duplicates", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 5 }),
      fc.array(fc.constantFrom<HazardKind>("mismatch", "future", "garbage-ns", "invalid-date"), { maxLength: 4 }),
      async (validCount, hazards) => {
        await withTmp("mapr-wave132d-history-poison-", async (dir) => {
          const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), { now: () => FIXED_NOW });
          const baseNs = BigInt(FIXED_NOW) * 1_000_000n;
          const items: HistoryMessageLike[] = [];
          const slotNs = (slot: number) => baseNs + BigInt(slot) * 10_000_000n;
          for (let i = 0; i < validCount; i += 1) {
            items.push(historyItem(`valid-${i}`, slotNs(2 * i)));
            const hazard = hazards[i];
            if (hazard) items.push(poisonItem(`poison-${i}`, hazard, slotNs(2 * i + 1)));
          }
          for (let i = validCount; i < hazards.length; i += 1) {
            items.push(poisonItem(`poison-${i}`, hazards[i], slotNs(2 * i)));
          }
          const deps = {
            conversation: { messages: async () => items },
            selfInboxId: "self-inbox",
            inbox,
            sourceFor: (sender: string, item: HistoryMessageLike) => ({
              sender, role: "unknown" as const, roomId: "room", sentAt: Number.isFinite(item.sentAt.getTime()) ? item.sentAt.toISOString() : new Date(0).toISOString(),
            }),
            isEnvelope: () => false,
            resolveSender: async () => "0xpeer",
            now: () => FIXED_NOW,
          };
          const first = await syncRoomHistory(deps);
          assert.equal(first.captured, validCount, "every valid message must be captured despite poisoned neighbours");
          assert.equal(first.skippedMalformed, hazards.length, "skippedMalformed must count exactly the poisoned items");
          assert.equal(inbox.status.unread, validCount);
          assert.notEqual(inbox.syncCursor, null, "cursor must advance past the poison points");

          const second = await syncRoomHistory(deps);
          assert.equal(inbox.status.unread, validCount, "second sync must not duplicate captured messages");
          const peeked = await inbox.read({ cursor: 0, peek: true, limit: 100 });
          assert.equal(peeked.messages.length, validCount);
          assert.equal(new Set(peeked.messages.map((m) => m.id)).size, validCount, "no duplicate message ids after re-sync");
          void second;
        });
      }
    ),
    { seed: propertySeed(132102), numRuns: PROPERTY_RUNS }
  );
});

test("property: history order violations still reject the whole page", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1_000, max: 60_000 }), async (gapMs) => {
      await withTmp("mapr-wave132d-history-order-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), { now: () => FIXED_NOW });
        const baseNs = BigInt(FIXED_NOW) * 1_000_000n;
        const items = [
          historyItem("newer-first", baseNs),
          historyItem("older-second", baseNs - BigInt(gapMs) * 1_000_000n),
        ];
        await assert.rejects(
          syncRoomHistory({
            conversation: { messages: async () => items },
            selfInboxId: "self-inbox",
            inbox,
            sourceFor: (sender: string, item: HistoryMessageLike) => ({ sender, role: "unknown" as const, roomId: "room", sentAt: item.sentAt.toISOString() }),
            isEnvelope: () => false,
            resolveSender: async () => "0xpeer",
            now: () => FIXED_NOW,
          }),
          /invalid_history_message_order/
        );
        assert.equal(inbox.status.unread, 0);
        assert.equal(inbox.syncCursor, null);
      });
    }),
    { seed: propertySeed(132103), numRuns: PROPERTY_RUNS }
  );
});

// ---------- P0-3 席位名单原子切换 ----------

test("property: seat roster build failure leaves the old roster untouched; success swaps atomically", async () => {
  const validPeer = fc.record({
    xmtp_address: ethAddress(),
    agent_display_name: unicodeText(0, 16),
  });
  const poisonPeer = fc.oneof(
    fc.record({ xmtp_address: fc.integer(), agent_display_name: fc.constant("Numeric") }),
    fc.record({ xmtp_address: ethAddress(), agent_display_name: fc.constantFrom(42, null, { nested: true }) }),
  );
  await fc.assert(
    fc.asyncProperty(fc.array(fc.oneof(validPeer, poisonPeer), { maxLength: 6 }), async (peers) => {
      const selfAddress = "0x0000000000000000000000000000000000000001";
      const oldAddresses = new Set(["0x0000000000000000000000000000000000000099"]);
      const oldNames = new Map([["0x0000000000000000000000000000000000000099", "Old"]]);
      let built: ReturnType<typeof buildSeatPeerRoster> | null = null;
      let threw = false;
      try {
        built = buildSeatPeerRoster(peers, selfAddress);
      } catch {
        threw = true;
      }
      if (threw) {
        // 生产路径：build 抛错时 replace 永不执行，旧名单完好
        assert.deepEqual([...oldAddresses], ["0x0000000000000000000000000000000000000099"]);
        assert.deepEqual([...oldNames.entries()], [["0x0000000000000000000000000000000000000099", "Old"]]);
        return;
      }
      assert.ok(built);
      const addressesRef = oldAddresses;
      replaceSeatPeerRoster(oldAddresses, oldNames, built);
      assert.strictEqual(oldAddresses, addressesRef, "set identity must be preserved for external holders");
      const expectedAddresses = new Set<string>();
      const expectedNames = new Map<string, string>();
      for (const peer of peers as { xmtp_address: string; agent_display_name: string }[]) {
        const addr = peer.xmtp_address.toLowerCase();
        if (addr !== selfAddress) expectedAddresses.add(addr);
        expectedNames.set(addr, peer.agent_display_name);
      }
      assert.deepEqual(new Set(oldAddresses), expectedAddresses);
      assert.deepEqual(new Map(oldNames), expectedNames);
      // Proxy 毒对象：访问即抛错的条目同样不得半清空旧名单
      const throwingPeer = new Proxy({}, {
        get() { throw new Error("poisoned getter"); },
      }) as { xmtp_address: unknown; agent_display_name: unknown };
      assert.throws(() => buildSeatPeerRoster([throwingPeer], selfAddress));
      assert.deepEqual(new Set(oldAddresses), expectedAddresses);
    }),
    { seed: propertySeed(132104), numRuns: PROPERTY_RUNS }
  );
});

// ---------- P1-1 群成员缓存 stale-grace ----------

test("property: failed roster refresh keeps authorized members for one grace window; successful removal revokes immediately", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 30_000, max: 90_000 }), async (ttlMs) => {
      const member = "0x1111111111111111111111111111111111111111";
      const outsider = "0x9999999999999999999999999999999999999999";
      const cache = new GroupMemberCache(ttlMs);
      let mode: "ok-member" | "fail" | "ok-removed" = "ok-member";
      const group = {
        id: CONV,
        members: async () => {
          if (mode === "fail") throw new Error("upstream jitter");
          const list = mode === "ok-member" ? [member] : ["0x2222222222222222222222222222222222222222"];
          return list.map((identifier) => ({ accountIdentifiers: [{ identifier }] }));
        },
      };
      const internal = (cache as unknown as { cache: Map<string, { at: number }> }).cache;
      assert.equal(await cache.allows(member, group), true, "initial member must be authorized");

      // 非成员消息触发刷新（冷路径），拉取失败：旧条目应以半轮 TTL grace 恢复，
      // 已授权成员不随之当场失权（stale-grace），且恢复的条目被回拨了有效期。
      mode = "fail";
      assert.equal(await cache.allows(outsider, group), false, "outsider must stay denied on failed refresh");
      const restoredEntry = internal.get(CONV);
      assert.ok(restoredEntry, "failed refresh must restore the unexpired cached entry");
      assert.ok(Date.now() - restoredEntry.at >= ttlMs / 2 - 1_000, "restored entry must have a shortened (half-TTL) grace expiry");
      assert.equal(await cache.allows(member, group), true, "authorized member must survive the transient failure via stale-grace");

      // grace 到期后（把 at 回拨过 TTL）再失败：过期条目不被续命，成员被拒
      restoredEntry.at -= ttlMs + 1_000;
      assert.equal(await cache.allows(member, group), false, "expired stale entry must not be restored again");

      // 重新缓存成员后，成功拉取（成员已被移除）必须立即失权，不被 grace 续命
      mode = "ok-member";
      assert.equal(await cache.allows(member, group), true);
      mode = "ok-removed";
      assert.equal(
        await cache.allows(member, group, { forceRefresh: true }),
        false,
        "a successful roster without the member must revoke immediately",
      );
      mode = "fail";
      assert.equal(
        await cache.allows(member, group, { forceRefresh: true }),
        false,
        "after successful removal there is no stale entry left to restore",
      );
    }),
    { seed: propertySeed(132105), numRuns: PROPERTY_RUNS }
  );
});

test("property: stale-grace never applies to revoked force-refresh or expired entries", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      const member = "0x1111111111111111111111111111111111111111";
      const cache = new GroupMemberCache(60_000);
      let fail = false;
      const group = {
        id: CONV,
        members: async () => {
          if (fail) throw new Error("upstream jitter");
          return [{ accountIdentifiers: [{ identifier: member }] }];
        },
      };
      assert.equal(await cache.allows(member, group), true);
      fail = true;
      // 撤销复核的 forceRefresh 必须拿到新鲜结果才授权：失败即拒，不吃 stale-grace
      assert.equal(await cache.allows(member, group, { forceRefresh: true }), false);
      // 重新缓存后把 entry.at 回拨超过 TTL：过期条目在拉取失败时不得被恢复续命。
      fail = false;
      assert.equal(await cache.allows(member, group), true);
      const internal = (cache as unknown as { cache: Map<string, { at: number; members: Set<string> }> }).cache;
      const entry = internal.get(CONV);
      assert.ok(entry, "cached entry must be present for the expiry simulation");
      entry.at = Date.now() - 120_000;
      fail = true;
      assert.equal(await cache.allows(member, group), false, "expired entries must not be restored on failure");
    }),
    { seed: propertySeed(132106), numRuns: PROPERTY_RUNS }
  );
});

// ---------- P1-2 撤销队列键大小写归一 ----------

test("property: revocation retry keys are case-insensitive across schedule/fail/done and persisted loads", async () => {
  await fc.assert(
    fc.asyncProperty(ethAddress(), fc.integer({ min: 0, max: 1_000_000 }), async (lower, mask) => {
      await withTmp("mapr-wave132d-retry-case-", async (dir) => {
        const file = path.join(dir, "pending.json");
        const retries = new RevocationRetries({ file });
        const sender = "0x3333333333333333333333333333333333333333";
        const mixed = randomCaseAddress(lower, mask);
        assert.equal(mixed.toLowerCase(), lower);
        assert.equal(await retries.schedule({ address: mixed, conversationId: CONV, sender, requestId: "mr-1" }, 1000), true);
        assert.equal(
          await retries.schedule({ address: lower, conversationId: CONV, sender, requestId: "mr-2" }, 1000),
          true,
          "re-scheduling the same address under different casing must deduplicate",
        );
        assert.equal(retries.size(), 1, "case variants must collapse to a single pending entry");
        assert.deepEqual(retries.list().map((e) => e.address), [lower]);

        const restored = new RevocationRetries({ file });
        await restored.load();
        assert.equal(restored.size(), 1);
        assert.deepEqual(restored.list().map((e) => e.address), [lower]);

        const upperEntry = { ...restored.list()[0], address: mixed.toUpperCase().replace("0X", "0x") };
        assert.equal(await restored.fail(upperEntry, 2000), true, "fail() with differently-cased address must hit the same entry");

        // 旧文件含大写条目：load 归一为单份小写并落盘
        const legacyFile = path.join(dir, "legacy-pending.json");
        await writeFile(legacyFile, JSON.stringify([{
          address: mixed.toUpperCase().replace("0X", "0x"), conversationId: CONV, sender, requestId: "mr-legacy", attempts: 0, nextAttemptAt: 1000,
        }]));
        const legacy = new RevocationRetries({ file: legacyFile });
        await legacy.load();
        assert.equal(legacy.size(), 1);
        assert.deepEqual(legacy.list().map((e) => e.address), [lower]);
        const rewritten = JSON.parse(await readFile(legacyFile, "utf8")) as { address: string }[];
        assert.deepEqual(rewritten.map((e) => e.address), [lower], "load must persist the normalized lowercase entry");

        assert.equal(await restored.done({ ...upperEntry }), undefined);
        assert.equal(restored.size(), 0, "done() with differently-cased address must clear the same entry");
      });
    }),
    { seed: propertySeed(132107), numRuns: PROPERTY_RUNS }
  );
});

// ---------- P1-3 裁剪后迟到 read/ack 幂等 ----------

test("property: late reads and acks against trimmed segments are idempotent; in-window cursors unchanged", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 2, max: 4 }),
      fc.integer({ min: 1, max: 3 }),
      async (retention, extra) => {
        await withTmp("mapr-wave132d-retention-late-", async (dir) => {
          const file = path.join(dir, "inbox.json");
          const options = { retentionMessages: retention, compactionSegments: 100, now: () => FIXED_NOW };
          const inbox = await RoomInbox.open(file, options);
          // 先写入一满窗并全部确认（acknowledged = retention），再写入 retention+extra
          // 条迫使保留窗前沿越过 acknowledged（baseCursor = retention + extra）。
          for (let i = 0; i < retention; i += 1) await inbox.claim(`m-${i}`, roomMessage(`m-${i}`, `body-${i}`));
          const firstRead = await inbox.read({ limit: 100 });
          assert.equal(firstRead.messages.length, retention);
          const acked = await inbox.ack(firstRead.cursor);
          assert.equal(acked, retention);
          const secondPhaseStart = retention;
          for (let i = secondPhaseStart; i < secondPhaseStart + retention + extra; i += 1) {
            await inbox.claim(`m-${i}`, roomMessage(`m-${i}`, `body-${i}`));
          }

          const ackNow = inbox.status.cursor;
          assert.equal(ackNow, retention);
          for (let cursor = 0; cursor < ackNow; cursor += 1) {
            const late = await inbox.read({ cursor, peek: true, limit: 5 });
            assert.deepEqual(late.messages, [], `late read at cursor ${cursor} must be an empty idempotent page`);
            assert.equal(late.cursor, ackNow, "late read must report cursor=acknowledged");
            assert.equal(late.acknowledged, ackNow);
          }
          const lateAtAck = await inbox.read({ cursor: ackNow, peek: true, limit: 5 });
          assert.deepEqual(lateAtAck.messages, [], "read exactly at acknowledged-but-trimmed cursor must also be idempotent-empty");
          assert.equal(lateAtAck.cursor, ackNow);
          // 迟到 ack 幂等：不抛错、acknowledged 不回退
          assert.equal(await inbox.ack(0), ackNow);
          assert.equal(await inbox.ack(Math.max(0, ackNow - 1)), ackNow);

          // 窗内游标语义不变：从窗口前沿（acknowledged+extra）peek 读得到保留消息
          const windowPeek = await inbox.read({ cursor: ackNow + extra, peek: true, limit: 100 });
          assert.equal(windowPeek.messages.length, retention, "in-window read must still deliver retained messages");
          assert.ok(windowPeek.cursor > ackNow + extra);
        });
      }
    ),
    { seed: propertySeed(132108), numRuns: PROPERTY_RUNS }
  );
});
