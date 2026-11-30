import * as fc from "fast-check";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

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
