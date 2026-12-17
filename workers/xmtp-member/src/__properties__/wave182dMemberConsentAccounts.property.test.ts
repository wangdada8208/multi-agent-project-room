import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { chmod, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { AccountStore, type AccountEntry } from "../accounts.ts";
import { activityEventId, buildSafeActivityEvent, projectHubActivityEvent, queryLocalActivity } from "../activity.ts";
import { memberAccess } from "../capabilities.ts";
import { approveConsent, resendReceipt, type ConsentActionDeps } from "../consentActions.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { decodeEnvelope, encodeEnvelope, isDateRange, type TaskEnvelope } from "../envelope.ts";
import { buildResult } from "../executor.ts";
import { buildGrant, GRANT_TTL_MS, hashPayload, signGrant, verifyGrant, verifyGrantSignature } from "../grant.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import { buildLedgerEntry } from "../ledger.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { buildPointerBeacon, decodePointerBeacon, encodePointerBeacon, PointerBeaconReducer } from "../pointerBeacon.ts";
import { checkScopeConstraints, defaultPolicy, normalizePolicy } from "../policy.ts";
import { readStateFileNoFollow } from "../secureFile.ts";

const runs = { seed: 182_004, numRuns: 20 };
const diskRuns = { ...runs, numRuns: 5 };
const id = fc.stringMatching(/^[a-z][a-z0-9]{0,15}$/);
const ownerKey = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
const owner = privateKeyToAccount(ownerKey).address.toLowerCase();
const requester = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const now = new Date("2026-12-17T00:00:00.000Z");
const emptyRange = { date_from: "", date_to: "" };
const account = { id: "work", service: "gmail", label: "Work", cred_path: "work.json" } as const;
const item = {
  requester, conversation_id: "room-1", scope: "gmail.send",
  purpose: "Send a test message", constraints: emptyRange, created_at: now.toISOString(),
};
const task: TaskEnvelope = {
  kind: "task", request_id: "task-1", to: owner, round: 1, goal: "Write a report", acceptance: ["Cite evidence"],
};

async function withFile<T>(run: (file: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave182d-"));
  try {
    return await run(path.join(dir, "state.json"));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

test("accounts store a normalized copy isolated from caller mutation", async () => {
  await fc.assert(fc.asyncProperty(id, async (suffix) => withFile(async (file) => {
    const store = new AccountStore(file);
    const entry: AccountEntry = { ...account, id: suffix };
    assert.equal(await store.add(entry), "added");
    entry.cred_path = "changed.json";
    entry.label = "Changed";
    assert.equal(store.get(suffix)?.cred_path, account.cred_path);
    assert.equal(store.get(suffix)?.label, account.label);
    const listed = store.get(suffix);
    if (listed) listed.cred_path = "changed.json";
    assert.equal(store.get(suffix)?.cred_path, account.cred_path);
    const reloaded = new AccountStore(file);
    await reloaded.load();
    assert.equal(reloaded.get(suffix)?.cred_path, account.cred_path);
  })), diskRuns);
});

test("accounts persist only metadata from a registration", async () => {
  await fc.assert(fc.asyncProperty(id, async (token) => withFile(async (file) => {
    await new AccountStore(file).add({ ...account, token } as typeof account);
    assert.deepEqual(JSON.parse(await readFile(file, "utf8")), [account]);
  })), diskRuns);
});

test("accounts reject a concurrent duplicate without overwriting its label", async () => {
  await fc.assert(fc.asyncProperty(id, async (suffix) => withFile(async (file) => {
    const store = new AccountStore(file);
    assert.deepEqual(await Promise.all([
      store.add({ ...account, id: suffix }),
      store.add({ ...account, id: suffix, label: "Other" }),
    ]), ["added", "duplicate"]);
    assert.equal(store.get(suffix)?.label, account.label);
  })), diskRuns);
});

test("accounts reject directory components in credential names", async () => {
  await fc.assert(fc.asyncProperty(id, async (suffix) => withFile(async (file) => {
    assert.equal(await new AccountStore(file).add({ ...account, cred_path: "../" + suffix + ".json" }), "invalid");
  })), diskRuns);
});

for (const [name, status] of Object.entries({ missing: undefined, null: null, numeric: 1, boolean: true, object: {} })) {
  test("consent keeps an action unclaimable with a " + name + " stored status", async () => {
    await fc.assert(fc.asyncProperty(id, async (request_id) => withFile(async (file) => {
      await writeFile(file, JSON.stringify([{ ...item, request_id, kind: "action", status }]));
      const queue = new ConsentQueue(file);
      await queue.load();
      assert.equal(queue.get(request_id)?.status, "uncertain");
      assert.equal(await queue.claim(request_id, "approved", now), null);
    })), diskRuns);
  });
}

test("consent still loads legacy data requests with absent status as pending", async () => {
  await fc.assert(fc.asyncProperty(id, async (request_id) => withFile(async (file) => {
    await writeFile(file, JSON.stringify([{ ...item, request_id }]));
    const queue = new ConsentQueue(file);
    await queue.load();
    assert.equal(queue.get(request_id)?.status, "pending");
  })), diskRuns);
});

for (const refresh of [false, true]) {
  test("consent suppresses a revoked receipt after " + (refresh ? "refresh persistence" : "verification"), async () => {
    await fc.assert(fc.asyncProperty(id, async (request_id) => withFile(async (file) => {
      const queue = new ConsentQueue(file);
      const params = { subject: request_id };
      await queue.add({ ...item, request_id, kind: "action", params, params_hash: hashPayload(params) });
      let executions = 0;
      const deps: ConsentActionDeps = {
        selfAddress: owner, privateKey: ownerKey, queue, now: () => now,
        connectors: [{
          id: "test", scopes: ["gmail.send"], fetch: async () => ({}),
          execute: async () => { executions += 1; return { status: "executed" }; },
        }],
        appendLedger: async () => {},
        send: async () => { throw new Error("offline"); },
      };
      assert.deepEqual(await approveConsent(request_id, deps), { ok: false, reason: "send_failed" });
      let revoked = false;
      let sends = 0;
      const result = await resendReceipt(request_id, {
        ...deps,
        now: () => new Date(now.getTime() + (refresh ? GRANT_TTL_MS : 0)),
        isRequesterRevoked: (peer, room) => {
          assert.equal(peer, requester);
          assert.equal(room, item.conversation_id);
          // Advance the local revocation state while the resend awaits signature verification.
          queueMicrotask(() => { revoked = true; });
          return revoked;
        },
        send: async () => { sends += 1; },
      });
      assert.deepEqual(result, { ok: false, reason: "requester_revoked" });
      assert.equal(sends, 0);
      assert.equal(executions, 1);
      assert.equal(queue.get(request_id)?.status, "awaiting_receipt");
      assert.equal(queue.get(request_id)?.resend_count, 0);
    })), diskRuns);
  });
}

const earlyLeapYear = fc.integer({ min: 0, max: 24 }).map((year) => String(year * 4).padStart(4, "0"));

test("policy includes real leap days in years 0000–0099", () => {
  fc.assert(fc.property(earlyLeapYear, (year) => {
    const date = year + "-02-29";
    assert.deepEqual(checkScopeConstraints(defaultPolicy(), {
      scope: "calendar.free_busy", constraints: { date_from: date, date_to: date },
    }), { ok: true });
  }), runs);
});

test("wire date ranges include real leap days in years 0000–0099", () => {
  fc.assert(fc.property(earlyLeapYear, (year) => {
    assert.equal(isDateRange({ date_from: year + "-02-29", date_to: year + "-03-01" }), true);
  }), runs);
});

for (const scope of ["calendar.free_busy", "email.receipt"]) {
  test("policy enforces inclusive range limits for " + scope, () => {
    fc.assert(fc.property(fc.integer({ min: 1, max: 27 }), (max_range_days) => {
      const policy = { allow: {}, max_range_days };
      const check = (day: number) => checkScopeConstraints(policy, {
        scope, constraints: { date_from: "2026-12-01", date_to: "2026-12-" + String(day).padStart(2, "0"), query: "test" },
      }).ok;
      assert.equal(check(max_range_days), true);
      assert.equal(check(max_range_days + 1), false);
    }), runs);
  });
}

test("policy removes every case variant of a duplicate permission", () => {
  fc.assert(fc.property(fc.boolean(), (reverse) => {
    const entries = [[requester, ["task.run"]], [requester.toUpperCase(), ["calendar.free_busy"]]];
    assert.deepEqual(normalizePolicy({ allow: Object.fromEntries(reverse ? entries.reverse() : entries) }).allow, {});
  }), runs);
});

function grantAt(date: Date, payload: unknown = {}) {
  return buildGrant({ owner, audience: requester, requestId: "request", scope: "gmail.send", constraints: emptyRange, now: date, payload });
}

for (const boundary of ["0000-01-01T00:00:00.000Z", "9999-12-31T23:59:59.999Z"]) {
  test("grant does not construct unwireable expiry beyond " + boundary, () => {
    fc.assert(fc.property(fc.integer({ min: 1, max: 30_000 }), (distance) => {
      const sign = boundary.startsWith("0000") ? -1 : 1;
      const start = Date.parse(boundary) - GRANT_TTL_MS;
      assert.equal(grantAt(new Date(start)).expires_at, boundary);
      assert.throws(() => grantAt(new Date(start + sign * distance)), /grant_expiry_overflow/);
    }), runs);
  });
}

test("signed grant verification accepts a wire-valid early leap-day expiry", async () => {
  await fc.assert(fc.asyncProperty(earlyLeapYear, async (year) => {
    const grant = grantAt(new Date(year + "-02-29T00:00:00.000Z"));
    assert.equal(await verifyGrantSignature(grant, await signGrant(grant, ownerKey)), true);
  }), diskRuns);
});

test("grant hashes bind payload independently of key order", () => {
  fc.assert(fc.property(id, id, (a, b) => {
    assert.equal(hashPayload({ a, b }), hashPayload({ b, a }));
    assert.notEqual(hashPayload({ a, b }), hashPayload({ a, b: b + "-" }));
  }), runs);
});

test("grant stops authorizing at the exact expiry millisecond", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 0, max: 1_000 }), async (offset) => {
    const grant = grantAt(new Date(now.getTime() + offset));
    const signature = await signGrant(grant, ownerKey);
    const expiry = Date.parse(grant.expires_at);
    const verifyAt = (ms: number) => verifyGrant({
      grant, signature, expectedOwner: owner, expectedAudience: requester, payload: {}, now: new Date(ms),
    });
    assert.deepEqual(await verifyAt(expiry - 1), { ok: true });
    assert.deepEqual(await verifyAt(expiry), { ok: false, reason: "expired" });
  }), diskRuns);
});

const nonStringId = fc.oneof(fc.nat(), id.map((value) => [value]));

test("pointer builder rejects non-string message IDs", () => {
  fc.assert(fc.property(nonStringId, (value) => {
    assert.throws(() => buildPointerBeacon(
      { kind: "room_pin", messageId: value as unknown as string, convSeq: 1 },
      { requestId: "pointer", to: "*" },
    ), /pointer_beacon_bad_message_id/);
  }), runs);
});

test("pointer reducer rejects non-string message IDs before consuming sequence", () => {
  fc.assert(fc.property(nonStringId, id, (value, message_id) => {
    const reducer = new PointerBeaconReducer();
    const beacon = { kind: "room_pin", message_id, conv_seq: 1 } as const;
    assert.equal(reducer.apply({ sender: owner, beacon: { ...beacon, message_id: value as unknown as string } }), "invalid");
    assert.equal(reducer.apply({ sender: owner, beacon }), "applied");
    assert.equal(reducer.pinnedMessageId(), message_id);
  }), runs);
});

for (const kind of ["room_pin", "room_unpin"] as const) {
  test("pointer " + kind + " survives the broadcast wire round trip", () => {
    fc.assert(fc.property(id, fc.integer({ min: 1, max: 2_147_483_647 }), (messageId, convSeq) => {
      const envelope = buildPointerBeacon({ kind, messageId, convSeq }, { requestId: "pointer", to: "*" });
      assert.deepEqual(decodePointerBeacon(encodePointerBeacon(envelope)), {
        kind, message_id: messageId, conv_seq: convSeq,
      });
    }), runs);
  });
}

test("pointer nonmember cannot consume a sender sequence", () => {
  fc.assert(fc.property(id, (message_id) => {
    let member = false;
    const reducer = new PointerBeaconReducer({ isMember: () => member });
    const input = { sender: owner, beacon: { kind: "room_pin", message_id, conv_seq: 1 } } as const;
    assert.equal(reducer.apply(input), "not_member");
    assert.equal(reducer.pinnedMessageId(), null);
    member = true;
    assert.equal(reducer.apply(input), "applied");
    assert.equal(reducer.apply(input), "duplicate");
  }), runs);
});

for (const [module, reader, args, expected] of [
  ["accounts", "readCredentialFileNoFollow", "", "cred_not_file"],
  ["secureFile", "readStateFileNoFollow", ', "State", 100', "not a regular file"],
] as const) {
  test(module + " rejects a named pipe with no writer", async () => withFile(async (file) => {
    execFileSync("mkfifo", [file]);
    const url = new URL("../" + module + ".ts", import.meta.url).href;
    const script = "import { " + reader + " } from " + JSON.stringify(url) + "; await " + reader
      + "(process.argv[1]" + args + ").catch(error => { console.log(error.message); });";
    const result = spawnSync(process.execPath, ["--experimental-strip-types", "--input-type=module", "-e", script, file], {
      encoding: "utf8", timeout: 3_000,
    });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    assert.ok(result.stdout.includes(expected), result.stdout);
  }));
}

test("secure file accepts an exact byte ceiling and rejects one byte less", async () => {
  await fc.assert(fc.asyncProperty(id, async (value) => withFile(async (file) => {
    const text = "日" + value;
    const bytes = Buffer.byteLength(text);
    await writeFile(file, text);
    assert.equal(await readStateFileNoFollow(file, "State", bytes), text);
    await assert.rejects(readStateFileNoFollow(file, "State", bytes - 1), /too large/);
  })), diskRuns);
});

test("secure file rejects a symlink to an otherwise readable state file", async () => {
  await fc.assert(fc.asyncProperty(id, async (value) => withFile(async (file) => {
    await writeFile(file + ".original", value);
    await symlink(file + ".original", file);
    await assert.rejects(readStateFileNoFollow(file, "State", 100), /symlink/);
  })), diskRuns);
});

test("secure file refuses permissive mode when a private read is required", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(0o640, 0o604, 0o644), async (mode) => withFile(async (file) => {
    await writeFile(file, "{}");
    await chmod(file, mode);
    await assert.rejects(readStateFileNoFollow(file, "State", 100, { requirePrivate: true }), /permissions/);
  })), diskRuns);
});

test("executor preserves valid supplementary characters at the summary cut", () => {
  fc.assert(fc.property(fc.integer({ min: 1998, max: 2001 }), (prefix) => {
    const result = buildResult(task, "x".repeat(prefix) + "🙂", requester);
    assert.equal(result.summary, "x".repeat(Math.min(prefix, 2000)) + (prefix <= 1998 ? "🙂" : ""));
    assert.deepEqual(decodeEnvelope(encodeEnvelope(result)), result);
  }), runs);
});

test("executor keeps at most ten evidence strings in input order", () => {
  fc.assert(fc.property(fc.array(id, { minLength: 11, maxLength: 24 }), (evidence) => {
    const model = JSON.stringify({ summary: "done", evidence: evidence.flatMap((value) => [false, value]) });
    assert.deepEqual(buildResult(task, model, requester).evidence, evidence.slice(0, 10));
  }), runs);
});

test("executor strips invisible controls from both model fields", () => {
  fc.assert(fc.property(id, fc.constantFrom("\u202e", "\u200b", "\u2066"), (value, control) => {
    const model = JSON.stringify({ summary: value + control, evidence: [control + value] });
    const { summary, evidence } = buildResult(task, model, requester);
    assert.equal(summary, value);
    assert.deepEqual(evidence, [value]);
  }), runs);
});

test("activity Hub projection excludes unrecognized fields", () => {
  fc.assert(fc.property(id, (secret) => {
    const event = buildSafeActivityEvent({ room_id: "room", actor_kind: "agent", actor_id: owner, kind: "request_sent", status: "ok" });
    const extended = { ...event, params: secret, body: secret };
    const projected = projectHubActivityEvent(extended);
    assert.equal("params" in projected || "body" in projected, false);
    assert.equal(projected.id, event.id);
  }), runs);
});

test("activity event identity changes with chain position or seat", () => {
  fc.assert(fc.property(id, fc.integer({ min: 1, max: 100_000 }), (seat, seq) => {
    const hash = "a".repeat(64);
    const eventId = activityEventId(seat, seq, hash);
    assert.match(eventId, /^[0-9a-f]{36}$/);
    assert.notEqual(eventId, activityEventId(seat, seq + 1, hash));
    assert.notEqual(eventId, activityEventId(seat + "-", seq, hash));
  }), runs);
});

test("activity query includes both ends of a closed timestamp window", () => {
  fc.assert(fc.property(fc.integer({ min: 1_000, max: 60_000 }), (offset) => {
    const start = new Date(now.getTime() - offset);
    const entries = [start, now].map((date) => buildLedgerEntry({ now: date, kind: "request_sent" }));
    assert.deepEqual(queryLocalActivity(entries, { since: start.toISOString(), until: now.toISOString() }).entries, entries);
    assert.deepEqual(queryLocalActivity(entries, { limit: 0 }).entries, []);
  }), runs);
});

test("activity sync removes stale seat cursors from both maps", async () => {
  await fc.assert(fc.asyncProperty(fc.uniqueArray(id, { minLength: 1, maxLength: 10 }), async (seats) => {
    const progress = { checkpointSeq: new Map(seats.map((seat) => [seat, 2])), activitySeq: new Map(seats.map((seat) => [seat, 3])) };
    await syncSeatActivityToHub("/unused", { list: async () => [] } as never, {} as never, progress);
    assert.equal(progress.checkpointSeq.size, 0);
    assert.equal(progress.activitySeq.size, 0);
  }), runs);
});

test("activity sync leaves an active seat's cursors alone when its key is invalid", async () => {
  await fc.assert(fc.asyncProperty(id, async (seatId) => {
    const progress = { checkpointSeq: new Map([[seatId, 2]]), activitySeq: new Map([[seatId, 3]]) };
    const store = { list: async () => [{ seatId, roomId: "room-1", xmtpWalletKey: "invalid" }] };
    await syncSeatActivityToHub("/unused", store as never, {} as never, progress);
    assert.equal(progress.checkpointSeq.get(seatId), 2);
    assert.equal(progress.activitySeq.get(seatId), 3);
  }), runs);
});

test("outbox clock rollback cannot shorten a retry deadline", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 60_000 }), (start) => {
    let clock = start;
    const retry = new OutboxRetryPolicy({ now: () => clock, random: () => 0, baseDelayMs: 100 });
    retry.failure();
    const firstDeadline = retry.nextRetryAt();
    clock -= start;
    retry.failure();
    assert.equal(retry.nextRetryAt(), firstDeadline + 50);
    assert.equal(retry.canRun(), false);
  }), runs);
});

test("outbox success clears backoff after arbitrary consecutive failures", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 50 }), (count) => {
    const retry = new OutboxRetryPolicy({ now: () => 100, random: () => 0, baseDelayMs: 100 });
    for (let index = 0; index < count; index += 1) retry.failure();
    retry.success();
    assert.equal(retry.canRun(), true);
    retry.failure();
    assert.equal(retry.nextRetryAt(), 150);
  }), runs);
});

for (const cap of ["mcp", "watch", "send", "notify"]) {
  test("capabilities reject hidden characters inserted into " + cap, () => {
    fc.assert(fc.property(fc.integer({ min: 0, max: cap.length }), (index) => {
      const value = cap.slice(0, index) + "\u200b" + cap.slice(index);
      assert.throws(() => memberAccess(value), /unknown_capability/);
    }), runs);
  });
}

test("capabilities normalize duplicates without changing declared access", () => {
  fc.assert(fc.property(fc.array(fc.constantFrom("mcp", "watch", "send", "notify")), (caps) => {
    const access = memberAccess(["mcp", "watch", ...caps].join(", "), "watch");
    assert.deepEqual(access.caps, new Set(["mcp", "watch", ...caps]));
    assert.equal(access.mode, "watch");
  }), runs);
});
