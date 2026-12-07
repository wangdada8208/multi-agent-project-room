import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { clearRevokedPairing, recordPairingKeys } from "./pairingCredentials.ts";

test("revocation removes this pairing's generated keys and leaves unrelated settings and keys", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-pairing-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const envFile = path.join(dir, ".env");
  const stateDir = path.join(dir, ".state");
  const original = "# keep\nXMTP_WALLET_KEY=shared\nXMTP_DB_ENCRYPTION_KEY=generated\n" +
    "HUB_TOKEN=previous\nMAPR_AGENT_TOKEN=previous\nMAPR_SEAT_ID=seat-1\nUSER_SETTING=keep-this\n";
  await writeFile(envFile, original, { mode: 0o600 });
  await recordPairingKeys(stateDir, "seat-1", new Map([["XMTP_DB_ENCRYPTION_KEY", "generated"]]), ["XMTP_DB_ENCRYPTION_KEY"]);
  const pairing = { envFile, stateDir, seatId: "seat-1", token: "previous" };
  await clearRevokedPairing({ ...pairing, token: "unrelated" });
  assert.equal(await readFile(envFile, "utf8"), original);
  await clearRevokedPairing(pairing);
  assert.equal(await readFile(envFile, "utf8"), "# keep\nXMTP_WALLET_KEY=shared\nUSER_SETTING=keep-this\n");
  assert.equal((await stat(envFile)).mode & 0o777, 0o600);
  await clearRevokedPairing(pairing);
  assert.equal(await readFile(envFile, "utf8"), "# keep\nXMTP_WALLET_KEY=shared\nUSER_SETTING=keep-this\n");
});

test("revocation clears seat-scoped room and group metadata with the pairing credentials", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-pairing-state-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const envFile = path.join(dir, ".env");
  const stateDir = path.join(dir, ".state");
  await writeFile(
    envFile,
    "XMTP_WALLET_KEY=shared\nHUB_TOKEN=tok\nMAPR_AGENT_TOKEN=tok\nMAPR_SEAT_ID=seat-1\n" +
      "HUB_ROOM_ID=room-old\nMAPR_HUB_URL=https://hub.example\nXMTP_GROUP_ID=group-old\n" +
      "XMTP_ALLOW_GROUP_MEMBERS=1\nUSER_SETTING=keep\n",
    { mode: 0o600 }
  );
  await clearRevokedPairing({ envFile, stateDir, seatId: "seat-1", token: "tok" });
  const text = await readFile(envFile, "utf8");
  assert.equal(text.includes("group-old"), false);
  assert.equal(text.includes("room-old"), false);
  assert.equal(text.includes("XMTP_ALLOW_GROUP_MEMBERS"), false);
  assert.equal(text.includes("USER_SETTING=keep"), true);
});
