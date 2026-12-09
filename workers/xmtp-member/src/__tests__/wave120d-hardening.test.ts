import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { chmod, mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import * as botBridge from "../bot-bridge.ts";
import { appendDiagnosticEvent } from "../diagnostics.ts";
import { runCli } from "../engines/cliEngines.ts";
import { engineConfigFromEnv } from "../engines/index.ts";
import { createSeatStore, SEAT_PORT_BASE } from "../helper/seats.ts";
import type { SeatRecord } from "../helper/types.ts";
import { createHelperRuntime } from "../helper/up.ts";
import { RoomInbox } from "../roomInbox.ts";
import { hexText, propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

const EMPTY_DETECT = {
  platform: process.platform,
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
};

function seatRecord(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "wave120d-room",
    agentUsername: "agent-x",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: ["0x" + "b".repeat(40)],
    agentToken: "agent-token-wave120d",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-12-09T00:00:00.000Z",
  };
}

async function writePairedConfig(rootDir: string, extraWhitespace = 0, rawPatch?: (text: string) => string): Promise<void> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const cfg = {
    hubOrigin: "https://hub.example",
    helperId: "helper-1",
    helperToken: "mhp_wave120d.secret",
    deviceName: "dev-box",
    ownerUserId: "u-1",
    ownerDisplayName: "Alice",
    manualAgents: [],
  };
  let text = JSON.stringify(cfg, null, 2);
  if (rawPatch) text = rawPatch(text);
  if (extraWhitespace > 0) text += " ".repeat(extraWhitespace);
  const file = path.join(rootDir, "helper.json");
  await writeFile(file, text, { mode: 0o600 });
  await chmod(file, 0o600);
}

test("wave120d: nested error causes, multiline stderr and URL query secrets stay out of diagnostics", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(12), hexText(12), hexText(12), async (bearer, querySecret, dbSecret) => {
      await withTmp("mapr-wave120d-diagnostics-", async (dir) => {
        const file = path.join(dir, "diagnostics.jsonl");
        const wallet = `0x${dbSecret.repeat(6).slice(0, 64)}`;
        const stderr = [
          `first line Bearer ${bearer}`,
          `second line https://hooks.example/callback?auth_token=${querySecret}&code=oauth-${querySecret}&key=AIza${querySecret}`,
          `third line XMTP_DB_ENCRYPTION_KEY=${wallet}`,
        ].join("\n");
        const inner = new Error(`inner stderr\n${stderr}`, {
          cause: { dbEncryptionKey: wallet, note: `token=${querySecret}` },
        });
        const outer = new Error(`outer cli stderr\n${stderr}`, { cause: inner });
        await appendDiagnosticEvent(file, {
          source: "cli-engine",
          event: "cli_exited",
          occurredAt: "2026-12-09T00:00:00.000Z",
          outputTail: stderr,
          detail: { error: outer },
        }, { HOME: dir });
        const text = await readFile(file, "utf8");
        for (const secret of [bearer, querySecret, wallet, `AIza${querySecret}`]) {
          assert.equal(text.includes(secret), false, `secret leaked to diagnostics: ${text}`);
        }
        const parsed = JSON.parse(text.trim());
        const serialized = JSON.stringify(parsed.detail.error);
        assert.match(serialized, /outer cli stderr/);
        assert.match(serialized, /inner stderr/);
        assert.match(serialized, /redacted-query/);
        assert.match(serialized, /\[redacted\]/);
      });
    }),
    { seed: propertySeed(12001), numRuns: 4 }
  );
});

test("wave120d: bridge exec receives a minimal explicit environment, never hub or XMTP secrets", () => {
  fc.assert(
    fc.property(hexText(16), hexText(16), (walletSecret, apiSecret) => {
      const bridgeApi = botBridge as unknown as {
        bridgeExecEnv?: (parent: NodeJS.ProcessEnv, wakeKeyEnv?: string) => NodeJS.ProcessEnv;
      };
      assert.equal(typeof bridgeApi.bridgeExecEnv, "function");
      const env = bridgeApi.bridgeExecEnv!({
        PATH: "/fixed-bin",
        HOME: "/home/fixed",
        XMTP_WALLET_KEY: `0x${walletSecret.repeat(4)}`,
        XMTP_DB_ENCRYPTION_KEY: `0x${walletSecret.repeat(4)}`,
        HUB_TOKEN: `hub-${walletSecret}`,
        MAPR_AGENT_TOKEN: `agent-${walletSecret}`,
        OPENAI_API_KEY: `sk-${apiSecret}`,
        BRIDGE_CUSTOM: "not-requested",
        WAKE_SECRET: `wake-${walletSecret}`,
        MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "OPENAI_API_KEY,XMTP_WALLET_KEY,WAKE_SECRET",
      }, "WAKE_SECRET");
      assert.equal(env.PATH, "/fixed-bin");
      assert.equal(env.HOME, "/home/fixed");
      assert.equal(env.OPENAI_API_KEY, `sk-${apiSecret}`);
      for (const key of ["XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY", "HUB_TOKEN", "MAPR_AGENT_TOKEN", "BRIDGE_CUSTOM", "WAKE_SECRET", "MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH"]) {
        assert.equal(env[key], undefined, `${key} crossed into bridge exec`);
      }
    }),
    { seed: propertySeed(12002), numRuns: 6 }
  );
});

test("wave120d: normal CLI exit closes the process group even when a grandchild inherited the output pipes", async () => {
  if (process.platform === "win32") return;
  await withTmp("mapr-wave120d-runcli-pipe-", async (dir) => {
    const marker = path.join(dir, "grandchild-survived");
    const childCode = `
      const { spawn } = require("node:child_process");
      spawn(process.execPath, ["-e", "setTimeout(()=>require('fs').writeFileSync(process.env.MARKER,'alive'),250)"], { stdio: "inherit" }).unref();
    `;
    const result = await runCli({
      argv: [process.execPath, "-e", childCode],
      stdin: "",
      cwd: dir,
      signal: AbortSignal.timeout(2_000),
      env: { PATH: process.env.PATH, MARKER: marker },
      maxOutputBytes: 1024,
    });
    assert.equal(result.code, 0);
    await new Promise((resolve) => setTimeout(resolve, 400));
    assert.equal(existsSync(marker), false, "background grandchild survived normal CLI exit");
  });
});

test("wave120d: bridge exec normal exit also closes shell grandchildren holding stdout open", async () => {
  if (process.platform === "win32") return;
  await withTmp("mapr-wave120d-bridge-exec-pipe-", async (dir) => {
    const marker = path.join(dir, "bridge-grandchild-survived");
    const childFile = path.join(dir, "child.cjs");
    await writeFile(childFile, `
      const { spawn } = require("node:child_process");
      console.log("bridge-ok");
      spawn(process.execPath, ["-e", "setTimeout(()=>require('fs').writeFileSync(process.env.MARKER,'alive'),250)"], { stdio: "inherit", env: process.env }).unref();
    `, "utf8");
    const bridgeApi = botBridge as unknown as {
      execReply?: (cmd: string, text: string, senderAddress: string, signal: AbortSignal, wakeKeyEnv?: string) => Promise<string | null>;
    };
    assert.equal(typeof bridgeApi.execReply, "function");
    const command = `${JSON.stringify(process.execPath)} ${JSON.stringify(childFile)}`;
    const oldMarker = process.env.MARKER;
    const oldPassthrough = process.env.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH;
    process.env.MARKER = marker;
    process.env.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH = "MARKER";
    try {
      const reply = await bridgeApi.execReply!(command, "fixed-seed-input", "0x" + "c".repeat(40), AbortSignal.timeout(2_000));
      assert.equal(reply !== null, true);
    } finally {
      if (oldMarker === undefined) delete process.env.MARKER;
      else process.env.MARKER = oldMarker;
      if (oldPassthrough === undefined) delete process.env.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH;
      else process.env.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH = oldPassthrough;
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
    assert.equal(existsSync(marker), false, "background shell grandchild survived bridge exec");
  });
});

test("wave120d: oversized seat records fail closed before parsing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 8 }), async (extraMiB) => {
      await withTmp("mapr-wave120d-seat-oversize-", async (root) => {
        const store = createSeatStore(root);
        const rec = seatRecord("s-oversize");
        await store.save(rec);
        const file = path.join(root, "seats", "s-oversize", "seat.json");
        const valid = await readFile(file, "utf8");
        await writeFile(file, valid + " ".repeat(extraMiB * 1024 * 1024), { mode: 0o600 });
        await chmod(file, 0o600);
        await assert.rejects(store.get("s-oversize"), /too large|seat_record_invalid/i);
      });
    }),
    { seed: propertySeed(12005), numRuns: 3 }
  );
});

test("wave120d: seat records reject magic keys and strip unknown fields before trust", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("__proto__", "constructor", "prototype", "unknown-extra"), async (hazard) => {
      await withTmp("mapr-wave120d-seat-shape-", async (root) => {
        const store = createSeatStore(root);
        const rec = seatRecord("s-shape");
        await store.save(rec);
        const file = path.join(root, "seats", "s-shape", "seat.json");
        const valid = await readFile(file, "utf8");
        const key = hazard === "unknown-extra" ? "unexpectedRuntimeField" : hazard;
        await writeFile(file, valid.replace("{", `{"${key}":{"polluted":true},`), { mode: 0o600 });
        await chmod(file, 0o600);
        if (hazard === "unknown-extra") {
          const loaded = await store.get("s-shape");
          assert.equal(loaded?.seatId, "s-shape");
          assert.equal(Object.prototype.hasOwnProperty.call(loaded, key), false);
        } else {
          await assert.rejects(store.get("s-shape"), /seat_record_invalid/);
        }
      });
    }),
    { seed: propertySeed(12009), numRuns: 4 }
  );
});

test("wave120d: helper config rejects oversize, magic keys and malformed manual agents before trust", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("oversize", "magic-proto", "manual-secret", "manual-shape"), async (hazard) => {
      await withTmp("mapr-wave120d-helper-config-", async (root) => {
        if (hazard === "oversize") {
          await writePairedConfig(root, 70 * 1024);
        } else if (hazard === "magic-proto") {
          await writePairedConfig(root, 0, (text) => text.replace("{", `{"__proto__":{"polluted":true},`));
        } else if (hazard === "manual-secret") {
          await writePairedConfig(root, 0, (text) => text.replace(
            `"manualAgents": []`,
            `"manualAgents":[{"key":"manual:fixed","kind":"openai-compatible","displayName":"x","baseUrl":"https://api.example/v1","model":"m","apiKey":"must-not-be-here"}]`
          ));
        } else {
          await writePairedConfig(root, 0, (text) => text.replace(
            `"manualAgents": []`,
            `"manualAgents":[{"key":"manual:fixed","kind":"openai-compatible","displayName":"x","baseUrl":"javascript:alert(1)","model":"m"}]`
          ));
        }
        await assert.rejects(
          createHelperRuntime({ hubOrigin: "https://hub.example", rootDir: root, detectDeps: EMPTY_DETECT }),
          /helper_config_(too_large|malformed|symlink_unsafe|unsafe_permissions)/i
        );
      });
    }),
    { seed: propertySeed(12006), numRuns: 4 }
  );
});

test("wave120d: engine timeout configuration is finite, integral and product-capped", () => {
  fc.assert(
    fc.property(fc.constantFrom("120000", "900000", "900001", "1.5", "999999999999999"), (raw) => {
      const parse = () => engineConfigFromEnv({
        MEMBER_AGENT_KIND: "webhook",
        MEMBER_AGENT_WEBHOOK_URL: "https://hooks.example/fixed",
        MEMBER_AGENT_WEBHOOK_SECRET: "fixed-secret",
        MEMBER_AGENT_TIMEOUT_MS: raw,
      });
      if (raw === "120000" || raw === "900000") {
        assert.equal(parse()?.timeoutMs, Number(raw));
      } else {
        assert.throws(parse, /MEMBER_AGENT_TIMEOUT_MS|timeout/i);
      }
    }),
    { seed: propertySeed(12007), numRuns: 5 }
  );
});

test("wave120d: room inbox keys and retention options are bounded before encrypted state is trusted", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("oversized-key", "huge-retention", "huge-restore"), async (hazard) => {
      await withTmp("mapr-wave120d-room-inbox-", async (dir) => {
        const file = path.join(dir, "room-inbox.json");
        if (hazard === "oversized-key") {
          const key = Buffer.alloc(32, 7).toString("base64");
          await writeFile(`${file}.key`, `${key}\n${" ".repeat(256)}`, { mode: 0o600 });
          await chmod(`${file}.key`, 0o600);
          await assert.rejects(RoomInbox.open(file), /too large|insecure_room_inbox_key|corrupt_room_inbox_key/i);
        } else if (hazard === "huge-retention") {
          await assert.rejects(
            RoomInbox.open(file, { retentionMessages: 2_001, dedupeLimit: 4_097, compactionSegments: 1_025 }),
            /invalid_room_inbox_options/
          );
        } else {
          const inbox = await RoomInbox.open(file, { retentionMessages: 4, dedupeLimit: 8, compactionSegments: 2 });
          const source = { sender: "0x" + "d".repeat(40), role: "unknown" as const, roomId: "room-1", sentAt: "2026-12-09T00:00:00.000Z" };
          const messages = Array.from({ length: 1_001 }, (_, index) => ({ id: `m-${index}`, text: "bounded", source }));
          await assert.rejects(inbox.restore(messages), /invalid_room_inbox_restore|too_many/i);
        }
      });
    }),
    { seed: propertySeed(12008), numRuns: 3 }
  );
});
