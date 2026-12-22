import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import {
  appendLedger,
  buildLedgerEntry,
  readLedger,
  verifyLedger,
} from "../ledger.ts";
import { ethAddress, hexText, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SIGNER_KEYS = [
  `0x${"21".repeat(32)}`,
  `0x${"22".repeat(32)}`,
  `0x${"23".repeat(32)}`,
] as const;

const ledgerEntryArb = fc.record({
  kind: fc.constantFrom(
    "sender_dropped",
    "request_sent",
    "request_denied",
    "request_queued",
    "consent_approved",
    "consent_denied",
    "consent_expired",
    "send_failed",
    "disclosure_stored",
    "disclosure_rejected",
    "denial_received",
    "pending_received",
    "task_sent",
    "verdict_sent",
    "task_escalated",
    "member_revoked_received",
    "auto_approved",
    "auto_approve_failed",
    "action_queued",
    "action_finished",
    "action_tampered",
    "action_result_received",
    "action_result_rejected",
    "receipt_resent",
    "recovered_uncertain",
    "unmatched_response",
  ),
  requestId: fc.option(unicodeText(0, 24), { nil: null }),
  peer: fc.option(ethAddress(), { nil: null }),
  sender: fc.option(ethAddress(), { nil: null }),
  scope: fc.option(fc.constantFrom("task.run", "gmail.send", "calendar.free_busy"), { nil: null }),
  reason: fc.option(unicodeText(0, 32), { nil: null }),
  payloadHash: fc.option(hexText(64), { nil: null }),
});

const ledgerCaseArb = fc.integer({ min: 3, max: 6 }).chain((maxEntries) => fc.record({
  maxEntries: fc.constant(maxEntries),
  keepEntries: fc.integer({ min: 1, max: maxEntries - 1 }),
  signerIndex: fc.integer({ min: 0, max: SIGNER_KEYS.length - 1 }),
  entries: fc.array(ledgerEntryArb, { minLength: 2 * maxEntries + 2, maxLength: 2 * maxEntries + 5 }),
  burstWidths: fc.array(fc.integer({ min: 1, max: 3 }), { minLength: 2 * maxEntries + 2, maxLength: 2 * maxEntries + 5 }),
  mutationOffset: fc.integer({ min: 0, max: 4096 }),
  mutationDelta: fc.integer({ min: 1, max: 9 }),
}));

type LedgerBaseLine = {
  ledger_base: {
    version: number;
    seq: number;
    entry_hash: string;
    signer: string;
    signature: string;
  };
};

function cloneJson<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}

function mutableClone(value: unknown): Record<string, unknown> {
  assert.ok(value !== null && typeof value === "object" && !Array.isArray(value));
  return JSON.parse(JSON.stringify(value));
}

function parseJsonLines(text: string): unknown[] {
  return text.split("\n").filter((line) => line.trim().length > 0).map((line) => JSON.parse(line));
}

function isLedgerBaseLine(value: unknown): value is LedgerBaseLine {
  if (value === null || typeof value !== "object" || !("ledger_base" in value)) return false;
  const base = Reflect.get(value, "ledger_base");
  if (base === null || typeof base !== "object") return false;
  const seq = Reflect.get(base, "seq");
  const entryHash = Reflect.get(base, "entry_hash");
  const signer = Reflect.get(base, "signer");
  const signature = Reflect.get(base, "signature");
  return Reflect.get(base, "version") === 1
    && typeof seq === "number"
    && typeof entryHash === "string"
    && typeof signer === "string"
    && typeof signature === "string";
}

function mutateHexDigit(value: string, offset: number, delta: number): string {
  const start = value.startsWith("0x") ? 2 : 0;
  const length = value.length - start;
  assert.ok(length > 0);
  const position = start + (offset % length);
  const digit = Number.parseInt(value[position], 16);
  assert.ok(Number.isInteger(digit), `not a hex digit in ${value}`);
  const replacement = (digit + (delta % 15) + 1) % 16;
  const mutated = `${value.slice(0, position)}${replacement.toString(16)}${value.slice(position + 1)}`;
  assert.notEqual(mutated, value);
  return mutated;
}

function mutateDecimalDigit(value: number, offset: number, delta: number): number {
  const chars = String(value).split("");
  const position = offset % chars.length;
  const digit = Number.parseInt(chars[position], 10);
  assert.ok(Number.isInteger(digit));
  chars[position] = String((digit + delta) % 10);
  const mutated = Number.parseInt(chars.join(""), 10);
  assert.notEqual(mutated, value);
  return mutated;
}

function signerAddress(index: number): string {
  return privateKeyToAccount(SIGNER_KEYS[index]).address.toLowerCase();
}

async function writeVariant(dir: string, name: string, lines: unknown[]): Promise<string> {
  const file = path.join(dir, `${name}.jsonl`);
  await writeFile(file, `${lines.map((line) => JSON.stringify(line)).join("\n")}\n`, "utf8");
  return file;
}

test("property: randomized signed ledger append bursts stay verified, bounded, and reject one-byte tampering", async () => {
  await fc.assert(
    fc.asyncProperty(ledgerCaseArb, async (input) => {
      await withTmp("mapr-pbt-ledger-", async (dir) => {
        const file = path.join(dir, "ledger.jsonl");
        const key = SIGNER_KEYS[input.signerIndex];
        const signer = signerAddress(input.signerIndex);
        const wrongSigner = signerAddress((input.signerIndex + 1) % SIGNER_KEYS.length);
        const options = {
          maxEntries: input.maxEntries,
          keepEntries: input.keepEntries,
          baseSignerKey: key,
        };

        let nextEntry = 0;
        let burst = 0;
        while (nextEntry < input.entries.length) {
          const width = input.burstWidths[burst % input.burstWidths.length];
          const chunk = input.entries.slice(nextEntry, nextEntry + width);
          await Promise.all(chunk.map((entry, offset) => appendLedger(file, buildLedgerEntry({
            now: new Date(Date.UTC(2026, 9, 1, 0, nextEntry + offset)),
            kind: entry.kind,
            requestId: entry.requestId,
            peer: entry.peer,
            sender: entry.sender,
            scope: entry.scope,
            reason: entry.reason,
            payloadHash: entry.payloadHash,
          }), options)));
          nextEntry += chunk.length;
          burst += 1;
          const retainedSoFar = await readLedger(file);
          assert.ok(retainedSoFar.length <= input.maxEntries,
            `retained ${retainedSoFar.length} entries above maxEntries=${input.maxEntries}`);
        }

        const retained = await readLedger(file);
        assert.ok(retained.length > 0);
        assert.ok(retained.length <= input.maxEntries);
        assert.equal(retained.at(-1)?.seq, input.entries.length);

        const verified = await verifyLedger(file, { baseSigner: signer });
        assert.equal(verified.ok, true, JSON.stringify(verified.issues));
        assert.equal(verified.head?.seq, input.entries.length);
        assert.equal(verified.chained_entries, retained.length);

        const originalText = await readFile(file, "utf8");
        const originalLines = parseJsonLines(originalText);
        assert.equal(originalLines.filter(isLedgerBaseLine).length, 1, "multiple compactions must leave exactly one signed base");

        const unauthenticated = await verifyLedger(file);
        assert.equal(unauthenticated.ok, false, "a compacted ledger must not authenticate without its expected signer");
        assert.ok(unauthenticated.issues.some((issue) => issue.code === "invalid_base"));
        const wrongExpected = await verifyLedger(file, { baseSigner: wrongSigner });
        assert.equal(wrongExpected.ok, false, "a compacted ledger must reject the wrong expected signer");
        assert.ok(wrongExpected.issues.some((issue) => issue.code === "invalid_base"));

        const mutationKinds = [
          "entry-hash",
          "prev-hash",
          "base-seq",
          "base-hash",
          "base-signer",
          "base-signature",
          "missing-signer",
          "wrong-signer",
        ] as const;

        for (const [variantIndex, kind] of mutationKinds.entries()) {
          const lines = parseJsonLines(originalText);
          const baseIndex = lines.findIndex((line) => isLedgerBaseLine(line));
          assert.notEqual(baseIndex, -1);
          const entryIndexes = lines.map((line, index) => ({ line, index }))
            .filter(({ line }) => !isLedgerBaseLine(line))
            .map(({ index }) => index);
          assert.ok(entryIndexes.length > 0);
          const entryIndex = entryIndexes[(input.mutationOffset + variantIndex) % entryIndexes.length];
          const offset = input.mutationOffset + variantIndex * 17;
          const delta = input.mutationDelta;

          if (kind === "entry-hash" || kind === "prev-hash") {
            const entry = mutableClone(lines[entryIndex]);
            if (kind === "prev-hash" && typeof entry.prev_hash === "string" && /^[0-9a-f]{64}$/.test(entry.prev_hash)) {
              entry.prev_hash = mutateHexDigit(entry.prev_hash, offset, delta);
            } else {
              if (typeof entry.entry_hash !== "string") throw new Error("ledger entry is missing entry_hash");
              entry.entry_hash = mutateHexDigit(entry.entry_hash, offset, delta);
            }
            lines[entryIndex] = entry;
          } else {
            const baseLine = lines[baseIndex];
            assert.ok(isLedgerBaseLine(baseLine));
            const copy = cloneJson(baseLine);
            if (kind === "base-seq") {
              copy.ledger_base.seq = mutateDecimalDigit(copy.ledger_base.seq, offset, delta);
            } else if (kind === "base-hash") {
              copy.ledger_base.entry_hash = mutateHexDigit(copy.ledger_base.entry_hash, offset, delta);
            } else if (kind === "base-signer") {
              copy.ledger_base.signer = mutateHexDigit(copy.ledger_base.signer, offset, delta);
            } else if (kind === "base-signature") {
              copy.ledger_base.signature = mutateHexDigit(copy.ledger_base.signature, offset, delta);
            } else if (kind === "missing-signer") {
              Reflect.deleteProperty(copy.ledger_base, "signer");
            } else {
              copy.ledger_base.signer = wrongSigner;
            }
            lines[baseIndex] = copy;
          }

          const variantFile = await writeVariant(dir, `tampered-${kind}`, lines);
          const tampered = await verifyLedger(variantFile, { baseSigner: signer });
          assert.equal(tampered.ok, false, `${kind} one-byte tamper was accepted: ${JSON.stringify(tampered)}`);
          assert.ok(tampered.issues.length > 0);
          if (kind === "wrong-signer") {
            const verifiedAsWrong = await verifyLedger(variantFile, { baseSigner: wrongSigner });
            assert.equal(verifiedAsWrong.ok, false, "a replayed base signature must not follow a substituted signer");
          }
        }
      });
    }),
    { seed: propertySeed(170), numRuns: 24 },
  );
});

test("property: keepEntries equal to maxEntries is rejected before it can silently exceed the ledger bound", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 5 }),
      fc.integer({ min: 0, max: SIGNER_KEYS.length - 1 }),
      async (maxEntries, signerIndex) => {
        await withTmp("mapr-pbt-ledger-edge-", async (dir) => {
          const file = path.join(dir, "ledger.jsonl");
          await assert.rejects(
            appendLedger(file, buildLedgerEntry({
              now: new Date(Date.UTC(2026, 9, 1, 1, 0)),
              kind: "request_sent",
              requestId: "edge-0",
            }), {
              maxEntries,
              keepEntries: maxEntries,
              baseSignerKey: SIGNER_KEYS[signerIndex],
            }),
            /invalid_ledger_keep_entries/,
          );
          assert.deepEqual(await readLedger(file), []);
        });
      },
    ),
    { seed: propertySeed(171), numRuns: 10 },
  );
});
