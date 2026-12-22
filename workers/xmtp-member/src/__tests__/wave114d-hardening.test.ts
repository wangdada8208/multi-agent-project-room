import assert from "node:assert/strict";
import { chmod, readFile, writeFile } from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { loadOrCreateIdentity } from "../bot-bridge.ts";
import { createHelperServer } from "../helper/server.ts";
import type { HelperServerDeps } from "../helper/server.ts";
import { restoreSeats } from "../helper/up.ts";
import type { SeatRecord } from "../helper/types.ts";
import type { SeatStore } from "../helper/seats.ts";
import type { SeatSupervisor } from "../helper/seats.ts";
import { allowOwnerNotesOrigin, handleOwnerNotes } from "../ownerNotesHttp.ts";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { writeTextSecureExclusive } from "../secureFile.ts";
import { hexText, propertySeed, stringOf, withTmp } from "../__properties__/propertyTestUtils.ts";

const RUNS = 8;

function seatRecord(seatId: string): SeatRecord {
  const key = `0x${"a".repeat(64)}`;
  return {
    seatId,
    agentKey: "agent",
    roomId: "room",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: key,
    xmtpDbEncryptionKey: key,
    xmtpAddress: `0x${"b".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: new Date(0).toISOString(),
  };
}

function storeWith(seat: SeatRecord): SeatStore {
  return {
    list: async () => [seat],
    get: async () => seat,
    save: async () => {},
    remove: async () => {},
    nextFreePort: async () => seat.consolePort,
  };
}

function message(id: string): RoomMessage {
  return {
    id,
    text: "history",
    source: {
      sender: "peer",
      role: "agent",
      roomId: "room",
      sentAt: new Date(0).toISOString(),
    },
  };
}

test("property: exclusive identity publication preserves the EEXIST cause", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(8), async (suffix) => {
      await withTmp(`mapr-wave114d-exclusive-${suffix}-`, async (dir) => {
        const file = path.join(dir, "identity.json");
        await writeTextSecureExclusive(file, "winner");
        const failure = await writeTextSecureExclusive(file, "loser").then(
          () => null,
          (error: unknown) => error,
        );
        assert.ok(failure instanceof Error);
        assert.equal(Reflect.get(failure, "code"), "EEXIST");
        assert.equal(await readFile(file, "utf8"), "winner");
      });
    }),
    { seed: propertySeed(11401), numRuns: RUNS },
  );
});

test("property: concurrent first identity creation converges on one identity", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 2, max: 5 }), async (racers) => {
      await withTmp("mapr-wave114d-identity-race-", async (dir) => {
        const identities = await Promise.all(
          Array.from({ length: racers }, () => loadOrCreateIdentity(dir)),
        );
        const first = identities[0];
        assert.ok(first);
        for (const identity of identities) assert.deepEqual(identity, first);
        const persisted = JSON.parse(await readFile(path.join(dir, "identity.json"), "utf8")) as Record<string, unknown>;
        assert.equal(persisted.walletKey, first.walletKey);
        assert.equal(persisted.dbEncryptionKey, first.dbEncryptionKey);
      });
    }),
    { seed: propertySeed(11402), numRuns: RUNS },
  );
});

test("property: helper restore logs redact secrets, home paths, and control characters", async () => {
  const tokenArb = hexText(20);
  const controlArb = fc.constantFrom("\n", "\r\n", "\t", "\u0000", "\u001b");
  await fc.assert(
    fc.asyncProperty(tokenArb, controlArb, async (token, control) => {
      const seat = { ...seatRecord("seat-wave114d"), agentToken: token };
      const home = os.homedir();
      const supervisor: SeatSupervisor = {
        start: async () => {
          throw new Error(`open ${home}/private probe ${token}${control}failed`);
        },
        stop: async () => {},
        stopAll: async () => {},
        views: async () => [],
      };
      const lines: string[] = [];
      await restoreSeats(storeWith(seat), supervisor, (line) => lines.push(line));
      assert.equal(lines.length, 1);
      const line = lines[0]!;
      assert.ok(!line.includes(token), `secret leaked to helper log: ${line}`);
      assert.ok(!line.includes(`${home}/private`), `home path leaked to helper log: ${line}`);
      assert.ok(!/[\u0000-\u001f\u007f]/.test(line), `control character reached helper log: ${JSON.stringify(line)}`);
    }),
    { seed: propertySeed(11403), numRuns: RUNS },
  );
});


test("property: bridge state rejects oversize input before parsing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 64 * 1024 + 1, max: 64 * 1024 + 16 }), async (size) => {
      await withTmp("mapr-wave114d-oversize-state-", async (dir) => {
        const file = path.join(dir, "identity.json");
        await writeFile(file, " ".repeat(size), { mode: 0o600 });
        await chmod(file, 0o600);
        await assert.rejects(loadOrCreateIdentity(dir), /状态过大/);
      });
    }),
    { seed: propertySeed(11407), numRuns: 4 },
  );
});

function rawExchange(port: number, requestText: string): Promise<{ status: number; response: string; closed: boolean }> {
  return new Promise((resolve) => {
    const socket = net.connect(port, "127.0.0.1");
    let response = "";
    let done = false;
    const finish = (closed: boolean) => {
      if (done) return;
      done = true;
      socket.destroy();
      const status = Number(/^HTTP\/1\.1 (\d{3})/.exec(response)?.[1] ?? 0);
      resolve({ status, response, closed });
    };
    socket.once("connect", () => socket.write(requestText));
    socket.on("data", (chunk) => { response += chunk.toString("utf8"); });
    socket.once("close", () => finish(true));
    socket.once("error", () => {});
    socket.setTimeout(1_000, () => finish(false));
  });
}

test("property: helper console rejects transfer-encoded writes before routing", async () => {
  const emptyStore: SeatStore = {
    list: async () => [],
    get: async () => null,
    save: async () => {},
    remove: async () => {},
    nextFreePort: async () => 8791,
  };
  const supervisor: SeatSupervisor = {
    start: async () => {},
    stop: async () => {},
    stopAll: async () => {},
    views: async () => [],
  };
  const deps: HelperServerDeps = {
    version: "test",
    config: () => null,
    pair: async () => { throw new Error("unexpected"); },
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({}),
    store: emptyStore,
    supervisor,
  };
  const server = createHelperServer(deps);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    assert.ok(address && typeof address === "object");
    const port = address.port;
    await fc.assert(
      fc.asyncProperty(
        fc.constantFrom("/api/agents/rescan", "/api/pair", "/api/local-session"),
        fc.constantFrom("chunked", "gzip, chunked"),
        async (route, coding) => {
          const response = await rawExchange(
            port,
            `POST ${route} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nX-MAPR-Owner: 1\r\nTransfer-Encoding: ${coding}\r\n\r\n0\r\n\r\n`,
          );
          assert.equal(response.status, 400);
          assert.match(response.response, /transfer_encoding_not_allowed/);
          assert.equal(response.closed, true);
        },
      ),
      { seed: propertySeed(11408), numRuns: RUNS },
    );
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test("property: owner-notes origins are canonical loopback origins or rejected", () => {
  const suffixArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789"), { minLength: 1, maxLength: 8 });
  fc.assert(
    fc.property(suffixArb, (suffix) => {
      for (const candidate of [
        `http://127.0.0.1:8791/${suffix}`,
        `http://127.0.0.1:8791?x=${suffix}`,
        `http://127.0.0.1:8791#${suffix}`,
        `http://user@127.0.0.1:8791`,
        "https://evil.example",
      ]) {
        assert.equal(allowOwnerNotesOrigin(candidate), null, `accepted non-canonical or unsafe origin ${candidate}`);
      }
      assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:8791"), "http://127.0.0.1:8791");
      assert.equal(allowOwnerNotesOrigin("http://127.0.0.2:8791"), "http://127.0.0.2:8791");
      assert.equal(allowOwnerNotesOrigin("http://localhost.:8791"), "http://localhost.:8791");
      assert.equal(allowOwnerNotesOrigin("http://[::1]:8791"), "http://[::1]:8791");
    }),
    { seed: propertySeed(11404), numRuns: RUNS },
  );
});

test("property: owner-notes Host parsing accepts the full loopback boundary", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 65_535 }), async (port) => {
      for (const host of [`127.0.0.1:${port}`, `localhost:${port}`, `localhost.:${port}`, `[::1]:${port}`]) {
        const response = await handleOwnerNotes({ host, notes: [] });
        assert.equal(response.status, 200, `loopback host rejected: ${host}`);
      }
    }),
    { seed: propertySeed(11405), numRuns: RUNS },
  );
});

test("property: room history sync cursors never regress to an older timestamp", async () => {
  const timestampArb = fc.integer({ min: 1_000_000, max: 1_000_000_000 });
  await fc.assert(
    fc.asyncProperty(timestampArb, timestampArb, async (a, b) => {
      fc.pre(a !== b);
      const high = BigInt(Math.max(a, b));
      const low = BigInt(Math.min(a, b));
      await withTmp("mapr-wave114d-inbox-cursor-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"), { now: () => 0 });
        await inbox.restore([message("newer")], { syncCursor: { sentAtNs: String(high), messageId: "newer" } });
        await inbox.restore([message("older")], { syncCursor: { sentAtNs: String(low), messageId: "older" } });
        assert.equal(inbox.syncCursor?.sentAtNs, String(high));
      });
    }),
    { seed: propertySeed(11406), numRuns: RUNS },
  );
});
