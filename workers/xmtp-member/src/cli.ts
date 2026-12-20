#!/usr/bin/env node
import os from "node:os";
import * as nodeModule from "node:module";
import type { AssistantDiscoveryReport } from "./helper/discoverAssistants.ts";
import { stripUnicodeControlText } from "./textBoundary.ts";

export interface CliIO {
  stdout: (msg: string) => void;
  stderr: (msg: string) => void;
}

export type CliOutputMode = "human" | "json";

export interface JoinDeps {
  fetchImpl?: typeof fetch;
  sleep?: (ms: number) => Promise<void>;
  now?: () => number;
}

interface CliDeps {
  discoverAssistants?: () => Promise<AssistantDiscoveryReport>;
}

const CLI_HELP = `Parlor mapr 命令行

用法:
  mapr <命令> [参数]

命令:
  up                 启动本机助手
  discover / detect  查看这台电脑已安装哪些常见助手
  agent-mcp          查看或配置个人代理的 Parlor MCP 连接
  join               用邀请链接接入云端助手席位
  bridge             把本机助手桥接进房间
  mcp-approve-send   审批一次工具发送请求
  identity create    创建本机身份
  start              用 .env 启动成员进程
  request            发起一次授权请求
  consents           查看待批准请求
  approve / deny     批准或拒绝请求
  task               给房间里的助手派任务

可复制示例:
  mapr up --hub https://hub.wangdada8208.xyz --pair mpc_xxx
  mapr join "https://hub.wangdada8208.xyz/rooms/room-id?invite=token" --state-dir .
  mapr bridge --invite "https://hub.wangdada8208.xyz/rooms/room-id?invite=token" --exec "claude"
  mapr mcp-approve-send --seat seat-id --room room-id --text "允许发送这条消息"

机器模式:
  在命令中加 --json，或设置 MAPR_JSON=1。机器模式只输出结构化 JSON。
`;

function splitJsonMode(args: string[], env: NodeJS.ProcessEnv = process.env): { args: string[]; mode: CliOutputMode } {
  const filtered: string[] = [];
  let jsonFlag = false;
  for (const arg of args) {
    if (arg === "--json") {
      jsonFlag = true;
    } else {
      filtered.push(arg);
    }
  }
  return { args: filtered, mode: jsonFlag || env.MAPR_JSON === "1" ? "json" : "human" };
}

const SAFE_CLI_REASON_RE = /^[a-z][a-z0-9_]*(?::\d+)?$/;

function safeCliReason(err: unknown): string {
  const raw = err instanceof Error ? err.message : "";
  return SAFE_CLI_REASON_RE.test(raw) ? raw : "command_failed";
}

function writeUsageFailure(command: string, mode: CliOutputMode, io: CliIO): number {
  const safeCommand = command.replace(/[\x00-\x1F\x7F]/g, "").slice(0, 64);
  const visibleCommand = stripUnicodeControlText(safeCommand);
  if (mode === "json") {
    io.stderr(JSON.stringify({ ok: false, reason: "unknown_command", command: visibleCommand }));
    return 1;
  }
  const prefix = visibleCommand ? `不认识命令 "${visibleCommand}"。` : "缺少命令。";
  io.stderr(`${prefix}\n\n${CLI_HELP}`);
  return 1;
}

function parseArgs(args: string[]): {
  command: string;
  subCommand?: string;
  flags: Record<string, string>;
  positional: string[];
  valuelessFlags: string[];
  duplicateFlags: string[];
} {
  const flags: Record<string, string> = Object.create(null);
  const positional: string[] = [];
  const valuelessFlags: string[] = [];
  const duplicateFlags: string[] = [];
  let i = 0;
  const command = args[i++] || "";
  let subCommand: string | undefined;

  if (command === "identity" && args[i] === "create") {
    subCommand = args[i++];
  }

  while (i < args.length) {
    const arg = args[i];
    if (arg.startsWith("--")) {
      const raw = arg.slice(2);
      const equals = raw.indexOf("=");
      const key = equals >= 0 ? raw.slice(0, equals) : raw;
      const inlineValue = equals >= 0 ? raw.slice(equals + 1) : undefined;
      const next = args[i + 1];
      if (key !== "cap" && Object.prototype.hasOwnProperty.call(flags, key)) duplicateFlags.push(key);
      if (inlineValue !== undefined) {
        flags[key] = key === "cap" && flags.cap ? `${flags.cap},${inlineValue}` : inlineValue;
        i += 1;
      } else if (next && !next.startsWith("--")) {
        flags[key] = key === "cap" && flags.cap ? `${flags.cap},${next}` : next;
        i += 2;
      } else {
        flags[key] = "true";
        valuelessFlags.push(key);
        i += 1;
      }
    } else {
      positional.push(arg);
      i += 1;
    }
  }

  return { command, subCommand, flags, positional, valuelessFlags, duplicateFlags };
}

const COMMAND_FLAG_ALLOWLIST: Record<string, ReadonlySet<string>> = {
  up: new Set(["hub", "pair", "dir", "no-browser", "browser", "cap", "mode"]),
  discover: new Set(),
  detect: new Set(),
  "agent-mcp": new Set(["dir", "home", "agent", "seat"]),
  join: new Set(["hub", "name", "state-dir", "wait", "poll"]),
  "mcp-approve-send": new Set(["dir", "seat", "room", "text"]),
  "identity:create": new Set(["dir"]),
  start: new Set(["env"]),
  request: new Set(["port", "to", "scope", "from", "to-date", "purpose"]),
  consents: new Set(["port"]),
  approve: new Set(["port", "id"]),
  deny: new Set(["port", "id"]),
  task: new Set(["port", "to", "goal", "acceptance"]),
};

function assertKnownFlags(
  command: string,
  subCommand: string | undefined,
  flags: Record<string, string>,
  valuelessFlags: string[] = [],
  duplicateFlags: string[] = []
): void {
  const key = command === "identity" && subCommand ? `${command}:${subCommand}` : command;
  if (!Object.hasOwn(COMMAND_FLAG_ALLOWLIST, key)) return;
  const allowed = COMMAND_FLAG_ALLOWLIST[key];
  if (Object.keys(flags).some((flag) => !allowed.has(flag))) throw new Error("unknown_flag");
  if (duplicateFlags.length > 0) throw new Error("duplicate_flag");
  const booleanFlags = new Set(["browser", "no-browser"]);
  if (valuelessFlags.some((flag) => !booleanFlags.has(flag))) throw new Error("missing_flag_value");
}

function assertPositionalContract(command: string, subCommand: string | undefined, positional: string[]): void {
  const key = command === "identity" && subCommand ? `${command}:${subCommand}` : command;
  const maxPositional: Partial<Record<string, number>> = {
    up: 0,
    discover: 0,
    detect: 0,
    "agent-mcp": 1,
    join: 1,
    "mcp-approve-send": 0,
    "identity:create": 0,
    start: 0,
    request: 0,
    consents: 0,
    approve: 1,
    deny: 1,
    task: 0,
  };
  const maximum = Object.hasOwn(maxPositional, key) ? maxPositional[key] : undefined;
  if (maximum !== undefined && positional.length > maximum) throw new Error("unexpected_positional");
}

export async function runCli(
  args: string[],
  io: CliIO = { stdout: (m) => console.log(m), stderr: (m) => console.error(m) },
  deps: CliDeps = {}
): Promise<number> {
  // Node 22.8+ 的编译缓存只是安静加速：不可用时继续按原路径逐文件解析。
  nodeModule.enableCompileCache?.();
  if (!okArgv(args)) return badArgv(io);
  const { args: cliArgs, mode } = splitJsonMode(args);
  if (cliArgs[0] === "bridge") {
    const { runBridgeCommand } = await import("./bot-bridge.ts");
    return runBridgeCommand(cliArgs.slice(1), io);
  }
  if (cliArgs[0] === "--help" || cliArgs[0] === "-h" || cliArgs[0] === "help") {
    io.stdout(CLI_HELP);
    return 0;
  }
  const { command, subCommand, flags, positional, valuelessFlags, duplicateFlags } = parseArgs(cliArgs);
  const port = flags.port || process.env.OWNER_NOTES_PORT || "8787";

  try {
    if (!command) return writeUsageFailure("", mode, io);
    assertKnownFlags(command, subCommand, flags, valuelessFlags, duplicateFlags);
    assertPositionalContract(command, subCommand, positional);

    if (command === "up") {
      // 本机助手是长驻进程：runHelper 直到收到 SIGINT/SIGTERM 才返回。
      const { parseUpArgs, runHelper } = await import("./helper/up.ts");
      const options = parseUpArgs(flags, process.env, os.homedir());
      io.stdout(JSON.stringify({ ok: true, helper: "starting", hub: options.hubOrigin, dir: options.rootDir }));
      return await runHelper(options);
    }

    const { runCliCommand } = await import("./cliCommands.ts");
    return await runCliCommand({
      command,
      subCommand,
      flags,
      positional,
      mode,
      io,
      port,
      usageFailure: () => writeUsageFailure(command, mode, io),
      discoverAssistants: deps.discoverAssistants,
    });
  } catch (err: any) {
    const rawReason = err instanceof Error && err.message ? err.message : "error";
    if (command === "join" && mode === "human") {
      const { classifyJoinReason, joinFailureText } = await import("./cliJoin.ts");
      io.stderr(joinFailureText(classifyJoinReason(rawReason), safeCliReason(err) === "command_failed" ? "" : rawReason));
    } else {
      io.stderr(JSON.stringify({ ok: false, reason: safeCliReason(err) }));
    }
    return 1;
  }
}

if (process.argv[1] && process.argv[1].endsWith("cli.ts")) {
  runCli(process.argv.slice(2)).then((code) => {
    if (code !== 0) process.exit(code);
  });
}

function okArgv(args: unknown): args is string[] {
  return Array.isArray(args) && args.every((arg) => typeof arg === "string") &&
    !args.some((arg, i) => i === 0 ? arg.includes("\0") : arg.startsWith("--") && (arg.includes("=") ? arg.slice(0, arg.indexOf("=")) : arg).includes("\0"));
}
function badArgv(io: CliIO): number {
  io.stderr(JSON.stringify({ ok: false, reason: "invalid_cli_argument" }));
  return 1;
}
