import { chmod, mkdir, open } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const writeChains = new Map<string, Promise<void>>();
const SENSITIVE_KEY_RE = /(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE)/i;
const MAX_FIELD_CHARS = 1200;

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function secretValues(env: NodeJS.ProcessEnv): string[] {
  const values: string[] = [];
  for (const [key, value] of Object.entries(env)) {
    if (!value || value.length < 4 || !SENSITIVE_KEY_RE.test(key)) continue;
    values.push(value);
  }
  return values.sort((a, b) => b.length - a.length);
}

/** 脱敏常见令牌、私钥、JWT、环境变量值与主目录路径。返回值可写入本机 0600 诊断日志。 */
export function redactSensitiveText(input: string, env: NodeJS.ProcessEnv = process.env): string {
  let out = input;
  for (const secret of secretValues(env)) out = out.split(secret).join("[redacted-env]");
  out = out.replace(/Bearer\s+[A-Za-z0-9._~+/=-]{6,}/gi, "Bearer [redacted]");
  out = out.replace(/\b(?:sk|pk|api|key|token|secret)-[A-Za-z0-9_-]{6,}\b/gi, "[redacted-token]");
  out = out.replace(/\bsk-[A-Za-z0-9_-]{6,}\b/gi, "[redacted-token]");
  out = out.replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g, "[redacted-jwt]");
  out = out.replace(/\b0x[0-9a-fA-F]{64}\b/g, "0x[redacted-private-key]");
  out = out.replace(/\b([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE)[A-Z0-9_]*=)([^\s,;]+)/g, "$1[redacted]");
  out = out.replace(/\b[A-Z0-9_]{0,48}(?:SECRET|TOKEN|PRIVATE|KEY)[A-Z0-9_]{0,48}\b/g, "[redacted-sensitive-token]");
  const home = env.HOME || os.homedir();
  if (home && home.length > 1) out = out.split(home).join("~");
  return out;
}

function redactValue(value: unknown, env: NodeJS.ProcessEnv, depth = 0): unknown {
  if (typeof value === "string") return redactSensitiveText(value, env).slice(-MAX_FIELD_CHARS);
  if (typeof value === "number" || typeof value === "boolean" || value === null) return value;
  if (Array.isArray(value)) return depth >= 3 ? "[truncated]" : value.slice(0, 20).map((item) => redactValue(item, env, depth + 1));
  if (value && typeof value === "object") {
    if (depth >= 3) return "[truncated]";
    const out: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value).slice(0, 40)) {
      out[key] = SENSITIVE_KEY_RE.test(key) ? "[redacted]" : redactValue(item, env, depth + 1);
    }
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
  const key = path.resolve(file);
  const previous = writeChains.get(key) ?? Promise.resolve();
  const run = previous.then(async () => {
    await mkdir(path.dirname(key), { recursive: true, mode: 0o700 });
    await chmod(path.dirname(key), 0o700);
    const safe = redactValue(event, env);
    const handle = await open(key, "a", 0o600);
    try {
      await chmod(key, 0o600);
      await handle.writeFile(JSON.stringify(safe) + "\n", "utf8");
      await handle.sync();
    } finally {
      await handle.close();
    }
  });
  const tail = run.catch(() => {});
  writeChains.set(key, tail);
  try {
    await run;
  } finally {
    if (writeChains.get(key) === tail) writeChains.delete(key);
  }
}

export function diagnosticLogPath(env: NodeJS.ProcessEnv = process.env): string | null {
  // 只有调用方明确给出状态目录时才落诊断文件，避免测试或一次性命令误写真实 HOME。
  const explicit = (env.MAPR_DIAGNOSTIC_LOG || "").trim();
  return explicit || null;
}
