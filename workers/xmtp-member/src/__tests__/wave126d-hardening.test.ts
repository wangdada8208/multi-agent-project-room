import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { resendReceipt, type ConsentActionDeps } from "../consentActions.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { hashPayload } from "../grant.ts";
import { readJsonResponseBounded } from "../hubHttp.ts";
import { handleCreateSeat, type HelperServerDeps } from "../helper/server.ts";
import type { HubClient } from "../helper/hubClient.ts";
import type { SeatStore, SeatSupervisor } from "../helper/seats.ts";
import type { HelperConfig, LocalAgent, SeatGrant, SeatRecord } from "../helper/types.ts";
import { flushMicrotasks, propertySeed, signedActionReceiptOutbox, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE126D_SEED = 12600;
const OWNER = "0x" + "a".repeat(40);

async function queueWithPersistedReceipt(dir: string, requestId: string): Promise<ConsentQueue> {
  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  await queue.load();
  const created = "2026-12-01T00:00:00.000Z";
  const added = await queue.add({
    request_id: requestId,
    requester: OWNER,
    conversation_id: "conversation-fixed",
    scope: "gmail.send",
    purpose: "wave126d fixed seed",
    constraints: { date_from: "", date_to: "" },
    created_at: created,
    kind: "action",
    params: {},
    params_hash: hashPayload({}),
  });
  assert.equal(added, "added");
  assert.ok(await queue.claim(requestId, "approved", new Date(created)));
  const outbox = await signedActionReceiptOutbox({
    requestId,
    requester: OWNER,
    params: {},
    now: new Date(created),
  });
  assert.ok(await queue.transition(requestId, "awaiting_receipt", new Date(created), {
    outbox,
    outbox_at: created,
    result_status: "executed",
  }));
  return queue;
}

test("固定种子属性：离线回执重发在并发调用间去重，同一条回执只上一次网络", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 2, max: 4 }), async (callers) => {
      await withTmp("mapr-wave126d-receipt-", async (dir) => {
        const requestId = "req-wave126d-dedupe";
        const queue = await queueWithPersistedReceipt(dir, requestId);
        const sends: string[] = [];
        let releaseSend!: () => void;
        const sendGate = new Promise<void>((resolve) => { releaseSend = resolve; });
        const deps: ConsentActionDeps = {
          selfAddress: TEST_OWNER_ADDRESS,
          privateKey: TEST_OWNER_KEY,
          queue,
          send: async (_conversationId, text) => {
            sends.push(text);
            await sendGate;
          },
          appendLedger: async () => {},
          now: () => new Date("2026-12-01T00:00:01.000Z"),
        };

        const settled = Promise.all(
          Array.from({ length: callers }, () => resendReceipt(requestId, deps))
        );
        await flushMicrotasks(12);
        releaseSend();
        const results = await settled;

        assert.ok(results.every((result) => result.ok));
        assert.equal(sends.length, 1);
      });
    }),
    { seed: propertySeed(WAVE126D_SEED), numRuns: 4 },
  );
});

test("固定种子属性：离线回执重试元数据在持久化边界拒绝类型混淆", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("1", -1, 1.5, 11), async (badCount) => {
      await withTmp("mapr-wave126d-receipt-meta-", async (dir) => {
        const file = path.join(dir, "consents.json");
        const record = {
          request_id: "req-wave126d-meta",
          requester: OWNER,
          conversation_id: "conversation-fixed",
          scope: "gmail.send",
          purpose: "wave126d fixed seed",
          constraints: { date_from: "2026-12-01", date_to: "2026-12-01" },
          created_at: "2026-12-01T00:00:00.000Z",
          status: "awaiting_receipt",
          kind: "action",
          expires_at: "2026-12-02T00:00:00.000Z",
          outbox: "fixed-persisted-receipt",
          outbox_at: "2026-12-01T00:00:00.000Z",
          resend_count: badCount,
        };
        await import("node:fs/promises").then(({ writeFile }) => writeFile(file, JSON.stringify([record]), { mode: 0o600 }));
        const queue = new ConsentQueue(file);
        await assert.rejects(queue.load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(WAVE126D_SEED + 1), numRuns: 8 },
  );
});

const HELPER_CONFIG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "helper-wave126d",
  helperToken: "helper-token-wave126d",
  deviceName: "wave126d-device",
  ownerUserId: "owner-wave126d",
  ownerDisplayName: "Wave126D",
  manualAgents: [],
};

const CLAUDE: LocalAgent = {
  key: "claude-code",
  kind: "claude-code",
  displayName: "Claude Code",
  source: "detected",
  binaryPath: "/usr/bin/claude",
  loginState: "likely-ready",
};

function seatRecord(over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-fixed",
    agentKey: "claude-code",
    roomId: "room-fixed",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "old-agent-token",
    consolePort: 8791,
    createdAt: "2026-01-01T00:00:00.000Z",
    ...over,
  };
}

function memorySeatStore(initial: SeatRecord[], failSave: boolean): SeatStore & { records: Map<string, SeatRecord> } {
  const records = new Map(initial.map((record) => [record.seatId, record]));
  return {
    records,
    async list() { return [...records.values()]; },
    async get(seatId) { return records.get(seatId) ?? null; },
    async save(seat) {
      if (failSave) throw new Error("disk_full_fixed_seed");
      records.set(seat.seatId, structuredClone(seat));
    },
    async remove(seatId) { records.delete(seatId); },
    async nextFreePort() { return 8791; },
  };
}

function idleSupervisor(stop?: (seatId: string) => Promise<void>): SeatSupervisor {
  return {
    async start() {},
    async stop(seatId) { await stop?.(seatId); },
    async stopAll() {},
    async views() { return []; },
  };
}

function hubForCreate(deleted: string[], grant: (xmtpAddress: string) => SeatGrant): HubClient {
  return {
    async pair() { throw new Error("pair not expected"); },
    async listRooms() { return []; },
    async createSeat(req) { return grant(req.xmtp_address); },
    async getSeat() { return { xmtp_group_id: null, group_status: "pending" }; },
    async refreshAgentToken() { return { agent_token: "next-token" }; },
    async deleteSeat(seatId) { deleted.push(seatId); },
    async heartbeat() { return { revoked: false, seats_to_stop: [] }; },
    async reportActivity() { return { accepted: 0, duplicates: 0 }; },
    async reportCheckpoints() { return { accepted: 0, duplicates: 0 }; },
  };
}

function helperDeps(store: SeatStore, supervisor: SeatSupervisor, hub: HubClient): HelperServerDeps {
  return {
    version: "wave126d-test",
    config: () => HELPER_CONFIG,
    pair: async () => HELPER_CONFIG,
    hub: () => hub,
    agents: async () => [CLAUDE],
    rescan: async () => [CLAUDE],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-12-09T00:00:00.000Z" }),
    store,
    supervisor,
  };
}

function grantFor(): SeatGrant {
  return {
    seat_id: "seat-fixed",
    room_id: "room-fixed",
    room_name: "room",
    agent_user_id: "agent-user",
    agent_username: "agent",
    agent_token: "new-agent-token",
    xmtp_group_id: null,
    allowed_senders: [],
  };
}

test("固定种子属性：既有席位重入座的密钥落盘失败不得补偿删除 Hub 席位", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      const deleted: string[] = [];
      const store = memorySeatStore([seatRecord()], true);
      const hub = hubForCreate(deleted, () => grantFor());
      await assert.rejects(
        handleCreateSeat(helperDeps(store, idleSupervisor(), hub), {
          via: "ticket",
          ticket: "mjt_fixed.ticket",
          agent_key: "claude-code",
        }),
        /disk_full_fixed_seed/,
      );
      assert.deepEqual(deleted, []);
    }),
    { seed: propertySeed(WAVE126D_SEED + 2), numRuns: 1 },
  );
});

test("固定种子属性：多席位陈旧副本清理失败不得撤销已切换的新密钥", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      const deleted: string[] = [];
      let hubAddress = "";
      const previous = seatRecord();
      const stale = seatRecord({ seatId: "seat-stale", xmtpAddress: "0x" + "c".repeat(40) });
      const store = memorySeatStore([previous, stale], false);
      const hub = hubForCreate(deleted, (xmtpAddress) => {
        hubAddress = xmtpAddress;
        return grantFor();
      });
      const supervisor = idleSupervisor(async (seatId) => {
        if (seatId === "seat-stale") throw new Error("stale_stop_fixed_seed_failed");
      });

      await assert.rejects(
        handleCreateSeat(helperDeps(store, supervisor, hub), {
          via: "ticket",
          ticket: "mjt_fixed.ticket",
          agent_key: "claude-code",
        }),
        /stale_stop_fixed_seed_failed/,
      );

      const persisted = await store.get("seat-fixed");
      assert.equal(persisted?.xmtpAddress, hubAddress);
      assert.notEqual(persisted?.xmtpWalletKey, previous.xmtpWalletKey);
      assert.notEqual(persisted?.xmtpDbEncryptionKey, previous.xmtpDbEncryptionKey);
    }),
    { seed: propertySeed(WAVE126D_SEED + 3), numRuns: 1 },
  );
});

test("固定种子属性：连接器共享 JSON 读取在流错误时取消响应体并释放资源", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      let cancelled = false;
      let released = false;
      const reader = {
        async read(): Promise<ReadableStreamReadResult<Uint8Array>> {
          throw new Error("fixed_stream_abort");
        },
        async cancel() {
          cancelled = true;
        },
        releaseLock() {
          released = true;
        },
      };
      const body = { getReader: () => reader };
      const response = { headers: new Headers(), body } as unknown as Response;
      await assert.rejects(readJsonResponseBounded(response), /fixed_stream_abort/);
      assert.equal(cancelled, true);
      assert.equal(released, true);
    }),
    { seed: propertySeed(WAVE126D_SEED + 4), numRuns: 1 },
  );
});
