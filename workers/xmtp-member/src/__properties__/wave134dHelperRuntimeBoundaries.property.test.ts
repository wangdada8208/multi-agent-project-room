import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendDiagnosticEvent, redactSensitiveText } from "../diagnostics.ts";
import { cleanDisplayName, normalizeDisplayName } from "../helper/displayName.ts";
import { deriveTrayState } from "../helper/trayState.ts";
import { truncateUtf8Bytes, MAX_REPLY_BYTES } from "../engines/types.ts";
import { PointerBeaconReducer } from "../pointerBeacon.ts";
import { copyOutputChunkWithinCap, runCli } from "../engines/cliEngines.ts";
import { binaryText, hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const secretArb = hexText(24).map((hex) => `s3cr3t-${hex}-value`);
const numberArb = fc.oneof(
  fc.double({ min: -1000, max: 100000, noNaN: true }),
  fc.constant(Number.NaN),
  fc.constant(Number.POSITIVE_INFINITY),
  fc.constant(Number.NEGATIVE_INFINITY),
  fc.constant(0),
  fc.constant(-1),
);

function effectiveCap(raw: number, fallback: number): number {
  return Number.isFinite(raw) && raw > 0 ? Math.max(1, Math.floor(raw)) : raw === 0 ? 0 : fallback;
}

test("property: diagnostic redaction never leaves JSON-quoted, Cookie-line, or Basic-auth secrets behind", () => {
  fc.assert(
    fc.property(secretArb, (secret) => {
      const b64 = Buffer.from(`user:${secret}`, "utf8").toString("base64");
      const containers = [
        `{"api_key":"${secret}"}`,
        `{"token": "${secret}", "ok": true}`,
        `{'password': '${secret}'}`,
        `Cookie: session=aaa111; prefs=${secret}`,
        `Set-Cookie: id=1; data=${secret}; Path=/`,
        `Authorization: Basic ${b64}`,
        `authorization: Basic ${b64}`,
        `Basic ${b64}`,
        `{"cookie":"session=abc; other=${secret}"}`,
      ];
      for (const input of containers) {
        const out = redactSensitiveText(input, {});
        assert.equal(out.includes(secret), false, `secret leaked from: ${input} -> ${out}`);
        assert.equal(out.includes(b64), false, `basic credential leaked from: ${input} -> ${out}`);
      }
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13401) },
  );
});

test("diagnostic event objects never persist raw cookie or session values to the JSONL file", async () => {
  await withTmp("wave134d-diag-", async (dir) => {
    const file = path.join(dir, "diag.jsonl");
    const secret = "s3cr3t-cookie-value-1234567890";
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "probe",
      occurredAt: "2026-12-11T00:00:00.000Z",
      detail: { cookie: `session=abc; prefs=${secret}`, sessionId: secret },
    }, { HOME: dir });
    const text = await readFile(file, "utf8");
    assert.equal(text.includes(secret), false, `diagnostic file leaked secret: ${text}`);
  });
});

test("property: tray badge count stays a finite safe integer for any numeric signals", () => {
  fc.assert(
    fc.property(numberArb, numberArb, fc.boolean(), fc.boolean(), (age, pending, paused, working) => {
      const out = deriveTrayState({
        seatHeartbeatAgeSeconds: age,
        pendingDecisions: pending,
        paused,
        anyWorking: working,
      });
      assert.ok(Number.isSafeInteger(out.badgeCount) && out.badgeCount >= 0, `badge: ${out.badgeCount}`);
      assert.equal(JSON.parse(JSON.stringify(out)).badgeCount, out.badgeCount);
      const offline = !Number.isFinite(age) || age > 90;
      if (offline) {
        assert.equal(out.state, "offline");
        assert.equal(out.badgeCount, 0);
      } else if (Number.isFinite(pending) && Math.floor(pending) > 0) {
        assert.equal(out.state, "needs_you");
        assert.equal(out.badgeCount, Math.floor(pending));
      } else if (pending === Number.POSITIVE_INFINITY) {
        assert.equal(out.state, "needs_you");
        assert.ok(out.badgeCount > 0);
      } else if (out.state !== "needs_you") {
        assert.equal(out.badgeCount, 0);
      }
      if (paused && !offline && !(pending > 0)) assert.notEqual(out.state, "working");
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13402) },
  );
});

test("property: display-name caps never yield empty-or-negative-slice artifacts", () => {
  fc.assert(
    fc.property(unicodeText(0, 60), numberArb, (value, maxLength) => {
      const cleaned = cleanDisplayName(value, maxLength);
      const cap = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 64;
      if (cleaned !== null) {
        assert.ok(cleaned.length > 0, "non-null display name must be non-empty");
        assert.ok([...cleaned].length <= cap, `length ${[...cleaned].length} > cap ${cap}`);
      }
      const normalized = normalizeDisplayName(value, "fallback-name", maxLength);
      assert.ok(normalized.length > 0);
      assert.ok([...normalized].length <= Math.max(cap, [..."fallback-name"].length) || normalized === "fallback-name");
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13403) },
  );
});

test("property: truncateUtf8Bytes output never exceeds the effective byte cap and stays a prefix", () => {
  fc.assert(
    fc.property(fc.oneof(unicodeText(0, 200), binaryText(0, 200)), numberArb, (text, capRaw) => {
      const out = truncateUtf8Bytes(text, capRaw);
      const cap = effectiveCap(capRaw, MAX_REPLY_BYTES);
      assert.ok(Buffer.byteLength(out, "utf8") <= cap, `bytes ${Buffer.byteLength(out)} > cap ${cap}`);
      assert.ok(text.startsWith(out), "truncated output must be a prefix of the input");
      assert.equal(out.includes("\uFFFD") === false || text.includes("\uFFFD"), true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13404) },
  );
});

test("property: copyOutputChunkWithinCap keeps exactly the clamped number of bytes", () => {
  fc.assert(
    fc.property(hexText(32), numberArb, (hex, room) => {
      const chunk = Buffer.from(hex, "utf8");
      const kept = copyOutputChunkWithinCap(chunk, room);
      const expected = Number.isNaN(room) ? 0 : Math.min(chunk.length, Math.max(0, Math.floor(room)));
      assert.equal(kept.length, expected, `room=${room} kept=${kept.length} expected=${expected}`);
      assert.deepEqual(kept, chunk.subarray(0, expected));
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13405) },
  );
});

test("property: runCli retains at most the effective cap and reports truncation honestly", async () => {
  const capArb = fc.oneof(
    fc.integer({ min: 0, max: 512 }),
    fc.constant(Number.NaN),
    fc.constant(Number.POSITIVE_INFINITY),
    fc.constant(-7),
    fc.constant(64.9),
  );
  await fc.assert(
    fc.asyncProperty(capArb, fc.integer({ min: 0, max: 600 }), async (capRaw, payloadBytes) => {
      const cap = effectiveCap(capRaw, MAX_REPLY_BYTES);
      const result = await runCli({
        argv: [process.execPath, "-e", `process.stdout.write("x".repeat(${payloadBytes}))`],
        stdin: "",
        cwd: process.cwd(),
        signal: new AbortController().signal,
        env: { PATH: process.env.PATH ?? "" },
        maxOutputBytes: capRaw,
      });
      const kept = Math.min(payloadBytes, cap);
      assert.equal(Buffer.byteLength(result.stdout, "utf8"), kept);
      assert.equal(result.truncated, payloadBytes > cap);
    }),
    { numRuns: 12, seed: propertySeed(13406) },
  );
});

const FIXED_SECRET = "{{SECRET_wiqghr7l}}";

test("regression: double-quoted JSON api_key value is redacted whole", () => {
  const out = redactSensitiveText(`{"api_key":"${FIXED_SECRET}"}`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
  assert.equal(out, `{"api_key":"[redacted]"}`);
});

test("regression: spaced JSON token value is redacted whole", () => {
  const out = redactSensitiveText(`{"token": "${FIXED_SECRET}"}`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
});

test("regression: single-quoted JSON password value is redacted whole", () => {
  const out = redactSensitiveText(`{'password': '${FIXED_SECRET}'}`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
});

test("regression: quoted authorization JSON value is redacted whole", () => {
  const out = redactSensitiveText(`{"authorization":"${FIXED_SECRET}"}`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
});

test("regression: second cookie in a Cookie header no longer leaks", () => {
  const out = redactSensitiveText(`Cookie: session=aaa111; prefs=${FIXED_SECRET}`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
  assert.match(out, /\[redacted-cookie\]/);
});

test("regression: Set-Cookie data cookie no longer leaks", () => {
  const out = redactSensitiveText(`Set-Cookie: id=1; data=${FIXED_SECRET}; Path=/`, {});
  assert.equal(out.includes(FIXED_SECRET), false);
});

test("regression: standalone Basic credential is redacted", () => {
  const b64 = Buffer.from(`user:${FIXED_SECRET}`, "utf8").toString("base64");
  const out = redactSensitiveText(`Basic ${b64}`, {});
  assert.equal(out.includes(b64), false);
  assert.equal(out.includes(FIXED_SECRET), false);
});

test("regression: Basic credential after Authorization: residue is redacted", () => {
  const b64 = Buffer.from(`user:${FIXED_SECRET}`, "utf8").toString("base64");
  const out = redactSensitiveText(`Authorization: Basic ${b64}`, {});
  assert.equal(out.includes(b64), false, out);
});

test("regression: tray Infinity pending decisions keep needs_you with a finite badge", () => {
  const out = deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false });
  assert.equal(out.state, "needs_you");
  assert.ok(Number.isSafeInteger(out.badgeCount) && out.badgeCount > 0);
  assert.equal(JSON.parse(JSON.stringify(out)).badgeCount, out.badgeCount);
});

test("regression: tray NaN pending decisions fall back to zero without poisoning the badge", () => {
  const out = deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: Number.NaN, paused: true, anyWorking: true });
  assert.equal(out.state, "paused");
  assert.equal(out.badgeCount, 0);
});

test("regression: tray negative heartbeat age never reads as stale", () => {
  const out = deriveTrayState({ seatHeartbeatAgeSeconds: -9999, pendingDecisions: 0, paused: false, anyWorking: true });
  assert.equal(out.state, "working");
});

test("regression: display-name subnormal cap still keeps one visible character", () => {
  assert.equal(cleanDisplayName("Alice", 5e-324), "A");
});

test("regression: display-name negative cap no longer drops the last character", () => {
  assert.equal(cleanDisplayName("Alice", -1), "Alice");
});

test("regression: normalizeDisplayName with NaN cap uses the fallback instead of empty string", () => {
  assert.equal(normalizeDisplayName("   ", "fallback-name", Number.NaN), "fallback-name");
  assert.equal(normalizeDisplayName("Alice", "fallback-name", Number.NaN), "Alice");
});

test("regression: truncateUtf8Bytes with Infinity cap stays bounded by the default cap", () => {
  const out = truncateUtf8Bytes("x".repeat(MAX_REPLY_BYTES + 100), Number.POSITIVE_INFINITY);
  assert.equal(Buffer.byteLength(out, "utf8"), MAX_REPLY_BYTES);
});

test("regression: truncateUtf8Bytes with NaN cap falls back to the default cap", () => {
  const out = truncateUtf8Bytes("hello", Number.NaN);
  assert.equal(out, "hello");
});

test("regression: copyOutputChunkWithinCap with negative room keeps nothing", () => {
  assert.equal(copyOutputChunkWithinCap(Buffer.from("abcdef"), -1).length, 0);
});

test("regression: copyOutputChunkWithinCap with NaN room keeps nothing", () => {
  assert.equal(copyOutputChunkWithinCap(Buffer.from("abcdef"), Number.NaN).length, 0);
});

test("regression: copyOutputChunkWithinCap with Infinity room keeps the whole chunk", () => {
  assert.equal(copyOutputChunkWithinCap(Buffer.from("abcdef"), Number.POSITIVE_INFINITY).toString("utf8"), "abcdef");
});

test("regression: runCli NaN output cap falls back instead of dropping output silently", async () => {
  const result = await runCli({
    argv: [process.execPath, "-e", `process.stdout.write("hello-cap")`],
    stdin: "",
    cwd: process.cwd(),
    signal: new AbortController().signal,
    env: { PATH: process.env.PATH ?? "" },
    maxOutputBytes: Number.NaN,
  });
  assert.equal(result.stdout, "hello-cap");
  assert.equal(result.truncated, false);
});

test("regression: runCli Infinity output cap is bounded by the default cap", async () => {
  const result = await runCli({
    argv: [process.execPath, "-e", `process.stdout.write("y".repeat(70000))`],
    stdin: "",
    cwd: process.cwd(),
    signal: new AbortController().signal,
    env: { PATH: process.env.PATH ?? "" },
    maxOutputBytes: Number.POSITIVE_INFINITY,
  });
  assert.equal(Buffer.byteLength(result.stdout, "utf8"), MAX_REPLY_BYTES);
  assert.equal(result.truncated, true);
});

test("regression: diagnostic sessionId object values never persist to the JSONL file", async () => {
  await withTmp("wave134d-diag-session-", async (dir) => {
    const file = path.join(dir, "diag.jsonl");
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "probe",
      occurredAt: "2026-12-11T00:00:00.000Z",
      detail: { sessionId: FIXED_SECRET },
    }, { HOME: dir });
    const text = await readFile(file, "utf8");
    assert.equal(text.includes(FIXED_SECRET), false, `diagnostic file leaked session id: ${text}`);
  });
});

test("regression: PointerBeaconReducer applies reactions without a stored self address", () => {
  const reducer = new PointerBeaconReducer();
  const sender = "0x" + "7".repeat(40);
  const outcome = reducer.apply({ sender, beacon: { kind: "reaction", message_id: "m1", glyph: "👀", conv_seq: 1 } });
  assert.equal(outcome, "applied");
  assert.deepEqual(reducer.reactionsFor("m1"), [{ sender, glyph: "👀" }]);
});
