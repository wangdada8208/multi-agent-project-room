import assert from "node:assert/strict";
import { appendFile, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { canonicalStringify } from "../canonical.ts";
import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  encodeEnvelope,
  ENVELOPE_PREFIX,
  type RequestEnvelope,
} from "../envelope.ts";
import { appendLedger, buildLedgerEntry, readLedger, verifyLedger } from "../ledger.ts";
import { buildRequestEnvelope } from "../outgoingRequest.ts";
import { authorizeMcpSend, MAX_MCP_APPROVAL_FILES } from "../mcp.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { ethAddress, propertySeed, withTmp } from "./propertyTestUtils.ts";

const TO = "0x1111111111111111111111111111111111111111";
const SELF = "0x2222222222222222222222222222222222222222";

function requestEnvelope(overrides: Partial<RequestEnvelope> = {}): RequestEnvelope {
  return {
    kind: "request",
    request_id: "req-1",
    to: TO,
    scope: "calendar.free_busy",
    purpose: "check availability",
    constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
    ...overrides,
  };
}

test("property: concurrent MCP approval issuance never leaves more files than the hard cap", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: MAX_MCP_APPROVAL_FILES + 1, max: MAX_MCP_APPROVAL_FILES + 8 }), async (burst) => {
      await withTmp("mapr-wave110d-mcp-race-", async (dir) => {
        await Promise.all(Array.from({ length: burst }, (_, index) => authorizeMcpSend(dir, "room", `send-${index}`)));
        const files = (await readdir(path.join(dir, "mcp-approvals"))).filter((name) => name.endsWith(".json"));
        assert.ok(files.length <= MAX_MCP_APPROVAL_FILES,
          `concurrent issuance left ${files.length} approval files above cap ${MAX_MCP_APPROVAL_FILES}`);
      });
    }),
    { seed: propertySeed(11001), numRuns: 5 }
  );
});

test("property: concurrent forced member refreshes cannot write a stale older roster over a newer empty roster", async () => {
  await fc.assert(
    fc.asyncProperty(ethAddress(), async (member) => {
      const cache = new GroupMemberCache(60_000);
      let calls = 0;
      let releaseFirst!: () => void;
      const firstGate = new Promise<void>((resolve) => { releaseFirst = resolve; });
      let firstStarted!: () => void;
      const started = new Promise<void>((resolve) => { firstStarted = resolve; });
      const group = {
        id: "group-under-test",
        members: async () => {
          calls += 1;
          if (calls === 1) {
            firstStarted();
            await firstGate;
            return [{ accountIdentifiers: [{ identifier: member }] }];
          }
          return [];
        },
      };

      const first = cache.allows(member, group, { forceRefresh: true });
      await started;
      const second = cache.allows(member, group, { forceRefresh: true });
      await new Promise<void>((resolve) => setImmediate(resolve));
      releaseFirst();

      assert.equal(await first, true);
      assert.equal(await second, false);
      assert.equal(await cache.allows(member, group), false,
        "an older in-flight roster must not be reusable after the newer empty roster wins");
    }),
    { seed: propertySeed(11002), numRuns: 8 }
  );
});

test("property: non-finite or negative member cache TTLs are rejected instead of pinning rosters forever", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1), (ttl) => {
      assert.throws(() => new GroupMemberCache(ttl), /invalid_group_member_cache_ttl/);
    }),
    { seed: propertySeed(11003), numRuns: 8 }
  );
  assert.equal(new GroupMemberCache(0).size(), 0);
});

test("property: canonical serialization preserves sorted numeric-like keys and own __proto__ keys", async () => {
  await fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 999 }),
      fc.integer({ min: 0, max: 999 }),
      (numericValue, protoValue) => {
        assert.equal(
          canonicalStringify({ "10": numericValue, "2": protoValue }),
          `{"10":${numericValue},"2":${protoValue}}`
        );
        const parsed = JSON.parse(`{"__proto__":{"x":${protoValue}},"a":${numericValue}}`);
        assert.equal(
          canonicalStringify(parsed),
          `{"__proto__":{"x":${protoValue}},"a":${numericValue}}`
        );
        assert.notEqual(canonicalStringify(parsed), canonicalStringify({ a: numericValue }));
      }
    ),
    { seed: propertySeed(11004), numRuns: 24 }
  );
});

test("property: envelope date ranges are real ordered calendar dates", async () => {
  const invalidRanges = [
    { date_from: "2026-02-29", date_to: "2026-03-01" },
    { date_from: "2026-04-31", date_to: "2026-05-01" },
    { date_from: "2026-10-09", date_to: "2026-10-05" },
  ];
  await fc.assert(
    fc.property(fc.integer({ min: 0, max: invalidRanges.length - 1 }), (index) => {
      const constraints = invalidRanges[index];
      assert.equal(decodeEnvelope(encodeEnvelope(requestEnvelope({ constraints }))), null);
      assert.deepEqual(
        buildRequestEnvelope({ to: TO, scope: "calendar.free_busy", purpose: "p", ...constraints }, SELF),
        { ok: false, reason: "bad_range" }
      );
    }),
    { seed: propertySeed(11005), numRuns: 12 }
  );
});

test("property: envelope identifiers reject control characters at the protocol boundary", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: 0, max: 32 }), fc.integer({ min: 0, max: 4 }), (codepoint, position) => {
      const code = codepoint === 32 ? 0x7f : codepoint;
      const base = "req-1";
      const at = Math.min(position, base.length);
      const requestId = `${base.slice(0, at)}${String.fromCharCode(code)}${base.slice(at)}`;
      assert.equal(decodeEnvelope(encodeEnvelope(requestEnvelope({ request_id: requestId }))), null);
    }),
    { seed: propertySeed(11006), numRuns: 24 }
  );
  assert.deepEqual(
    buildActionRequestEnvelope({ to: TO, action: "gmail.send", params: {}, purpose: "bad\0purpose" }, SELF),
    { ok: false, reason: "bad_purpose" }
  );
  assert.deepEqual(
    buildRequestEnvelope({ to: TO, scope: "calendar.free_busy", purpose: "bad\0purpose", date_from: "2026-10-05", date_to: "2026-10-09" }, SELF),
    { ok: false, reason: "bad_purpose" }
  );
});

test("property: action params and whole envelopes enforce byte caps rather than UTF-16 length caps", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: 2729, max: 2800 }), fc.integer({ min: 21_845, max: 21_900 }), (unicodeLength, fillerLength) => {
      const params = { x: "字".repeat(unicodeLength) };
      assert.deepEqual(
        buildActionRequestEnvelope({ to: TO, action: "gmail.send", params, purpose: "p" }, SELF),
        { ok: false, reason: "bad_params" }
      );
      const actionWire = {
        kind: "action_request",
        request_id: "req-action",
        to: TO,
        action: "gmail.send",
        params,
        purpose: "p",
      };
      assert.equal(decodeEnvelope(ENVELOPE_PREFIX + JSON.stringify(actionWire)), null);

      const largeWire = { ...requestEnvelope(), ignored_filler: "字".repeat(fillerLength) };
      const encoded = ENVELOPE_PREFIX + JSON.stringify(largeWire);
      assert.ok(textByteLength(encoded) > 64 * 1024);
      assert.ok(encoded.length < 64 * 1024, "this case must distinguish bytes from UTF-16 length");
      assert.equal(decodeEnvelope(encoded), null);
    }),
    { seed: propertySeed(11007), numRuns: 12 }
  );

  const cyclic: Record<string, unknown> = {};
  cyclic.self = cyclic;
  assert.deepEqual(
    buildActionRequestEnvelope({ to: TO, action: "gmail.send", params: cyclic, purpose: "p" }, SELF),
    { ok: false, reason: "bad_params" }
  );
});

function textByteLength(value: string): number {
  return Buffer.byteLength(value, "utf8");
}

test("property: valid JSON primitives in a ledger are malformed rows, never legacy entries or verifier crashes", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(null, 42, true, "corrupt", []), async (artifact) => {
      await withTmp("mapr-wave110d-ledger-primitive-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        await writeFile(file, `${JSON.stringify(artifact)}\n`, "utf8");
        const verification = await verifyLedger(file);
        assert.equal(verification.ok, false);
        assert.equal(verification.malformed_lines, 1);
        assert.ok(verification.issues.some((issue) => issue.code === "malformed_line" && issue.line === 1));
        assert.deepEqual(await readLedger(file), []);
      });
    }),
    { seed: propertySeed(11008), numRuns: 10 }
  );
});

test("property: ledger verification reports real file line numbers across malformed rows", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("not json", "null", "42"), async (corruptLine) => {
      await withTmp("mapr-wave110d-ledger-lines-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        await appendLedger(file, buildLedgerEntry({
          now: new Date("2026-10-01T00:00:00Z"),
          kind: "request_sent",
          requestId: "line-1",
        }));
        await appendFile(file, `\n${corruptLine}\n`, "utf8");
        await appendLedger(file, buildLedgerEntry({
          now: new Date("2026-10-01T00:01:00Z"),
          kind: "request_sent",
          requestId: "line-3",
        }));

        const lines = (await readFile(file, "utf8")).trim().split("\n");
        const tampered = JSON.parse(lines[3]);
        tampered.reason = "forged";
        lines[3] = JSON.stringify(tampered);
        await writeFile(file, `${lines.join("\n")}\n`, "utf8");

        const verification = await verifyLedger(file);
        assert.equal(verification.ok, false);
        assert.ok(verification.issues.some((issue) => issue.code === "malformed_line" && issue.line === 3));
        assert.ok(verification.issues.some((issue) => issue.code === "entry_hash_mismatch" && issue.line === 4),
          `expected line 4 in ${JSON.stringify(verification.issues)}`);
      });
    }),
    { seed: propertySeed(11009), numRuns: 9 }
  );
});
