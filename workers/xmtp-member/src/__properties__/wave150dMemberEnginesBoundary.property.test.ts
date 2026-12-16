import { HIDDEN_IDENTIFIER_RE } from "../textBoundary.ts";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { engineConfigFromEnv } from "../engines/index.ts";
import { detectOnePersonalAgent, detectPersonalAgents, type PersonalAgentDetectDeps } from "../personalAgents/detect.ts";
import { PERSONAL_AGENT_SPECS, PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import { resolveInstallArtifact } from "../helper/pairingInstall.ts";
import { defaultDetectDeps } from "../helper/knownAgents.ts";
import { createHubClient, type HubClient } from "../helper/hubClient.ts";
import { handleCreateSeat, HelperHttpError, type HelperServerDeps } from "../helper/server.ts";
import { readRoomSettingsVersion } from "../helper/up.ts";
import { fetchHubGroupId, fetchHubSeatPeers } from "../groupPlan.ts";
import { buildSeatPeerRoster } from "../runtime/roomConnection.ts";
import { PROPERTY_RUNS, binaryText, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(150);
const CONTROL_RE = /[\p{Cc}\p{Cs}]/u;
const INVISIBLE_RE = /[\p{Cf}\p{Zl}\p{Zp}]/u;
const NAME_CONTROL_RE = /[\p{Cc}\p{Cs}]/u;
const OWNER_ADDRESS = `0x${"1".repeat(40)}`;
const PEER_ADDRESS = `0x${"2".repeat(40)}`;

// ---------- 引擎环境变量与沙箱目录清单 ----------

function cliEngineEnv(extra: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  return {
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: "/usr/bin/claude",
    MEMBER_AGENT_SANDBOX_DIR: "/var/lib/mapr/sandbox",
    ...extra,
  };
}

test("wave150d property: 引擎环境值拒绝控制字符，合法值保持可用", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("MEMBER_AGENT_BIN", "MEMBER_AGENT_SANDBOX_DIR", "MEMBER_AGENT_MODEL"),
      binaryText(1, 32),
      (name, noise) => {
        const value = name === "MEMBER_AGENT_MODEL" ? noise : `/safe/${noise}`;
        const valid = value.length <= 4096 && !CONTROL_RE.test(value);
        const env = cliEngineEnv({ [name]: value });
        if (valid) {
          assert.doesNotThrow(() => engineConfigFromEnv(env), `${name} control-free value must remain usable`);
        } else {
          assert.throws(() => engineConfigFromEnv(env), new RegExp(`invalid ${name}`));
        }
      },
    ),
    { seed: SEED + 1, numRuns: PROPERTY_RUNS },
  );

  assert.throws(
    () => engineConfigFromEnv(cliEngineEnv({ MEMBER_AGENT_MODEL: "x".repeat(4097) })),
    /invalid MEMBER_AGENT_MODEL/,
  );
  assert.throws(
    () => engineConfigFromEnv({
      MEMBER_AGENT_KIND: "openai-compatible",
      MEMBER_AGENT_BASE_URL: "https://api.example",
      MEMBER_AGENT_API_KEY: `k${"x".repeat(4096)}`,
      MEMBER_AGENT_MODEL: "model",
    }),
    /invalid MEMBER_AGENT_API_KEY/,
  );
});

test("wave150d property: bwrap 目录清单拒绝相对、空白、控制字符与超量条目", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.array(fc.constantFrom("/a", "/opt/toolchain", "relative/path", "", "/ctrl\n"), { minLength: 1, maxLength: 34 }),
      (entries) => {
        const raw = entries.join(path.delimiter);
        const valid = entries.length <= 32 && entries.every((entry) => path.isAbsolute(entry)) && !CONTROL_RE.test(raw);
        const env = cliEngineEnv({ MEMBER_AGENT_BWRAP_RO: raw });
        if (valid) {
          const config = engineConfigFromEnv(env);
          assert.deepEqual(config?.kind === "claude-code" ? config.bwrapRoDirs : undefined, entries);
        } else {
          assert.throws(() => engineConfigFromEnv(env), /invalid MEMBER_AGENT_BWRAP_RO/);
        }
      },
    ),
    { seed: SEED + 2, numRuns: PROPERTY_RUNS },
  );
});

// ---------- 个人代理探测单点故障隔离 ----------

test("wave150d property: 任一个人代理探针抛错都只降级该项，不拖垮整张目录", async () => {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get("openclaw");
  assert.ok(spec);
  const thrown = await detectOnePersonalAgent(spec, {
    findOnPath: async () => "/opt/openclaw",
    readVersion: async () => { throw new Error("probe exploded"); },
    exists: async () => true,
  });
  assert.equal(thrown.probeState, "failed");
  assert.equal(thrown.version, undefined);

  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 0, max: 3 }),
      binaryText(8, 24).map((text) => `ZZLEAK${text}ZZ`),
      async (which, message) => {
        const deps: PersonalAgentDetectDeps = {
          platform: "linux",
          async findOnPath(binary) {
            if (which === 0 && binary === "openclaw") throw new Error(message);
            return binary === "openclaw" ? "/fake/bin/openclaw" : null;
          },
          async exists() {
            if (which === 1 || which === 2) throw new Error(message);
            return false;
          },
          async readVersion() {
            if (which === 3) throw new Error(message);
            return "openclaw 1.2.3";
          },
        };
        const one = await detectOnePersonalAgent(spec, deps);
        assert.equal(one.key, "openclaw");
        assert.equal(JSON.stringify(one).includes(message), false);
        if (which === 0) assert.equal(one.binaryName, null);
        else assert.equal(one.binaryName, "openclaw");
        if (which === 3) assert.equal(one.probeState, "failed");
        const all = await detectPersonalAgents(deps);
        assert.equal(all.length, PERSONAL_AGENT_SPECS.length);
        assert.equal(JSON.stringify(all).includes(message), false);
      },
    ),
    { seed: SEED + 3, numRuns: PROPERTY_RUNS },
  );
});

// ---------- 本地文件边界：安装产物、房间设置、助手配置 ----------

test("wave150d property: 安装产物只在尺寸上限内返回哈希，超限文件不得被读成元数据", async () => {
  await withTmp("mapr-wave150d-artifact-", async (dir) => {
    const explicitOversize = path.join(dir, "xmtp-member-0.9.9.tar.gz");
    await writeFile(explicitOversize, Buffer.alloc(32, 1));
    assert.equal(await resolveInstallArtifact(dir, { maxBytes: 16 }), null);
    await rm(explicitOversize, { force: true });

    const file = path.join(dir, "xmtp-member-1.2.3.tar.gz");
    await fc.assert(
      fc.asyncProperty(fc.integer({ min: 1, max: 64 }), fc.integer({ min: 1, max: 64 }), async (size, maxBytes) => {
        const bytes = Buffer.alloc(size, 0x61);
        await writeFile(file, bytes);
        const meta = await resolveInstallArtifact(dir, { maxBytes });
        if (size > maxBytes) {
          assert.equal(meta, null);
        } else {
          assert.ok(meta);
          assert.equal(meta.size, size);
          assert.equal(meta.sha256, createHash("sha256").update(bytes).digest("hex"));
        }
      }),
      { seed: SEED + 4, numRuns: PROPERTY_RUNS },
    );

    const target = path.join(dir, "artifact-target");
    await writeFile(target, "symlink target bytes");
    await symlink(target, path.join(dir, "xmtp-member-2.0.0.tar.gz"));
    const meta = await resolveInstallArtifact(dir, { maxBytes: 1024 });
    assert.equal(meta?.version, "1.2.3", "符号链接版本必须先跳过，再使用真实产物");
  });
});

test("wave150d property: 房间设置版本只接受有界普通 JSON，符号链接与超大文件回退 -1", async () => {
  await withTmp("mapr-wave150d-settings-", async (dir) => {
    const file = path.join(dir, "settings.json");
    await fc.assert(
      fc.asyncProperty(fc.integer({ min: -20, max: 2_147_483_670 }), async (version) => {
        await writeFile(file, JSON.stringify({ settings_version: version, settings_json: null }), { encoding: "utf8", mode: 0o600 });
        await chmod(file, 0o600);
        const expected = Number.isInteger(version) && version >= 0 && version <= 2_147_483_647 ? version : -1;
        assert.equal(await readRoomSettingsVersion(file), expected);
      }),
      { seed: SEED + 5, numRuns: PROPERTY_RUNS },
    );

    const target = path.join(dir, "target.json");
    const link = path.join(dir, "linked-settings.json");
    await writeFile(target, JSON.stringify({ settings_version: 9, settings_json: null }), "utf8");
    await symlink(target, link);
    assert.equal(await readRoomSettingsVersion(link), -1);

    const oversized = path.join(dir, "oversized.json");
    await writeFile(oversized, `${JSON.stringify({ settings_version: 8, settings_json: null })}${" ".repeat(64 * 1024)}`, "utf8");
    assert.equal(await readRoomSettingsVersion(oversized), -1);
  });
});

test("wave150d: 助手家目录 JSON 读取拒绝符号链接与超限文件，正常 JSON 仍可用", async () => {
  await withTmp("mapr-wave150d-agent-json-", async (home) => {
    const deps = defaultDetectDeps(home);
    assert.ok(deps.readJsonFile);
    const file = path.join(home, "agent.json");
    await writeFile(file, JSON.stringify({ ok: true, n: 1 }), "utf8");
    assert.deepEqual(await deps.readJsonFile("agent.json"), { ok: true, n: 1 });

    const link = path.join(home, "linked-agent.json");
    await symlink(file, link);
    assert.equal(await deps.readJsonFile("linked-agent.json"), null);

    const oversized = path.join(home, "oversized-agent.json");
    await writeFile(oversized, `{}${" ".repeat(1024 * 1024)}`, "utf8");
    assert.equal(await deps.readJsonFile("oversized-agent.json"), null);
  });
});

// ---------- Hub 房间 URL 与席位名单边界 ----------

function roomFetch(seen: string[]): typeof fetch {
  return (async (input: RequestInfo | URL) => {
    const url = String(input);
    seen.push(url);
    if (url.endsWith("/seat-peers")) return Response.json([]);
    return Response.json({ room: { id: "room-1", xmtp_group_id: "group-1" } });
  }) as typeof fetch;
}

test("wave150d: 分隔符形状的房间号只作为编码后的单一路径段发送", async () => {
  const seen: string[] = [];
  const input = {
    hubBaseUrl: "http://hub.test",
    hubRoomId: "room/../admin?x=1#frag",
    hubToken: "token",
    fetchImpl: roomFetch(seen),
  };
  assert.equal(await fetchHubGroupId(input), "group-1");
  assert.deepEqual(await fetchHubSeatPeers(input), []);
  const encoded = encodeURIComponent(input.hubRoomId);
  assert.equal(seen[0], `http://hub.test/api/v1/rooms/${encoded}`);
  assert.equal(seen[1], `http://hub.test/api/v1/rooms/${encoded}/seat-peers`);
});

test("wave150d property: 非法房间号先失败且不发起请求，合法房间号始终完整编码", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.oneof(
        binaryText(0, 140),
        unicodeText(0, 48),
        fc.constantFrom("room-1", "room/with/slash", "room?query=1", "room#frag", " room ", "room%20"),
      ),
      async (roomId) => {
        const seen: string[] = [];
        const input = { hubBaseUrl: "http://hub.test", hubRoomId: roomId, hubToken: "token", fetchImpl: roomFetch(seen) };
        const valid = roomId.length > 0 && roomId.length <= 128 && !CONTROL_RE.test(roomId) && !INVISIBLE_RE.test(roomId);
        if (!valid) {
          await assert.rejects(fetchHubGroupId(input), /invalid_hub_room_id/);
          await assert.rejects(fetchHubSeatPeers(input), /invalid_hub_room_id/);
          assert.equal(seen.length, 0);
          return;
        }
        assert.equal(await fetchHubGroupId(input), "group-1");
        assert.deepEqual(await fetchHubSeatPeers(input), []);
        const encoded = encodeURIComponent(roomId);
        assert.equal(seen[0], `http://hub.test/api/v1/rooms/${encoded}`);
        assert.equal(seen[1], `http://hub.test/api/v1/rooms/${encoded}/seat-peers`);
      },
    ),
    { seed: SEED + 6, numRuns: PROPERTY_RUNS },
  );
});

test("wave150d property: 席位显示名带控制字符时整份名单拒绝，合法名单仍有界", async () => {
  for (const bad of ["bad\nname", "bad\u001bname", "bad\u0085name", "bad\uD800name"]) {
    assert.throws(
      () => buildSeatPeerRoster([{ xmtp_address: PEER_ADDRESS, agent_display_name: bad }], OWNER_ADDRESS),
      /invalid_seat_peer_entry/,
    );
  }

  await fc.assert(
    fc.asyncProperty(binaryText(0, 180), (displayName) => {
      const peer = { xmtp_address: PEER_ADDRESS, agent_display_name: displayName };
      if (NAME_CONTROL_RE.test(displayName)) {
        assert.throws(() => buildSeatPeerRoster([peer], OWNER_ADDRESS), /invalid_seat_peer_entry/);
        return;
      }
      const roster = buildSeatPeerRoster([peer], OWNER_ADDRESS);
      const stored = roster.namesByAddress.get(PEER_ADDRESS) ?? "";
      assert.ok([...stored].length <= 128);
      assert.equal(NAME_CONTROL_RE.test(stored), false);
    }),
    { seed: SEED + 7, numRuns: PROPERTY_RUNS },
  );
});

// ---------- Hub 响应协议字段边界 ----------

function jsonFetch(payload: unknown): typeof fetch {
  return (async () => Response.json(payload)) as typeof fetch;
}

function hubClient(payload: unknown): HubClient {
  return createHubClient("https://hub.example", "helper-token", jsonFetch(payload));
}

test("wave150d property: 配对响应显示名控制字符、空值与超长款一律坏响应", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(0, 300), async (ownerDisplayName) => {
      const payload = {
        helper_id: "helper-1",
        helper_token: "helper-token",
        owner_user_id: "owner-1",
        owner_display_name: ownerDisplayName,
      };
      const client = hubClient(payload);
      const valid = ownerDisplayName.length > 0 && ownerDisplayName.length <= 256 && !CONTROL_RE.test(ownerDisplayName);
      if (valid) {
        const paired = await client.pair("mpc_code", "device", "linux");
        assert.equal(paired.owner_display_name, ownerDisplayName);
      } else {
        await assert.rejects(client.pair("mpc_code", "device", "linux"));
      }
    }),
    { seed: SEED + 8, numRuns: PROPERTY_RUNS },
  );
});

function validSeatGrantPayload() {
  return {
    seat_id: "seat-1",
    room_id: "room-1",
    room_name: "一号房",
    agent_user_id: "agent-user-1",
    agent_username: "agent-one",
    agent_token: "agent-token",
    xmtp_group_id: null,
    allowed_senders: [OWNER_ADDRESS],
  };
}

test("wave150d property: 席位授权响应任一关键字段带控制字符或形状越界都坏响应", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("seat_id", "room_id", "room_name", "agent_user_id", "agent_username", "agent_token", "xmtp_group_id", "allowed_senders"),
      binaryText(0, 20),
      async (field, noise) => {
        const payload: Record<string, unknown> = validSeatGrantPayload();
        const poisoned = `\u0000${noise}`;
        if (field === "allowed_senders") payload[field] = [poisoned];
        else payload[field] = poisoned;
        await assert.rejects(hubClient(payload).createSeat({
          via: "local",
          room_id: "room-1",
          agent_key: "claude-code",
          kind: "claude-code",
          display_name: "Claude Code",
          xmtp_address: OWNER_ADDRESS,
        }));
      },
    ),
    { seed: SEED + 9, numRuns: PROPERTY_RUNS },
  );

  const valid = await hubClient(validSeatGrantPayload()).createSeat({
    via: "local",
    room_id: "room-1",
    agent_key: "claude-code",
    kind: "claude-code",
    display_name: "Claude Code",
    xmtp_address: OWNER_ADDRESS,
  });
  assert.equal(valid.seat_id, "seat-1");

  for (const [field, value] of [
    ["room_name", "x".repeat(4097)],
    ["agent_token", "x".repeat(4097)],
    ["xmtp_group_id", "x".repeat(513)],
  ] as const) {
    const payload: Record<string, unknown> = validSeatGrantPayload();
    payload[field] = value;
    await assert.rejects(hubClient(payload).createSeat({
      via: "local",
      room_id: "room-1",
      agent_key: "claude-code",
      kind: "claude-code",
      display_name: "Claude Code",
      xmtp_address: OWNER_ADDRESS,
    }));
  }
});

test("wave150d property: 心跳响应的席位、游标、房间元数据畸形时整份心跳失效", async () => {
  const validHeartbeat = {
    revoked: false,
    seats_to_stop: [],
    seats_to_pause: [],
    revocation_cursor: "cursor-1",
    rooms: [{ id: "room-1", settings_version: 1, settings_json: null }],
  };
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 5 }), async (kind) => {
      const payload = JSON.parse(JSON.stringify(validHeartbeat)) as Record<string, any>;
      if (kind === 0) payload.seats_to_stop = ["bad id"];
      if (kind === 1) payload.seats_to_pause = ["seat\n"];
      if (kind === 2) payload.revocation_cursor = `cursor\u0000`;
      if (kind === 3) payload.revocation_cursor = "x".repeat(257);
      if (kind === 4) payload.rooms[0].id = "room\n";
      if (kind === 5) payload.rooms[0].settings_version = -1;
      await assert.rejects(hubClient(payload).heartbeat({ agents: [], seats: [] }));
    }),
    { seed: SEED + 10, numRuns: PROPERTY_RUNS },
  );
  const accepted = await hubClient(validHeartbeat).heartbeat({ agents: [], seats: [] });
  assert.equal(accepted.revoked, false);
});

// ---------- 入座请求输入边界 ----------

function boundaryDeps(sentinel: Error, calls: { createSeat: number }): HelperServerDeps {
  const hub = {
    async createSeat() {
      calls.createSeat += 1;
      throw sentinel;
    },
  } as unknown as HubClient;
  return {
    hub: () => hub,
    agents: async () => [{
      key: "claude-code",
      kind: "claude-code",
      displayName: "Claude Code",
      source: "detected",
      loginState: "likely-ready",
    }],
    store: {
      list: async () => [],
      get: async () => null,
      save: async () => {},
      remove: async () => {},
    },
    supervisor: {
      start: async () => {},
      stop: async () => {},
      stopAll: async () => {},
      views: async () => [],
    },
  } as unknown as HelperServerDeps;
}

test("wave150d property: 入座请求的 agent、room 与 ticket 控制字符/超长款在出网前拒绝", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("agent", "room", "ticket"),
      fc.constantFrom("safe", "control", "long", "raw"),
      binaryText(0, 24),
      async (field, mode, noise) => {
        const limit = field === "agent" ? 256 : field === "room" ? 128 : 4096;
        const safeValue = field === "agent" ? "claude-code" : `${field}-safe`;
        const value = mode === "safe" ? safeValue
          : mode === "control" ? `\u0000${noise}`
          : mode === "long" ? "x".repeat(limit + 1)
          : noise;
        const trimmed = value.trim();
        const valid = trimmed.length > 0 && trimmed.length <= limit && !HIDDEN_IDENTIFIER_RE.test(value);
        const sentinel = new Error("hub_boundary_reached");
        const calls = { createSeat: 0 };
        const body = field === "agent"
          ? { via: "local", room_id: "room-1", agent_key: value }
          : field === "room"
            ? { via: "local", room_id: value, agent_key: "claude-code" }
            : { via: "ticket", ticket: value, agent_key: "claude-code" };
        let error: unknown;
        try {
          await handleCreateSeat(boundaryDeps(sentinel, calls), body);
        } catch (err) {
          error = err;
        }
        assert.ok(error, "test double must always throw");
        if (!valid) {
          assert.ok(error instanceof HelperHttpError, `invalid ${field} must fail as a local HTTP boundary error`);
          assert.equal(error.status, 400);
          assert.equal(calls.createSeat, 0);
          return;
        }
        assert.equal(!(error instanceof HelperHttpError && error.status === 400), true, `valid ${field} must pass input validation`);
        if (field !== "agent") {
          assert.equal(error, sentinel);
          assert.equal(calls.createSeat, 1);
        }
      },
    ),
    { seed: SEED + 11, numRuns: PROPERTY_RUNS },
  );
});
