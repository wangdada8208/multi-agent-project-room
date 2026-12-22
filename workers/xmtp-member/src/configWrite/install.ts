import { constants } from "node:fs";
import { open } from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import type { ConfigTarget, PersonalAgentSpec } from "../personalAgents/types.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import { resolveWhitelistedPath } from "../personalAgents/detect.ts";
import { assertNoSymlinkWithin, atomicEditTextFile } from "./atomic.ts";
import { hasConfigControlChars } from "./controlChars.ts";
import { upsertJsonServer } from "./jsonConfig.ts";
import { upsertYamlServer } from "./yamlConfig.ts";
import { upsertTomlServer } from "./tomlConfig.ts";
import { jsonEntry, serverNameForSeat, tomlFields, yamlFields } from "./mcpTargets.ts";
import { ConfigWriteError, type ConfigWriteOutcome, type McpConnection } from "./types.ts";

const connectionSchema = z.object({ url: z.string().url(), token: z.string().regex(/^[a-f0-9]{64}$/) });
export async function readMcpConnection(stateDir: string, seatId: string): Promise<McpConnection> {
  assertSafeMcpStateDir(stateDir);
  const serverName = safeMcpServerName(seatId);
  const file = path.join(stateDir, "mcp.json");
  let handle;
  try {
    handle = await open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
    const st = await handle.stat();
    if (!st.isFile() || (st.mode & 0o077) || st.size > 4096) throw new Error("unsafe");
    if (st.nlink !== 1) throw new Error("unsafe");
    const parsed = connectionSchema.safeParse(JSON.parse(await handle.readFile("utf8")));
    if (!parsed.success || !/^http:\/\/(?:127\.0\.0\.1|localhost|\[::1\]):\d+\/mcp$/.test(parsed.data.url)) throw new Error("bad");
    await chkUtf8(handle);
    const portText = /:(\d+)\/mcp$/.exec(parsed.data.url)?.[1] ?? "";
    const port = Number(portText);
    if ((portText.length > 1 && portText.startsWith("0")) || !Number.isSafeInteger(port) || port < 1 || port > 65_535) throw new Error("bad");
    return { ...parsed.data, serverName };
  } catch {
    throw new ConfigWriteError("mcp_connection_unavailable");
  } finally {
    await handle?.close().catch(() => {});
  }
}

export function writableTarget(spec: PersonalAgentSpec, platform: NodeJS.Platform): ConfigTarget {
  if (spec.registration.mode === "copy-only") throw new ConfigWriteError("copy_only");
  const target = spec.configTargets[0];
  if (!target || spec.registration.mode !== "file-first") throw new ConfigWriteError("unsupported_agent");
  targetPathFor(target, platform);
  return target;
}

export async function installMcpConfiguration(input: {
  spec: PersonalAgentSpec;
  target: ConfigTarget;
  connection: McpConnection;
  homeDir: string;
  platform: NodeJS.Platform;
}): Promise<ConfigWriteOutcome> {
  const file = resolveWhitelistedPath(input.homeDir, input.target, input.platform);
  await assertNoSymlinkWithin(input.homeDir, file);
  const { connection, target } = input;
  const edited = await atomicEditTextFile(file, (current) => {
    let next: string;
    if (target.format === "json") next = upsertJsonServer(current, target.serverPath, connection.serverName, jsonEntry(target, connection));
    else if (target.format === "yaml") next = upsertYamlServer(current, target.rootKey, connection.serverName, yamlFields(target, connection));
    else next = upsertTomlServer(current, target.style, connection.serverName, tomlFields(target, connection));
    return next === current ? { action: "noop" } : { action: "write", text: next };
  });
  return { changed: edited.changed, targetId: target.id, configLabel: target.label };
}

function assertSafeMcpStateDir(stateDir: unknown): asserts stateDir is string {
  if (typeof stateDir !== "string" || stateDir.trim().length === 0 || hasConfigControlChars(stateDir)) {
    throw new ConfigWriteError("mcp_connection_unavailable");
  }
}

function safeMcpServerName(seatId: unknown): string {
  if (typeof seatId !== "string") throw new ConfigWriteError("mcp_connection_unavailable");
  try {
    return serverNameForSeat(seatId);
  } catch {
    throw new ConfigWriteError("mcp_connection_unavailable");
  }
}

async function chkUtf8(handle: Awaited<ReturnType<typeof open>>): Promise<void> {
  const st = await handle.stat();
  const buf = Buffer.alloc(Math.min(st.size, 4097));
  const { bytesRead } = await handle.read(buf, 0, buf.length, 0);
  new TextDecoder("utf-8", { fatal: true }).decode(buf.subarray(0, bytesRead));
}
