import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { chmod, writeFile } from "node:fs/promises";
import path from "node:path";
import { upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { upsertYamlServer } from "../configWrite/yamlConfig.ts";
import { upsertTomlServer } from "../configWrite/tomlConfig.ts";
import { readMcpConnection } from "../configWrite/install.ts";
import { validateGmailSendParams } from "../connectors/actionSchemas.ts";
import { usableToken } from "../connectors/googleCredential.ts";
import { excerpt } from "../connectors/redact.ts";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { parseBridgeArgs } from "../bot-bridge.ts";
import { POINTER_MAX_REACTION_ENTRIES, POINTER_MAX_REACTION_MESSAGES, POINTER_MAX_TRACKED_SENDERS, PointerBeaconReducer } from "../pointerBeacon.ts";
import { createLocalLoop } from "../localLoop.ts";
import { onInboundText } from "../onInboundText.ts";
import { defaultDetectDeps } from "../helper/knownAgents.ts";
import { BoundedIdentityCache, IDENTITY_CACHE_MAX_KEY_BYTES, IDENTITY_CACHE_MAX_VALUE_BYTES } from "../identityCache.ts";
import { hasUnicodeControlText } from "../textBoundary.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const invisibleUnicode = fc.constantFrom("\u200b", "\u200e", "\u202e", "\u2060", "\ufeff", "\u2028", "\u2029");
const validGmailParams = () => ({
  to: ["boss@example.com"],
  subject: "周五汇报",
  body: "本周进展：\n1. 完成 A",
});

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), { status: 200, headers: { "content-type": "application/json" } });
}

async function withConnectorCredential<T>(fn: (credentialPath: string) => Promise<T>): Promise<T> {
  return withTmp("wave166d-connector-", async (dir) => {
    const credentialPath = path.join(dir, "token.json");
    await writeFile(credentialPath, JSON.stringify({ access_token: "synthetic-token" }), { mode: 0o600 });
    await chmod(credentialPath, 0o600);
    return fn(credentialPath);
  });
}

test("property: JSON personal-agent config rejects invisible Unicode before merging", () => {
  fc.assert(
    fc.property(invisibleUnicode, (ch) => {
      const current = `{"mcpServers":{"existing":"a${ch}b"}}\n`;
      assert.throws(
        () => upsertJsonServer(current, ["mcpServers"], "parlor-seat", { url: "http://127.0.0.1:1/mcp" }),
        /invalid_json/
      );
    }),
    { seed: propertySeed(166001), numRuns: PROPERTY_RUNS }
  );
});

test("property: YAML personal-agent config rejects invisible Unicode before merging", () => {
  fc.assert(
    fc.property(invisibleUnicode, (ch) => {
      const current = `extensions:\n  other:\n    x: "a${ch}b"\n`;
      assert.throws(
        () => upsertYamlServer(current, "extensions", "parlor-seat", ["type: streamable_http", "enabled: true"]),
        /invalid_yaml_control/
      );
    }),
    { seed: propertySeed(166002), numRuns: PROPERTY_RUNS }
  );
});

test("property: TOML personal-agent config rejects invisible Unicode before merging", () => {
  fc.assert(
    fc.property(invisibleUnicode, (ch) => {
      const current = `[other]\nx = "a${ch}b"\n`;
      assert.throws(
        () => upsertTomlServer(current, "codex-table", "parlor-seat", ['url = "http://127.0.0.1:1/mcp"']),
        /invalid_toml_control/
      );
    }),
    { seed: propertySeed(166003), numRuns: PROPERTY_RUNS }
  );
});

test("property: gmail action subject and body reject invisible Unicode controls", () => {
  fc.assert(
    fc.property(invisibleUnicode, fc.boolean(), (ch, inSubject) => {
      const params = validGmailParams();
      if (inSubject) params.subject = `safe${ch}subject`;
      else params.body = `safe${ch}body`;
      const result = validateGmailSendParams(params);
      assert.equal(result.ok, false);
      assert.match(result.reason ?? "", /control_chars/);
      assert.equal(validateGmailSendParams({ ...validGmailParams(), subject: "emoji👨‍👩‍👧‍👦", body: "家庭 emoji👨‍👩‍👧‍👦" }).ok, true);
    }),
    { seed: propertySeed(166004), numRuns: PROPERTY_RUNS }
  );
});

test("property: Google credential tokens reject invisible and non-ASCII text", () => {
  fc.assert(
    fc.property(invisibleUnicode, (ch) => {
      assert.equal(usableToken(`abc${ch}def`), false);
      assert.equal(usableToken(`token-${ch}`), false);
      assert.equal(usableToken("normal-ASCII_token.123"), true);
    }),
    { seed: propertySeed(166005), numRuns: PROPERTY_RUNS }
  );
});

test("property: connector excerpts never carry invisible Unicode or rejoinable split tokens", () => {
  fc.assert(
    fc.property(invisibleUnicode, (ch) => {
      const token = "sk-abcdefghijklmnop";
      const splitToken = `${token.slice(0, 5)}${ch}${token.slice(5)}`;
      const out = excerpt(`prefix ${splitToken} suffix`, 500);
      assert.equal(out.includes(ch), false);
      assert.equal(out.includes(token), false);
      assert.equal(hasUnicodeControlText(out), false);
    }),
    { seed: propertySeed(166006), numRuns: PROPERTY_RUNS }
  );
});

test("property: bridge display names are printable bounded text with a nonempty fallback", () => {
  fc.assert(
    fc.property(invisibleUnicode, unicodeText(0, 32), unicodeText(0, 32), (ch, left, right) => {
      const raw = `${left}${ch}${right}`;
      fc.pre(!raw.startsWith("--"));
      const parsed = parseBridgeArgs(["--group", "group-1", "--name", raw], {});
      assert.ok(parsed.name.length > 0);
      assert.ok([...parsed.name].length <= 64);
      assert.equal(hasUnicodeControlText(parsed.name), false);
      assert.equal(parsed.name, parsed.name.trim());
    }),
    { seed: propertySeed(166007), numRuns: PROPERTY_RUNS }
  );
});

test("property: room pins use stream arrival order across independently numbered senders", () => {
  const seq = fc.integer({ min: 1, max: 1_000_000 });
  const first = `0x${"1".repeat(40)}`;
  const second = `0x${"2".repeat(40)}`;
  fc.assert(
    fc.property(seq, seq, (firstSeq, secondSeq) => {
      const reducer = new PointerBeaconReducer();
      assert.equal(reducer.apply({ sender: first, beacon: { kind: "room_pin", message_id: "pin-a", conv_seq: firstSeq } }), "applied");
      assert.equal(reducer.apply({ sender: second, beacon: { kind: "room_pin", message_id: "pin-b", conv_seq: secondSeq } }), "applied");
      assert.equal(reducer.pinnedMessageId(), "pin-b");
    }),
    { seed: propertySeed(166008), numRuns: PROPERTY_RUNS }
  );
});

test("property: a stale same-sender pin replay cannot resurrect a cleared pin", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 1_000_000 }), (seq) => {
      const sender = `0x${"3".repeat(40)}`;
      const reducer = new PointerBeaconReducer();
      const pin = { kind: "room_pin" as const, message_id: "pin-a", conv_seq: seq };
      assert.equal(reducer.apply({ sender, beacon: pin }), "applied");
      assert.equal(reducer.apply({ sender, beacon: { kind: "room_unpin", message_id: "pin-a", conv_seq: seq + 1 } }), "applied");
      assert.equal(reducer.apply({ sender, beacon: pin }), "stale");
      assert.equal(reducer.pinnedMessageId(), null);
    }),
    { seed: propertySeed(166009), numRuns: PROPERTY_RUNS }
  );
});

test("property: pointer sender sequence state is bounded under unique-sender floods", () => {
  const maxTrackedSenders = POINTER_MAX_TRACKED_SENDERS;
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 16 }), (extra) => {
      const reducer = new PointerBeaconReducer();
      const total = maxTrackedSenders + extra;
      const outcomes: string[] = [];
      for (let index = 0; index < total; index += 1) {
        const sender = `0x${index.toString(16).padStart(40, "0").slice(-40)}`;
        outcomes.push(reducer.apply({ sender, beacon: { kind: "reaction", message_id: "flood", glyph: "👍", conv_seq: 1 } }));
      }
      assert.ok(outcomes.filter((outcome) => outcome === "applied").length <= maxTrackedSenders);
      assert.equal(outcomes.slice(maxTrackedSenders).every((outcome) => outcome !== "applied"), true);
      const entries = reducer.snapshot().reactions.length;
      assert.ok(entries <= maxTrackedSenders);
    }),
    { seed: propertySeed(166010), numRuns: 12 }
  );
});

test("property: pointer reaction indexes stay bounded under message floods", () => {
  const maxReactionMessages = POINTER_MAX_REACTION_MESSAGES;
  const maxReactionEntries = POINTER_MAX_REACTION_ENTRIES;
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 8 }), (extra) => {
      const reducer = new PointerBeaconReducer();
      const sender = `0x${"4".repeat(40)}`;
      let seq = 0;
      for (let index = 0; index < maxReactionMessages + extra; index += 1) {
        seq += 1;
        reducer.apply({ sender, beacon: { kind: "reaction", message_id: `m-${index}`, glyph: "👀", conv_seq: seq } });
      }
      const uniqueMessages = new Set(reducer.snapshot().reactions.map((reaction) => reaction.message_id));
      assert.ok(uniqueMessages.size <= maxReactionMessages);

      const second = new PointerBeaconReducer();
      for (let senderIndex = 0; senderIndex < 20; senderIndex += 1) {
        const floodSender = `0x${(0x1000 + senderIndex).toString(16).padStart(40, "0")}`;
        for (let messageIndex = 0; messageIndex < 120; messageIndex += 1) {
          second.apply({
            sender: floodSender,
            beacon: { kind: "reaction", message_id: `bulk-${messageIndex}`, glyph: "❤️", conv_seq: messageIndex + 1 },
          });
        }
      }
      assert.ok(second.snapshot().reactions.length <= maxReactionEntries);
      assert.ok(new Set(second.snapshot().reactions.map((reaction) => reaction.message_id)).size <= maxReactionMessages);
    }),
    { seed: propertySeed(166011), numRuns: 8 }
  );
});

test("property: consumed turns are persisted before completion failure", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 80 }), async (turnIndex) => {
      const state = createLocalLoop({ participants: ["Codex"], selfName: "Codex", turnIndex });
      const saved: number[] = [];
      const sent: string[] = [];
      const next = await onInboundText({
        state,
        text: "@Codex 请处理",
        complete: async () => { throw new Error("engine down"); },
        sendText: async (text) => { sent.push(text); },
        saveState: async (next) => { saved.push(next.turnIndex); },
      });
      assert.equal(next.turnIndex, turnIndex + 1);
      assert.deepEqual(saved, [turnIndex + 1]);
      assert.deepEqual(sent, ["收到，本轮由 Codex 处理。"]);
    }),
    { seed: propertySeed(166012), numRuns: PROPERTY_RUNS }
  );
});

test("property: consumed turns are persisted before outbound send failure", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 80 }), async (turnIndex) => {
      const state = createLocalLoop({ participants: ["Codex"], selfName: "Codex", turnIndex });
      const saved: number[] = [];
      await assert.rejects(onInboundText({
        state,
        text: "@Codex 请处理",
        complete: async () => "done",
        sendText: async () => { throw new Error("send down"); },
        saveState: async (next) => { saved.push(next.turnIndex); },
      }), /send down/);
      assert.deepEqual(saved, [turnIndex + 1]);
    }),
    { seed: propertySeed(166013), numRuns: PROPERTY_RUNS }
  );
});

test("property: MCP connection URLs require a usable loopback TCP port", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(0, 65_536, 70_000, 1, 80, 65_535), async (port) => {
      await withTmp("wave166d-mcp-", async (dir) => {
        const file = path.join(dir, "mcp.json");
        await writeFile(file, JSON.stringify({ url: `http://127.0.0.1:${port}/mcp`, token: "a".repeat(64) }), { mode: 0o600 });
        await chmod(file, 0o600);
        if (port >= 1 && port <= 65_535) {
          const connection = await readMcpConnection(dir, "seat-a");
          assert.equal(connection.url, `http://127.0.0.1:${port}/mcp`);
        } else {
          await assert.rejects(readMcpConnection(dir, "seat-a"), /mcp_connection_unavailable/);
        }
      });
    }),
    { seed: propertySeed(166014), numRuns: 16 }
  );
  for (const paddedPort of ["00080", "080", "000001"]) {
    await withTmp("wave166d-mcp-padded-", async (dir) => {
      const file = path.join(dir, "mcp.json");
      await writeFile(file, JSON.stringify({ url: `http://127.0.0.1:${paddedPort}/mcp`, token: "a".repeat(64) }), { mode: 0o600 });
      await chmod(file, 0o600);
      await assert.rejects(readMcpConnection(dir, "seat-a"), /mcp_connection_unavailable/);
    });
  }
});

test("property: Google Calendar malformed instants fail closed instead of being normalized", async () => {
  const malformed = fc.constantFrom(
    "2026-02-30T00:00:00Z",
    "01/02/2026",
    "Sat Jan 01 2026 00:00:00 GMT+0000",
    "2026-10-06T25:00:00Z"
  );
  await fc.assert(
    fc.asyncProperty(malformed, async (badStart) => {
      await withConnectorCredential(async (credentialPath) => {
        const connector = new GoogleCalendarConnector({
          credentialPath,
          fetchImpl: async () => jsonResponse({ calendars: { primary: { busy: [
            { start: badStart, end: "2026-10-06T10:00:00.000Z" },
          ] } } }),
        });
        await assert.rejects(
          connector.fetch("calendar.free_busy", { date_from: "2026-10-05", date_to: "2026-10-09" }),
          /malformed/
        );
      });
    }),
    { seed: propertySeed(166015), numRuns: 16 }
  );
});

test("property: Google Calendar valid RFC3339 offsets are canonicalized without widening accepted shapes", async () => {
  await withConnectorCredential(async (credentialPath) => {
    const connector = new GoogleCalendarConnector({
      credentialPath,
      fetchImpl: async () => jsonResponse({ calendars: { primary: { busy: [
        { start: "2026-10-06T09:00:00.000+08:00", end: "2026-10-06T10:00:00.000+08:00" },
      ] } } }),
    });
    const payload = await connector.fetch("calendar.free_busy", { date_from: "2026-10-05", date_to: "2026-10-09" }) as { busy: { start: string; end: string }[] };
    assert.deepEqual(payload.busy, [{ start: "2026-10-06T01:00:00.000Z", end: "2026-10-06T02:00:00.000Z" }]);
  });
});

test("property: malformed Gmail body base64 fails closed instead of decoding partially", async () => {
  const malformed = fc.constantFrom("abc$def", "abcde", "abc===", "ab c");
  await fc.assert(
    fc.asyncProperty(malformed, async (badData) => {
      await withConnectorCredential(async (credentialPath) => {
        const connector = new GmailReceiptConnector({
          credentialPath,
          fetchImpl: async (input) => {
            const url = String(input);
            if (url.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-1" }] });
            if (url.includes("/messages/msg-1")) return jsonResponse({
              id: "msg-1",
              internalDate: "1790851200000",
              payload: { headers: [], body: { data: badData }, parts: [] },
            });
            throw new Error(`unexpected url ${url}`);
          },
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "from:12306", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /body encoding is invalid/
        );
      });
    }),
    { seed: propertySeed(166016), numRuns: 16 }
  );
});

test("property: Gmail receipt queries reject invisible Unicode before any network call", async () => {
  await fc.assert(
    fc.asyncProperty(invisibleUnicode, async (ch) => {
      await withConnectorCredential(async (credentialPath) => {
        let networkCalls = 0;
        const connector = new GmailReceiptConnector({
          credentialPath,
          fetchImpl: async () => {
            networkCalls += 1;
            return jsonResponse({ messages: [] });
          },
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: `from:12306${ch}`, date_from: "2026-10-01", date_to: "2026-10-10" }),
          /receipt query/
        );
        assert.equal(networkCalls, 0);
      });
    }),
    { seed: propertySeed(166017), numRuns: PROPERTY_RUNS }
  );
});

test("property: personal-agent probes treat nonzero exits as failed even when stdout is nonempty", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 127 }), async (exitCode) => {
      const deps = defaultDetectDeps();
      const failing = await deps.readVersion(process.execPath, ["-e", `console.log("probe-output");process.exit(${exitCode})`], 1_000);
      assert.equal(failing, null);
      const passing = await deps.readVersion(process.execPath, ["-e", 'console.log("probe-ok")'], 1_000);
      assert.equal(passing, "probe-ok");
    }),
    { seed: propertySeed(166018), numRuns: 8 }
  );
});

test("property: identity cache entries at key or value size boundaries are not retained", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: IDENTITY_CACHE_MAX_KEY_BYTES - 2, max: IDENTITY_CACHE_MAX_KEY_BYTES + 2 }),
      fc.integer({ min: IDENTITY_CACHE_MAX_VALUE_BYTES - 2, max: IDENTITY_CACHE_MAX_VALUE_BYTES + 2 }),
      async (keyLength, valueLength) => {
        const cache = new BoundedIdentityCache();
        const key = "k".repeat(keyLength);
        const value = "v".repeat(valueLength);
        const resolved = await cache.resolve(key, async () => value);
        assert.equal(resolved, value);
        const expectedSize = keyLength <= IDENTITY_CACHE_MAX_KEY_BYTES && valueLength <= IDENTITY_CACHE_MAX_VALUE_BYTES ? 1 : 0;
        assert.equal(cache.size, expectedSize);
      }
    ),
    { seed: propertySeed(166019), numRuns: PROPERTY_RUNS }
  );
});

test("property: identity cache evicts cold entries when total retained bytes overflow", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 12 }), async (extra) => {
      const cache = new BoundedIdentityCache();
      const total = 260 + extra;
      const lookups = new Map<string, number>();
      const lookup = async (key: string) => {
        lookups.set(key, (lookups.get(key) ?? 0) + 1);
        return `v-${key}-${"x".repeat(1000)}`;
      };
      for (let index = 0; index < total; index += 1) {
        const key = `inbox-${index}`;
        assert.equal((await cache.resolve(key, () => lookup(key))).includes(`v-${key}`), true);
      }
      assert.ok(cache.size < total);
      lookups.set("inbox-0", 0);
      assert.equal((await cache.resolve("inbox-0", () => lookup("inbox-0"))).includes("v-inbox-0"), true);
      assert.equal(lookups.get("inbox-0"), 1);
    }),
    { seed: propertySeed(166020), numRuns: 8 }
  );
});

test("property: Gmail receipt attachment ids are bounded printable text before any attachment fetch", async () => {
  const badId = fc.oneof(invisibleUnicode.map((ch) => `att-${ch}`), fc.constant(`a${"x".repeat(512)}`));
  await fc.assert(
    fc.asyncProperty(badId, async (attachmentId) => {
      await withConnectorCredential(async (credentialPath) => {
        let attachmentCalls = 0;
        const connector = new GmailReceiptConnector({
          credentialPath,
          fetchImpl: async (input) => {
            const url = String(input);
            if (url.includes("/attachments/")) {
              attachmentCalls += 1;
              return jsonResponse({ data: "YQ", size: 1 });
            }
            if (url.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-1" }] });
            if (url.includes("/messages/msg-1")) return jsonResponse({
              id: "msg-1",
              internalDate: "1790851200000",
              payload: { headers: [], body: {}, parts: [{ filename: "receipt.pdf", body: { attachmentId, size: 1 } }] },
            });
            throw new Error(`unexpected url ${url}`);
          },
        });
        await assert.rejects(
          connector.fetch("email.receipt", { query: "from:12306", date_from: "2026-10-01", date_to: "2026-10-10" }),
          /attachment id is malformed/
        );
        assert.equal(attachmentCalls, 0);
      });
    }),
    { seed: propertySeed(166021), numRuns: PROPERTY_RUNS }
  );
});
