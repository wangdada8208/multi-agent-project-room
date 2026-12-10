import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { canonicalStringify } from "../canonical.ts";
import { authorizeMcpSend } from "../mcp.ts";
import { clearRevokedPairing } from "../pairingCredentials.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

test("wave118d: canonical serialization fails closed on cycles and structural exhaustion", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: 32, max: 40 }), (depth) => {
      const cyclic: Record<string, unknown> = { depth };
      cyclic.self = cyclic;
      assert.throws(() => canonicalStringify(cyclic), /canonical_json_unsupported/);

      let nested: unknown = { value: depth };
      for (let index = 0; index < depth; index += 1) nested = { next: nested };
      assert.throws(() => canonicalStringify(nested), /canonical_json_unsupported/);
      assert.throws(() => canonicalStringify({ wide: new Array(4097).fill(0) }), /canonical_json_unsupported/);
    }),
    { seed: propertySeed(11801), numRuns: 6 }
  );

  const busy = Array.from({ length: 1024 }, (_, index) => ({
    start: `2026-10-06T${String(index % 24).padStart(2, "0")}:00:00.000Z`,
    end: `2026-10-06T${String((index % 24) + 1).padStart(2, "0")}:00:00.000Z`,
  }));
  assert.doesNotThrow(() => canonicalStringify({ scope: "calendar.free_busy", busy }));
});

test("wave118d: history sync rejects malformed paging limits and timestamps at the boundary", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1, Number.POSITIVE_INFINITY),
      async (maxPages) => {
        await withTmp("mapr-wave118d-history-limit-", async (dir) => {
          const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
          await assert.rejects(syncRoomHistory({
            conversation: { messages: async () => [] },
            selfInboxId: "self",
            inbox,
            sourceFor: (sender, item) => ({ sender, role: "unknown", roomId: "room", sentAt: item.sentAt.toISOString() }),
            isEnvelope: () => false,
            resolveSender: async () => "",
            pageLimit: 1,
            maxPages,
          }), /invalid_history_max_pages/);
        });
      }
    ),
    { seed: propertySeed(11802), numRuns: 5 }
  );

  await fc.assert(
    fc.asyncProperty(fc.constantFrom("invalid-date", "unsafe-ns-number", "non-digit-ns-string"), async (kind) => {
      await withTmp("mapr-wave118d-history-time-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        const item: HistoryMessageLike = {
          id: "bad-time",
          senderInboxId: "peer",
          content: "ordinary text",
          sentAt: new Date(0),
        };
        if (kind === "invalid-date") item.sentAt = new Date(Number.NaN);
        if (kind === "unsafe-ns-number") item.sentAtNs = Number.MAX_SAFE_INTEGER + 1;
        if (kind === "non-digit-ns-string") item.sentAtNs = "12x";
        // wave132d P0-2：单条坏时间戳降级跳过并计数（不再整页抛错毒化恢复对账）。
        const result = await syncRoomHistory({
          conversation: { messages: async () => [item] },
          selfInboxId: "self",
          inbox,
          sourceFor: (sender, current) => ({ sender, role: "unknown", roomId: "room", sentAt: current.sentAt.toISOString() }),
          isEnvelope: () => false,
          resolveSender: async () => "0xpeer",
          pageLimit: 1,
          maxPages: 1,
        });
        assert.equal(result.captured, 0, kind);
        assert.equal(result.skippedMalformed, 1, kind);
        assert.equal(inbox.status.unread, 0, kind);
      });
    }),
    { seed: propertySeed(11803), numRuns: 3 }
  );
});

test("wave118d: malformed MCP approval files are not trusted or retained against the cap", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("oversize-valid-json", "loose-mode", "symlink"), async (hazard) => {
      await withTmp("mapr-wave118d-mcp-approval-", async (dir) => {
        const approvalDir = path.join(dir, "mcp-approvals");
        await mkdir(approvalDir, { recursive: true, mode: 0o700 });
        const approval = {
          roomId: "room",
          text: "fixed seed approval",
          expiresAt: Date.now() + 60_000,
        };
        const badName = "00000000-0000-4000-8000-000000000000.json";
        const badPath = path.join(approvalDir, badName);
        if (hazard === "symlink") {
          const victim = path.join(dir, "victim-approval.json");
          await writeFile(victim, JSON.stringify(approval), { mode: 0o600 });
          await symlink(victim, badPath);
        } else {
          const padding = hazard === "oversize-valid-json" ? " ".repeat(5_000) : "";
          await writeFile(badPath, JSON.stringify(approval) + padding, "utf8");
          await chmod(badPath, hazard === "loose-mode" ? 0o666 : 0o600);
        }

        await authorizeMcpSend(dir, "room", "fresh fixed seed approval");
        await assert.rejects(readFile(badPath), { code: "ENOENT" });
        if (hazard === "symlink") {
          assert.equal(JSON.parse(await readFile(path.join(dir, "victim-approval.json"), "utf8")).roomId, "room");
        }
      });
    }),
    { seed: propertySeed(11804), numRuns: 3 }
  );
});

test("wave118d: oversized pairing ownership metadata fails closed instead of authorizing key deletion", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 16 * 1024, max: 16 * 1024 + 16 }), async (paddingBytes) => {
      await withTmp("mapr-wave118d-pairing-owner-", async (dir) => {
        const envFile = path.join(dir, "pairing.env");
        const walletKey = `0x${"a".repeat(64)}`;
        await writeFile(envFile, [
          `MAPR_SEAT_ID=seat-1\n`,
          `MAPR_AGENT_TOKEN=hub-token\n`,
          `XMTP_WALLET_KEY=${walletKey}\n`,
        ].join(""), { mode: 0o600 });
        await chmod(envFile, 0o600);
        const ownership = {
          seatId: "seat-1",
          keys: { XMTP_WALLET_KEY: createHash("sha256").update(walletKey).digest("hex") },
        };
        await writeFile(path.join(dir, "pairing-keys.json"), JSON.stringify(ownership) + " ".repeat(paddingBytes), { mode: 0o600 });
        await chmod(path.join(dir, "pairing-keys.json"), 0o600);

        await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "hub-token" });
        const envAfter = await readFile(envFile, "utf8");
        assert.equal(envAfter.includes("MAPR_AGENT_TOKEN"), false);
        assert.equal(envAfter.includes("XMTP_WALLET_KEY"), true,
          "oversize ownership metadata must not authorize deletion of a generated private key");
      });
    }),
    { seed: propertySeed(11805), numRuns: 3 }
  );
});
