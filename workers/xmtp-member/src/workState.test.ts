import assert from "node:assert/strict";
import test from "node:test";
import {
  completeWithWorkState,
  emitSeatWorkState,
  encodeSeatWorkStateIpc,
  parseSeatWorkStateIpc,
  parseSeatWorkstreamEventIpc,
  type SeatWorkStateIpcMessage,
} from "./workState.ts";

test("workState IPC：只编码类型标记与四态枚举，明文旁注不会进入解析结果", () => {
  const encoded = encodeSeatWorkStateIpc("needs_review");
  assert.deepEqual(encoded, {
    type: "mapr-seat-work-state",
    state: "needs_review",
    workstream: { kind: "assistant_finished" },
  });
  const withPlaintext = {
    ...encoded,
    message: "房间里的一句明文",
    path: "/home/user/private",
    error: "secret failure",
  };
  assert.equal(parseSeatWorkStateIpc(withPlaintext), "needs_review");
  assert.equal(parseSeatWorkStateIpc({ type: "mapr-seat-work-state", state: "房间里的一句明文" }), null);
  assert.equal(parseSeatWorkStateIpc({ type: "other", state: "working" }), null);
  assert.equal(parseSeatWorkStateIpc(null), null);
});

test("emitSeatWorkState：通道可用时只发结构化枚举，通道失败安静降级", () => {
  const sent: SeatWorkStateIpcMessage[] = [];
  emitSeatWorkState("blocked", (message) => sent.push(message));
  assert.deepEqual(sent, [{
    type: "mapr-seat-work-state",
    state: "blocked",
    workstream: { kind: "processing_failed" },
  }]);
  assert.doesNotThrow(() => emitSeatWorkState("working", () => {
    throw new Error("ipc closed");
  }));
  assert.doesNotThrow(() => emitSeatWorkState("idle", undefined));
});

test("workState IPC：工作流事件只取白名单 kind 与 artifact，明文旁注被丢弃", () => {
  const encoded = encodeSeatWorkStateIpc("working", {
    kind: "instruction_received",
    artifact: { kind: "checklist_item", id: "item-1", label: "私有文件名" },
  });
  assert.deepEqual(parseSeatWorkstreamEventIpc(encoded), {
    kind: "instruction_received",
    artifact: { kind: "checklist_item", id: "item-1" },
  });
  assert.equal(JSON.stringify(parseSeatWorkstreamEventIpc(encoded)).includes("私有文件名"), false);

  const legacy = { type: "mapr-seat-work-state", state: "needs_review", plaintext: "房间明文" };
  assert.deepEqual(parseSeatWorkstreamEventIpc(legacy), { kind: "assistant_finished" });
  assert.deepEqual(parseSeatWorkstreamEventIpc({ type: "mapr-seat-work-state", state: "blocked", workstream: { kind: "房间明文" } }), {
    kind: "processing_failed",
  });
  assert.equal(JSON.stringify(parseSeatWorkstreamEventIpc(legacy)).includes("房间明文"), false);
});

test("completeWithWorkState：开始执行为 working，异常为 blocked 且不带错误原文", async () => {
  const events: string[] = [];
  const secret = "CLI stderr secret /home/user/private";
  const wrapped = completeWithWorkState(async () => {
    throw new Error(secret);
  }, (state) => events.push(state));

  await assert.rejects(() => wrapped("房间指令明文"), new Error(secret));
  assert.deepEqual(events, ["working", "blocked"]);
  assert.equal(events.join(" ").includes(secret), false);
  assert.equal(events.join(" ").includes("房间指令明文"), false);
});

test("completeWithWorkState：成功执行先报告 working，完成状态交给实际发送成功的调用点", async () => {
  const events: string[] = [];
  const wrapped = completeWithWorkState(async () => "回复正文", (state) => events.push(state));
  assert.equal(await wrapped("prompt"), "回复正文");
  assert.deepEqual(events, ["working"]);
});
