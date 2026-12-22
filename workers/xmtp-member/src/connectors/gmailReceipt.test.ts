import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { chmod, mkdtemp, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { GmailReceiptConnector } from "./gmailReceipt.ts";

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), { status: 200 });
}

test("GmailReceiptConnector rejects credentials if permissions are not 0600", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "gmail-insecure-"));
  const credFile = path.join(dir, "token.json");
  await writeFile(credFile, JSON.stringify({ access_token: "mock-token" }));
  await chmod(credFile, 0o644);

  const connector = new GmailReceiptConnector({ credentialPath: credFile });
  await assert.rejects(
    connector.fetch("email.receipt", {
      query: "from:12306",
      date_from: "2026-10-01",
      date_to: "2026-10-10",
    }),
    /insecure permissions/i
  );
});

test("GmailReceiptConnector searches message, extracts receipt, and sanitizes personal info", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "gmail-secure-"));
  const credFile = path.join(dir, "token.json");
  await writeFile(credFile, JSON.stringify({ access_token: "mock-token" }));
  await chmod(credFile, 0o600);

  const mockRawBody = [
    "铁路电子客票通知：",
    "乘车人电话：13812345678",
    "通知邮箱：buyer@private.com",
    "G102 次 08 车 12F 号 北京南 -> 上海虹桥，票价 553.00 元。",
    "其他机密商务信息：" + "私人行程安排。".repeat(30),
  ].join("\n");

  const mockFetch = async (url: any) => {
    const urlStr = String(url);
    if (urlStr.includes("/attachments/")) {
      return jsonResponse({ data: Buffer.from("synthetic PDF content").toString("base64url"), size: 21 });
    }
    if (urlStr.includes("/messages?")) {
      return jsonResponse({ messages: [{ id: "msg-123" }] });
    }
    if (urlStr.includes("/messages/msg-123")) {
      return jsonResponse({
        id: "msg-123",
        internalDate: "1790851200000",
        payload: {
          headers: [{ name: "Subject", value: "客票 13812345678 buyer@private.com" }],
          body: {
            data: Buffer.from(mockRawBody).toString("base64url"),
          },
          parts: [
            {
              filename: "buyer@private.com.pdf",
              body: {
                attachmentId: "att-1",
                size: 21,
              },
            },
          ],
        },
      });
    }
    throw new Error(`Unexpected url: ${urlStr}`);
  };

  const connector = new GmailReceiptConnector({
    credentialPath: credFile,
    fetchImpl: mockFetch,
  });

  const payload: any = await connector.fetch("email.receipt", {
    query: "from:12306 subject:电子客票",
    date_from: "2026-10-01",
    date_to: "2026-10-10",
  });

  assert.equal(payload.scope, "email.receipt");
  assert.equal(payload.subject, "客票 [PHONE] [EMAIL]");
  assert.equal(payload.attachment_name.includes("buyer@private.com"), false);
  assert.equal(payload.attachment_sha256, createHash("sha256").update("synthetic PDF content").digest("hex"));

  // 必须剔除手机号与邮箱
  assert.equal(payload.body_excerpt.includes("13812345678"), false);
  assert.equal(payload.body_excerpt.includes("buyer@private.com"), false);
  assert.equal(payload.body_excerpt.includes("[PHONE]"), true);
  assert.equal(payload.body_excerpt.includes("[EMAIL]"), true);

  // 长度不超过 500
  assert.equal(payload.body_excerpt.length <= 500, true);
});


test("GmailReceiptConnector cancels an overlarge attachment response instead of draining it into memory", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "gmail-oversize-"));
  const credFile = path.join(dir, "token.json");
  await writeFile(credFile, JSON.stringify({ access_token: "mock-token" }));
  await chmod(credFile, 0o600);

  let pulled = 0;
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({
    pull(controller) {
      pulled += 1;
      if (pulled <= 9) controller.enqueue(new Uint8Array(1024 * 1024));
      else controller.close();
    },
    cancel() {
      cancelled = true;
    },
  });
  const mockFetch = async (url: any) => {
    const urlStr = String(url);
    if (urlStr.includes("/attachments/")) {
      return new Response(stream, {
        status: 200,
        headers: { "content-length": String(9 * 1024 * 1024), "content-type": "application/json" },
      });
    }
    if (urlStr.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-123" }] });
    return jsonResponse({
      id: "msg-123",
      internalDate: "1790851200000",
      payload: {
        headers: [{ name: "Subject", value: "receipt" }],
        parts: [{ filename: "receipt.pdf", body: { attachmentId: "att-1", size: 1024 } }],
      },
    });
  };
  const connector = new GmailReceiptConnector({ credentialPath: credFile, fetchImpl: mockFetch as typeof fetch });
  await assert.rejects(connector.fetch("email.receipt", {
    query: "from:12306",
    date_from: "2026-10-01",
    date_to: "2026-10-10",
  }));
  assert.equal(cancelled, true);
  assert.ok(pulled <= 1, `oversize body was drained in ${pulled} pulls`);
});

test("GmailReceiptConnector rejects a truncated attachment whose decoded size differs from the declared size", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "gmail-truncated-attachment-"));
  const credFile = path.join(dir, "token.json");
  await writeFile(credFile, JSON.stringify({ access_token: "mock-token" }));
  await chmod(credFile, 0o600);

  const mockFetch = async (url: any) => {
    const urlStr = String(url);
    if (urlStr.includes("/attachments/")) {
      return jsonResponse({ data: Buffer.from("ab").toString("base64url"), size: 4 });
    }
    if (urlStr.includes("/messages?")) return jsonResponse({ messages: [{ id: "msg-123" }] });
    return jsonResponse({
      id: "msg-123",
      internalDate: "1790851200000",
      payload: {
        headers: [{ name: "Subject", value: "receipt" }],
        parts: [{ filename: "receipt.pdf", body: { attachmentId: "att-1", size: 4 } }],
      },
    });
  };
  const connector = new GmailReceiptConnector({ credentialPath: credFile, fetchImpl: mockFetch as typeof fetch });
  await assert.rejects(
    connector.fetch("email.receipt", {
      query: "from:12306",
      date_from: "2026-10-01",
      date_to: "2026-10-10",
    }),
    /attachment/i
  );
});
