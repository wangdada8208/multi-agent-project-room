import assert from "node:assert/strict";
import { chmod, stat, writeFile } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { runCli } from "../cli.ts";
import { redactSecrets } from "../connectors/redact.ts";
import { createSeatStore, nextFreeConsolePort, SEAT_PORT_BASE } from "../helper/seats.ts";
import type { SeatRecord } from "../helper/types.ts";
import { parseLoopGuardLimit } from "../localLoop.ts";
import { parseInviteInput } from "../inviteRegistration.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

function seatRecord(seatId: string, over: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: `0x${"11".repeat(32)}`,
    xmtpDbEncryptionKey: `0x${"22".repeat(32)}`,
    xmtpAddress: `0x${"a".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [`0x${"b".repeat(40)}`],
    agentToken: "agent-token",
    consolePort: SEAT_PORT_BASE,
    createdAt: "2026-01-01T00:00:00.000Z",
    ...over,
  };
}

async function runJsonCli(args: string[]): Promise<{ code: number; stdout: string; stderr: string }> {
  const stdout: string[] = [];
  const stderr: string[] = [];
  const code = await runCli([...args, "--json"], {
    stdout: (line) => stdout.push(line),
    stderr: (line) => stderr.push(line),
  });
  return { code, stdout: stdout.join(""), stderr: stderr.join("") };
}

test("property: invite tokens are URL-safe bounded values before signing or URL placement", async () => {
  const forbidden = fc.constantFrom("\n", "\r", "\0", " ", "/", "?", "#", "%", ".", "=");
  await fc.assert(
    fc.asyncProperty(fc.stringMatching(/^[A-Za-z0-9_-]{1,32}$/), forbidden, async (base, bad) => {
      const token = `A${base}${bad}Z`;
      assert.throws(() => parseInviteInput(token), /^Error: invalid_invite_url$/);
    }),
    { seed: propertySeed(11301), numRuns: PROPERTY_RUNS }
  );
  assert.throws(() => parseInviteInput("a".repeat(129)), /^Error: invalid_invite_url$/);
});

test("property: engine-facing redaction covers Parlor helper, pairing, and agent token shapes", async () => {
  await fc.assert(
    fc.asyncProperty(hexText(18), hexText(18), unicodeText(0, 12), unicodeText(0, 12), async (left, right, before, after) => {
      for (const secret of [`mhp_${left}.${right}`, `mpc_${left}.${right}`, `mjt_${left}.${right}`]) {
        const output = redactSecrets(`${before} ${secret} ${after}`);
        assert.equal(output.includes(secret), false);
        assert.equal(output.includes(left), false, `unredacted token fragment in ${output}`);
        assert.equal(output.includes(right), false, `unredacted token fragment in ${output}`);
      }
    }),
    { seed: propertySeed(11302), numRuns: PROPERTY_RUNS }
  );
});

test("property: join numeric flags are strict bounded integers before any network call", async () => {
  const badNumber = fc.constantFrom("NaN", "Infinity", "-Infinity", "-1", "1.5", "12junk", "999999999999999999");
  await fc.assert(
    fc.asyncProperty(badNumber, fc.constantFrom("wait", "poll"), async (value, flag) => {
      const result = await runJsonCli(["join", "tok-join-1", "--hub", "http://127.0.0.1:1", `--${flag}`, value]);
      assert.equal(result.code, 1);
      const parsed = JSON.parse(result.stderr);
      assert.equal(parsed.reason, flag === "wait" ? "invalid_join_wait" : "invalid_join_poll");
    }),
    { seed: propertySeed(11303), numRuns: 14 }
  );
});

test("property: join hub override is a credential-free HTTP(S) origin, never an arbitrary URL string", async () => {
  const badHub = fc.constantFrom(
    "https://user:password@hub.example",
    "https://hub.example/path",
    "https://hub.example/?x=1",
    "https://hub.example/#frag",
    "javascript:alert(1)",
    "https://hub.example/a%0aB",
    ""
  );
  await fc.assert(
    fc.asyncProperty(badHub, async (hub) => {
      const result = await runJsonCli(["join", "tok-join-1", `--hub=${hub}`]);
      assert.equal(result.code, 1);
      assert.equal(JSON.parse(result.stderr).reason, "invalid_hub_origin");
      assert.equal(result.stderr.includes("password"), false);
    }),
    { seed: propertySeed(11304), numRuns: 12 }
  );
});


test("property: malformed loop-guard overrides fall back to the safe default instead of disabling the guard", async () => {
  const malformed = fc.constantFrom("NaN", "Infinity", "-1", "1.5", "3junk", "0x10", "1001", "999999999999999999");
  await fc.assert(
    fc.asyncProperty(malformed, async (raw) => {
      assert.equal(parseLoopGuardLimit(raw), undefined);
    }),
    { seed: propertySeed(11309), numRuns: 8 }
  );
  assert.equal(parseLoopGuardLimit(undefined), undefined);
  assert.equal(parseLoopGuardLimit("0"), 0);
  assert.equal(parseLoopGuardLimit("1"), 1);
  assert.equal(parseLoopGuardLimit("6"), 6);
  assert.equal(parseLoopGuardLimit("1000"), 1000);
});

test("property: owner command flags are closed to the command contract instead of silently ignored", async () => {
  const unknownFlag = fc.stringMatching(/^[a-z][a-z0-9-]{2,18}$/).filter((name) => name !== "port" && name !== "json");
  await fc.assert(
    fc.asyncProperty(unknownFlag, async (name) => {
      const result = await runJsonCli(["consents", "--port", "1", `--${name}`, "value"]);
      assert.equal(result.code, 1);
      assert.equal(JSON.parse(result.stderr).reason, "unknown_flag");
    }),
    { seed: propertySeed(11305), numRuns: 12 }
  );
});


test("property: console port allocation closes at the TCP upper bound", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 8 }), async (trim) => {
      const last = 65_535 - trim;
      const occupied: number[] = [];
      for (let port = SEAT_PORT_BASE; port < last; port += 1) occupied.push(port);
      assert.equal(nextFreeConsolePort(occupied), last);
      occupied.push(last);
      if (last === 65_535) {
        assert.throws(() => nextFreeConsolePort(occupied), /^Error: seat_console_port_exhausted$/);
      } else {
        assert.equal(nextFreeConsolePort(occupied), last + 1);
      }
      if (trim === 0) assert.equal(occupied[occupied.length - 1], 65_535);
    }),
    { seed: propertySeed(11307), numRuns: 9 }
  );
  const exhausted: number[] = [];
  for (let port = SEAT_PORT_BASE; port <= 65_535; port += 1) exhausted.push(port);
  assert.throws(() => nextFreeConsolePort(exhausted), /^Error: seat_console_port_exhausted$/);
});

test("property: malformed seat records fail closed at the configuration boundary", async () => {
  const corrupt = fc.constantFrom(
    { consolePort: 0 },
    { consolePort: 65_536 },
    { consolePort: 1.5 },
    { consolePort: "8791" },
    { xmtpWalletKey: "not-a-key" },
    { xmtpDbEncryptionKey: "not-a-key" },
    { xmtpAddress: "0xabc" },
    { allowedSenders: "0x" + "b".repeat(40) },
    { agentToken: "" },
    { roomId: "room\n1" },
    { seatId: "different-seat" }
  );
  await fc.assert(
    fc.asyncProperty(corrupt, async (mutation) => {
      await withTmp("mapr-wave113d-seat-config-", async (root) => {
        const store = createSeatStore(root);
        const good = seatRecord("seat-1");
        await store.save(good);
        const file = path.join(root, "seats", "seat-1", "seat.json");
        await writeFile(file, JSON.stringify({ ...good, ...mutation }), "utf8");
        await chmod(file, 0o600);
        await assert.rejects(store.get("seat-1"), /^Error: seat_record_invalid$/);
      });
    }),
    { seed: propertySeed(11306), numRuns: 11 }
  );
});

async function fakeInviteHub() {
  let hits = 0;
  const server = http.createServer((req, res) => {
    hits += 1;
    let body = "";
    req.on("data", (chunk) => { body += chunk; });
    req.on("end", () => {
      const url = new URL(req.url ?? "/", "http://x");
      res.setHeader("Content-Type", "application/json");
      if (req.method === "POST" && url.pathname === "/api/v1/invites/nonce") {
        const proof = JSON.parse(body || "{}");
        res.end(JSON.stringify({
          nonce: "nonce-1",
          message: [
            "MAPR-XP1",
            `action: ${proof.action}`,
            `resource: ${proof.resource}`,
            `address: ${proof.address}`,
            "nonce: nonce-1",
            "expires_at: 2099-01-01T00:00:00Z",
          ].join("\n"),
        }));
        return;
      }
      if (req.method === "POST" && url.pathname === "/api/v1/invites/tok-join-1/agent-register") {
        res.end(JSON.stringify({
          status: "consumed",
          agent_token: "agent-tok-9",
          seat_id: "seat-9",
          room_id: "room-9",
          xmtp_group_id: "group-9",
          approved_scopes: [],
        }));
        return;
      }
      res.statusCode = 404;
      res.end("{}");
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  return { server, hits: () => hits };
}

test("property: joining into an existing state directory does not chmod that user-selected directory", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(0o755, 0o750, 0o700), async (mode) => {
      await withTmp("mapr-wave113d-join-mode-", async (dir) => {
        await chmod(dir, mode);
        const hub = await fakeInviteHub();
        const server = hub.server;
        try {
          const port = (server.address() as AddressInfo).port;
          const result = await runJsonCli(["join", "tok-join-1", "--hub", `http://127.0.0.1:${port}`, "--state-dir", dir]);
          assert.equal(result.code, 0);
          assert.equal((await stat(dir)).mode & 0o777, mode);
          assert.equal((await stat(path.join(dir, ".env"))).mode & 0o777, 0o600);
        } finally {
          server.close();
        }
      });
    }),
    { seed: propertySeed(11308), numRuns: 3 }
  );
});

test("property: joining refuses a group- or world-writable state directory instead of racing secret replacement", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(0o777, 0o770, 0o727), async (mode) => {
      await withTmp("mapr-wave113d-unsafe-mode-", async (dir) => {
        await chmod(dir, mode);
        const hub = await fakeInviteHub();
        const server = hub.server;
        try {
          const port = (server.address() as AddressInfo).port;
          const result = await runJsonCli(["join", "tok-join-1", "--hub", `http://127.0.0.1:${port}`, "--state-dir", dir]);
          assert.equal(result.code, 1);
          assert.equal(JSON.parse(result.stderr).reason, "unsafe_write_directory");
          assert.equal(hub.hits(), 0);
        } finally {
          server.close();
        }
      });
    }),
    { seed: propertySeed(11310), numRuns: 3 }
  );
});
