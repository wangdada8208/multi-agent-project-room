import assert from "node:assert/strict";
import { chmod, mkdir, readdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { MAX_HUB_ROOM_SETTINGS_BYTES, loadHubRoomSettings } from "../rulesEngine.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import type { DetectDeps } from "../helper/knownAgents.ts";
import type { HubClient } from "../helper/hubClient.ts";
import { createSeatStore, type SeatStore, type SeatSupervisor } from "../helper/seats.ts";
import type { HeartbeatRoom, HelperConfig, ManualAgent, SeatRecord } from "../helper/types.ts";
import { createHelperRuntime, readRoomSettingsVersion, type HelperRuntimeOptions } from "../helper/up.ts";
import { propertySeed, withTmp } from "./propertyTestUtils.ts";

const EMPTY_DETECT: DetectDeps = {
  platform: "linux",
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
  hasBwrap: async () => false,
  hasDarwinSandbox: async () => false,
};

function fakeHubClient(overrides: Partial<HubClient> = {}): HubClient {
  return {
    async pair() { throw new Error("pair not expected"); },
    async listRooms() { return []; },
    async createSeat() { throw new Error("createSeat not expected"); },
    async getSeat() { return { xmtp_group_id: null, group_status: "pending" as const }; },
    async refreshAgentToken() { return { agent_token: "new-token" }; },
    async deleteSeat() {},
    async heartbeat() { return { revoked: false, seats_to_stop: [] }; },
    async reportActivity() { return { accepted: 0, duplicates: 0 }; },
    async reportCheckpoints() { return { accepted: 0, duplicates: 0 }; },
    ...overrides,
  };
}

function fakeSupervisor(store: SeatStore): SeatSupervisor {
  const started = new Set<string>();
  return {
    async start(id) { started.add(id); },
    async stop(id) { started.delete(id); },
    async stopAll() { started.clear(); },
    async views() {
      return (await store.list()).map((record) => ({
        seatId: record.seatId,
        agentKey: record.agentKey,
        roomId: record.roomId,
        roomName: record.roomName,
        xmtpAddress: record.xmtpAddress,
        consolePort: record.consolePort,
        status: started.has(record.seatId) ? "running" as const : "stopped" as const,
        lastError: null,
        pausedAt: record.pausedAt ?? null,
        responseMode: record.responseMode ?? "active",
        loopGuardPaused: false,
        consecutiveAgentTurns: 0,
        loopGuardLimit: 6,
      }));
    },
  };
}

function seatFixture(seatId: string, over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "wave179d room",
    agentUsername: "agent-1",
    xmtpWalletKey: `0x${"11".repeat(32)}`,
    xmtpDbEncryptionKey: `0x${"22".repeat(32)}`,
    xmtpAddress: "0x19e7e376e7c213b7e7e7e46cc70a5dd086daff2a",
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "tok-1",
    consolePort: 8791,
    createdAt: "2026-11-20T00:00:00.000Z",
    ...over,
  };
}

function manualOpenAi(index: number, over: Partial<ManualAgent> = {}): ManualAgent {
  return {
    key: `manual:agent-${index}`,
    kind: "openai-compatible",
    displayName: `Agent ${index}`,
    baseUrl: "https://models.example",
    model: `model-${index}`,
    ...over,
  };
}

async function writePairedConfig(rootDir: string, manualAgents: ManualAgent[] = []): Promise<HelperConfig> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const config: HelperConfig = {
    hubOrigin: "https://hub.example",
    helperId: "helper-wave179d",
    helperToken: "helper-token-wave179d",
    deviceName: "wave179d-device",
    ownerUserId: "owner-wave179d",
    ownerDisplayName: "Wave179D",
    manualAgents,
  };
  const file = path.join(rootDir, "helper.json");
  await writeFile(file, JSON.stringify(config, null, 2), { encoding: "utf8", mode: 0o600 });
  await chmod(file, 0o600);
  return config;
}

async function createRuntime(rootDir: string, overrides: Partial<HelperRuntimeOptions> = {}) {
  const store = createSeatStore(rootDir);
  return createHelperRuntime({
    hubOrigin: "https://hub.example",
    rootDir,
    homeDir: path.join(rootDir, "home"),
    detectDeps: EMPTY_DETECT,
    hubClientFactory: () => fakeHubClient(),
    supervisor: fakeSupervisor(store),
    ...overrides,
  });
}

function openAiInput(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    kind: "openai-compatible",
    displayName: "Wave179D Cloud",
    baseUrl: "https://models.example",
    model: "model-1",
    apiKey: "api-key",
    ...overrides,
  };
}

function webhookInput(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    kind: "webhook",
    displayName: "Wave179D Hook",
    url: "https://hooks.example/endpoint",
    secret: "webhook-secret",
    ...overrides,
  };
}

function httpsUrlOfLength(length: number): string {
  const prefix = "https://example.com/";
  return prefix + "a".repeat(Math.max(0, length - prefix.length));
}

async function secretFiles(rootDir: string): Promise<string[]> {
  try {
    return await readdir(path.join(rootDir, "agents"));
  } catch {
    return [];
  }
}

async function assertHelperReject(promise: Promise<unknown>, status: number, reason: string): Promise<void> {
  await assert.rejects(promise, (error) => (
    error instanceof HelperHttpError && error.status === status && error.message === reason
  ));
}

async function runtimeWithRooms(
  rootDir: string,
  seats: SeatRecord[],
  rooms: HeartbeatRoom[],
): Promise<{ fileFor: (seatId: string) => string }> {
  await writePairedConfig(rootDir);
  const store = createSeatStore(rootDir);
  for (const seat of seats) await store.save(seat);
  const runtime = await createRuntime(rootDir, {
    supervisor: fakeSupervisor(store),
    hubClientFactory: () => fakeHubClient({
      heartbeat: async () => ({ revoked: false, seats_to_stop: [], rooms }),
    }),
  });
  await runtime.heartbeat();
  return {
    fileFor: (seatId) => path.join(rootDir, "seats", seatId, "state", "hub-room-settings.json"),
  };
}

const controlCharArb = fc.constantFrom("\u0000", "\u0001", "\u001f", "\u007f");
const alphaNumArb = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_");
function alphaNumText(minLength: number, maxLength: number) {
  return fc.array(alphaNumArb, { minLength, maxLength }).map((chars) => chars.join(""));
}

test("wave179d property: schema-valid manual OpenAI agents round-trip through a restarted runtime", async () => {
  await fc.assert(fc.asyncProperty(alphaNumText(1, 256), async (model) => {
    await withTmp("wave179d-manual-valid-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      const added = await runtime.deps.addManualAgent?.(openAiInput({ model }));
      assert.ok(added?.key.startsWith("manual:"));
      assert.equal(runtime.deps.config()?.manualAgents.length, 1);
      const restarted = await createRuntime(rootDir);
      assert.equal(restarted.deps.config()?.manualAgents[0]?.model, model);
    });
  }), { seed: propertySeed(17901), numRuns: 8 });
});

test("wave179d property: overlong manual OpenAI models are rejected before any secret write", async () => {
  await fc.assert(fc.asyncProperty(alphaNumText(257, 288), async (model) => {
    await withTmp("wave179d-manual-long-model-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      await assertHelperReject(runtime.deps.addManualAgent?.(openAiInput({ model })) ?? Promise.reject(new Error("missing")), 400, "invalid_manual_agent");
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17902), numRuns: 8 });
});

test("wave179d property: manual OpenAI model control text is rejected before any secret write", async () => {
  await fc.assert(fc.asyncProperty(controlCharArb, alphaNumText(1, 24), alphaNumText(0, 24), async (control, prefix, suffix) => {
    await withTmp("wave179d-manual-control-model-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      await assertHelperReject(
        runtime.deps.addManualAgent?.(openAiInput({ model: `${prefix}${control}${suffix}` })) ?? Promise.reject(new Error("missing")),
        400,
        "invalid_manual_agent",
      );
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17903), numRuns: 8 });
});

test("wave179d property: manual OpenAI base URLs over the persisted schema boundary are rejected", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 32 }), async (excess) => {
    await withTmp("wave179d-manual-long-base-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      const baseUrl = httpsUrlOfLength(2048 + excess);
      await assertHelperReject(runtime.deps.addManualAgent?.(openAiInput({ baseUrl })) ?? Promise.reject(new Error("missing")), 400, "invalid_manual_agent");
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17904), numRuns: 8 });
});

test("wave179d property: manual OpenAI base URL control text is rejected even when URL parsing percent-encodes it", async () => {
  await fc.assert(fc.asyncProperty(controlCharArb, async (control) => {
    await withTmp("wave179d-manual-control-base-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      const baseUrl = `https://example.com/a${control}b`;
      await assertHelperReject(runtime.deps.addManualAgent?.(openAiInput({ baseUrl })) ?? Promise.reject(new Error("missing")), 400, "invalid_manual_agent");
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17905), numRuns: 8 });
});

test("wave179d property: manual webhook URLs over the persisted schema boundary are rejected", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 32 }), async (excess) => {
    await withTmp("wave179d-manual-long-webhook-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      const url = httpsUrlOfLength(2048 + excess);
      await assertHelperReject(runtime.deps.addManualAgent?.(webhookInput({ url })) ?? Promise.reject(new Error("missing")), 400, "invalid_manual_agent");
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17906), numRuns: 8 });
});

test("wave179d property: manual webhook URL control text is rejected before any secret write", async () => {
  await fc.assert(fc.asyncProperty(controlCharArb, async (control) => {
    await withTmp("wave179d-manual-control-webhook-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const runtime = await createRuntime(rootDir);
      const url = `https://example.com/hook${control}path`;
      await assertHelperReject(runtime.deps.addManualAgent?.(webhookInput({ url })) ?? Promise.reject(new Error("missing")), 400, "invalid_manual_agent");
      assert.equal(runtime.deps.config()?.manualAgents.length, 0);
      assert.deepEqual(await secretFiles(rootDir), []);
    });
  }), { seed: propertySeed(17907), numRuns: 8 });
});

test("wave179d boundary: the sixty-fifth manual agent is rejected before creating a secret file", async () => {
  await withTmp("wave179d-manual-cap-", async (rootDir) => {
    const existing = Array.from({ length: 64 }, (_, index) => manualOpenAi(index));
    await writePairedConfig(rootDir, existing);
    const runtime = await createRuntime(rootDir);
    await assertHelperReject(runtime.deps.addManualAgent?.(openAiInput()) ?? Promise.reject(new Error("missing")), 409, "manual_agent_limit_reached");
    assert.equal(runtime.deps.config()?.manualAgents.length, 64);
    assert.deepEqual(await secretFiles(rootDir), []);
  });
});

test("wave179d boundary: invalid manual metadata leaves helper.json byte-for-byte unchanged", async () => {
  await withTmp("wave179d-manual-unchanged-", async (rootDir) => {
    await writePairedConfig(rootDir);
    const configPath = path.join(rootDir, "helper.json");
    const before = await readFile(configPath, "utf8");
    const runtime = await createRuntime(rootDir);
    await assertHelperReject(
      runtime.deps.addManualAgent?.(openAiInput({ model: "m".repeat(257) })) ?? Promise.reject(new Error("missing")),
      400,
      "invalid_manual_agent",
    );
    assert.equal(await readFile(configPath, "utf8"), before);
  });
});

test("wave179d boundary: startup still fails closed for sixty-five persisted manual agents", async () => {
  await withTmp("wave179d-config-cap-", async (rootDir) => {
    const existing = Array.from({ length: 65 }, (_, index) => manualOpenAi(index));
    await writePairedConfig(rootDir, existing);
    await assert.rejects(createRuntime(rootDir), /helper_config_malformed/);
  });
});

test("wave179d boundary: startup still fails closed for a persisted overlong manual model", async () => {
  await withTmp("wave179d-config-long-model-", async (rootDir) => {
    await writePairedConfig(rootDir, [manualOpenAi(1, { model: "m".repeat(257) })]);
    await assert.rejects(createRuntime(rootDir), /helper_config_malformed/);
  });
});

test("wave179d property: failed manual removal preserves the runtime config and secret file", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 2, max: 4 }), fc.integer({ min: 0, max: 3 }), async (count, rawIndex) => {
    const index = rawIndex % count;
    await withTmp("wave179d-manual-remove-fail-", async (rootDir) => {
      const existing = Array.from({ length: count }, (_, item) => manualOpenAi(item));
      await writePairedConfig(rootDir, existing);
      const runtime = await createRuntime(rootDir);
      const key = existing[index].key;
      const agentsDir = path.join(rootDir, "agents");
      await mkdir(agentsDir, { recursive: true, mode: 0o700 });
      const secretName = `${key.replace(/[^A-Za-z0-9-]/g, "-")}.secret`;
      await writeFile(path.join(agentsDir, secretName), JSON.stringify({ apiKey: "secret" }), { mode: 0o600 });
      const configPath = path.join(rootDir, "helper.json");
      await rm(configPath);
      await mkdir(configPath);
      await assert.rejects(runtime.deps.removeManualAgent?.(key) ?? Promise.reject(new Error("missing")));
      assert.deepEqual(runtime.deps.config()?.manualAgents, existing);
      assert.equal((await secretFiles(rootDir)).includes(secretName), true);
    });
  }), { seed: propertySeed(17908), numRuns: 8 });
});

test("wave179d property: a failed manual removal remains visible after an explicit rescan", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (count) => {
    await withTmp("wave179d-manual-remove-scan-", async (rootDir) => {
      const existing = Array.from({ length: count }, (_, item) => manualOpenAi(item));
      await writePairedConfig(rootDir, existing);
      const runtime = await createRuntime(rootDir);
      const configPath = path.join(rootDir, "helper.json");
      await rm(configPath);
      await mkdir(configPath);
      await assert.rejects(runtime.deps.removeManualAgent?.(existing[0].key) ?? Promise.reject(new Error("missing")));
      const scanned = await runtime.deps.rescan();
      assert.deepEqual(scanned.filter((agent) => agent.key === existing[0].key).length, 1);
    });
  }), { seed: propertySeed(17909), numRuns: 6 });
});

test("wave179d property: successful manual removal deletes exactly the chosen key and secret", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 2, max: 4 }), fc.integer({ min: 0, max: 3 }), async (count, rawIndex) => {
    const index = rawIndex % count;
    await withTmp("wave179d-manual-remove-ok-", async (rootDir) => {
      const existing = Array.from({ length: count }, (_, item) => manualOpenAi(item));
      await writePairedConfig(rootDir, existing);
      const runtime = await createRuntime(rootDir);
      const key = existing[index].key;
      const agentsDir = path.join(rootDir, "agents");
      await mkdir(agentsDir, { recursive: true, mode: 0o700 });
      const secretName = `${key.replace(/[^A-Za-z0-9-]/g, "-")}.secret`;
      const secretPath = path.join(agentsDir, secretName);
      await writeFile(secretPath, JSON.stringify({ apiKey: "secret" }), { mode: 0o600 });
      await runtime.deps.removeManualAgent?.(key);
      const remaining = existing.filter((_, item) => item !== index);
      assert.deepEqual(runtime.deps.config()?.manualAgents, remaining);
      assert.equal((await secretFiles(rootDir)).includes(secretName), false);
      const restarted = await createRuntime(rootDir);
      assert.deepEqual(restarted.deps.config()?.manualAgents, remaining);
    });
  }), { seed: propertySeed(17910), numRuns: 8 });
});

test("wave179d boundary: room settings versions fail closed for a group-readable file", async () => {
  await withTmp("wave179d-room-mode-", async (dir) => {
    const file = path.join(dir, "hub-room-settings.json");
    await writeFile(file, JSON.stringify({ settings_version: 7, settings_json: null }), { mode: 0o600 });
    await chmod(file, 0o644);
    assert.equal(await readRoomSettingsVersion(file), -1);
  });
});

test("wave179d property: generated unsafe room settings permission bits fail closed", async () => {
  const unsafeMode = fc.integer({ min: 0o600, max: 0o777 }).filter((mode) => (mode & 0o077) !== 0);
  await fc.assert(fc.asyncProperty(unsafeMode, fc.integer({ min: 0, max: 2_147_483_647 }), async (mode, version) => {
    await withTmp("wave179d-room-unsafe-mode-", async (dir) => {
      const file = path.join(dir, "hub-room-settings.json");
      await writeFile(file, JSON.stringify({ settings_version: version, settings_json: null }), { mode: 0o600 });
      await chmod(file, mode);
      assert.equal(await readRoomSettingsVersion(file), -1);
    });
  }), { seed: propertySeed(17911), numRuns: 12 });
});

test("wave179d property: private room settings files preserve generated int32 versions", async () => {
  await fc.assert(fc.asyncProperty(
    fc.constantFrom(0o400, 0o600),
    fc.integer({ min: 0, max: 2_147_483_647 }),
    async (mode, version) => {
      await withTmp("wave179d-room-private-mode-", async (dir) => {
        const file = path.join(dir, "hub-room-settings.json");
        await writeFile(file, JSON.stringify({ settings_version: version, settings_json: null }), { mode: 0o600 });
        await chmod(file, mode);
        assert.equal(await readRoomSettingsVersion(file), version);
      });
    },
  ), { seed: propertySeed(17912), numRuns: 12 });
});

test("wave179d property: malformed room settings versions fail closed", async () => {
  const badVersion = fc.oneof(
    fc.integer({ min: -2_147_483_648, max: -1 }),
    fc.integer({ min: 2_147_483_648, max: 4_000_000_000 }),
    fc.double({ min: 0, max: 2_147_483_647, noNaN: true }).filter((value) => !Number.isInteger(value)),
    fc.constant("7"),
    fc.constant(null),
  );
  await fc.assert(fc.asyncProperty(badVersion, async (version) => {
    await withTmp("wave179d-room-bad-version-", async (dir) => {
      const file = path.join(dir, "hub-room-settings.json");
      await writeFile(file, JSON.stringify({ settings_version: version, settings_json: null }), { mode: 0o600 });
      await chmod(file, 0o600);
      assert.equal(await readRoomSettingsVersion(file), -1);
    });
  }), { seed: propertySeed(17913), numRuns: 12 });
});

test("wave179d boundary: an oversized room settings carrier cannot become an unreadable local copy", async () => {
  await withTmp("wave179d-room-oversize-", async (rootDir) => {
    const rooms: HeartbeatRoom[] = [{
      id: "room-1",
      settings_version: 2,
      settings_json: {
        house_rules: { scopes: { "gmail.send": "cannot" } },
        plaintext_padding: "x".repeat(MAX_HUB_ROOM_SETTINGS_BYTES),
      },
    }];
    const { fileFor } = await runtimeWithRooms(rootDir, [seatFixture("seat-1")], rooms);
    const file = fileFor("seat-1");
    const rawText = await readFile(file, "utf8");
    assert.ok(Buffer.byteLength(rawText, "utf8") <= MAX_HUB_ROOM_SETTINGS_BYTES);
    assert.equal((await stat(file)).mode & 0o077, 0);
    const loaded = await loadHubRoomSettings(file);
    assert.equal(loaded?.houseRules.scopes["gmail.send"], "cannot");
  });
});

test("wave179d property: generated oversized unknown keys never make room settings unreadable", async () => {
  await fc.assert(fc.asyncProperty(
    fc.integer({ min: MAX_HUB_ROOM_SETTINGS_BYTES, max: MAX_HUB_ROOM_SETTINGS_BYTES + 8192 }),
    alphaNumText(4, 12),
    async (noiseLength, noiseKey) => {
      await withTmp("wave179d-room-generated-noise-", async (rootDir) => {
        const key = `noise_${noiseKey}`;
        const rooms: HeartbeatRoom[] = [{
          id: "room-1",
          settings_version: 3,
          settings_json: {
            house_rules: { scopes: { "gmail.send": "cannot" } },
            [key]: "x".repeat(noiseLength),
          },
        }];
        const { fileFor } = await runtimeWithRooms(rootDir, [seatFixture("seat-1")], rooms);
        const file = fileFor("seat-1");
        assert.ok(Buffer.byteLength(await readFile(file), "utf8") <= MAX_HUB_ROOM_SETTINGS_BYTES);
        assert.equal((await loadHubRoomSettings(file))?.houseRules.scopes["gmail.send"], "cannot");
      });
    },
  ), { seed: propertySeed(17914), numRuns: 4 });
});

test("wave179d boundary: canonical small room settings keep their storage shape", async () => {
  await withTmp("wave179d-room-canonical-", async (rootDir) => {
    const settings = { house_rules: { scopes: { "gmail.send": "cannot" } } };
    const { fileFor } = await runtimeWithRooms(rootDir, [seatFixture("seat-1")], [
      { id: "room-1", settings_version: 2, settings_json: settings },
    ]);
    const written = JSON.parse(await readFile(fileFor("seat-1"), "utf8"));
    assert.equal(written.settings_version, 2);
    assert.deepEqual(written.settings_json, settings);
  });
});

test("wave179d property: every generated valid seat in a room receives a bounded settings copy", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 4 }), async (count) => {
    await withTmp("wave179d-room-many-seats-", async (rootDir) => {
      const seats = Array.from({ length: count }, (_, index) => seatFixture(`seat-${index}`, {
        createdAt: `2026-11-20T00:00:0${index}.000Z`,
        consolePort: 8791 + index,
      }));
      const rooms: HeartbeatRoom[] = [{
        id: "room-1",
        settings_version: 4,
        settings_json: { template_key: "planning", house_rules: { scopes: { "gmail.send": "cannot" } } },
      }];
      const { fileFor } = await runtimeWithRooms(rootDir, seats, rooms);
      for (const seat of seats) {
        const file = fileFor(seat.seatId);
        assert.equal(JSON.parse(await readFile(file, "utf8")).settings_version, 4);
        assert.ok(Buffer.byteLength(await readFile(file), "utf8") <= MAX_HUB_ROOM_SETTINGS_BYTES);
      }
    });
  }), { seed: propertySeed(17915), numRuns: 5 });
});

test("wave179d boundary: one poisoned seat state path does not block the sibling seat settings copy", async () => {
  await withTmp("wave179d-room-poisoned-seat-", async (rootDir) => {
    await writePairedConfig(rootDir);
    const store = createSeatStore(rootDir);
    await store.save(seatFixture("seat-a", { createdAt: "2026-11-20T00:00:00.000Z" }));
    await store.save(seatFixture("seat-b", { createdAt: "2026-11-20T00:00:01.000Z", consolePort: 8792 }));
    await writeFile(path.join(rootDir, "seats", "seat-a", "state"), "not a directory");
    const runtime = await createRuntime(rootDir, {
      supervisor: fakeSupervisor(store),
      hubClientFactory: () => fakeHubClient({
        heartbeat: async () => ({
          revoked: false,
          seats_to_stop: [],
          rooms: [{ id: "room-1", settings_version: 5, settings_json: { template_key: "planning" } }],
        }),
      }),
    });
    await runtime.heartbeat();
    const sibling = path.join(rootDir, "seats", "seat-b", "state", "hub-room-settings.json");
    assert.equal(JSON.parse(await readFile(sibling, "utf8")).settings_version, 5);
  });
});

test("wave179d property: room settings version rollback never overwrites the local copy", async () => {
  await fc.assert(fc.asyncProperty(fc.integer({ min: 1, max: 100 }), async (rollback) => {
    await withTmp("wave179d-room-rollback-", async (rootDir) => {
      await writePairedConfig(rootDir);
      const store = createSeatStore(rootDir);
      await store.save(seatFixture("seat-1"));
      const stateDir = path.join(rootDir, "seats", "seat-1", "state");
      await mkdir(stateDir, { recursive: true, mode: 0o700 });
      const file = path.join(stateDir, "hub-room-settings.json");
      const currentVersion = rollback + 1;
      await writeFile(file, JSON.stringify({ settings_version: currentVersion, settings_json: { sentinel: true } }), { mode: 0o600 });
      await chmod(file, 0o600);
      const runtime = await createRuntime(rootDir, {
        supervisor: fakeSupervisor(store),
        hubClientFactory: () => fakeHubClient({
          heartbeat: async () => ({
            revoked: false,
            seats_to_stop: [],
            rooms: [{ id: "room-1", settings_version: rollback, settings_json: { template_key: "rollback" } }],
          }),
        }),
      });
      await runtime.heartbeat();
      assert.deepEqual(JSON.parse(await readFile(file, "utf8")).settings_json, { sentinel: true });
    });
  }), { seed: propertySeed(17916), numRuns: 5 });
});
