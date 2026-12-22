import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import test, { type TestContext } from "node:test";
import * as fc from "fast-check";
import { memberAccess } from "../capabilities.ts";
import { consentCardView, maskSecretValue } from "../consentCardView.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { runCli } from "../cli.ts";
import { authorizeMcpSend, MCP_CONNECTION_FILE, startLocalMcp } from "../mcp.ts";
import { hashPayload } from "../grant.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { CONNECT_AUTHORIZE_HTML } from "../ownerConsoleHtml.ts";
import { RoomInbox } from "../roomInbox.ts";
import { createMemberShutdown, type MemberShutdownDeps } from "../runtime/process.ts";
import { buildSeatPeerRoster } from "../runtime/roomConnection.ts";
import { createStreamRestartSupervisor, streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { ethAddress, PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const NOW = new Date("2026-12-11T08:30:00.000Z");
const CONTROL_RE = /[\x00-\x1F\x7F]/;

function cardRecord(purpose: unknown, scope = "gmail.send") {
  return consentCardView(
    {
      request_id: "r-145d",
      requester: "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
      scope,
      kind: "action",
      status: "pending",
      purpose: purpose as never,
      created_at: "2026-12-11T08:00:00.000Z",
      expires_at: "2026-12-11T09:00:00.000Z",
    },
    NOW,
  );
}

// ---------- 同意卡用途脱敏 ----------

test("wave145d property: 用途内嵌裸地址时 purposeLabel 不漏地址与控制字符", () => {
  fc.assert(
    fc.property(ethAddress(), unicodeText(0, 12), (addr, noise) => {
      const view = cardRecord(`请把结果发到 ${addr} 给我${noise}\u0007\u001b[31m`);
      assert.equal(/0x[0-9a-fA-F]{40}/.test(view.purposeLabel), false, view.purposeLabel);
      assert.equal(CONTROL_RE.test(view.purposeLabel), false, JSON.stringify(view.purposeLabel));
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(145001) },
  );
});

test("wave145d property: 用途原文含 scope 时默认卡不出现 scope 原文", () => {
  const scope = fc
    .array(fc.constantFrom("bank", "transfer", "mail", "read", "write"), { minLength: 2, maxLength: 3 })
    .map((parts) => parts.join("."));
  fc.assert(
    fc.property(scope, (sc) => {
      const view = cardRecord(`这次想申请 ${sc} 的权限，麻烦了`, sc);
      assert.equal(view.purposeLabel.includes(sc), false, view.purposeLabel);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(145002) },
  );
});

test("wave145d property: 超长用途被截断到 280 字以内", () => {
  fc.assert(
    fc.property(unicodeText(281, 600), (purpose) => {
      const view = cardRecord(purpose);
      assert.ok(view.purposeLabel.length <= 280, String(view.purposeLabel.length));
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(145003) },
  );
});

test("wave145d: 非字符串或纯控制字符用途回落到「没写用途」", () => {
  assert.equal(cardRecord(42).purposeLabel, "（没写用途）");
  assert.equal(cardRecord(null).purposeLabel, "（没写用途）");
  assert.equal(cardRecord(" \u0000\u0007\u001b ").purposeLabel, "（没写用途）");
  assert.equal(cardRecord("代发周报").purposeLabel, "代发周报");
});

test("wave145d: maskSecretValue 对运行期非字符串输入不抛错并全掩码", () => {
  for (const bad of [null, undefined, 42, {}, []]) {
    assert.equal(maskSecretValue(bad as never), "••••••");
  }
});

test("wave145d: maskSecretValue 输出不含控制字符且长度注记为原文长度", () => {
  const secret = "\u0001\u0002abcdefghij\u001f";
  const masked = maskSecretValue(secret);
  assert.equal(CONTROL_RE.test(masked), false, JSON.stringify(masked));
  assert.ok(masked.includes("13 字符"), masked);
  assert.equal(masked.includes("abcdefghij"), false);
});

// ---------- 流重启监督器 ----------

test("wave145d: 非法 stableMs（NaN/负/零/无限/溢出）不得立刻重置失败计数", async () => {
  for (const stableMs of [Number.NaN, -5, 0, Number.POSITIVE_INFINITY, 2 ** 40]) {
    const supervisor = createStreamRestartSupervisor({
      start: async () => {},
      stop: async () => {},
      isStopped: () => false,
      baseDelayMs: 1,
      capDelayMs: 2,
      random: () => 0.5,
      stableMs,
    });
    await supervisor.noteStreamError();
    assert.equal(supervisor.failures(), 1, `stableMs=${stableMs}`);
    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.equal(supervisor.failures(), 1, `stableMs=${stableMs} 不得在 30ms 内被重置`);
    supervisor.stop();
  }
});

test("wave145d: 注入 sleep 立刻拒绝时仍等待既定退避时长才重启", async () => {
  let startedAt = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { startedAt = Date.now(); },
    stop: async () => {},
    isStopped: () => false,
    baseDelayMs: 60,
    capDelayMs: 60,
    random: () => 1,
    sleep: async () => { throw new Error("sleep_aborted"); },
  });
  const begin = Date.now();
  await supervisor.noteStreamError();
  assert.ok(startedAt - begin >= 40, `elapsed=${startedAt - begin}ms`);
  supervisor.stop();
});

test("wave145d: stop 同步抛错计作停止失败并延后重试，不逃逸拒绝", async () => {
  let stops = 0;
  let starts = 0;
  let reported = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { starts++; },
    stop: () => {
      stops++;
      if (stops === 1) throw new Error("sync_stop_failure");
      return Promise.resolve();
    },
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 2,
    random: () => 0.5,
    onStopFailure: () => { reported++; },
  });
  await assert.doesNotReject(supervisor.noteStreamError());
  assert.equal(stops, 2);
  assert.equal(starts, 1);
  assert.equal(reported, 1);
  supervisor.stop();
});

test("wave145d: 启动后停机清理中 stop 同步抛错且观察回调抛错均不逃逸", async () => {
  let stoppedFlag = false;
  let stops = 0;
  let reported = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { stoppedFlag = true; },
    stop: () => {
      stops++;
      if (stops === 2) throw new Error("sync_stop_failure");
      return Promise.resolve();
    },
    isStopped: () => stoppedFlag,
    baseDelayMs: 1,
    capDelayMs: 2,
    random: () => 0.5,
    onStopFailure: () => { reported++; throw new Error("observer_failure"); },
  });
  await assert.doesNotReject(supervisor.noteStreamError());
  assert.equal(reported, 1);
  supervisor.stop();
});

test("wave145d: random() 抛错时退避延迟回落到确定性抖动", () => {
  const delay = streamRestartDelayMs(3, () => { throw new Error("rng_down"); }, { baseDelayMs: 1000, capDelayMs: 30_000 });
  assert.equal(delay, 3000);
});

test("wave145d property: 任意随机源取值下退避延迟为有界正整数", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(0, 0.25, 0.5, 1, Number.NaN, Number.POSITIVE_INFINITY, -1, 2),
      fc.integer({ min: 1, max: 40 }),
      (raw, failure) => {
        const delay = streamRestartDelayMs(failure, () => raw, { baseDelayMs: 1000, capDelayMs: 30_000 });
        assert.ok(Number.isInteger(delay) && delay >= 1 && delay <= 30_000, String(delay));
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(145004) },
  );
});

test("wave145d: supervisor 已停机时 stream error 不触发启停", async () => {
  let stops = 0;
  let starts = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { starts++; },
    stop: async () => { stops++; },
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 2,
  });
  supervisor.stop();
  await supervisor.noteStreamError();
  assert.equal(stops, 0);
  assert.equal(starts, 0);
});

// ---------- 成员停机编排 ----------

function shutdownFakes(overrides: {
  triggerStop?: () => void;
  pollerStop?: () => void;
  streamStop?: () => void;
  consoleClose?: () => void;
  agentStopDelayMs?: number;
  shutdownTimeoutMs?: number;
}) {
  const flags = { agentStopped: false, mcpStopped: false, consoleClosed: false, stopping: false };
  const deps = {
    lease: {
      stopping: () => flags.stopping,
      markStopping: () => { flags.stopping = true; },
      approvals: [] as Promise<unknown>[],
      poller: () => ({ stop: overrides.pollerStop ?? (() => {}) }),
    },
    emitWorkState: () => {},
    triggerEngine: { stop: overrides.triggerStop ?? (() => {}) },
    consoleServer: {
      close: overrides.consoleClose ?? (() => { flags.consoleClosed = true; }),
      closeAllConnections: () => {},
    },
    agent: {
      stop: async () => {
        if (overrides.agentStopDelayMs) await new Promise((r) => setTimeout(r, overrides.agentStopDelayMs));
        flags.agentStopped = true;
      },
    },
    mcp: { stop: async () => { flags.mcpStopped = true; } },
    inbound: async () => {},
    streamRestarts: { stop: overrides.streamStop ?? (() => {}) },
    shutdownTimeoutMs: overrides.shutdownTimeoutMs,
  } as unknown as MemberShutdownDeps;
  return { deps, flags };
}

test("wave145d: triggerEngine.stop 与 poller.stop 同步抛错不阻断停机清理", async () => {
  const { deps, flags } = shutdownFakes({
    triggerStop: () => { throw new Error("trigger_down"); },
    pollerStop: () => { throw new Error("poller_down"); },
  });
  await createMemberShutdown(deps)();
  assert.equal(flags.agentStopped, true);
  assert.equal(flags.mcpStopped, true);
  assert.equal(flags.consoleClosed, true);
});

test("wave145d: streamRestarts.stop 与 consoleServer.close 同步抛错不阻断停机清理", async () => {
  const { deps, flags } = shutdownFakes({
    streamStop: () => { throw new Error("restart_down"); },
    consoleClose: () => { throw new Error("close_down"); },
  });
  await createMemberShutdown(deps)();
  assert.equal(flags.agentStopped, true);
  assert.equal(flags.mcpStopped, true);
});

test("wave145d: 巨大 shutdownTimeoutMs 不溢出计时器提前结束清理等待", async () => {
  const { deps, flags } = shutdownFakes({ agentStopDelayMs: 30, shutdownTimeoutMs: 2 ** 40 });
  await createMemberShutdown(deps)();
  assert.equal(flags.agentStopped, true, "清理在计时器溢出前完成时停机应等到完成");
});

test("wave145d: 重复调用停机仅首次执行清理", async () => {
  const { deps, flags } = shutdownFakes({});
  const stopTimers = createMemberShutdown(deps);
  await stopTimers();
  await stopTimers();
  assert.equal(flags.agentStopped, true);
  assert.equal(flags.mcpStopped, true);
});

// ---------- 席位名单构建 ----------

test("wave145d: buildSeatPeerRoster 拒绝形状损坏的地址字符串", () => {
  const self = "0x0000000000000000000000000000000000000001";
  for (const bad of ["not-an-address", "0x123", `0x${"a".repeat(41)}`, `0x${"g".repeat(40)}`, ""]) {
    assert.throws(
      () => buildSeatPeerRoster([{ xmtp_address: bad, agent_display_name: "Peer" }], self),
      /invalid_seat_peer_entry/,
      bad,
    );
  }
});

test("wave145d: buildSeatPeerRoster 大小写不敏感地排除本机地址", () => {
  const selfLower = "0x00000000000000000000000000000000000000ab";
  const roster = buildSeatPeerRoster(
    [
      { xmtp_address: selfLower, agent_display_name: "Me" },
      { xmtp_address: "0x00000000000000000000000000000000000000CD", agent_display_name: "Peer" },
    ],
    selfLower.toUpperCase().replace("0X", "0x"),
  );
  assert.equal(roster.addresses.has(selfLower), false);
  assert.deepEqual([...roster.addresses], ["0x00000000000000000000000000000000000000cd"]);
});

test("wave145d: buildSeatPeerRoster 显示名按码点截断到 128", () => {
  const roster = buildSeatPeerRoster(
    [{ xmtp_address: `0x${"1".repeat(40)}`, agent_display_name: "😀".repeat(200) }],
    "0x0000000000000000000000000000000000000001",
  );
  const stored = roster.namesByAddress.get(`0x${"1".repeat(40)}`) ?? "";
  assert.equal([...stored].length, 128);
  assert.equal([...(roster.displayNames[0] ?? "")].length, 128);
});

// ---------- 控制台参数预览脱敏 ----------

async function fetchStatePreview(t: TestContext, requestId: string, params: Record<string, unknown>) {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave145d-console-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  await queue.add({
    request_id: requestId,
    requester: "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
    conversation_id: "g1",
    scope: "custom.action",
    purpose: "wave145d preview",
    constraints: { date_from: "", date_to: "" },
    created_at: new Date().toISOString(),
    kind: "action",
    params,
    params_hash: hashPayload(params),
  });
  const server = createOwnerConsoleServer({
    selfAddress: "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
    queue,
    readLedger: async () => [],
    readInbox: async () => [],
    readOwnerNotes: async () => [],
    approve: async () => ({ ok: true }),
    deny: async () => ({ ok: true }),
    sendRequest: async () => ({ ok: true }),
  });
  t.after(() => server.close());
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  const res = await fetch(`${base}/api/state`);
  const text = await res.text();
  const state = JSON.parse(text) as any;
  const consent = (state.consents as any[]).find((c) => c.request_id === requestId);
  return { preview: consent.params_meta.preview as Record<string, string>, text };
}

test("wave145d: /api/state 对 passphrase/passwd/pwd/session/bearer/jwt/signature/密码 只给长度", async (t) => {
  const secrets: Record<string, string> = {
    passphrase: "passphrase-value-123456",
    passwd: "passwd-value-1234567",
    pwd: "pwd-value-123456789",
    session_id: "session-value-123456",
    bearer: "bearer-value-123456",
    jwt: "jwt-value-1234567890",
    signature: "signature-value-12345",
    密码: "cn-pass-value-1234567",
    note: "visible-note",
  };
  const { preview, text } = await fetchStatePreview(t, "act-145d-keys", { ...secrets });
  for (const [key, value] of Object.entries(secrets)) {
    if (key === "note") continue;
    assert.equal(preview[key], `[${value.length} 字符]`, key);
    assert.equal(text.includes(value), false, key);
  }
  assert.equal(preview.note, "visible-note");
});

test("wave145d: /api/state 参数预览剥离控制字符", async (t) => {
  const { preview } = await fetchStatePreview(t, "act-145d-ctrl", {
    note: "a\u0007b\u001b[31mc\nd",
  });
  assert.equal(CONTROL_RE.test(preview.note), false, JSON.stringify(preview.note));
});

test("wave145d: 敏感键数组参数预览只给项数不给元素原文", async (t) => {
  const { preview, text } = await fetchStatePreview(t, "act-145d-arr", {
    passphrase: ["array-secret-value-99"],
  });
  assert.equal(preview.passphrase, "[1 项]");
  assert.equal(text.includes("array-secret-value-99"), false);
});

// ---------- MCP 批量与正文控制字符 ----------

async function startTestMcp(t: TestContext, caps: string) {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave145d-mcp-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const audit: string[] = [];
  const sends: string[] = [];
  const service = await startLocalMcp({
    ...memberAccess(caps),
    stateDir: dir,
    connected: () => true,
    room: async () => ({ id: "room", name: "Room", inbox }),
    send: async (_roomId: string, text: string) => { sends.push(text); },
    audit: (reason: string) => { audit.push(reason); },
  });
  t.after(() => service.stop());
  const { url, token } = JSON.parse(await readFile(path.join(dir, MCP_CONNECTION_FILE), "utf8"));
  return { dir, url: url as string, headers: { Authorization: `Bearer ${token}` }, audit, sends };
}

async function postMcp(url: string, headers: Record<string, string>, body: unknown) {
  const res = await fetch(url, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json", Accept: "application/json, text/event-stream" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  return { status: res.status, data };
}

const statusCall = (id: number) => ({
  jsonrpc: "2.0", id, method: "tools/call", params: { name: "parlor_status", arguments: {} },
});

test("wave145d: 超大 JSON-RPC 批量在分发前整批拒绝", async (t) => {
  const { url, headers, audit } = await startTestMcp(t, "mcp");
  const batch = Array.from({ length: 33 }, (_, i) => statusCall(i + 1));
  const { status, data } = await postMcp(url, headers, batch);
  assert.equal(status, 200);
  assert.equal((data as any)?.error?.message, "invalid_tool_arguments", JSON.stringify(data));
  assert.ok(audit.includes("invalid_tool_arguments"));
});

test("wave145d: 两条消息的小批量仍正常分发", async (t) => {
  const { url, headers } = await startTestMcp(t, "mcp");
  const { status, data } = await postMcp(url, headers, [statusCall(1), statusCall(2)]);
  assert.equal(status, 200);
  assert.ok(Array.isArray(data), JSON.stringify(data).slice(0, 200));
  assert.ok((data as any[]).every((item) => item?.result !== undefined || item?.error === undefined));
});

test("wave145d: parlor_reply 正文含控制字符在预检层拒绝且不消费审批", async (t) => {
  const { url, headers, sends } = await startTestMcp(t, "mcp,send");
  const body = {
    jsonrpc: "2.0", id: 9, method: "tools/call",
    params: {
      name: "parlor_reply",
      arguments: { roomId: "room", text: "bad\u0007text", approval: crypto.randomUUID() },
    },
  };
  const { data } = await postMcp(url, headers, body);
  assert.equal((data as any)?.error?.message, "invalid_tool_arguments", JSON.stringify(data));
  assert.deepEqual(sends, []);
});

test("wave145d: authorizeMcpSend 拒绝含控制字符的正文", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave145d-approve-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  await assert.rejects(authorizeMcpSend(dir, "room", "bad\u0007text"));
});

test("wave145d: 单条未知工具仍按 -32601 闭合响应", async (t) => {
  const { url, headers } = await startTestMcp(t, "mcp");
  const { data } = await postMcp(url, headers, {
    jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "nope_tool", arguments: {} },
  });
  assert.equal((data as any)?.error?.code, -32601);
  assert.equal((data as any)?.error?.message, "unknown_tool");
});

// ---------- CLI ----------

function withoutMaprJson<T>(fn: () => Promise<T>): Promise<T> {
  const old = process.env.MAPR_JSON;
  delete process.env.MAPR_JSON;
  return fn().finally(() => {
    if (old === undefined) delete process.env.MAPR_JSON;
    else process.env.MAPR_JSON = old;
  });
}

test("wave145d: 未知命令回显剥离 ESC 与换行控制字符", async () => {
  await withoutMaprJson(async () => {
    const stderr: string[] = [];
    const code = await runCli(["evil\u001b[31m\nboom"], { stdout: () => {}, stderr: (m) => stderr.push(m) });
    assert.equal(code, 1);
    const joined = stderr.join("");
    assert.equal(joined.includes("\u001b"), false);
    assert.equal(CONTROL_RE.test(joined.replaceAll("\n", "")), false, JSON.stringify(joined));
  });
});

test("wave145d: --__proto__ 旗标按未知旗标拒绝且不污染原型", async () => {
  await withoutMaprJson(async () => {
    const stderr: string[] = [];
    const code = await runCli(
      ["consents", "--__proto__=polluted", "--json"],
      { stdout: () => {}, stderr: (m) => stderr.push(m) },
    );
    assert.equal(code, 1);
    assert.equal(JSON.parse(stderr.join("")).reason, "unknown_flag");
    assert.equal(({} as Record<string, unknown>).polluted, undefined);
  });
});

test("wave145d: 合法 consents --port 仍走端口校验", async () => {
  await withoutMaprJson(async () => {
    const stderr: string[] = [];
    const code = await runCli(
      ["consents", "--json", "--port", "notaport"],
      { stdout: () => {}, stderr: (m) => stderr.push(m) },
    );
    assert.equal(code, 1);
    assert.equal(JSON.parse(stderr.join("")).reason, "invalid_owner_port");
  });
});

// ---------- Connect 授权页 ----------

test("wave145d: Connect 授权页跳转前校验 redirect_url 协议且保留精确 origin 投递", () => {
  const guardAt = CONNECT_AUTHORIZE_HTML.indexOf("new URL(data.redirect_url).protocol");
  const navigateAt = CONNECT_AUTHORIZE_HTML.indexOf("window.location.href = data.redirect_url");
  const postAt = CONNECT_AUTHORIZE_HTML.indexOf(
    'window.opener.postMessage({ type: "MAPR_CONNECT_RESPONSE", ...data }, new URL(redirectUri).origin);',
  );
  assert.ok(guardAt >= 0, "redirect_url 协议守卫存在");
  assert.ok(navigateAt > guardAt, "守卫必须在 location 跳转之前");
  assert.ok(postAt > guardAt, "守卫必须在 opener 投递之前");
});
