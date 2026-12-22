import os from "node:os";
import { appendJsonLineBounded } from "./boundedJsonl.ts";
const SENSITIVE_KEY_RE = /(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE|COOKIE|SESSION)/i;
const EXTRA_SENSITIVE_KEY_RE = /(PASSWD|AUTH_?CODE|OTP|BEARER|JWT)/i;
const PRIVATE_FIELD_RE = /^(?:authorization|proxy[-_]?authorization|output[-_]?tail|(?:message|request|response)[-_]?body|body)$/i;
const URL_USERINFO_RE = /^((?:https?|wss?):\/\/)[^\s/?#]+@/i;
const URL_TEXT_RE = /\b(?:https?|wss?):\/\/[^\s"'<>]+/gi;
function secretValues(env: NodeJS.ProcessEnv): string[] {
  const values: string[] = [];
  for (const [key, value] of Object.entries(env)) {
    if (!value || !SENSITIVE_KEY_RE.test(key)) continue;
    values.push(value);
  }
  return values.sort((a, b) => b.length - a.length);
}

export function redactSensitiveText(input: string, env: NodeJS.ProcessEnv = process.env): string {
  if (typeof input !== "string") return "";
  let out = input;
  out = out.replace(/-----BEGIN [A-Z0-9_ -]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9_ -]*PRIVATE KEY-----|$)/gi, "[redacted-private-key-pem]");
  out = out.replace(URL_TEXT_RE, (url) => url.replace(/([?&][^&#=]+=)[^&#]*/g, "$1[redacted-query]").replace(URL_USERINFO_RE, "$1[redacted-userinfo]@"));
  for (const secret of secretValues(env)) out = out.split(secret).join("[redacted-env]");
  out = redactDbUrls(out);
  out = out.replace(/Bearer\s+[A-Za-z0-9._~+/=-]{6,}/gi, "Bearer [redacted]");
  out = out.replace(/\b(?:sk|pk|api|key|token|secret)-[A-Za-z0-9_-]{6,}\b/gi, "[redacted-token]");
  out = out.replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g, "[redacted-jwt]");
  out = out.replace(/\b0x[0-9a-fA-F]{64}\b/g, "0x[redacted-private-key]");
  out = redactExtendedTokenShapes(out);
  out = out.replace(/\bgithub_pat_[A-Za-z0-9_]{16,}\b/g, "[redacted-github-token]");
  out = out.replace(/\b(?:xox[a-z]|xapp)-[A-Za-z0-9-]{8,}/gi, "[redacted-slack-token]");
  out = out.replace(/\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g, "[redacted-aws-access-key]");
  out = out.replace(/\bya29\.[A-Za-z0-9_-]{8,}/g, "[redacted-google-token]");
  out = out.replace(/\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{8,}\b/g, "[redacted-github-token]");
  out = out.replace(/\bglpat-[A-Za-z0-9_-]{8,}\b/g, "[redacted-gitlab-token]");
  out = out.replace(/\bnpm_[A-Za-z0-9]{20,}\b/g, "[redacted-npm-token]");
  out = out.replace(/\b(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/gi, "[redacted-helper-token]");
  out = out.replace(/\b[0-9a-fA-F]{64}\b/g, "[redacted-hex-token]");
  out = out.replace(/\b((?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|cookie|authorization|session|helper[_-]?token|agent[_-]?token|token|private[_-]?key)\s*[:=]\s*)([^\s,;&]+)/gi, "$1[redacted]");
  out = out.replace(/\b([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE)[A-Z0-9_]*=)([^\s,;]+)/g, "$1[redacted]");
  out = out.replace(/\b[A-Z0-9_]{0,48}(?:SECRET|TOKEN|PRIVATE|KEY)[A-Z0-9_]{0,48}\b/g, "[redacted-sensitive-token]");
  try {
    const home = env.HOME || os.homedir();
    if (home && home.length > 1) out = out.split(home).join("~");
  } catch { /* homedir unavailable */ }
  // 带引号键名的 JSON/类 JSON 片段（{"api_key":"..."}）此前整段漏出：引号在键名与冒号之间，
  // 上面的赋值正则不覆盖这类形态。只匹配双/单引号敏感键，值整体替换为定值。
  out = redactExtendedJsonSecrets(out);
  out = out.replace(/("(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|cookie|authorization|session|helper[_-]?token|agent[_-]?token|token|private[_-]?key|verification[_-]?code|otp|auth[_-]?code)"\s*:\s*")(?:\\.|[^"\\])*(")/gi, "$1[redacted]$2");
  out = out.replace(/('(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|cookie|authorization|session|helper[_-]?token|agent[_-]?token|token|private[_-]?key|verification[_-]?code|otp|auth[_-]?code)'\s*:\s*')(?:\\.|[^'\\])*(')/gi, "$1[redacted]$2");
  out = out.replace(/("(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|cookie|authorization|session|helper[_-]?token|agent[_-]?token|token|private[_-]?key|verification[_-]?code|otp|auth[_-]?code)"\s*:\s*")[^"]*(")/gi, "$1[redacted]$2");
  out = out.replace(/('(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|cookie|authorization|session|helper[_-]?token|agent[_-]?token|token|private[_-]?key|verification[_-]?code|otp|auth[_-]?code)'\s*:\s*')[^']*(')/gi, "$1[redacted]$2");
  out = out.replace(/("(?:x[_-]?api[_-]?key|set[_-]?cookie|proxy[_-]?authorization)"\s*:\s*")(?:\\.|[^"\\])*(")/gi, "$1[redacted]$2");
  out = out.replace(/('(?:x[_-]?api[_-]?key|set[_-]?cookie|proxy[_-]?authorization)'\s*:\s*')(?:\\.|[^'\\])*(')/gi, "$1[redacted]$2");
  out = out.replace(/\b((?:x[_-]?api[_-]?key|set[_-]?cookie|proxy[_-]?authorization)\s*[:=]\s*)([^\s,;&]+)/gi, "$1[redacted]");
  out = out.replace(/^([ \t]*(?:set-)?cookie[ \t]*:[ \t]*)[^\r\n]*/gim, "$1[redacted-cookie]");
  out = out.replace(/\bBasic\s+[A-Za-z0-9+/=_\-]{4,}/gi, "Basic [redacted]");
  out = out.replace(/(\bauthorization\s*[:=]\s*\[redacted\]\s+)[A-Za-z0-9+/=_\-]{4,}/gi, "$1[redacted]");
  return cleanDiagnosticControlText(out);
}

function cleanDiagnosticControlText(value: string): string {
  return [...value].map((char) => (
    char === "\t" || char === "\n" || char === "\r" || !/[\p{C}\p{Zl}\p{Zp}]/u.test(char) ? char : " "
  )).join("");
}

const MAX_FIELD_CHARS = 1200;

function emptyDict(): Record<string, unknown> { return Object.create(null); }

function redactValue(value: unknown, env: NodeJS.ProcessEnv, depth = 0): unknown {
  if (typeof value === "string") return redactSensitiveText(value, env).slice(-MAX_FIELD_CHARS);
  if (typeof value === "number" || typeof value === "boolean" || value === null) return value;
  if (Array.isArray(value)) return depth >= 3 ? "[truncated]" : value.slice(0, 20).map((item) => redactValue(item, env, depth + 1));
  if (value && typeof value === "object" && !(value instanceof Error)) {
    if (depth >= 3) return "[truncated]";
    const out = emptyDict();
    for (const [key, item] of Object.entries(value).slice(0, 40)) {
      if (PRIVATE_FIELD_RE.test(key)) {
        out[key] = "[redacted]";
        continue;
      }
      out[key] = SENSITIVE_KEY_RE.test(key) ? "[redacted]" : redactValue(item, env, depth + 1);
      if (EXTRA_SENSITIVE_KEY_RE.test(key)) out[key] = "[redacted]";
    }
    return out;
  }
  if (value instanceof Error) {
    if (depth >= 5) return "[truncated]";
    const out: Record<string, unknown> = {
      name: redactSensitiveText(value.name, env).slice(-MAX_FIELD_CHARS),
      message: redactSensitiveText(value.message, env).slice(-MAX_FIELD_CHARS),
    };
    if ("cause" in value) out.cause = redactValue(value.cause, env, depth + 1);
    if (value instanceof AggregateError) out.errors = redactValue(value.errors, env, depth + 1);
    return out;
  }
  return String(value);
}

export interface DiagnosticEvent {
  source: "cli-engine" | "seat-supervisor" | "member-ingress" | "helper";
  event: string;
  occurredAt: string;
  requestId?: string;
  seatId?: string;
  errorCode?: string;
  exitCode?: number | null;
  stream?: "stdout" | "stderr";
  outputTail?: string;
  detail?: Record<string, unknown>;
}

/** 追加一条 JSONL 诊断。文件与目录始终是 0600/0700；写入前逐字段脱敏并限长。 */
export async function appendDiagnosticEvent(file: string, event: DiagnosticEvent, env: NodeJS.ProcessEnv = process.env): Promise<void> {
  const safe = redactValue(event, env);
  sanitizeSurrogatesInPlace(safe);
  await appendJsonLineBounded(file, safe);
}

export function diagnosticLogPath(env: NodeJS.ProcessEnv = process.env): string | null {
  // 只有调用方明确给出状态目录时才落诊断文件，避免测试或一次性命令误写真实 HOME。
  const explicit = (env.MAPR_DIAGNOSTIC_LOG || "").trim();
  if (/[\x00-\x1f\x7f]/.test(explicit)) return null;
  return explicit || null;
}

function redactExtendedJsonSecrets(text: string): string {
  return text
    .replace(/("(?:id[_-]?token|bot[_-]?token|signing[_-]?secret|webhook[_-]?secret|session[_-]?id|session[_-]?token)"\s*:\s*")(?:\\.|[^"\\])*(")/gi, "$1[redacted]$2")
    .replace(/('(?:id[_-]?token|bot[_-]?token|signing[_-]?secret|webhook[_-]?secret|session[_-]?id|session[_-]?token)'\s*:\s*')(?:\\.|[^'\\])*(')/gi, "$1[redacted]$2");
}

function redactExtendedTokenShapes(text: string): string {
  return text
    .replace(/\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9_-]{8,}\b/g, "[redacted-token]")
    .replace(/\bsk_[A-Za-z0-9_-]{8,}\b/g, "[redacted-token]")
    .replace(/\bAIza[A-Za-z0-9_-]{8,}\b/g, "[redacted-google-api-key]")
    .replace(/\bwhsec_[A-Za-z0-9_-]{8,}\b/g, "[redacted-webhook-secret]")
    .replace(/\bhf_[A-Za-z0-9]{16,}\b/g, "[redacted-hf-token]");
}

function sanitizeSurrogatesInPlace(value: unknown): void {
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      const item = value[i];
      if (typeof item === "string" && item.charCodeAt(0) >= 0xdc00 && item.charCodeAt(0) <= 0xdfff) value[i] = item.slice(1);
      else sanitizeSurrogatesInPlace(item);
    }
    return;
  }
  if (value && typeof value === "object") {
    const rec = value as Record<string, unknown>;
    for (const k of Object.keys(rec)) {
      const v = rec[k];
      if (typeof v === "string" && v.charCodeAt(0) >= 0xdc00 && v.charCodeAt(0) <= 0xdfff) rec[k] = v.slice(1);
      else sanitizeSurrogatesInPlace(v);
    }
  }
}

function redactDbUrls(text: string): string {
  return text.replace(/\b(?:postgres(?:ql)?|mysql|mariadb|rediss?|mongodb(?:\+srv)?|amqps?|ftps?|sftp|ssh)(?:[+-][a-z0-9.]+)?:\/\/[^\s"'<>]+/gi, (url) => url.replace(/([?&][^&#=]+=)[^&#]*/g, "$1[redacted-query]").replace(/^([a-z0-9+.-]+:\/\/)[^\s/?#]+@/i, "$1[redacted-userinfo]@"));
}
