import assert from "node:assert/strict";
import { appendFile, mkdir, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { checkpointFromVerification, signLedgerCheckpoint } from "../activity.ts";
import { loadOrCreateIdentity } from "../bot-bridge.ts";
import {
  dedupeSearchDirs,
  detectAssistants,
  executableNames,
  MAX_ASSISTANT_SEARCH_DIRS,
} from "../helper/detectedAssistants.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import type { SeatRecord } from "../helper/types.ts";
import { appendLedger, buildLedgerEntry, verifyLedger } from "../ledger.ts";
import { buildOwnerNote, type OwnerNote } from "../ownerNote.ts";
import { handleOwnerNotes, readOwnerNotesFile } from "../ownerNotesHttp.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { propertySeed, withTmp } from "./propertyTestUtils.ts";

const runs = (offset: number, numRuns = 3) => ({ seed: propertySeed(177000 + offset), numRuns });
const keyA = `0x${"11".repeat(32)}` as const;
const keyB = `0x${"22".repeat(32)}` as const;
const peer = "0x1111111111111111111111111111111111111111";
const baseMs = 1_700_000_000_000;

function historyMessage(id: string, offset: number, content?: unknown): HistoryMessageLike {
  const ms = baseMs + offset;
  return {
    id,
    senderInboxId: "inbox-peer",
    content: content ?? `text-${id}`,
    sentAt: new Date(ms),
    sentAtNs: BigInt(ms) * 1_000_000n,
  };
}

function historySource(sender: string, item: HistoryMessageLike) {
  return { sender, role: "agent" as const, roomId: "room-1", sentAt: item.sentAt.toISOString() };
}

async function openHistoryInbox(dir: string): Promise<RoomInbox> {
  return RoomInbox.open(path.join(dir, "inbox.json"), { now: () => baseMs + 60_000 });
}

async function syncHistory(dir: string, inbox: RoomInbox, items: HistoryMessageLike[]) {
  return syncRoomHistory({
    conversation: {
      async messages(options) {
        const after = typeof options?.sentAfterNs === "bigint" ? options.sentAfterNs : -1n;
        return items.filter((item) => {
          try {
            return BigInt(item.sentAtNs as bigint) >= after;
          } catch {
            return true;
          }
        });
      },
    },
    selfInboxId: "self-inbox",
    inbox,
    sourceFor: historySource,
    isEnvelope: () => false,
    resolveSender: async () => peer,
    pageLimit: 10,
    maxPages: 4,
    now: () => baseMs + 60_000,
  });
}

function addressForKey(key: string): string {
  try {
    return privateKeyToAccount(key as `0x${string}`).address.toLowerCase();
  } catch {
    return "0x0000000000000000000000000000000000000000";
  }
}

function seatRecord(seatId: string, roomId: string, key: string = keyA): SeatRecord {
  return {
    seatId,
    agentKey: "codex",
    roomId,
    roomName: "Room",
    agentUsername: "agent",
    xmtpWalletKey: key,
    xmtpDbEncryptionKey: `0x${"33".repeat(32)}`,
    xmtpAddress: addressForKey(key),
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: new Date(0).toISOString(),
  };
}

function hubCapture() {
  const activity: any[][] = [];
  const checkpoints: any[][] = [];
  return {
    activity,
    checkpoints,
    client: {
      reportActivity: async (events: any[]) => {
        activity.push(events);
        return { accepted: events.length, duplicates: 0 };
      },
      reportCheckpoints: async (items: any[]) => {
        checkpoints.push(items);
        return { accepted: items.length, duplicates: 0 };
      },
    },
  };
}

function freshProgress() {
  return { checkpointSeq: new Map<string, number>(), activitySeq: new Map<string, number>() };
}

async function seatStateDir(root: string, seatId: string): Promise<string> {
  const stateDir = path.join(root, "seats", seatId, "state");
  await mkdir(stateDir, { recursive: true });
  return stateDir;
}

async function writeCheckpointForLedger(root: string, seatId: string, roomId: string, key: `0x${string}`, signingKey = key): Promise<void> {
  const stateDir = await seatStateDir(root, seatId);
  const ledgerFile = path.join(stateDir, "ledger.jsonl");
  const verification = await verifyLedger(ledgerFile, { baseSigner: privateKeyToAccount(key).address.toLowerCase() });
  const checkpoint = await signLedgerCheckpoint(
    checkpointFromVerification(verification, { room_id: roomId, stream_id: privateKeyToAccount(key).address.toLowerCase() }),
    signingKey,
  );
  await writeFile(path.join(stateDir, "ledger-checkpoint.json"), JSON.stringify(checkpoint), { mode: 0o600 });
}

function validOwnerNote(index: number): OwnerNote {
  return { self_name: `Codex-${index}`, turns_seen: index, action: "sent", block_reason: null };
}

const invalidPathExts: Array<[string, string]> = [
  ["missing leading dot", "exe"],
  ["forward-slash traversal", "/../outside"],
  ["backslash traversal", "\\..\\outside"],
  ["embedded relative segment", ".e/../outside"],
  ["control character", ".e\nx"],
  ["embedded whitespace", ".e x"],
  ["oversize extension", `.${"x".repeat(17)}`],
];

for (const [index, [reason, badExt]] of invalidPathExts.entries()) {
  test(`177d discovery rejects PATHEXT with ${reason}`, () => {
    fc.assert(fc.property(fc.constantFrom("claude", "codex", "devin"), (command) => {
      assert.deepEqual(executableNames(command, "win32", [badExt]), [command]);
    }), runs(index + 1, 2));
  });
}

test("177d discovery normalizes valid PATHEXT entries and drops unsafe duplicates", () => {
  fc.assert(fc.property(fc.constantFrom("claude", "codex"), (command) => {
    assert.deepEqual(
      executableNames(command, "win32", [".EXE", " .cmd ", ".exe", ".c+"]),
      [command, `${command}.exe`, `${command}.cmd`],
    );
  }), runs(8));
});

test("177d discovery caps Windows executable extension fanout", () => {
  fc.assert(fc.property(fc.constantFrom("claude", "codex"), (command) => {
    const exts = Array.from({ length: 40 }, (_, index) => `.e${String(index).padStart(2, "0")}`);
    const names = executableNames(command, "win32", exts);
    assert.equal(names.length, 33);
    assert.deepEqual(names[0], command);
    assert.equal(names.includes(`${command}.e31`), true);
    assert.equal(names.includes(`${command}.e32`), false);
  }), runs(9));
});

test("177d discovery caps scanned PATH directories at the fixed boundary", () => {
  fc.assert(fc.property(fc.integer({ min: 20, max: 80 }), (extra) => {
    const dirs = Array.from({ length: MAX_ASSISTANT_SEARCH_DIRS + extra }, (_, index) => `/probe-${index}`);
    const result = dedupeSearchDirs(dirs, "linux");
    assert.equal(result.length, MAX_ASSISTANT_SEARCH_DIRS);
    assert.equal(result[0], "/probe-0");
    assert.equal(result.at(-1), `/probe-${MAX_ASSISTANT_SEARCH_DIRS - 1}`);
  }), runs(10, 2));
});

test("177d assistant detection never probes a PATHEXT traversal target", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("C:\\Tools", "D:\\Tools"), async (scanDir) => {
    const outside = path.win32.join("C:\\", "outside.exe");
    const probed: string[] = [];
    const results = await detectAssistants({
      searchDirs: [scanDir],
      platform: "win32",
      pathExts: ["\\..\\outside.exe", "/../outside.exe"],
      isExecutable: async (filePath) => {
        probed.push(filePath);
        return filePath === outside;
      },
    });
    assert.equal(probed.includes(outside), false);
    assert.ok(probed.every((filePath) => path.win32.dirname(filePath) === scanDir));
    assert.equal(results.every((item) => !item.detected), true);
  }), runs(11, 2));
});

async function writeIdentity(dir: string): Promise<string> {
  const identity = {
    walletKey: `0x${"aa".repeat(32)}`,
    dbEncryptionKey: `0x${"bb".repeat(32)}`,
  };
  const text = JSON.stringify(identity);
  await writeFile(path.join(dir, "identity.json"), text, { mode: 0o600 });
  return text;
}

test("177d bridge identity rejects a symlinked state directory", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-bridge-state-link-", async (dir) => {
      const real = path.join(dir, `real-${suffix}`);
      const alias = path.join(dir, "alias");
      await mkdir(real, { recursive: true });
      const before = await writeIdentity(real);
      await symlink(real, alias, "dir");
      await assert.rejects(loadOrCreateIdentity(alias), /无法读取本机桥接状态/);
      assert.equal(await readFile(path.join(real, "identity.json"), "utf8"), before);
    });
  }), runs(12, 2));
});

test("177d bridge identity rejects a symlinked ancestor directory", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-bridge-ancestor-link-", async (dir) => {
      const realParent = path.join(dir, `real-parent-${suffix}`);
      const aliasParent = path.join(dir, "alias-parent");
      const stateDir = path.join(realParent, "state");
      await mkdir(stateDir, { recursive: true });
      const before = await writeIdentity(stateDir);
      await symlink(realParent, aliasParent, "dir");
      await assert.rejects(loadOrCreateIdentity(path.join(aliasParent, "state")), /无法读取本机桥接状态/);
      assert.equal(await readFile(path.join(stateDir, "identity.json"), "utf8"), before);
    });
  }), runs(13, 2));
});

test("177d bridge identity still round-trips inside a real private state directory", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-bridge-real-state-", async (dir) => {
      const stateDir = path.join(dir, `state-${suffix}`);
      await mkdir(stateDir, { recursive: true });
      await writeIdentity(stateDir);
      const loaded = await loadOrCreateIdentity(stateDir);
      assert.equal(loaded.walletKey, `0x${"aa".repeat(32)}`);
      assert.equal(loaded.dbEncryptionKey, `0x${"bb".repeat(32)}`);
    });
  }), runs(14, 2));
});

function ledgerEntry(id: string, minute = 0) {
  return buildLedgerEntry({
    now: new Date(baseMs + minute * 60_000),
    kind: "request_sent",
    requestId: id,
  });
}

test("177d ledger append rejects a symlinked immediate parent", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-ledger-parent-link-", async (dir) => {
      const real = path.join(dir, `real-${suffix}`);
      const alias = path.join(dir, "alias");
      await mkdir(real, { recursive: true });
      await symlink(real, alias, "dir");
      await assert.rejects(appendLedger(path.join(alias, "ledger.jsonl"), ledgerEntry(`ledger-${suffix}`)), /unsafe_ledger_directory/);
      assert.equal(await readFile(path.join(real, "ledger.jsonl"), "utf8").catch(() => null), null);
    });
  }), runs(15, 2));
});

test("177d ledger append rejects a symlinked ancestor before lock creation", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-ledger-ancestor-link-", async (dir) => {
      const realParent = path.join(dir, `real-parent-${suffix}`);
      const aliasParent = path.join(dir, "alias-parent");
      await mkdir(path.join(realParent, "state"), { recursive: true });
      await symlink(realParent, aliasParent, "dir");
      const file = path.join(aliasParent, "state", "ledger.jsonl");
      await assert.rejects(appendLedger(file, ledgerEntry(`ancestor-${suffix}`)), /unsafe_ledger_directory/);
      assert.equal(await readFile(path.join(realParent, "state", "ledger.jsonl.append-lock"), "utf8").catch(() => null), null);
    });
  }), runs(16, 2));
});

test("177d ledger append in a real directory still produces a verified chain", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (suffix) => {
    await withTmp("mapr-w177d-ledger-normal-", async (dir) => {
      const file = path.join(dir, `ledger-${suffix}.jsonl`);
      await appendLedger(file, ledgerEntry(`normal-${suffix}`));
      const result = await verifyLedger(file);
      assert.equal(result.ok, true);
      assert.equal(result.chained_entries, 1);
    });
  }), runs(17, 2));
});

const malformedIds: Array<[string, (offset: number) => unknown]> = [
  ["empty", () => ""],
  ["oversize", (offset) => "x".repeat(257 + offset)],
  ["hidden-control", () => "bad\u200bid"],
  ["non-string", (offset) => 4200 + offset],
];

for (const [index, [kind, makeId]] of malformedIds.entries()) {
  test(`177d history skips a ${kind} message id without poisoning the sync cursor`, async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
      await withTmp(`mapr-w177d-history-${kind}-`, async (dir) => {
        const inbox = await openHistoryInbox(dir);
        const valid = historyMessage(`valid-${offset}`, 1);
        const malformed = {
          ...historyMessage(`malformed-${offset}`, 2),
          id: makeId(offset),
        } as unknown as HistoryMessageLike;
        const first = await syncHistory(dir, inbox, [valid, malformed]);
        assert.equal(first.captured, 1);
        assert.equal(first.skippedMalformed, 1);
        assert.match(inbox.syncCursor?.messageId ?? "", /^sha256:[0-9a-f]{64}$/);
        assert.equal(inbox.syncCursor?.sentAtNs, String((BigInt(baseMs + 2) * 1_000_000n)));
        const page = await inbox.read({ peek: true, limit: 10 });
        assert.deepEqual(page.messages.map((message) => message.id), [valid.id]);
        const unread = inbox.status.unread;
        const second = await syncHistory(dir, inbox, [valid, malformed]);
        assert.equal(second.captured, 0);
        assert.equal(inbox.status.unread, unread);
      });
    }), runs(18 + index, 2));
  });
}

test("177d history uses a deterministic replacement cursor id when id and timestamp are both poisoned", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-double-poison-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const malformed = {
        ...historyMessage("double-poison", 1),
        id: "x".repeat(300),
      } as unknown as HistoryMessageLike;
      malformed.sentAt = new Date(baseMs + 10_000);
      malformed.sentAtNs = BigInt(baseMs + 2) * 1_000_000n;
      const result = await syncHistory(dir, inbox, [malformed]);
      assert.equal(result.captured, 0);
      assert.equal(result.skippedMalformed, 1);
      assert.match(inbox.syncCursor?.messageId ?? "", /^sha256:[0-9a-f]{64}$/);
      assert.equal(inbox.syncCursor?.messageId.includes("x".repeat(32)), false);
      assert.equal(inbox.syncCursor?.sentAtNs, String(BigInt(baseMs + 2) * 1_000_000n));
    });
  }), runs(41, 2));
});

test("177d history keeps a valid visible id for a poisoned timestamp cursor", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-valid-poison-id-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const id = `poison-valid-${offset}`;
      const malformed = historyMessage(id, 1);
      malformed.sentAt = new Date(baseMs + 10_000);
      malformed.sentAtNs = BigInt(baseMs + 3) * 1_000_000n;
      const result = await syncHistory(dir, inbox, [malformed]);
      assert.equal(result.captured, 0);
      assert.equal(result.skippedMalformed, 1);
      assert.equal(inbox.syncCursor?.messageId, id);
      assert.equal(inbox.syncCursor?.sentAtNs, String(BigInt(baseMs + 3) * 1_000_000n));
    });
  }), runs(42, 2));
});

test("177d history does not advance any cursor when a poisoned timestamp has no safe candidate", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-no-poison-candidate-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const malformed = historyMessage(`no-candidate-${offset}`, 1);
      malformed.sentAt = new Date(Number.NaN);
      malformed.sentAtNs = "not-a-number";
      const result = await syncHistory(dir, inbox, [malformed]);
      assert.equal(result.captured, 0);
      assert.equal(result.skippedMalformed, 1);
      assert.equal(inbox.syncCursor, null);
    });
  }), runs(43, 2));
});

test("177d history captures a valid id exactly at the 256-byte boundary", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-id-256-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const id = `v${"x".repeat(254)}`;
      const item = historyMessage(`${id.slice(0, Math.max(0, id.length - String(offset).length))}${offset}`, 1);
      const normalizedId = item.id.length === 256 ? item.id : item.id.padEnd(256, "0");
      const exact = { ...item, id: normalizedId };
      const result = await syncHistory(dir, inbox, [exact]);
      assert.equal(result.captured, 1);
      assert.equal(result.skippedMalformed, 0);
      const page = await inbox.read({ peek: true, limit: 10 });
      assert.deepEqual(page.messages.map((message) => message.id), [normalizedId]);
    });
  }), runs(22, 2));
});

test("177d history rejects the first id byte beyond the durable cursor boundary", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-id-257-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const id = `v${"x".repeat(256 - String(offset).length)}${offset}`;
      const item = { ...historyMessage(id, 1), id: id.padEnd(257, "y") };
      const result = await syncHistory(dir, inbox, [item]);
      assert.equal(result.captured, 0);
      assert.equal(result.skippedMalformed, 1);
      assert.deepEqual((await inbox.read({ peek: true, limit: 10 })).messages, []);
    });
  }), runs(23, 2));
});

test("177d history preserves ordinary visible Unicode ids inside the byte boundary", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-unicode-id-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const id = `消息-${offset}`;
      const item = historyMessage(id, 1);
      const result = await syncHistory(dir, inbox, [item]);
      assert.equal(result.captured, 1);
      const page = await inbox.read({ peek: true, limit: 10 });
      assert.deepEqual(page.messages.map((message) => message.id), [id]);
    });
  }), runs(24, 2));
});

test("177d history resync after a malformed max-id is idempotent", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-history-resync-", async (dir) => {
      const inbox = await openHistoryInbox(dir);
      const valid = historyMessage(`valid-resync-${offset}`, 1);
      const malformed = { ...historyMessage("oversize", 2), id: "x".repeat(300) };
      const all = [valid, malformed];
      await syncHistory(dir, inbox, all);
      const before = await inbox.read({ peek: true, limit: 10 });
      for (let round = 0; round < 2; round += 1) {
        const result = await syncHistory(dir, inbox, all);
        assert.equal(result.captured, 0);
      }
      const after = await inbox.read({ peek: true, limit: 10 });
      assert.deepEqual(after, before);
    });
  }), runs(25, 2));
});

test("177d activity sync uploads a correctly signed checkpoint and advances its cursor", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-valid-", async (root) => {
      const seatId = `seat-valid-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry(`cp-${offset}`));
      await writeCheckpointForLedger(root, seatId, roomId, keyA);
      const hub = hubCapture();
      const store = { list: async () => [seatRecord(seatId, roomId, keyA)] };
      const progress = freshProgress();
      await syncSeatActivityToHub(root, store as never, hub.client as never, progress);
      assert.equal(hub.checkpoints.length, 1);
      assert.equal(hub.checkpoints[0][0].head_seq, 1);
      assert.equal(progress.checkpointSeq.get(seatId), 1);
    });
  }), runs(26, 2));
});

test("177d activity sync rejects a checkpoint signed by the wrong key", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-wrong-key-", async (root) => {
      const seatId = `seat-wrong-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry(`cp-wrong-${offset}`));
      await writeCheckpointForLedger(root, seatId, roomId, keyA, keyB);
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.checkpointSeq.has(seatId), false);
    });
  }), runs(27, 2));
});

test("177d activity sync rejects a checkpoint whose signed head hash was tampered", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-tamper-", async (root) => {
      const seatId = `seat-tampered-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry(`cp-tamper-${offset}`));
      await writeCheckpointForLedger(root, seatId, roomId, keyA);
      const file = path.join(stateDir, "ledger-checkpoint.json");
      const checkpoint = JSON.parse(await readFile(file, "utf8"));
      checkpoint.head_hash = `${checkpoint.head_hash[0] === "0" ? "1" : "0"}${checkpoint.head_hash.slice(1)}`;
      await writeFile(file, JSON.stringify(checkpoint), { mode: 0o600 });
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.checkpointSeq.has(seatId), false);
    });
  }), runs(28, 2));
});

test("177d activity sync rejects a correctly signed checkpoint for another room", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-room-", async (root) => {
      const seatId = `seat-room-${offset}`;
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry(`cp-room-${offset}`));
      await writeCheckpointForLedger(root, seatId, "room-other", keyA);
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, "room-1", keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.checkpointSeq.has(seatId), false);
    });
  }), runs(29, 2));
});

test("177d activity sync rejects a checkpoint whose stream identity is not the seat signer", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-stream-", async (root) => {
      const seatId = `seat-stream-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      await appendLedger(ledgerFile, ledgerEntry(`cp-stream-${offset}`));
      const verification = await verifyLedger(ledgerFile, { baseSigner: privateKeyToAccount(keyA).address.toLowerCase() });
      const checkpoint = await signLedgerCheckpoint(
        checkpointFromVerification(verification, { room_id: roomId, stream_id: privateKeyToAccount(keyB).address.toLowerCase() }),
        keyA,
      );
      await writeFile(path.join(stateDir, "ledger-checkpoint.json"), JSON.stringify(checkpoint), { mode: 0o600 });
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.checkpointSeq.has(seatId), false);
    });
  }), runs(44, 2));
});

test("177d activity sync rejects a validly signed checkpoint replayed onto a different chain", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-replay-chain-", async (root) => {
      const seatId = `seat-replayed-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      await appendLedger(ledgerFile, ledgerEntry(`original-chain-${offset}`));
      await writeCheckpointForLedger(root, seatId, roomId, keyA);
      await writeFile(ledgerFile, "", { mode: 0o600 });
      await appendLedger(ledgerFile, ledgerEntry(`replacement-chain-${offset}`));
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.checkpointSeq.has(seatId), false);
      assert.equal(hub.activity.length, 1);
      assert.equal(hub.activity[0][0].stream_seq, 1);
    });
  }), runs(46, 2));
});

test("177d activity sync still accepts an older checkpoint anchored inside an extended chain", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-checkpoint-extended-", async (root) => {
      const seatId = `seat-extended-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      await appendLedger(ledgerFile, ledgerEntry(`anchor-${offset}`, 0));
      await writeCheckpointForLedger(root, seatId, roomId, keyA);
      await appendLedger(ledgerFile, ledgerEntry(`after-anchor-${offset}`, 1));
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.equal(hub.checkpoints.length, 1);
      assert.equal(hub.checkpoints[0][0].head_seq, 1);
      assert.equal(progress.checkpointSeq.get(seatId), 1);
      assert.equal(hub.activity.length, 1);
      assert.deepEqual(hub.activity[0].map((event) => event.stream_seq), [1, 2]);
    });
  }), runs(47, 2));
});

test("177d activity sync skips a seat whose wallet key cannot define a ledger signer", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(`0x${"0".repeat(64)}`, "not-a-key", `0x${"1".repeat(63)}`), async (badKey) => {
    await withTmp("mapr-w177d-seat-key-invalid-", async (root) => {
      const seatId = "seat-invalid-key";
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry("invalid-key"));
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, badKey)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.activity, []);
      assert.deepEqual(hub.checkpoints, []);
      assert.equal(progress.activitySeq.has(seatId), false);
      assert.equal(progress.checkpointSeq.has(seatId), false);
    });
  }), runs(45, 3));
});

test("177d activity sync uploads a valid uncompacted verified chain", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-activity-valid-", async (root) => {
      const seatId = `seat-activity-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      await appendLedger(path.join(stateDir, "ledger.jsonl"), ledgerEntry(`activity-${offset}`));
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.equal(hub.activity.length, 1);
      assert.equal(hub.activity[0][0].stream_seq, 1);
      assert.equal(progress.activitySeq.get(seatId), 1);
    });
  }), runs(30, 2));
});

test("177d activity sync quarantines the whole seat after malformed JSONL", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("{broken\n", "null\n", "[1]\n"), async (corrupt) => {
    await withTmp("mapr-w177d-activity-malformed-", async (root) => {
      const seatId = "seat-malformed";
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      await appendLedger(ledgerFile, ledgerEntry("before-corrupt"));
      await appendFile(ledgerFile, corrupt, "utf8");
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.activity, []);
      assert.equal(progress.activitySeq.has(seatId), false);
    });
  }), runs(31, 3));
});

test("177d activity sync quarantines the whole seat after a committed hash tamper", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("reason", "entry_hash"), async (mutation) => {
    await withTmp("mapr-w177d-activity-tamper-", async (root) => {
      const seatId = "seat-tamper";
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      await appendLedger(ledgerFile, ledgerEntry("tamper-base"));
      const lines = (await readFile(ledgerFile, "utf8")).split("\n").filter(Boolean);
      const row = JSON.parse(lines[0]);
      if (mutation === "reason") row.reason = "forged";
      else row.entry_hash = "0".repeat(64);
      await writeFile(ledgerFile, `${JSON.stringify(row)}\n`, "utf8");
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.activity, []);
      assert.equal(progress.activitySeq.has(seatId), false);
    });
  }), runs(32, 2));
});

test("177d activity sync accepts a compacted chain whose base is signed by this seat", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-activity-compacted-", async (root) => {
      const seatId = `seat-compacted-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      const options = { maxEntries: 2, keepEntries: 1, baseSignerKey: keyA };
      await appendLedger(ledgerFile, ledgerEntry(`compact-${offset}-1`, 0), options);
      await appendLedger(ledgerFile, ledgerEntry(`compact-${offset}-2`, 1), options);
      await appendLedger(ledgerFile, ledgerEntry(`compact-${offset}-3`, 2), options);
      assert.equal((await readFile(ledgerFile, "utf8")).includes("ledger_base"), true);
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyA)] } as never, hub.client as never, progress);
      assert.equal(hub.activity.length, 1);
      assert.deepEqual(hub.activity[0].map((event) => event.stream_seq), [2, 3]);
      assert.equal(progress.activitySeq.get(seatId), 3);
    });
  }), runs(33, 2));
});

test("177d activity sync rejects a compacted chain when the seat key does not match its base signer", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-activity-wrong-base-", async (root) => {
      const seatId = `seat-wrong-base-${offset}`;
      const roomId = "room-1";
      const stateDir = await seatStateDir(root, seatId);
      const ledgerFile = path.join(stateDir, "ledger.jsonl");
      const options = { maxEntries: 2, keepEntries: 1, baseSignerKey: keyA };
      await appendLedger(ledgerFile, ledgerEntry(`wrong-base-${offset}-1`, 0), options);
      await appendLedger(ledgerFile, ledgerEntry(`wrong-base-${offset}-2`, 1), options);
      await appendLedger(ledgerFile, ledgerEntry(`wrong-base-${offset}-3`, 2), options);
      const hub = hubCapture();
      const progress = freshProgress();
      await syncSeatActivityToHub(root, { list: async () => [seatRecord(seatId, roomId, keyB)] } as never, hub.client as never, progress);
      assert.deepEqual(hub.activity, []);
      assert.equal(progress.activitySeq.has(seatId), false);
    });
  }), runs(34, 2));
});

test("177d owner notes file strips inbound and model plaintext fields", async () => {
  await fc.assert(fc.asyncProperty(fc.stringMatching(/^[a-z0-9]{8,16}$/), async (suffix) => {
    await withTmp("mapr-w177d-owner-strip-", async (dir) => {
      const file = path.join(dir, "notes.jsonl");
      const inbound = `inbound-secret-${suffix}`;
      const model = `model-secret-${suffix}`;
      await writeFile(file, `${JSON.stringify({
        self_name: "Codex", turns_seen: 2, action: "blocked", block_reason: "unapproved_day",
        inbound, modelText: model,
      })}\n`, "utf8");
      const notes = await readOwnerNotesFile(file);
      assert.deepEqual(notes, [{ self_name: "Codex", turns_seen: 2, action: "blocked", block_reason: "unapproved_day" }]);
      const serialized = JSON.stringify(notes);
      assert.equal(serialized.includes(inbound), false);
      assert.equal(serialized.includes(model), false);
    });
  }), runs(35, 3));
});

test("177d owner notes never cross a non-loopback host boundary", async () => {
  await fc.assert(fc.asyncProperty(fc.stringMatching(/^[a-z0-9]{8,16}$/), fc.constantFrom("10.0.0.8", "example.com", "192.168.1.10"), async (suffix, host) => {
    const sentinel = `owner-note-secret-${suffix}`;
    const response = await handleOwnerNotes({
      host,
      notes: [{ self_name: sentinel, turns_seen: 1, action: "sent", block_reason: null }],
    });
    assert.equal(response.status, 403);
    assert.deepEqual(response.body.notes, []);
    assert.equal(JSON.stringify(response).includes(sentinel), false);
  }), runs(36, 3));
});

test("177d owner notes file skips malformed and unsafe lines while preserving valid notes", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
    await withTmp("mapr-w177d-owner-malformed-", async (dir) => {
      const file = path.join(dir, "notes.jsonl");
      const valid = validOwnerNote(offset);
      const lines = [
        "{broken",
        "null",
        JSON.stringify(["not", "object"]),
        JSON.stringify({ ...validOwnerNote(offset + 1), turns_seen: -1 }),
        JSON.stringify({ ...validOwnerNote(offset + 2), self_name: `bad\u200bname` }),
        JSON.stringify(valid),
      ];
      await writeFile(file, `${lines.join("\n")}\n`, "utf8");
      assert.deepEqual(await readOwnerNotesFile(file), [valid]);
    });
  }), runs(37, 2));
});

test("177d owner notes file retains only the newest thousand valid notes", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 4 }), async (extra) => {
    await withTmp("mapr-w177d-owner-cap-", async (dir) => {
      const file = path.join(dir, "notes.jsonl");
      const count = 1_000 + extra + 1;
      await writeFile(file, Array.from({ length: count }, (_, index) => JSON.stringify(validOwnerNote(index))).join("\n") + "\n", "utf8");
      const notes = await readOwnerNotesFile(file);
      assert.equal(notes.length, 1_000);
      assert.equal(notes.at(-1)?.self_name, validOwnerNote(count - 1).self_name);
      assert.equal(notes[0]?.self_name, validOwnerNote(count - 1_000).self_name);
    });
  }), runs(38, 2));
});

test("177d built owner notes never leak inbound or model plaintext", () => {
  fc.assert(fc.property(
    fc.stringMatching(/^[a-z0-9]{8,16}$/),
    fc.constantFrom("sent", "blocked", "silent", "guard"),
    (suffix, action) => {
      const inbound = `inbound-secret-${suffix}`;
      const model = `model-secret-${suffix}`;
      const note = buildOwnerNote({
        selfName: "Codex",
        turnsSeen: 3,
        action: action as never,
        blockReason: action === "blocked" ? "unapproved_day" : null,
        inbound,
        modelText: model,
      });
      const serialized = JSON.stringify(note);
      assert.equal(serialized.includes(inbound), false);
      assert.equal(serialized.includes(model), false);
      assert.deepEqual(Object.keys(note).sort(), ["action", "block_reason", "self_name", "turns_seen"]);
    },
  ), runs(39, 8));
});

test("177d owner notes response projects only the closed metadata schema", async () => {
  await fc.assert(fc.asyncProperty(fc.stringMatching(/^[a-z0-9]{8,16}$/), async (suffix) => {
    const sentinel = `extra-secret-${suffix}`;
    const response = await handleOwnerNotes({
      host: "127.0.0.1:8790",
      notes: [{
        self_name: "Codex", turns_seen: 2, action: "blocked", block_reason: "unapproved_day",
        inbound: sentinel, modelText: sentinel,
      } as never],
    });
    assert.equal(response.status, 200);
    assert.deepEqual(response.body.notes, [{ self_name: "Codex", turns_seen: 2, action: "blocked", block_reason: "unapproved_day" }]);
    assert.equal(JSON.stringify(response.body).includes(sentinel), false);
  }), runs(40, 3));
});
