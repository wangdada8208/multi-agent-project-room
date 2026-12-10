import assert from "node:assert/strict";
import test from "node:test";
import {
  PointerBeaconReducer,
  buildPointerBeacon,
  decodePointerBeacon,
  encodePointerBeacon,
  type PointerBeacon,
} from "./pointerBeacon.ts";

const ME = "0x" + "1".repeat(40);
const OTHER = "0x" + "2".repeat(40);
const MSG = "msg-abc-123";
const SECRET_BODY = "这是不该出现正文 SECRET-BODY-9f8e";

test("pointer beacon：序列化不含正文样例与房名，仅指针字段", () => {
  const env = buildPointerBeacon({ kind: "reaction", messageId: MSG, glyph: "👍", convSeq: 7 }, {
    requestId: "req-beacon-1",
    to: ME,
  });
  const text = encodePointerBeacon(env);
  assert.equal(text.includes(SECRET_BODY), false);
  assert.equal(text.includes("SECRET-BODY"), false);
  const decoded = decodePointerBeacon(text);
  assert.deepEqual(decoded, {
    kind: "reaction",
    message_id: MSG,
    glyph: "👍",
    conv_seq: 7,
  });
});

test("pointer beacon：解码拒绝富载荷（正文/摘录/房名混入即整包丢弃）", () => {
  const polluted = JSON.stringify({
    kind: "reaction",
    request_id: "req-beacon-2",
    to: ME,
    message_id: MSG,
    glyph: "👍",
    conv_seq: 1,
    body: SECRET_BODY,
  });
  assert.equal(decodePointerBeacon(`MAPR1 ${polluted}`), null);
  const withRoomName = JSON.stringify({
    kind: "room_pin",
    request_id: "req-beacon-3",
    to: "*",
    message_id: MSG,
    conv_seq: 2,
    room_name: "一号房",
  });
  assert.equal(decodePointerBeacon(`MAPR1 ${withRoomName}`), null);
});

test("reducer：反应每人至多一枚，再按同枚取消", () => {
  const r = new PointerBeaconReducer(ME);
  assert.equal(r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "👍", conv_seq: 1 } }), "applied");
  assert.deepEqual(r.reactionsFor(MSG), [{ sender: OTHER, glyph: "👍" }]);
  // 换枚：覆盖为新枚，不叠加
  assert.equal(r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "❤️", conv_seq: 2 } }), "applied");
  assert.deepEqual(r.reactionsFor(MSG), [{ sender: OTHER, glyph: "❤️" }]);
  // 同枚再按：取消
  assert.equal(r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "❤️", conv_seq: 3 } }), "applied");
  assert.deepEqual(r.reactionsFor(MSG), []);
  // 自己发的也要归约（回声一致性）
  assert.equal(r.apply({ sender: ME, beacon: { kind: "reaction", message_id: MSG, glyph: "👀", conv_seq: 4 } }), "applied");
  assert.deepEqual(r.reactionsFor(MSG), [{ sender: ME, glyph: "👀" }]);
});

test("reducer：全房钉单槽位，新钉覆盖旧钉，unpin 清空", () => {
  const r = new PointerBeaconReducer(ME);
  r.apply({ sender: OTHER, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } });
  assert.equal(r.pinnedMessageId(), "m1");
  r.apply({ sender: ME, beacon: { kind: "room_pin", message_id: "m2", conv_seq: 2 } });
  assert.equal(r.pinnedMessageId(), "m2");
  r.apply({ sender: OTHER, beacon: { kind: "room_unpin", message_id: "m2", conv_seq: 3 } });
  assert.equal(r.pinnedMessageId(), null);
});

test("reducer：幂等重放（同 conv_seq 同 payload 短路、异 payload 拒绝）", () => {
  const r = new PointerBeaconReducer(ME);
  const beacon: PointerBeacon = { kind: "reaction", message_id: MSG, glyph: "👍", conv_seq: 5 };
  assert.equal(r.apply({ sender: OTHER, beacon }), "applied");
  const before = r.snapshot();
  assert.equal(r.apply({ sender: OTHER, beacon }), "duplicate");
  assert.deepEqual(r.snapshot(), before);
  // 同 seq 异 payload：冲突丢弃，保持已应用状态
  assert.equal(
    r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "❤️", conv_seq: 5 } }),
    "conflict",
  );
  assert.deepEqual(r.snapshot(), before);
  // 过期 seq（乱序迟到）：丢弃，不回滚新状态
  assert.equal(r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "👀", conv_seq: 4 } }), "stale");
  assert.deepEqual(r.snapshot(), before);
});

test("reducer：异房/未授权发送者丢弃（成员校验沿既有 senderPolicy 缝）", () => {
  const r = new PointerBeaconReducer(ME, { isMember: (sender) => sender === OTHER });
  assert.equal(
    r.apply({ sender: "0x" + "9".repeat(40), beacon: { kind: "room_pin", message_id: MSG, conv_seq: 1 } }),
    "not_member",
  );
  assert.equal(r.pinnedMessageId(), null);
  assert.equal(
    r.apply({ sender: OTHER, beacon: { kind: "room_pin", message_id: MSG, conv_seq: 1 } }),
    "applied",
  );
  assert.equal(r.pinnedMessageId(), MSG);
});

test("reducer：状态只存指针与发送者派生键，零正文", () => {
  const r = new PointerBeaconReducer(ME);
  r.apply({ sender: OTHER, beacon: { kind: "reaction", message_id: MSG, glyph: "👍", conv_seq: 1 } });
  const snap = JSON.stringify(r.snapshot());
  assert.equal(snap.includes(SECRET_BODY), false);
  assert.equal(snap.includes("body"), false);
});
