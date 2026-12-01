import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import {
  buildWorkstreamHeartbeat,
  containsHeartbeatSecretLikeText,
  WORKSTREAM_ARTIFACT_KINDS,
  WORKSTREAM_EVENT_KINDS,
  WORKSTREAM_PHASE_CODES,
  WORKSTREAM_WORK_STATES,
} from "../workstreamHeartbeat.ts";
import { PROPERTY_RUNS, binaryText, ethAddress, hexText, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const SAFE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;
const CONTROL_RE = /[\x00-\x1f\x7f-\x9f]/;
const eventKindArb = fc.constantFrom(...WORKSTREAM_EVENT_KINDS);
const artifactKindArb = fc.constantFrom(...WORKSTREAM_ARTIFACT_KINDS);

const plainCanaryArb = fc.oneof(unicodeText(0, 36), binaryText(0, 36)).map((noise) => `PLAIN_${noise}_CANARY`);
const secretCanaryArb = fc.oneof(
  hexText(24).map((token) => `sk-live-${token}`),
  hexText(24).map((token) => `Bearer ${token}`),
  ethAddress(),
  hexText(64).map((token) => `0x${token}`),
  hexText(18).map((token) => `mhp_${token}.${token}`),
  hexText(20).map((token) => `api_key=${token}`),
  hexText(20).map((token) => `cookie: session=${token}`),
  fc.constant(["-----BEGIN", "PRIVATE KEY-----"].join(" "))
);
const safeArtifactIdArb = hexText(12).map((id) => `art-${id}`);
const invalidArtifactIdArb = fc.oneof(secretCanaryArb, plainCanaryArb, fc.constant("bad id"), fc.constant("x".repeat(65)));

const artifactArb = fc.record({
  kind: fc.oneof(artifactKindArb, unicodeText(0, 12), binaryText(0, 12)),
  id: fc.oneof(safeArtifactIdArb, invalidArtifactIdArb),
  label: fc.oneof(plainCanaryArb, secretCanaryArb, unicodeText(0, 180), binaryText(0, 80)),
  note: fc.option(fc.oneof(plainCanaryArb, secretCanaryArb), { nil: undefined }),
});
const eventArb = fc.record({
  kind: eventKindArb,
  artifact: fc.option(artifactArb, { nil: undefined }),
  detail: fc.option(fc.oneof(plainCanaryArb, secretCanaryArb), { nil: undefined }),
  message: fc.option(fc.oneof(plainCanaryArb, secretCanaryArb), { nil: undefined }),
});

function assertPayloadContract(payload: NonNullable<ReturnType<typeof buildWorkstreamHeartbeat>>): void {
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
  assert.ok((WORKSTREAM_WORK_STATES as readonly string[]).includes(payload.work_state));
  assert.ok((WORKSTREAM_PHASE_CODES as readonly string[]).includes(payload.phase_code));
  for (const text of [payload.current_action, payload.next_step]) {
    assert.ok(text.length > 0);
    assert.ok([...text].length <= 120);
    assert.equal(CONTROL_RE.test(text), false);
    assert.equal(containsHeartbeatSecretLikeText(text), false);
  }
  assert.equal(payload.work_state === "blocked", payload.blocker_hint !== null);
  if (payload.blocker_hint !== null) {
    assert.ok([...payload.blocker_hint].length <= 120);
    assert.equal(CONTROL_RE.test(payload.blocker_hint), false);
    assert.equal(containsHeartbeatSecretLikeText(payload.blocker_hint), false);
  }
  if (payload.artifact_ref !== null) {
    assert.match(payload.artifact_ref.id, SAFE_ID_RE);
    assert.ok([...payload.artifact_ref.label].length <= 80);
    assert.equal(containsHeartbeatSecretLikeText(payload.artifact_ref.id), false);
    assert.equal(containsHeartbeatSecretLikeText(payload.artifact_ref.label), false);
  }
}

test("property: arbitrary plaintext, secrets, controls and wallet-like input never cross the heartbeat boundary", () => {
  fc.assert(
    fc.property(
      eventArb,
      fc.integer({ min: 1, max: 1_000_000 }),
      fc.integer({ min: 1, max: 1_000_000 }),
      (event, epoch, seq) => {
        const payload = buildWorkstreamHeartbeat({ seatId: "seat-prop", event, epoch, seq });
        assert.ok(payload);
        assertPayloadContract(payload);
        assert.equal(payload.epoch, epoch);
        assert.equal(payload.seq, seq);
        const wire = JSON.stringify(payload);
        const forbidden = [event.detail, event.message, event.artifact?.label, event.artifact?.note]
          .filter((value): value is string => typeof value === "string" && value.length > 0);
        if (event.artifact && typeof event.artifact.id === "string" && !SAFE_ID_RE.test(event.artifact.id)) {
          forbidden.push(event.artifact.id);
        }
        for (const sensitive of forbidden) {
          assert.equal(wire.includes(sensitive), false, `sensitive input leaked: ${sensitive}`);
        }
      }
    ),
    { seed: propertySeed(41), numRuns: PROPERTY_RUNS }
  );
});

test("property: unknown external input is either rejected or normalized to the exact backend schema", () => {
  fc.assert(
    fc.property(
      fc.anything(),
      fc.anything(),
      fc.anything(),
      fc.anything(),
      (seatId, event, epoch, seq) => {
        let payload: ReturnType<typeof buildWorkstreamHeartbeat>;
        try {
          payload = buildWorkstreamHeartbeat({ seatId, event, epoch, seq });
        } catch (error) {
          assert.fail(`builder must be total for external input: ${String(error)}`);
        }
        if (payload !== null) {
          assertPayloadContract(payload);
        }
      }
    ),
    { seed: propertySeed(42), numRuns: PROPERTY_RUNS }
  );
});
