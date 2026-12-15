import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { readOpenedOutboxTextBounded } from "../bot-bridge.ts";
import { decodeEnvelope, ENVELOPE_PREFIX } from "../envelope.ts";
import { OutgoingRequests } from "../outgoingRequests.ts";
import { decide, normalizeRules } from "../rulesEngine.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { ethAddress, propertySeed } from "../__properties__/propertyTestUtils.ts";

const TO = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const ACTOR = "0x1111111111111111111111111111111111111111";
const RULE_DECISIONS = ["allow", "ask", "cannot"];

async function withTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function disclosureText(payload: unknown, grantScope = "calendar.free_busy"): string {
  return `${ENVELOPE_PREFIX}${JSON.stringify({
    kind: "disclosure",
    request_id: "req-wave117d",
    to: TO,
    grant: {
      grant_id: "grant-wave117d",
      owner: ACTOR,
      audience: "claude-code",
      request_id: "req-wave117d",
      scope: grantScope,
      constraints: grantScope === "calendar.free_busy"
        ? { date_from: "2026-10-05", date_to: "2026-10-09" }
        : { date_from: "", date_to: "" },
      payload_hash: "0".repeat(64),
      expires_at: "2099-01-01T00:00:00.000Z",
      max_uses: 1,
    },
    signature: "sig",
    payload,
  })}`;
}

const validBusyPayload = {
  scope: "calendar.free_busy",
  date_from: "2026-10-05",
  date_to: "2026-10-09",
  busy: [{ start: "2026-10-06T09:00:00.000Z", end: "2026-10-06T10:00:00.000Z" }],
};

const validReceiptPayload = {
  scope: "email.receipt",
  subject: "车票",
  sent_at: "2026-10-06T08:30:00.000Z",
  attachment_name: "ticket.pdf",
  attachment_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  body_excerpt: "北京南至上海虹桥 G102 车票已出",
};

test("wave117d: disclosure payloads decode only as closed schemas bound to the grant scope", async () => {
  assert.notEqual(decodeEnvelope(disclosureText(validBusyPayload)), null);
  assert.notEqual(decodeEnvelope(disclosureText(validReceiptPayload, "email.receipt")), null);

  const malformedPayloads: unknown[] = [
    { ...validBusyPayload, extra: "smuggled" },
    { ...validBusyPayload, scope: "email.receipt" },
    { ...validBusyPayload, busy: [{ start: "2026-10-06T09:00:00.000Z", end: "2026-10-06T09:00:00.000Z" }] },
    { ...validBusyPayload, busy: "not-an-array" },
    { ...validReceiptPayload, subject: { nested: true } },
    { ...validReceiptPayload, attachment_sha256: "not-a-sha256" },
    { ...validReceiptPayload, sent_at: "2026-02-30T10:00:00.000Z" },
    { ...validReceiptPayload, sent_at: "2026-10-06T24:00:00.000Z" },
  ];
  await fc.assert(
    fc.property(fc.constantFrom(...malformedPayloads), (payload) => {
      assert.equal(decodeEnvelope(disclosureText(payload)), null);
    }),
    { seed: propertySeed(11701), numRuns: malformedPayloads.length }
  );
});

test("wave117d: persisted outgoing registries refuse syntactically valid oversize JSON before allocation", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(" ", "\n", "\t"), async (whitespace) => {
      await withTmp("mapr-wave117d-outgoing-", async (dir) => {
        const file = path.join(dir, "outgoing.json");
        await writeFile(file, `[]${whitespace.repeat(1024 * 1024)}`, "utf8");
        const registry = new OutgoingRequests(file);
        await assert.rejects(registry.load(), /too large|refusing/i);
      });
    }),
    { seed: propertySeed(11702), numRuns: 3 }
  );
});

test("wave117d: object magic keys cannot become invalid rule decisions or mutate rule-map prototypes", async () => {
  await fc.assert(
    fc.property(fc.constantFrom("__proto__", "constructor", "prototype"), (key) => {
      const normalized = normalizeRules({ house: { [key]: "allow" }, actors: {} });
      const policy = { allow: {}, max_range_days: 14, rules: normalized };
      const hit = decide(normalized, policy, { actor: ACTOR, kind: "action", scope: key });
      assert.equal(hit.decision, "cannot");
      assert.equal(RULE_DECISIONS.includes(hit.decision), true);
    }),
    { seed: propertySeed(11703), numRuns: 6 }
  );

  await fc.assert(
    fc.property(ethAddress(), () => {
      const maliciousActors = JSON.parse('{"__proto__":{"gmail.send":"allow"}}');
      const normalized = normalizeRules({ house: {}, actors: maliciousActors });
      assert.equal(Object.getPrototypeOf(normalized.actors), Object.prototype);
    }),
    { seed: propertySeed(11704), numRuns: 8 }
  );
});

test("wave117d: oversized XMTP group rosters fail closed instead of unbounded parsing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 4097, max: 4104 }), async (memberCount) => {
      const members = Array.from({ length: memberCount }, (_, index) => ({
        accountIdentifiers: [{ identifier: `0x${index.toString(16).padStart(40, "0")}` }],
      }));
      const cache = new GroupMemberCache(60_000, 1);
      const allowed = await cache.allows(`0x${(0).toString(16).padStart(40, "0")}`, {
        id: "oversized-group",
        members: async () => members,
      });
      assert.equal(allowed, false);
    }),
    { seed: propertySeed(11705), numRuns: 3 }
  );
});

test("wave117d: outbox reads continue across deterministic short reads until EOF", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.integer({ min: 1, max: 5 }), { minLength: 1, maxLength: 8 }), async (readSizes) => {
      const source = Buffer.from("short-read-outbox-中文-boundary", "utf8");
      let position = 0;
      let calls = 0;
      let closed = false;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async (buffer: Buffer, offset: number, length: number) => {
          const amount = Math.min(readSizes[calls % readSizes.length], length, source.length - position);
          source.copy(buffer, offset, position, position + amount);
          position += amount;
          calls += 1;
          return { bytesRead: amount };
        },
        close: async () => {
          closed = true;
        },
      };
      const read = await readOpenedOutboxTextBounded(handle, 1024);
      assert.deepEqual(read, { status: "ok", text: source.toString("utf8") });
      assert.equal(calls > 1, true);
      assert.equal(closed, true);
    }),
    { seed: propertySeed(11706), numRuns: 16 }
  );
});

test("wave117d: short reads cannot hide an oversize outbox file", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), async (readSize) => {
      const maxBytes = 8;
      const source = Buffer.alloc(maxBytes + 2, 120);
      let position = 0;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async (buffer: Buffer, offset: number, length: number) => {
          const amount = Math.min(readSize, length, source.length - position);
          source.copy(buffer, offset, position, position + amount);
          position += amount;
          return { bytesRead: amount };
        },
        close: async () => {},
      };
      const read = await readOpenedOutboxTextBounded(handle, maxBytes);
      assert.equal(read.status, "too_large");
      assert.equal(position <= maxBytes + 1, true);
    }),
    { seed: propertySeed(11707), numRuns: 8 }
  );
});
