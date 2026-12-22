import assert from "node:assert/strict";
import { Buffer } from "node:buffer";
import { randomUUID } from "node:crypto";
import { chmod, mkdir, readFile, rename, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { readAccountCredentials, readCredentialFileNoFollow } from "../accounts.ts";
import { parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { memberAccess } from "../capabilities.ts";
import { atomicEditTextFile } from "../configWrite/atomic.ts";
import { approveConsent, type ConsentActionDeps } from "../consentActions.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { Connector } from "../connectors/types.ts";
import { runCli } from "../engines/cliEngines.ts";
import { MAX_REPLY_BYTES, type ReplyEngine } from "../engines/types.ts";
import { engineConfigFromEnv, engineToComplete } from "../engines/index.ts";
import { sanitizeDiscoveredText } from "../helper/knownAgents.ts";
import { hashPayload } from "../grant.ts";
import { MCP_CONNECTION_FILE, startLocalMcp } from "../mcp.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const edgeControl = fc.constantFrom("\x00", "\t", "\n", "\r", "\v", "\f", "\u001b", "\u200b", "\u202e");
const trimmableControl = fc.constantFrom("\t", "\n", "\r", "\v", "\f");
const invalidUtf8Bytes = fc.constantFrom(
  [0xff],
  [0x80],
  [0xc0, 0xaf],
  [0xe0, 0x80, 0x80],
  [0xf4, 0x90, 0x80, 0x80],
);

function cliEngineEnv(extra: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  return {
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: "/usr/bin/claude",
    MEMBER_AGENT_SANDBOX_DIR: "/var/lib/mapr/sandbox",
    ...extra,
  };
}

function jsonBytesWithInvalidUtf8(prefix: string, suffix: string, bytes: readonly number[]): Buffer {
  return Buffer.concat([Buffer.from(prefix, "utf8"), Buffer.from(bytes), Buffer.from(suffix, "utf8")]);
}

async function writePrivateBytes(file: string, bytes: Buffer | string): Promise<void> {
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, bytes);
  await chmod(file, 0o600);
}

const WALLET_KEY = `0x${"1".repeat(64)}`;
const DB_KEY = `0x${"2".repeat(64)}`;

type BridgeDeps = NonNullable<Parameters<typeof runBridge>[2]>;

function quietIO(): Parameters<typeof runBridge>[1] {
  return { stdout: () => {}, stderr: () => {} };
}

function failingAgentDeps(fetchImpl: typeof fetch): BridgeDeps {
  return {
    fetchImpl,
    createAgent: async () => { throw new Error("agent_probe_stop"); },
  };
}

function activeSeatFetch(roomGroupId: unknown = "group-1"): typeof fetch {
  let roomRead = false;
  return async (input) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith("/agent-seats/s1/token")) return Response.json({ agent_token: "seat-token" });
    if (url.pathname.endsWith("/agent-seats/s1")) {
      return Response.json({ seat_id: "s1", group_status: "added", paused_at: null });
    }
    if (url.pathname.endsWith("/rooms/r1")) {
      assert.equal(roomRead, false, "invalid group must stop polling");
      roomRead = true;
      return Response.json({ room: { xmtp_group_id: roomGroupId } });
    }
    return Response.json({}, { status: 418 });
  };
}

async function writeIdentity(dir: string): Promise<void> {
  await writePrivateBytes(path.join(dir, "identity.json"), JSON.stringify({
    walletKey: WALLET_KEY,
    dbEncryptionKey: DB_KEY,
  }));
}

async function writeSeat(dir: string, overrides: Record<string, unknown> = {}): Promise<void> {
  await writePrivateBytes(path.join(dir, "seat.json"), JSON.stringify({
    hub_origin: "https://hub.example",
    room_id: "r1",
    seat_id: "s1",
    agent_user_id: "agent-1",
    agent_token: "seat-token",
    xmtp_address: "0x19e7e376e7c213b7e7e7e46cc70a5dd086daff2a",
    ...overrides,
  }));
}

function registrationFetch(groupId: unknown): typeof fetch {
  return async (input, init) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith("/invites/nonce")) {
      const body = JSON.parse(String(init?.body));
      const nonce = "nonce-1";
      const message = [
        "MAPR-XP1",
        `action: ${body.action}`,
        `resource: ${body.resource}`,
        `address: ${body.address}`,
        `nonce: ${nonce}`,
        "expires_at: 2099-01-01T00:00:00Z",
      ].join("\n");
      return Response.json({ nonce, message });
    }
    if (url.pathname.endsWith("/invite-token/agent-register")) {
      return Response.json({
        status: "approved",
        seat_id: "s1",
        room_id: "r1",
        agent_user_id: "agent-1",
        agent_token: "seat-token",
        xmtp_group_id: groupId,
      });
    }
    if (url.pathname.endsWith("/agent-seats/s1/token")) return Response.json({ agent_token: "seat-token" });
    if (url.pathname.endsWith("/agent-seats/s1")) {
      return Response.json({ seat_id: "s1", group_status: "added", paused_at: null });
    }
    if (url.pathname.endsWith("/rooms/r1")) return Response.json({ room: { xmtp_group_id: "group-1" } });
    return Response.json({}, { status: 418 });
  };
}

test("property: engine environment values reject edge control text before trimming", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("MEMBER_AGENT_BIN", "MEMBER_AGENT_SANDBOX_DIR", "MEMBER_AGENT_MODEL"),
      edgeControl,
      fc.boolean(),
      (name, control, atStart) => {
        const base = name === "MEMBER_AGENT_MODEL" ? "model-x" : "/safe/value";
        const value = atStart ? `${control}${base}` : `${base}${control}`;
        assert.throws(() => engineConfigFromEnv(cliEngineEnv({ [name]: value })), new RegExp(`invalid ${name}`));
      },
    ),
    { seed: propertySeed(170001), numRuns: PROPERTY_RUNS },
  );
  assert.doesNotThrow(() => engineConfigFromEnv(cliEngineEnv({ MEMBER_AGENT_MODEL: " model-x " })));
});

test("property: engine timeout rejects control text hidden by trimming", () => {
  fc.assert(
    fc.property(trimmableControl, fc.boolean(), (control, atStart) => {
      const value = atStart ? `${control}1000` : `1000${control}`;
      assert.throws(
        () => engineConfigFromEnv(cliEngineEnv({ MEMBER_AGENT_TIMEOUT_MS: value })),
        /invalid MEMBER_AGENT_TIMEOUT_MS/,
      );
    }),
    { seed: propertySeed(170002), numRuns: PROPERTY_RUNS },
  );
});

test("property: engine kind rejects control text hidden by trimming", () => {
  fc.assert(
    fc.property(trimmableControl, fc.boolean(), (control, atStart) => {
      const value = atStart ? `${control}claude-code` : `claude-code${control}`;
      assert.throws(
        () => engineConfigFromEnv(cliEngineEnv({ MEMBER_AGENT_KIND: value })),
        /invalid MEMBER_AGENT_KIND/,
      );
    }),
    { seed: propertySeed(170003), numRuns: PROPERTY_RUNS },
  );
});

test("property: raw credential files reject invalid UTF-8 before trust", async () => {
  await fc.assert(
    fc.asyncProperty(invalidUtf8Bytes, async (bytes) => {
      await withTmp("wave170d-credential-utf8-", async (dir) => {
        const file = path.join(dir, "google.json");
        const body = jsonBytesWithInvalidUtf8('{"access_token":"valid-token","note":"', '"}', bytes);
        await writePrivateBytes(file, body);
        await assert.rejects(readCredentialFileNoFollow(file), /cred_invalid_utf8/);
      });
    }),
    { seed: propertySeed(170004), numRuns: 12 },
  );
});

test("property: account credential parsing rejects invalid UTF-8 even outside the token", async () => {
  await fc.assert(
    fc.asyncProperty(invalidUtf8Bytes, async (bytes) => {
      await withTmp("wave170d-account-utf8-", async (dir) => {
        const file = path.join(dir, "gmail.json");
        const body = jsonBytesWithInvalidUtf8('{"access_token":"valid-token","note":"', '"}', bytes);
        await writePrivateBytes(file, body);
        await assert.rejects(readAccountCredentials(dir, "gmail.json"), /cred_invalid_utf8/);
      });
    }),
    { seed: propertySeed(170005), numRuns: 12 },
  );
});

test("property: config edits reject a file replacement during the edit", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer(), async (marker) => {
      await withTmp("wave170d-config-replaced-", async (dir) => {
        const file = path.join(dir, "settings.json");
        const replacement = path.join(dir, "replacement.json");
        const newer = JSON.stringify({ marker });
        await writePrivateBytes(file, JSON.stringify({ previous: true }));
        await writePrivateBytes(replacement, newer);
        await assert.rejects(atomicEditTextFile(file, async () => {
          await rename(replacement, file);
          return { action: "write", text: JSON.stringify({ stale: true }) };
        }), /config_changed/);
        assert.equal(await readFile(file, "utf8"), newer);
        await assert.rejects(stat(file + ".mapr-backup.1"), { code: "ENOENT" });
      });
    }),
    { seed: propertySeed(170006), numRuns: 12 },
  );
});

test("property: MCP HTTP JSON rejects invalid UTF-8 instead of replacement characters", async () => {
  await withTmp("wave170d-mcp-http-utf8-", async (dir) => {
    const service = await startLocalMcp({
      ...memberAccess("mcp,send"),
      stateDir: dir,
      connected: () => true,
      room: async () => null,
      send: async () => {},
      audit: () => {},
    });
    try {
      const connection = JSON.parse(await readFile(path.join(dir, MCP_CONNECTION_FILE), "utf8"));
      await fc.assert(
        fc.asyncProperty(invalidUtf8Bytes, async (bytes) => {
          const body = Buffer.concat([
            Buffer.from('{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"parlor_reply","arguments":{"roomId":"room","text":"', "utf8"),
            Buffer.from(bytes),
            Buffer.from(`","approval":"${randomUUID()}"}}}`, "utf8"),
          ]);
          const response = await fetch(connection.url, {
            method: "POST",
            headers: { Authorization: `Bearer ${connection.token}`, "content-type": "application/json" },
            body,
          });
          await response.arrayBuffer();
          assert.equal(response.status, 400);
        }),
        { seed: propertySeed(170007), numRuns: 10 },
      );
    } finally {
      await service.stop();
    }
  });
});

test("property: bridge identity state rejects invalid UTF-8 in ignored fields", async () => {
  await fc.assert(
    fc.asyncProperty(invalidUtf8Bytes, async (bytes) => {
      await withTmp("wave170d-bridge-state-utf8-", async (dir) => {
        const prefix = `{"walletKey":"${WALLET_KEY}","dbEncryptionKey":"${DB_KEY}","note":"`;
        await writePrivateBytes(path.join(dir, "identity.json"), jsonBytesWithInvalidUtf8(prefix, '"}', bytes));
        const args = parseBridgeArgs(["--state-dir", dir, "--group", "group-1", "--poll-ms", "5"], {});
        await assert.rejects(
          runBridge(args, quietIO(), failingAgentDeps(activeSeatFetch())),
          /无法读取本机桥接状态/,
        );
      });
    }),
    { seed: propertySeed(170008), numRuns: 10 },
  );
});

test("property: saved bridge seat fields reject malformed wire shapes", async () => {
  const malformed = fc.constantFrom(
    { seat_id: "bad seat" },
    { seat_id: "s1\u200b" },
    { room_id: "bad room" },
    { room_id: `r${"1".repeat(128)}` },
    { agent_token: "bad token" },
    { agent_token: "token\u200b" },
    { agent_token: `t${"1".repeat(2048)}` },
    { agent_user_id: 42 },
    { agent_user_id: "bad user" },
  );
  await fc.assert(
    fc.asyncProperty(malformed, async (patch) => {
      await withTmp("wave170d-bridge-seat-shape-", async (dir) => {
        await writeIdentity(dir);
        await writeSeat(dir, patch);
        const args = parseBridgeArgs(["--state-dir", dir, "--poll-ms", "5"], {});
        await assert.rejects(
          runBridge(args, quietIO(), failingAgentDeps(activeSeatFetch())),
          /已保存席位凭证不完整/,
        );
      });
    }),
    { seed: propertySeed(170009), numRuns: 12 },
  );
});

test("property: bridge CLI group ids require the canonical XMTP grammar", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("bad group", "bad#group", "bad%group", "-bad", `g${"1".repeat(128)}`),
      (groupId) => {
        assert.throws(() => parseBridgeArgs(["--group", groupId], {}), /群 ID 格式无效/);
      },
    ),
    { seed: propertySeed(170010), numRuns: PROPERTY_RUNS },
  );
  assert.equal(parseBridgeArgs(["--group", "group-1"], {}).group, "group-1");
});

test("property: registration rejects malformed Hub group ids before persisting a seat", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("bad group", "bad#group", "group\u200b", `g${"1".repeat(128)}`, 42),
      async (groupId) => {
        await withTmp("wave170d-bridge-registration-group-", async (dir) => {
          const args = parseBridgeArgs([
            "--state-dir", dir,
            "--invite", "invite-token",
            "--hub", "https://hub.example",
            "--poll-ms", "5",
          ], {});
          await assert.rejects(
            runBridge(args, quietIO(), failingAgentDeps(registrationFetch(groupId))),
            /加密群 ID 无效/,
          );
          await assert.rejects(stat(path.join(dir, "seat.json")), { code: "ENOENT" });
        });
      },
    ),
    { seed: propertySeed(170011), numRuns: 10 },
  );
});

test("property: polled Hub room group ids are validated before XMTP use", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("bad group", "bad#group", "group\u200b", `g${"1".repeat(128)}`, 42),
      async (groupId) => {
        await withTmp("wave170d-bridge-polled-group-", async (dir) => {
          await writeIdentity(dir);
          await writeSeat(dir);
          const args = parseBridgeArgs(["--state-dir", dir, "--poll-ms", "5"], {});
          await assert.rejects(
            runBridge(args, quietIO(), failingAgentDeps(activeSeatFetch(groupId))),
            /加密群 ID 无效/,
          );
        });
      },
    ),
    { seed: propertySeed(170012), numRuns: 10 },
  );
});

test("property: consent expiry is rechecked after the serialized approval claim", async () => {
  const ownerKey = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
  const owner = "0x90f8bf6a479f320ead074411a4b0e7944ea8c9c1";
  const requester = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
  const createdMs = Date.parse("2026-11-19T12:00:00Z");
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 10 * 60_000 }), async (expiryOverrunMs) => {
      await withTmp("wave170d-consent-expiry-race-", async (dir) => {
        const params = { to: ["boss@example.com"], subject: "周五汇报", body: "bounded body" };
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const expiresMs = createdMs + 10 * 60_000;
        await queue.add({
          request_id: "req-expiry-race",
          requester,
          conversation_id: "conv-1",
          scope: "gmail.send",
          purpose: "send one bounded message",
          constraints: { date_from: "", date_to: "" },
          created_at: new Date(createdMs).toISOString(),
          kind: "action",
          params,
          params_hash: hashPayload(params),
          expires_at: new Date(expiresMs).toISOString(),
        });
        const executions: string[] = [];
        const connector: Connector = {
          id: "fake-gmail",
          scopes: ["gmail.send"],
          fetch: async () => ({}),
          execute: async () => {
            executions.push("executed");
            return { status: "executed", external_id: "g-1", summary: "sent" };
          },
        };
        let nowCalls = 0;
        const deps: ConsentActionDeps = {
          selfAddress: owner,
          privateKey: ownerKey,
          queue,
          connectors: [connector],
          send: async () => {},
          appendLedger: async () => {},
          now: () => {
            nowCalls += 1;
            return new Date(nowCalls <= 2 ? createdMs : expiresMs + expiryOverrunMs);
          },
        };
        const result = await approveConsent("req-expiry-race", deps);
        assert.deepEqual(result, { ok: false, reason: "expired" });
        assert.deepEqual(executions, []);
        assert.equal(queue.get("req-expiry-race")?.status, "expired");
      });
    }),
    { seed: propertySeed(170013), numRuns: 12 },
  );
});

test("property: bridge rejects hidden controls before interpreting arguments", () => {
  fc.assert(fc.property(edgeControl, (control) => {
    assert.throws(() => parseBridgeArgs(["--state-dir", `private${control}path`], {}),
      /参数包含无效字符/);
  }), { seed: propertySeed(170014), numRuns: PROPERTY_RUNS });
});

test("property: CLI child environment rejects control names and values before spawn", async () => {
  await fc.assert(fc.asyncProperty(edgeControl, fc.boolean(), async (control, inName) => {
    await assert.rejects(runCli({
      argv: [process.execPath, "-e", ""],
      cwd: process.cwd(),
      env: inName ? { [`SECRET${control}`]: "value" } : { SECRET: `value${control}` },
      stdin: "",
      signal: new AbortController().signal,
      maxOutputBytes: MAX_REPLY_BYTES,
    }), { message: "invalid_cli_environment" });
  }), { seed: propertySeed(170015), numRuns: 12 });
});

test("property: CLI argv rejects control data before spawn", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("\x00", "\x1b", "\u200b", "\u202e"), async (control) => {
    await assert.rejects(runCli({
      argv: [process.execPath, "-e", "", `private${control}value`],
      cwd: process.cwd(),
      env: {},
      stdin: "",
      signal: new AbortController().signal,
      maxOutputBytes: MAX_REPLY_BYTES,
    }), { message: "invalid_cli_argument" });
  }), { seed: propertySeed(170016), numRuns: 12 });
});

test("property: CLI output caps both raw bytes and decoded UTF-8 bytes", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 32 }), async (extra) => {
    const result = await runCli({
      argv: [process.execPath, "-e", "process.stdout.write(Buffer.alloc(Number(process.argv[1]), 255))", String(MAX_REPLY_BYTES + extra)],
      cwd: process.cwd(),
      env: {},
      stdin: "",
      signal: AbortSignal.timeout(5000),
      maxOutputBytes: MAX_REPLY_BYTES + extra,
    });
    assert.ok(Buffer.byteLength(result.stdout) <= MAX_REPLY_BYTES);
    assert.equal(result.truncated, true);
  }), { seed: propertySeed(170017), numRuns: 8 });
});

test("property: CLI spawn failures omit executable paths", async () => {
  await fc.assert(fc.asyncProperty(fc.integer(), async (marker) => {
    await withTmp("wave170d-spawn-failure-", async (dir) => {
      await assert.rejects(runCli({
        argv: [path.join(dir, `private-key-${marker}`)],
        cwd: dir,
        env: {},
        stdin: "",
        signal: new AbortController().signal,
        maxOutputBytes: MAX_REPLY_BYTES,
      }), (error: unknown) => {
        assert.ok(error instanceof Error);
        assert.doesNotMatch(error.message, /private-key/);
        return true;
      });
    });
  }), { seed: propertySeed(170018), numRuns: 8 });
});

test("property: decorated personal-agent output never exposes absolute credential paths", () => {
  fc.assert(fc.property(fc.integer(), fc.constantFrom("\x1b[31m", "\x1b[1;32m", "\x1b[0m"), (id, sgr) => {
    assert.equal(sanitizeDiscoveredText(`agent 1.0 ${sgr}/home/user/credentials-${id}`), undefined);
    assert.equal(sanitizeDiscoveredText(`${sgr}agent 1.0\x1b[0m`), "agent 1.0");
  }), { seed: propertySeed(170019), numRuns: PROPERTY_RUNS });
});

test("property: direct engine wrappers reject out-of-range timeout values", () => {
  const engine: ReplyEngine = { kind: "webhook", reply: async () => "" };
  fc.assert(fc.property(fc.oneof(fc.integer({ min: 900_001 }), fc.integer({ max: 0 })), (timeoutMs) => {
    assert.throws(() => engineToComplete(engine, timeoutMs), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  }), { seed: propertySeed(170020), numRuns: PROPERTY_RUNS });
});

test("property: data consent expiring during fetch cannot disclose connector data", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 60000 }), async (overrunMs) => {
    await withTmp("wave170d-consent-fetch-", async (dir) => {
      const startedAt = Date.parse("2026-11-19T12:00:00Z");
      const expiresAt = startedAt + 60_000;
      let now = startedAt;
      const queue = new ConsentQueue(path.join(dir, "consents.json"));
      await queue.add({
        request_id: "data-expiry",
        requester: "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
        conversation_id: "conv-1",
        scope: "calendar.free_busy",
        purpose: "availability",
        constraints: { date_from: "", date_to: "" },
        created_at: new Date(startedAt).toISOString(),
        expires_at: new Date(expiresAt).toISOString(),
      });
      const sent: string[] = [];
      const result = await approveConsent("data-expiry", {
        selfAddress: "0x90f8bf6a479f320ead074411a4b0e7944ea8c9c1",
        privateKey: "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
        queue,
        connectors: [{
          id: "fake-calendar",
          scopes: ["calendar.free_busy"],
          fetch: async () => {
            now = expiresAt + overrunMs;
            return { sensitive: "connector data" };
          },
        }],
        send: async (_, text) => { sent.push(text); },
        appendLedger: async () => {},
        now: () => new Date(now),
      });
      assert.deepEqual(result, { ok: false, reason: "expired" });
      assert.equal(queue.get("data-expiry")?.status, "expired");
      assert.equal(sent.some((message) => message.includes("connector data")), false);
    });
  }), { seed: propertySeed(170021), numRuns: 8 });
});
