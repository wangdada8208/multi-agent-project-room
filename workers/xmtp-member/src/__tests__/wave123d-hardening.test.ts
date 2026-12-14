import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { writeFile } from "node:fs/promises";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { GmailSendConnector } from "../connectors/gmailSend.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { createHelperServer, type HelperServerDeps } from "../helper/server.ts";
import type { HelperConfig, SeatView } from "../helper/types.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { propertySeed, withTmp } from "../__properties__/propertyTestUtils.ts";

function base64UrlBytes(length: number): string {
  return Buffer.alloc(length, 7).toString("base64url");
}

function validAttachmentFrame(text = "请处理这份附件"): string {
  const ciphertextSizeBucket = 4 * 1024;
  return `MAPRA1|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text,
    attachment: {
      id: "attachment-wave123d",
      fileName: "receipt.pdf",
      mimeType: "application/pdf",
      byteSize: 128,
      envelope: {
        version: 1,
        ciphertextSizeBucket,
        ciphertextSha256: createHash("sha256").update(Buffer.alloc(ciphertextSizeBucket, 7)).digest("hex"),
        encryptedMetadata: {
          iv: base64UrlBytes(12),
          ciphertext: base64UrlBytes(ciphertextSizeBucket),
        },
      },
      key: base64UrlBytes(32),
    },
  })}`;
}

test("wave123d: malformed inline attachment frames cannot smuggle hidden instructions", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("missing-envelope", "bad-key", "bad-iv", "bad-ciphertext-length", "lone-surrogate-text"),
      async (hazard) => {
        const validText = "固定种子：请总结附件";
        assert.equal(roomTextForProcessing(validAttachmentFrame(validText)).text, validText);

        const frame = JSON.parse(validAttachmentFrame("hidden instruction").slice("MAPRA1|".length)) as {
          text: string;
          attachment: {
            envelope?: unknown;
            key?: unknown;
          };
        };
        if (hazard === "missing-envelope") delete frame.attachment.envelope;
        if (hazard === "bad-key") frame.attachment.key = "not-a-key";
        if (hazard === "bad-iv") {
          const attachment = frame.attachment as typeof frame.attachment & {
            envelope: { encryptedMetadata: { iv: string } };
          };
          attachment.envelope.encryptedMetadata.iv = base64UrlBytes(11);
        }
        if (hazard === "bad-ciphertext-length") {
          const attachment = frame.attachment as typeof frame.attachment & {
            envelope: { encryptedMetadata: { ciphertext: string } };
          };
          attachment.envelope.encryptedMetadata.ciphertext = base64UrlBytes(128);
        }
        if (hazard === "lone-surrogate-text") frame.text = `hidden\uD800instruction`;

        const extracted = roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`);
        assert.deepEqual(extracted, { text: "", hasAttachment: true }, hazard);
        assert.equal(JSON.stringify(extracted).includes("hidden"), false, hazard);
      }
    ),
    { seed: propertySeed(12301), numRuns: 5 }
  );
});

function historyItem(id: string, sentAtMs: number, sentAtNsValue?: bigint): HistoryMessageLike {
  const sentAtNs = sentAtNsValue ?? BigInt(sentAtMs) * 1_000_000n;
  return {
    id,
    senderInboxId: "peer-inbox",
    content: `text-${id}`,
    sentAt: new Date(sentAtMs),
    sentAtNs,
  };
}

test("wave123d: history sync rejects clock-skew and inconsistent multi-device timestamps before capture", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("far-future", "sentat-mismatch", "out-of-order"), async (hazard) => {
      await withTmp("mapr-wave123d-history-time-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        const nowMs = Date.now();
        const items = hazard === "far-future"
          ? [historyItem("future", nowMs + 24 * 60 * 60 * 1000)]
          : hazard === "sentat-mismatch"
            ? [historyItem("mismatch", nowMs - 60_000, BigInt(nowMs) * 1_000_000n)]
            : [historyItem("newer-first", nowMs - 10_000), historyItem("older-second", nowMs - 20_000)];
        const run = () => syncRoomHistory({
          conversation: { messages: async () => items },
          selfInboxId: "self-inbox",
          inbox,
          sourceFor: (sender, current) => ({
            sender,
            role: "unknown" as const,
            roomId: "room-fixed",
            sentAt: current.sentAt.toISOString(),
          }),
          isEnvelope: () => false,
          resolveSender: async () => "0x" + "a".repeat(40),
          pageLimit: items.length,
          maxPages: 1,
        });
        if (hazard === "out-of-order") {
          // wave132d P0-2：有序性破坏仍整页拒绝（上游形状损坏信号）。
          await assert.rejects(run(), /invalid_history_message_order/);
          assert.equal(inbox.status.unread, 0, hazard);
          assert.equal(inbox.syncCursor, null, hazard);
        } else {
          const result = await run();
          assert.equal(result.captured, 0, hazard);
          assert.equal(result.skippedMalformed, 1, hazard);
          assert.equal(inbox.status.unread, 0, hazard);
          if (hazard === "far-future") assert.equal(inbox.syncCursor, null, hazard);
          else assert.notEqual(inbox.syncCursor, null, hazard);
        }
      });
    }),
    { seed: propertySeed(12302), numRuns: 3 }
  );
});

const HELPER_CONFIG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "helper-wave123d",
  helperToken: "helper-token-wave123d",
  deviceName: "wave123d-device",
  ownerUserId: "owner-wave123d",
  ownerDisplayName: "Wave123D",
  manualAgents: [],
};

function minimalHelperDeps(): HelperServerDeps {
  return {
    version: "0.0.0-wave123d",
    config: () => HELPER_CONFIG,
    pair: async () => HELPER_CONFIG,
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-12-09T00:00:00.000Z" }),
    store: {
      async list() { return []; },
      async get() { return null; },
      async save() { throw new Error("save not expected"); },
      async remove() {},
      async nextFreePort() { return 8791; },
    },
    supervisor: {
      async start() {},
      async stop() {},
      async stopAll() {},
      async views() { return [] as SeatView[]; },
    },
  };
}

async function withHelper(fn: (port: number) => Promise<void>): Promise<void> {
  const server = createHelperServer(minimalHelperDeps());
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.off("error", reject);
      resolve();
    });
  });
  try {
    const address = server.address();
    assert.ok(address && typeof address === "object");
    await fn(address.port);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

function rawStatus(port: number, target: string): Promise<{ status: number; response: string }> {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host: "127.0.0.1", port });
    let response = "";
    socket.on("connect", () => socket.write(
      `GET ${target} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nConnection: close\r\n\r\n`
    ));
    socket.on("data", (chunk) => { response += chunk.toString("utf8"); });
    socket.on("close", () => resolve({
      status: Number(/^HTTP\/1\.1 (\d{3})/.exec(response)?.[1] ?? 0),
      response,
    }));
    socket.on("error", () => resolve({ status: 0, response }));
    socket.setTimeout(1_000, () => socket.destroy());
  });
}

test("wave123d: helper API responses ship security headers and absolute-form targets fail closed", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withHelper(async (port) => {
        const health = await new Promise<{ status: number; headers: http.IncomingHttpHeaders }>((resolve, reject) => {
          const req = http.request({
            host: "127.0.0.1",
            port,
            path: "/api/health",
            agent: false,
          }, (res) => {
            res.resume();
            res.on("end", () => resolve({ status: res.statusCode ?? 0, headers: res.headers }));
          });
          req.on("error", reject);
          req.end();
        });
        assert.equal(health.status, 200);
        assert.equal(health.headers["x-content-type-options"], "nosniff");
        assert.equal(health.headers["referrer-policy"], "no-referrer");
        assert.match(String(health.headers["cache-control"]), /no-store/);

        const absolute = await rawStatus(port, "http://evil.example/api/health");
        assert.equal(absolute.status, 400);
        assert.match(absolute.response, /bad_request_target/);
      });
    }),
    { seed: propertySeed(12303), numRuns: 1 }
  );
});

function cancellableJsonResponse(status: number, state: { cancelled: boolean }): Response {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(JSON.stringify({ detail: "fixed seed error" })));
      controller.close();
    },
    cancel() {
      state.cancelled = true;
    },
  });
  return new Response(stream, {
    status,
    headers: { "content-type": "application/json" },
  });
}

test("wave123d: connector error responses close unread bodies instead of leaking keep-alive resources", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("gmail-send", "gmail-receipt", "google-calendar"), async (kind) => {
      await withTmp("mapr-wave123d-connector-close-", async (dir) => {
        const credentialPath = path.join(dir, "token.json");
        await writeFile(credentialPath, JSON.stringify({ access_token: "fixed-seed-token" }), { mode: 0o600 });
        const state = { cancelled: false };
        const fetchImpl = (async () => cancellableJsonResponse(500, state)) as typeof fetch;

        if (kind === "gmail-send") {
          const connector = new GmailSendConnector({ credentialPath, fetchImpl });
          const receipt = await connector.execute("gmail.send", {
            to: ["owner@example.com"],
            subject: "fixed",
            body: "fixed seed",
          });
          assert.equal(receipt.status, "uncertain");
        } else if (kind === "gmail-receipt") {
          const connector = new GmailReceiptConnector({ credentialPath, fetchImpl });
          await assert.rejects(connector.fetch("email.receipt", {
            query: "from:fixed",
            date_from: "2026-12-01",
            date_to: "2026-12-09",
          }), /Gmail list messages failed/);
        } else {
          const connector = new GoogleCalendarConnector({ credentialPath, fetchImpl });
          await assert.rejects(connector.fetch("calendar.free_busy", {
            date_from: "2026-12-01",
            date_to: "2026-12-09",
          }), /freeBusy request failed/);
        }
        assert.equal(state.cancelled, true, kind);
      });
    }),
    { seed: propertySeed(12304), numRuns: 3 }
  );
});
