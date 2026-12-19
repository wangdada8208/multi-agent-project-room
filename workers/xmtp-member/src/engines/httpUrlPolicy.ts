const LOOPBACK_HTTP_RE = /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i;

/**
 * 校验外发模型或 Webhook 地址：公网地址强制要求 https://（防止提示词和密钥明文传输），
 * 同时放行本机回环 http://（Ollama、vLLM、Muse、本机 Webhook 桥等）。
 */
export function isAllowedHttpsOrLoopbackHttpUrl(rawUrl: string): boolean {
  const trimmed = rawUrl.trim();
  if (!trimmed) return false;
  const authority = trimmed.match(/^https?:\/\/([^/?#]+)/i)?.[1] ?? "";
  if (authority.includes("@") || /[\x00-\x1F\x7F]/.test(authority)) return false;
  try {
    const parsed = new URL(trimmed);
    if (!parsed.hostname || parsed.username || parsed.password) return false;
    if (parsed.protocol === "https:") return /^https:\/\//i.test(trimmed);
    if (parsed.protocol === "http:") return LOOPBACK_HTTP_RE.test(trimmed);
    return false;
  } catch {
    return false;
  }
}
