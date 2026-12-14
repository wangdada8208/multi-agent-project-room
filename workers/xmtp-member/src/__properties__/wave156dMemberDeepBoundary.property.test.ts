import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile, stat, utimes, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { createHelperRuntime, restoreSeats } from "../helper/up.ts";
import { createHubClient, type HubClient } from "../helper/hubClient.ts";
import { createSeatStore, type SeatSupervisor } from "../helper/seats.ts";
import type { DetectDeps } from "../helper/knownAgents.ts";
import type { HelperConfig, SeatRecord } from "../helper/types.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { authorizeMcpSend } from "../mcp.ts";
import { acquirePairingEnvLock, rotatePairingToken } from "../pairingCredentials.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { PROPERTY_RUNS, binaryText, propertySeed, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(156);
const CONTROL_CHARS = ["\u0007", "\u0085", "\u200e", "\u2028", "\uD800"] as const;

const EMPTY_DETECT: DetectDeps = {
  platform: "linux",
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
  hasBwrap: async () => false,
  hasDarwinSandbox: async () => false,
};

function seatFixture(seatId: string, over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "Room",
    agentUsername: "agent-1",
    xmtpWalletKey: `0x${"1".repeat(64)}`,
    xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
    xmtpAddress: `0x${"a".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: "2026-11-20T00:00:00.000Z",
    ...over,
  };
}

async function writePairedConfig(rootDir: string): Promise<void> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const cfg: HelperConfig = {
    hubOrigin: "https://hub.example",
    helperId: "helper-1",
    helperToken: "mhp_1.secret",
    deviceName: "dev-box",
    ownerUserId: "u-1",
    ownerDisplayName: "Alice",
    manualAgents: [],
  };
  const file = path.join(rootDir, "helper.json");
  await writeFile(file, JSON.stringify(cfg), { encoding: "utf8", mode: 0o600 });
  await chmod(file, 0o600);
}

function passiveSupervisor(viewDependency?: () => Promise<unknown>): SeatSupervisor {
  return {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() {
      await viewDependency?.();
      return [];
    },
  };
}

function fakeHub(heartbeat: HubClient["heartbeat"]): HubClient {
  return {
    async pair() { throw new Error("pair not expected"); },
    async listRooms() { return []; },
    async createSeat() { throw new Error("createSeat not expected"); },
    async getSeat() { return { xmtp_group_id: null, group_status: "pending" as const }; },
    async refreshAgentToken() { return { agent_token: "new-agent-token" }; },
    async deleteSeat() {},
    heartbeat,
    async reportActivity() { return { accepted: 0, duplicates: 0 }; },
    async reportCheckpoints() { return { accepted: 0, duplicates: 0 }; },
  };
}

type CorruptSeatStateMutation = "consent_json" | "consent_shape" | "seat_record";

async function corruptSeatState(rootDir: string, mutation: CorruptSeatStateMutation, noise: string): Promise<string> {
  const seatDir = path.join(rootDir, "seats", "seat-1");
  const stateDir = path.join(seatDir, "state");
  await mkdir(stateDir, { recursive: true, mode: 0o700 });
  await chmod(stateDir, 0o700);
  if (mutation === "seat_record") {
    await writeFile(path.join(seatDir, "seat.json"), `{${noise}`, { encoding: "utf8", mode: 0o600 });
  } else {
    const corrupt = mutation === "consent_json" ? `{${noise}` : JSON.stringify({ not: "an-array" });
    await writeFile(path.join(stateDir, "consents.json"), corrupt, { encoding: "utf8", mode: 0o600 });
  }
  return seatDir;
}

function attachmentFrame(createdAt: string): string {
  const ciphertext = Buffer.alloc(4096, 1);
  return `MAPRA1|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: "hello",
    attachment: {
      id: "attachment-1",
      fileName: "file.bin",
      mimeType: "application/octet-stream",
      byteSize: 1,
      createdAt,
      envelope: {
        version: 1,
        ciphertextSizeBucket: 4096,
        ciphertextSha256: createHash("sha256").update(ciphertext).digest("hex"),
        encryptedMetadata: {
          iv: Buffer.alloc(12, 0).toString("base64url"),
          ciphertext: ciphertext.toString("base64url"),
        },
      },
      key: Buffer.alloc(32, 2).toString("base64url"),
    },
  })}`;
}

test("wave156d property: an unremovable stale pairing lock reaches the bounded wait error instead of spinning", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave156d-lock-", async (dir) => {
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, "A=1\n", { mode: 0o600 });
        const lockFile = `${envFile}.rotate-lock`;
        await mkdir(lockFile);
        const old = new Date("2000-01-01T00:00:00.000Z");
        await utimes(lockFile, old, old);

        let fakeNow = 0;
        Object.defineProperty(performance, "now", { configurable: true, value: () => fakeNow });
        try {
          const pending = acquirePairingEnvLock(envFile);
          const bump = setTimeout(() => {
            fakeNow += 5_001;
          }, 1);
          try {
            await assert.rejects(pending, /pairing_rotation_locked/);
          } finally {
            clearTimeout(bump);
          }
        } finally {
          Reflect.deleteProperty(performance, "now");
        }
      });
    }),
    { seed: SEED + 1, numRuns: 1 },
  );
});

test("wave156d property: pairing token rotation rejects non-printable token text before touching the env file", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("valid", "space", "format", "separator", "surrogate", "unicode", "too_long"),
      async (mutation) => {
        await withTmp("mapr-wave156d-token-", async (dir) => {
          const nextToken = mutation === "valid" ? "next-token"
            : mutation === "space" ? "bad token"
            : mutation === "format" ? "bad\u200etoken"
            : mutation === "separator" ? "bad\u2028token"
            : mutation === "surrogate" ? "bad\uD800token"
            : mutation === "unicode" ? "bad令牌"
            : "x".repeat(4097);
          const run = rotatePairingToken({
            envFile: path.join(dir, "missing.env"),
            seatId: "seat-1",
            previousToken: "old-token",
            nextToken,
          });
          if (mutation === "valid") await assert.doesNotReject(run);
          else await assert.rejects(run, /invalid_pairing_token_rotation/, mutation);
        });
      },
    ),
    { seed: SEED + 2, numRuns: PROPERTY_RUNS },
  );
});

test("wave156d property: Hub bearer-token responses are printable ASCII at pair, grant, and refresh boundaries", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("pair", "grant", "refresh"),
      fc.constantFrom("valid", "space", "format", "surrogate", "unicode", "control"),
      async (endpoint, mutation) => {
        const token = mutation === "valid" ? "token-1"
          : mutation === "space" ? "bad token"
          : mutation === "format" ? "bad\u200etoken"
          : mutation === "surrogate" ? "bad\uD800token"
          : mutation === "unicode" ? "bad令牌"
          : "bad\ntoken";
        const payload = endpoint === "pair"
          ? { helper_id: "helper-1", helper_token: token, owner_user_id: "u-1", owner_display_name: "Alice" }
          : endpoint === "grant"
            ? {
              seat_id: "seat-1", room_id: "room-1", room_name: "Room", agent_user_id: "agent-user-1",
              agent_username: "agent", agent_token: token, xmtp_group_id: null, allowed_senders: [],
            }
            : { agent_token: token };
        const client = createHubClient("https://hub.example", "helper-token", (async () => Response.json(payload)) as typeof fetch);
        const run = endpoint === "pair"
          ? client.pair("mpc_x.y", "device", "linux")
          : endpoint === "grant"
            ? client.createSeat({
              via: "local", room_id: "room-1", agent_key: "claude-code", kind: "claude-code",
              display_name: "Claude", xmtp_address: `0x${"a".repeat(40)}`,
            })
            : client.refreshAgentToken("seat-1");
        if (mutation === "valid") await assert.doesNotReject(run, `${endpoint}/${mutation}`);
        else await assert.rejects(run, /bad response/, `${endpoint}/${mutation}`);
      },
    ),
    { seed: SEED + 3, numRuns: PROPERTY_RUNS },
  );
});

test("wave156d property: malformed revocation cursors are never echoed into incremental heartbeats", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("valid", "rollover", "opaque", "control_suffix"),
      async (mutation) => {
        await withTmp("mapr-wave156d-cursor-", async (rootDir) => {
          await writePairedConfig(rootDir);
          const cursor = mutation === "valid" ? "2026-12-01T00:00:00.000001+00:00"
            : mutation === "rollover" ? "2026-02-31T00:00:00.000Z"
            : mutation === "opaque" ? "cursor-1"
            : "2026-12-01T00:00:00.000Z\u200e";
          const requests: Record<string, unknown>[] = [];
          const rt = await createHelperRuntime({
            hubOrigin: "https://hub.example",
            rootDir,
            detectDeps: EMPTY_DETECT,
            supervisor: passiveSupervisor(),
            hubClientFactory: () => fakeHub(async (body) => {
              requests.push(JSON.parse(JSON.stringify(body)));
              return { revoked: false, seats_to_stop: [], revocation_cursor: cursor };
            }),
          });
          await rt.heartbeat();
          await rt.heartbeat();
          assert.equal(requests.length, 2);
          if (mutation === "valid") assert.equal(requests[1].since_revocation_ts, cursor);
          else assert.equal(requests[1].since_revocation_ts, undefined, mutation);
        });
      },
    ),
    { seed: SEED + 4, numRuns: 8 },
  );
});

test("wave156d property: corrupt local seat or consent state cannot block revocation cleanup", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("consent_json", "consent_shape", "seat_record"),
      binaryText(1, 12),
      async (mutation, noise) => {
        await withTmp("mapr-wave156d-removal-", async (rootDir) => {
          await writePairedConfig(rootDir);
          const store = createSeatStore(rootDir);
          await store.save(seatFixture("seat-1"));
          const seatDir = await corruptSeatState(rootDir, mutation, noise);
          const rt = await createHelperRuntime({
            hubOrigin: "https://hub.example",
            rootDir,
            detectDeps: EMPTY_DETECT,
            supervisor: passiveSupervisor(() => store.list()),
            hubClientFactory: () => fakeHub(async (body) => {
              const seats = Array.isArray(body.seats) ? body.seats : [];
              const reported = seats.some((seat) => typeof seat === "object" && seat !== null &&
                "seat_id" in seat && seat.seat_id === "seat-1");
              const incremental = "since_revocation_ts" in body && body.since_revocation_ts === "2026-12-01T00:00:00.000Z";
              return {
                revoked: false,
                seats_to_stop: incremental && reported ? ["seat-1"] : [],
                revocation_cursor: "2026-12-01T00:00:00.000Z",
              };
            }),
          });
          await rt.heartbeat();
          await rt.heartbeat();
          await assert.rejects(stat(seatDir), { code: "ENOENT" }, mutation);
          if (mutation !== "seat_record") {
            const report = JSON.parse(await readFile(path.join(rootDir, "uncertain-seat-1.json"), "utf8"));
            assert.equal(report[0].request_id, "consent-queue-unreadable", mutation);
            assert.equal(report[0].status, "uncertain", mutation);
          }
        });
      },
    ),
    { seed: SEED + 5, numRuns: 9 },
  );
});

test("wave156d property: corrupt local state cannot block device revocation cleanup", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("consent_json", "consent_shape", "seat_record"),
      binaryText(1, 12),
      async (mutation, noise) => {
        await withTmp("mapr-wave156d-device-revocation-", async (rootDir) => {
          await writePairedConfig(rootDir);
          const store = createSeatStore(rootDir);
          await store.save(seatFixture("seat-1"));
          const seatDir = await corruptSeatState(rootDir, mutation, noise);
          const rt = await createHelperRuntime({
            hubOrigin: "https://hub.example",
            rootDir,
            detectDeps: EMPTY_DETECT,
            supervisor: passiveSupervisor(),
            hubClientFactory: () => fakeHub(async () => ({ revoked: true, seats_to_stop: [] })),
          });
          await rt.heartbeat();
          await assert.rejects(stat(seatDir), { code: "ENOENT" }, mutation);
          const retired = JSON.parse(await readFile(path.join(rootDir, "helper.json"), "utf8"));
          assert.equal(retired.helperToken, "", mutation);
          if (mutation !== "seat_record") {
            const report = JSON.parse(await readFile(path.join(rootDir, "uncertain-seat-1.json"), "utf8"));
            assert.equal(report[0].request_id, "consent-queue-unreadable", mutation);
          }
        });
      },
    ),
    { seed: SEED + 11, numRuns: 9 },
  );
});

test("wave156d property: device revocation attempts every seat cleanup before retrying incomplete cleanup", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("seat-1", "seat-2"), async (failingSeat) => {
      await withTmp("mapr-wave156d-device-cleanup-retry-", async (rootDir) => {
        await writePairedConfig(rootDir);
        const store = createSeatStore(rootDir);
        await store.save(seatFixture("seat-1"));
        await store.save(seatFixture("seat-2"));
        const supervisor = passiveSupervisor();
        let stopAllFails = true;
        supervisor.stopAll = async () => {
          if (stopAllFails) throw new Error("stop all failed");
        };
        supervisor.stop = async (seatId) => {
          if (seatId === failingSeat) throw new Error("stop failed");
        };
        const rt = await createHelperRuntime({
          hubOrigin: "https://hub.example",
          rootDir,
          detectDeps: EMPTY_DETECT,
          supervisor,
          hubClientFactory: () => fakeHub(async () => ({ revoked: true, seats_to_stop: [] })),
        });
        await rt.heartbeat();
        const otherSeat = failingSeat === "seat-1" ? "seat-2" : "seat-1";
        const failingDir = path.join(rootDir, "seats", failingSeat);
        await assert.doesNotReject(stat(failingDir), failingSeat);
        await assert.rejects(stat(path.join(rootDir, "seats", otherSeat)), { code: "ENOENT" }, otherSeat);
        const afterFirst = JSON.parse(await readFile(path.join(rootDir, "helper.json"), "utf8"));
        assert.equal(afterFirst.helperToken, "mhp_1.secret", "incomplete cleanup must leave the pairing in place for retry");

        stopAllFails = false;
        supervisor.stop = async () => {};
        await rt.heartbeat();
        await assert.rejects(stat(failingDir), { code: "ENOENT" }, failingSeat);
        const retired = JSON.parse(await readFile(path.join(rootDir, "helper.json"), "utf8"));
        assert.equal(retired.helperToken, "", failingSeat);
      });
    }),
    { seed: SEED + 13, numRuns: 4 },
  );
});

test("wave156d property: an unreadable seat catalog leaves startup restore stopped without throwing", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 12), async (noise) => {
      await withTmp("mapr-wave156d-restore-corrupt-", async (rootDir) => {
        const store = createSeatStore(rootDir);
        await store.save(seatFixture("seat-1"));
        await corruptSeatState(rootDir, "seat_record", noise);
        let starts = 0;
        const supervisor = passiveSupervisor();
        const originalStart = supervisor.start;
        supervisor.start = async (seatId) => {
          starts += 1;
          await originalStart(seatId);
        };
        await assert.doesNotReject(restoreSeats(store, supervisor, () => {}));
        assert.equal(starts, 0);
      });
    }),
    { seed: SEED + 12, numRuns: 6 },
  );
});

test("wave156d property: attachment metadata timestamps reject calendar rollover at the frame boundary", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 2024, max: 2028 }),
      fc.integer({ min: 1, max: 12 }),
      fc.integer({ min: 1, max: 31 }),
      (year, month, day) => {
        const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
        const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
        const createdAt = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}T12:00:00.000Z`;
        const parsed = roomTextForProcessing(attachmentFrame(createdAt));
        if (day <= days) assert.deepEqual(parsed, { text: "hello", hasAttachment: true }, createdAt);
        else assert.deepEqual(parsed, { text: "", hasAttachment: true }, createdAt);
      },
    ),
    { seed: SEED + 6, numRuns: PROPERTY_RUNS },
  );
  assert.deepEqual(roomTextForProcessing(attachmentFrame("2026-11-20T00:00:00+00:00")), { text: "hello", hasAttachment: true });
  assert.deepEqual(roomTextForProcessing(attachmentFrame("2026-11-20T24:00:00.000Z")), { text: "", hasAttachment: true });
});

test("wave156d property: MCP approval input rejects invisible Unicode while preserving normal multiline text", async () => {
  await withTmp("mapr-wave156d-mcp-", async (dir) => {
    await fc.assert(
      fc.asyncProperty(
        fc.constantFrom(...CONTROL_CHARS),
        fc.constantFrom("room", "text"),
        async (control, field) => {
          const roomId = field === "room" ? `room${control}` : "room-1";
          const text = field === "text" ? `hello${control}world` : "hello";
          await assert.rejects(authorizeMcpSend(dir, roomId, text));
        },
      ),
      { seed: SEED + 7, numRuns: 20 },
    );
    await assert.doesNotReject(authorizeMcpSend(dir, "room-1", "hello\tworld\nnext\r\nwindows"));
    await assert.doesNotReject(authorizeMcpSend(dir, "room-1", "emoji👨‍👩‍👧‍👦"));
  });
});

test("wave156d property: work-state dedupe uses the monotonic clock rather than wall-clock rollback or forward jumps", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 100_000 }),
      fc.integer({ min: 1_000, max: 10_000_000 }),
      async (rollbackMs, forwardMs) => {
        let wallClock = 10_000_000;
        let monotonicClock = 100_000;
        let posts = 0;
        const reporter = createWorkStateReporter({
          credentials: () => ({ hubOrigin: "https://hub.example", helperToken: "helper-token" }),
          fetchImpl: (async () => {
            posts += 1;
            return new Response(null, { status: 204 });
          }) as typeof fetch,
          now: () => wallClock,
          monotonicNow: () => monotonicClock,
          dedupeMs: 1_000,
          debounceMs: 0,
          scheduleTimer: () => () => {},
        });
        try {
          const target = { roomId: "room-1", seatId: "seat-1" };
          await reporter.report(target, "working");
          assert.equal(posts, 1);
          wallClock -= rollbackMs;
          monotonicClock += 1_001;
          await reporter.report(target, "working");
          await reporter.flush();
          assert.equal(posts, 2, "monotonic elapsed time must end the dedupe window");
          wallClock += rollbackMs + forwardMs;
          monotonicClock += 1;
          await reporter.report(target, "working");
          await reporter.flush();
          assert.equal(posts, 2, "a wall-clock jump forward must not collapse the dedupe window");
        } finally {
          reporter.stop();
        }
      },
    ),
    { seed: SEED + 8, numRuns: 12 },
  );
});

test("wave156d property: workstream heartbeat aggregation uses the monotonic clock rather than wall-clock rollback or forward jumps", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 100_000 }),
      fc.integer({ min: 1_000, max: 10_000_000 }),
      async (rollbackMs, forwardMs) => {
        let wallClock = 10_000_000;
        let monotonicClock = 100_000;
        let posts = 0;
        const reporter = createWorkstreamHeartbeatReporter({
          credentials: () => ({ hubOrigin: "https://hub.example", helperToken: "helper-token" }),
          fetchImpl: (async () => {
            posts += 1;
            return Response.json({});
          }) as typeof fetch,
          now: () => wallClock,
          monotonicNow: () => monotonicClock,
          samePhaseMs: 1_000,
          debounceMs: 0,
          scheduleTimer: () => () => {},
        });
        try {
          const target = { roomId: "room-1", seatId: "seat-1" };
          await reporter.report(target, { kind: "assistant_started" });
          assert.equal(posts, 1);
          wallClock -= rollbackMs;
          monotonicClock += 1_001;
          await reporter.report(target, { kind: "assistant_started" });
          await reporter.flush();
          assert.equal(posts, 2, "monotonic elapsed time must end the same-phase window");
          wallClock += rollbackMs + forwardMs;
          monotonicClock += 1;
          await reporter.report(target, { kind: "assistant_started" });
          await reporter.flush();
          assert.equal(posts, 2, "a wall-clock jump forward must not collapse the same-phase window");
        } finally {
          reporter.stop();
        }
      },
    ),
    { seed: SEED + 9, numRuns: 12 },
  );
});

test("wave156d property: persisted seat timestamps reject impossible calendar dates", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 2024, max: 2028 }),
      fc.integer({ min: 1, max: 12 }),
      fc.integer({ min: 1, max: 31 }),
      async (year, month, day) => {
        await withTmp("mapr-wave156d-seat-date-", async (dir) => {
          const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
          const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
          const createdAt = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}T12:00:00.000Z`;
          const store = createSeatStore(dir);
          const save = store.save(seatFixture("seat-1", { createdAt }));
          if (day <= days) await assert.doesNotReject(save, createdAt);
          else await assert.rejects(save, /seat_record_invalid/, createdAt);
        });
      },
    ),
    { seed: SEED + 10, numRuns: PROPERTY_RUNS },
  );
});
