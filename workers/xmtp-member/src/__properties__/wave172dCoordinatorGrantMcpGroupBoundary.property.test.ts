import assert from "node:assert/strict";
import { chmod, copyFile, mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { memberAccess } from "../capabilities.ts";
import { MAX_PARAM_BYTES } from "../canonical.ts";
import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  encodeEnvelope,
  ENVELOPE_PREFIX,
} from "../envelope.ts";
import { hashPayload, verifyGrant } from "../grant.ts";
import { missingMembers } from "../groupMembers.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "../groupPlan.ts";
import { parseInviteInput } from "../inviteRegistration.ts";
import { authorizeMcpSend, MCP_CONNECTION_FILE, startLocalMcp } from "../mcp.ts";
import { RoomInbox } from "../roomInbox.ts";
import { ethAddress, PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const OWNER = "0x1111111111111111111111111111111111111111";
const SELF = "0x2222222222222222222222222222222222222222";
const PEER = "0x3333333333333333333333333333333333333333";
const ZERO_HASH = "0".repeat(64);

function wire(value: unknown): string {
  return ENVELOPE_PREFIX + JSON.stringify(value);
}

function validGrant(scope = "calendar.free_busy") {
  return {
    grant_id: "grant-1",
    owner: OWNER,
    audience: "claude-code",
    request_id: "req-1",
    scope,
    constraints: scope === "calendar.free_busy"
      ? { date_from: "2026-10-05", date_to: "2026-10-09" }
      : { date_from: "", date_to: "" },
    payload_hash: ZERO_HASH,
    expires_at: "2099-01-01T00:00:00.000Z",
    max_uses: 1 as const,
  };
}

function validDisclosureWire() {
  return {
    kind: "disclosure",
    request_id: "req-1",
    to: SELF,
    grant: validGrant(),
    signature: `0x${"1".repeat(130)}`,
    payload: {
      scope: "calendar.free_busy",
      date_from: "2026-10-05",
      date_to: "2026-10-09",
      busy: [],
    },
  };
}

function validActionResultWire() {
  return {
    kind: "action_result",
    request_id: "req-1",
    to: SELF,
    grant: validGrant("gmail.send"),
    signature: `0x${"1".repeat(130)}`,
    params_hash: ZERO_HASH,
    status: "executed",
    receipt: "receipt-1",
    summary: "done",
    result_signature: `0x${"2".repeat(130)}`,
  };
}

function addOwnMagicKey(value: Record<string, unknown>, key: "__proto__" | "constructor" | "prototype") {
  Object.defineProperty(value, key, {
    value: { polluted: true },
    enumerable: true,
    configurable: true,
    writable: true,
  });
}

function mutateGrant(grant: Record<string, any>, mutation: string) {
  if (mutation === "missing_payload_hash") delete grant.payload_hash;
  if (mutation === "bad_payload_hash") grant.payload_hash = "not-a-sha256";
  if (mutation === "bad_owner") grant.owner = "not-an-address";
  if (mutation === "bad_expiry") grant.expires_at = "2026-02-31T00:00:00.000Z";
  if (mutation === "bad_max_uses") grant.max_uses = 2;
  if (mutation === "extra_key") grant.extra = true;
  if (mutation === "constraints_extra_key") grant.constraints.extra = true;
  if (mutation === "proto_key") addOwnMagicKey(grant, "__proto__");
  if (mutation === "constructor_key") addOwnMagicKey(grant, "constructor");
}

async function hubFetchJson(body: unknown): Promise<Response> {
  return Response.json(body);
}

function fetchReturning(body: unknown): typeof fetch {
  return (async () => hubFetchJson(body)) as typeof fetch;
}

async function startMcpHarness(dir: string) {
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const sends: { roomId: string; text: string }[] = [];
  const service = await startLocalMcp({
    ...memberAccess("mcp,send"),
    stateDir: dir,
    connected: () => true,
    room: async () => ({ id: "room", name: "Room", inbox }),
    send: async (roomId, text) => { sends.push({ roomId, text }); },
    audit: () => {},
  });
  const connection = JSON.parse(await readFile(path.join(dir, MCP_CONNECTION_FILE), "utf8"));
  const client = new Client({ name: "wave172d-test", version: "0.0.1" });
  await client.connect(new StreamableHTTPClientTransport(new URL(connection.url), {
    requestInit: { headers: { Authorization: `Bearer ${connection.token}` } },
  }));
  return {
    sends,
    client,
    async close() {
      await client.close().catch(() => {});
      await service.stop().catch(() => {});
    },
  };
}

test("wave172d property: action params are detached wire JSON before envelope emission", async () => {
  await fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 4_102_444_800_000 }),
      fc.integer({ min: -1000, max: 1000 }),
      (epochMs, mutatedValue) => {
        const params: Record<string, unknown> = {
          at: new Date(epochMs),
          nested: { value: 1 },
          custom: { toJSON: () => ({ wire: true }) },
        };
        const built = buildActionRequestEnvelope({ to: PEER, action: "gmail.send", params, purpose: "p" }, SELF);
        assert.ok(built.ok);
        (params.nested as { value: number }).value = mutatedValue;
        const decoded = decodeEnvelope(encodeEnvelope(built.envelope));
        assert.equal(decoded?.kind, "action_request");
        if (decoded?.kind !== "action_request") return;
        assert.notEqual(built.envelope.params, params);
        assert.equal((decoded.params.at as string), new Date(epochMs).toISOString());
        assert.deepEqual(decoded.params.custom, { wire: true });
        assert.equal((decoded.params.nested as { value: number }).value, 1);
        assert.equal(hashPayload(built.envelope.params), hashPayload(decoded.params));
      },
    ),
    { seed: propertySeed(17201), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d property: changing getters cannot smuggle oversized params onto the wire", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: MAX_PARAM_BYTES + 8, max: MAX_PARAM_BYTES + 96 }), (padding) => {
      let reads = 0;
      const params = {
        get x() {
          reads += 1;
          return reads < 3 ? "ok" : "x".repeat(padding);
        },
      };
      const built = buildActionRequestEnvelope({ to: PEER, action: "gmail.send", params, purpose: "p" }, SELF);
      if (!built.ok) {
        assert.equal(built.reason, "bad_params");
        return;
      }
      const encoded = encodeEnvelope(built.envelope);
      const decoded = decodeEnvelope(encoded);
      assert.equal(decoded?.kind, "action_request");
      assert.ok(Buffer.byteLength(encoded, "utf8") <= 64 * 1024);
    }),
    { seed: propertySeed(17202), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d boundary: valid disclosure grants still decode", () => {
  const decoded = decodeEnvelope(wire(validDisclosureWire()));
  assert.equal(decoded?.kind, "disclosure");
});

test("wave172d property: malformed disclosure grant material is rejected at the wire boundary", async () => {
  const mutations = [
    "missing_payload_hash",
    "bad_payload_hash",
    "bad_owner",
    "bad_expiry",
    "bad_max_uses",
    "extra_key",
    "constraints_extra_key",
    "proto_key",
    "constructor_key",
  ] as const;
  await fc.assert(
    fc.property(fc.constantFrom(...mutations), (mutation) => {
      const body = validDisclosureWire();
      mutateGrant(body.grant, mutation);
      assert.equal(decodeEnvelope(wire(body)), null, mutation);
      assert.equal((Object.prototype as Record<string, unknown>).polluted, undefined);
    }),
    { seed: propertySeed(17203), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d property: malformed action-result grant material is rejected at the wire boundary", async () => {
  const mutations = [
    "missing_payload_hash",
    "bad_payload_hash",
    "bad_owner",
    "bad_expiry",
    "bad_max_uses",
    "extra_key",
    "constraints_extra_key",
    "proto_key",
    "constructor_key",
  ] as const;
  await fc.assert(
    fc.property(fc.constantFrom(...mutations), (mutation) => {
      const body = validActionResultWire();
      mutateGrant(body.grant, mutation);
      assert.equal(decodeEnvelope(wire(body)), null, mutation);
      assert.equal((Object.prototype as Record<string, unknown>).polluted, undefined);
    }),
    { seed: propertySeed(17204), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d boundary: valid action-result grants still decode", () => {
  const decoded = decodeEnvelope(wire(validActionResultWire()));
  assert.equal(decoded?.kind, "action_result");
});

test("wave172d property: action-result params hashes use the exact lowercase sha256 shape", async () => {
  const invalidHashes = [
    "A".repeat(64),
    "0".repeat(63),
    "0".repeat(65),
    `g${"0".repeat(63)}`,
    `0${"0".repeat(62)}\u200b`,
  ];
  await fc.assert(
    fc.property(fc.integer({ min: 0, max: invalidHashes.length - 1 }), (index) => {
      const body = { ...validActionResultWire(), params_hash: invalidHashes[index] };
      assert.equal(decodeEnvelope(wire(body)), null, invalidHashes[index]);
    }),
    { seed: propertySeed(17205), numRuns: PROPERTY_RUNS },
  );
  assert.equal(decodeEnvelope(wire(validActionResultWire()))?.kind, "action_result");
});

test("wave172d property: grant verification treats extra and magic keys as malformed before signature work", async () => {
  const mutations = ["extra_key", "proto_key", "constructor_key", "constraints_extra_key"] as const;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...mutations), async (mutation) => {
      const grant = validGrant() as Record<string, any>;
      mutateGrant(grant, mutation);
      const result = await verifyGrant({
        grant,
        signature: `0x${"3".repeat(130)}`,
        expectedOwner: OWNER,
        expectedAudience: "claude-code",
        expectedPayloadHash: ZERO_HASH,
        now: new Date("2026-12-01T00:00:00.000Z"),
      });
      assert.deepEqual(result, { ok: false, reason: "malformed" }, mutation);
      assert.equal((Object.prototype as Record<string, unknown>).polluted, undefined);
    }),
    { seed: propertySeed(17206), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d property: exact dot-segment Hub room ids are rejected before any fetch", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(".", ".."), async (roomId) => {
      let fetches = 0;
      const fetchImpl = (async () => {
        fetches += 1;
        return Response.json({ room: { id: roomId, xmtp_group_id: "group-1" } });
      }) as typeof fetch;
      const input = { hubBaseUrl: "https://hub.example", hubRoomId: roomId, hubToken: "token", fetchImpl };
      await assert.rejects(fetchHubGroupId(input), /invalid_hub_room_id/);
      await assert.rejects(fetchHubSeatPeers(input), /invalid_hub_room_id/);
      assert.equal(fetches, 0);
    }),
    { seed: propertySeed(17207), numRuns: 8 },
  );
});

test("wave172d property: malformed peer addresses never trigger group creation", async () => {
  const malformed = [
    "",
    "not-an-address",
    42,
    null,
    `0x${"1".repeat(39)}`,
    `0x${"1".repeat(41)}`,
    `0x${"1".repeat(40)}\u200b`,
    `0X${"1".repeat(40)}`,
    `0x${"A".repeat(40)}`,
  ] as const;
  await fc.assert(
    fc.property(fc.constantFrom(...malformed), (peer) => {
      assert.throws(
        () => resolveGroupPlan({ peerAddresses: [peer as string] }),
        /invalid_xmtp_peer_address/,
      );
    }),
    { seed: propertySeed(17208), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d boundary: non-array peer input fails closed instead of throwing a type error", () => {
  for (const peers of [undefined, null, "not-an-array"]) {
    assert.throws(
      () => resolveGroupPlan({ peerAddresses: peers as unknown as string[] }),
      /invalid_xmtp_peer_address/,
    );
  }
});

test("wave172d property: member delta inputs reject malformed wanted and present addresses", async () => {
  await fc.assert(
    fc.property(
      ethAddress(),
      ethAddress(),
      fc.constantFrom("wanted" as const, "present" as const),
      fc.constantFrom("not-an-address", "", `0x${"1".repeat(39)}`, `0x${"1".repeat(40)}\u200b`),
      (validA, validB, side, malformed) => {
        const present = side === "present" ? [validA, malformed] : [validA];
        const wanted = side === "wanted" ? [validB, malformed] : [validB];
        assert.throws(() => missingMembers(present, wanted), /invalid_xmtp_peer_address/);
      },
    ),
    { seed: propertySeed(17209), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d property: Hub seat rows reject malformed addresses invisible names and oversize rosters", async () => {
  const validPeer = { xmtp_address: OWNER, agent_display_name: "Owner seat" };
  const malformedRows = [
    [{ ...validPeer, xmtp_address: "not-an-address" }],
    [{ ...validPeer, xmtp_address: `${OWNER}\u200b` }],
    [{ ...validPeer, agent_display_name: "bad\u0007name" }],
    [{ ...validPeer, agent_display_name: `bad\u200bname` }],
    [{ ...validPeer, agent_display_name: "x".repeat(129) }],
    [validPeer, { xmtp_address: 42, agent_display_name: "bad" }],
    Array.from({ length: 257 }, (_, index) => ({
      xmtp_address: `0x${String(index).padStart(40, "0")}`,
      agent_display_name: `peer-${index}`,
    })),
  ];
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: malformedRows.length - 1 }), async (index) => {
      const peers = await fetchHubSeatPeers({
        hubBaseUrl: "https://hub.example",
        hubRoomId: "room-1",
        hubToken: "token",
        fetchImpl: fetchReturning(malformedRows[index]),
      });
      assert.equal(peers, null, `row mutation ${index}`);
    }),
    { seed: propertySeed(17210), numRuns: PROPERTY_RUNS },
  );
});

test("wave172d boundary: a valid bounded Hub seat roster remains accepted", async () => {
  const rows = [
    { xmtp_address: OWNER, agent_display_name: "Owner seat" },
    { xmtp_address: PEER, agent_display_name: "Peer seat" },
  ];
  const peers = await fetchHubSeatPeers({
    hubBaseUrl: "https://hub.example",
    hubRoomId: "room-1",
    hubToken: "token",
    fetchImpl: fetchReturning(rows),
  });
  assert.deepEqual(peers, rows);
});

test("wave172d property: invite token paths are exact canonical segments with no ignored suffix", async () => {
  const invalidPaths = [
    "/invite/good-token/extra",
    "/x/invite/good-token",
    "/join/good-token/",
    "/invites/good-token/more",
  ] as const;
  await fc.assert(
    fc.property(fc.constantFrom(...invalidPaths), (invitePath) => {
      assert.throws(() => parseInviteInput(`https://hub.example${invitePath}`), /invalid_invite_url/);
    }),
    { seed: propertySeed(17211), numRuns: PROPERTY_RUNS },
  );
  assert.deepEqual(parseInviteInput("https://hub.example/invite/good-token"), {
    token: "good-token",
    origin: "https://hub.example",
  });
  assert.deepEqual(parseInviteInput("https://hub.example/rooms/room-1?invite=good-token"), {
    token: "good-token",
    origin: "https://hub.example",
  });
});

test("wave172d property: MCP approval files reject extra and prototype-pollution keys", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("extra", "constructor", "__proto__"), async (extraKey) => {
      await withTmp("wave172d-mcp-approval-shape-", async (dir) => {
        const harness = await startMcpHarness(dir);
        try {
          const id = "00000000-0000-4000-8000-000000000002";
          const approvalDir = path.join(dir, "mcp-approvals");
          await mkdir(approvalDir, { recursive: true, mode: 0o700 });
          const base = `{"id":"${id}","roomId":"room","text":"approved","expiresAt":${Date.now() + 60_000}`;
          const extra = extraKey === "extra"
            ? `,"operator":true}`
            : extraKey === "constructor"
              ? `,"constructor":{"polluted":true}}`
              : `,"__proto__":{"polluted":true}}`;
          await writeFile(path.join(approvalDir, `${id}.json`), `${base}${extra}\n`, { mode: 0o600 });
          const response = await harness.client.callTool({
            name: "parlor_reply",
            arguments: { roomId: "room", text: "approved", approval: id },
          });
          assert.equal(response.isError, true, extraKey);
          assert.deepEqual(harness.sends, []);
          assert.equal((Object.prototype as Record<string, unknown>).polluted, undefined);
        } finally {
          await harness.close();
        }
      });
    }),
    { seed: propertySeed(17212), numRuns: 6 },
  );
});

test("wave172d property: mismatched MCP approval files are pruned before a new approval is issued", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(0), async () => {
      await withTmp("wave172d-mcp-approval-prune-", async (dir) => {
        const approvalDir = path.join(dir, "mcp-approvals");
        await mkdir(approvalDir, { recursive: true, mode: 0o700 });
        const innerId = "00000000-0000-4000-8000-000000000004";
        const fileId = "00000000-0000-4000-8000-000000000005";
        const file = path.join(approvalDir, `${fileId}.json`);
        await writeFile(file, JSON.stringify({
          id: innerId,
          roomId: "room",
          text: "approved",
          expiresAt: Date.now() + 60_000,
        }), { mode: 0o600 });
        await authorizeMcpSend(dir, "room", "next");
        assert.equal((await readdir(approvalDir)).includes(`${fileId}.json`), false);
      });
    }),
    { seed: propertySeed(17214), numRuns: 2 },
  );
});

test("wave172d property: a copied MCP approval cannot be spent under a different approval id", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(0), async () => {
      await withTmp("wave172d-mcp-approval-copy-", async (dir) => {
        const harness = await startMcpHarness(dir);
        try {
          const originalId = await authorizeMcpSend(dir, "room", "approved");
          const approvalDir = path.join(dir, "mcp-approvals");
          const originalFile = path.join(approvalDir, `${originalId}.json`);
          assert.equal((await readdir(approvalDir)).includes(`${originalId}.json`), true);
          const copyId = "00000000-0000-4000-8000-000000000003";
          const copiedFile = path.join(approvalDir, `${copyId}.json`);
          await copyFile(originalFile, copiedFile);
          await chmod(copiedFile, 0o600);

          const copied = await harness.client.callTool({
            name: "parlor_reply",
            arguments: { roomId: "room", text: "approved", approval: copyId },
          });
          assert.equal(copied.isError, true);
          assert.deepEqual(harness.sends, []);

          const original = await harness.client.callTool({
            name: "parlor_reply",
            arguments: { roomId: "room", text: "approved", approval: originalId },
          });
          assert.equal(original.isError, false);
          assert.deepEqual(harness.sends, [{ roomId: "room", text: "approved" }]);
        } finally {
          await harness.close();
        }
      });
    }),
    { seed: propertySeed(17213), numRuns: 2 },
  );
});
