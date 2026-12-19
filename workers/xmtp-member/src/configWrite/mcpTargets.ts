import type { JsonConfigTarget, TomlConfigTarget, YamlConfigTarget } from "../personalAgents/types.ts";
import type { McpConnection } from "./types.ts";
import { ConfigWriteError } from "./types.ts";

export function serverNameForSeat(seatId: string): string {
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId)) throw new ConfigWriteError("invalid_seat_id");
  return `parlor-${seatId}`;
}
function auth(connection: McpConnection): string { return `Bearer ${connection.token}`; }
const q = JSON.stringify;

export function jsonEntry(target: JsonConfigTarget, connection: McpConnection): unknown {
  const out: Record<string, unknown> = { ...(target.entry.extra ?? {}) };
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
  return [
    `name = ${q(connection.serverName)}`,
    `type = "streamable-http"`,
    `url = ${q(connection.url)}`,
    `headers = { Authorization = ${q(auth(connection))} }`,
  ];
}
