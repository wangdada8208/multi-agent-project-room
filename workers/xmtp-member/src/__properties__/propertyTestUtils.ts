import * as fc from "fast-check";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { encodeEnvelope, type DateRange, type FreeBusyPayload } from "../envelope.ts";
import { buildGrant, signActionResult, signGrant } from "../grant.ts";

export const PROPERTY_RUNS = 40;

export function propertySeed(offset: number): number {
  return 202611300 + offset;
}

export function unicodeText(minLength = 0, maxLength = 48) {
  return fc.string({ unit: "grapheme-composite", minLength, maxLength });
}

export function binaryText(minLength = 0, maxLength = 48) {
  return fc.string({ unit: "binary", minLength, maxLength });
}

export function stringOf(charArb: fc.Arbitrary<string>, constraints: { minLength?: number; maxLength?: number } = {}) {
  return fc.array(charArb, constraints).map((chars) => chars.join(""));
}

export function hexText(length: number) {
  return fc.uint8Array({ minLength: Math.ceil(length / 2), maxLength: Math.ceil(length / 2) }).map((bytes) => (
    [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("").slice(0, length)
  ));
}

export function ethAddress() {
  return hexText(40).map((hex) => `0x${hex}`);
}

export async function withTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

export async function flushMicrotasks(turns = 6): Promise<void> {
  for (let index = 0; index < turns; index += 1) {
    await new Promise<void>((resolve) => setImmediate(resolve));
  }
}

export const TEST_OWNER_ADDRESS = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
export const TEST_OWNER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";

export async function signedActionReceiptOutbox(input: {
  requestId: string;
  requester: string;
  scope?: string;
  params?: Record<string, unknown>;
  now: Date;
  status?: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
}): Promise<string> {
  const params = input.params ?? {};
  const constraints = { date_from: "", date_to: "" };
  const grant = buildGrant({
    owner: TEST_OWNER_ADDRESS,
    audience: input.requester,
    requestId: input.requestId,
    scope: input.scope ?? "gmail.send",
    constraints,
    payload: params,
    now: input.now,
  });
  const signature = await signGrant(grant, TEST_OWNER_KEY);
  const status = input.status ?? "executed";
  const resultSignature = await signActionResult({
    grant_id: grant.grant_id,
    request_id: input.requestId,
    params_hash: grant.payload_hash,
    status,
    receipt: input.receipt,
    summary: input.summary,
  }, TEST_OWNER_KEY);
  return encodeEnvelope({
    kind: "action_result",
    request_id: input.requestId,
    to: input.requester,
    grant,
    signature,
    params_hash: grant.payload_hash,
    status,
    receipt: input.receipt,
    summary: input.summary,
    result_signature: resultSignature,
  });
}

export async function signedDisclosureOutbox(input: {
  requestId: string;
  requester: string;
  constraints: DateRange;
  now: Date;
}): Promise<string> {
  const payload: FreeBusyPayload = {
    scope: "calendar.free_busy",
    date_from: input.constraints.date_from,
    date_to: input.constraints.date_to,
    busy: [],
  };
  const grant = buildGrant({
    owner: TEST_OWNER_ADDRESS,
    audience: input.requester,
    requestId: input.requestId,
    scope: "calendar.free_busy",
    constraints: input.constraints,
    payload,
    now: input.now,
  });
  const signature = await signGrant(grant, TEST_OWNER_KEY);
  return encodeEnvelope({
    kind: "disclosure",
    request_id: input.requestId,
    to: input.requester,
    grant,
    signature,
    payload,
  });
}
