const LOOPBACK_HTTP_RE = /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i;
const MAX_ENGINE_URL_LENGTH = 4096;

/**
 * 校验外发模型或 Webhook 地址：公网地址强制要求 https://（防止提示词和密钥明文传输），
 * 同时放行本机回环 http://（Ollama、vLLM、Muse、本机 Webhook 桥等）。
 */
export function isAllowedHttpsOrLoopbackHttpUrl(rawUrl: string): boolean {
  if (typeof rawUrl !== "string") return false;
  const trimmed = rawUrl.trim();
  if (!trimmed) return false;
  if (trimmed.length > 4096) return false;
  const authority = trimmed.match(/^https?:\/\/([^/?#]+)/i)?.[1] ?? "";
  if (authority.includes("@") || /[\x00-\x1F\x7F]/.test(authority)) return false;
  if (/[\r\n\t]/.test(trimmed) || authority.includes("\\")) return false;
  try {
    const parsed = new URL(trimmed);
    if (!parsed.hostname || parsed.username || parsed.password) return false;
    if (isMetadataHost(parsed.hostname)) return false;
    if (parsed.port === "0") return false;
    if (parsed.protocol === "https:") return /^https:\/\//i.test(trimmed);
    if (parsed.protocol === "http:") return LOOPBACK_HTTP_RE.test(trimmed);
    return false;
  } catch {
    return false;
  }
}

const METADATA_HOST_NAMES = new Set([
  "metadata.google.internal",
  "metadata.goog",
  "metadata.azure.com",
  "metadata.aws.internal",
]);

function isMetadataHost(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/\.+$/, "");
  if (METADATA_HOST_NAMES.has(host)) return true;
  if (host === "0.0.0.0" || host === "100.100.100.200") return true;
  if (/^169\.254\./.test(host)) return true;
  const ipv6 = host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
  if (ipv6 === "::" || ipv6 === "::0" || ipv6 === "0:0:0:0:0:0:0:0") return true;
  if (ipv6 === "fd00:ec2::254" || /^fe[89ab][0-9a-f]?:/i.test(ipv6)) return true;
  if (ipv6.startsWith("::ffff:")) {
    const mapped = ipv6.slice("::ffff:".length);
    if (mapped === "0.0.0.0" || mapped === "0:0" || mapped === "100.100.100.200" || mapped === "6464:64c8") return true;
    if (/^169\.254\./.test(mapped) || /^a9fe:[0-9a-f]{1,4}$/.test(mapped)) return true;
  }
  return false;
}
