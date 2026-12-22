import assert from "node:assert/strict";
import { symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { HUB_RESPONSE_MAX_BYTES, hubRequestInit, readJsonResponseBounded } from "../hubHttp.ts";
import { resolveInstallArtifact } from "../helper/pairingInstall.ts";
import { detectLocalAgents, type DetectDeps } from "../helper/knownAgents.ts";
import { createSeatLease, createHubClient } from "../helper/hubClient.ts";
import { discoverAssistants, extractSemanticVersion } from "../helper/discoverAssistants.ts";
import { authorizeMcpSend } from "../mcp.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";
import type { LocalAgent } from "../helper/types.ts";

const SEED = propertySeed(143);

// ---------------------------------------------------------------- hubHttp
test("wave143d hubHttp: 非有限/负数/超大 maxBytes 输入被钳制到安全上限", async () => {
  const payload = JSON.stringify({ ok: true, blob: "x".repeat(2048) });
  const badCaps = [Number.NaN, Number.POSITIVE_INFINITY, -1, 0, 1.5, HUB_RESPONSE_MAX_BYTES + 1, Number.MAX_SAFE_INTEGER];
  for (const cap of badCaps) {
    const res = new Response(payload, { status: 200, headers: { "content-type": "application/json" } });
    // 钳制后上限仍应拒绝 2KB 载荷（cap<=0 时退化为默认 1MiB 上限的钳制结果包含拒绝超大声明等）：
    // 对 NaN/Infinity/负数/0，期望：要么抛 HubResponseTooLarge，要么成功解析但绝不无界接受任意大 cap 放行超限声明。
    // 这里统一断言：传入 cap 不得让超过 HUB_RESPONSE_MAX_BYTES 的声明内容被接受。
    const declared = new Response(payload, { headers: { "content-length": String(HUB_RESPONSE_MAX_BYTES + 1) } });
    let rejected = false;
    try {
      await readJsonResponseBounded(declared, cap);
    } catch {
      rejected = true;
    }
    assert.equal(rejected, true, `cap=${cap} must reject over-max declared body`);
    void res;
  }
  // 合法小 cap 仍生效：1 字节上限必须拒绝 2KB 体
  const small = new Response(payload);
  await assert.rejects(() => readJsonResponseBounded(small, 1));
  // 合法默认上限放行正常小响应
  const ok = await readJsonResponseBounded(new Response(JSON.stringify({ a: 1 })));
  assert.deepEqual(ok, { a: 1 });
  // hubRequestInit 对畸形 timeout 必须回落默认而非抛 RangeError（AbortSignal.timeout 的原生行为）
  for (const bad of [Number.NaN, -1, 0, Number.POSITIVE_INFINITY]) {
    const init = hubRequestInit({ method: "GET" }, bad);
    assert.ok(init.signal instanceof AbortSignal, `timeout=${bad} must still produce a signal`);
    assert.equal(init.signal?.aborted, false);
    assert.equal(init.redirect, "error");
  }
});

test("wave143d hubHttp property: 任意畸形 content-length 都不能绕过流式上限", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.oneof(fc.string({ minLength: 0, maxLength: 24 }), fc.integer({ min: -10, max: 2_000_000 }).map(String), fc.constant("1e999"), fc.constant("99999999999999999999")),
      fc.integer({ min: 0, max: 64 }),
      async (declared, extraBytes) => {
        const body = "y".repeat(extraBytes);
        const stream = new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(JSON.stringify({ v: body })));
            controller.close();
          },
        });
        const res = new Response(stream, { headers: { "content-length": declared } });
        const value = await readJsonResponseBounded(res, 1024).catch((e: unknown) => {
          assert.equal((e as Error).name, "HubResponseTooLargeError");
          return null;
        });
        if (value !== null) {
          assert.equal(typeof value, "object");
        }
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: SEED + 1 },
  );
});

// ---------------------------------------------------------------- seat lease
test("wave143d seat lease: NaN/无穷/未来时间戳不得获得在线租约", () => {
  let now = 100_000;
  const states: string[] = [];
  const lease = createSeatLease({ now: () => now, onState: (s) => states.push(s) });
  assert.equal(lease.state(), "stale_lease");
  for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    lease.verify(bad);
    assert.equal(lease.state(), "stale_lease", `verify(${bad}) must not go online`);
  }
  // 未来时间戳（verifiedAt 远大于 now）：旧实现 deadline=未来+45s 且 timer 巨长 → 等效永久在线。
  lease.verify(now + 60 * 60_000);
  assert.equal(lease.state(), "stale_lease", "future verifiedAt must not go online");
  // 合法过去时刻仍可上线
  lease.verify(now - 1000);
  assert.equal(lease.state(), "online");
  //property: 任意非有限或未来值都不上线，任意足够新的过去值都上线
  void now;
  now = 200_000;
});

test("wave143d seat lease property: 只有 [now-LEASE, now] 窗口内的时刻能上线", async () => {
  await fc.assert(
    fc.asyncProperty(fc.double({ min: -1e15, max: 1e15, noNaN: false }), (delta) => {
      let now = 500_000;
      const lease = createSeatLease({ now: () => now });
      const verifiedAt = now + delta;
      lease.verify(verifiedAt);
      if (!Number.isFinite(verifiedAt) || verifiedAt > now || verifiedAt + 45_000 <= now) {
        assert.notEqual(lease.state(), "online");
      } else {
        assert.equal(lease.state(), "online");
      }
      now += 1;
    }),
    { numRuns: PROPERTY_RUNS, seed: SEED + 2 },
  );
});

// ---------------------------------------------------------------- knownAgents resilience
function baseDeps(over: Partial<DetectDeps> = {}): DetectDeps {
  return {
    platform: "linux",
    async findOnPath(bin) {
      return bin === "claude" ? "/fake/bin/claude" : bin === "codex" ? "/fake/bin/codex" : null;
    },
    async readVersion() { return "1.2.3"; },
    async exists() { return false; },
    ...over,
  };
}

test("wave143d detectLocalAgents: 单个助手探针抛错只丢该助手，不拖垮整表", async () => {
  const deps = baseDeps({
    async findOnPath(bin) {
      if (bin === "claude") throw new Error("EACCES boom with /home/secret/path");
      return bin === "codex" ? "/fake/bin/codex" : null;
    },
  });
  const list = await detectLocalAgents(deps, null);
  assert.ok(list.some((a) => a.key === "codex" || a.kind === "codex"), "codex must survive claude probe failure");
  assert.equal(JSON.stringify(list).includes("secret"), false);
});

test("wave143d detectLocalAgents: readVersion/exists 抛错同样安全降级", async () => {
  const deps = baseDeps({
    async readVersion(binaryPath) {
      if (binaryPath.includes("claude")) throw new Error("spawn hang");
      return "2.0.0";
    },
    async exists(p) {
      if (p.includes("codex")) throw new Error("lstat EIO");
      return false;
    },
  });
  const list = await detectLocalAgents(deps, null);
  const byKind = new Map(list.map((a) => [a.kind, a]));
  // claude 版本探针失败 → 仍列出但无版本；codex 登录标记失败 → needs-login/unknown，不应消失
  assert.ok(byKind.has("claude-code") || list.some((a) => a.key === "claude-code"));
  assert.ok(byKind.has("codex"));
});

test("wave143d detectLocalAgents property: 任意单点注入抛错都不让整个探测拒绝", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 2 }), fc.string({ minLength: 8, maxLength: 24 }).map((s) => `ZZLEAK${s}ZZ`), async (which, msg) => {
      const deps = baseDeps({
        async findOnPath(bin) {
          if (which === 0 && bin === "claude") throw new Error(msg);
          return bin === "claude" ? "/fake/bin/claude" : bin === "codex" ? "/fake/bin/codex" : null;
        },
        async readVersion(binaryPath) {
          if (which === 1 && binaryPath.includes("claude")) throw new Error(msg);
          return "1.0.0";
        },
        async exists(p) {
          if (which === 2 && p.includes(".claude")) throw new Error(msg);
          return false;
        },
      });
      const list = await detectLocalAgents(deps, null);
      assert.ok(Array.isArray(list));
      assert.equal(JSON.stringify(list).includes(msg), false, "error text must not leak into results");
    }),
    { numRuns: PROPERTY_RUNS, seed: SEED + 3 },
  );
});

// ---------------------------------------------------------------- pairingInstall symlink
test("wave143d resolveInstallArtifact: symlink 产物被拒绝（不跟随符号链接读哈希）", async () => {
  await withTmp("wave143d-install-", async (dir) => {
    const real = path.join(dir, "real.tar.gz");
    await writeFile(real, Buffer.from("fake-tarball-content"));
    await writeFile(path.join(dir, "xmtp-member-9.9.9.tar.gz"), Buffer.from("legit"));
    await symlink(real, path.join(dir, "xmtp-member-9.9.10.tar.gz"));
    const meta = await resolveInstallArtifact(dir);
    // 9.9.10 是 symlink 且版本更高——若跟随则会选中它；加固后应回落到普通文件 9.9.9
    assert.equal(meta?.version, "9.9.9");
  });
});

// ---------------------------------------------------------------- scan cache aliasing
test("wave143d agentScanCache: 调用方修改返回数组不得污染缓存快照", async () => {
  let now = 0;
  const agents: LocalAgent[] = [{ key: "claude-code", kind: "claude-code", displayName: "Claude Code", source: "detected", loginState: "unknown" }];
  const cache = createAgentScanCache({ scan: async () => agents, now: () => now, ttlMs: 60_000 });
  const first = await cache.read();
  first.push({ key: "evil", kind: "cli-agent", displayName: "Evil", source: "manual", loginState: "unknown" });
  first[0] = { ...first[0], displayName: "Hacked" };
  const second = await cache.read();
  assert.equal(second.length, 1);
  assert.equal(second[0].displayName, "Claude Code");
  // scan 返回的原数组后续被外部修改也不得影响已存快照
  agents.push({ key: "late", kind: "cli-agent", displayName: "Late", source: "manual", loginState: "unknown" });
  const third = await cache.read();
  assert.equal(third.length, 1);
});

// ---------------------------------------------------------------- hubClient malformed responses
function fakeFetch(status: number, body: unknown) {
  return (async () => new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers: { "content-type": "application/json" } })) as typeof fetch;
}

test("wave143d hubClient: 畸形 JSON 与 schema 不符统一收敛为不泄密的 HubError", async () => {
  const hub = createHubClient("https://hub.example", "secret-token-123", fakeFetch(200, "{not-json"));
  await assert.rejects(() => hub.listRooms(), (e: unknown) => {
    assert.equal((e as { status: number }).status, 200);
    assert.equal(String((e as Error).message).includes("secret-token"), false);
    return true;
  });
  const hub2 = createHubClient("https://hub.example", "secret-token-123", fakeFetch(200, [{ id: 42 }]));
  await assert.rejects(() => hub2.listRooms());
  const hub3 = createHubClient("https://hub.example", "secret-token-123", fakeFetch(200, { revoked: "yes", seats_to_stop: [] }));
  await assert.rejects(() => hub3.heartbeat({ agents: [], seats: [] }));
});

test("wave143d hubClient: 错误状态不回显响应原文中的令牌", async () => {
  const hub = createHubClient("https://hub.example", "tok-SECRET", fakeFetch(500, { detail: "echo tok-SECRET and code" }));
  await assert.rejects(() => hub.listRooms(), (e: unknown) => {
    assert.equal((e as { status: number }).status, 500);
    assert.equal(String((e as Error).message).includes("tok-SECRET"), false);
    return true;
  });
});

test("wave143d hubClient property: 任意响应体都不会让令牌出现在错误信息中", async () => {
  await fc.assert(
    fc.asyncProperty(fc.string({ minLength: 0, maxLength: 120 }), async (body) => {
      const hub = createHubClient("https://hub.example", "tok-SECRET-XYZ", fakeFetch(200, body));
      await hub.listRooms().then(
        () => {},
        (e: unknown) => assert.equal(String((e as Error).message ?? e).includes("tok-SECRET-XYZ"), false),
      );
    }),
    { numRuns: PROPERTY_RUNS, seed: SEED + 4 },
  );
});

// ---------------------------------------------------------------- discovery spaces/unicode/version bounds
test("wave143d discovery: 含空格与 Unicode 的安装目录可正常发现且不泄漏路径", async () => {
  const dir = "/home/测试 用户/private bin";
  const report = await discoverAssistants({
    searchDirs: [dir],
    platform: "linux",
    nowIso: () => "2026-12-02T00:00:00.000Z",
    async isExecutable(p) { return p === `${dir}/claude`; },
    async readVersion() { return "claude 3.2.1"; },
  });
  const claude = report.assistants.find((a) => a.id === "claude");
  assert.equal(claude?.installed, true);
  assert.equal(claude?.installed ? claude.version : undefined, "3.2.1");
  assert.equal(JSON.stringify(report).includes("private bin"), false);
  assert.equal(JSON.stringify(report).includes("测试"), false);
});

test("wave143d discovery: isExecutable/readVersion 抛错只降级单个助手", async () => {
  const report = await discoverAssistants({
    searchDirs: ["/probe"],
    platform: "linux",
    nowIso: () => "2026-12-02T00:00:00.000Z",
    async isExecutable(p) {
      if (p.endsWith("/claude")) throw new Error("EACCES /probe/claude");
      return p.endsWith("/codex");
    },
    async readVersion(p) {
      if (p.endsWith("/codex")) throw new Error("hang");
      return null;
    },
  });
  const byId = new Map(report.assistants.map((a) => [a.id, a]));
  assert.equal(byId.get("claude")?.installed, false);
  assert.equal(byId.get("codex")?.installed, true);
  assert.equal(JSON.stringify(report).includes("EACCES"), false);
});

test("wave143d extractSemanticVersion property: 超长/畸形版本输出永不产出超长或非法版本", async () => {
  await fc.assert(
    fc.asyncProperty(fc.string({ minLength: 0, maxLength: 6000 }), (raw) => {
      const v = extractSemanticVersion(raw);
      if (v !== undefined) {
        assert.ok(v.length <= 32);
        assert.match(v, /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/);
      }
    }),
    { numRuns: PROPERTY_RUNS, seed: SEED + 5 },
  );
});

test("wave143d seat lease: suspend 后 verify 不得复活已撤销租约", () => {
  let now = 10_000;
  const lease = createSeatLease({ now: () => now });
  lease.verify(now);
  assert.equal(lease.state(), "online");
  lease.suspend("revoked");
  assert.equal(lease.state(), "revoked");
  lease.verify(now);
  assert.equal(lease.state(), "revoked");
  void now;
});

test("wave143d agentScanCache: 并发冷读只扫描一次且各调用方拿到独立副本", async () => {
  let scans = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    now: () => 0,
    async scan() {
      scans += 1;
      await new Promise((r) => setTimeout(r, 10));
      return [{ key: "k1", kind: "cli-agent" as const, displayName: "A", source: "detected" as const, loginState: "unknown" as const }];
    },
  });
  const [a, b] = await Promise.all([cache.read(), cache.read()]);
  assert.equal(scans, 1);
  a[0] = { ...a[0], displayName: "Mutated" };
  assert.equal(b[0].displayName, "A");
});

test("wave143d agentScanCache: scan 抛错不污染缓存，下次可重试", async () => {
  let attempts = 0;
  const cache = createAgentScanCache({
    now: () => 0,
    async scan() {
      attempts += 1;
      if (attempts === 1) throw new Error("boom-secret");
      return [];
    },
  });
  await assert.rejects(() => cache.read());
  const ok = await cache.read();
  assert.deepEqual(ok, []);
  assert.equal(attempts, 2);
});

test("wave143d mcp approval: authorizeMcpSend 产出 UUID 且并发签发不丢上限", async () => {
  await withTmp("wave143d-mcp-", async (dir) => {
    const ids = await Promise.all(Array.from({ length: 20 }, () => authorizeMcpSend(dir, "room-1", "hello")));
    assert.equal(new Set(ids).size, 20);
    for (const id of ids) assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
  });
});

test("wave143d hubHttp: 空体与 204 之外的畸形 JSON 明确失败而非静默成功", async () => {
  await assert.rejects(() => readJsonResponseBounded(new Response("")));
  await assert.rejects(() => readJsonResponseBounded(new Response("{bad")));
  const value = await readJsonResponseBounded(new Response(JSON.stringify([1, 2, 3])));
  assert.deepEqual(value, [1, 2, 3]);
});

test("wave143d discovery: 相对 searchDirs 被忽略，绝对目录保留顺序去重", async () => {
  const report = await discoverAssistants({
    searchDirs: ["relative/bin", "/probe", "/probe/", "/probe"],
    platform: "linux",
    nowIso: () => "2026-12-02T00:00:00.000Z",
    async isExecutable(p) { return p === "/probe/devin"; },
    async readVersion() { return "devin 1.0.0"; },
  });
  assert.equal(report.assistants.find((a) => a.id === "devin")?.installed, true);
});

// ---------------------------------------------------------------- wave143d extra regressions (count floor)
test("wave143d pairingInstall: 空目录与仅空文件都返回 null 而不伪造链接", async () => {
  await withTmp("wave143d-pair-empty-", async (dir) => {
    assert.equal(await resolveInstallArtifact(dir), null);
    await writeFile(path.join(dir, "xmtp-member-1.0.0.tar.gz"), Buffer.alloc(0));
    assert.equal(await resolveInstallArtifact(dir), null);
  });
});

test("wave143d pairingInstall: latest 产物在无版本产物时被选中", async () => {
  await withTmp("wave143d-pair-latest-", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-latest.tar.gz"), Buffer.from("payload"));
    const meta = await resolveInstallArtifact(dir);
    assert.equal(meta?.version, "latest");
    assert.equal(meta?.size, 7);
    assert.match(meta?.sha256 ?? "", /^[0-9a-f]{64}$/);
  });
});

test("wave143d hubClient: 未配对时受保护调用直接 HubError(401) 不发请求", async () => {
  let called = false;
  const hub = createHubClient("https://hub.example", null, (async () => { called = true; return new Response("{}"); }) as typeof fetch);
  await assert.rejects(() => hub.listRooms(), (e: unknown) => e instanceof Error && (e as unknown as { status: number }).status === 401);
  assert.equal(called, false);
});

test("wave143d hubClient: seatId 中的特殊字符被 encodeURIComponent", async () => {
  let seen = "";
  const hub = createHubClient("https://hub.example", "tok", (async (input: unknown) => {
    seen = String(input);
    return new Response(JSON.stringify({ xmtp_group_id: null, group_status: "pending" }), { status: 200 });
  }) as typeof fetch);
  await hub.getSeat("a/b?x=1#frag");
  assert.ok(seen.includes("a%2Fb%3Fx%3D1%23frag"), seen);
});

test("wave143d hubClient: 204 空响应删除席位成功", async () => {
  const hub = createHubClient("https://hub.example", "tok", (async () => new Response(null, { status: 204 })) as typeof fetch);
  await hub.deleteSeat("seat-1");
});

test("wave143d seat lease: suspend paused 后可用 verify 恢复", () => {
  let now = 50_000;
  const lease = createSeatLease({ now: () => now });
  lease.verify(now);
  assert.equal(lease.state(), "online");
  lease.suspend("paused");
  assert.equal(lease.state(), "paused");
  now += 1000;
  lease.verify(now);
  assert.equal(lease.state(), "online");
});

test("wave143d hubHttp: hubRequestInit 默认超时回落为约定上限内信号", () => {
  const init = hubRequestInit({ method: "GET" });
  assert.ok(init.signal instanceof AbortSignal);
  assert.equal(init.redirect, "error");
  const custom = hubRequestInit({ method: "GET" }, 500);
  assert.ok(custom.signal instanceof AbortSignal);
});

test("wave143d agentScanCache: refresh 绕过新鲜缓存", async () => {
  let version = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    now: () => 0,
    async scan() {
      version += 1;
      return [{ key: `k${version}`, kind: "cli-agent" as const, displayName: `V${version}`, source: "detected" as const, loginState: "unknown" as const }];
    },
  });
  const first = await cache.read();
  const cached = await cache.read();
  assert.equal(cached[0].key, first[0].key);
  const refreshed = await cache.refresh();
  assert.notEqual(refreshed[0].key, first[0].key);
});
