import assert from "node:assert/strict";
import { utimes, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { startCloudSeatPolling } from "../helper/cloudSeat.ts";
import { appendLedger, buildLedgerEntry } from "../ledger.ts";
import { createLedgerCheckpointWriter, type LedgerCheckpointDeps } from "../runtime/maintenance.ts";
import { writeJsonSecure } from "../secureFile.ts";
import { propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

test("wave121d: stopping the cloud seat poller cannot be resurrected by a token callback already in flight", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("added", "pending"), async (groupStatus) => {
      let tokenCallbackEntered!: () => void;
      const entered = new Promise<void>((resolve) => { tokenCallbackEntered = resolve; });
      let releaseToken!: () => void;
      const tokenGate = new Promise<void>((resolve) => { releaseToken = resolve; });
      const states: string[] = [];
      const poller = startCloudSeatPolling({
        hubOrigin: "https://hub.example",
        seatId: "seat-wave121d",
        agentToken: "old-token",
        renewToken: true,
        intervalMs: 60_000,
        fetchImpl: async (input) => {
          const url = String(input);
          if (url.endsWith("/token")) return jsonResponse({ agent_token: "renewed-token" });
          return jsonResponse({
            seat_id: "seat-wave121d",
            group_status: groupStatus,
            paused_at: null,
            removed_at: null,
          });
        },
        onToken: async () => {
          tokenCallbackEntered();
          await tokenGate;
        },
        onState: (state) => states.push(state),
      });
      await entered;
      poller.stop();
      releaseToken();
      await poller.checkNow();
      assert.equal(states.includes("online"), false, `stopped poller resurrected: ${states.join(",")}`);
      poller.stop();
    }),
    { seed: propertySeed(12101), numRuns: 2 }
  );
});

test("wave121d: checkpoint upload cancellation follows the current seat authorization signal", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave121d-checkpoint-", async (dir) => {
        const walletKey = "0x" + "11".repeat(32);
        const ledgerPath = path.join(dir, "ledger.jsonl");
        await appendLedger(ledgerPath, buildLedgerEntry({
          now: new Date("2026-12-09T00:00:00.000Z"),
          kind: "request_sent",
          requestId: "wave121d-checkpoint",
        }), { baseSignerKey: walletKey });

        const lifetime = new AbortController();
        const seatAuthorization = new AbortController();
        const originalFetch = globalThis.fetch;
        let fetchStarted!: () => void;
        const started = new Promise<void>((resolve) => { fetchStarted = resolve; });
        globalThis.fetch = (async (_input, init) => {
          fetchStarted();
          return await new Promise<Response>((_resolve, reject) => {
            const signal = init?.signal;
            if (!signal) return;
            if (signal.aborted) {
              reject(new DOMException("aborted", "AbortError"));
              return;
            }
            signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
          });
        }) as typeof fetch;

        const oldSeatId = process.env.MAPR_SEAT_ID;
        process.env.MAPR_SEAT_ID = "seat-wave121d";
        const deps: LedgerCheckpointDeps & { authorizationSignal?: () => AbortSignal } = {
          ledgerPath,
          checkpointPath: path.join(dir, "ledger-checkpoint.json"),
          walletKey,
          selfAddress: "0x" + "a".repeat(40),
          hubRoomId: "room-1",
          activeGroupId: () => null,
          hubBaseUrl: "https://hub.example",
          currentHubToken: () => "hub-token",
          lifetimeSignal: lifetime.signal,
          authorizationSignal: () => seatAuthorization.signal,
        };
        const writer = createLedgerCheckpointWriter(deps);
        try {
          const pending = writer().then(
            () => "resolved",
            () => "rejected"
          );
          await started;
          seatAuthorization.abort();
          const outcome = await Promise.race([
            pending,
            new Promise<string>((resolve) => setTimeout(() => resolve("still-pending"), 80)),
          ]);
          assert.notEqual(outcome, "still-pending", "checkpoint upload outlived seat authorization cancellation");
        } finally {
          lifetime.abort();
          globalThis.fetch = originalFetch;
          if (oldSeatId === undefined) delete process.env.MAPR_SEAT_ID;
          else process.env.MAPR_SEAT_ID = oldSeatId;
        }
      });
    }),
    { seed: propertySeed(12102), numRuns: 1 }
  );
});


test("wave121d: stale secure-write temp files are reclaimed without touching fresh writer state", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave121d-secure-tmp-", async (dir) => {
        const file = path.join(dir, "state.json");
        const stale = path.join(dir, ".state.json.00000000-0000-4000-8000-000000000000.tmp");
        const fresh = path.join(dir, ".state.json.10000000-0000-4000-8000-000000000000.tmp");
        await writeFile(stale, "partial-stale", { mode: 0o600 });
        await writeFile(fresh, "partial-fresh", { mode: 0o600 });
        const old = new Date(Date.now() - 25 * 60 * 60 * 1000);
        await utimes(stale, old, old);
        await writeJsonSecure(file, { ok: true });
        const fs = await import("node:fs/promises");
        assert.equal(await fs.stat(stale).then(() => true, () => false), false, "stale temp file survived the next write");
        assert.equal(await fs.stat(fresh).then(() => true, () => false), true, "fresh temp file was overdeleted");
      });
    }),
    { seed: propertySeed(12104), numRuns: 1 }
  );
});
