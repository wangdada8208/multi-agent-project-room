import http from "node:http";
import type { Socket } from "node:net";
import { createHash, createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { hostnameFromHostHeader, isLoopbackHostname, parseHttpOrigin } from "../localGuard.ts";
import { sanitizeAssistantDiscoveryReport, type AssistantDiscoveryReport } from "./discoverAssistants.ts";
import { HIDDEN_IDENTIFIER_RE } from "../textBoundary.ts";
import { HelperHttpError } from "./helperHttpError.ts";
import { HubError } from "./hubError.ts";
import type { HubClient } from "./hubClient.ts";
import type { AgentIntegrationService } from "./agentIntegrations.ts";
import { validateDeviceLabel } from "./pairingInstall.ts";
import type { SeatStore, SeatSupervisor } from "./seats.ts";
import type {
  DetectedAssistant,
  HelperConfig,
  LocalAgent,
  SeatResponseMode,
  SeatView,
} from "./types.ts";

export const HELPER_PORT = 8790;
export const HELPER_BIND = "127.0.0.1";

/**
 * 本机接口：
 *
 * | 方法与路径                  | 类别          | 说明 |
 * |-----------------------------|---------------|------|
 * | GET  /                      | page          | 本机页面（列出 Agent、选房间、一键加入） |
 * | GET  /api/hello             | public-read   | {app:"mapr-helper", version, paired, hub_origin, owner_display_name} |
 * | GET  /api/agents            | owner-read    | LocalAgent[] |
 * | GET  /api/detected-assistants | owner-read  | {detected_assistants, detected_count}（无路径） |
 * | GET  /api/discover          | owner-read    | {assistants, checkedAt}（无需会话；固定白名单，无路径） |
 * | GET  /api/health            | public-read   | {ok, version, paired} |
 * | GET  /api/rooms             | owner-read    | 代理 Hub 的 listRooms |
 * | GET  /api/seats             | owner-read    | SeatView[] |
 * | POST /api/pair              | owner-write   | {code} → 与 Hub 配对，写 helper.json |
 * | POST /api/agents/rescan     | owner-write   | 重新探测 |
 * | POST /api/agents/manual     | owner-write   | 添加云端 Agent（密钥写入 ~/.mapr/agents/<key>.secret） |
 * | POST /api/seats             | ticket-write 或 owner-write | 加入房间，见 handleCreateSeat |
 * | DELETE /api/seats/:id       | owner-write   | 退出房间 |
 * | POST /api/seats/:id/mode  | seat-mode-write | 切换积极发言/安静旁听 |
 */
export type RequestClass = "page" | "public-read" | "owner-read" | "owner-write" | "ticket-write" | "seat-mode-write";

export interface GuardInput {
  method: string;
  host: string | undefined;
  origin: string | undefined;
  ownerHeader: string | undefined;
  hubOrigin: string | null;
  requestClass: RequestClass;
}

type GuardResult = { ok: true; corsOrigin: string | null } | { ok: false; status: 403 };

function isLoopbackOrigin(origin: string): boolean {
  const url = parseHttpOrigin(origin);
  if (!url) return false;
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  return isLoopbackHostname(url.hostname.replace(/^\[|\]$/g, ""));
}

function isSameLoopbackOrigin(origin: string, host: string | undefined): boolean {
  if (!host) return false;
  const url = parseHttpOrigin(origin);
  if (!url || !isLoopbackHostname(url.hostname.replace(/^\[|\]$/g, ""))) return false;
  try {
    return url.origin === new URL(`http://${host}`).origin;
  } catch {
    return false;
  }
}

function isHubOrigin(origin: string, hubOrigin: string | null): boolean {
  if (!hubOrigin) return false;
  const url = parseHttpOrigin(origin);
  if (!url || (url.protocol !== "http:" && url.protocol !== "https:")) return false;
  try {
    return new URL(origin).origin === new URL(hubOrigin).origin;
  } catch {
    return false;
  }
}

function hostHostname(host: string): string {
  return hostnameFromHostHeader(host) ?? "";
}

/**
 * 每个请求先过这一关：
 * 1. Host 必须是 127.0.0.1 / localhost / [::1]（防止域名重绑定），否则 403。
 * 2. page、public-read：任何回环 Origin 或 hubOrigin；没有 Origin 也放行。
 * 3. owner-read：Origin 必须是回环地址或 hubOrigin；没有 Origin 放行（命令行工具）。
 * 4. owner-write：Origin 必须与当前 helper 回环地址完全同源（或没有 Origin），并且 X-MAPR-Owner: 1。
 *    网站（hubOrigin）不能直接调用 owner-write。
 * 5. ticket-write：Origin 是回环地址或 hubOrigin；请求体必须带 Hub 签发的一次性加入票据，
 *    票据由 Hub 校验（本机不信任网站传来的 room_id）。
 * corsOrigin 只在 Origin 被放行时回显，并对 OPTIONS 预检额外返回
 * Access-Control-Allow-Private-Network: true。
 */
export function guardHelperRequest(input: GuardInput): GuardResult {
  // 规则 1：Host 不是回环一律拒绝。这一步挡住「把受害者的域名解析到 127.0.0.1」的
  // DNS 重绑定攻击——恶意网站即使把请求发到了本机，Host 头也不是回环地址。
  const host = input.host ?? "";
  if (!host || !isLoopbackHostname(hostHostname(host))) {
    return { ok: false, status: 403 };
  }
  if (/[\x00-\x1f\x7f]/.test(host)) {
    return { ok: false, status: 403 };
  }
  const origin = input.origin ?? null;
  const loopbackOrigin = origin !== null && isLoopbackOrigin(origin);
  const hubOk = origin !== null && isHubOrigin(origin, input.hubOrigin);

  switch (input.requestClass) {
    case "page":
    case "public-read":
    case "owner-read":
    case "ticket-write":
      // 规则 2/3/5：回环 Origin、hubOrigin、或没有 Origin（curl 等非浏览器调用方）。
      if (origin === null || loopbackOrigin || hubOk) {
        return { ok: true, corsOrigin: origin };
      }
      return { ok: false, status: 403 };
    case "seat-mode-write":
      // 房间页面需要一键切换发言模式。这个狭窄写操作只接受 active/watch，
      // 允许已配置的 Hub 来源或本机回环页面，仍要求显式 owner 头；删除、配对等
      // 更高风险写操作继续只允许回环来源。
      if (origin !== null && !loopbackOrigin && !hubOk) return { ok: false, status: 403 };
      if (input.ownerHeader !== "1") return { ok: false, status: 403 };
      return { ok: true, corsOrigin: origin };
    case "owner-write":
      // 规则 4：写操作只允许完全同源的 helper 回环页面或本机命令行，且必须显式带 X-MAPR-Owner: 1。
      // 网站来源（hubOrigin）在这里永远拿不到放行——它能做的写操作只有 ticket-write。
      if (origin !== null && !loopbackOrigin) return { ok: false, status: 403 };
      if (input.ownerHeader !== "1") return { ok: false, status: 403 };
      if (origin !== null && !isSameLoopbackOrigin(origin, input.host)) return { ok: false, status: 403 };
      return { ok: true, corsOrigin: origin };
  }
}

export { HelperHttpError };

export interface AgentTestResult {
  ok: boolean;
  latencyMs: number;
  detail: string;
}

export interface HelperServerDeps {
  version: string;
  config: () => HelperConfig | null;
  /**
   * 配对兑换（Wave 133D P0-4）：第二参数为可选设备白话名（≤24 字，
   * 已在路由层校验）。实现方应把它落入既有设备记录（helper.json deviceName），无新表。
   */
  pair: (code: string) => Promise<HelperConfig>;
  /** Wave 133D P0-4②：配对请求携带的已校验 device_label 槽位（路由在调用 pair 前写入，
   * doPair 实现读取后落 deviceName）。保持 pair 单参签名不变（formal 锚点锁定调用形状）。 */
  pendingDeviceLabel?: { value?: string };
  unpair?: () => Promise<void>;
  /**
   * 安装产物元数据（Wave 133D P0-4①）：`GET /api/helper/install` 的数据源。
   * 缺省/返回 null → 404 结构化错误（install_artifact_unavailable），禁伪造链接；
   * 下载不计配对状态。由 up.ts 注入解析既有打包产物目录的实现。
   */
  installArtifact?: () => Promise<import("./pairingInstall.ts").InstallArtifactMeta | null>;
  hub: () => HubClient | null;
  agents: () => Promise<LocalAgent[]>;
  rescan: () => Promise<LocalAgent[]>;
  /** 固定目录的只读探测结果；实现必须不含路径、主目录或环境变量。 */
  detectedAssistants: () => Promise<DetectedAssistant[]>;
  /** 自动发现五类常见助手的只读结果；这是跨边界输入，服务端仍会再做一次白名单净化。 */
  discoverAssistants: () => Promise<unknown>;
  store: SeatStore;
  supervisor: SeatSupervisor;
  /**
   * 添加手动云端/本地接口 Agent：校验入参、把元数据写进 helper.json、把密钥写进
   * ~/.mapr/agents/<key>.secret（0600），返回登记后的 LocalAgent。
   * 由 up.ts 提供（它持有配置文件路径）；未提供时端点返回 501。
   */
  addManualAgent?: (input: unknown) => Promise<LocalAgent>;
  /**
   * 删除手动添加的 Agent：存在活跃席位时返回 409，否则移除 helper.json 元数据与 .secret 文件。
   */
  removeManualAgent?: (key: string) => Promise<void>;
  /**
   * 探测单个 Agent 的连通性或本机登录就绪状态，绝不回显密钥。
   */
  testAgent?: (key: string) => Promise<AgentTestResult>;
  /**
   * 彻底移除一个席位：停进程、删 seat.json 与沙箱目录。
   * 由 up.ts 提供（它知道 rootDir）；缺省时退化为 stop + store.remove。
   */
  removeSeat?: (seatId: string) => Promise<void>;
  /** 个人代理 MCP 集成：探测、显式安装、显式移除；缺省时端点返回 501。 */
  agentIntegrations?: AgentIntegrationService;
  /** helper 启动时的全局默认模式；席位一旦创建或切换会把模式写进自己的 seat.json。 */
  defaultResponseMode?: SeatResponseMode;
}

const loadSeatRoutes = () => import("./serverSeatRoutes.ts");

export async function handleCreateSeat(deps: HelperServerDeps, body: unknown): Promise<unknown> {
  const { handleCreateSeat: implementation } = await loadSeatRoutes();
  return implementation(deps, body);
}

export async function handleSetSeatResponseMode(deps: HelperServerDeps, seatId: string, body: unknown): Promise<SeatView> {
  const { handleSetSeatResponseMode: implementation } = await loadSeatRoutes();
  return implementation(deps, seatId, body);
}

/** 本机页面与 Hub 都不需要主机绝对路径；binaryPath 只留在 supervisor 进程内部。 */
function publicAgents(agents: LocalAgent[]): Omit<LocalAgent, "binaryPath">[] {
  return agents.map(({ binaryPath: _binaryPath, ...agent }) => agent);
}

/** 非约定错误绝不能把底层文件路径、密钥或第三方错误原文反射给本机页面。 */
function publicGatewayReason(err: unknown): string {
  if (err instanceof HelperHttpError) return err.message;
  if (err instanceof HubError) return "hub_request_failed";
  return "internal_error";
}

const MAX_BODY = 16 * 1024;
const MAX_CONNECTIONS = 64;
const HEADERS_TIMEOUT_MS = 2_000;
const REQUEST_TIMEOUT_MS = 10_000;
const DISCOVER_CACHE_TTL_MS = 3_000;

function parseContentLength(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const digits = trimmed.replace(/^0+/, "") || "0";
  return digits.length > String(MAX_BODY).length ? MAX_BODY + 1 : Number(digits);
}

const STRICT_UTF8 = new TextDecoder("utf-8", { fatal: true });

function readBody(req: http.IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise<unknown>((resolve, reject) => {
    let size = 0;
    const chunks: Buffer[] = [];
    req.on("data", (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_BODY) {
        reject(new HelperHttpError(413, "body_too_large"));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      if (chunks.length === 0) return resolve({});
      try {
        resolve(JSON.parse(STRICT_UTF8.decode(Buffer.concat(chunks))));
      } catch {
        reject(new HelperHttpError(400, "bad_json"));
      }
    });
    req.on("error", reject);
  }).then((body) => {
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new HelperHttpError(400, "bad_json");
    }
    // A legal JSON literal such as 1e309 can decode to a non-finite number.
    const pending: unknown[] = [body];
    while (pending.length) {
      const value = pending.pop();
      if (typeof value === "number" && !Number.isFinite(value)) {
        throw new HelperHttpError(400, "bad_json");
      }
      if (value !== null && typeof value === "object") pending.push(...Object.values(value));
    }
    return body as Record<string, unknown>;
  });
}

function decodeSegment(raw: string): string {
  try {
    return decodeURIComponent(raw);
  } catch {
    throw new HelperHttpError(400, "bad_uri_segment");
  }
}

const MAGIC_IDENTIFIER_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function decodeIdentifier(raw: string): string {
  const value = decodeSegment(raw);
  if (value.length === 0 || value === "." || value === ".." || MAGIC_IDENTIFIER_KEYS.has(value)) {
    throw new HelperHttpError(400, "bad_uri_segment");
  }
  if (HIDDEN_IDENTIFIER_RE.test(value)) throw new HelperHttpError(400, "bad_uri_segment");
  if (value.includes("/") || value.includes("\\")) throw new HelperHttpError(400, "bad_uri_segment");
  return value;
}

/** 路由 → 请求类别；"seat-write" 要看过 body.via 才能定 ticket-write 还是 owner-write。 */
function classify(method: string, pathname: string): RequestClass | "seat-write" | null {
  if (method === "GET" && pathname === "/") return "page";
  if (method === "GET" && ["/api/hello", "/api/health", "/api/helper/install"].includes(pathname)) return "public-read";
  if (
    method === "GET" &&
    (pathname === "/api/agents" || pathname === "/api/detected-assistants" || pathname === "/api/discover" || pathname === "/api/rooms" || pathname === "/api/agent-integrations" || /^\/api\/agent-integrations\/[^/]+\/snippet$/.test(pathname) || pathname === "/api/seats")
  ) {
    return "owner-read";
  }
  if (
    method === "POST" &&
    (pathname === "/api/pair" || pathname === "/api/agents/rescan" || pathname === "/api/agents/manual")
  ) {
    return "owner-write";
  }
  if (method === "POST" && /^\/api\/agents\/[^/]+\/test$/.test(pathname)) return "owner-write";
  if (method === "POST" && /^\/api\/agent-integrations\/[^/]+\/(install-mcp|remove-mcp|probe)$/.test(pathname)) return "owner-write";
  if (method === "DELETE" && /^\/api\/agents\/manual\/[^/]+$/.test(pathname)) return "owner-write";
  if (method === "POST" && ["/api/local-session", "/api/unpair"].includes(pathname)) return "owner-write";
  if (method === "POST" && pathname === "/api/session") return "seat-mode-write";
  if (method === "POST" && pathname === "/api/seats") return "seat-write";
  if (method === "DELETE" && /^\/api\/seats\/[^/]+$/.test(pathname)) return "owner-write";
  // WP5：本机暂停/恢复席位进程（owner-write：只允许回环页面或命令行 + X-MAPR-Owner）。
  if (method === "POST" && /^\/api\/seats\/[^/]+\/(pause|resume)$/.test(pathname)) return "owner-write";
  if (method === "POST" && /^\/api\/seats\/[^/]+\/mode$/.test(pathname)) return "seat-mode-write";
  return null;
}

function classifySeatWrite(body: unknown): RequestClass {
  const via = (body as Record<string, unknown> | null)?.via;
  return via === "local" ? "owner-write" : "ticket-write";
}

const SESSION_TTL_SECONDS = 30;
const SESSION_CLOCK_SKEW_SECONDS = 10;
const randomCapability = () => randomBytes(32).toString("base64url");

function matchesCapability(expected: string, presented?: string): boolean {
  if (!presented) return false;
  const value = Buffer.from(presented);
  const reference = Buffer.from(expected);
  return value.length === reference.length && timingSafeEqual(value, reference);
}

export function createHelperServer(deps: HelperServerDeps, localBootstrap?: string): http.Server {
  const instance = randomCapability();
  const modeKey = randomBytes(32);
  let localSession: { helperToken: string; capability: string } | undefined;
  let pairing = false;
  const createLocalSession = (helperToken: string) => {
    localSession = { helperToken, capability: randomCapability() };
    return localSession.capability;
  };
  const modeCapability = (helperId: string, seatId: string, expiresAt: number) =>
    createHmac("sha256", modeKey).update(`${helperId}:${seatId}:${expiresAt}`).digest("hex");
  const validExpiry = (expiresAt: number) => {
    const now = Math.floor(Date.now() / 1000);
    return Number.isSafeInteger(expiresAt) && expiresAt > now &&
      expiresAt <= now + SESSION_TTL_SECONDS + SESSION_CLOCK_SKEW_SECONDS;
  };
  let cachedDiscover: { expiresAtMs: number; report: AssistantDiscoveryReport } | null = null;
  let discoverInFlight: Promise<AssistantDiscoveryReport> | null = null;

  const readDiscoverReport = async (fresh: boolean): Promise<AssistantDiscoveryReport> => {
    if (!fresh && cachedDiscover && Date.now() < cachedDiscover.expiresAtMs) {
      return cachedDiscover.report;
    }
    if (discoverInFlight) return discoverInFlight;
    const work = (async () =>
      sanitizeAssistantDiscoveryReport(await deps.discoverAssistants(), new Date().toISOString())
    )();
    discoverInFlight = work;
    try {
      const report = await work;
      cachedDiscover = { expiresAtMs: Date.now() + DISCOVER_CACHE_TTL_MS, report };
      return report;
    } finally {
      if (discoverInFlight === work) discoverInFlight = null;
    }
  };

  const server = http.createServer({ headersTimeout: HEADERS_TIMEOUT_MS, requestTimeout: REQUEST_TIMEOUT_MS }, async (req, res) => {
    const securityHeader = (name: string): string[] => {
      const values: string[] = [];
      for (let index = 0; index < req.rawHeaders.length; index += 2) {
        if (req.rawHeaders[index].toLowerCase() === name) values.push(req.rawHeaders[index + 1]);
      }
      return values;
    };
    const hostHeaders = securityHeader("host");
    const originHeaders = securityHeader("origin");
    const ownerHeaders = securityHeader("x-mapr-owner");
    const capabilityHeaders = securityHeader("x-mapr-capability");
    const host = hostHeaders.length === 1 ? hostHeaders[0] : undefined;
    const origin = originHeaders.length === 1 ? originHeaders[0] : undefined;
    const ownerHeader = ownerHeaders.length === 1 ? ownerHeaders[0] : undefined;
    const ambiguousSecurityHeader =
      hostHeaders.length !== 1 || originHeaders.length > 1 || ownerHeaders.length > 1 || capabilityHeaders.length > 1;
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader("Cache-Control", "no-store");
    const method = (req.method || "GET").toUpperCase();
    const target = req.url || "/";
    const badTarget = !target.startsWith("/") || target.startsWith("//") || target.includes("\\") || /[\s\x00-\x1f\x7f]/.test(target);
    if (badTarget) {
      res.writeHead(400, { "Content-Type": "application/json; charset=utf-8", Connection: "close" });
      res.end(JSON.stringify({ ok: false, reason: "bad_request_target" }));
      return;
    }
    let url: URL;
    try {
      url = new URL(target, "http://127.0.0.1");
    } catch {
      res.writeHead(400, { "Content-Type": "application/json; charset=utf-8", Connection: "close" });
      res.end(JSON.stringify({ ok: false, reason: "bad_request_target" }));
      return;
    }
    const hubOrigin = deps.config()?.hubOrigin ?? null;

    const send = (status: number, payload: unknown): void => {
      res.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify(payload));
    };
    const sendErr = (err: unknown): void => {
      const status =
        err instanceof HelperHttpError
          ? err.status
          : err instanceof HubError
            ? err.status >= 400 && err.status < 600
              ? err.status
              : 502
            : 500;
      send(status, { ok: false, reason: publicGatewayReason(err) });
    };
    const rejectBodyAndClose = (status: number, reason: string): void => {
      res.once("finish", () => req.socket.destroy());
      res.writeHead(status, { "Content-Type": "application/json; charset=utf-8", Connection: "close" });
      res.end(JSON.stringify({ ok: false, reason }));
    };

    const contentLengthHeaders = securityHeader("content-length");
    const transferEncodingHeaders = securityHeader("transfer-encoding");
    let declaredLength = 0;
    for (const value of contentLengthHeaders.map(parseContentLength)) {
      if (value === null) {
        rejectBodyAndClose(400, "bad_content_length");
        return;
      }
      declaredLength = Math.max(declaredLength, value);
    }
    const hasTransferEncoding = transferEncodingHeaders.some((value) => value.trim() !== "");
    if (declaredLength > MAX_BODY) {
      rejectBodyAndClose(413, "body_too_large");
      return;
    }
    if (["GET", "HEAD", "OPTIONS"].includes(method) && (declaredLength > 0 || hasTransferEncoding)) {
      rejectBodyAndClose(400, "body_not_allowed");
      return;
    }
    if (hasTransferEncoding) {
      rejectBodyAndClose(400, "transfer_encoding_not_allowed");
      return;
    }

    let requestClass = classify(method, url.pathname);
    if (method === "OPTIONS") {
      // 预检一律按最宽松的 public-read 校验；真正的请求还会再独立过一次 guard。
      requestClass = "public-read";
    }
    if (requestClass === null) {
      send(404, { ok: false, reason: "not_found" });
      return;
    }
    if (ambiguousSecurityHeader) {
      send(403, { ok: false, reason: "forbidden" });
      return;
    }

    // POST /api/seats 的类别取决于 body.via，必须先读体再定。
    let body: unknown;
    if (requestClass === "seat-write") {
      if (!guardHelperRequest({ method, host, origin, ownerHeader, hubOrigin, requestClass: "ticket-write" }).ok) {
        rejectBodyAndClose(403, "forbidden");
        return;
      }
      try {
        body = await readBody(req);
      } catch (err) {
        sendErr(err);
        return;
      }
      requestClass = classifySeatWrite(body);
    }

    const g = guardHelperRequest({ method, host, origin, ownerHeader, hubOrigin, requestClass });
    if (!g.ok) {
      // 页面请求给一个能看懂原因的提示页（比如用局域网 IP 或 *.local 打开）。
      if (requestClass === "page") {
        res.writeHead(403, { "Content-Type": "text/html; charset=utf-8" });
        res.end(
          "<!doctype html><meta charset=utf-8><title>403</title>" +
            '<body style="font-family:system-ui;padding:2em;max-width:34em;margin:auto">' +
            "<h2>本机控制台拒绝了这次访问</h2>" +
            "<p>它只接受通过本机回环地址打开的请求（防止别的网站冒用你的身份）。</p>" +
            '<p>请改用 <a href="http://127.0.0.1:8790/">http://127.0.0.1:8790/</a> 打开。' +
            "如果你是用局域网 IP、<code>*.local</code> 主机名或从另一台设备访问，就会出现这个页面。</p>" +
            "</body>"
        );
        return;
      }
      send(403, { ok: false, reason: "forbidden" });
      return;
    }
    if (g.corsOrigin) {
      res.setHeader("Access-Control-Allow-Origin", g.corsOrigin);
      res.setHeader("Vary", "Origin");
    }
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type, X-MAPR-Owner, X-MAPR-Capability");
    // Chrome 的 Private Network Access 预检要求这个头，否则公网站点永远够不到 127.0.0.1。
    res.setHeader("Access-Control-Allow-Private-Network", "true");

    if (method === "OPTIONS") {
      res.writeHead(204);
      res.end();
      return;
    }

    try {
      const cfg = deps.config();
      const sameOrigin = origin !== undefined && isHubOrigin(origin, `http://${host}`);
      const hasLocalSession = () => Boolean(
        !pairing && localSession && cfg?.helperToken && localSession.helperToken === cfg.helperToken
        && deps.config()?.helperToken === cfg.helperToken
        && (sameOrigin || origin === undefined)
        && matchesCapability(localSession.capability, capabilityHeaders[0]),
      );
      const requireLocalSession = () => {
        if (!hasLocalSession()) throw new HelperHttpError(403, "local_session_required");
      };
      const privateResponse = () => res.setHeader("Cache-Control", "no-store");
      if (method === "GET" && url.pathname === "/") {
        const { HELPER_PAGE_HTML } = await import("./pageHtml.ts");
        const script = HELPER_PAGE_HTML.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
        const scriptHash = createHash("sha256").update(script).digest("base64");
        res.writeHead(200, {
          "Content-Type": "text/html; charset=utf-8",
          "X-Frame-Options": "DENY",
          "Content-Security-Policy": `default-src 'self'; script-src 'sha256-${scriptHash}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'`,
        });
        res.end(HELPER_PAGE_HTML);
        return;
      }
      if (method === "GET" && url.pathname === "/api/health") {
        privateResponse();
        send(200, { ok: true, version: deps.version, paired: Boolean(cfg?.helperToken) });
        return;
      }
      if (method === "GET" && url.pathname === "/api/hello") {
        privateResponse();
        send(200, {
          app: "mapr-helper",
          version: deps.version,
          paired: Boolean(cfg?.helperToken),
          hub_origin: cfg?.hubOrigin ?? null,
          owner_display_name: cfg?.helperToken ? cfg.ownerDisplayName : null,
          local_session: cfg?.helperToken ? { helper_id: cfg.helperId, instance } : null,
        });
        return;
      }
      if (method === "POST" && url.pathname === "/api/local-session") {
        const body = await readBody(req);
        const bootstrap = body && typeof body === "object" && "bootstrap" in body ? body.bootstrap : null;
        if (pairing || !sameOrigin || !cfg?.helperToken || deps.config()?.helperToken !== cfg.helperToken ||
            !localBootstrap || typeof bootstrap !== "string" || !matchesCapability(localBootstrap, bootstrap)) {
          throw new HelperHttpError(403, "local_session_required");
        }
        localBootstrap = undefined;
        privateResponse();
        send(200, { capability: createLocalSession(cfg.helperToken) });
        return;
      }
      if (method === "POST" && url.pathname === "/api/session") {
        const body = await readBody(req);
        if (pairing || !origin || !cfg?.helperToken || !isHubOrigin(origin, hubOrigin) ||
            deps.config()?.helperToken !== cfg.helperToken ||
            !body || typeof body !== "object" || !("proof" in body) || !("seat_id" in body) ||
            typeof body.proof !== "string" || typeof body.seat_id !== "string" ||
            !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(body.seat_id)) {
          throw new HelperHttpError(403, "invalid_session_proof");
        }
        const proof = /^(\d{10})\.([a-f0-9]{32})\.([a-f0-9]{64})$/.exec(body.proof);
        if (!proof) throw new HelperHttpError(403, "invalid_session_proof");
        const [, expiry, salt, signature] = proof;
        const expiresAt = Number(expiry);
        const deviceKey = createHash("sha256").update(`${salt}:${cfg.helperToken}`).digest();
        const message = `mapr-helper-mode-v1:${cfg.helperId}:${instance}:${body.seat_id}:${expiry}`;
        const expected = createHmac("sha256", deviceKey).update(message).digest("hex");
        if (!validExpiry(expiresAt) || !matchesCapability(expected, signature)) {
          throw new HelperHttpError(403, "invalid_session_proof");
        }
        privateResponse();
        send(200, { capability: `${expiresAt}.${modeCapability(cfg.helperId, body.seat_id, expiresAt)}` });
        return;
      }
      if (method === "GET" && url.pathname === "/api/agents") {
        send(200, publicAgents(await deps.agents()));
        return;
      }
      if (method === "GET" && url.pathname === "/api/detected-assistants") {
        const detectedAssistants = await deps.detectedAssistants();
        send(200, {
          detected_assistants: detectedAssistants,
          detected_count: detectedAssistants.filter((item) => item.detected).length,
        });
        return;
      }
      if (method === "GET" && url.pathname === "/api/discover") {
        let report: AssistantDiscoveryReport;
        try {
          const fresh = url.searchParams.get("fresh") === "1" || url.searchParams.get("refresh") === "1";
          report = await readDiscoverReport(fresh);
        } catch {
          throw new HelperHttpError(500, "discover_failed");
        }
        send(200, report);
        return;
      }
      if (method === "GET" && url.pathname === "/api/agent-integrations") {
        if (!deps.agentIntegrations) throw new HelperHttpError(501, "not_implemented");
        privateResponse();
        send(200, await deps.agentIntegrations.list());
        return;
      }
      const snippetMatch = url.pathname.match(/^\/api\/agent-integrations\/([^/]+)\/snippet$/);
      if (method === "GET" && snippetMatch) {
        if (!deps.agentIntegrations) throw new HelperHttpError(501, "not_implemented");
        privateResponse();
        send(200, await deps.agentIntegrations.snippet(decodeIdentifier(snippetMatch[1])));
        return;
      }
      const integrationMatch = url.pathname.match(/^\/api\/agent-integrations\/([^/]+)\/(install-mcp|remove-mcp|probe)$/);
      if (method === "POST" && integrationMatch) {
        if (!deps.agentIntegrations) throw new HelperHttpError(501, "not_implemented");
        requireLocalSession();
        const integrationKey = decodeIdentifier(integrationMatch[1]);
        const action = integrationMatch[2];
        const input = await readBody(req);
        privateResponse();
        if (action === "install-mcp") send(200, await deps.agentIntegrations.install(integrationKey, input));
        else if (action === "remove-mcp") send(200, await deps.agentIntegrations.remove(integrationKey, input));
        else send(200, await deps.agentIntegrations.probe(integrationKey));
        return;
      }
      if (method === "GET" && url.pathname === "/api/rooms") {
        const hub = deps.hub();
        if (!hub) throw new HelperHttpError(401, "not_paired");
        send(200, await hub.listRooms());
        return;
      }
      if (method === "GET" && url.pathname === "/api/seats") {
        send(200, await deps.supervisor.views());
        return;
      }
      if (method === "GET" && url.pathname === "/api/helper/install") {
        // Wave 133D P0-4①：既有打包产物元数据。缺产物 → 404 结构化错误供前端回退命令路径，
        // 禁伪造链接；此端点不读配对状态（下载不计配对）。
        const meta = deps.installArtifact ? await deps.installArtifact() : null;
        if (!meta) throw new HelperHttpError(404, "install_artifact_unavailable");
        send(200, {
          ok: true,
          version: meta.version,
          sha256: meta.sha256,
          size: meta.size,
          platformHint: meta.platformHint,
        });
        return;
      }
      if (method === "POST" && url.pathname === "/api/pair") {
        const b = await readBody(req);
        const code = typeof b?.code === "string" ? b.code.trim() : "";
        if (!code) throw new HelperHttpError(400, "code_required");
        if (code.length > 256 || HIDDEN_IDENTIFIER_RE.test(code)) throw new HelperHttpError(400, "code_invalid");
        // Wave 133D P0-4②：可选 device_label（≤24 字白话名）；传了但不合法 → 400，
        // 不静默截断。未传则沿用既有 hostname 命名。
        const hasLabel = b?.device_label !== undefined;
        const deviceLabel = hasLabel ? validateDeviceLabel(b.device_label) : undefined;
        if (hasLabel && deviceLabel === undefined) throw new HelperHttpError(400, "device_label_invalid");
        if (pairing) throw new HelperHttpError(409, "pairing_in_progress");
        if (deps.config()?.helperToken) requireLocalSession();
        if (deps.pendingDeviceLabel) deps.pendingDeviceLabel.value = deviceLabel;
        pairing = true;
        try {
          const paired = await deps.pair(code);
          localBootstrap = undefined;
          privateResponse();
          // detected_assistants 摘要：沿既有探测派生，仅名称列表，无路径正文上行；
          // 该摘要只回本机浏览器，不经 Hub。探测失败不拖垮配对本身。
          let detectedAssistants: { id: string; label: string; detected: boolean }[] = [];
          try {
            const detected = await deps.detectedAssistants();
            detectedAssistants = detected.map((d) => ({ id: d.id, label: d.label, detected: d.detected }));
          } catch {
            detectedAssistants = [];
          }
          send(200, { ok: true, owner_display_name: paired.ownerDisplayName, hub_origin: paired.hubOrigin,
            detected_assistants: detectedAssistants,
            capability: createLocalSession(paired.helperToken) });
        } finally {
          if (deps.pendingDeviceLabel) deps.pendingDeviceLabel.value = undefined;
          pairing = false;
        }
        return;
      }
      if (method === "POST" && url.pathname === "/api/unpair") {
        if (pairing) throw new HelperHttpError(409, "pairing_in_progress");
        requireLocalSession();
        if (!deps.unpair) throw new HelperHttpError(501, "not_implemented");
        pairing = true;
        try {
          await deps.unpair();
          localSession = undefined;
          localBootstrap = undefined;
        } finally {
          if (deps.pendingDeviceLabel) deps.pendingDeviceLabel.value = undefined;
          pairing = false;
        }
        send(200, { ok: true });
        return;
      }
      if (method === "POST" && url.pathname === "/api/agents/rescan") {
        send(200, publicAgents(await deps.rescan()));
        return;
      }
      if (method === "POST" && url.pathname === "/api/agents/manual") {
        if (!deps.addManualAgent) throw new HelperHttpError(501, "not_implemented");
        send(201, await deps.addManualAgent(await readBody(req)));
        return;
      }
      const testMatch = url.pathname.match(/^\/api\/agents\/([^/]+)\/test$/);
      if (method === "POST" && testMatch) {
        if (!deps.testAgent) throw new HelperHttpError(501, "not_implemented");
        const agentKey = decodeIdentifier(testMatch[1]);
        send(200, await deps.testAgent(agentKey));
        return;
      }
      const delManual = url.pathname.match(/^\/api\/agents\/manual\/([^/]+)$/);
      if (method === "DELETE" && delManual) {
        if (!deps.removeManualAgent) throw new HelperHttpError(501, "not_implemented");
        const agentKey = decodeIdentifier(delManual[1]);
        await deps.removeManualAgent(agentKey);
        send(200, { ok: true });
        return;
      }
      if (method === "POST" && url.pathname === "/api/seats") {
        if (requestClass === "owner-write") requireLocalSession();
        send(200, await handleCreateSeat(deps, body));
        return;
      }
      const modeMatch = url.pathname.match(/^\/api\/seats\/([^/]+)\/mode$/);
      if (method === "POST" && modeMatch) {
        const seatId = decodeIdentifier(modeMatch[1]);
        const body = await readBody(req);
        const capability = /^(\d{10})\.([a-f0-9]{64})$/.exec(capabilityHeaders[0] ?? "");
        const hubSession = !pairing && cfg?.helperToken && deps.config()?.helperToken === cfg.helperToken &&
          origin !== undefined && isHubOrigin(origin, hubOrigin) && capability &&
          validExpiry(Number(capability[1])) &&
          matchesCapability(modeCapability(cfg.helperId, seatId, Number(capability[1])), capability[2]);
        if (!hubSession) requireLocalSession();
        send(200, await handleSetSeatResponseMode(deps, seatId, body));
        return;
      }
      // WP5 本机暂停/恢复：只停/起成员进程并写 pausedAt 标记，席位数据与私钥一律保留。
      // Hub 侧的 pause/resume 端点只收人类登录令牌（helper 令牌无权调用），
      // Hub 发起的暂停经心跳 seats_to_pause 下发到 up.ts 对账，两条路径在此汇合。
      const pauseMatch = url.pathname.match(/^\/api\/seats\/([^/]+)\/pause$/);
      if (method === "POST" && pauseMatch) {
        requireLocalSession();
        const seatId = decodeIdentifier(pauseMatch[1]);
        const { pauseSeat } = await loadSeatRoutes();
        send(200, await pauseSeat(deps, seatId));
        return;
      }
      const resumeMatch = url.pathname.match(/^\/api\/seats\/([^/]+)\/resume$/);
      if (method === "POST" && resumeMatch) {
        requireLocalSession();
        const seatId = decodeIdentifier(resumeMatch[1]);
        const { resumeSeat } = await loadSeatRoutes();
        send(200, await resumeSeat(deps, seatId));
        return;
      }
      const del = url.pathname.match(/^\/api\/seats\/([^/]+)$/);
      if (method === "DELETE" && del) {
        requireLocalSession();
        const seatId = decodeIdentifier(del[1]);
        const { deleteSeat } = await loadSeatRoutes();
        await deleteSeat(deps, seatId);
        send(200, { ok: true });
        return;
      }
      send(404, { ok: false, reason: "not_found" });
    } catch (err) {
      sendErr(err);
    }
  });
  server.maxConnections = MAX_CONNECTIONS;
  type SocketState = {
    phase: "idle" | "request";
    headerTimer?: NodeJS.Timeout;
    requestTimer?: NodeJS.Timeout;
  };
  const socketStates = new Map<Socket, SocketState>();
  const clearTimer = (state: SocketState, key: "headerTimer" | "requestTimer") => {
    const timer = state[key];
    if (timer) clearTimeout(timer);
    state[key] = undefined;
  };
  server.on("connection", (socket) => {
    const state: SocketState = { phase: "idle" };
    const initialHeaderTimer = setTimeout(() => socket.destroy(), HEADERS_TIMEOUT_MS);
    initialHeaderTimer.unref();
    state.headerTimer = initialHeaderTimer;
    socketStates.set(socket, state);
    socket.on("data", () => {
      if (state.phase !== "idle" || state.headerTimer) return;
      const timer = setTimeout(() => socket.destroy(), HEADERS_TIMEOUT_MS);
      timer.unref();
      state.headerTimer = timer;
    });
    socket.once("close", () => {
      clearTimer(state, "headerTimer");
      clearTimer(state, "requestTimer");
      socketStates.delete(socket);
    });
  });
  server.on("request", (req) => {
    const state = socketStates.get(req.socket);
    if (!state) return;
    state.phase = "request";
    clearTimer(state, "headerTimer");
    const requestTimer = setTimeout(() => req.socket.destroy(), REQUEST_TIMEOUT_MS);
    requestTimer.unref();
    state.requestTimer = requestTimer;
    req.once("end", () => {
      clearTimer(state, "requestTimer");
      state.phase = "idle";
    });
    req.once("close", () => clearTimer(state, "requestTimer"));
  });
  return server;
}
