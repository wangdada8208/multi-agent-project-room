import { createHash } from "node:crypto";
import { closeResponseBody, readJsonResponseBounded } from "../hubHttp.ts";
import { isDateRange } from "../envelope.ts";
import { hasUnicodeControlText } from "../textBoundary.ts";
import { loadGoogleAccessToken } from "./googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "./http.ts";
import { excerpt } from "./redact.ts";
import type { Connector, EmailReceiptConstraints, EmailReceiptPayload } from "./types.ts";

const GMAIL_LIST_RESPONSE_MAX_BYTES = 1024 * 1024;
const GMAIL_MESSAGE_RESPONSE_MAX_BYTES = 8 * 1024 * 1024;
const GMAIL_ATTACHMENT_RESPONSE_MAX_BYTES = 8 * 1024 * 1024;
const GMAIL_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024;
const GMAIL_ATTACHMENT_ID_RE = /^[\x21-\x7E]{1,512}$/;

function requiredAttachmentSize(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new Error("Receipt attachment size metadata is missing or invalid");
  }
  if (value > GMAIL_ATTACHMENT_MAX_BYTES) throw new Error("Receipt attachment is too large");
  return value;
}

function optionalAttachmentSize(value: unknown): number | null {
  return value === undefined ? null : requiredAttachmentSize(value);
}

function decodeStrictBase64Url(encoded: string, invalidMessage: string): Buffer {
  if (!/^[A-Za-z0-9_-]*={0,2}$/.test(encoded)) throw new Error(invalidMessage);
  const unpadded = encoded.replace(/=+$/, "");
  const paddingLength = encoded.length - unpadded.length;
  const expectedPadding = (4 - (unpadded.length % 4)) % 4;
  if (unpadded.length % 4 === 1 || (paddingLength > 0 && paddingLength !== expectedPadding)) {
    throw new Error(invalidMessage);
  }
  const bytes = Buffer.from(encoded, "base64url");
  if (bytes.toString("base64url") !== unpadded) throw new Error(invalidMessage);
  return bytes;
}

function decodeAttachmentBase64Url(encoded: string): Buffer {
  return decodeStrictBase64Url(encoded, "Receipt attachment encoding is invalid");
}

export interface GmailReceiptConnectorOptions {
  credentialPath: string;
  fetchImpl?: typeof fetch;
  /** 单次 HTTP 调用超时；默认 15s，最大 60s。 */
  timeoutMs?: number;
  /** 本凭据文件对应的账户 id；路由按 accountId 精确匹配（WP7 多账户）。 */
  accountId?: string;
}

export class GmailReceiptConnector implements Connector {
  readonly id: string;
  readonly scopes = ["email.receipt"];
  readonly accountId?: string;
  private readonly credentialPath: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;

  constructor(options: GmailReceiptConnectorOptions) {
    assertGmailConstructorOptions(options);
    this.id = options.accountId ? `gmail-receipt:${options.accountId}` : "gmail-receipt";
    assertValidGmailCredentialPath(options?.credentialPath);
    this.credentialPath = options.credentialPath;
    this.fetchImpl = options.fetchImpl ?? fetch;
    this.timeoutMs = normalizeConnectorTimeoutMs(options.timeoutMs);
    this.accountId = options.accountId;
  }

  async fetch(scope: string, constraints: unknown): Promise<EmailReceiptPayload> {
    if (scope !== "email.receipt") {
      throw new Error(`Unsupported scope: ${scope}`);
    }
    const { query, date_from, date_to } = (constraints || {}) as EmailReceiptConstraints;
    if (typeof query !== "string" || !query.trim() || query.length > 200 || /[\x00-\x1F\x7F]/.test(query) ||
        hasUnicodeControlText(query) || !isDateRange({ date_from, date_to })) {
      throw new Error("Invalid receipt query constraints");
    }
    const token = await loadGoogleAccessToken(this.credentialPath);

    const qParts = [query || ""];
    if (date_from) qParts.push(`after:${date_from}`);
    if (date_to) qParts.push(`before:${date_to}`);
    const q = encodeURIComponent(qParts.join(" ").trim());

    const listRes = await this.fetchImpl(
      `https://gmail.googleapis.com/gmail/v1/users/me/messages?q=${q}&maxResults=1`,
      connectorFetchInit({
        headers: { Authorization: `Bearer ${token}` },
      }, this.timeoutMs)
    );
    if (!listRes.ok) {
      await closeResponseBody(listRes);
      throw new Error(`Gmail list messages failed: ${listRes.status}`);
    }
    const listData: any = await readJsonResponseBounded(listRes, GMAIL_LIST_RESPONSE_MAX_BYTES);
    const msgId = listData?.messages?.[0]?.id;
    if (typeof msgId !== "string" || !/^[\x21-\x7E]{1,128}$/.test(msgId) || msgId === "." || msgId === "..") {
      throw new Error("No matching receipt email found");
    }

    const msgRes = await this.fetchImpl(
      `https://gmail.googleapis.com/gmail/v1/users/me/messages/${encodeURIComponent(msgId)}?format=full`,
      connectorFetchInit({
        headers: { Authorization: `Bearer ${token}` },
      }, this.timeoutMs)
    );
    if (!msgRes.ok) {
      await closeResponseBody(msgRes);
      throw new Error(`Gmail get message failed: ${msgRes.status}`);
    }
    const msgData: any = await readJsonResponseBounded(msgRes, GMAIL_MESSAGE_RESPONSE_MAX_BYTES);

    const headers = Array.isArray(msgData?.payload?.headers) ? msgData.payload.headers : [];
    const subjectHeader = headers.find((h: any) => isOwnSubjectHeader(h));
    const subject = typeof subjectHeader?.value === "string" ? subjectHeader.value : "无主题";

    const rawInternalDate = msgData?.internalDate;
    const internalMs = typeof rawInternalDate === "number"
      ? rawInternalDate
      : typeof rawInternalDate === "string" && /^\d+$/.test(rawInternalDate)
        ? Number(rawInternalDate)
        : Number.NaN;
    if (!Number.isSafeInteger(internalMs) || internalMs < 0 || internalMs > 8.64e15) {
      throw new Error("Gmail receipt timestamp is malformed");
    }
    const internalDate = new Date(internalMs).toISOString();

    const parts: any[] = [];
    function collect(part: any, depth = 0): void {
      if (!part) return;
      if (depth > 16 || parts.length >= 512) throw new Error("Gmail message MIME tree is too large");
      parts.push(part);
      if (part.parts === undefined) return;
      if (!Array.isArray(part.parts)) throw new Error("Gmail message MIME tree is malformed");
      for (const nested of part.parts) collect(nested, depth + 1);
    }
    collect(msgData?.payload);
    for (const part of parts) {
      if (!part.filename && part.body?.data !== undefined && typeof part.body.data !== "string") {
        throw new Error("Gmail message body encoding is invalid");
      }
    }
    const rawBody = parts.filter(p => !p.filename && p.body?.data)
      .map(p => decodeStrictBase64Url(p.body.data, "Gmail message body encoding is invalid").toString("utf8")).join("\n");

    let attachmentName: string | null = null;
    let attachmentSha256: string | null = null;
    {
      for (const part of parts) {
        if (typeof part?.filename === "string" && part.filename.length > 0) {
          if (part.body?.attachmentId === "." || part.body?.attachmentId === "..") {
            throw new Error("Receipt attachment id is malformed");
          }
          attachmentName = excerpt(part.filename, 200);
          const declaredSize = requiredAttachmentSize(part.body?.size);
          let encoded = part.body?.data;
          let responseSize: number | null = null;
          if (!encoded && part.body?.attachmentId) {
            const attachmentId = part.body.attachmentId;
            if (typeof attachmentId !== "string" || !GMAIL_ATTACHMENT_ID_RE.test(attachmentId)) {
              throw new Error("Receipt attachment id is malformed");
            }
            const attachmentResponse = await this.fetchImpl(
              `https://gmail.googleapis.com/gmail/v1/users/me/messages/${encodeURIComponent(msgId)}/attachments/${encodeURIComponent(attachmentId)}`,
              connectorFetchInit({ headers: { Authorization: `Bearer ${token}` } }, this.timeoutMs),
            );
            if (!attachmentResponse.ok) {
              await closeResponseBody(attachmentResponse);
              throw new Error(`Gmail attachment request failed: ${attachmentResponse.status}`);
            }
            const attachmentBody = await readJsonResponseBounded(attachmentResponse, GMAIL_ATTACHMENT_RESPONSE_MAX_BYTES) as any;
            encoded = attachmentBody?.data;
            responseSize = optionalAttachmentSize(attachmentBody?.size);
          }
          if (typeof encoded !== "string" || encoded.length > 7 * 1024 * 1024) {
            throw new Error("Receipt attachment data is missing or too large");
          }
          const bytes = decodeAttachmentBase64Url(encoded);
          if (bytes.length > 5 * 1024 * 1024) throw new Error("Receipt attachment is too large");
          if (bytes.length !== declaredSize || (responseSize !== null && bytes.length !== responseSize)) {
            throw new Error("Receipt attachment size mismatch");
          }
          attachmentSha256 = createHash("sha256").update(bytes).digest("hex");
          break;
        }
      }
    }

    return {
      scope: "email.receipt",
      subject: excerpt(subject, 200),
      sent_at: internalDate,
      attachment_name: attachmentName,
      attachment_sha256: attachmentSha256,
      body_excerpt: excerpt(rawBody, 500),
    };
  }
}

function assertValidGmailCredentialPath(credentialPath: unknown): void {
  if (typeof credentialPath !== "string" || credentialPath.trim().length === 0 || hasUnicodeControlText(credentialPath)) {
    throw new Error("Invalid credential file path");
  }
}

function assertGmailConstructorOptions(options: unknown): asserts options is GmailReceiptConnectorOptions {
  if (!options || typeof options !== "object") throw new Error("Invalid credential file path");
  const acct = (options as GmailReceiptConnectorOptions).accountId;
  if (acct !== undefined && (typeof acct !== "string" || acct.trim().length === 0 || acct.length > 128 || hasUnicodeControlText(acct))) {
    throw new Error("Invalid Gmail account id");
  }
}

function isOwnSubjectHeader(h: unknown): h is { name: string; value?: unknown } {
  return Boolean(
    h && typeof h === "object" && Object.hasOwn(h, "name") && Object.hasOwn(h, "value") &&
    typeof (h as { name: unknown }).name === "string" && (h as { name: string }).name.toLowerCase() === "subject"
  );
}
