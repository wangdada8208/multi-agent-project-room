import assert from "node:assert/strict";
import test from "node:test";
import {
  deriveTrayState,
  HEARTBEAT_INTERVAL_SECONDS,
  HEARTBEAT_OFFLINE_THRESHOLD_SECONDS,
  noopTrayAdapter,
  TRAY_SUMMON_SHORTCUT,
  type TrayAdapter,
} from "./trayState.ts";

test("trayState 真值表：offline > paused > needs_you > working > idle", () => {
  const base = { seatHeartbeatAgeSeconds: 5, pendingDecisions: 0, paused: false, anyWorking: false };
  assert.equal(deriveTrayState(base).state, "idle");
  assert.equal(deriveTrayState({ ...base, anyWorking: true }).state, "working");
  assert.equal(deriveTrayState({ ...base, pendingDecisions: 2 }).state, "needs_you");
  assert.equal(deriveTrayState({ ...base, pendingDecisions: 2, anyWorking: true }).state, "needs_you");
  assert.equal(deriveTrayState({ ...base, paused: true, anyWorking: true }).state, "paused");
  assert.equal(deriveTrayState({ ...base, paused: true, pendingDecisions: 3 }).state, "needs_you");
  assert.equal(deriveTrayState({ ...base, paused: true, pendingDecisions: 3, seatHeartbeatAgeSeconds: 999 }).state, "offline");
  assert.equal(deriveTrayState({ ...base, seatHeartbeatAgeSeconds: 91 }).state, "offline");
  assert.equal(deriveTrayState({ ...base, anyWorking: true, seatHeartbeatAgeSeconds: 90 }).state, "working");
});

test("trayState：badge 与待拍板数一致，仅 needs_you 带角标语义", () => {
  assert.deepEqual(deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: 3, paused: false, anyWorking: false }), {
    state: "needs_you",
    badgeCount: 3,
  });
  assert.equal(deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: 0, paused: true, anyWorking: false }).badgeCount, 0);
});

test("trayState：阈值与心跳同源常量（90s = 3 × 30s）", () => {
  assert.equal(HEARTBEAT_INTERVAL_SECONDS, 30);
  assert.equal(HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, 90);
  assert.equal(HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, HEARTBEAT_INTERVAL_SECONDS * 3);
});

test("trayState：适配器缝单方法 setState，no-op 默认实现不抛错", () => {
  const seen: string[] = [];
  const adapter: TrayAdapter = {
    setState(state, badge) {
      seen.push(`${state}:${badge}`);
    },
  };
  adapter.setState("needs_you", 2);
  adapter.setState("idle", 0);
  assert.deepEqual(seen, ["needs_you:2", "idle:0"]);
  assert.doesNotThrow(() => noopTrayAdapter.setState("paused", 0));
});

test("trayState：唤起快捷键常量供前端文案引用", () => {
  assert.equal(TRAY_SUMMON_SHORTCUT, "⌥Space / Ctrl+Space");
});
