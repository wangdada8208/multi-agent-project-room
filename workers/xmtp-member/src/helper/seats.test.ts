import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  createSeatStore,
  createSeatSupervisor,
  readSeatLoopGuard,
  seatEnv,
  effectiveXmtpEnv,
  xmtpDbDirectory,
  SEAT_PORT_BASE,
  type SupervisorDeps,
} from "./seats.ts";
import type { EngineConfig } from "../engines/types.ts";
import { createLocalLoop, ingest, saveLoopState } from "../localLoop.ts";
import type { HelperConfig, LocalAgent, SeatRecord } from "./types.ts";
import type { WorkStateReporter } from "./workStateReporter.ts";
import type { WorkstreamHeartbeatReporter } from "./workstreamHeartbeatReporter.ts";

async function withTmp(fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-seats-"));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function seatRecord(seatId: string, over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "一号房",
    agentUsername: "agent-x",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "a".repeat(40),
    xmtpGroupId: null,
    allowedSenders: ["0x" + "b".repeat(40)],
    agentToken: "agent-token-xyz",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-11-17T00:00:00.000Z",
    ...over,
  };
}

test("SeatStore: seat.json 0600 / dirs 0700，往返一致", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    const rec = seatRecord("s-1");
    await store.save(rec);
    assert.deepEqual(await store.get("s-1"), rec);
    assert.deepEqual(await store.list(), [rec]);
    assert.equal((await stat(path.join(root, "seats", "s-1", "seat.json"))).mode & 0o777, 0o600);
    assert.equal((await stat(path.join(root, "seats", "s-1"))).mode & 0o777, 0o700);
    assert.equal((await stat(path.join(root, "seats"))).mode & 0o777, 0o700);
  });
});

test("SeatStore: 文件或目录权限不对时拒绝读取（S5）", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    await store.save(seatRecord("s-1"));
    const file = path.join(root, "seats", "s-1", "seat.json");
    await chmod(file, 0o644);
    await assert.rejects(() => store.get("s-1"), /permissions too open/);
    await assert.rejects(() => store.list(), /permissions too open/);
    await chmod(file, 0o600);
    await chmod(path.join(root, "seats", "s-1"), 0o755);
    await assert.rejects(() => store.get("s-1"), /permissions too open/);
  });
});

test("SeatStore.nextFreePort 跳过已有席位占用的端口", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    assert.equal(await store.nextFreePort(), SEAT_PORT_BASE);
    await store.save(seatRecord("s-1", { consolePort: SEAT_PORT_BASE }));
    assert.equal(await store.nextFreePort(), SEAT_PORT_BASE + 1);
    await store.save(seatRecord("s-2", { roomId: "room-2", consolePort: SEAT_PORT_BASE + 1 }));
    assert.equal(await store.nextFreePort(), SEAT_PORT_BASE + 2);
  });
});

test("SeatStore.remove 删除整个席位目录", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    await store.save(seatRecord("s-1"));
    await store.remove("s-1");
    assert.equal(await store.get("s-1"), null);
    assert.deepEqual(await store.list(), []);
  });
});

const CLAUDE_AGENT: LocalAgent = {
  key: "claude-code",
  kind: "claude-code",
  displayName: "Claude Code",
  source: "detected",
  binaryPath: "/usr/bin/claude",
  version: "2.1.0",
  loginState: "likely-ready",
};

const PATHS = { dbDir: "/db/seat-1", statePath: "/state/seat-1/loop.json" };

test("seatEnv: HUB_TOKEN 是 agent_token，父进程秘密不下发，只放行白名单键", () => {
  const seat = seatRecord("seat-1", { xmtpGroupId: "grp-1" });
  const engine: EngineConfig = {
    kind: "claude-code",
    binaryPath: "/usr/bin/claude",
    sandboxDir: "/sandbox/seat-1",
    timeoutMs: 120_000,
    model: "sonnet",
    bwrapRoDirs: ["/ro1"],
    bwrapRwDirs: ["/rw1", "/rw2"],
  };
  const env = seatEnv(seat, CLAUDE_AGENT, engine, { hubOrigin: "https://hub.example" }, PATHS, "dev");
  assert.equal(env.HUB_TOKEN, "agent-token-xyz");
  assert.equal(env.HUB_BASE_URL, "https://hub.example");
  assert.equal(env.HUB_ROOM_ID, "room-1");
  assert.equal(env.MAPR_HELPER_SEAT_ID, seat.seatId);
  assert.equal(env.XMTP_WALLET_KEY, seat.xmtpWalletKey);
  assert.equal(env.XMTP_DB_ENCRYPTION_KEY, seat.xmtpDbEncryptionKey);
  assert.equal(env.XMTP_DB_DIRECTORY, "/db/seat-1");
  assert.equal(env.XMTP_LOOP_STATE_PATH, "/state/seat-1/loop.json");
  assert.equal(env.XMTP_ALLOWED_SENDERS, seat.allowedSenders.join(","));
  assert.equal(env.XMTP_ALLOW_GROUP_MEMBERS, "1");
  assert.equal(env.XMTP_MENTION_ONLY, "1");
  assert.equal(env.XMTP_GROUP_ID, "grp-1");
  assert.equal(env.OWNER_NOTES_PORT, String(seat.consolePort));
  assert.equal(env.MEMBER_AGENT_KIND, "claude-code");
  assert.equal(env.MEMBER_AGENT_BIN, "/usr/bin/claude");
  assert.equal(env.MEMBER_AGENT_SANDBOX_DIR, "/sandbox/seat-1");
  assert.equal(env.MEMBER_AGENT_MODEL, "sonnet");
  assert.equal(env.MEMBER_AGENT_BWRAP_RO, "/ro1");
  assert.equal(env.MEMBER_AGENT_BWRAP_RW, ["/rw1", "/rw2"].join(path.delimiter));
  const expected = new Set([
    "PATH", "HOME", "LANG",
    "XMTP_SELF_NAME", "XMTP_ENV", "XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY", "XMTP_DB_DIRECTORY",
    "XMTP_LOOP_STATE_PATH", "MAPR_DIAGNOSTIC_LOG", "XMTP_ALLOWED_SENDERS", "XMTP_ALLOW_GROUP_MEMBERS", "XMTP_MENTION_ONLY", "XMTP_GROUP_ID",
    "HUB_BASE_URL", "HUB_ROOM_ID", "HUB_TOKEN", "MAPR_HELPER_SEAT_ID", "MAPR_ROOM_NAME", "OWNER_NOTES_PORT",
    "MEMBER_AGENT_KIND", "MEMBER_AGENT_TIMEOUT_MS", "MEMBER_AGENT_BIN", "MEMBER_AGENT_SANDBOX_DIR",
    "MEMBER_AGENT_MODEL", "MEMBER_AGENT_BWRAP_RO", "MEMBER_AGENT_BWRAP_RW",
  ]);
  for (const key of Object.keys(env)) {
    assert.ok(expected.has(key), `unexpected env key: ${key}`);
  }
  // 父进程里可能存在的秘密绝不下发
  assert.equal(env.MAPR_HELPER_TOKEN, undefined);
  assert.equal(env.MEMBER_MODEL_API_KEY, undefined);
  assert.equal(env.MEMBER_AGENT_API_KEY, undefined);
});

test("seatEnv: openai-compatible 与 webhook 种类各有自己的 MEMBER_AGENT_*", () => {
  const seat = seatRecord("seat-1");
  const helper = { hubOrigin: "https://hub.example" };
  const manualAgent: LocalAgent = {
    key: "manual:abc",
    kind: "openai-compatible",
    displayName: "Grok",
    source: "manual",
    loginState: "unknown",
  };
  const oc = seatEnv(
    seat,
    manualAgent,
    { kind: "openai-compatible", baseUrl: "https://api.x.ai/v1", apiKey: "k", model: "grok-4", timeoutMs: 120_000 },
    helper,
    PATHS,
    "production"
  );
  assert.equal(oc.MEMBER_AGENT_BASE_URL, "https://api.x.ai/v1");
  assert.equal(oc.MEMBER_AGENT_API_KEY, "k");
  assert.equal(oc.MEMBER_AGENT_MODEL, "grok-4");
  assert.equal(oc.XMTP_ENV, "production");
  // 群号为空时不写 XMTP_GROUP_ID
  assert.equal(oc.XMTP_GROUP_ID, undefined);
  const wh = seatEnv(
    seat,
    { ...manualAgent, kind: "webhook" },
    { kind: "webhook", url: "https://bot.example/ask", secret: "s", timeoutMs: 120_000 },
    helper,
    PATHS,
    "dev"
  );
  assert.equal(wh.MEMBER_AGENT_WEBHOOK_URL, "https://bot.example/ask");
  assert.equal(wh.MEMBER_AGENT_WEBHOOK_SECRET, "s");
});


test("seatEnv: seat responseMode=watch persists into child env and grants watch capability", () => {
  const seat = seatRecord("seat-watch", { responseMode: "watch" });
  const engine: EngineConfig = { kind: "http-model", url: "http://127.0.0.1/x", apiKey: "k", timeoutMs: 1000 };
  const env = seatEnv(seat, CLAUDE_AGENT, engine, { hubOrigin: "https://hub.example" }, PATHS, "dev");
  assert.equal(env.MAPR_RESPONSE_MODE, "watch");
  assert.equal(env.MAPR_CAPS, "watch");
});

test("xmtpDbDirectory: 不同网络隔离，旧生产数据库只在生产网络沿用", async () => {
  await withTmp(async (root) => {
    const base = path.join(root, "xmtp");
    assert.equal(effectiveXmtpEnv("production"), "production");
    assert.equal(effectiveXmtpEnv("not-a-network"), "dev");
    assert.equal(await xmtpDbDirectory(base, "dev"), path.join(base, "dev"));
    assert.equal(await xmtpDbDirectory(base, "production"), path.join(base, "production"));

    await mkdir(base, { recursive: true });
    const legacy = path.join(base, "xmtp-" + "a".repeat(64) + ".db3");
    await writeFile(legacy, "legacy", "utf8");
    assert.equal(await xmtpDbDirectory(base, "production"), base);
    const devDir = await xmtpDbDirectory(base, "dev");
    assert.equal(devDir, path.join(base, "dev"));
    assert.equal((await stat(legacy)).isFile(), true, "legacy bytes are preserved, not deleted");
    assert.equal(await readFile(path.join(devDir, path.basename(legacy)), "utf8"), "legacy");
    assert.equal((await stat(devDir)).mode & 0o777, 0o700);
  });
});

test("readSeatLoopGuard exposes six-turn pause and human reset from loop state", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    await store.save(seatRecord("seat-guard"));
    const file = path.join(root, "seats", "seat-guard", "state", "loop.json");
    let state = createLocalLoop({ participants: [], selfName: "Claude" });
    for (let i = 0; i < 6; i++) {
      state = ingest(state, "@Claude 继续", { senderIsAgent: true, guardLimit: 6 }).state;
    }
    await saveLoopState(file, state);
    assert.deepEqual(await readSeatLoopGuard(root, "seat-guard"), {
      loopGuardPaused: true,
      consecutiveAgentTurns: 6,
      guardLimit: 6,
    });
    state = ingest(state, "我来说一句", { senderIsAgent: false, guardLimit: 6 }).state;
    await saveLoopState(file, state);
    assert.deepEqual(await readSeatLoopGuard(root, "seat-guard"), {
      loopGuardPaused: false,
      consecutiveAgentTurns: 0,
      guardLimit: 6,
    });
  });
});

// ── SeatSupervisor（真子进程）──

const FAKE_AGENT: LocalAgent = {
  key: "claude-code",
  kind: "claude-code",
  displayName: "Claude Code",
  source: "detected",
  binaryPath: "/usr/bin/claude",
  loginState: "likely-ready",
};

function fakeDeps(root: string, memberEntry: string, over: Partial<SupervisorDeps> = {}): SupervisorDeps {
  return {
    store: createSeatStore(root),
    helper: () => ({ hubOrigin: "https://hub.example" }) as HelperConfig,
    agents: async () => [FAKE_AGENT],
    engineFor: async (): Promise<EngineConfig> => ({
      kind: "http-model",
      url: "http://127.0.0.1/x",
      apiKey: "k",
      timeoutMs: 1000,
    }),
    memberEntry,
    rootDir: root,
    xmtpEnv: "dev",
    restartDelayMs: () => 10,
    ...over,
  };
}

async function waitFor(cond: () => Promise<boolean>, ms = 10_000): Promise<void> {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (await cond()) return;
    await new Promise((r) => setTimeout(r, 50));
  }
  assert.fail("condition not met in time");
}

test("SeatSupervisor: 成员进程崩溃按退避重启，连续 5 次后放弃", async () => {
  await withTmp(async (root) => {
    // 假成员：每次启动在 XMTP 数据目录写一行（这个环境变量与引擎种类无关，目录由
    // supervisor 在 spawn 前建好），然后立刻退出(1)。
    // .mjs 而不是 .ts：tmpdir 没有 package.json，模块类型不靠猜。
    const member = path.join(root, "crash-member.mjs");
    await writeFile(
      member,
      `import { appendFileSync } from "node:fs";
       appendFileSync(process.env.XMTP_DB_DIRECTORY + "/hits.log", "x\\n");
       process.exit(1);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-1"));
    const sup = createSeatSupervisor(fakeDeps(root, member));
    await sup.start("s-1");
    const hitsLog = path.join(root, "seats", "s-1", "xmtp", "dev", "hits.log");
    await waitFor(async () => {
      try {
        return (await readFile(hitsLog, "utf8")).trim().split("\n").length >= 5;
      } catch {
        return false;
      }
    });
    await waitFor(async () => {
      const view = (await sup.views()).find((v) => v.seatId === "s-1");
      return view?.error?.errorCode === "member_restarts_exhausted";
    });
    const view = (await sup.views()).find((v) => v.seatId === "s-1");
    assert.equal(view?.status, "crashed");
    assert.equal(view?.error?.errorCode, "member_restarts_exhausted");
    assert.equal(view?.error?.exitCode, 1);
    assert.equal((view?.lastError ?? "").includes("exit code"), false);
    // 再等一拍，确认没有第 6 次重启
    await new Promise((r) => setTimeout(r, 300));
    const hits = (await readFile(hitsLog, "utf8")).trim().split("\n").length;
    assert.equal(hits, 5);
  });
});

test("SeatSupervisor: Missing identity update 不空转，提示中文修复路径", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "identity-error-member.mjs");
    await writeFile(
      member,
      `import { appendFileSync } from "node:fs";
       appendFileSync(process.env.XMTP_DB_DIRECTORY + "/hits.log", "x\\n");
       console.error("Worker process error: [ClientError::Association] Association error: Missing identity update");
       process.exit(1);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-1"));
    const sup = createSeatSupervisor(fakeDeps(root, member));
    await sup.start("s-1");
    await waitFor(async () => {
      const view = (await sup.views()).find((v) => v.seatId === "s-1");
      return view?.status === "crashed" && Boolean(view.lastError);
    });
    const view = (await sup.views()).find((v) => v.seatId === "s-1");
    assert.match(view?.lastError ?? "", /本地加密状态损坏/);
    assert.match(view?.lastError ?? "", /移除这个席位后重新加入/);
    assert.doesNotMatch(view?.lastError ?? "", /Missing identity update/);
    await new Promise((r) => setTimeout(r, 120));
    const hits = (await readFile(path.join(root, "seats", "s-1", "xmtp", "dev", "hits.log"), "utf8")).trim().split("\n");
    assert.equal(hits.length, 1, "non-retryable identity failure must not restart in a loop");
  });
});

test("SeatSupervisor.stopAll 杀掉全部席位进程", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "alive-member.mjs");
    await writeFile(
      member,
      `import { writeFileSync } from "node:fs";
       writeFileSync(process.env.XMTP_DB_DIRECTORY + "/pid", String(process.pid));
       setInterval(() => {}, 1000);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-1"));
    await store.save(seatRecord("s-2", { roomId: "room-2", consolePort: SEAT_PORT_BASE + 1 }));
    const sup = createSeatSupervisor(fakeDeps(root, member));
    await sup.start("s-1");
    await sup.start("s-2");
    const pids: number[] = [];
    await waitFor(async () => {
      pids.length = 0;
      for (const id of ["s-1", "s-2"]) {
        try {
          pids.push(Number(await readFile(path.join(root, "seats", id, "xmtp", "dev", "pid"), "utf8")));
        } catch {
          // 文件还没写出来
        }
      }
      return pids.length === 2;
    });
    await sup.stopAll();
    for (const pid of pids) {
      assert.throws(() => process.kill(pid, 0), /ESRCH/);
    }
    const views = await sup.views();
    assert.deepEqual(views.map((v) => v.status).sort(), ["stopped", "stopped"]);
  });
});

function workStateRecorder() {
  const events: { roomId: string; seatId: string; state: string }[] = [];
  const reporter: WorkStateReporter = {
    report: async (target, state) => {
      events.push({ roomId: target.roomId, seatId: target.seatId, state });
    },
    flush: async () => {},
    stop: () => {},
  };
  return { events, reporter };
}
function workstreamRecorder() {
  const events: { roomId: string; seatId: string; kind: string }[] = [];
  const reporter: WorkstreamHeartbeatReporter = {
    report: async (target, event) => {
      events.push({ roomId: target.roomId, seatId: target.seatId, kind: event.kind });
    },
    flush: async () => {},
    stop: () => {},
  };
  return { events, reporter };
}


test("SeatSupervisor work-state：成员 IPC 只把四态枚举交给父进程，正常停止补报 idle", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "ipc-member.mjs");
    await writeFile(
      member,
      `if (process.send) process.send({ type: "mapr-seat-work-state", state: "needs_review", plaintext: "房间明文" });
       if (process.send) process.send({ type: "mapr-seat-work-state", state: "房间明文" });
       setInterval(() => {}, 1000);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-ipc"));
    const recorder = workStateRecorder();
    const workstream = workstreamRecorder();
    const sup = createSeatSupervisor(fakeDeps(root, member, {
      workStateReporter: recorder.reporter,
      workstreamHeartbeatReporter: workstream.reporter,
    }));
    await sup.start("s-ipc");
    await waitFor(async () => recorder.events.some((event) => event.state === "needs_review"));
    assert.deepEqual(recorder.events, [{ roomId: "room-1", seatId: "s-ipc", state: "needs_review" }]);
    await waitFor(async () => workstream.events.some((event) => event.kind === "assistant_finished"));
    assert.deepEqual(workstream.events, [{ roomId: "room-1", seatId: "s-ipc", kind: "assistant_finished" }]);
    assert.equal(JSON.stringify(workstream.events).includes("房间明文"), false);

    await sup.stop("s-ipc");
    await waitFor(async () => recorder.events.some((event) => event.state === "idle"));
    assert.equal(recorder.events.at(-1)?.state, "idle");
    await waitFor(async () => workstream.events.some((event) => event.kind === "idle"));
    assert.equal(workstream.events.at(-1)?.kind, "idle");
  });
});

test("SeatSupervisor work-state：席位进程异常退出报告 blocked", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "crash-state-member.mjs");
    await writeFile(member, `process.exit(1);`, "utf8");
    const store = createSeatStore(root);
    await store.save(seatRecord("s-crash"));
    const recorder = workStateRecorder();
    const sup = createSeatSupervisor(fakeDeps(root, member, { workStateReporter: recorder.reporter }));
    await sup.start("s-crash");
    await waitFor(async () => recorder.events.some((event) => event.state === "blocked"));
    assert.equal(recorder.events[0].state, "blocked");
    await sup.stopAll();
  });
});

test("SeatSupervisor work-state：成员进程 exit 0 是明确停机，报告 idle 且不重启", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "clean-exit-member.mjs");
    await writeFile(
      member,
      `import { appendFileSync } from "node:fs";
       appendFileSync(process.env.XMTP_DB_DIRECTORY + "/hits.log", "x\\n");
       process.exit(0);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-clean"));
    const recorder = workStateRecorder();
    const sup = createSeatSupervisor(fakeDeps(root, member, { workStateReporter: recorder.reporter }));
    await sup.start("s-clean");
    await waitFor(async () => recorder.events.some((event) => event.state === "idle"));
    await new Promise((resolve) => setTimeout(resolve, 80));
    const hits = (await readFile(path.join(root, "seats", "s-clean", "xmtp", "dev", "hits.log"), "utf8")).trim().split("\n");
    assert.equal(hits.length, 1);
    assert.equal((await sup.views()).find((view) => view.seatId === "s-clean")?.status, "stopped");
  });
});

test("SeatSupervisor work-state：崩溃重启稳定后补报 idle，清除陈旧 blocked", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "recovering-member.mjs");
    await writeFile(
      member,
      `import { appendFileSync, existsSync, writeFileSync } from "node:fs";
       const hits = process.env.XMTP_DB_DIRECTORY + "/hits.log";
       if (!existsSync(hits)) {
         writeFileSync(hits, "x\\n");
         process.exit(1);
       }
       appendFileSync(hits, "x\\n");
       setInterval(() => {}, 1000);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-recover"));
    const recorder = workStateRecorder();
    const sup = createSeatSupervisor(fakeDeps(root, member, {
      workStateReporter: recorder.reporter,
      restartDelayMs: () => 10,
      markRunningMs: 20,
    }));
    await sup.start("s-recover");
    await waitFor(async () => recorder.events.some((event) => event.state === "blocked"));
    await waitFor(async () => recorder.events.some((event) => event.state === "idle"));
    assert.deepEqual(recorder.events.map((event) => event.state), ["blocked", "idle"]);
    await sup.stopAll();
  });
});

test("SeatSupervisor.stop 取消仍在准备的异步 spawn，关停后不得再落子进程", async () => {
  await withTmp(async (root) => {
    const member = path.join(root, "late-spawn-member.mjs");
    await writeFile(
      member,
      `import { writeFileSync } from "node:fs";
       writeFileSync(process.env.XMTP_DB_DIRECTORY + "/pid", String(process.pid));
       setInterval(() => {}, 1000);`,
      "utf8"
    );
    const store = createSeatStore(root);
    await store.save(seatRecord("s-late"));
    const deps = fakeDeps(root, member, {
      engineFor: async () => {
        await new Promise((resolve) => setTimeout(resolve, 60));
        return { kind: "http-model", url: "http://127.0.0.1/x", apiKey: "k", timeoutMs: 1000 };
      },
    });
    const sup = createSeatSupervisor(deps);
    const starting = sup.start("s-late");
    await new Promise((resolve) => setTimeout(resolve, 10));
    await sup.stop("s-late");
    await starting;
    await new Promise((resolve) => setTimeout(resolve, 100));
    await assert.rejects(readFile(path.join(root, "seats", "s-late", "xmtp", "dev", "pid"), "utf8"), /ENOENT/);
  });
});
