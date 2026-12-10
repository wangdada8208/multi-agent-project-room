import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { PointerBeaconReducer, type PointerBeacon } from "../pointerBeacon.ts";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

const ME = "0x" + "0".repeat(40);
const SENDERS = ["0x" + "1".repeat(40), "0x" + "2".repeat(40), ME] as const;

/** 参考模型：按到达顺序应用「后写胜」语义（conv_seq 为发送者单流序号，同 seq 重复恒等）。 */
function reference(events: { sender: string; beacon: PointerBeacon }[]) {
  const reactions = new Map<string, Map<string, string>>();
  let pin: string | null = null;
  let pinSeq = 0;
  const lastSeq = new Map<string, number>();
  for (const { sender, beacon } of events) {
    const prev = lastSeq.get(sender);
    if (prev !== undefined && beacon.conv_seq <= prev) continue;
    lastSeq.set(sender, beacon.conv_seq);
    if (beacon.kind === "reaction" && beacon.glyph) {
      const bySender = reactions.get(beacon.message_id) ?? new Map<string, string>();
      if (bySender.get(sender) === beacon.glyph) bySender.delete(sender);
      else bySender.set(sender, beacon.glyph);
      reactions.set(beacon.message_id, bySender);
    } else if (beacon.kind === "room_pin") {
      if (beacon.conv_seq > pinSeq) {
        pin = beacon.message_id;
        pinSeq = beacon.conv_seq;
      }
    } else if (beacon.kind === "room_unpin") {
      if (beacon.conv_seq > pinSeq && pin === beacon.message_id) {
        pin = null;
        pinSeq = beacon.conv_seq;
      }
    }
  }
  return { reactions, pin };
}

test("pointer beacon 性质：随机事件序列归约与参考模型一致、重放幂等", () => {
  const beaconArb = fc.record({
    sender: fc.constantFrom(...SENDERS),
    kind: fc.constantFrom("reaction", "room_pin", "room_unpin") as fc.Arbitrary<PointerBeacon["kind"]>,
    messageId: fc.constantFrom("m1", "m2", "m3"),
    glyph: fc.constantFrom("👍", "👀", "❤️"),
    seq: fc.integer({ min: 1, max: 20 }),
  });
  fc.assert(
    fc.property(fc.array(beaconArb, { minLength: 0, maxLength: 30 }), (events) => {
      const r = new PointerBeaconReducer(ME);
      const applied: { sender: string; beacon: PointerBeacon }[] = [];
      for (const e of events) {
        const beacon: PointerBeacon =
          e.kind === "reaction"
            ? { kind: "reaction", message_id: e.messageId, glyph: e.glyph, conv_seq: e.seq }
            : e.kind === "room_pin"
              ? { kind: "room_pin", message_id: e.messageId, conv_seq: e.seq }
              : { kind: e.kind, message_id: e.messageId, conv_seq: e.seq };
        const outcome = r.apply({ sender: e.sender, beacon });
        if (outcome === "applied") applied.push({ sender: e.sender, beacon });
      }
      const expected = reference(applied);
      assert.equal(r.pinnedMessageId(), expected.pin);
      for (const m of ["m1", "m2", "m3"]) {
        const mine = r.reactionsFor(m).map((x) => `${x.sender}=${x.glyph}`).sort();
        const want = [...(expected.reactions.get(m) ?? new Map<string, string>())]
          .map(([s, g]) => `${s}=${g}`).sort();
        assert.deepEqual(mine, want);
      }
      // 重放全部已应用事件：归约结果不变
      const before = r.snapshot();
      for (const { sender, beacon } of applied) r.apply({ sender, beacon });
      assert.deepEqual(r.snapshot(), before);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13302) },
  );
});
