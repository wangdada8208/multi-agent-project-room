import * as fc from "fast-check";

export const PROPERTY_RUNS = 100;

export function unicodeText(minLength = 0, maxLength = 80) {
  return fc.string({ unit: "binary", minLength, maxLength });
}

export function printableUnicodeText(minLength = 0, maxLength = 40) {
  return fc.string({ unit: "grapheme-composite", minLength, maxLength });
}

export function ethAddress() {
  return fc.uint8Array({ minLength: 20, maxLength: 20 }).map((bytes) => (
    `0x${[...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")}`
  ));
}

export function isoDate() {
  return fc.integer({
    min: Date.parse("2025-01-01T00:00:00.000Z"),
    max: Date.parse("2027-12-31T23:59:59.999Z"),
  }).map((ms) => new Date(ms).toISOString());
}

export function memoryStorage() {
  const map = new Map<string, string>();
  return {
    map,
    get length() { return map.size; },
    key: (index: number) => [...map.keys()][index] ?? null,
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

export function propertySeed(offset: number) {
  return 202611300 + offset;
}
