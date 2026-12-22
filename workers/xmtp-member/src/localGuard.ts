import { isIP } from "node:net";

export const OWNER_HEADER = "x-mapr-owner";

const MAX_HOST_HEADER_CHARS = 255;
const MAX_ORIGIN_CHARS = 2048;

export function hostnameFromHostHeader(host: string): string | null {
  if (typeof host !== "string") return null;
  if (/[\x00-\x1f\x7f]/.test(host)) return null;
  const trimmed = host.trim();
  if (trimmed.length > MAX_HOST_HEADER_CHARS) return null;
  if (!trimmed || /[\s\x00-\x1f\x7f@/?#\\]/.test(trimmed)) return null;
  try {
    const url = new URL(`http://${trimmed}`);
    if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    if (!hasValidOptionalPort(trimmed)) return null;
    return url.hostname.replace(/^\[|\]$/g, "");
  } catch {
    return null;
  }
}

function hasValidOptionalPort(trimmed: string): boolean {
  if (trimmed.endsWith(":")) return false;
  const portMatch = /^(?:\[[^\]]+\]|[^:\[\]]+):(.*)$/.exec(trimmed);
  if (!portMatch) return true;
  const portText = portMatch[1];
  return /^[1-9]\d{0,4}$/.test(portText) && Number(portText) <= 65_535;
}

export function isLoopbackHostname(hostname: string): boolean {
  if (typeof hostname !== "string" || hostname.length === 0 || hostname.length > MAX_HOST_HEADER_CHARS) return false;
  // 末尾点（"localhost."）是合法 FQDN 写法，部分浏览器与 mDNS 环境会带上它。
  const lower = hostname.toLowerCase();
  if (lower.includes(":") && lower.endsWith(".")) return false;
  const h = lower.endsWith(".") ? lower.slice(0, -1) : lower;
  if (h === "localhost" || h === "::1") return true;
  // 整个 127.0.0.0/8 都是回环；浏览器实际只用 127.0.0.1，但放行整段不影响
  // DNS 重绑定防护（拦的是非 127/8 主机名）。isIP 同时拒绝 999 这类伪 IP 文本。
  if (isIP(h) !== 4) return false;
  return /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h);
}

export function parseHttpOrigin(origin: string): URL | null {
  if (typeof origin !== "string" || origin.length === 0 || origin.length > MAX_ORIGIN_CHARS || /[\s\x00-\x1f\x7f]/.test(origin)) {
    return null;
  }
  try {
    const url = new URL(origin);
    if ((url.protocol === "http:" || url.protocol === "https:") && url.origin === origin) return url;
  } catch {
    return null;
  }
  return null;
}

export function checkLocalRequest(input: {
  method: string;
  host?: string | null;
  origin?: string | null;
  ownerHeader?: string | null;
}): boolean {
  if (!input || typeof input !== "object") return false;
  const hostname = input.host ? hostnameFromHostHeader(input.host) : null;
  if (!hostname || !isLoopbackHostname(hostname)) return false;
  const origin = input.origin == null ? null : parseHttpOrigin(input.origin);
  if (input.origin != null && (!origin || !isLoopbackHostname(origin.hostname.replace(/^\[|\]$/g, "")))) return false;
  if (typeof input.method !== "string" || !/^[A-Za-z]{1,16}$/.test(input.method)) return false;
  const method = input.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    if (input.ownerHeader !== "1") return false;
    // 写操作必须完全同源（或像 curl 一样根本没有 Origin）。仅仅“也是回环”不够：
    // 同一个(loopback)另一端口上的本地页面不能借浏览器跨端口提交审批/配对写操作。
    if (input.origin) {
      const originUrl = new URL(input.origin);
      const hostUrl = new URL(`http://${input.host}`);
      if (originUrl.protocol !== "http:" || originUrl.host !== hostUrl.host) return false;
    }
  }
  return true;
}
