import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { chmod, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { paramsShapeOk } from "../canonical.ts";
import { upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { removeTomlServer, upsertTomlServer } from "../configWrite/tomlConfig.ts";
import { upsertYamlServer } from "../configWrite/yamlConfig.ts";
import { validateActionParams } from "../connectors/actionSchemas.ts";
import { GmailSendConnector } from "../connectors/gmailSend.ts";
import { excerpt } from "../connectors/redact.ts";
import { fetchHubSeatPeers } from "../groupPlan.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(152);
const UNICODE_CONTROL_RE = /[\p{Cc}\p{Cs}]/u;
const BAD_UNICODE_CONTROLS = ["\u0085", "\u009B", "\uD800"] as const;
const PEER_ADDRESS = `0x${"2".repeat(40)}`;

const GMAIL_PARAMS = {
  to: ["owner@example.com"],
  subject: "receipt",
  body: "hello",
};

async function writeGoogleCredential(dir: string, value: unknown): Promise<string> {
  const file = path.join(dir, "google-credential.json");
  await writeFile(file, JSON.stringify(value));
  await chmod(file, 0o600);
  return file;
}

test("wave152d property: JSON/YAML/TOML 配置拒绝 Unicode 控制字符与孤立代理", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...BAD_UNICODE_CONTROLS), unicodeText(0, 10), (control, noise) => {
      assert.throws(
        () => upsertJsonServer(`// ${noise}${control}\n{"mcpServers":{}}\n`, ["mcpServers"], "parlor-a", {}),
        /invalid_json/,
      );
      assert.throws(
        () => upsertYamlServer(`extensions:\n  # ${noise}${control}\n`, "extensions", "parlor-a", ["type: x"]),
        /invalid_yaml_control/,
      );
      assert.throws(
        () => upsertTomlServer(`# ${noise}${control}\n`, "codex-table", "parlor-a", ['url = "http://127.0.0.1:1/mcp"']),
        /invalid_toml_control/,
      );
    }),
    { seed: SEED + 1, numRuns: PROPERTY_RUNS },
  );

  assert.doesNotThrow(() => upsertJsonServer("// 普通 Unicode 注释 😀\n{\"mcpServers\":{}}\n", ["mcpServers"], "parlor-a", {}));
  assert.doesNotThrow(() => upsertYamlServer("extensions:\n  # 普通 Unicode 注释 😀\n", "extensions", "parlor-a", ["type: x"]));
  assert.doesNotThrow(() => upsertTomlServer("# 普通 Unicode 注释 😀\n", "codex-table", "parlor-a", ['url = "http://127.0.0.1:1/mcp"']));
});

test("wave152d property: gmail.send schema 拒绝 Unicode 控制字符但保留正文真实空白", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...BAD_UNICODE_CONTROLS), unicodeText(1, 12), (control, text) => {
      const badSubject = validateActionParams("gmail.send", { ...GMAIL_PARAMS, subject: `${text}${control}` });
      assert.equal(badSubject.ok, false);
      if (!badSubject.ok) assert.equal(badSubject.reason, "subject_control_chars");

      const badBody = validateActionParams("gmail.send", { ...GMAIL_PARAMS, body: `${text}${control}` });
      assert.equal(badBody.ok, false);
      if (!badBody.ok) assert.equal(badBody.reason, "body_control_chars");
    }),
    { seed: SEED + 2, numRuns: PROPERTY_RUNS },
  );

  assert.deepEqual(validateActionParams("gmail.send", {
    ...GMAIL_PARAMS,
    subject: "Unicode subject 😀",
    body: "line one\nline two\tindented\r\nUnicode 😀",
  }), { ok: true });
});

test("wave152d property: connector excerpts neutralize controls before redaction and never split surrogate pairs", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...BAD_UNICODE_CONTROLS), unicodeText(0, 12), (control, noise) => {
      const output = excerpt(`prefix ${noise} 1381234${control}1234 suffix`, 500);
      assert.equal(UNICODE_CONTROL_RE.test(output), false);
      assert.equal(output.includes("1381234"), false, `phone digits separated by a control escaped redaction: ${JSON.stringify(output)}`);
    }),
    { seed: SEED + 3, numRuns: PROPERTY_RUNS },
  );

  const cut = excerpt("😀".repeat(20), 4);
  assert.equal(UNICODE_CONTROL_RE.test(cut), false);
  assert.ok(cut.length <= 4);
});

test("wave152d property: gmail.send never puts malformed credential or refreshed tokens into Authorization", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("bad\naccess-token", "bad\u0085access-token", "\uD800bad-access-token"), async (badToken) => {
      await withTmp("mapr-wave152d-gmail-token-", async (dir) => {
        const credentialPath = await writeGoogleCredential(dir, { access_token: badToken });
        let networkCalls = 0;
        const connector = new GmailSendConnector({
          credentialPath,
          fetchImpl: (async () => {
            networkCalls += 1;
            return Response.json({ id: "should-not-send" });
          }) as typeof fetch,
        });
        const receipt = await connector.execute("gmail.send", GMAIL_PARAMS, { request_id: "r" });
        assert.deepEqual(receipt, { status: "failed", summary: "auth_required" });
        assert.equal(networkCalls, 0);
      });
    }),
    { seed: SEED + 4, numRuns: 12 },
  );

  await withTmp("mapr-wave152d-gmail-refresh-", async (dir) => {
    const credentialPath = await writeGoogleCredential(dir, {
      refresh_token: "refresh-token",
      client_id: "client-id",
      client_secret: "client-secret",
    });
    let sendCalls = 0;
    const connector = new GmailSendConnector({
      credentialPath,
      fetchImpl: (async (input) => {
        if (String(input) === "https://oauth2.googleapis.com/token") {
          return Response.json({ access_token: "bad\nrefreshed-token" });
        }
        sendCalls += 1;
        return Response.json({ id: "should-not-send" });
      }) as typeof fetch,
    });
    const receipt = await connector.execute("gmail.send", GMAIL_PARAMS, { request_id: "r" });
    assert.deepEqual(receipt, { status: "failed", summary: "auth_required" });
    assert.equal(sendCalls, 0);
  });
});

test("wave152d property: paramsShapeOk rejects non-object roots before recursion", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(null, true, false, 0, 1, "", "x", [], [1], undefined),
      (value) => {
        assert.equal(paramsShapeOk(value), false);
      },
    ),
    { seed: SEED + 5, numRuns: 10 },
  );
  assert.equal(paramsShapeOk({ nested: { list: [1, true, "x"] } }), true);
});

test("wave152d property: bounded JSONL rejects non-object records and repairs primitive lines out of the log", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(null, true, 1, "x", []), async (value) => {
      await withTmp("mapr-wave152d-jsonl-value-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        await assert.rejects(appendJsonLineBounded(file, value), /invalid_bounded_jsonl_value/);
        assert.equal(existsSync(file), false);
      });
    }),
    { seed: SEED + 6, numRuns: 10 },
  );

  await withTmp("mapr-wave152d-jsonl-repair-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    await writeFile(file, 'null\n{"event":"valid"}\n');
    await appendJsonLineBounded(file, { event: "after" }, { maxLines: 20, maxBytes: 4096 });
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.deepEqual(lines, ['{"event":"valid"}', '{"event":"after"}']);
  });
});

test("wave152d property: TOML removal validates the same bare server names it interpolates", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("bad.name", "bad table", 'bad"name'),
      fc.constantFrom("codex-table" as const, "zeroclaw-array" as const),
      (badName, style) => {
        assert.throws(() => removeTomlServer("", style, badName), /invalid_server_name/);
        assert.throws(() => upsertTomlServer("", style, badName, []), /invalid_server_name/);
      },
    ),
    { seed: SEED + 8, numRuns: 6 },
  );
});

test("wave152d property: malformed seat-peer entries invalidate the whole hub roster response", async () => {
  const validPeer = { xmtp_address: PEER_ADDRESS, agent_display_name: "Peer" };
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        null,
        42,
        { xmtp_address: 42, agent_display_name: "Peer" },
        { xmtp_address: PEER_ADDRESS, agent_display_name: null },
      ),
      async (malformed) => {
        const peers = await fetchHubSeatPeers({
          hubBaseUrl: "http://hub.test",
          hubRoomId: "room-1",
          hubToken: "token",
          fetchImpl: (async () => Response.json([validPeer, malformed])) as typeof fetch,
        });
        assert.equal(peers, null);
      },
    ),
    { seed: SEED + 7, numRuns: 8 },
  );

  const valid = await fetchHubSeatPeers({
    hubBaseUrl: "http://hub.test",
    hubRoomId: "room-1",
    hubToken: "token",
    fetchImpl: (async () => Response.json([validPeer])) as typeof fetch,
  });
  assert.deepEqual(valid, [validPeer]);
});
