import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdir } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import type { CliIO, CliOutputMode } from "./cli.ts";
import { isAddress, isBoundedText, isDateRange, KNOWN_SCOPES } from "./envelope.ts";
import { HUB_RESPONSE_MAX_BYTES, hubRequestInit, readJsonResponseBounded } from "./hubHttp.ts";
import type { AssistantDiscoveryReport } from "./helper/discoverAssistants.ts";
import { writeTextSecureExclusive } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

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

interface CliCommandInput {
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

function validRequestFields(flags: Record<string, string>): {
  to: string;
  scope: string;
  date_from: string;
  date_to: string;
  purpose: string;
} {
  const to = (flags.to || "").trim().toLowerCase();
  if (!isAddress(to)) throw new Error("bad_address");
  const scope = flags.scope || "calendar.free_busy";
  if (!(KNOWN_SCOPES as readonly string[]).includes(scope)) throw new Error("unknown_scope");
  const date_from = flags.from || "";
  const date_to = flags["to-date"] || "";
  if (!isDateRange({ date_from, date_to })) throw new Error("bad_range");
  const purpose = (flags.purpose || "").trim();
  if (purpose.length > 280) throw new Error("purpose_too_long");
  if (!isBoundedText(purpose, 280)) throw new Error("bad_purpose");
  return { to, scope, date_from, date_to, purpose };
}

function validTaskFields(flags: Record<string, string>): { to: string; goal: string; acceptance: string[] } {
  const to = (flags.to || "").trim().toLowerCase();
  if (!isAddress(to)) throw new Error("invalid_to");
  const goalInput = flags.goal || "";
  const goal = goalInput.trim();
  if (!goal || goalInput.length > 500 || !isBoundedText(goal, 500)) throw new Error("invalid_goal");
  const acceptance = (flags.acceptance || "").split(",").map((item) => item.trim());
  if (
    acceptance.length === 0
    || acceptance.length > 5
    || acceptance.some((item) => !item || item.length > 200 || !isBoundedText(item, 200))
  ) {
    throw new Error("invalid_acceptance");
  }
  return { to, goal, acceptance };
}

function safeConsentsList(data: unknown): unknown[] {
  const consents = (data as { consents?: unknown } | null)?.consents;
  return Array.isArray(consents) ? consents : [];
}

function assertSafeCliPathFlags(command: string, subCommand: string | undefined, flags: Record<string, string>): void {
  if (command === "identity" && subCommand === "create" && hasUnicodeControlText(flags.dir || ".")) {
    throw new Error("invalid_dir");
  }
  if (command === "start" && hasUnicodeControlText(flags.env || ".env")) {
    throw new Error("invalid_env_path");
  }
  if (command === "agent-mcp") {
    if (flags.dir && hasUnicodeControlText(flags.dir)) throw new Error("invalid_dir");
    if (flags.home && hasUnicodeControlText(flags.home)) throw new Error("invalid_home_dir");
    if (flags.agent && hasUnicodeControlText(flags.agent)) throw new Error("invalid_agent_key");
    if (flags.seat && hasUnicodeControlText(flags.seat)) throw new Error("invalid_seat_id");
  }
  if (command === "mcp-approve-send") {
    if (flags.dir && hasUnicodeControlText(flags.dir)) throw new Error("invalid_dir");
    if (flags.room && hasUnicodeControlText(flags.room)) throw new Error("invalid_room_id");
    if (flags.text && hasUnicodeControlText(flags.text)) throw new Error("invalid_send_text");
  }
}

export async function runCliCommand(input: CliCommandInput): Promise<number> {
  const { command, subCommand, flags, positional, mode, io, port } = input;
    assertSafeCliPathFlags(command, subCommand, flags);
    const consentId = positional[0] || flags.id || "";
    if ((command === "approve" || command === "deny") && hasUnicodeControlText(consentId)) throw new Error("invalid_consent_id");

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
        child.once("error", () => resolve(1));
        child.once("close", (code) => resolve(code ?? 0));
      });
    }

    if (command === "request") {
      const { to, scope, date_from, date_to, purpose } = validRequestFields(flags);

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
      io.stdout(JSON.stringify(safeConsentsList(data)));
      return res.ok ? 0 : 1;
    }

    if (command === "approve") {
      const id = consentId;
      if (id === "." || id === "..") throw new Error("invalid_consent_id");
      if (positional[0] && flags.id) throw new Error("conflicting_consent_id");
      if (id.length > 64 || /[\x00-\x1F\x7F]/.test(id)) throw new Error("invalid_consent_id");
      if (!id) throw new Error("consent_id_required");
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
      const id = consentId;
      if (id === "." || id === "..") throw new Error("invalid_consent_id");
      if (positional[0] && flags.id) throw new Error("conflicting_consent_id");
      if (id.length > 64 || /[\x00-\x1F\x7F]/.test(id)) throw new Error("invalid_consent_id");
      if (!id) throw new Error("consent_id_required");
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
      const { to, goal, acceptance } = validTaskFields(flags);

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
      if (!["status", "snippet", "install", "remove"].includes(action)) throw new Error("invalid_agent_mcp_action");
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
        if (!agent) throw new Error("agent_required");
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
        if (!agent) throw new Error("agent_required");
        if (!seat) throw new Error("seat_id_required");
        const body = { seatId: seat, method: "auto", confirm: true };
        const result = action === "install" ? await service.install(agent, body) : await service.remove(agent, body);
        io.stdout(JSON.stringify(result));
        return 0;
      }
    }

    if (command === "mcp-approve-send") {
      const root = flags.dir || process.env.MAPR_DIR || path.join(os.homedir(), ".mapr");
      const seat = flags.seat || "";
      const [{ SEAT_ID_RE }, { authorizeMcpSend }] = await Promise.all([
        import("./helper/seats.ts"),
        import("./mcp.ts"),
      ]);
      if (!seat) throw new Error("seat_id_required");
      if (!SEAT_ID_RE.test(seat)) throw new Error("invalid_seat_id");
      if (!flags.room) throw new Error("room_required");
      if (!flags.text) throw new Error("text_required");
      const dir = path.join(root, "seats", seat, "state");
      const approval = await authorizeMcpSend(dir, flags.room, flags.text).catch(() => {
        throw new Error("invalid_send_approval");
      });
      io.stdout(JSON.stringify({ approval }));
      return 0;
    }

  return input.usageFailure();
}
