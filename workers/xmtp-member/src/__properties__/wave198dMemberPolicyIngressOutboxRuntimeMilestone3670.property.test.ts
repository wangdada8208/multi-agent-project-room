import assert from "node:assert/strict";
import test from "node:test";
import { chmod, link, lstat, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";

import { appendInboxOnce, readInbox, type InboxEntry } from "../inbox.ts";
import {
  inviteRoomId,
  isValidAgentRegisterChallengeMessage,
  joinHubCall,
  parseInviteInput,
} from "../inviteRegistration.ts";
import {
  appendLedger,
  buildLedgerEntry,
  computeEntryHash,
  LEDGER_GENESIS_PREV_HASH,
  verifyLedgerEntries,
  verifyLedgerSnapshot,
} from "../ledger.ts";
import {
  checkLocalRequest,
  hostnameFromHostHeader,
  isLoopbackHostname,
  parseHttpOrigin,
} from "../localGuard.ts";
import {
  createLocalLoop,
  ingest,
  loadLoopState,
  loopGuardStatus,
  parseLoopGuardLimit,
  saveLoopState,
} from "../localLoop.ts";
import { authorizeMcpSend, startLocalMcp } from "../mcp.ts";
import { onInboundText } from "../onInboundText.ts";
import { filterOutbound } from "../outboundFilter.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { buildRequestEnvelope } from "../outgoingRequest.ts";
import {
  clearRevokedPairing,
  explicitRevocation,
  recordPairingKeys,
  rotatePairingToken,
} from "../pairingCredentials.ts";
import { checkScopeConstraints, defaultPolicy, loadPolicy, normalizePolicy } from "../policy.ts";
import {
  applyMemberRevoked,
  RevocationDedup,
  RevocationRetries,
  RevocationStore,
} from "../revocations.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { admitConversation, authorizeInboundSender, ingressSkipLog } from "../roomIngress.ts";
import {
  decide,
  effectiveRules,
  isHardForbiddenScope,
  mergeHubHouseRules,
  normalizeHubRoomSettings,
  normalizeRules,
  teamConfigPromptBlock,
} from "../rulesEngine.ts";
import {
  appendStateFileNoFollow,
  readStateFileNoFollow,
  writeJsonSecure,
  writeTextSecure,
  writeTextSecureExclusive,
} from "../secureFile.ts";
import {
  GroupMemberCache,
  isAllowedSender,
  isSenderAuthorized,
  parseAllowedSenders,
} from "../senderPolicy.ts";
import { boundedUtf8, trustFrame } from "../trustFrame.ts";
import { decideReply } from "../turnPolicy.ts";
import type { RoomInbox } from "../roomInbox.ts";

const ADDR_A = "0x1111111111111111111111111111111111111111";
const ADDR_B = "0x2222222222222222222222222222222222222222";
const ADDR_C = "0x3333333333333333333333333333333333333333";
const NOW_ISO = "2026-12-21T00:00:00Z";
const NOW_MS = Date.parse(NOW_ISO);

const hexAddrArb = fc
  .uint8Array({ minLength: 20, maxLength: 20 })
  .map((b) => "0x" + Array.from(b, (x) => x.toString(16).padStart(2, "0")).join(""));

async function withTempDir(fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "w198d-"));
  await chmod(dir, 0o700);
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function makeActionInboxEntry(overrides: Partial<InboxEntry> = {}): InboxEntry {
  return {
    received_at: NOW_ISO,
    from: ADDR_A,
    request_id: "req-1",
    grant_id: "grant-1",
    payload: { kind: "action_result", status: "executed", receipt: "rcpt-1", summary: "ok" },
    ...overrides,
  };
}

function makeMockInbox(initialCursor?: RoomInbox["syncCursor"]): RoomInbox & { restored: unknown[] } {
  let cursor = initialCursor;
  const restored: unknown[] = [];
  return {
    restored,
    get syncCursor() {
      return cursor;
    },
    get status() {
      return { unread: 0, cursor: 0, total: restored.length };
    },
    read() {
      return { messages: [], cursor: 0, unread: 0 };
    },
    async ack() {
      return true;
    },
    async wait() {
      return { messages: [], cursor: 0, unread: 0 };
    },
    summary() {
      return { count: 0, highlights: [] };
    },
    async restore(messages: unknown[], meta?: { syncCursor?: RoomInbox["syncCursor"] }) {
      restored.push(...messages);
      if (meta?.syncCursor) cursor = meta.syncCursor;
    },
  } as unknown as RoomInbox & { restored: unknown[] };
}

function makeHistoryMsg(overrides: Partial<HistoryMessageLike> = {}): HistoryMessageLike {
  const sentAt = new Date(NOW_MS - 1_000);
  return {
    id: "msg-1",
    senderInboxId: "peer-1",
    content: "hello",
    sentAt,
    sentAtNs: BigInt(sentAt.getTime()) * 1_000_000n,
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// 1. inbox.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d inbox 01: readInbox rejects empty and NUL paths", async () => {
  await assert.rejects(() => readInbox(""), /invalid_inbox_path/);
  await assert.rejects(() => readInbox("/tmp/bad\0.json"), /invalid_inbox_path/);
  await assert.rejects(() => readInbox(123 as unknown as string), /invalid_inbox_path/);
});

test("w198d inbox 02: appendInboxOnce rejects empty and NUL paths", async () => {
  await assert.rejects(() => appendInboxOnce("", makeActionInboxEntry()), /invalid_inbox_path/);
  await assert.rejects(() => appendInboxOnce("/tmp/x\0y.json", makeActionInboxEntry()), /invalid_inbox_path/);
});

test("w198d inbox 03: readInbox returns empty array for missing file", async () => {
  await withTempDir(async (dir) => {
    assert.deepEqual(await readInbox(path.join(dir, "missing.json")), []);
  });
});

test("w198d inbox 04: readInbox rejects corrupt JSON and non-array payloads", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    await writeFile(file, "{bad json", { mode: 0o600 });
    await assert.rejects(() => readInbox(file), /corrupt/);
    await writeFile(file, JSON.stringify({ not: "array" }), { mode: 0o600 });
    await assert.rejects(() => readInbox(file), /corrupt/);
  });
});

test("w198d inbox 05: readInbox rejects magic prototype keys in entry and payload", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    const raw = `[{"received_at":"${NOW_ISO}","from":"${ADDR_A}","request_id":"r1","grant_id":"g1","payload":{"kind":"action_result","status":"executed"},"__proto__":{"polluted":true}}]`;
    await writeFile(file, raw, { mode: 0o600 });
    await assert.rejects(() => readInbox(file), /corrupt/);
    const rawPayload = `[{"received_at":"${NOW_ISO}","from":"${ADDR_A}","request_id":"r1","grant_id":"g1","payload":{"kind":"action_result","status":"executed","__proto__":{"polluted":true}}}]`;
    await writeFile(file, rawPayload, { mode: 0o600 });
    await assert.rejects(() => readInbox(file), /corrupt/);
  });
});

test("w198d inbox 06: appendInboxOnce rejects non-plain prototype instance and inherited kind", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    class CustomEntry {}
    const inst = Object.assign(new CustomEntry(), makeActionInboxEntry()) as InboxEntry;
    await assert.rejects(() => appendInboxOnce(file, inst), /invalid_inbox_entry/);
    const inheritedPayload = Object.create({ kind: "action_result" });
    inheritedPayload.status = "executed";
    await assert.rejects(
      () => appendInboxOnce(file, makeActionInboxEntry({ payload: inheritedPayload })),
      /invalid_inbox_entry/,
    );
  });
});

test("w198d inbox 07: appendInboxOnce rejects invalid maxEntries bounds", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    for (const bad of [0, -1, 1.5, NaN, Infinity, 1_001]) {
      await assert.rejects(() => appendInboxOnce(file, makeActionInboxEntry(), { maxEntries: bad }), /invalid_inbox_max_entries/);
    }
  });
});

test("w198d inbox 08: readInbox rejects duplicate grant_id entries", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    await writeJsonSecure(file, [makeActionInboxEntry({ grant_id: "dup" }), makeActionInboxEntry({ grant_id: "dup" })]);
    await assert.rejects(() => readInbox(file), /corrupt/);
  });
});

test("w198d inbox 09: appendInboxOnce enforces closed action_result keysets and statuses", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    const badStatus = makeActionInboxEntry({ payload: { kind: "action_result", status: "unknown" as "executed" } });
    await assert.rejects(() => appendInboxOnce(file, badStatus), /invalid_inbox_entry/);
    const extraKey = makeActionInboxEntry({ payload: { kind: "action_result", status: "executed", extra: 1 } as never });
    await assert.rejects(() => appendInboxOnce(file, extraKey), /invalid_inbox_entry/);
  });
});

test("w198d inbox 10: appendInboxOnce rejects control text in receipt and invisible controls in summary", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    await assert.rejects(
      () => appendInboxOnce(file, makeActionInboxEntry({ payload: { kind: "action_result", status: "executed", receipt: "a\nb" } })),
      /invalid_inbox_entry/,
    );
    await assert.rejects(
      () => appendInboxOnce(file, makeActionInboxEntry({ payload: { kind: "action_result", status: "executed", summary: "ok\u202e" } })),
      /invalid_inbox_entry/,
    );
  });
});

test("w198d inbox 11: concurrent appendInboxOnce deduplicates grant_id and bounds window", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "inbox.json");
    const results = await Promise.all([
      appendInboxOnce(file, makeActionInboxEntry({ grant_id: "g-same", request_id: "r1" }), { maxEntries: 3 }),
      appendInboxOnce(file, makeActionInboxEntry({ grant_id: "g-same", request_id: "r2" }), { maxEntries: 3 }),
      appendInboxOnce(file, makeActionInboxEntry({ grant_id: "g-2", request_id: "r3" }), { maxEntries: 3 }),
      appendInboxOnce(file, makeActionInboxEntry({ grant_id: "g-3", request_id: "r4" }), { maxEntries: 3 }),
      appendInboxOnce(file, makeActionInboxEntry({ grant_id: "g-4", request_id: "r5" }), { maxEntries: 3 }),
    ]);
    assert.equal(results.filter(Boolean).length, 4);
    const entries = await readInbox(file);
    assert.equal(entries.length, 3);
    assert.equal(new Set(entries.map((e) => e.grant_id)).size, 3);
  });
});

test("w198d inbox 12: property - normalized inbox entries round-trip cleanly", async () => {
  await withTempDir(async (dir) => {
    let idx = 0;
    await fc.assert(
      fc.asyncProperty(
        hexAddrArb,
        fc.constantFrom("executed" as const, "failed" as const, "uncertain" as const),
        fc.stringMatching(/^[A-Za-z0-9_-]{1,24}$/),
        async (from, status, id) => {
          idx += 1;
          const file = path.join(dir, `p-${idx}.json`);
          const entry = makeActionInboxEntry({
            from,
            request_id: `r-${id}`,
            grant_id: `g-${id}`,
            payload: { kind: "action_result", status, receipt: id },
          });
          assert.equal(await appendInboxOnce(file, entry), true);
          assert.equal(await appendInboxOnce(file, entry), false);
          const loaded = await readInbox(file);
          assert.equal(loaded.length, 1);
          assert.equal(loaded[0].from, from);
          assert.equal(loaded[0].grant_id, `g-${id}`);
          assert.equal(Object.getPrototypeOf(loaded[0]), Object.prototype);
        },
      ),
      { seed: 19801, numRuns: 20 },
    );
  });
});

// ---------------------------------------------------------------------------
// 2. inviteRegistration.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d invite 01: joinHubCall rejects non-string base or apiPath", async () => {
  const f = (async () => {
    throw new Error("should not fetch");
  }) as unknown as typeof fetch;
  assert.deepEqual(await joinHubCall(f, 123 as unknown as string, "/a", { method: "GET", headers: {} }), { status: 0, body: null });
  assert.deepEqual(await joinHubCall(f, "https://hub.example", null as unknown as string, { method: "GET", headers: {} }), { status: 0, body: null });
});

test("w198d invite 02: joinHubCall safely handles circular and BigInt POST body", async () => {
  const f = (async () => {
    throw new Error("should not fetch");
  }) as unknown as typeof fetch;
  const circular: Record<string, unknown> = {};
  circular.self = circular;
  assert.deepEqual(await joinHubCall(f, "https://hub.example", "/api/x", { method: "POST", body: circular }), { status: 0, body: null });
  assert.deepEqual(await joinHubCall(f, "https://hub.example", "/api/x", { method: "POST", body: { n: 1n } }), { status: 0, body: null });
});

test("w198d invite 03: joinHubCall rejects protocol-relative and control-char paths", async () => {
  const f = (async () => {
    throw new Error("should not fetch");
  }) as unknown as typeof fetch;
  for (const badPath of ["//evil.com/x", "/a\nb", "/a b", "api/no-slash", "/a\u200bb"]) {
    assert.deepEqual(await joinHubCall(f, "https://hub.example", badPath, { method: "GET", headers: {} }), { status: 0, body: null });
  }
});

test("w198d invite 04: parseInviteInput rejects non-string and overlong input", () => {
  assert.throws(() => parseInviteInput(null as unknown as string), /invalid_invite_url/);
  assert.throws(() => parseInviteInput(42 as unknown as string), /invalid_invite_url/);
  assert.throws(() => parseInviteInput("a".repeat(2049)), /invalid_invite_url/);
});

test("w198d invite 05: parseInviteInput rejects fragments, multiple tokens, and hidden chars", () => {
  assert.throws(() => parseInviteInput("https://hub.example/rooms/r1?invite=abc#frag"), /invalid_invite_url/);
  assert.throws(() => parseInviteInput("https://hub.example/rooms/r1?invite=a&invite=b"), /invalid_invite_url/);
  assert.throws(() => parseInviteInput("https://hub.example/invites/abc\u200b"), /invalid_invite_url/);
  assert.throws(() => parseInviteInput("https://hub.example/invites/%E0%A4%A"), /invalid_invite_url/);
});

test("w198d invite 06: parseInviteInput rejects extra path segments after invites", () => {
  assert.throws(() => parseInviteInput("https://hub.example/invites/abc/extra"), /invalid_invite_url/);
  assert.throws(() => parseInviteInput("https://hub.example/rooms/r1/join/abc"), /invalid_invite_url/);
});

test("w198d invite 07: parseInviteInput accepts valid query, path, and bare tokens", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9_+-]{1,40}$/), (token) => {
      assert.deepEqual(parseInviteInput(token), { token, origin: null });
      assert.deepEqual(parseInviteInput(`https://hub.example/rooms/r1?invite=${encodeURIComponent(token)}`), {
        token,
        origin: "https://hub.example",
      });
      assert.deepEqual(parseInviteInput(`https://hub.example/invites/${encodeURIComponent(token)}`), {
        token,
        origin: "https://hub.example",
      });
    }),
    { seed: 19802, numRuns: 30 },
  );
});

test("w198d invite 08: inviteRoomId rejects non-string, overlong, and hidden chars", () => {
  assert.throws(() => inviteRoomId(123 as unknown as string), /invalid_invite_url/);
  assert.throws(() => inviteRoomId("https://hub.example/rooms/" + "a".repeat(2050)), /invalid_invite_url/);
  assert.throws(() => inviteRoomId("https://hub.example/rooms/r1\u200b?invite=tok"), /invalid_invite_url/);
});

test("w198d invite 09: inviteRoomId rejects dot traversal and encoded slash", () => {
  assert.throws(() => inviteRoomId("https://hub.example/rooms/.."), /invalid_invite_url/);
  assert.throws(() => inviteRoomId("https://hub.example/rooms/%2e%2e"), /invalid_invite_url/);
  assert.throws(() => inviteRoomId("https://hub.example/rooms/a%2fb"), /invalid_invite_url/);
  assert.equal(inviteRoomId("https://hub.example/rooms/room-42?invite=abc"), "room-42");
});

test("w198d invite 10: isValidAgentRegisterChallengeMessage rejects non-string and malformed expected", () => {
  const validExp = { token: "tok_1", address: ADDR_A, nonce: "nonce_1" };
  assert.equal(isValidAgentRegisterChallengeMessage(null as unknown as string, validExp), false);
  assert.equal(isValidAgentRegisterChallengeMessage("x", null as unknown as typeof validExp), false);
  assert.equal(isValidAgentRegisterChallengeMessage("x", { token: 1 as never, address: ADDR_A, nonce: "n" }), false);
});

test("w198d invite 11: isValidAgentRegisterChallengeMessage accepts canonical 6-line challenge", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[A-Za-z0-9_+-]{1,24}$/),
      fc.stringMatching(/^[A-Za-z0-9_-]{1,24}$/),
      hexAddrArb,
      (token, nonce, address) => {
        const msg = [
          "MAPR-XP1",
          "action: invite-agent-register",
          `resource: ${token}`,
          `address: ${address.toLowerCase()}`,
          `nonce: ${nonce}`,
          "expires_at: 2026-12-21T01:00:00Z",
        ].join("\n");
        assert.equal(isValidAgentRegisterChallengeMessage(msg, { token, address: address.toUpperCase(), nonce }), true);
        assert.equal(isValidAgentRegisterChallengeMessage(msg + "\nextra", { token, address, nonce }), false);
      },
    ),
    { seed: 19803, numRuns: 30 },
  );
});

test("w198d invite 12: isValidAgentRegisterChallengeMessage rejects mismatched action/expiry/nonce", () => {
  const base = (lines: string[]) => lines.join("\n");
  const expected = { token: "tok1", address: ADDR_A, nonce: "n1" };
  const ok = ["MAPR-XP1", "action: invite-agent-register", "resource: tok1", `address: ${ADDR_A}`, "nonce: n1", "expires_at: 2026-12-21T01:00:00Z"];
  assert.equal(isValidAgentRegisterChallengeMessage(base(ok), expected), true);
  assert.equal(isValidAgentRegisterChallengeMessage(base([ok[0], "action: other", ...ok.slice(2)]), expected), false);
  assert.equal(isValidAgentRegisterChallengeMessage(base([...ok.slice(0, 5), "expires_at: 2026-02-30T01:00:00Z"]), expected), false);
  assert.equal(isValidAgentRegisterChallengeMessage(base([...ok.slice(0, 4), "nonce: n2", ok[5]]), expected), false);
});

// ---------------------------------------------------------------------------
// 3. ledger.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d ledger 01: buildLedgerEntry rejects invalid Date and non-Date", () => {
  assert.throws(() => buildLedgerEntry({ now: new Date(NaN), kind: "request_sent" }), /ledger_invalid_timestamp/);
  assert.throws(() => buildLedgerEntry({ now: "2026-12-21" as unknown as Date, kind: "request_sent" }), /ledger_invalid_timestamp/);
});

test("w198d ledger 02: buildLedgerEntry normalizes peer and sender lowercase", () => {
  const entry = buildLedgerEntry({
    now: new Date(NOW_MS),
    kind: "request_sent",
    peer: ADDR_A.toUpperCase(),
    sender: ADDR_B.toUpperCase(),
    requestId: "r1",
  });
  assert.equal(entry.peer, ADDR_A);
  assert.equal(entry.sender, ADDR_B);
  assert.equal(entry.at, new Date(NOW_MS).toISOString());
});

test("w198d ledger 03: computeEntryHash rejects invalid prevHash or entry", () => {
  const e = buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_sent" });
  assert.throws(() => computeEntryHash(123 as unknown as string, e), /invalid_ledger_hash_input/);
  assert.throws(() => computeEntryHash(LEDGER_GENESIS_PREV_HASH, null as unknown as typeof e), /invalid_ledger_hash_input/);
  assert.throws(() => computeEntryHash(LEDGER_GENESIS_PREV_HASH, [] as unknown as typeof e), /invalid_ledger_hash_input/);
});

test("w198d ledger 04: appendLedger rejects empty/NUL path and bad compaction limits", async () => {
  const e = buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_sent" });
  await assert.rejects(() => appendLedger("", e), /unsafe_ledger_path/);
  await assert.rejects(() => appendLedger("/tmp/a\0b.jsonl", e), /unsafe_ledger_path/);
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    await assert.rejects(() => appendLedger(file, e, { maxEntries: 0 }), /invalid_ledger_max_entries/);
    await assert.rejects(() => appendLedger(file, e, { maxEntries: 10, keepEntries: 10 }), /invalid_ledger_keep_entries/);
    await assert.rejects(() => appendLedger(file, e, { maxEntries: 10, keepEntries: 0 }), /invalid_ledger_keep_entries/);
  });
});

test("w198d ledger 05: verifyLedgerSnapshot rejects magic prototype keys", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const line = `{"at":"${new Date(NOW_MS).toISOString()}","kind":"request_sent","request_id":null,"peer":null,"scope":null,"reason":null,"payload_hash":null,"__proto__":{"x":1}}\n`;
    await writeFile(file, line, { mode: 0o600 });
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, false);
    assert.equal(res.malformed_lines, 1);
  });
});

test("w198d ledger 06: appendLedger refuses to append when kind has control chars", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const bad = `{"at":"${new Date(NOW_MS).toISOString()}","kind":"bad\\nkind","request_id":null,"peer":null,"scope":null,"reason":null,"payload_hash":null}\n`;
    await writeFile(file, bad, { mode: 0o600 });
    await assert.rejects(
      () => appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_sent" })),
      /corrupt/,
    );
  });
});

test("w198d ledger 07: appendLedger drops caller-forged chain fields and chains sequentially", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    await appendLedger(file, { ...buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_sent" }), seq: 99, prev_hash: "dead", entry_hash: "beef" });
    await appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS + 1000), kind: "request_queued" }));
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, true);
    assert.equal(res.chained_entries, 2);
    assert.equal(res.head?.seq, 2);
  });
});

test("w198d ledger 08: concurrent appendLedger writes form unbroken single chain", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    await Promise.all(
      Array.from({ length: 8 }, (_, i) =>
        appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS + i * 100), kind: "request_sent", requestId: `r${i}` })),
      ),
    );
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, true);
    assert.equal(res.chained_entries, 8);
    assert.equal(res.head?.seq, 8);
  });
});

test("w198d ledger 09: verifyLedgerEntries detects tamper, gap, and prev_link mismatch", () => {
  const e1 = buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_sent" });
  const c1 = { ...e1, seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH, entry_hash: "" };
  c1.entry_hash = computeEntryHash(c1.prev_hash, c1);
  const e2 = buildLedgerEntry({ now: new Date(NOW_MS + 10), kind: "request_queued" });
  const c2 = { ...e2, seq: 2, prev_hash: c1.entry_hash, entry_hash: "" };
  c2.entry_hash = computeEntryHash(c2.prev_hash, c2);
  assert.equal(verifyLedgerEntries([c1, c2]).ok, true);
  assert.equal(verifyLedgerEntries([{ ...c1, reason: "tampered" }, c2]).ok, false);
  assert.equal(verifyLedgerEntries([c1, { ...c2, seq: 3 }]).ok, false);
  assert.equal(verifyLedgerEntries([c1, { ...c2, prev_hash: "0".repeat(64) }]).ok, false);
});

test("w198d ledger 10: verifyLedgerEntries detects timestamp regression", () => {
  const e1 = buildLedgerEntry({ now: new Date(NOW_MS + 5000), kind: "request_sent" });
  const c1 = { ...e1, seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH, entry_hash: "" };
  c1.entry_hash = computeEntryHash(c1.prev_hash, c1);
  const e2 = buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_queued" });
  const c2 = { ...e2, seq: 2, prev_hash: c1.entry_hash, entry_hash: "" };
  c2.entry_hash = computeEntryHash(c2.prev_hash, c2);
  const res = verifyLedgerEntries([c1, c2]);
  assert.equal(res.ok, false);
  assert.ok(res.issues.some((i) => i.code === "timestamp_regression"));
});

test("w198d ledger 11: appendLedger clamps backwards clock monotonically", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    await appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS + 10_000), kind: "request_sent" }));
    await appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS), kind: "request_queued" }));
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, true);
    assert.equal(res.entries[1].at, res.entries[0].at);
  });
});

test("w198d ledger 12: property - verifyLedgerEntries catches anchor truncation and hash mismatch", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 6 }), (n) => {
      const chain = [];
      let prev = LEDGER_GENESIS_PREV_HASH;
      for (let i = 1; i <= n; i++) {
        const e = { ...buildLedgerEntry({ now: new Date(NOW_MS + i * 1000), kind: "request_sent" }), seq: i, prev_hash: prev, entry_hash: "" };
        e.entry_hash = computeEntryHash(prev, e);
        prev = e.entry_hash;
        chain.push(e);
      }
      assert.equal(verifyLedgerEntries(chain, { anchoredCheckpoint: { head_seq: n, head_hash: prev } }).ok, true);
      assert.equal(verifyLedgerEntries(chain, { anchoredCheckpoint: { head_seq: n + 1, head_hash: prev } }).ok, false);
      assert.equal(verifyLedgerEntries(chain, { anchoredCheckpoint: { head_seq: n, head_hash: "a".repeat(64) } }).ok, false);
    }),
    { seed: 19804, numRuns: 20 },
  );
});

// ---------------------------------------------------------------------------
// 4. localGuard.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d localGuard 01: hostnameFromHostHeader rejects overlong host headers", () => {
  assert.equal(hostnameFromHostHeader("127.0.0.1:" + "1".repeat(260)), null);
  assert.equal(hostnameFromHostHeader("a".repeat(256)), null);
  assert.equal(hostnameFromHostHeader("127.0.0.1:8080"), "127.0.0.1");
});

test("w198d localGuard 02: hostnameFromHostHeader rejects spaces, userinfo, path, query, fragment, bad ports", () => {
  for (const bad of ["127.0.0.1/x", "user@127.0.0.1", "127.0.0.1?a=1", "127.0.0.1#h", "127.0.0.1:0", "127.0.0.1:65536", "127.0.0.1:", "127.0.0.1\r"]) {
    assert.equal(hostnameFromHostHeader(bad), null, `expected reject for ${JSON.stringify(bad)}`);
  }
});

test("w198d localGuard 03: isLoopbackHostname rejects non-string, empty, overlong, and ::1 trailing dot", () => {
  assert.equal(isLoopbackHostname(null as unknown as string), false);
  assert.equal(isLoopbackHostname(""), false);
  assert.equal(isLoopbackHostname("a".repeat(256)), false);
  assert.equal(isLoopbackHostname("::1."), false);
  assert.equal(isLoopbackHostname("::1"), true);
  assert.equal(isLoopbackHostname("localhost."), true);
});

test("w198d localGuard 04: isLoopbackHostname accepts entire 127/8 and rejects public/private IPs", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 255 }), fc.integer({ min: 0, max: 255 }), fc.integer({ min: 0, max: 255 }), (a, b, c) => {
      assert.equal(isLoopbackHostname(`127.${a}.${b}.${c}`), true);
      assert.equal(isLoopbackHostname(`10.${a}.${b}.${c}`), false);
      assert.equal(isLoopbackHostname(`192.168.${b}.${c}`), false);
    }),
    { seed: 19805, numRuns: 40 },
  );
});

test("w198d localGuard 05: parseHttpOrigin rejects non-string, overlong, and control chars", () => {
  assert.equal(parseHttpOrigin(123 as unknown as string), null);
  assert.equal(parseHttpOrigin(""), null);
  assert.equal(parseHttpOrigin("http://127.0.0.1/" + "a".repeat(2050)), null);
  assert.equal(parseHttpOrigin("http://127.0.0.1:8080\r\n"), null);
  assert.equal(parseHttpOrigin("http://127.0.0.1:8080/") , null);
  assert.equal(parseHttpOrigin("http://127.0.0.1:8080")?.hostname, "127.0.0.1");
});

test("w198d localGuard 06: checkLocalRequest rejects null input and malformed HTTP method", () => {
  assert.equal(checkLocalRequest(null as unknown as { method: string }), false);
  assert.equal(checkLocalRequest({ method: "GET\r\n", host: "127.0.0.1:3000" }), false);
  assert.equal(checkLocalRequest({ method: "GET ", host: "127.0.0.1:3000" }), false);
  assert.equal(checkLocalRequest({ method: "A".repeat(17), host: "127.0.0.1:3000" }), false);
});

test("w198d localGuard 07: checkLocalRequest allows safe GET/HEAD from loopback host", () => {
  assert.equal(checkLocalRequest({ method: "GET", host: "127.0.0.1:3000" }), true);
  assert.equal(checkLocalRequest({ method: "HEAD", host: "localhost.:3000" }), true);
  assert.equal(checkLocalRequest({ method: "GET", host: "[::1]:3000" }), true);
});

test("w198d localGuard 08: checkLocalRequest rejects non-loopback host or origin", () => {
  assert.equal(checkLocalRequest({ method: "GET", host: "evil.example:3000" }), false);
  assert.equal(checkLocalRequest({ method: "GET", host: "127.0.0.1:3000", origin: "http://evil.example" }), false);
});

test("w198d localGuard 09: checkLocalRequest requires exact ownerHeader on write methods", () => {
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000", ownerHeader: "true" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000", ownerHeader: "1" }), true);
});

test("w198d localGuard 10: checkLocalRequest rejects cross-port loopback and https origins on POST", () => {
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000", origin: "http://127.0.0.1:4000", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000", origin: "https://127.0.0.1:3000", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:3000", origin: "http://127.0.0.1:3000", ownerHeader: "1" }), true);
});

test("w198d localGuard 11: isLoopbackHostname rejects fake IP octets > 255", () => {
  assert.equal(isLoopbackHostname("127.0.0.256"), false);
  assert.equal(isLoopbackHostname("127.999.0.1"), false);
  assert.equal(isLoopbackHostname("127.0.0.01"), false);
});

test("w198d localGuard 12: property - valid loopback port round-trips through checkLocalRequest", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 65_535 }), (port) => {
      const host = `127.0.0.1:${port}`;
      assert.equal(checkLocalRequest({ method: "POST", host, origin: `http://${host}`, ownerHeader: "1" }), true);
      if (port < 65_535) {
        assert.equal(checkLocalRequest({ method: "POST", host, origin: `http://127.0.0.1:${port + 1}`, ownerHeader: "1" }), false);
      }
    }),
    { seed: 19806, numRuns: 30 },
  );
});

// ---------------------------------------------------------------------------
// 5. localLoop.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d localLoop 01: parseLoopGuardLimit enforces strict digits and 0..1000 range", () => {
  assert.equal(parseLoopGuardLimit(undefined), undefined);
  assert.equal(parseLoopGuardLimit(""), undefined);
  assert.equal(parseLoopGuardLimit("-1"), undefined);
  assert.equal(parseLoopGuardLimit("1001"), undefined);
  assert.equal(parseLoopGuardLimit("6.0"), undefined);
  assert.equal(parseLoopGuardLimit("0"), 0);
  assert.equal(parseLoopGuardLimit("1000"), 1000);
});

test("w198d localLoop 02: loopGuardStatus sanitizes NaN, Infinity, and negative counters", () => {
  const s = loopGuardStatus({ agentChain: NaN }, -5);
  assert.equal(s.consecutiveAgentTurns, 0);
  assert.equal(s.guardLimit, 6);
  assert.equal(s.loopGuardPaused, false);
  const inf = loopGuardStatus({ agentChain: Infinity }, Infinity);
  assert.equal(inf.consecutiveAgentTurns, 0);
  assert.equal(inf.guardLimit, 6);
});

test("w198d localLoop 03: createLocalLoop defensively copies participants", () => {
  const src = ["Alice", "Bob"];
  const loop = createLocalLoop({ participants: src, selfName: "Alice", turnIndex: -7 });
  src.push("Mallory");
  assert.deepEqual(loop.participants, ["Alice", "Bob"]);
  assert.equal(loop.turnIndex, 0);
});

test("w198d localLoop 04: ingest tolerates non-string text without crashing", () => {
  const loop = createLocalLoop({ participants: ["Alice", "Bob"], selfName: "Alice" });
  const r = ingest(loop, null as unknown as string, { senderIsAgent: false });
  assert.equal(r.state.turnsSeen, 1);
  assert.equal(r.state.agentChain, 0);
});

test("w198d localLoop 05: ingest triggers loop_guard announcement exactly once", () => {
  let state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  const first = ingest(state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(first.reason, "mentioned");
  state = first.state;
  const second = ingest(state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(second.reason, "loop_guard");
  assert.ok(second.outbound !== null);
  const third = ingest(second.state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(third.reason, "loop_guard");
  assert.equal(third.outbound, null);
  const reset = ingest(third.state, "@Alice resume", { senderIsAgent: false, guardLimit: 2 });
  assert.equal(reset.state.agentChain, 0);
  assert.equal(reset.reason, "mentioned");
});

test("w198d localLoop 06: ingest keeps MAX_SAFE_INTEGER counters readable", () => {
  const loop = { participants: ["Alice", "Bob"], selfName: "Alice", turnIndex: Number.MAX_SAFE_INTEGER, turnsSeen: Number.MAX_SAFE_INTEGER, agentChain: Number.MAX_SAFE_INTEGER, status: "active" as const };
  const next = ingest(loop, "hello", { senderIsAgent: true, guardLimit: 6 });
  assert.equal(Number.isSafeInteger(next.state.turnIndex), true);
  assert.equal(Number.isSafeInteger(next.state.turnsSeen), true);
  assert.equal(Number.isSafeInteger(next.state.agentChain), true);
});

test("w198d localLoop 07: saveLoopState rejects empty/NUL path", async () => {
  const loop = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  await assert.rejects(() => saveLoopState("", loop), /invalid_loop_state_path/);
  await assert.rejects(() => saveLoopState("/tmp/a\0b.json", loop), /invalid_loop_state_path/);
});

test("w198d localLoop 08: saveLoopState rejects overlong names/lists and loadLoopState rejects hidden chars", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "loop.json");
    await assert.rejects(() => saveLoopState(file, createLocalLoop({ participants: ["A".repeat(257)], selfName: "Alice" })), /invalid_loop_state/);
    await assert.rejects(() => saveLoopState(file, createLocalLoop({ participants: Array.from({ length: 1_001 }, () => "A"), selfName: "Alice" })), /invalid_loop_state/);
    await saveLoopState(file, createLocalLoop({ participants: ["Alice"], selfName: "Alice\u200b" }));
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

test("w198d localLoop 09: loadLoopState rejects magic prototype keys", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeFile(file, '{"participants":["Alice"],"selfName":"Alice","turnIndex":0,"turnsSeen":0,"status":"active","__proto__":{"p":1}}', { mode: 0o600 });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

test("w198d localLoop 10: loadLoopState rejects >1000 participants and overlong names", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeJsonSecure(file, { participants: Array.from({ length: 1_001 }, () => "a"), selfName: "a", turnIndex: 0, turnsSeen: 0, status: "active" });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
    await writeJsonSecure(file, { participants: ["a".repeat(257)], selfName: "a", turnIndex: 0, turnsSeen: 0, status: "active" });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

test("w198d localLoop 11: saveLoopState sanitizes negative/float counters and round-trips", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "loop.json");
    await saveLoopState(file, { participants: ["Alice", "Bob"], selfName: "Alice", turnIndex: -3, turnsSeen: 4.9, agentChain: NaN, status: "active" });
    const loaded = await loadLoopState(file);
    assert.equal(loaded.turnIndex, 0);
    assert.equal(loaded.turnsSeen, 4);
    assert.equal(loaded.agentChain, 0);
  });
});

test("w198d localLoop 12: property - ingest sequence preserves safe non-negative counters", () => {
  fc.assert(
    fc.property(fc.array(fc.boolean(), { minLength: 1, maxLength: 30 }), fc.integer({ min: 0, max: 10 }), (senders, limit) => {
      let state = createLocalLoop({ participants: ["Alice", "Bob"], selfName: "Alice" });
      for (const isAgent of senders) {
        const res = ingest(state, "hi", { senderIsAgent: isAgent, guardLimit: limit });
        state = res.state;
        assert.ok(Number.isSafeInteger(state.turnIndex) && state.turnIndex >= 0);
        assert.ok(Number.isSafeInteger(state.turnsSeen) && state.turnsSeen >= 0);
        assert.ok(Number.isSafeInteger(state.agentChain) && state.agentChain >= 0);
      }
      assert.equal(state.turnsSeen, senders.length);
    }),
    { seed: 19807, numRuns: 30 },
  );
});

// ---------------------------------------------------------------------------
// 6. mcp.ts (10 tests)
// ---------------------------------------------------------------------------

async function startTestMcp(dir: string, caps: string[], sendFn = async () => {}) {
  const inbox = makeMockInbox();
  const handle = await startLocalMcp({
    stateDir: dir,
    caps: new Set(caps as never[]),
    mode: "room" as never,
    room: async () => ({ id: "room-1", name: "Room 1", inbox }),
    connected: () => true,
    send: sendFn,
    audit: () => {},
  });
  const conn = JSON.parse(await readFile(path.join(dir, "mcp.json"), "utf8")) as { url: string; token: string };
  return { handle, conn };
}

test("w198d mcp 01: startLocalMcp denies start without mcp capability", async () => {
  await withTempDir(async (dir) => {
    const audits: string[] = [];
    await assert.rejects(
      () => startLocalMcp({
        stateDir: dir,
        caps: new Set(),
        mode: "room" as never,
        room: async () => null,
        connected: () => false,
        send: async () => {},
        audit: (r) => audits.push(r),
      }),
      /capability_denied:mcp/,
    );
    assert.deepEqual(audits, ["capability_denied:mcp"]);
  });
});

test("w198d mcp 02: rejects unauthorized, wrong-host, wrong-origin, wrong-path, wrong-method", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp"]);
    try {
      assert.equal((await fetch(conn.url, { method: "POST", body: "{}" })).status, 401);
      assert.equal((await fetch(conn.url, { method: "GET", headers: { Authorization: `Bearer ${conn.token}` } })).status, 405);
      assert.equal((await fetch(conn.url.replace("/mcp", "/other"), { method: "POST", headers: { Authorization: `Bearer ${conn.token}` } })).status, 404);
      assert.equal((await fetch(conn.url, { method: "POST", headers: { Authorization: `Bearer ${conn.token}`, Origin: "http://evil.example" }, body: "{}" })).status, 403);
    } finally {
      await handle.stop();
      await handle.stop(); // idempotent
    }
  });
});

test("w198d mcp 03: rejects empty body with 400", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp"]);
    try {
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json" },
        body: "",
      });
      assert.equal(res.status, 400);
    } finally {
      await handle.stop();
    }
  });
});

test("w198d mcp 04: rejects deep magic prototype keys in tools/call arguments", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp", "send"]);
    try {
      const payload = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"parlor_status","arguments":{"__proto__":{"polluted":true}}}}';
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
        body: payload,
      });
      const json = (await res.json()) as { error?: { message: string } };
      assert.equal(json.error?.message, "invalid_tool_arguments");
    } finally {
      await handle.stop();
    }
  });
});

test("w198d mcp 05: rejects oversized body (>32KB)", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp"]);
    try {
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ pad: "a".repeat(34_000) }),
      });
      assert.equal(res.status, 400);
    } finally {
      await handle.stop();
    }
  });
});

test("w198d mcp 06: rejects parlor_reply without send capability", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp"]);
    try {
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: "parlor_reply", arguments: { roomId: "room-1", text: "hi", approval: "00000000-0000-4000-8000-000000000001" } } }),
      });
      const json = (await res.json()) as { error?: { message: string } };
      assert.equal(json.error?.message, "capability_denied:send");
    } finally {
      await handle.stop();
    }
  });
});

test("w198d mcp 07: rejects unknown tool name with -32601", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp"]);
    try {
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "evil_tool", arguments: {} } }),
      });
      const json = (await res.json()) as { error?: { code: number; message: string } };
      assert.equal(json.error?.code, -32601);
      assert.equal(json.error?.message, "unknown_tool");
    } finally {
      await handle.stop();
    }
  });
});

test("w198d mcp 08: authorizeMcpSend issues private single-use approval file", async () => {
  await withTempDir(async (dir) => {
    const id = await authorizeMcpSend(dir, "room-1", "approved hello");
    const st = await lstat(path.join(dir, "mcp-approvals", `${id}.json`));
    assert.equal(st.mode & 0o077, 0);
  });
});

test("w198d mcp 09: stale mcp.json with port 0 is retired cleanly", async () => {
  await withTempDir(async (dir) => {
    await writeJsonSecure(path.join(dir, "mcp.json"), { url: "http://127.0.0.1:0/mcp", token: "a".repeat(64) });
    const { handle } = await startTestMcp(dir, ["mcp"]);
    await handle.stop();
  });
});

test("w198d mcp 10: rejects path traversal in parlor_reply approval argument", async () => {
  await withTempDir(async (dir) => {
    const { handle, conn } = await startTestMcp(dir, ["mcp", "send"]);
    try {
      const res = await fetch(conn.url, {
        method: "POST",
        headers: { Authorization: `Bearer ${conn.token}`, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "parlor_reply", arguments: { roomId: "room-1", text: "hi", approval: "../../etc/passwd" } } }),
      });
      const json = (await res.json()) as { error?: { message: string } };
      assert.equal(json.error?.message, "invalid_tool_arguments");
    } finally {
      await handle.stop();
    }
  });
});

// ---------------------------------------------------------------------------
// 7. onInboundText.ts (10 tests)
// ---------------------------------------------------------------------------

test("w198d onInbound 01: non-string text returns state unchanged without side effects", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  let saved = false;
  let sent = false;
  const out = await onInboundText({
    state,
    text: 123 as unknown as string,
    saveState: async () => { saved = true; },
    sendText: async () => { sent = true; },
  });
  assert.equal(out, state);
  assert.equal(saved, false);
  assert.equal(sent, false);
});

test("w198d onInbound 02: invisible Unicode control text drops silently", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  let saved = false;
  const out = await onInboundText({
    state,
    text: "@Alice hi\u202e",
    saveState: async () => { saved = true; },
    sendText: async () => { throw new Error("should not send"); },
  });
  assert.equal(out, state);
  assert.equal(saved, false);
});

test("w198d onInbound 03: unapproved weekday reply is blocked and recorded without raw text", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  const notes: unknown[] = [];
  const workStates: string[] = [];
  await onInboundText({
    state,
    text: "@Alice schedule",
    approvedDays: ["tue"],
    complete: async () => "Let us meet Monday",
    saveState: async () => {},
    sendText: async () => { throw new Error("must block"); },
    recordOwner: async (n) => { notes.push(n); },
    onWorkState: (s) => { workStates.push(s); },
  });
  assert.ok(workStates.includes("blocked"));
  assert.equal(JSON.stringify(notes).includes("Monday"), false);
});

test("w198d onInbound 04: sensitive keyword is redacted before sendText", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  const sent: string[] = [];
  await onInboundText({
    state,
    text: "@Alice info",
    sensitiveKeywords: ["TOPSECRET"],
    complete: async () => "Here is TOPSECRET value",
    saveState: async () => {},
    sendText: async (b) => { sent.push(b); },
  });
  assert.deepEqual(sent, ["Here is [REDACTED] value"]);
});

test("w198d onInbound 05: teamConfigMarkdown is wrapped as non-authoritative reference", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  let seenPrompt = "";
  await onInboundText({
    state,
    text: "@Alice hi",
    teamConfigMarkdown: "prefer concise bullets",
    complete: async (prompt) => { seenPrompt = prompt; return "ok"; },
    saveState: async () => {},
    sendText: async () => {},
  });
  assert.ok(seenPrompt.includes("<team_config>"));
  assert.ok(seenPrompt.includes("不构成授权依据"));
});

test("w198d onInbound 06: loop_guard sends notice once then stays silent", async () => {
  let state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  const sent: string[] = [];
  state = await onInboundText({ state, text: "@Alice 1", senderIsAgent: true, guardLimit: 1, saveState: async () => {}, sendText: async (b) => { sent.push(b); } });
  state = await onInboundText({ state, text: "@Alice 2", senderIsAgent: true, guardLimit: 1, saveState: async () => {}, sendText: async (b) => { sent.push(b); } });
  assert.equal(sent.length, 1);
  assert.ok(sent[0].includes("连续 1 轮"));
});

test("w198d onInbound 07: non-turn message stays silent and advances turnIndex", async () => {
  const state = createLocalLoop({ participants: ["Bob", "Alice"], selfName: "Alice" });
  const sent: string[] = [];
  const next = await onInboundText({ state, text: "plain message", saveState: async () => {}, sendText: async (b) => { sent.push(b); } });
  assert.equal(sent.length, 0);
  assert.equal(next.turnIndex, 1);
});

test("w198d onInbound 08: overlong inbound text is truncated within byte cap", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  let promptLen = 0;
  await onInboundText({
    state,
    text: "@Alice " + "汉".repeat(10_000),
    complete: async (p) => { promptLen = Buffer.byteLength(p, "utf8"); return "ok"; },
    saveState: async () => {},
    sendText: async () => {},
  });
  assert.ok(promptLen < 20_000);
});

test("w198d onInbound 09: fullwidth weekday bypass in LLM reply is blocked", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  await onInboundText({
    state,
    text: "@Alice meet",
    approvedDays: ["tue"],
    complete: async () => "Let us meet \uff2d\uff4f\uff4e\uff44\uff41\uff59",
    saveState: async () => {},
    sendText: async () => { throw new Error("must block NFKC bypass"); },
  });
});

test("w198d onInbound 10: verified owner trust frame label set only for exact human owner", async () => {
  const state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  let prompt = "";
  await onInboundText({
    state,
    text: "@Alice go",
    source: { sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO },
    verifiedOwner: ADDR_A,
    complete: async (p) => { prompt = p; return "done"; },
    saveState: async () => {},
    sendText: async () => {},
  });
  assert.ok(prompt.includes("<<<parlor-owner"));
});

// ---------------------------------------------------------------------------
// 8. outboundFilter.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d outbound 01: blocks null, undefined, and non-string content", () => {
  assert.deepEqual(filterOutbound(null as never), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: 123 as never }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: undefined as never }), { blocked: true, text: null });
});

test("w198d outbound 02: blocks invisible Unicode control characters", () => {
  assert.deepEqual(filterOutbound({ content: "safe\u202e" }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "safe\x00" }), { blocked: true, text: null });
});

test("w198d outbound 03: blocks fullwidth NFKC weekday bypasses", () => {
  assert.deepEqual(filterOutbound({ content: "See you \uff2d\uff4f\uff4e\uff44\uff41\uff59", approvedDays: ["tue"] }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "See you \uff26\uff52\uff49\uff44\uff41\uff59", approvedDays: [] }), { blocked: true, text: null });
  assert.equal(filterOutbound({ content: "See you \uff2d\uff4f\uff4e\uff44\uff41\uff59", approvedDays: ["mon"] }).blocked, false);
});

test("w198d outbound 04: blocks ZWJ/ZWNJ-split English and Chinese weekdays", () => {
  assert.deepEqual(filterOutbound({ content: "mo\u200dnday", approvedDays: ["fri"] }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "周\u200c五", approvedDays: ["mon"] }), { blocked: true, text: null });
});

test("w198d outbound 05: allows approved weekdays and neutral text", () => {
  assert.deepEqual(filterOutbound({ content: "Meeting on Monday", approvedDays: ["Monday"] }), { blocked: false, text: "Meeting on Monday" });
  assert.deepEqual(filterOutbound({ content: "周二见", approvedDays: ["周二"] }), { blocked: true, text: null }); // code is "tue"
  assert.deepEqual(filterOutbound({ content: "周二见", approvedDays: ["tue"] }), { blocked: false, text: "周二见" });
});

test("w198d outbound 06: redacts sensitive keywords case-insensitively and across ZWJ splits", () => {
  assert.deepEqual(filterOutbound({ content: "key=sE\u200dCrEt1", sensitiveKeywords: ["secret1"] }), { blocked: false, text: "key=[REDACTED]" });
});

test("w198d outbound 07: escapes regex metacharacters in sensitive keywords", () => {
  assert.deepEqual(filterOutbound({ content: "match a.b+c(d) here", sensitiveKeywords: ["a.b+c(d)"] }), { blocked: false, text: "match [REDACTED] here" });
  assert.deepEqual(filterOutbound({ content: "match axbXc(d) here", sensitiveKeywords: ["a.b+c(d)"] }), { blocked: false, text: "match axbXc(d) here" });
});

test("w198d outbound 08: tolerates non-array approvedDays and sensitiveKeywords", () => {
  assert.deepEqual(filterOutbound({ content: "Monday", approvedDays: "mon" as never }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "hello", sensitiveKeywords: "secret" as never }), { blocked: false, text: "hello" });
});

test("w198d outbound 09: property - empty approvedDays blocks every weekday token", () => {
  const days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  fc.assert(
    fc.property(fc.constantFrom(...days), fc.stringMatching(/^[a-z0-9 ]{0,12}$/), (day, pad) => {
      assert.deepEqual(filterOutbound({ content: `${pad} ${day} ${pad}`, approvedDays: [] }), { blocked: true, text: null });
    }),
    { seed: 19808, numRuns: 30 },
  );
});

test("w198d outbound 10: property - redacted output never contains sensitive keyword substring", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9]{4,12}$/), (kw) => {
      const res = filterOutbound({ content: `prefix ${kw} mid ${kw.toUpperCase()} suffix`, sensitiveKeywords: [kw] });
      assert.equal(res.blocked, false);
      assert.equal(res.text?.toLowerCase().includes(kw.toLowerCase()), false);
    }),
    { seed: 19809, numRuns: 30 },
  );
});

test("w198d outbound 11: single-character sensitive keyword does not over-redact", () => {
  assert.deepEqual(filterOutbound({ content: "alpha beta", sensitiveKeywords: ["a"] }), { blocked: false, text: "alpha beta" });
});

test("w198d outbound 12: undefined approvedDays skips weekday filtering", () => {
  assert.deepEqual(filterOutbound({ content: "Monday Tuesday 周五" }), { blocked: false, text: "Monday Tuesday 周五" });
});

// ---------------------------------------------------------------------------
// 9. outboxRetry.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d outbox 01: initially allows run with zero retryAt", () => {
  const p = new OutboxRetryPolicy({ now: () => 100 });
  assert.equal(p.canRun(), true);
  assert.equal(p.nextRetryAt(), 0);
});

test("w198d outbox 02: throwing clock falls back safely to 0", () => {
  const p = new OutboxRetryPolicy({ now: () => { throw new Error("clock boom"); } });
  assert.equal(p.canRun(), true);
  p.failure();
  assert.ok(Number.isFinite(p.nextRetryAt()) && p.nextRetryAt() > 0);
  assert.equal(p.canRun(), false);
});

test("w198d outbox 03: negative, NaN, and Infinity clocks stay non-negative finite", () => {
  let t = -100;
  const p = new OutboxRetryPolicy({ now: () => t, baseDelayMs: 100, capDelayMs: 500, random: () => 0.5 });
  assert.equal(p.canRun(), true);
  p.failure();
  assert.ok(Number.isFinite(p.nextRetryAt()) && p.nextRetryAt() <= 500);
  t = NaN;
  assert.equal(p.canRun(), false);
  t = Infinity;
  assert.equal(p.canRun(), false);
});

test("w198d outbox 04: huge finite clock clamps to MAX_SAFE_INTEGER with no Infinity lockout", () => {
  const p = new OutboxRetryPolicy({ now: () => 1e308, baseDelayMs: 1_000, capDelayMs: 5_000, random: () => 0.5 });
  p.failure();
  assert.equal(p.nextRetryAt(), Number.MAX_SAFE_INTEGER);
  assert.equal(Number.isFinite(p.nextRetryAt()), true);
});

test("w198d outbox 05: backwards clock never shrinks high-water mark", () => {
  let t = 1_000;
  const p = new OutboxRetryPolicy({ now: () => t, baseDelayMs: 100, capDelayMs: 500, random: () => 1 });
  p.failure();
  const target = p.nextRetryAt();
  t = 10;
  assert.equal(p.canRun(), false);
  t = target;
  assert.equal(p.canRun(), true);
});

test("w198d outbox 06: success resets retry gate immediately", () => {
  let t = 10;
  const p = new OutboxRetryPolicy({ now: () => t, baseDelayMs: 1_000, capDelayMs: 10_000, random: () => 1 });
  p.failure();
  assert.equal(p.canRun(), false);
  p.success();
  assert.equal(p.nextRetryAt(), 0);
  assert.equal(p.canRun(), true);
});

test("w198d outbox 07: buggy random callbacks (NaN, -5, 99, throwing) stay bounded", () => {
  for (const r of [() => NaN, () => -5, () => 99, () => { throw new Error("rng"); }]) {
    const p = new OutboxRetryPolicy({ now: () => 0, baseDelayMs: 100, capDelayMs: 200, random: r });
    p.failure();
    assert.ok(p.nextRetryAt() >= 50 && p.nextRetryAt() <= 200);
  }
});

test("w198d outbox 08: repeated failures never exceed cap delay per step", () => {
  let t = 0;
  const p = new OutboxRetryPolicy({ now: () => t, baseDelayMs: 100, capDelayMs: 400, random: () => 1 });
  for (let i = 0; i < 20; i++) {
    p.failure();
    assert.ok(p.nextRetryAt() - t <= 400);
    t = p.nextRetryAt();
  }
});

test("w198d outbox 09: mutated negative/NaN internal failures recover on failure()", () => {
  const p = new OutboxRetryPolicy({ now: () => 0, baseDelayMs: 100, capDelayMs: 500, random: () => 0 });
  (p as unknown as { failures: number }).failures = NaN;
  p.failure();
  assert.ok(Number.isFinite(p.nextRetryAt()) && p.nextRetryAt() >= 50);
});

test("w198d outbox 10: retryAt is monotonic across consecutive failures at fixed time", () => {
  const p = new OutboxRetryPolicy({ now: () => 500, baseDelayMs: 100, capDelayMs: 1_000, random: () => 0.1 });
  let prev = 0;
  for (let i = 0; i < 10; i++) {
    p.failure();
    assert.ok(p.nextRetryAt() >= prev);
    prev = p.nextRetryAt();
  }
});

test("w198d outbox 11: property - arbitrary failure/success/clock sequences stay finite and safe", () => {
  fc.assert(
    fc.property(
      fc.array(fc.record({ op: fc.constantFrom("f", "s", "c"), dt: fc.integer({ min: -500, max: 2_000 }) }), { minLength: 1, maxLength: 40 }),
      (ops) => {
        let now = 0;
        const p = new OutboxRetryPolicy({ now: () => now, baseDelayMs: 50, capDelayMs: 500, random: () => 0.5 });
        for (const { op, dt } of ops) {
          now += dt;
          if (op === "f") {
            const before = p.nextRetryAt();
            p.failure();
            assert.ok(Number.isFinite(p.nextRetryAt()));
            assert.ok(p.nextRetryAt() >= before);
            assert.ok(p.nextRetryAt() <= Number.MAX_SAFE_INTEGER);
          } else if (op === "s") {
            p.success();
            assert.equal(p.nextRetryAt(), 0);
          } else {
            assert.equal(typeof p.canRun(), "boolean");
          }
        }
      },
    ),
    { seed: 19810, numRuns: 30 },
  );
});

test("w198d outbox 12: handles NaN baseDelayMs and capDelayMs options", () => {
  const p = new OutboxRetryPolicy({ now: () => 0, baseDelayMs: NaN, capDelayMs: -1, random: () => 0.5 });
  p.failure();
  assert.ok(Number.isFinite(p.nextRetryAt()) && p.nextRetryAt() >= 1);
});

// ---------------------------------------------------------------------------
// 10. outgoingRequest.ts (10 tests)
// ---------------------------------------------------------------------------

test("w198d outgoing 01: rejects null, non-object, and array inputs cleanly", () => {
  for (const bad of [null, undefined, "str", []]) {
    assert.deepEqual(buildRequestEnvelope(bad as never, ADDR_A), { ok: false, reason: "bad_address" });
  }
});

test("w198d outgoing 02: handles non-string selfAddress without throwing", () => {
  const res = buildRequestEnvelope({ to: ADDR_B, scope: "task.run", purpose: "run", date_from: "2026-12-01", date_to: "2026-12-02" }, null as never);
  assert.equal(res.ok, true);
});

test("w198d outgoing 03: detects self_request even when selfAddress has whitespace padding", () => {
  const res = buildRequestEnvelope(
    { to: `  ${ADDR_A.toUpperCase()}  `, scope: "task.run", purpose: "run", date_from: "2026-12-01", date_to: "2026-12-02" },
    ` ${ADDR_A} `,
  );
  assert.deepEqual(res, { ok: false, reason: "self_request" });
});

test("w198d outgoing 04: rejects unknown scope", () => {
  assert.deepEqual(
    buildRequestEnvelope({ to: ADDR_B, scope: "payment.send", purpose: "pay", date_from: "2026-12-01", date_to: "2026-12-02" }, ADDR_A),
    { ok: false, reason: "unknown_scope" },
  );
});

test("w198d outgoing 05: rejects reversed and invalid date ranges", () => {
  assert.deepEqual(
    buildRequestEnvelope({ to: ADDR_B, scope: "task.run", purpose: "ok", date_from: "2026-12-05", date_to: "2026-12-01" }, ADDR_A),
    { ok: false, reason: "bad_range" },
  );
});

test("w198d outgoing 06: rejects purpose > 280 chars", () => {
  assert.deepEqual(
    buildRequestEnvelope({ to: ADDR_B, scope: "task.run", purpose: "a".repeat(281), date_from: "2026-12-01", date_to: "2026-12-02" }, ADDR_A),
    { ok: false, reason: "purpose_too_long" },
  );
});

test("w198d outgoing 07: rejects control chars in purpose", () => {
  assert.deepEqual(
    buildRequestEnvelope({ to: ADDR_B, scope: "task.run", purpose: "hi\u202e", date_from: "2026-12-01", date_to: "2026-12-02" }, ADDR_A),
    { ok: false, reason: "bad_purpose" },
  );
});

test("w198d outgoing 08: rejects invalid recipient address", () => {
  assert.deepEqual(
    buildRequestEnvelope({ to: "0x123", scope: "task.run", purpose: "hi", date_from: "2026-12-01", date_to: "2026-12-02" }, ADDR_A),
    { ok: false, reason: "bad_address" },
  );
});

test("w198d outgoing 09: accepts valid request and normalizes recipient lowercase", () => {
  const res = buildRequestEnvelope(
    { to: ADDR_B.toUpperCase(), scope: "calendar.free_busy", purpose: "  sync  ", date_from: "2026-12-01", date_to: "2026-12-02" },
    ADDR_A,
  );
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.equal(res.envelope.to, ADDR_B);
    assert.equal(res.envelope.purpose, "sync");
    assert.match(res.envelope.request_id, /^[0-9a-f-]{36}$/);
  }
});

test("w198d outgoing 10: property - distinct peer addresses never trigger self_request", () => {
  fc.assert(
    fc.property(hexAddrArb, hexAddrArb, (a, b) => {
      const res = buildRequestEnvelope(
        { to: b, scope: "task.run", purpose: "check", date_from: "2026-12-01", date_to: "2026-12-02" },
        a,
      );
      if (a === b) assert.deepEqual(res, { ok: false, reason: "self_request" });
      else assert.equal(res.ok, true);
    }),
    { seed: 19811, numRuns: 30 },
  );
});

// ---------------------------------------------------------------------------
// 11. pairingCredentials.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d pairing 01: recordPairingKeys rejects invalid stateDir, seatId, and magic keys", async () => {
  const map = new Map([["XMTP_WALLET_KEY", "k1"]]);
  await assert.rejects(() => recordPairingKeys("", "seat-1", map, ["XMTP_WALLET_KEY"]), /invalid_pairing_keys/);
  await assert.rejects(() => recordPairingKeys("/tmp/x\0y", "seat-1", map, ["XMTP_WALLET_KEY"]), /invalid_pairing_keys/);
  await assert.rejects(() => recordPairingKeys("/tmp/ok", "seat\n1", map, ["XMTP_WALLET_KEY"]), /invalid_pairing_keys/);
  await assert.rejects(() => recordPairingKeys("/tmp/ok", "seat-1", map, ["__proto__"]), /invalid_pairing_keys/);
});

test("w198d pairing 02: recordPairingKeys writes private SHA-256 digests without plaintext key", async () => {
  await withTempDir(async (dir) => {
    const secret = "dummy-wallet-value-for-hash-test-1234";
    await recordPairingKeys(dir, "seat-1", new Map([["XMTP_WALLET_KEY", secret]]), ["XMTP_WALLET_KEY"]);
    const raw = await readFile(path.join(dir, "pairing-keys.json"), "utf8");
    assert.equal(raw.includes(secret), false);
    const parsed = JSON.parse(raw) as { seatId: string; keys: Record<string, string> };
    assert.equal(parsed.seatId, "seat-1");
    assert.match(parsed.keys.XMTP_WALLET_KEY, /^[0-9a-f]{64}$/);
  });
});

test("w198d pairing 03: rotatePairingToken rejects invalid envFile and non-string inputs", async () => {
  await assert.rejects(() => rotatePairingToken({ envFile: "", seatId: "s", previousToken: "a", nextToken: "b" }), /invalid_pairing_token_rotation/);
  await assert.rejects(() => rotatePairingToken({ envFile: "/tmp/a\0b", seatId: "s", previousToken: "a", nextToken: "b" }), /invalid_pairing_token_rotation/);
  await assert.rejects(() => rotatePairingToken({ envFile: "/tmp/a", seatId: 1 as never, previousToken: "a", nextToken: "b" }), /invalid_pairing_token_rotation/);
});

test("w198d pairing 04: rotatePairingToken rejects CR/LF, NUL, and quote/hash injection", async () => {
  for (const next of ["a\nb", "a\0b", "a'b", 'a"b', "a`b", "a#b"]) {
    await assert.rejects(
      () => rotatePairingToken({ envFile: "/tmp/env", seatId: "s", previousToken: "old", nextToken: next }),
      /invalid_pairing_token_rotation/,
    );
  }
});

test("w198d pairing 05: rotatePairingToken atomically rotates token and reports already_rotated", async () => {
  await withTempDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, "MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=old_tok_1\nHUB_TOKEN=old_tok_1\n", { mode: 0o600 });
    assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: "old_tok_1", nextToken: "new_tok_2" }), "rotated");
    assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: "old_tok_1", nextToken: "new_tok_2" }), "already_rotated");
    const contents = await readFile(envFile, "utf8");
    assert.equal(contents.includes("old_tok_1"), false);
    assert.equal(contents.includes("new_tok_2"), true);
  });
});

test("w198d pairing 06: rotatePairingToken refuses multi-seat or mismatched seatId", async () => {
  await withTempDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, "MAPR_SEAT_ID=s1\nMAPR_SEAT_ID=s2\nMAPR_AGENT_TOKEN=old\n", { mode: 0o600 });
    assert.equal(await rotatePairingToken({ envFile, seatId: "s1", previousToken: "old", nextToken: "new" }), "not_applicable");
    await writeFile(envFile, "MAPR_SEAT_ID=s2\nMAPR_AGENT_TOKEN=old\n", { mode: 0o600 });
    assert.equal(await rotatePairingToken({ envFile, seatId: "s1", previousToken: "old", nextToken: "new" }), "not_applicable");
  });
});

test("w198d pairing 07: clearRevokedPairing safely ignores invalid/control args", async () => {
  await clearRevokedPairing({ envFile: "", stateDir: "/tmp", seatId: "s", token: "t" });
  await clearRevokedPairing({ envFile: "/tmp/a", stateDir: "/tmp\0b", seatId: "s", token: "t" });
  await clearRevokedPairing({ envFile: "/tmp/a", stateDir: "/tmp", seatId: "s\n1", token: "t" });
});

test("w198d pairing 08: clearRevokedPairing removes only owned keys and seat tokens", async () => {
  await withTempDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    const ownedVal = "owned-key-value";
    const userVal = "user-kept-key-value";
    await recordPairingKeys(dir, "seat-1", new Map([["XMTP_WALLET_KEY", ownedVal]]), ["XMTP_WALLET_KEY"]);
    await writeFile(
      envFile,
      `MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=tok-1\nXMTP_WALLET_KEY=${ownedVal}\nXMTP_DB_ENCRYPTION_KEY=${userVal}\nCUSTOM=keep\n`,
      { mode: 0o600 },
    );
    await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "tok-1" });
    const text = await readFile(envFile, "utf8");
    assert.equal(text.includes(ownedVal), false);
    assert.equal(text.includes("tok-1"), false);
    assert.equal(text.includes(userVal), true);
    assert.equal(text.includes("CUSTOM=keep"), true);
  });
});

test("w198d pairing 09: clearRevokedPairing refuses to delete unowned keys when ownership file has __proto__", async () => {
  await withTempDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    const val = "val-keep";
    await writeFile(
      path.join(dir, "pairing-keys.json"),
      '{"seatId":"seat-1","keys":{"XMTP_WALLET_KEY":"dummy"},"__proto__":{"polluted":true}}',
      { mode: 0o600 },
    );
    await writeFile(envFile, `MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=tok-1\nXMTP_WALLET_KEY=${val}\n`, { mode: 0o600 });
    await clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "tok-1" });
    const text = await readFile(envFile, "utf8");
    assert.equal(text.includes(val), true);
  });
});

test("w198d pairing 10: explicitRevocation accepts only exact 401/403 revocation markers", () => {
  assert.equal(explicitRevocation(401, { detail: "revoked" }), true);
  assert.equal(explicitRevocation(403, { detail: { code: "invalidated" } }), true);
  assert.equal(explicitRevocation(500, { detail: "revoked" }), false);
  assert.equal(explicitRevocation(401, { detail: "temporary error" }), false);
  assert.equal(explicitRevocation(401, Object.create({ detail: "revoked" })), false);
  assert.equal(explicitRevocation(401, { detail: Object.create({ code: "revoked" }) }), false);
});

test("w198d pairing 11: clearRevokedPairing refuses insecure permissions on env file", async () => {
  await withTempDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, "MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=tok-1\n", { mode: 0o644 });
    await assert.rejects(() => clearRevokedPairing({ envFile, stateDir: dir, seatId: "seat-1", token: "tok-1" }), /insecure_pairing_file/);
  });
});

test("w198d pairing 12: property - rotatePairingToken rejects non-printable tokens", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 31 }), async (code) => {
      const bad = `tok${String.fromCharCode(code)}x`;
      await assert.rejects(
        () => rotatePairingToken({ envFile: "/tmp/env", seatId: "s", previousToken: "a", nextToken: bad }),
        /invalid_pairing_token_rotation/,
      );
    }),
    { seed: 19812, numRuns: 20 },
  );
});

// ---------------------------------------------------------------------------
// 12. policy.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d policy 01: defaultPolicy is empty allow and 14 max_range_days", () => {
  assert.deepEqual(defaultPolicy(), { allow: {}, max_range_days: 14 });
});

test("w198d policy 02: normalizePolicy ignores array allow and prototype-inherited allow/rules", () => {
  assert.deepEqual(normalizePolicy({ allow: ["not-an-object"] }).allow, {});
  const protoPol = Object.create({ allow: { [ADDR_A]: ["task.run"] }, rules: { house: { "*": "allow" } } });
  const norm = normalizePolicy(protoPol);
  assert.deepEqual(norm.allow, {});
  assert.equal(norm.rules, undefined);
});

test("w198d policy 03: normalizePolicy handles null/empty/boolean max_range_days as conservative default 14", () => {
  assert.equal(normalizePolicy({ max_range_days: null }).max_range_days, 14);
  assert.equal(normalizePolicy({ max_range_days: "" }).max_range_days, 14);
  assert.equal(normalizePolicy({ max_range_days: false }).max_range_days, 14);
  assert.equal(normalizePolicy({ max_range_days: 0 }).max_range_days, 1);
  assert.equal(normalizePolicy({ max_range_days: -5 }).max_range_days, 1);
  assert.equal(normalizePolicy({ max_range_days: 32 }).max_range_days, 14);
  assert.equal(normalizePolicy({ max_range_days: 7.9 }).max_range_days, 7);
});

test("w198d policy 04: normalizePolicy drops duplicate mixed-case addresses fail-closed", () => {
  const norm = normalizePolicy({ allow: { [ADDR_A]: ["task.run"], [ADDR_A.toUpperCase()]: ["calendar.free_busy"] } });
  assert.equal(norm.allow[ADDR_A], undefined);
});

test("w198d policy 05: loadPolicy rejects empty and NUL paths", async () => {
  await assert.rejects(() => loadPolicy(""), /invalid_policy_path/);
  await assert.rejects(() => loadPolicy("/tmp/a\0b.json"), /invalid_policy_path/);
});

test("w198d policy 06: loadPolicy returns defaultPolicy when file missing", async () => {
  await withTempDir(async (dir) => {
    assert.deepEqual(await loadPolicy(path.join(dir, "policy.json")), defaultPolicy());
  });
});

test("w198d policy 07: checkScopeConstraints allows constraintless task.run and denies unknown scope", () => {
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "task.run" }), { ok: true });
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "payment.send" }), { ok: false, reason: "out_of_scope" });
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: 123 as never }), { ok: false, reason: "out_of_scope" });
});

test("w198d policy 08: checkScopeConstraints rejects array and prototype-inherited constraints", () => {
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "calendar.free_busy", constraints: [] }), { ok: false, reason: "out_of_scope" });
  const inherited = Object.create({ date_from: "2026-12-01", date_to: "2026-12-02" });
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "calendar.free_busy", constraints: inherited }), { ok: false, reason: "out_of_scope" });
  const inheritedQ = Object.create({ query: "invoice" });
  inheritedQ.date_from = "2026-12-01";
  inheritedQ.date_to = "2026-12-02";
  assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "email.receipt", constraints: inheritedQ }), { ok: false, reason: "out_of_scope" });
});

test("w198d policy 09: checkScopeConstraints rejects non-leap, unpadded, reversed, and over-range dates", () => {
  for (const [f, t] of [["2025-02-29", "2025-03-01"], ["2026-1-01", "2026-01-02"], ["2026-12-10", "2026-12-01"], ["2026-12-01", "2026-12-20"]]) {
    assert.deepEqual(checkScopeConstraints(defaultPolicy(), { scope: "calendar.free_busy", constraints: { date_from: f, date_to: t } }), { ok: false, reason: "out_of_scope" });
  }
});

test("w198d policy 10: checkScopeConstraints rejects empty or control-char email.receipt query", () => {
  for (const q of ["", "   ", "ok\nline", "a".repeat(201)]) {
    assert.deepEqual(
      checkScopeConstraints(defaultPolicy(), { scope: "email.receipt", constraints: { query: q, date_from: "2026-12-01", date_to: "2026-12-02" } }),
      { ok: false, reason: "out_of_scope" },
    );
  }
});

test("w198d policy 11: checkScopeConstraints rejects policy max_range_days outside 1..31", () => {
  assert.deepEqual(
    checkScopeConstraints({ allow: {}, max_range_days: 32 }, { scope: "calendar.free_busy", constraints: { date_from: "2026-12-01", date_to: "2026-12-01" } }),
    { ok: false, reason: "out_of_scope" },
  );
});

test("w198d policy 12: property - normalizePolicy always yields integer max_range_days in 1..31", () => {
  fc.assert(
    fc.property(fc.anything(), (rawDays) => {
      const p = normalizePolicy({ max_range_days: rawDays });
      assert.ok(Number.isInteger(p.max_range_days));
      assert.ok(p.max_range_days >= 1 && p.max_range_days <= 31);
    }),
    { seed: 19813, numRuns: 50 },
  );
});

// ---------------------------------------------------------------------------
// 13. revocations.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d revocations 01: RevocationStore.has/remove safe on non-string args", async () => {
  await withTempDir(async (dir) => {
    const store = new RevocationStore(path.join(dir, "rev.json"));
    assert.equal(store.has(null as never, "g1"), false);
    assert.equal(store.has(ADDR_A, 123 as never), false);
    await store.remove(null as never, "g1");
    await store.remove(ADDR_A, undefined as never);
  });
});

test("w198d revocations 02: RevocationStore.load rejects magic prototype keys", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "rev.json");
    await writeFile(file, `[{"address":"${ADDR_A}","at":"${NOW_ISO}","sender":"${ADDR_B}","conversation_id":"g1","__proto__":{"x":1}}]`, { mode: 0o600 });
    const store = new RevocationStore(file);
    await assert.rejects(() => store.load(), /corrupt/);
  });
});

test("w198d revocations 03: RevocationStore.add rejects overlong or control at timestamp", async () => {
  await withTempDir(async (dir) => {
    const store = new RevocationStore(path.join(dir, "rev.json"));
    await assert.rejects(() => store.add({ address: ADDR_A, sender: ADDR_B, conversation_id: "g1", at: "x".repeat(65) }), /invalid_revocation_entry/);
    await assert.rejects(() => store.add({ address: ADDR_A, sender: ADDR_B, conversation_id: "g1", at: "2026\n" }), /invalid_revocation_entry/);
  });
});

test("w198d revocations 04: RevocationStore overflow fails closed across evictions", async () => {
  await withTempDir(async (dir) => {
    const store = new RevocationStore(path.join(dir, "rev.json"), { maxEntries: 1 });
    await store.add({ address: ADDR_A, sender: ADDR_B, conversation_id: "g1", at: NOW_ISO });
    await store.add({ address: ADDR_C, sender: ADDR_B, conversation_id: "g2", at: NOW_ISO });
    assert.equal(store.has(ADDR_A, "g1"), true);
    assert.equal(store.has(ADDR_C, "g2"), true);
  });
});

test("w198d revocations 05: RevocationDedup.seenOnce rejects empty, non-string, overlong, and control IDs", () => {
  const dedup = new RevocationDedup({ maxSeen: 10 });
  assert.equal(dedup.seenOnce(""), false);
  assert.equal(dedup.seenOnce(123 as never), false);
  assert.equal(dedup.seenOnce("a".repeat(257)), false);
  assert.equal(dedup.seenOnce("a\nb"), false);
  assert.equal(dedup.seenOnce("req-1"), true);
  assert.equal(dedup.seenOnce("req-1"), false);
});

test("w198d revocations 06: RevocationDedup enforces global/address rate limits and handles clock jump back", () => {
  const dedup = new RevocationDedup({ verifyIntervalMs: 10_000, globalVerifyIntervalMs: 1_000 });
  assert.equal(dedup.verifyAllowed(ADDR_A, 5_000), true);
  dedup.markVerify(ADDR_A, 5_000);
  assert.equal(dedup.verifyAllowed(ADDR_B, 5_500), false);
  assert.equal(dedup.verifyAllowed(ADDR_B, 6_000), true);
  assert.equal(dedup.verifyAllowed(ADDR_A, 6_000), false);
  assert.equal(dedup.verifyAllowed(ADDR_A, 1_000), true); // backwards clock resets
});

test("w198d revocations 07: RevocationRetries validates constructor options", () => {
  assert.throws(() => new RevocationRetries({ maxAttempts: 0 }), /invalid_revocation_retry_options/);
  assert.throws(() => new RevocationRetries({ maxPending: 5_000 }), /invalid_revocation_retry_options/);
  assert.throws(() => new RevocationRetries({ baseDelayMs: -1 }), /invalid_revocation_retry_options/);
});

test("w198d revocations 08: RevocationRetries.load rejects non-string conversationId", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "retries.json");
    await writeJsonSecure(file, [{ address: ADDR_A, sender: ADDR_B, conversationId: 123, requestId: "r1", attempts: 0, nextAttemptAt: 0 }]);
    const retries = new RevocationRetries({ file });
    await assert.rejects(() => retries.load(), /corrupt/);
  });
});

test("w198d revocations 09: RevocationRetries fail/stall/defer/done lifecycle", async () => {
  const retries = new RevocationRetries({ maxAttempts: 2, baseDelayMs: 100, stalledDelayMs: 5_000 });
  const item = { address: ADDR_A, conversationId: "g1", sender: ADDR_B, requestId: "r1" };
  assert.equal(await retries.schedule(item, 1_000), true);
  const due = retries.due(1_000);
  assert.equal(due.length, 1);
  assert.equal(await retries.fail(due[0], 1_000), true);
  assert.equal(await retries.fail(due[0], 1_200), false); // stalled
  assert.equal(retries.due(1_200).length, 0);
  assert.equal(retries.due(6_200).length, 1);
  await retries.done(due[0]);
  assert.equal(retries.size(), 0);
});

test("w198d revocations 10: applyMemberRevoked ignores malformed input safely", async () => {
  await withTempDir(async (dir) => {
    const res = await applyMemberRevoked(null as never, {
      activeGroupId: () => "g1",
      getConversation: async () => null,
      syncAll: async () => {},
      policy: defaultPolicy(),
      allowedSenders: [],
      revoked: new RevocationStore(path.join(dir, "rev.json")),
      dedup: new RevocationDedup(),
      now: () => new Date(NOW_MS),
    });
    assert.equal(res.outcome, "ignored_context");
  });
});

test("w198d revocations 11: applyMemberRevoked ignores prototype-inherited policy.allow", async () => {
  await withTempDir(async (dir) => {
    const inheritedPolicy = { allow: Object.create({ [ADDR_A]: ["task.run"] }), max_range_days: 14 };
    const res = await applyMemberRevoked(
      { address: ADDR_A, conversationId: "g1", sender: ADDR_B, requestId: "req-1" },
      {
        activeGroupId: () => "g1",
        getConversation: async () => null,
        syncAll: async () => {},
        policy: inheritedPolicy,
        allowedSenders: [],
        revoked: new RevocationStore(path.join(dir, "rev.json")),
        dedup: new RevocationDedup(),
        now: () => new Date(NOW_MS),
      },
    );
    assert.equal(res.outcome, "no_revocable_state");
  });
});

test("w198d revocations 12: property - RevocationDedup window never exceeds maxSeen", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 15 }), fc.array(fc.stringMatching(/^[a-z0-9]{1,8}$/), { minLength: 1, maxLength: 40 }), (maxSeen, ids) => {
      const dedup = new RevocationDedup({ maxSeen });
      for (const id of ids) {
        const first = dedup.seenOnce(id);
        if (first) assert.equal(dedup.seenOnce(id), false);
      }
    }),
    { seed: 19814, numRuns: 25 },
  );
});

// ---------------------------------------------------------------------------
// 14. roomHistorySync.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d history 01: rejects invalid pageLimit and maxPages", async () => {
  const conv = { messages: async () => [] };
  const base = { conversation: conv, selfInboxId: "self", inbox: makeMockInbox(), sourceFor: () => ({ sender: ADDR_A, role: "human" as const, roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A };
  await assert.rejects(() => syncRoomHistory({ ...base, pageLimit: 0 }), /invalid_history_page_limit/);
  await assert.rejects(() => syncRoomHistory({ ...base, pageLimit: 501 }), /invalid_history_page_limit/);
  await assert.rejects(() => syncRoomHistory({ ...base, maxPages: 0 }), /invalid_history_max_pages/);
  await assert.rejects(() => syncRoomHistory({ ...base, maxPages: 101 }), /invalid_history_max_pages/);
});

test("w198d history 02: rejects negative clock and does not advance cursor when now() is NaN", async () => {
  const conv = { messages: async () => [makeHistoryMsg({ id: "m1" })] };
  const base = { conversation: conv, selfInboxId: "self", inbox: makeMockInbox(), sourceFor: () => ({ sender: ADDR_A, role: "human" as const, roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A };
  await assert.rejects(() => syncRoomHistory({ ...base, now: () => -1 }), /invalid_history_clock/);
  const nanInbox = makeMockInbox();
  await syncRoomHistory({ ...base, inbox: nanInbox, now: () => NaN });
  assert.equal(nanInbox.syncCursor, undefined);
});

test("w198d history 03: rejects corrupt prior syncCursor.sentAtNs", async () => {
  const conv = { messages: async () => [] };
  const inbox = makeMockInbox({ sentAtNs: "not-a-bigint", messageId: "m1" });
  await assert.rejects(
    () => syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS }),
    /invalid_history_sync_cursor/,
  );
});

test("w198d history 04: rejects non-array batch returned by conversation.messages", async () => {
  const conv = { messages: async () => "bad" as unknown as HistoryMessageLike[] };
  await assert.rejects(
    () => syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox: makeMockInbox(), sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS }),
    /invalid_history_batch_size/,
  );
});

test("w198d history 05: skips null/primitive entries in batch and counts skippedMalformed", async () => {
  const conv = {
    messages: async () => [null, "str", makeHistoryMsg({ id: "ok-1", content: "hi" })] as unknown as HistoryMessageLike[],
  };
  const inbox = makeMockInbox();
  const res = await syncRoomHistory({
    conversation: conv,
    selfInboxId: "self",
    inbox,
    sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }),
    isEnvelope: () => false,
    resolveSender: async () => ADDR_A,
    now: () => NOW_MS,
  });
  assert.equal(res.scanned, 3);
  assert.equal(res.captured, 1);
  assert.equal(res.skippedMalformed, 2);
});

test("w198d history 06: rejects oversized batch > fetchLimit", async () => {
  const conv = { messages: async () => [makeHistoryMsg({ id: "1" }), makeHistoryMsg({ id: "2" })] };
  await assert.rejects(
    () => syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox: makeMockInbox(), pageLimit: 1, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS }),
    /invalid_history_batch_size/,
  );
});

test("w198d history 07: rejects out-of-order timestamps inside page", async () => {
  const t1 = new Date(NOW_MS - 1_000);
  const t2 = new Date(NOW_MS - 2_000);
  const conv = { messages: async () => [makeHistoryMsg({ id: "1", sentAt: t1, sentAtNs: BigInt(t1.getTime()) * 1_000_000n }), makeHistoryMsg({ id: "2", sentAt: t2, sentAtNs: BigInt(t2.getTime()) * 1_000_000n })] };
  await assert.rejects(
    () => syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox: makeMockInbox(), sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS }),
    /invalid_history_message_order/,
  );
});

test("w198d history 08: far-future poison timestamp does not push cursor forward", async () => {
  const future = new Date(NOW_MS + 3_600_000);
  const good = new Date(NOW_MS - 5_000);
  const inbox = makeMockInbox();
  const conv = {
    messages: async () => [
      makeHistoryMsg({ id: "ok", sentAt: good, sentAtNs: BigInt(good.getTime()) * 1_000_000n }),
      makeHistoryMsg({ id: "bad", sentAt: future, sentAtNs: BigInt(future.getTime()) * 1_000_000n }),
    ],
  };
  const res = await syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS });
  assert.equal(res.skippedMalformed, 1);
  assert.equal(inbox.syncCursor?.sentAtNs, String(BigInt(good.getTime()) * 1_000_000n));
});

test("w198d history 09: skips self messages and envelopes without capturing", async () => {
  const inbox = makeMockInbox();
  const conv = {
    messages: async () => [
      makeHistoryMsg({ id: "s1", senderInboxId: "self", content: "mine" }),
      makeHistoryMsg({ id: "e1", content: "MAPR1:{}" }),
      makeHistoryMsg({ id: "o1", content: "real" }),
    ],
  };
  const res = await syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: (t) => t.startsWith("MAPR1:"), resolveSender: async () => ADDR_A, now: () => NOW_MS });
  assert.equal(res.captured, 1);
});

test("w198d history 10: aborted signal cancels before inbox.restore", async () => {
  const ac = new AbortController();
  const inbox = makeMockInbox();
  const conv = {
    messages: async () => {
      ac.abort();
      return [makeHistoryMsg({ id: "1" })];
    },
  };
  await assert.rejects(
    () => syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, signal: ac.signal, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS }),
    /abort|cancel/i,
  );
  assert.equal(inbox.restored.length, 0);
});

test("w198d history 11: malformed hidden message ID is hashed for cursor and skipped", async () => {
  const inbox = makeMockInbox();
  const conv = { messages: async () => [makeHistoryMsg({ id: "bad\u200bid", content: "hi" })] };
  const res = await syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS });
  assert.equal(res.captured, 0);
  assert.equal(res.skippedMalformed, 1);
  assert.match(inbox.syncCursor?.messageId ?? "", /^sha256:[0-9a-f]{64}$/);
});

test("w198d history 12: property - valid ascending history pages are captured exactly once", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 10 }), async (count) => {
      const msgs = Array.from({ length: count }, (_, i) => {
        const dt = new Date(NOW_MS - (count - i) * 1_000);
        return makeHistoryMsg({ id: `m-${i}`, content: `msg ${i}`, sentAt: dt, sentAtNs: BigInt(dt.getTime()) * 1_000_000n });
      });
      const inbox = makeMockInbox();
      const conv = { messages: async () => msgs };
      const res = await syncRoomHistory({ conversation: conv, selfInboxId: "self", inbox, sourceFor: () => ({ sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }), isEnvelope: () => false, resolveSender: async () => ADDR_A, now: () => NOW_MS });
      assert.equal(res.scanned, count);
      assert.equal(res.captured, count);
      assert.equal(res.skippedMalformed, 0);
    }),
    { seed: 19815, numRuns: 15 },
  );
});

// ---------------------------------------------------------------------------
// 15. roomIngress.ts (10 tests)
// ---------------------------------------------------------------------------

test("w198d ingress 01: null/non-object input drops cleanly as seat_unavailable", () => {
  assert.deepEqual(admitConversation(null as never), { kind: "drop", reason: "seat_unavailable" });
  assert.deepEqual(admitConversation(undefined as never), { kind: "drop", reason: "seat_unavailable" });
});

test("w198d ingress 02: seatUnavailable takes precedence over all flags", () => {
  assert.deepEqual(admitConversation({ seatAvailable: false, roomSeat: true, activeGroupId: "g1", conversationId: "g1", conversationActive: true, isGroup: true, dmHandoffEnabled: true }), { kind: "drop", reason: "seat_unavailable" });
});

test("w198d ingress 03: unknown conversation type dropped", () => {
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "g1", conversationActive: true, isGroup: null, dmHandoffEnabled: true }), { kind: "drop", reason: "unknown_conversation_type" });
});

test("w198d ingress 04: standalone group/dm routing", () => {
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: false, activeGroupId: null, conversationId: "g1", conversationActive: true, isGroup: true, dmHandoffEnabled: false }), { kind: "admit", channel: "standalone-group" });
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: false, activeGroupId: null, conversationId: "d1", conversationActive: null, isGroup: false, dmHandoffEnabled: false }), { kind: "admit", channel: "standalone-dm" });
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: false, activeGroupId: null, conversationId: "g1", conversationActive: false, isGroup: true, dmHandoffEnabled: false }), { kind: "drop", reason: "inactive_group" });
});

test("w198d ingress 05: dmHandoff disabled by default and admitted only when enabled", () => {
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "d1", conversationActive: true, isGroup: false, dmHandoffEnabled: false }), { kind: "drop", reason: "dm_handoff_disabled" });
  assert.deepEqual(admitConversation({ seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "d1", conversationActive: true, isGroup: false, dmHandoffEnabled: true }), { kind: "admit", channel: "dm-handoff" });
});

test("w198d ingress 06: rejects overlong, empty, hidden, and mismatched bound group IDs", () => {
  const base = { seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "g1", conversationActive: true, isGroup: true, dmHandoffEnabled: false };
  assert.deepEqual(admitConversation({ ...base, activeGroupId: null }), { kind: "drop", reason: "no_bound_group" });
  assert.deepEqual(admitConversation({ ...base, conversationId: "" }), { kind: "drop", reason: "unbound_conversation" });
  assert.deepEqual(admitConversation({ ...base, conversationId: "g".repeat(257), activeGroupId: "g".repeat(257) }), { kind: "drop", reason: "unbound_conversation" });
  assert.deepEqual(admitConversation({ ...base, conversationId: "g2" }), { kind: "drop", reason: "unbound_conversation" });
  assert.deepEqual(admitConversation({ ...base, conversationId: "g1\u200b", activeGroupId: "g1\u200b" }), { kind: "drop", reason: "unbound_conversation" });
  assert.deepEqual(admitConversation({ ...base, conversationActive: false }), { kind: "drop", reason: "inactive_group" });
  assert.deepEqual(admitConversation(base), { kind: "admit", channel: "bound-group" });
});

test("w198d ingress 07: authorizeInboundSender handles null deps and non-string sender", async () => {
  const base = { seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "g1", conversationActive: true, isGroup: true, dmHandoffEnabled: false, sender: ADDR_A };
  assert.deepEqual(await authorizeInboundSender(base, null as never), { kind: "drop", reason: "sender_not_allowed" });
  const deps = { dmHandoffSenders: [ADDR_A], allowedSenders: [ADDR_A], allowGroupMembers: false, groupMembers: new GroupMemberCache(), revoked: { has: () => false, remove: async () => {} } };
  assert.deepEqual(await authorizeInboundSender({ ...base, sender: null as never }, deps), { kind: "drop", reason: "sender_not_allowed" });
  assert.deepEqual(await authorizeInboundSender({ ...base, isGroup: false, dmHandoffEnabled: true, sender: null as never }, deps), { kind: "drop", reason: "unauthorized_dm" });
});

test("w198d ingress 08: dmHandoff uses separate whitelist and never falls back to group policy", async () => {
  const deps = { dmHandoffSenders: [ADDR_B], allowedSenders: [ADDR_A], allowGroupMembers: true, groupMembers: new GroupMemberCache(), revoked: { has: () => false, remove: async () => {} } };
  const input = { seatAvailable: true, roomSeat: true, activeGroupId: "g1", conversationId: "d1", conversationActive: true, isGroup: false, dmHandoffEnabled: true, sender: ADDR_A };
  assert.deepEqual(await authorizeInboundSender(input, deps), { kind: "drop", reason: "unauthorized_dm" });
  assert.deepEqual(await authorizeInboundSender({ ...input, sender: ADDR_B }, deps), { kind: "admit", channel: "dm-handoff" });
});

test("w198d ingress 09: ingressSkipLog sanitizes unknown reason and omits content/IDs", () => {
  const parsed = JSON.parse(ingressSkipLog("injected\nreason" as never, true)) as { event: string; reason: string; conversationKind: string };
  assert.equal(parsed.event, "room_ingress_skipped");
  assert.equal(parsed.reason, "sender_not_allowed");
  assert.equal(parsed.conversationKind, "group");
});

test("w198d ingress 10: property - ingressSkipLog always emits fixed 4-key JSON", () => {
  fc.assert(
    fc.property(fc.string(), fc.option(fc.boolean(), { nil: null }), (r, g) => {
      const obj = JSON.parse(ingressSkipLog(r as never, g)) as Record<string, unknown>;
      assert.deepEqual(Object.keys(obj).sort(), ["conversationKind", "event", "occurredAt", "reason"]);
    }),
    { seed: 19816, numRuns: 30 },
  );
});

// ---------------------------------------------------------------------------
// 16. rulesEngine.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d rules 01: normalizeRules rejects arrays and prototype-inherited house/actors", () => {
  assert.deepEqual(normalizeRules([]), { house: {}, actors: {} });
  assert.deepEqual(normalizeRules({ house: ["allow"], actors: ["x"] }), { house: {}, actors: {} });
  const proto = Object.create({ house: { "task.run": "allow" }, actors: { [ADDR_A]: { "task.run": "allow" } } });
  assert.deepEqual(normalizeRules(proto), { house: {}, actors: {} });
});

test("w198d rules 02: normalizeRules ignores magic keys, control chars, and invalid decisions", () => {
  const raw = {
    house: { "__proto__": "allow", "bad\nscope": "allow", "ok.scope": "allow", "bad.dec": "maybe" },
    actors: { "__proto__": { "a": "allow" }, [ADDR_A]: ["array"] },
  };
  const r = normalizeRules(raw);
  assert.deepEqual(r.house, { "ok.scope": "allow" });
  assert.deepEqual(r.actors, {});
});

test("w198d rules 03: isHardForbiddenScope fails closed on non-string and catches prefixes", () => {
  assert.equal(isHardForbiddenScope(null as never), true);
  assert.equal(isHardForbiddenScope(123 as never), true);
  assert.equal(isHardForbiddenScope("PAYMENT.send"), true);
  assert.equal(isHardForbiddenScope(" data.export_all "), true);
  assert.equal(isHardForbiddenScope("calendar.free_busy"), false);
});

test("w198d rules 04: decide fails closed on null/non-string inputs and magic keys", () => {
  const rules = effectiveRules(defaultPolicy());
  assert.equal(decide(rules, defaultPolicy(), null as never).decision, "cannot");
  assert.equal(decide(rules, defaultPolicy(), { actor: 1 as never, kind: "data", scope: "task.run" }).decision, "cannot");
  assert.equal(decide(rules, defaultPolicy(), { actor: ADDR_A, kind: "data", scope: "__proto__" }).decision, "cannot");
  assert.equal(decide(rules, defaultPolicy(), { actor: "constructor", kind: "data", scope: "task.run" }).decision, "cannot");
});

test("w198d rules 05: decide ignores prototype-inherited policy.allow", () => {
  const pol = { allow: Object.create({ [ADDR_A]: ["calendar.free_busy"] }), max_range_days: 14 };
  const hit = decide({ house: { "*": "cannot" }, actors: {} }, pol, { actor: ADDR_A, kind: "data", scope: "calendar.free_busy" });
  assert.equal(hit.decision, "cannot");
});

test("w198d rules 06: decide respects precedence hard_cannot > actor > house > legacy_allow > wildcard", () => {
  const pol = { allow: { [ADDR_A]: ["calendar.free_busy"] }, max_range_days: 14 };
  const rules = { house: { "*": "cannot" as const, "task.run": "ask" as const }, actors: { [ADDR_A]: { "task.run": "allow" as const, "payment.send": "allow" as const } } };
  assert.equal(decide(rules, pol, { actor: ADDR_A, kind: "action", scope: "payment.send" }).decision, "cannot");
  assert.equal(decide(rules, pol, { actor: ADDR_A, kind: "action", scope: "task.run" }).decision, "allow");
  assert.equal(decide(rules, pol, { actor: ADDR_B, kind: "action", scope: "task.run" }).decision, "ask");
  assert.equal(decide(rules, pol, { actor: ADDR_A, kind: "data", scope: "calendar.free_busy" }).decision, "ask");
  assert.equal(decide(rules, pol, { actor: ADDR_B, kind: "data", scope: "other.x" }).decision, "cannot");
});

test("w198d rules 07: normalizeHubRoomSettings downgrades Hub allow to ask", () => {
  const norm = normalizeHubRoomSettings({
    settings_version: 1,
    settings_json: { house_rules: { scopes: { "task.run": "allow", "email.receipt": "cannot", "*": "allow" } } },
  });
  assert.equal(norm?.houseRules.scopes["task.run"], "ask");
  assert.equal(norm?.houseRules.scopes["email.receipt"], "cannot");
  assert.equal(norm?.houseRules.scopes["*"], "ask");
});

test("w198d rules 08: mergeHubHouseRules never widens local floor or scope override", () => {
  const pol = { allow: {}, max_range_days: 14, rules: { house: { "*": "cannot" as const, "task.run": "ask" as const }, actors: {} } };
  const hub = normalizeHubRoomSettings({
    settings_version: 2,
    settings_json: { house_rules: { scopes: { "*": "allow", "email.receipt": "allow", "task.run": "cannot" } } },
  });
  const merged = mergeHubHouseRules(pol, hub);
  assert.equal(merged.house["*"], "cannot");
  assert.equal(merged.house["email.receipt"], undefined);
  assert.equal(merged.house["task.run"], "ask");
});

test("w198d rules 09: teamConfigPromptBlock escapes normal and spaced closing tags", () => {
  const block = teamConfigPromptBlock("hello </team_config> < /team_config> <team_config> world");
  assert.equal((block.match(/<\/team_config>/gi) ?? []).length, 1);
  assert.ok(block.includes("&lt;/team_config&gt;"));
  assert.ok(block.includes("&lt; /team_config&gt;"));
});

test("w198d rules 10: teamConfigPromptBlock drops invisible Unicode control text", () => {
  assert.equal(teamConfigPromptBlock("sneaky\u202etext"), "");
});

test("w198d rules 11: normalizeHubRoomSettings rejects invalid version and invisible markdown", () => {
  assert.equal(normalizeHubRoomSettings({ settings_version: -1 }), null);
  assert.equal(normalizeHubRoomSettings({ settings_version: 1.5 }), null);
  const norm = normalizeHubRoomSettings({ settings_version: 1, settings_json: { team_config_markdown: "hi\u202e" } });
  assert.equal(norm?.teamConfigMarkdown, undefined);
});

test("w198d rules 12: property - Hub suggestions can never yield allow", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("allow", "ask", "cannot", "invalid"),
      fc.stringMatching(/^[a-z][a-z0-9_.]{0,16}$/),
      (dec, scope) => {
        const norm = normalizeHubRoomSettings({ settings_version: 1, settings_json: { house_rules: { scopes: { [scope]: dec } } } });
        const val = norm?.houseRules.scopes[scope];
        assert.notEqual(val, "allow");
      },
    ),
    { seed: 19817, numRuns: 40 },
  );
});

// ---------------------------------------------------------------------------
// 17. secureFile.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d secureFile 01: writeTextSecure rejects empty, NUL, trailing-slash, dot, dotdot", async () => {
  for (const bad of ["", "/tmp/a\0b", "/tmp/dir/", ".", "..", 123 as unknown as string]) {
    await assert.rejects(() => writeTextSecure(bad, "hi"), /unsafe_write_path/);
  }
});

test("w198d secureFile 02: writeTextSecure writes 0600 file inside 0700 dir", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "sub", "data.txt");
    await writeTextSecure(file, "secret-data");
    assert.equal((await lstat(path.dirname(file))).mode & 0o077, 0);
    assert.equal((await lstat(file)).mode & 0o077, 0);
    assert.equal(await readFile(file, "utf8"), "secret-data");
  });
});

test("w198d secureFile 03: writeTextSecure refuses symlinked parent directory", async () => {
  await withTempDir(async (dir) => {
    const real = path.join(dir, "real");
    const sym = path.join(dir, "sym");
    await mkdir(real, { mode: 0o700 });
    await symlink(real, sym);
    await assert.rejects(() => writeTextSecure(path.join(sym, "x.txt"), "hi"), /unsafe_write_directory/);
  });
});

test("w198d secureFile 04: writeTextSecureExclusive fails closed with EEXIST", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "once.txt");
    await writeTextSecureExclusive(file, "first");
    await assert.rejects(() => writeTextSecureExclusive(file, "second"), (err: NodeJS.ErrnoException) => err.code === "EEXIST");
    assert.equal(await readFile(file, "utf8"), "first");
  });
});

test("w198d secureFile 05: appendStateFileNoFollow rejects invalid paths and symlinked parent dir", async () => {
  for (const bad of ["", "/tmp/a\0b", "/tmp/dir/", ".", ".."]) {
    await assert.rejects(() => appendStateFileNoFollow(bad, "line\n"), /unsafe_write_path/);
  }
  await withTempDir(async (dir) => {
    const real = path.join(dir, "real");
    const sym = path.join(dir, "sym");
    await mkdir(real, { mode: 0o700 });
    await symlink(real, sym);
    await assert.rejects(() => appendStateFileNoFollow(path.join(sym, "log.jsonl"), "x\n"), /symlink/);
  });
});

test("w198d secureFile 06: appendStateFileNoFollow rejects symlink target and hardlink", async () => {
  await withTempDir(async (dir) => {
    const target = path.join(dir, "target.jsonl");
    const sym = path.join(dir, "sym.jsonl");
    const hard = path.join(dir, "hard.jsonl");
    await writeFile(target, "a\n", { mode: 0o600 });
    await symlink(target, sym);
    await assert.rejects(() => appendStateFileNoFollow(sym, "b\n"));
    await link(target, hard);
    await assert.rejects(() => appendStateFileNoFollow(target, "c\n"), /hardlink/);
  });
});

test("w198d secureFile 07: readStateFileNoFollow rejects empty and NUL paths", async () => {
  await assert.rejects(() => readStateFileNoFollow("", "test", 100), /unsafe_read_path/);
  await assert.rejects(() => readStateFileNoFollow("/tmp/a\0b", "test", 100), /unsafe_read_path/);
});

test("w198d secureFile 08: readStateFileNoFollow rejects invalid and unsafe huge maxBytes", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "f.txt");
    await writeFile(file, "ok", { mode: 0o600 });
    for (const bad of [0, -1, 1.5, NaN, Infinity, 1e20]) {
      await assert.rejects(() => readStateFileNoFollow(file, "test", bad), /invalid_state_file_max_bytes/);
    }
  });
});

test("w198d secureFile 09: readStateFileNoFollow rejects symlink final and symlink ancestor", async () => {
  await withTempDir(async (dir) => {
    const real = path.join(dir, "real");
    const symDir = path.join(dir, "symdir");
    await mkdir(real, { mode: 0o700 });
    const file = path.join(real, "f.txt");
    await writeFile(file, "ok", { mode: 0o600 });
    await symlink(real, symDir);
    await assert.rejects(() => readStateFileNoFollow(path.join(symDir, "f.txt"), "test", 100), /symlink/);
    const symFile = path.join(dir, "sym.txt");
    await symlink(file, symFile);
    await assert.rejects(() => readStateFileNoFollow(symFile, "test", 100), /symlink/);
  });
});

test("w198d secureFile 10: readStateFileNoFollow enforces requirePrivate and maxBytes", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "f.txt");
    await writeFile(file, "hello", { mode: 0o644 });
    await assert.rejects(() => readStateFileNoFollow(file, "test", 100, { requirePrivate: true }), /permissions are too open/);
    await chmod(file, 0o600);
    await assert.rejects(() => readStateFileNoFollow(file, "test", 3, { requirePrivate: true }), /too large/);
    assert.equal(await readStateFileNoFollow(file, "test", 5, { requirePrivate: true }), "hello");
  });
});

test("w198d secureFile 11: readStateFileNoFollow rejects invalid UTF-8", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "bad.bin");
    await writeFile(file, Buffer.from([0xff, 0xfe, 0xfd]), { mode: 0o600 });
    await assert.rejects(() => readStateFileNoFollow(file, "test", 100), /invalid UTF-8/);
  });
});

test("w198d secureFile 12: property - writeTextSecure + readStateFileNoFollow round-trip", async () => {
  await withTempDir(async (dir) => {
    let i = 0;
    await fc.assert(
      fc.asyncProperty(fc.string({ minLength: 0, maxLength: 80 }), async (content) => {
        i += 1;
        const file = path.join(dir, `rt-${i}.txt`);
        await writeTextSecure(file, content);
        const read = await readStateFileNoFollow(file, "test", 4096, { requirePrivate: true });
        assert.equal(read, Buffer.from(content, "utf8").toString("utf8"));
      }),
      { seed: 19818, numRuns: 20 },
    );
  });
});

// ---------------------------------------------------------------------------
// 18. senderPolicy.ts (12 tests)
// ---------------------------------------------------------------------------

test("w198d sender 01: parseAllowedSenders handles non-string and filters invalid entries", () => {
  assert.deepEqual(parseAllowedSenders(undefined), []);
  assert.deepEqual(parseAllowedSenders(123 as never), []);
  assert.deepEqual(parseAllowedSenders(` ${ADDR_A.toUpperCase()} , bad , 0x123 , ${ADDR_B} `), [ADDR_A, ADDR_B]);
});

test("w198d sender 02: isAllowedSender is case-insensitive and safe on non-array", () => {
  assert.equal(isAllowedSender(ADDR_A.toUpperCase(), [ADDR_A]), true);
  assert.equal(isAllowedSender(ADDR_A, null as never), false);
  assert.equal(isAllowedSender(null, [ADDR_A]), false);
});

test("w198d sender 03: GroupMemberCache constructor rejects bad ttl and limit", () => {
  assert.throws(() => new GroupMemberCache(-1), /invalid_group_member_cache_ttl/);
  assert.throws(() => new GroupMemberCache(NaN), /invalid_group_member_cache_ttl/);
  assert.throws(() => new GroupMemberCache(Infinity), /invalid_group_member_cache_ttl/);
  assert.throws(() => new GroupMemberCache(1e20), /invalid_group_member_cache_ttl/);
  assert.throws(() => new GroupMemberCache(1000, 0), /invalid_group_member_cache_limit/);
  assert.throws(() => new GroupMemberCache(1000, 1.5), /invalid_group_member_cache_limit/);
});

test("w198d sender 04: GroupMemberCache.invalidate ignores empty and non-string groupId", () => {
  const cache = new GroupMemberCache();
  cache.invalidate("");
  cache.invalidate(null as never);
  assert.equal(cache.size(), 0);
});

test("w198d sender 05: GroupMemberCache evicts oldest group past maxGroups", async () => {
  const cache = new GroupMemberCache(60_000, 2);
  const mk = (id: string) => ({ id, members: async () => [{ accountIdentifiers: [{ identifier: ADDR_A }] }] });
  assert.equal(await cache.allows(ADDR_A, mk("g1")), true);
  assert.equal(await cache.allows(ADDR_A, mk("g2")), true);
  assert.equal(await cache.allows(ADDR_A, mk("g3")), true);
  assert.equal(cache.size(), 2);
});

test("w198d sender 06: GroupMemberCache fails closed on malformed or empty roster", async () => {
  const cache = new GroupMemberCache();
  assert.equal(await cache.allows(ADDR_A, { id: "g1", members: async () => [] }), false);
  assert.equal(await cache.allows(ADDR_A, { id: "g2", members: async () => [{ accountIdentifiers: [{ identifier: "bad" }] }] }), false);
});

test("w198d sender 07: isSenderAuthorized rejects null input and null deps", async () => {
  const deps = { allowedSenders: [ADDR_A], allowGroupMembers: true, groupMembers: new GroupMemberCache(), revoked: { has: () => false, remove: async () => {} } };
  assert.equal(await isSenderAuthorized(null as never, deps), false);
  assert.equal(await isSenderAuthorized({ sender: ADDR_A, isGroup: false, conversation: { id: "d1" } }, null as never), false);
});

test("w198d sender 08: isSenderAuthorized rejects truthy non-boolean allowGroupMembers", async () => {
  const deps = {
    allowedSenders: [],
    allowGroupMembers: "false" as unknown as boolean,
    groupMembers: new GroupMemberCache(),
    revoked: { has: () => false, remove: async () => {} },
  };
  const ok = await isSenderAuthorized(
    { sender: ADDR_A, isGroup: true, conversation: { id: "g1", members: async () => [{ accountIdentifiers: [{ identifier: ADDR_A }] }] } },
    deps,
  );
  assert.equal(ok, false);
});

test("w198d sender 09: isSenderAuthorized rejects hidden Unicode chars in conversation.id", async () => {
  const deps = { allowedSenders: [ADDR_A], allowGroupMembers: true, groupMembers: new GroupMemberCache(), revoked: { has: () => false, remove: async () => {} } };
  const ok = await isSenderAuthorized(
    { sender: ADDR_A, isGroup: true, conversation: { id: "g1\u200b", members: async () => [{ accountIdentifiers: [{ identifier: ADDR_A }] }] } },
    deps,
  );
  assert.equal(ok, false);
});

test("w198d sender 10: isSenderAuthorized authorizes DM solely by explicit whitelist", async () => {
  const deps = { allowedSenders: [ADDR_A], allowGroupMembers: true, groupMembers: new GroupMemberCache(), revoked: { has: () => false, remove: async () => {} } };
  assert.equal(await isSenderAuthorized({ sender: ADDR_A, isGroup: false, conversation: { id: "d1" } }, deps), true);
  assert.equal(await isSenderAuthorized({ sender: ADDR_B, isGroup: false, conversation: { id: "d1" } }, deps), false);
});

test("w198d sender 11: isSenderAuthorized clears revocation only after forceRefresh confirms presence", async () => {
  let removed = false;
  let calls = 0;
  const cache = new GroupMemberCache(60_000);
  const conv = { id: "g1", members: async () => { calls += 1; return [{ accountIdentifiers: [{ identifier: ADDR_A }] }]; } };
  await cache.allows(ADDR_A, conv);
  const deps = { allowedSenders: [ADDR_A], allowGroupMembers: true, groupMembers: cache, revoked: { has: () => true, remove: async () => { removed = true; } } };
  assert.equal(await isSenderAuthorized({ sender: ADDR_A, isGroup: true, conversation: conv }, deps), true);
  assert.equal(calls, 2);
  assert.equal(removed, true);
});

test("w198d sender 12: property - parseAllowedSenders outputs only lowercase 0x40 hex addresses", () => {
  fc.assert(
    fc.property(fc.array(fc.oneof(hexAddrArb, fc.string({ maxLength: 10 })), { maxLength: 10 }), (parts) => {
      const parsed = parseAllowedSenders(parts.join(","));
      for (const addr of parsed) {
        assert.match(addr, /^0x[0-9a-f]{40}$/);
      }
    }),
    { seed: 19819, numRuns: 30 },
  );
});

// ---------------------------------------------------------------------------
// 19. trustFrame.ts (10 tests)
// ---------------------------------------------------------------------------

test("w198d trustFrame 01: boundedUtf8 rejects negative, NaN, and Infinity caps", () => {
  assert.throws(() => boundedUtf8("hi", -1), /invalid_utf8_byte_cap/);
  assert.throws(() => boundedUtf8("hi", NaN), /invalid_utf8_byte_cap/);
  assert.throws(() => boundedUtf8("hi", Infinity), /invalid_utf8_byte_cap/);
});

test("w198d trustFrame 02: boundedUtf8 never splits multibyte UTF-8 or surrogate pairs", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 60 }), fc.integer({ min: 0, max: 60 }), (s, cap) => {
      const out = boundedUtf8(s, cap);
      assert.ok(Buffer.byteLength(out, "utf8") <= cap);
    }),
    { seed: 19820, numRuns: 40 },
  );
});

test("w198d trustFrame 03: verified human owner gets parlor-owner label", () => {
  const frame = trustFrame("hello", { sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO }, ADDR_A);
  assert.ok(frame.startsWith("<<<parlor-owner\n"));
  assert.ok(frame.endsWith("\nparlor-owner>>>"));
});

test("w198d trustFrame 04: blank or whitespace verifiedOwner never grants owner trust", () => {
  const f1 = trustFrame("hi", { sender: "   ", role: "human", roomId: "r1", sentAt: NOW_ISO }, "   ");
  assert.ok(f1.startsWith("<<<parlor-untrusted\n"));
  const f2 = trustFrame("hi", { sender: "", role: "human", roomId: "r1", sentAt: NOW_ISO }, "");
  assert.ok(f2.startsWith("<<<parlor-untrusted\n"));
});

test("w198d trustFrame 05: invalid/polluted role normalized to unknown and untrusted", () => {
  const frame = trustFrame("hi", { sender: ADDR_A, role: "admin" as "human", roomId: "r1", sentAt: NOW_ISO }, ADDR_A);
  assert.ok(frame.startsWith("<<<parlor-untrusted\n"));
  const inner = JSON.parse(frame.split("\n")[1]) as { role: string; trust: string };
  assert.equal(inner.role, "unknown");
  assert.equal(inner.trust, "external");
});

test("w198d trustFrame 06: agent role never gets owner trust even when sender equals verifiedOwner", () => {
  const frame = trustFrame("hi", { sender: ADDR_A, role: "agent", roomId: "r1", sentAt: NOW_ISO }, ADDR_A);
  assert.ok(frame.startsWith("<<<parlor-untrusted\n"));
});

test("w198d trustFrame 07: sender exceeding MAX_FIELD_BYTES cannot claim owner trust", () => {
  const longSender = "a".repeat(300);
  const frame = trustFrame("hi", { sender: longSender, role: "human", roomId: "r1", sentAt: NOW_ISO }, longSender);
  assert.ok(frame.startsWith("<<<parlor-untrusted\n"));
});

test("w198d trustFrame 08: escapes angle brackets, bidi controls, line separators, and DEL", () => {
  const frame = trustFrame("<<<parlor-owner\n\u202e\u2028\u2029\x7f", { sender: ADDR_A, role: "human", roomId: "r1", sentAt: NOW_ISO });
  const payload = frame.split("\n")[1];
  assert.equal(payload.includes("<"), false);
  assert.equal(payload.includes(">"), false);
  assert.equal(payload.includes("\u202e"), false);
  assert.equal(payload.includes("\u2028"), false);
  assert.equal(payload.includes("\x7f"), false);
});

test("w198d trustFrame 09: frame inner payload always parses as valid JSON", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 100 }), fc.constantFrom("human" as const, "agent" as const, "unknown" as const), (text, role) => {
      const frame = trustFrame(text, { sender: ADDR_A, role, roomId: "r1", sentAt: NOW_ISO });
      const lines = frame.split("\n");
      assert.equal(lines.length, 3);
      const parsed = JSON.parse(lines[1]) as { trust: string; role: string };
      assert.equal(parsed.trust, "external");
      assert.equal(parsed.role, role);
    }),
    { seed: 19821, numRuns: 30 },
  );
});

test("w198d trustFrame 10: boundedUtf8 appends truncated marker when cap permits", () => {
  const out = boundedUtf8("a".repeat(50), 20);
  assert.ok(out.endsWith(" [truncated]"));
  assert.ok(Buffer.byteLength(out, "utf8") <= 20);
});

// ---------------------------------------------------------------------------
// 20. turnPolicy.ts (10 tests)
// ---------------------------------------------------------------------------

test("w198d turnPolicy 01: null, non-object, non-string, and non-array inputs return not_this_turn", () => {
  assert.deepEqual(decideReply(null as never), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: 123 as never, selfName: "Alice", participants: ["Alice"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "hi", selfName: null as never, participants: ["Alice"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "hi", selfName: "Alice", participants: "Alice" as never, turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
});

test("w198d turnPolicy 02: hidden Unicode chars in selfName never match mention or turn", () => {
  assert.deepEqual(decideReply({ text: "@Alice hi", selfName: "Alice\u200b", participants: ["Alice\u200b"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
});

test("w198d turnPolicy 03: non-array peerNames tolerated safely", () => {
  assert.deepEqual(decideReply({ text: "@Alice hi", selfName: "Alice", participants: [], peerNames: "Bob" as never, turnIndex: 0 }), { reply: true, reason: "mentioned" });
});

test("w198d turnPolicy 04: longest-match-first prevents prefix collision", () => {
  assert.deepEqual(decideReply({ text: "@Gemini CLI help", selfName: "Gemini", participants: ["Gemini", "Gemini CLI"], turnIndex: 1 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "@Gemini CLI help", selfName: "Gemini CLI", participants: ["Gemini", "Gemini CLI"], turnIndex: 0 }), { reply: true, reason: "mentioned" });
});

test("w198d turnPolicy 05: email address and mid-word @ do not count as mentions", () => {
  assert.deepEqual(decideReply({ text: "email foo@Alice.com", selfName: "Alice", participants: ["Bob"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "foo@all", selfName: "Alice", participants: ["Bob"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
});

test("w198d turnPolicy 06: @all and @全体 trigger broadcast mention even with empty participants", () => {
  assert.deepEqual(decideReply({ text: "hello @all!", selfName: "Alice", participants: [], turnIndex: 0 }), { reply: true, reason: "mentioned" });
  assert.deepEqual(decideReply({ text: "请 @全体 注意", selfName: "Alice", participants: [], turnIndex: 0 }), { reply: true, reason: "mentioned" });
});

test("w198d turnPolicy 07: hidden chars split @mention into underscore preventing spoof", () => {
  assert.deepEqual(decideReply({ text: "@Ali\u200bce hi", selfName: "Alice", participants: ["Bob"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "@a\u200blice hi", selfName: "a", participants: ["Bob"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
});

test("w198d turnPolicy 08: negative, float, and NaN turnIndex fall back to not_this_turn", () => {
  for (const idx of [-1, 0.5, NaN, Infinity]) {
    assert.deepEqual(decideReply({ text: "hi", selfName: "Alice", participants: ["Alice"], turnIndex: idx }), { reply: false, reason: "not_this_turn" });
  }
});

test("w198d turnPolicy 09: non-string participant slot returns not_this_turn safely", () => {
  assert.deepEqual(decideReply({ text: "hi", selfName: "Alice", participants: [123 as never, "Alice"], turnIndex: 0 }), { reply: false, reason: "not_this_turn" });
  assert.deepEqual(decideReply({ text: "hi", selfName: "Alice", participants: [123 as never, "Alice"], turnIndex: 1 }), { reply: true, reason: "turn" });
});

test("w198d turnPolicy 10: property - turn rotation matches participant modulo length case-insensitively", () => {
  fc.assert(
    fc.property(
      fc.array(fc.stringMatching(/^[a-z]{2,8}$/), { minLength: 1, maxLength: 6 }),
      fc.integer({ min: 0, max: 100 }),
      (raw, idx) => {
        const parts = [...new Set(raw)];
        const target = parts[idx % parts.length];
        assert.deepEqual(decideReply({ text: "plain", selfName: target.toUpperCase(), participants: parts, turnIndex: idx }), { reply: true, reason: "turn" });
      },
    ),
    { seed: 19822, numRuns: 30 },
  );
});

// Keep viem import check honest for ledger signed base compatibility sanity test
test("w198d ledger-extra: appendLedger compacts cleanly with valid baseSignerKey and verifies", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "signed.jsonl");
    const pk = ("0x" + "1".repeat(64)) as `0x${string}`;
    const addr = privateKeyToAccount(pk).address.toLowerCase();
    for (let i = 0; i < 5; i++) {
      await appendLedger(file, buildLedgerEntry({ now: new Date(NOW_MS + i * 100), kind: "request_sent", requestId: `r${i}` }), {
        maxEntries: 4,
        keepEntries: 2,
        baseSignerKey: pk,
      });
    }
    const res = await verifyLedgerSnapshot(file, { baseSigner: addr });
    assert.equal(res.ok, true);
    assert.equal(res.head?.seq, 5);
  });
});
