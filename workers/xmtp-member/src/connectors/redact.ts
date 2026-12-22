const EMAIL_REGEX = /[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/g;
const PHONE_REGEX = /(?:\+?86[- ]?)?1[3-9]\d{1}[- ]?\d{4}[- ]?\d{4}/g;
const PRIVATE_KEY_REGEX = /\b0x[a-fA-F0-9]{64}\b/g;
const PEM_PRIVATE_KEY_REGEX = /-----BEGIN [A-Z0-9_ -]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9_ -]*PRIVATE KEY-----|$)/gi;
const JWT_REGEX = /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g;
const BEARER_TOKEN_REGEX = /\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{6,}/gi;
const API_TOKEN_REGEX = /\b(?:sk[_-][A-Za-z0-9_-]{8,}|(?:github_pat_[A-Za-z0-9_]{16,}|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{8,})|(?:xox[a-z]|xapp)-[A-Za-z0-9-]{8,}|AIza[A-Za-z0-9_-]{8,}|(?:AKIA|ASIA)[0-9A-Z]{16}|ya29\.[A-Za-z0-9_-]{8,}|(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)/g;
const SECRET_ASSIGNMENT_REGEX = /(["']?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|client[_-]?secret|private[_-]?key|password|passwd|secret|token|credential|authorization|cookie)["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"',;&}]+)/gi;
const URL_USERINFO_REGEX = /\b([a-z][a-z0-9+.-]{1,20}:\/\/)([^\s/?#]+)@/gi;
const AUTH_SCHEME_ASSIGNMENT_REGEX = /(["']?(?:proxy[_-]?)?authorization["']?\s*[:=]\s*["']?)(?:Bearer|Basic|Token|Digest)\s+[^\s"',;&}]+["']?/gi;

export function redactSecrets(text: string): string {
  if (typeof text !== "string") return "";
  if (!text) return "";
  const redacted = text
    .replace(URL_USERINFO_REGEX, "$1[REDACTED_CREDENTIALS]@")
    .replace(PEM_PRIVATE_KEY_REGEX, "[REDACTED_PRIVATE_KEY]")
    .replace(AUTH_SCHEME_ASSIGNMENT_REGEX, "$1[REDACTED]")
    .replace(BEARER_TOKEN_REGEX, "[REDACTED]")
    .replace(JWT_REGEX, "[REDACTED]")
    .replace(PRIVATE_KEY_REGEX, "[REDACTED]")
    .replace(API_TOKEN_REGEX, "[REDACTED]")
    .replace(SECRET_ASSIGNMENT_REGEX, "$1[REDACTED]");
  return redactExtendedSecrets(redacted);
}

const EXTENDED_API_TOKEN_REGEX = /\b(?:glpat-[A-Za-z0-9_-]{8,}|npm_[A-Za-z0-9]{20,}|(?:rk|pk)_(?:live|test)_[A-Za-z0-9_-]{8,}|whsec_[A-Za-z0-9_-]{8,}|hf_[A-Za-z0-9]{16,})/g;
const EXTENDED_SECRET_ASSIGNMENT_REGEX = /(["']?(?:x[_-]?api[_-]?key|auth[_-]?token|bot[_-]?token|session[_-]?(?:id|token)|signing[_-]?secret|webhook[_-]?secret|proxy[_-]?authorization|set[_-]?cookie|verification[_-]?code|otp|auth[_-]?code|api[_-]?secret|bearer[_-]?token|oauth[_-]?token|csrf[_-]?token|xsrf[_-]?token|passphrase)["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"',;&}]+)/gi;
const COOKIE_HEADER_LINE_REGEX = /^([ \t]*(?:set-)?cookie[ \t]*:[ \t]*)[^\r\n]*/gim;
const AUTH_HEADER_LINE_REGEX = /^([ \t]*(?:proxy-)?authorization[ \t]*:[ \t]*)[^\r\n]*/gim;

function redactExtendedSecrets(text: string): string {
  return text
    .replace(COOKIE_HEADER_LINE_REGEX, "$1[REDACTED]")
    .replace(AUTH_HEADER_LINE_REGEX, "$1[REDACTED]")
    .replace(EXTENDED_API_TOKEN_REGEX, "[REDACTED]")
    .replace(EXTENDED_SECRET_ASSIGNMENT_REGEX, "$1[REDACTED]");
}

function neutralizeControls(text: string): string {
  return text.replace(/[\p{Cc}\p{Cs}]/gu, " ");
}

function neutralizeInvisibleUnicode(text: string): string {
  return text.replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu, " ");
}

function safeUtf16End(text: string, end: number): number {
  if (end > 0 && end < text.length) {
    const last = text.charCodeAt(end - 1);
    const next = text.charCodeAt(end);
    if (last >= 0xd800 && last <= 0xdbff && next >= 0xdc00 && next <= 0xdfff) return end - 1;
  }
  return end;
}

export function excerpt(text: string, max: number): string {
  if (typeof text !== "string") return "";
  if (!text) return "";
  max = Number.isFinite(max) ? Math.max(0, Math.floor(max)) : 0;
  text = neutralizeControls(text);
  text = neutralizeInvisibleUnicode(text);
  let sanitized = redactSecrets(text)
    .replace(EMAIL_REGEX, "[EMAIL]")
    .replace(PHONE_REGEX, "[PHONE]");

  if (sanitized.length <= max) {
    return sanitized;
  }
  if (max < 3) {
    return sanitized.slice(0, safeUtf16End(sanitized, max));
  }
  const sliceLen = Math.max(0, max - 3);
  const end = safeUtf16End(sanitized, sliceLen);
  if (end === sliceLen) return sanitized.slice(0, sliceLen) + "...";
  return sanitized.slice(0, end) + "...";
}
