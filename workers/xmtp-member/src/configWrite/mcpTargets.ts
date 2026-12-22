import type { JsonConfigTarget, TomlConfigTarget, YamlConfigTarget } from "../personalAgents/types.ts";
import { hasConfigControlChars } from "./controlChars.ts";
import type { McpConnection } from "./types.ts";
import { ConfigWriteError } from "./types.ts";

const UNSAFE_TARGET_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const INVISIBLE_ESCAPE_RE = /[\u007f-\u009f\p{Cf}\p{Zl}\p{Zp}]/gu;

function escapeConfigString(value: string): string {
  return JSON.stringify(value).replace(INVISIBLE_ESCAPE_RE, (ch) =>
    Array.from({ length: ch.length }, (_, i) => `\\u${ch.charCodeAt(i).toString(16).padStart(4, "0")}`).join("")
  );
}

export function serverNameForSeat(seatId: string): string {
  if (UNSAFE_TARGET_KEYS.has(seatId)) throw new ConfigWriteError("invalid_seat_id");
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId)) throw new ConfigWriteError("invalid_seat_id");
  return `parlor-${seatId}`;
}
function auth(connection: McpConnection): string { return `Bearer ${connection.token}`; }
const q = escapeConfigString;

const RESERVED_JSON_ENTRY_FIELDS = new Set(["headers", "oauth"]);

function assertValidJsonEntryFieldNames(target: JsonConfigTarget): void {
  const urlField = target.entry.urlField;
  const typeField = target.entry.typeField;
  if (
    typeof urlField !== "string" ||
    !urlField ||
    /[\x00-\x1f\x7f]/.test(urlField) ||
    hasConfigControlChars(urlField) ||
    UNSAFE_TARGET_KEYS.has(urlField) ||
    RESERVED_JSON_ENTRY_FIELDS.has(urlField) ||
    (typeField !== undefined && (
      typeof typeField !== "string" ||
      !typeField ||
      /[\x00-\x1f\x7f]/.test(typeField) ||
      hasConfigControlChars(typeField) ||
      UNSAFE_TARGET_KEYS.has(typeField) ||
      RESERVED_JSON_ENTRY_FIELDS.has(typeField)
    ))
  ) {
    throw new ConfigWriteError("invalid_mcp_target");
  }
}

export function jsonEntry(target: JsonConfigTarget, connection: McpConnection): unknown {
  assertValidJsonEntryFieldNames(target);
  if (UNSAFE_TARGET_KEYS.has(target.entry.urlField) || (target.entry.typeField && UNSAFE_TARGET_KEYS.has(target.entry.typeField))) {
    throw new ConfigWriteError("invalid_mcp_target");
  }
  const out: Record<string, unknown> = { ...(target.entry.extra ?? {}) };
  for (const key of UNSAFE_TARGET_KEYS) if (Object.hasOwn(out, key)) delete out[key];
  if (target.entry.typeField && target.entry.typeValue) out[target.entry.typeField] = target.entry.typeValue;
  out[target.entry.urlField] = connection.url;
  out.headers = { Authorization: auth(connection) };
  if (target.entry.oauthFalse) out.oauth = false;
  return out;
}

export function yamlFields(target: YamlConfigTarget, connection: McpConnection): string[] {
  if (target.entryStyle === "goose") {
    if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(connection.serverName)) throw new ConfigWriteError("invalid_seat_id");
    return [
      `name: ${connection.serverName}`,
      "type: streamable_http",
      "enabled: true",
      `uri: ${q(connection.url)}`,
      "timeout: 60",
      "headers:",
      `  Authorization: ${q(auth(connection))}`,
    ];
  }
  return [
    "type: streamable_http",
    `url: ${q(connection.url)}`,
    "headers:",
    `  Authorization: ${q(auth(connection))}`,
  ];
}

export function tomlFields(target: TomlConfigTarget, connection: McpConnection): string[] {
  if (target.style === "codex-table") return [
    `url = ${q(connection.url)}`,
    `bearer_token = ${q(connection.token)}`,
  ];
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(connection.serverName)) throw new ConfigWriteError("invalid_seat_id");
  return [
    `name = ${q(connection.serverName)}`,
    `type = "streamable-http"`,
    `url = ${q(connection.url)}`,
    `headers = { Authorization = ${q(auth(connection))} }`,
  ];
}
