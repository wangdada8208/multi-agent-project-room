import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import type { CliIO, CliOutputMode } from "./cli.ts";
import { HUB_RESPONSE_MAX_BYTES, hubRequestInit, readJsonResponseBounded } from "./hubHttp.ts";
import type { AssistantDiscoveryReport } from "./helper/discoverAssistants.ts";
import { writeTextSecureExclusive } from "./secureFile.ts";

const OWNER_API_TIMEOUT_MS = 2_000;

export function normalizeOwnerApiPort(port: string): string {
  if (!/^\d{1,5}$/.test(port)) throw new Error("invalid_owner_port");
  const value = Number(port);
  if (!Number.isInteger(value) || value < 1 || value > 65535) throw new Error("invalid_owner_port");
  return String(value);
}

async function ownerApiJson(port: string, pathname: string, init: RequestInit): Promise<{ res: Response; data: unknown }> {
  const ownerPort = normalizeOwnerApiPort(port);
  let res: Response;
  try {
    res = await fetch(`http://127.0.0.1:${ownerPort}${pathname}`, hubRequestInit(init, OWNER_API_TIMEOUT_MS));
  } catch {
    throw new Error("owner_api_unavailable");
  }
  try {
    return { res, data: await readJsonResponseBounded(res, HUB_RESPONSE_MAX_BYTES) };
  } catch {
    throw new Error("owner_api_invalid_response");
  }
}

export interface CliCommandInput {
  command: string;
  subCommand?: string;
  flags: Record<string, string>;
  positional: string[];
  mode: CliOutputMode;
  io: CliIO;
  port: string;
  usageFailure: () => number;
  discoverAssistants?: () => Promise<AssistantDiscoveryReport>;
}

export async function runCliCommand(input: CliCommandInput): Promise<number> {
  const { command, subCommand, flags, positional, mode, io, port } = input;

    if (command === "discover" || command === "detect") {
      const discoveryModule = await import("./helper/discoverAssistants.ts");
      const discover = input.discoverAssistants ?? discoveryModule.discoverAssistants;
      let report: AssistantDiscoveryReport;
      try {
        report = discoveryModule.sanitizeAssistantDiscoveryReport(await discover(), new Date().toISOString());
      } catch {
        const reason = "discover_failed";
        if (mode === "json") io.stderr(JSON.stringify({ ok: false, reason }));
        else io.stderr("这次助手探测没有完成，请稍后再试。");
        return 1;
      }
      if (mode === "json") io.stdout(JSON.stringify(report));
      else io.stdout(discoveryModule.formatAssistantDiscoveryReport(report));
      return 0;
    }

    if (command === "identity" && subCommand === "create") {
      const dir = flags.dir || ".";
      const { generatePrivateKey, privateKeyToAccount } = await import("viem/accounts");
      const key = generatePrivateKey();
      const account = privateKeyToAccount(key);
      const dbKey = "0x" + randomBytes(32).toString("hex");

      const envContent = [
        `XMTP_WALLET_KEY=${key}`,
        `XMTP_DB_ENCRYPTION_KEY=${dbKey}`,
        `XMTP_ENV=dev`,
        "",
      ].join("\n");

      await mkdir(dir, { recursive: true });
      await writeTextSecureExclusive(path.join(dir, ".env"), envContent);

      io.stdout(JSON.stringify({ address: account.address.toLowerCase() }));
      return 0;
    }

    if (command === "start") {
      const envFile = flags.env || ".env";
      const indexPath = path.resolve(import.meta.dirname, "index.ts");
      const child = spawn(process.execPath, ["--env-file=" + envFile, "--experimental-strip-types", indexPath], {
        stdio: "inherit",
      });
      return new Promise<number>((resolve) => {
        child.on("close", (code) => resolve(code ?? 0));
      });
    }

    if (command === "request") {
      const to = flags.to || "";
      const scope = flags.scope || "calendar.free_busy";
      const date_from = flags.from || "";
      const date_to = flags["to-date"] || "";
      const purpose = flags.purpose || "";

      const { res, data } = await ownerApiJson(port, "/api/requests", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-MAPR-Owner": "1",
        },
        body: JSON.stringify({ to, scope, date_from, date_to, purpose }),
      });
      io.stdout(JSON.stringify(data));
      return res.ok ? 0 : 1;
    }

    if (command === "consents") {
      const { res, data } = await ownerApiJson(port, "/api/state", {
        headers: {
          "X-MAPR-Owner": "1",
        },
      });
      io.stdout(JSON.stringify((data as { consents?: unknown[] }).consents || []));
      return res.ok ? 0 : 1;
    }

    if (command === "approve") {
      const id = positional[0] || flags.id || "";
      const { res, data } = await ownerApiJson(port, `/api/consents/${encodeURIComponent(id)}/approve`, {
        method: "POST",
        headers: {
          "X-MAPR-Owner": "1",
        },
      });
      io.stdout(JSON.stringify(data));
      return res.ok ? 0 : 1;
    }

    if (command === "deny") {
      const id = positional[0] || flags.id || "";
      const { res, data } = await ownerApiJson(port, `/api/consents/${encodeURIComponent(id)}/deny`, {
        method: "POST",
        headers: {
          "X-MAPR-Owner": "1",
        },
      });
      io.stdout(JSON.stringify(data));
      return res.ok ? 0 : 1;
    }

    if (command === "task") {
      const to = flags.to || "";
      const goal = flags.goal || "";
      const acceptanceRaw = flags.acceptance || "";
      const acceptance = acceptanceRaw.split(",").map((s) => s.trim()).filter(Boolean);

      const { res, data } = await ownerApiJson(port, "/api/tasks", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-MAPR-Owner": "1",
        },
        body: JSON.stringify({ to, goal, acceptance }),
      });
      io.stdout(JSON.stringify(data));
      return res.ok ? 0 : 1;
    }

    if (command === "join") {
      const { runJoinCommand } = await import("./cliJoin.ts");
      return await runJoinCommand(positional[0] || "", flags, io, mode);
    }

    if (command === "agent-mcp") {
      const action = positional[0] || "status";
      const root = flags.dir || process.env.MAPR_DIR || path.join(os.homedir(), ".mapr");
      const homeDir = flags.home || os.homedir();
      const [{ createAgentIntegrationService }, { defaultDetectDeps }] = await Promise.all([
        import("./helper/agentIntegrations.ts"),
        import("./helper/knownAgents.ts"),
      ]);
      const service = createAgentIntegrationService({
        rootDir: path.resolve(root),
        homeDir: path.resolve(homeDir),
        platform: process.platform,
        detectDeps: defaultDetectDeps(path.resolve(homeDir)),
      });
      if (action === "status") {
        const rows = await service.list();
        if (mode === "json") io.stdout(JSON.stringify({ integrations: rows }));
        else io.stdout(rows.map((row) => `${row.key}\t${row.displayName}\t${row.detected ? "已发现" : "未发现"}\t${row.integrationState}`).join("\n"));
        return 0;
      }
      if (action === "snippet") {
        const agent = flags.agent || "";
        if (!agent) {
          io.stderr("Usage: mapr agent-mcp snippet --agent KEY");
          return 1;
        }
        const result = await service.snippet(agent);
        if (mode === "json") {
          io.stdout(JSON.stringify(result));
        } else {
          const steps = result.instructions.split("\n").map((line, index) => `${index + 1}. ${line}`).join("\n");
          io.stdout(`${result.displayName} 配置片段（${result.configLabel}）\n\n${steps}\n\n${result.snippet}`);
        }
        return 0;
      }
      if (action === "install" || action === "remove") {
        const agent = flags.agent || "";
        const seat = flags.seat || "";
        if (!agent || !seat) {
          io.stderr(`Usage: mapr agent-mcp ${action} --agent KEY --seat SEAT_ID`);
          return 1;
        }
        const body = { seatId: seat, method: "auto", confirm: true };
        const result = action === "install" ? await service.install(agent, body) : await service.remove(agent, body);
        io.stdout(JSON.stringify(result));
        return 0;
      }
      io.stderr("Usage: mapr agent-mcp status|snippet --agent KEY|install --agent KEY --seat SEAT_ID|remove --agent KEY --seat SEAT_ID");
      return 1;
    }

    if (command === "mcp-approve-send") {
      const root = flags.dir || process.env.MAPR_DIR || path.join(os.homedir(), ".mapr");
      const seat = flags.seat || "";
      const [{ SEAT_ID_RE }, { authorizeMcpSend }] = await Promise.all([
        import("./helper/seats.ts"),
        import("./mcp.ts"),
      ]);
      if (!SEAT_ID_RE.test(seat) || !flags.room || !flags.text) {
        io.stderr("Usage: mapr mcp-approve-send --seat ID --room ID --text TEXT");
        return 1;
      }
      const dir = path.join(root, "seats", seat, "state");
      const approval = await authorizeMcpSend(dir, flags.room, flags.text).catch(() => {
        throw new Error("invalid_send_approval");
      });
      io.stdout(JSON.stringify({ approval }));
      return 0;
    }

  return input.usageFailure();
}
