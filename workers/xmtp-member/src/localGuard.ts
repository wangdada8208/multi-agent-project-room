import { isIP } from "node:net";

export const OWNER_HEADER = "x-mapr-owner";

export function hostnameFromHostHeader(host: string): string | null {
  const trimmed = host.trim();
  if (!trimmed || /[\s\x00-\x1f\x7f@/?#\\]/.test(trimmed)) return null;
  try {
    const url = new URL(`http://${trimmed}`);
    if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    return url.hostname.replace(/^\[|\]$/g, "");
  } catch {
    return null;
  }
}

export function isLoopbackHostname(hostname: string): boolean {
  // 末尾点（"localhost."）是合法 FQDN 写法，部分浏览器与 mDNS 环境会带上它。
  const lower = hostname.toLowerCase();
  const h = lower.endsWith(".") ? lower.slice(0, -1) : lower;
  if (h === "localhost" || h === "::1") return true;
  // 整个 127.0.0.0/8 都是回环；浏览器实际只用 127.0.0.1，但放行整段不影响
  // DNS 重绑定防护（拦的是非 127/8 主机名）。isIP 同时拒绝 999 这类伪 IP 文本。
  if (isIP(h) !== 4) return false;
  return /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h);
}

export function checkLocalRequest(input: {
  method: string;
  host?: string | null;
  origin?: string | null;
  ownerHeader?: string | null;
}): boolean {
  const hostname = input.host ? hostnameFromHostHeader(input.host) : null;
  if (!hostname || !isLoopbackHostname(hostname)) return false;
  if (input.origin) {
    try {
      const url = new URL(input.origin);
      if (!isLoopbackHostname(url.hostname.replace(/^\[|\]$/g, ""))) return false;
    } catch {
      return false;
    }
  }
  const method = input.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    if (input.ownerHeader !== "1") return false;
  }
  return true;
}
