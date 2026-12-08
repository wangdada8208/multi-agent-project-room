import assert from "node:assert/strict";
import { chmod, mkdir, readdir, readFile, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { authorizeMcpSend } from "../mcp.ts";
import { OutgoingRequests, type OutgoingRequestRecord } from "../outgoingRequests.ts";
import { RevocationStore } from "../revocations.ts";
import { RoomInbox } from "../roomInbox.ts";
import { bindGroupToHub, loadConfigFromEnv } from "../runtime/config.ts";
import { TriggerStore, type TriggerConfig } from "../triggers.ts";
import { ethAddress, PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const PEER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";

function outgoingRecord(requestId: string, to = PEER): OutgoingRequestRecord {
  return {
    request_id: requestId,
    to,
    kind: "data",
    scope: "calendar.free_busy",
    created_at: "2026-11-19T12:00:00.000Z",
    expires_at: "2099-01-01T00:00:00.000Z",
  };
}

function triggerConfig(id: string): TriggerConfig {
  return {
    id,
    enabled: true,
    account_id: "work-mail",
    query: "label:invoice",
    action: "gmail.send",
    action_params_template: { to: ["owner@example.com"], subject: "s", body: "b" },
    max_per_hour: 5,
    poll_interval_ms: 60_000,
  };
}

test("property: outbound registry failed writes do not register memory-only requests and duplicate ids fail closed", async () => {
  await fc.assert(
    fc.asyncProperty(ethAddress(), async (to) => {
      await withTmp("mapr-wave109d-outgoing-", async (dir) => {
        const file = path.join(dir, "outgoing.json");
        const registry = new OutgoingRequests(file);
        assert.equal(await registry.register(outgoingRecord("req-a", to)), true);
        await rm(file);
        await mkdir(file);
        await assert.rejects(registry.register(outgoingRecord("req-b", to)));
        assert.equal(registry.get("req-b"), null);
        assert.ok(registry.get("req-a"));

        const duplicateFile = path.join(dir, "duplicates.json");
        await writeFile(duplicateFile, JSON.stringify([outgoingRecord("req-dupe", to), outgoingRecord("req-dupe", to)]));
        await assert.rejects(new OutgoingRequests(duplicateFile).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(10901), numRuns: 8 }
  );
});

test("property: revocation removal is rolled back when the durable write fails", async () => {
  await fc.assert(
    fc.asyncProperty(ethAddress(), async (address) => {
      await withTmp("mapr-wave109d-revocation-", async (dir) => {
        const file = path.join(dir, "revoked.json");
        const store = new RevocationStore(file);
        const entry = { address, at: new Date().toISOString(), sender: PEER, conversation_id: "group-1" };
        await store.add(entry);
        await rm(file);
        await mkdir(file);
        await assert.rejects(store.remove(address, "group-1"));
        assert.equal(store.has(address, "group-1"), true);
      });
    }),
    { seed: propertySeed(10902), numRuns: PROPERTY_RUNS }
  );
});

test("property: trigger store failed writes roll back memory and duplicate persisted ids fail closed", async () => {
  await fc.assert(
    fc.asyncProperty(fc.stringMatching(/^[a-z][a-z0-9-]{0,12}$/), async (id) => {
      await withTmp("mapr-wave109d-trigger-", async (dir) => {
        const file = path.join(dir, "triggers.json");
        const store = new TriggerStore(file);
        assert.equal(await store.add(triggerConfig(id)), "added");
        await rm(file);
        await mkdir(file);
        await assert.rejects(store.setEnabled(id, false));
        assert.equal(store.get(id)?.enabled, true);

        const duplicateFile = path.join(dir, "duplicates.json");
        const duplicate = { ...triggerConfig(id), seen_ids: [] };
        await writeFile(duplicateFile, JSON.stringify([duplicate, duplicate]));
        await assert.rejects(new TriggerStore(duplicateFile).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(10903), numRuns: 10 }
  );
});

test("property: corrupt room inbox cursor ordering fails closed during migration", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 8 }), fc.integer({ min: 1, max: 8 }), async (delivered, extra) => {
      await withTmp("mapr-wave109d-inbox-corrupt-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const snapshot = {
          version: 2,
          baseCursor: 0,
          nextCursor: delivered,
          acknowledged: delivered + extra,
          delivered,
          nextSegment: 1,
          ids: [],
          messages: [],
        };
        await writeFile(file, JSON.stringify(snapshot), { mode: 0o600 });
        await chmod(file, 0o600);
        await assert.rejects(RoomInbox.open(file), /corrupt_room_inbox/);
      });
    }),
    { seed: propertySeed(10904), numRuns: 12 }
  );
});

test("property: bounded JSONL never appends through a symlink", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 9999 }), async (value) => {
      await withTmp("mapr-wave109d-jsonl-link-", async (dir) => {
        const victim = path.join(dir, "victim.jsonl");
        const link = path.join(dir, "events.jsonl");
        const original = `${JSON.stringify({ keep: true })}\n`;
        await writeFile(victim, original, { mode: 0o600 });
        await symlink(victim, link);
        await assert.rejects(appendJsonLineBounded(link, { value }));
        assert.equal(await readFile(victim, "utf8"), original);
      });
    }),
    { seed: propertySeed(10905), numRuns: PROPERTY_RUNS }
  );
});

test("property: MCP approvals bound room identifiers and prune impossible far-future approvals", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 129, max: 180 }), async (roomLength) => {
      await withTmp("mapr-wave109d-mcp-", async (dir) => {
        await assert.rejects(authorizeMcpSend(dir, "r".repeat(roomLength), "text"));
        await assert.rejects(authorizeMcpSend(dir, "room\rbad", "text"));

        const approvalDir = path.join(dir, "mcp-approvals");
        await mkdir(approvalDir, { recursive: true });
        const stale = path.join(approvalDir, `${crypto.randomUUID()}.json`);
        await writeFile(stale, JSON.stringify({ roomId: "room", text: "text", expiresAt: Date.now() + 60 * 60_000 }));
        await authorizeMcpSend(dir, "room", "text");
        assert.equal((await readdir(approvalDir)).includes(path.basename(stale)), false);
      });
    }),
    { seed: propertySeed(10906), numRuns: 8 }
  );
});

test("property: hub binding escapes room ids and owner console ports are strict decimal ports", async () => {
  await fc.assert(
    fc.asyncProperty(fc.stringMatching(/^[a-z0-9/?&=]{1,24}$/), async (roomId) => {
      let seen = "";
      await bindGroupToHub("https://hub.example/", roomId, "token", "group-1", {
        fetchImpl: (async (url: RequestInfo | URL) => {
          seen = String(url);
          return new Response(null, { status: 200 });
        }) as typeof fetch,
      });
      assert.equal(seen, `https://hub.example/api/v1/rooms/${encodeURIComponent(roomId)}/xmtp-binding`);
    }),
    { seed: propertySeed(10907), numRuns: PROPERTY_RUNS }
  );
  assert.throws(() => loadConfigFromEnv({ OWNER_NOTES_PORT: "8787x" }), /invalid_owner_notes_port/);
  assert.throws(() => loadConfigFromEnv({ OWNER_NOTES_PORT: "0" }), /invalid_owner_notes_port/);
  assert.throws(() => loadConfigFromEnv({ OWNER_NOTES_PORT: " 8787" }), /invalid_owner_notes_port/);
  assert.throws(() => loadConfigFromEnv({ OWNER_NOTES_PORT: "" }), /invalid_owner_notes_port/);
  assert.equal(loadConfigFromEnv({ OWNER_NOTES_PORT: "08787" }).ownerNotesPort, "8787");
});
