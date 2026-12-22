import {
  dedupeByKey,
  isDangerousPrototypeKey,
  normalizeTokenKey,
  safeRecordLookup,
} from "../domain/coreDomainAndClientGuards";

export interface DetectedAssistant {
  key: string;
  displayName: string;
  description: string;
}

interface CanonicalAssistant extends DetectedAssistant {
  aliases: readonly string[];
}

const CANONICAL_ASSISTANTS: readonly CanonicalAssistant[] = [
  {
    key: "claude-code",
    displayName: "Claude Code",
    description: "适合修改、审查和解释代码",
    aliases: ["claude", "claude-code", "claude code"],
  },
  {
    key: "codex",
    displayName: "Codex",
    description: "适合实现任务、修复问题和解释改动",
    aliases: ["codex", "openai-codex", "openai codex"],
  },
  {
    key: "gemini-cli",
    displayName: "Gemini CLI",
    description: "适合终端里的日常开发协作",
    aliases: ["gemini", "gemini-cli", "gemini cli"],
  },
  {
    key: "cursor-agent",
    displayName: "Cursor",
    description: "适合边看项目边改代码",
    aliases: ["cursor", "cursor-agent", "cursor agent"],
  },
  {
    key: "devin",
    displayName: "Devin",
    description: "适合独立完成较长的软件任务",
    aliases: ["devin", "devin-ai", "devin ai"],
  },
  {
    key: "opencode",
    displayName: "OpenCode",
    description: "适合在终端里完成开发任务",
    aliases: ["opencode", "open-code", "open code"],
  },
];

function normalizeToken(value: string): string {
  return normalizeTokenKey(value);
}

function canonicalFor(value: string): CanonicalAssistant | undefined {
  const token = normalizeToken(value);
  return CANONICAL_ASSISTANTS.find((item) =>
    item.aliases.some((alias) => normalizeToken(alias) === token),
  );
}

function objectEntries(value: object): [string, unknown][] {
  return Object.entries(value as Record<string, unknown>).filter(
    ([key]) => !isDangerousPrototypeKey(key),
  );
}

function detectionContainer(value: unknown): unknown {
  if (Array.isArray(value)) return value;
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  for (const key of ["detected_assistants", "detectedAssistants", "assistants"]) {
    const nested = safeRecordLookup(record, key);
    if (Array.isArray(nested) || (typeof nested === "object" && nested !== null)) return nested;
  }
  return null;
}

function entryParts(entry: unknown, fallbackKey = ""): { keyText: string; detected: boolean } | null {
  if (typeof entry === "string") return { keyText: entry, detected: true };
  if (typeof entry !== "object" || entry === null) return null;
  const record = entry as Record<string, unknown>;
  const falseFlags = [record.detected, record.installed, record.available]
    .filter((value) => typeof value === "boolean");
  if (falseFlags.some((value) => value === false)) return null;
  const keyText = [record.key, record.id, record.kind, record.assistant, record.product, record.name, record.displayName, record.display_name, record.label]
    .find((value): value is string => typeof value === "string" && value.trim().length > 0);
  return keyText || fallbackKey ? { keyText: keyText ?? fallbackKey, detected: true } : null;
}

/** 把本机助手的多种前向兼容返回形状整理成六个已知产品的一键入口。未知或显式未发现的项目会被静默忽略。 */
export function parseDetectedAssistants(value: unknown): DetectedAssistant[] {
  const container = detectionContainer(value);
  if (!container) return [];
  const rawEntries: { keyText: string; detected: boolean }[] = [];

  if (Array.isArray(container)) {
    for (const entry of container) {
      const parsed = entryParts(entry);
      if (parsed) rawEntries.push(parsed);
    }
  } else if (typeof container === "object" && container !== null) {
    for (const [key, entry] of objectEntries(container)) {
      if (typeof entry === "boolean") {
        if (entry) rawEntries.push({ keyText: key, detected: true });
        continue;
      }
      const parsed = entryParts(entry, key);
      if (parsed) rawEntries.push(parsed);
    }
  }

  const byKey = new Map<string, DetectedAssistant>();
  for (const raw of dedupeByKey(rawEntries, (item) => (item.detected ? normalizeToken(item.keyText) : null))) {
    if (!raw.detected) continue;
    const canonical = canonicalFor(raw.keyText);
    if (!canonical || byKey.has(canonical.key)) continue;
    byKey.set(canonical.key, {
      key: canonical.key,
      displayName: canonical.displayName,
      description: canonical.description,
    });
  }
  return CANONICAL_ASSISTANTS
    .map((item) => byKey.get(item.key))
    .filter((item): item is DetectedAssistant => Boolean(item));
}

/** 判断响应里是否真的带了自动发现字段；全 false 的零发现结果也算有效响应。 */
export function hasDetectedAssistantsPayload(value: unknown): boolean {
  return detectionContainer(value) !== null;
}
