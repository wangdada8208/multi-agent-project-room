import assert from "node:assert/strict";
import test from "node:test";
import {
  buildWorkstreamHeartbeat,
  containsHeartbeatSecretLikeText,
  normalizeHeartbeatText,
  parseWorkstreamEvent,
  sanitizeWorkstreamArtifactRef,
  WORKSTREAM_EVENT_KINDS,
  WORKSTREAM_PHASE_CODES,
  WORKSTREAM_WORK_STATES,
  workstreamHeartbeatFingerprint,
} from "./workstreamHeartbeat.ts";

test("workstreamHeartbeat：每个生命周期事件都映射到后端允许的状态与阶段", () => {
  for (const [index, kind] of WORKSTREAM_EVENT_KINDS.entries()) {
    const payload = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind }, epoch: 7, seq: index + 1 });
    assert.ok(payload, kind);
    assert.ok((WORKSTREAM_WORK_STATES as readonly string[]).includes(payload.work_state));
    assert.ok((WORKSTREAM_PHASE_CODES as readonly string[]).includes(payload.phase_code));
    assert.ok(payload.current_action.length > 0 && [...payload.current_action].length <= 120);
    assert.ok(payload.next_step.length > 0 && [...payload.next_step].length <= 120);
    assert.equal(payload.work_state === "blocked", payload.blocker_hint !== null);
    assert.deepEqual(Object.keys(payload), [
      "seat_id",
      "work_state",
      "phase_code",
      "current_action",
      "next_step",
      "blocker_hint",
      "artifact_ref",
      "epoch",
      "seq",
    ]);
  }
});

test("workstreamHeartbeat：关键节点使用普通人能看懂的中文白话", () => {
  const received = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "instruction_received" }, epoch: 1, seq: 1 });
  assert.equal(received?.phase_code, "analyzing");
  assert.equal(received?.current_action, "正在理解新指令");

  const waiting = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "owner_confirmation_needed" }, epoch: 1, seq: 2 });
  assert.equal(waiting?.work_state, "blocked");
  assert.equal(waiting?.phase_code, "blocked_input");
  assert.equal(waiting?.blocker_hint, "等待主人确认");

  const done = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "approval_execution_finished" }, epoch: 1, seq: 3 });
  assert.equal(done?.work_state, "review");
  assert.equal(done?.phase_code, "awaiting_review");
  assert.equal(done?.current_action, "已完成已确认的事项");
});

test("workstreamHeartbeat：seat、事件与排序值不合法时安静拒绝", () => {
  assert.equal(buildWorkstreamHeartbeat({ seatId: "bad seat", event: { kind: "idle" }, epoch: 1, seq: 1 }), null);
  assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "unknown" }, epoch: 1, seq: 1 }), null);
  assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: 0, seq: 1 }), null);
  assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: 1.5 }), null);
  assert.equal(parseWorkstreamEvent({ kind: "idle", message: "房间明文" })?.kind, "idle");
});

test("workstreamHeartbeat：文本归一会去掉控制字符、压缩空白并按后端上限截断", () => {
  const cleaned = normalizeHeartbeatText(`  第一行\n第二行\u0007\u200b  `);
  assert.equal(cleaned, "第一行 第二行");
  const long = normalizeHeartbeatText(` ${"很长".repeat(80)} `);
  assert.ok(long);
  assert.ok([...long].length <= 120);
  assert.equal(normalizeHeartbeatText("\u0000\u200b\t"), null);
  assert.equal(normalizeHeartbeatText(42), null);
});

test("workstreamHeartbeat：秘密、钱包地址、Bearer、Cookie 与私钥文本一律不通过", () => {
  const samples = [
    "sk-abcdefghijklmnop",
    "Bearer abcdefghijklmnop",
    "eyJabcdefghijk.eyJabcdefghijk.abcdefghijkl",
    "mhp_helper.part",
    "api_key=abcdefghijklmnop",
    "cookie: session=abcdefghijklmnop",
    ["-----BEGIN", "PRIVATE KEY-----"].join(" "),
    "0x" + "a".repeat(40),
    "0x" + "b".repeat(64),
    "https://user:pass@example.com/x",
    "Abcd1234".repeat(8),
  ];
  for (const sample of samples) {
    assert.equal(containsHeartbeatSecretLikeText(sample), true, sample);
    assert.equal(normalizeHeartbeatText(`前缀 ${sample} 后缀`), null, sample);
  }
});

test("workstreamHeartbeat：artifact 只接受安全标识符，标签固定为类别白话，不回显外部标签", () => {
  const artifact = sanitizeWorkstreamArtifactRef({
    kind: "checklist_item",
    id: "item-1",
    label: "房间里的私有文件名.txt",
  });
  assert.deepEqual(artifact, { kind: "checklist_item", id: "item-1", label: "验收清单条目" });
  assert.equal(JSON.stringify(artifact).includes("私有文件名"), false);

  for (const id of ["bad id", "0x" + "a".repeat(40), "sk-abcdefghijklmnop", "x".repeat(65)]) {
    assert.equal(sanitizeWorkstreamArtifactRef({ kind: "link_meta", id, label: "x" }), null, id);
  }
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "other", id: "item-1" }), null);
});

test("workstreamHeartbeat：artifact_ref 合法时进载荷，非法时省略而不是泄露", () => {
  const valid = buildWorkstreamHeartbeat({
    seatId: "seat-1",
    event: { kind: "assistant_finished", artifact: { kind: "encrypted_attachment", id: "att-1", label: "秘密附件名" } },
    epoch: 3,
    seq: 4,
  });
  assert.deepEqual(valid?.artifact_ref, { kind: "encrypted_attachment", id: "att-1", label: "加密附件" });
  assert.equal(JSON.stringify(valid).includes("秘密附件名"), false);

  const invalid = buildWorkstreamHeartbeat({
    seatId: "seat-1",
    event: { kind: "assistant_finished", artifact: { kind: "encrypted_attachment", id: "0x" + "c".repeat(40), label: "x" } },
    epoch: 3,
    seq: 5,
  });
  assert.equal(invalid?.artifact_ref, null);
});

test("workstreamHeartbeat：指纹不包含 epoch 和 seq，内容与后端折叠口径一致", () => {
  const first = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_started" }, epoch: 1, seq: 1 });
  const second = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_started" }, epoch: 2, seq: 9 });
  assert.ok(first);
  assert.ok(second);
  assert.equal(workstreamHeartbeatFingerprint(first), workstreamHeartbeatFingerprint(second));
  const changed = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_finished" }, epoch: 2, seq: 10 });
  assert.ok(changed);
  assert.notEqual(workstreamHeartbeatFingerprint(first), workstreamHeartbeatFingerprint(changed));
});
