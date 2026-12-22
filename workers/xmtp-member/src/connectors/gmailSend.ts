import { closeResponseBody, readJsonResponseBounded } from "../hubHttp.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "../textBoundary.ts";
import { validateGmailSendParams } from "./actionSchemas.ts";
import { readGoogleCredentials, usableToken } from "./googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "./http.ts";
import type { ActionReceipt, Connector, ExecuteContext } from "./types.ts";

const SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send";
const TOKEN_URL = "https://oauth2.googleapis.com/token";
const SEND_RESPONSE_MAX_BYTES = 64 * 1024;
const TOKEN_RESPONSE_MAX_BYTES = 64 * 1024;

export interface GmailSendConnectorOptions {
  credentialPath: string;
  fetchImpl?: typeof fetch;
  /** 单次 HTTP 调用超时（含 token 刷新）；默认 15s。 */
  timeoutMs?: number;
  /** 本凭据文件对应的账户 id；params.account 与之不符时 fail-closed。 */
  accountId?: string;
}

interface GmailCredentials {
  access_token?: string;
  refresh_token?: string;
  client_id?: string;
  client_secret?: string;
  /** epoch ms 或 ISO 字符串；缺省视为「不知道何时过期」，靠 401 兜底。 */
  expires_at?: number | string;
}

function failed(summary: string): ActionReceipt {
  return { status: "failed", summary };
}

function uncertain(summary: string): ActionReceipt {
  return { status: "uncertain", summary };
}

/** 头字段只允许可见 ASCII：request_id 是协议外输入，注入 CR/LF 即丢头。 */
function headerSafe(value: string): string {
  return /^[\x21-\x7E]{1,128}$/.test(value) ? value : "";
}

function encodeSubject(subject: string): string {
  // 一律 RFC2047 base64 编码：非 ASCII 与特殊字符都不需要手工折叠，
  // 且 schema 已保证无控制字符，编码后不可能产生头部注入。
  return `=?UTF-8?B?${Buffer.from(subject, "utf8").toString("base64")}?=`;
}

function encodeBodyBase64(body: string): string {
  const b64 = Buffer.from(body, "utf8").toString("base64");
  const lines: string[] = [];
  for (let i = 0; i < b64.length; i += 76) lines.push(b64.slice(i, i + 76));
  return lines.join("\r\n");
}

function assertSafeHeaderAddress(address: string): string {
  if (typeof address !== "string" || /[;<>:"\\()\s]/.test(address) || /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(address)) {
    throw new Error("unsafe_email_header");
  }
  if (/[\x00-\x1f\x7f,]/.test(address) || address.length === 0) {
    throw new Error("unsafe_email_header");
  }
  return address;
}

export function buildRawMessage(
  params: { to: string[]; cc?: string[]; bcc?: string[]; subject: string; body: string },
  requestId?: string
): string {
  if (!params || typeof params !== "object" || !Array.isArray(params.to) || params.to.length === 0) {
    throw new Error("invalid_email_params");
  }
  if ((params.cc !== undefined && !Array.isArray(params.cc)) || (params.bcc !== undefined && !Array.isArray(params.bcc))) {
    throw new Error("invalid_email_params");
  }
  if (typeof params.subject !== "string" || /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(params.subject)) {
    throw new Error("invalid_email_subject");
  }
  if (typeof params.body !== "string" || /(?![\t\r\n\u200c\u200d])[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(params.body)) {
    throw new Error("invalid_email_body");
  }
  const safeTo = params.to.map(assertSafeHeaderAddress);
  const safeCc = params.cc?.map(assertSafeHeaderAddress);
  const safeBcc = params.bcc?.map(assertSafeHeaderAddress);
  const headerLines = [
    `To: ${safeTo.join(", ")}`,
    ...(safeCc && safeCc.length > 0 ? [`Cc: ${safeCc.join(", ")}`] : []),
    ...(safeBcc && safeBcc.length > 0 ? [`Bcc: ${safeBcc.join(", ")}`] : []),
    `Subject: ${encodeSubject(params.subject)}`,
    "MIME-Version: 1.0",
    ...(requestId && headerSafe(requestId) ? [`X-MAPR-Request-Id: ${headerSafe(requestId)}`] : []),
    'Content-Type: text/plain; charset="UTF-8"',
    "Content-Transfer-Encoding: base64",
  ];
  return `${headerLines.join("\r\n")}\r\n\r\n${encodeBodyBase64(params.body)}`;
}

/**
 * gmail.send 写动作连接器：审批链批准后调用 users.messages.send。
 * 安全语义：0600 凭据缺失/损坏/权限过宽 → failed(auth_required)；
 * 4xx 前置失败 → failed；网络错误/超时/5xx/歧义响应 → uncertain，
 * 绝不自动重试（外部副作用可能已生效）。
 */
export class GmailSendConnector implements Connector {
  readonly id: string;
  readonly scopes = ["gmail.send"];
  readonly accountId?: string;
  private readonly credentialPath: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;

  constructor(options: GmailSendConnectorOptions) {
    if (!options || typeof options !== "object" || typeof options.credentialPath !== "string" || options.credentialPath.trim().length === 0 || /[\x00-\x1f\x7f]/.test(options.credentialPath) || hasUnicodeControlText(options.credentialPath)) {
      throw new Error("invalid_credential_path");
    }
    if (options.accountId !== undefined && options.accountId.trim().length === 0) {
      throw new Error("invalid_account_id");
    }
    assertValidGmailAccountId(options.accountId);
    this.id = options.accountId ? `gmail-send:${options.accountId}` : "gmail-send";
    this.credentialPath = options.credentialPath;
    this.fetchImpl = options.fetchImpl ?? fetch;
    this.timeoutMs = normalizeConnectorTimeoutMs(options.timeoutMs);
    this.accountId = options.accountId;
  }

  /** fetch 是数据披露接口——发信连接器只实现 execute。 */
  async fetch(scope: string): Promise<never> {
    throw new Error(`Unsupported scope: ${scope}`);
  }

  private async loadCredentials(): Promise<GmailCredentials | null> {
    let raw: Record<string, unknown>;
    try {
      raw = await readGoogleCredentials(this.credentialPath);
    } catch {
      return null;
    }
    if (typeof raw.access_token !== "string" && typeof raw.refresh_token !== "string") {
      return null;
    }
    return raw as GmailCredentials;
  }

  private canRefresh(creds: GmailCredentials): boolean {
    return (
      usableToken(creds.refresh_token) &&
      usableToken(creds.client_id) &&
      usableToken(creds.client_secret)
    );
  }

  private tokenExpired(creds: GmailCredentials, now: number): boolean {
    if (creds.expires_at === undefined) return false;
    if (typeof creds.expires_at !== "number" && typeof creds.expires_at !== "string") return true;
    const ms =
      typeof creds.expires_at === "number" ? creds.expires_at : Date.parse(creds.expires_at);
    if (!Number.isFinite(ms)) return true;
    return Number.isFinite(ms) && ms <= now + 30_000;
  }

  /** 刷新 access token；失败返回 null。任何错误都不把 secret/token 写日志或返回值。 */
  private async refreshAccessToken(creds: GmailCredentials): Promise<string | null> {
    if (!this.canRefresh(creds)) return null;
    try {
      const res = await this.fetchImpl(TOKEN_URL, connectorFetchInit({
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          grant_type: "refresh_token",
          refresh_token: creds.refresh_token!,
          client_id: creds.client_id!,
          client_secret: creds.client_secret!,
        }).toString(),
      }, this.timeoutMs));
      if (!res.ok) {
        await closeResponseBody(res);
        return null;
      }
      const data: any = await readJsonResponseBounded(res, TOKEN_RESPONSE_MAX_BYTES);
      if (!data || typeof data !== "object" || !Object.hasOwn(data, "access_token")) return null;
      return usableToken(data?.access_token) ? data.access_token : null;
    } catch {
      return null;
    }
  }

  /** 取可用 token：过期先刷新；返回 null = 需要主人重新授权。 */
  private async accessToken(creds: GmailCredentials): Promise<{ token: string; refreshed: boolean } | null> {
    const directToken = usableToken(creds.access_token) ? creds.access_token : null;
    if (directToken && !this.tokenExpired(creds, Date.now())) {
      if (hasInvalidExpiryString(creds)) return this.refreshOrNull(creds);
      return { token: directToken, refreshed: false };
    }
    const refreshed = await this.refreshAccessToken(creds);
    if (refreshed) return { token: refreshed, refreshed: true };
    return directToken && !this.canRefresh(creds) && !hasInvalidExpiryString(creds)
      ? { token: directToken, refreshed: false } // 无刷新条件时拿现有 token 试一次——可能服务端仍有效
      : null;
  }

  private async refreshOrNull(creds: GmailCredentials): Promise<{ token: string; refreshed: boolean } | null> {
    const refreshed = await this.refreshAccessToken(creds);
    return refreshed ? { token: refreshed, refreshed: true } : null;
  }

  private async postSend(raw: string, token: string): Promise<Response> {
    return this.fetchImpl(SEND_URL, connectorFetchInit({
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ raw }),
    }, this.timeoutMs));
  }

  async execute(
    action: string,
    params: Record<string, unknown>,
    context?: ExecuteContext
  ): Promise<ActionReceipt> {
    if (action !== "gmail.send") return failed("unsupported_action");
    const check = validateGmailSendParams(params);
    if (!check.ok) return failed(`invalid_params:${check.reason}`);
    const requestedAccount = Object.hasOwn(params, "account") && typeof params.account === "string" ? params.account : undefined;
    if (requestedAccount !== this.accountId) {
      return failed("unknown_account");
    }

    const creds = await this.loadCredentials();
    if (!creds) return failed("auth_required");
    const resolved = await this.accessToken(creds);
    if (!resolved) return failed("auth_required");
    let token = resolved.token;
    const didRefresh = resolved.refreshed;

    const raw = Buffer.from(
      buildRawMessage(
        {
          to: params.to as string[],
          cc: params.cc as string[] | undefined,
          bcc: params.bcc as string[] | undefined,
          subject: params.subject as string,
          body: params.body as string,
        },
        context?.request_id
      ),
      "utf8"
    ).toString("base64url");

    let res: Response;
    try {
      res = await this.postSend(raw, token);
      if (res.status === 401) {
        // 服务端判 token 失效：尚未刷新过且有刷新条件就刷一次重试，否则直接收 auth_required。
        await closeResponseBody(res);
        if (didRefresh) return failed("auth_required");
        const refreshed = await this.refreshAccessToken(creds);
        if (!refreshed) return failed("auth_required");
        token = refreshed;
        res = await this.postSend(raw, token);
        if (res.status === 401) {
          await closeResponseBody(res);
          return failed("auth_required");
        }
      }
    } catch (err: any) {
      const name = err && typeof err === "object" ? String(err.name) : "";
      return uncertain(name === "TimeoutError" || name === "AbortError" ? "timeout" : "network_error");
    }

    if (res.status >= 200 && res.status < 300) {
      if (res.redirected) { await closeResponseBody(res); return uncertain("redirect_blocked"); }
      let data: any; try { data = await readJsonResponseBounded(res, SEND_RESPONSE_MAX_BYTES); } catch { return uncertain("unreadable_response"); }
      if (!data || typeof data !== "object" || !Object.hasOwn(data, "id")) return uncertain("missing_message_id");
      const messageId = typeof data?.id === "string" && /^[\x21-\x7E]{1,256}$/.test(data.id) ? data.id : null;
      if (!messageId) return uncertain("missing_message_id");
      return { status: "executed", external_id: messageId, summary: "sent" };
    }
    await closeResponseBody(res);
    if (res.status === 400 || res.status === 401 || res.status === 403) {
      return failed(res.status === 401 ? "auth_required" : `gmail_rejected_${res.status}`);
    }
    return uncertain(`gmail_status_${res.status}`);
  }
}

function hasInvalidExpiryString(creds: GmailCredentials): boolean {
  return typeof creds.expires_at === "string" && strictIsoTimestampMs(creds.expires_at) === null;
}

function assertValidGmailAccountId(accountId: string | undefined): void {
  if (accountId === undefined) return;
  if (
    typeof accountId !== "string" ||
    accountId !== accountId.trim() ||
    accountId === "." ||
    accountId === ".." ||
    /[/\\\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(accountId)
  ) {
    throw new Error("invalid_account_id");
  }
}
