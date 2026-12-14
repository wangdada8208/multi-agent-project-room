import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { chmod, writeFile } from "node:fs/promises";
import path from "node:path";
import { boundedUtf8, trustFrame, type MessageSource } from "../trustFrame.ts";
import { containsHeartbeatSecretLikeText, normalizeHeartbeatText, WORKSTREAM_EVENT_KINDS } from "../workstreamHeartbeat.ts";
import { buildOwnerNote } from "../ownerNote.ts";
import { scoreboard, SCOREBOARD_MAX_PEERS } from "../scoreboard.ts";
import { redactSensitiveText } from "../diagnostics.ts";
import { cleanDisplayName, normalizeDisplayName } from "../helper/displayName.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import { HubError } from "../helper/hubError.ts";
import { BoundedIdentityCache, IDENTITY_CACHE_MAX_ENTRIES, IDENTITY_CACHE_MAX_KEY_BYTES } from "../identityCache.ts";
import { HubResponseBadJsonError, hubRequestInit, readJsonResponseBounded } from "../hubHttp.ts";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { completeWithWorkState, encodeSeatWorkStateIpc, fallbackWorkstreamEventForState, SEAT_WORK_STATES } from "../workState.ts";
import { binaryText, hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const dangerousControl = fc.constantFrom("\u007f", "\u0085", "\u009f", "\u0378", "\ue000", "\uf8ff", "\u200b", "\u202e", "\ufeff");
const unsafeControlRe = /[\p{C}\p{Zl}\p{Zp}]/u;
const ownerNoteActions = new Set(["sent", "blocked", "silent", "guard"]);

function hasUnsafeControl(value: string, options: { allowPlainWhitespace?: boolean } = {}): boolean {
  const input = options.allowPlainWhitespace ? value.replace(/[\t\n\r]/g, "") : value;
  return unsafeControlRe.test(input);
}

function source(sender = "peer", roomId = "room-1"): MessageSource {
  return { sender, role: "agent", roomId, sentAt: "2026-01-01T00:00:00.000Z" };
}

function roomMessage(id: string, sentAt = "2026-01-01T00:00:00.000Z", text = `body-${id}`): RoomMessage {
  const messageSource = source("peer", "room-1");
  messageSource.sentAt = sentAt;
  return { id, text, source: messageSource };
}

async function writePrivateJson(file: string, value: unknown): Promise<void> {
  await writeFile(file, JSON.stringify(value), { mode: 0o600 });
  await chmod(file, 0o600);
}

async function assertInvalidWait(inbox: RoomInbox, timeoutMs: number): Promise<void> {
  const controller = new AbortController();
  const observed = inbox.wait({}, timeoutMs, controller.signal).then(
    () => ({ kind: "resolved" as const }),
    (error: unknown) => ({ kind: "rejected" as const, error })
  );
  const outcome = await Promise.race([
    observed,
    new Promise<{ kind: "pending" }>((resolve) => setTimeout(() => resolve({ kind: "pending" }), 25)),
  ]);
  controller.abort();
  await observed;
  assert.equal(outcome.kind, "rejected");
  if (outcome.kind === "rejected") assert.match((outcome.error as Error).message, /invalid_wait_timeout/);
}

test("property wave167d: boundedUtf8 never exceeds fractional or tiny byte caps", () => {
  fc.assert(
    fc.property(binaryText(0, 160), fc.integer({ min: 0, max: 80 }), (text, cap) => {
      const bounded = boundedUtf8(text, cap);
      assert.ok(Buffer.byteLength(bounded, "utf8") <= cap);
      if (Buffer.byteLength(text, "utf8") > cap && cap >= " [truncated]".length) {
        assert.equal(bounded.endsWith(" [truncated]"), true);
      }
    }),
    { seed: propertySeed(167001), numRuns: PROPERTY_RUNS }
  );
  assert.equal(Buffer.byteLength(boundedUtf8("abcdef", 5), "utf8"), 5);
  assert.equal(Buffer.byteLength(boundedUtf8("abcdef", 5.9), "utf8") <= 5, true);
  for (const badCap of [-1, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => boundedUtf8("abc", badCap), /invalid_utf8_byte_cap/);
  }
});

test("property wave167d: trustFrame payload contains no raw Unicode control or private-use characters", () => {
  fc.assert(
    fc.property(dangerousControl, unicodeText(0, 32), fc.constantFrom("text", "sender", "roomId", "seat"), (ch, text, field) => {
      const inputSource = source(`sender-${field === "sender" ? ch : ""}`, `room-${field === "roomId" ? ch : ""}`);
      if (field === "seat") inputSource.seat = `seat-${ch}`;
      const body = field === "text" ? `${text}${ch}` : text;
      const payload = trustFrame(body, inputSource).split("\n")[1] ?? "";
      assert.equal(hasUnsafeControl(payload), false);
      assert.equal(payload.includes(ch), false);
    }),
    { seed: propertySeed(167002), numRuns: PROPERTY_RUNS }
  );
  for (const ch of ["\u007f", "\u0085", "\ue000"]) {
    const payload = trustFrame(`body-${ch}`, source(`sender-${ch}`)).split("\n")[1] ?? "";
    assert.equal(payload.includes(ch), false);
    assert.equal(hasUnsafeControl(payload), false);
  }
});

test("property wave167d: heartbeat text caps invalid lengths and rejects one-letter userinfo URL schemes", () => {
  const lengthArb = fc.oneof(
    fc.integer({ min: 1, max: 180 }),
    fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, -1, 0, 0.5)
  );
  fc.assert(
    fc.property(unicodeText(1, 160), lengthArb, (text, maxLength) => {
      const normalized = normalizeHeartbeatText(text, maxLength);
      const effectiveCap = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 120;
      if (normalized !== null) assert.ok([...normalized].length <= effectiveCap);
    }),
    { seed: propertySeed(167003), numRuns: PROPERTY_RUNS }
  );
  for (const scheme of ["x", "a", "z"]) {
    const url = `${scheme}://user:pass@example.com`;
    assert.equal(containsHeartbeatSecretLikeText(url), true);
    assert.equal(normalizeHeartbeatText(url), null);
  }
  assert.equal(normalizeHeartbeatText("abcdef", -1), "abcdef");
  assert.equal(normalizeHeartbeatText("abcdef", Number.NaN), "abcdef");
});

test("property wave167d: owner notes sanitize runtime fields and never carry inbound or model text keys", () => {
  fc.assert(
    fc.property(
      binaryText(0, 32),
      fc.oneof(fc.integer({ min: -100, max: 1000 }), fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, -4.8, 7.9, Number.MAX_SAFE_INTEGER + 1)),
      binaryText(0, 24),
      binaryText(0, 48),
      hexText(12),
      hexText(12),
      (name, turnsSeen, action, reason, inbound, modelText) => {
        const note = buildOwnerNote({
          selfName: name,
          turnsSeen,
          action: action as never,
          blockReason: reason,
          inbound,
          modelText,
        });
        assert.deepEqual(Object.keys(note).sort(), ["action", "block_reason", "self_name", "turns_seen"]);
        assert.equal(Number.isSafeInteger(note.turns_seen), true);
        assert.ok(note.turns_seen >= 0);
        assert.equal(ownerNoteActions.has(note.action), true);
        assert.equal(hasUnsafeControl(note.self_name), false);
        if (note.block_reason !== null) assert.equal(hasUnsafeControl(note.block_reason), false);
        if (note.action !== "blocked") assert.equal(note.block_reason, null);
      }
    ),
    { seed: propertySeed(167004), numRuns: PROPERTY_RUNS }
  );
  const direct = buildOwnerNote({ selfName: "bad\u0085name", turnsSeen: Number.NaN, action: "blocked", blockReason: "bad\u2028reason" });
  assert.equal(direct.self_name, "bad name");
  assert.equal(direct.turns_seen, 0);
  assert.equal(direct.block_reason, "bad reason");
});

test("property wave167d: scoreboard ignores malformed peers, stays capped, and sorts ties deterministically", () => {
  const verdict = (peer: unknown, reason = "accepted") => ({
    at: "2026-01-01T00:00:00.000Z",
    kind: "verdict_sent" as const,
    request_id: null,
    peer: peer as string,
    scope: null,
    reason,
    payload_hash: null,
  });
  fc.assert(
    fc.property(
      fc.constantFrom(42, null, {}, "bad\u200bpeer", "white space", "line\nbreak", `x${"y".repeat(300)}`),
      fc.integer({ min: SCOREBOARD_MAX_PEERS + 1, max: SCOREBOARD_MAX_PEERS + 20 }),
      (badPeer, count) => {
        const entries = [verdict(badPeer)];
        for (let index = 0; index < count; index += 1) entries.push(verdict(`peer-${index}`, index % 2 === 0 ? "accepted" : "rejected"));
        const board = scoreboard(entries as never);
        assert.ok(board.length <= SCOREBOARD_MAX_PEERS);
        for (const item of board) {
          assert.equal(hasUnsafeControl(item.peer), false);
          assert.equal(/\s/u.test(item.peer), false);
          assert.equal(item.peer.includes("bad\u200bpeer"), false);
        }
        for (let index = 1; index < board.length; index += 1) {
          const left = board[index - 1];
          const right = board[index];
          assert.ok(left.accepted > right.accepted ||
            (left.accepted === right.accepted && left.rejected < right.rejected) ||
            (left.accepted === right.accepted && left.rejected === right.rejected && left.peer < right.peer));
        }
      }
    ),
    { seed: propertySeed(167005), numRuns: 12 }
  );
  assert.deepEqual(scoreboard([{ at: "", kind: "verdict_sent", request_id: null, peer: 42 as never, scope: null, reason: "accepted", payload_hash: null }]), []);
});

test("property wave167d: diagnostics redact short environment secrets, provider tokens, and hidden Unicode", () => {
  fc.assert(
    fc.property(hexText(2), hexText(12), dangerousControl, (secret, tokenSuffix, ch) => {
      const githubToken = `ghp_${tokenSuffix}`;
      const gitlabToken = `glpat-${tokenSuffix}`;
      const input = `secret=${secret} github=${githubToken} gitlab=${gitlabToken} hidden=x${ch}y`;
      const redacted = redactSensitiveText(input, { API_TOKEN: secret });
      assert.equal(redacted.includes(secret), false);
      assert.equal(redacted.includes(githubToken), false);
      assert.equal(redacted.includes(gitlabToken), false);
      assert.equal(redacted.includes(ch), false);
      assert.equal(hasUnsafeControl(redacted, { allowPlainWhitespace: true }), false);
    }),
    { seed: propertySeed(167006), numRuns: PROPERTY_RUNS }
  );
  const direct = redactSensitiveText("token abc hidden=x\u0085y", { API_TOKEN: "abc" });
  assert.equal(direct.includes("abc"), false);
  assert.equal(direct.includes("\u0085"), false);
});

test("property wave167d: display names remove extended invisible Unicode and clean fallback inside the cap", () => {
  const capArb = fc.oneof(fc.integer({ min: 1, max: 16 }), fc.constantFrom(0, -2, Number.NaN, Number.POSITIVE_INFINITY));
  fc.assert(
    fc.property(dangerousControl, capArb, (ch, cap) => {
      const normalized = normalizeDisplayName(`a${ch}b`, `f${ch}z`, cap);
      const effectiveCap = Number.isFinite(cap) && cap > 0 ? Math.max(1, Math.floor(cap)) : 64;
      assert.ok([...normalized].length <= effectiveCap);
      assert.equal(hasUnsafeControl(normalized), false);
      assert.equal(/[^\s\p{C}\p{Zl}\p{Zp}]/u.test(normalized), true);
      const onlyInvisible = cleanDisplayName(`${ch}${ch}`, cap);
      assert.equal(onlyInvisible, null);
    }),
    { seed: propertySeed(167007), numRuns: PROPERTY_RUNS }
  );
  assert.equal(cleanDisplayName("a\ue000b"), "a b");
  assert.equal(normalizeDisplayName(" ", "bad\ue000fallback", 64), "bad fallback");
});

test("property wave167d: HTTP error classes clamp malformed statuses and sanitize error text", () => {
  const statusArb = fc.oneof(fc.integer({ min: -1000, max: 1000 }), fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, 0.5));
  fc.assert(
    fc.property(statusArb, hexText(12), dangerousControl, (status, tokenSuffix, ch) => {
      const token = `ghp_${tokenSuffix}`;
      const message = `bad${ch}token ${token} ${"x".repeat(300)}`;
      const helper = new HelperHttpError(status, message);
      const hub = new HubError(status, message);
      const expectedHelper = Number.isSafeInteger(status) && status >= 400 && status <= 599 ? status : 500;
      const expectedHub = Number.isSafeInteger(status) && status >= 0 && status <= 599 ? status : 0;
      assert.equal(helper.status, expectedHelper);
      assert.equal(hub.status, expectedHub);
      for (const error of [helper, hub]) {
        assert.ok([...error.message].length <= 240);
        assert.equal(hasUnsafeControl(error.message), false);
        assert.equal(error.message.includes(token), false);
      }
    }),
    { seed: propertySeed(167008), numRuns: PROPERTY_RUNS }
  );
  const direct = new HelperHttpError(Number.NaN, "bad\u0085ghp_0123456789ab");
  assert.equal(direct.status, 500);
  assert.equal(direct.message.includes("ghp_0123456789ab"), false);
  assert.equal(hasUnsafeControl(direct.message), false);
});

test("property wave167d: identity cache rejects hidden keys and values before caching", async () => {
  await fc.assert(
    fc.asyncProperty(dangerousControl, hexText(8), async (ch, suffix) => {
      const cache = new BoundedIdentityCache(4);
      let lookups = 0;
      const lookup = async () => {
        lookups += 1;
        return `0x${suffix}`;
      };
      assert.equal(await cache.resolve(`key${ch}`, lookup), "");
      assert.equal(lookups, 0);

      lookups = 0;
      assert.equal(await cache.resolve("good-key", async () => `value${ch}`), "");
      assert.equal(await cache.resolve("good-key", async () => {
        lookups += 1;
        return `value${ch}`;
      }), "");
      assert.equal(lookups, 1, "control-bearing lookup values must not be cached");

      const longKey = "k".repeat(IDENTITY_CACHE_MAX_KEY_BYTES + 1);
      let longLookups = 0;
      assert.equal(await cache.resolve(longKey, async () => {
        longLookups += 1;
        return "value";
      }), "value");
      assert.equal(await cache.resolve(longKey, async () => {
        longLookups += 1;
        return "value";
      }), "value");
      assert.equal(longLookups, 2);
    }),
    { seed: propertySeed(167009), numRuns: 12 }
  );
  for (const limit of [IDENTITY_CACHE_MAX_ENTRIES + 1, Number.MAX_SAFE_INTEGER, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => new BoundedIdentityCache(limit), /invalid_identity_cache_limit/);
  }
  const directCache = new BoundedIdentityCache(2);
  let directLookups = 0;
  assert.equal(await directCache.resolve("key\u0085", async () => {
    directLookups += 1;
    return "value";
  }), "");
  assert.equal(directLookups, 0);
});

test("property wave167d: malformed hub JSON fails with a stable error that never echoes response secrets", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(16), async (secret) => {
      const response = new Response(`{"token":"${secret}"`, { status: 200 });
      await assert.rejects(
        readJsonResponseBounded(response),
        (error: unknown) => error instanceof HubResponseBadJsonError && error.message === "hub_response_bad_json" && !error.message.includes(secret)
      );
    }),
    { seed: propertySeed(167010), numRuns: PROPERTY_RUNS }
  );
});

test("property wave167d: malformed UTF-8 hub responses fail instead of becoming replacement text", async () => {
  const invalidByte = fc.constantFrom(0x80, 0xff, 0xfe, 0xc0);
  await fc.assert(
    fc.asyncProperty(invalidByte, async (byte) => {
      const prefix = new TextEncoder().encode("{\"x\":\"");
      const suffix = new TextEncoder().encode("\"}");
      const bytes = new Uint8Array(prefix.length + 1 + suffix.length);
      bytes.set(prefix, 0);
      bytes[prefix.length] = byte;
      bytes.set(suffix, prefix.length + 1);
      await assert.rejects(readJsonResponseBounded(new Response(bytes)));
    }),
    { seed: propertySeed(167011), numRuns: PROPERTY_RUNS }
  );
});

test("property wave167d: positive fractional hub byte caps mean at least one byte and never zero", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), fc.double({ min: 0.1, max: 3.9, noNaN: true }), async (length, cap) => {
      const response = new Response("1".repeat(length), { status: 200 });
      const effectiveCap = Math.max(1, Math.floor(cap));
      if (length <= effectiveCap) {
        assert.equal(await readJsonResponseBounded(response, cap), Number("1".repeat(length)));
      } else {
        await assert.rejects(readJsonResponseBounded(response, cap), /hub_response_too_large/);
      }
    }),
    { seed: propertySeed(167012), numRuns: PROPERTY_RUNS }
  );
  const originalTimeout = AbortSignal.timeout;
  let observedTimeout = -1;
  try {
    AbortSignal.timeout = ((ms: number) => {
      observedTimeout = ms;
      return originalTimeout(1000);
    }) as typeof AbortSignal.timeout;
    const init = hubRequestInit({}, 0.5);
    assert.equal(init.signal instanceof AbortSignal, true);
    assert.equal(init.redirect, "error");
  } finally {
    AbortSignal.timeout = originalTimeout;
  }
  assert.equal(observedTimeout, 1);
});

test("property wave167d: room inbox rejects malformed message timestamps without persisting them", async () => {
  const badTimestamp = fc.constantFrom(
    "",
    "not-a-date",
    "2026-02-30T00:00:00.000Z",
    "2026-01-01",
    "2026-01-01T00:00:00",
    "2026-01-01T25:00:00.000Z"
  );
  await fc.assert(
    fc.asyncProperty(badTimestamp, hexText(8), async (sentAt, id) => {
      await withTmp("wave167d-inbox-time-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        await assert.rejects(inbox.claim(id, roomMessage(id, sentAt)), /invalid_room_message_timestamp/);
        assert.deepEqual(inbox.summary(), []);
        assert.equal(await inbox.claim(id, roomMessage(id)), true);
        await assert.rejects(inbox.claim(`dedupe-${id}`, roomMessage(`inner-${id}`)), /invalid_room_message_id/);
      });
    }),
    { seed: propertySeed(167013), numRuns: 8 }
  );
});

test("property wave167d: room inbox rejects negative cursors and non-timer-safe wait timeouts", async () => {
  const badTimeout = fc.constantFrom(-1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, 2_147_483_648);
  await withTmp("wave167d-inbox-cursor-", async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    await fc.assert(
      fc.asyncProperty(fc.integer({ min: -1000, max: -1 }), async (cursor) => {
        await assert.rejects(inbox.read({ cursor, peek: true }), /invalid_cursor/);
      }),
      { seed: propertySeed(167014), numRuns: PROPERTY_RUNS }
    );
    await fc.assert(
      fc.asyncProperty(badTimeout, async (timeoutMs) => {
        await assertInvalidWait(inbox, timeoutMs as number);
      }),
      { seed: propertySeed(167015), numRuns: PROPERTY_RUNS }
    );
    const immediate = await inbox.wait({}, 0, new AbortController().signal);
    assert.equal(immediate.messages.length, 0);
  });
});


test("property wave167d: room inbox clocks reject nonfinite and negative values instead of pruning corrupted state", async () => {
  const badClock = fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1);
  await fc.assert(
    fc.asyncProperty(badClock, async (clockValue) => {
      await withTmp("wave167d-inbox-clock-", async (dir) => {
        await assert.rejects(
          RoomInbox.open(path.join(dir, "inbox.json"), { now: () => clockValue }),
          /invalid_room_inbox_clock/
        );
      });
    }),
    { seed: propertySeed(167017), numRuns: 8 }
  );
});

test("property wave167d: corrupted inbox snapshots fail closed on broken id and sequence relationships", async () => {
  const mutation = fc.constantFrom("duplicate-ids", "missing-id-record", "out-of-order-seq", "outer-inner-id-mismatch", "invalid-stored-sentAt", "valid-control");
  await fc.assert(
    fc.asyncProperty(mutation, async (kind) => {
      await withTmp("wave167d-inbox-corrupt-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const m0 = roomMessage("m0");
        const m1 = roomMessage("m1", "2026-01-01T00:00:01.000Z");
        const base = {
          version: 2,
          baseCursor: 0,
          nextCursor: 1,
          acknowledged: 0,
          delivered: 1,
          nextSegment: 1,
          ids: [["m0", { handled: false, messageSeq: 0 }]],
          messages: [{ seq: 0, id: "m0", message: m0 }],
        };
        let snapshot: unknown = base;
        if (kind === "duplicate-ids") snapshot = { ...base, ids: [...base.ids, ["m0", { handled: true, messageSeq: 0 }]] };
        if (kind === "missing-id-record") snapshot = { ...base, ids: [] };
        if (kind === "out-of-order-seq") {
          snapshot = {
            ...base,
            nextCursor: 2,
            delivered: 2,
            ids: [...base.ids, ["m1", { handled: false, messageSeq: 1 }]],
            messages: [
              { seq: 1, id: "m1", message: m1 },
              { seq: 0, id: "m0", message: m0 },
            ],
          };
        }
        if (kind === "outer-inner-id-mismatch") snapshot = { ...base, messages: [{ seq: 0, id: "m0", message: roomMessage("inside") }] };
        if (kind === "invalid-stored-sentAt") snapshot = { ...base, messages: [{ seq: 0, id: "m0", message: roomMessage("m0", "not-a-date") }] };
        await writePrivateJson(file, snapshot);
        if (kind === "valid-control") {
          const inbox = await RoomInbox.open(file, { now: () => Date.parse("2026-01-02T00:00:00.000Z") });
          assert.equal(inbox.summary().length, 1);
        } else {
          await assert.rejects(RoomInbox.open(file), /corrupt_room_inbox/);
        }
      });
    }),
    { seed: propertySeed(167016), numRuns: 12 }
  );
  await withTmp("wave167d-inbox-corrupt-direct-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const message = roomMessage("m0");
    await writePrivateJson(file, {
      version: 2,
      baseCursor: 0,
      nextCursor: 1,
      acknowledged: 0,
      delivered: 1,
      nextSegment: 1,
      ids: [],
      messages: [{ seq: 0, id: "m0", message }],
    });
    await assert.rejects(RoomInbox.open(file), /corrupt_room_inbox/);
  });
});

test("property wave167d: work-state IPC drops invalid event kinds and reporter failures never alter completion outcomes", async () => {
  fc.assert(
    fc.property(fc.string({ minLength: 0, maxLength: 48 }), fc.constantFrom(...SEAT_WORK_STATES), (kind, state) => {
      const encoded = encodeSeatWorkStateIpc(state, kind as never);
      const expected = (WORKSTREAM_EVENT_KINDS as readonly string[]).includes(kind) ? kind : fallbackWorkstreamEventForState(state);
      assert.equal(encoded.workstream.kind, expected);
      assert.equal((WORKSTREAM_EVENT_KINDS as readonly string[]).includes(encoded.workstream.kind), true);
    }),
    { seed: propertySeed(167018), numRuns: PROPERTY_RUNS }
  );
  for (const badState of ["done", "", null, 1, Number.NaN]) {
    assert.throws(() => encodeSeatWorkStateIpc(badState as never), /invalid_seat_work_state/);
  }
  assert.equal(encodeSeatWorkStateIpc("working", "not_a_real_event" as never).workstream.kind, "assistant_started");
  const artifactOnly = encodeSeatWorkStateIpc("working", {
    kind: "assistant_finished",
    artifact: { kind: "encrypted_attachment", id: "att-1", label: "私有文件名", extra: "secret" },
  });
  assert.deepEqual(artifactOnly.workstream.artifact, { kind: "encrypted_attachment", id: "att-1" });

  await fc.assert(
    fc.asyncProperty(fc.boolean(), async (completeFails) => {
      let emitCalls = 0;
      const wrapped = completeWithWorkState(
        async () => {
          if (completeFails) throw new Error("model boom");
          return "ok";
        },
        () => {
          emitCalls += 1;
          throw new Error("reporter boom");
        }
      );
      if (completeFails) await assert.rejects(wrapped("prompt"), /model boom/);
      else assert.equal(await wrapped("prompt"), "ok");
      assert.ok(emitCalls >= 1);
    }),
    { seed: propertySeed(167019), numRuns: PROPERTY_RUNS }
  );
});
