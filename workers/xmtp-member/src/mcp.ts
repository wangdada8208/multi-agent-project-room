import { isUtf8 } from "node:buffer";
import { randomBytes, timingSafeEqual } from "node:crypto";
import { link, lstat, opendir, unlink } from "node:fs/promises";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import net from "node:net";
import path from "node:path";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z } from "zod";
import type { MemberAccess } from "./capabilities.ts";
import type { RoomInbox } from "./roomInbox.ts";
import { readStateFileNoFollow, writeJsonSecure, writeTextSecureExclusive } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";
import type { SeatWorkStateEmit } from "./workState.ts";

export const MCP_CONNECTION_FILE = "mcp.json";
const approvalId = z.uuid();
const MCP_ROOM_ID_MAX_CHARS = 128;
const MCP_APPROVAL_TTL_MS = 5 * 60_000;
const roomIdSchema = z.string().min(1).max(MCP_ROOM_ID_MAX_CHARS).regex(/^[^\x00-\x1F\x7F]+$/);
const sendArgs = { roomId: roomIdSchema, text: z.string().min(1).max(4000).regex(/^[^\x00-\x08\x0B\x0C\x0E-\x1F\x7F]*$/) };
sendArgs.roomId = roomIdSchema.refine((v) => !hasUnicodeControlText(v));
sendArgs.text = sendArgs.text.refine((v) => !hasUnicodeControlText(v.replace(/[\t\n\r]/g, ""), { allowJoiners: true }));
const approvedSend = z.object({ ...sendArgs, expiresAt: z.number().int().positive().safe() });

function plausibleApprovalExpiry(expiresAt: number, now = Date.now()): boolean {
  return expiresAt > now && expiresAt <= now + MCP_APPROVAL_TTL_MS + 1_000;
}

const replyToolArgs = z.strictObject({ ...sendArgs, approval: approvalId });

const approvalPath = (dir: string, id: string) => path.join(dir, "mcp-approvals", id + ".json");
export const MAX_MCP_APPROVAL_FILES = 64;

async function readApprovalFile(file: string): Promise<{ expiresAt: number } | null> {
  try {
    const text = await readStateFileNoFollow(file, "MCP approval", 4096, { requirePrivate: true });
    if (text === null || !approvalOk(text, file)) return null;
    const parsed = approvedSend.safeParse(JSON.parse(text));
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

const storedApprovalSend = z.strictObject({ id: approvalId, ...approvedSend.shape });

function approvalOk(text: string, file: string): boolean {
  try {
    const stored = storedApprovalSend.safeParse(JSON.parse(text));
    const fileId = path.basename(file).replace(/\.json$/, "");
    return stored.success && stored.data.id === fileId;
  } catch {
    return false;
  }
}

async function pruneMcpApprovals(dir: string, maxFiles = MAX_MCP_APPROVAL_FILES): Promise<void> {
  if (!Number.isInteger(maxFiles) || maxFiles <= 0) throw new Error("invalid_mcp_approval_limit");
  if (maxFiles > MAX_MCP_APPROVAL_FILES) throw new Error("invalid_mcp_approval_limit");
  const d = path.join(dir, "mcp-approvals"), now = Date.now(), retained: { name: string; expiresAt: number }[] = [];
  let l; try { l = await opendir(d); } catch { return; }
  try { for await (const e of l) {
    if (!e.isFile() || !e.name.endsWith(".json")) continue;
    const file = path.join(d, e.name), approval = await readApprovalFile(file);
    if (!approval || !plausibleApprovalExpiry(approval.expiresAt, now)) { await unlink(file).catch(() => {}); continue; }
      retained.push({ name: e.name, expiresAt: approval.expiresAt });
      retained.sort((a, b) => a.expiresAt - b.expiresAt || a.name.localeCompare(b.name));
      if (retained.length > maxFiles) retained.shift();
    }
  } finally {
    await l.close().catch(() => {});
  }
  if (retained.length < maxFiles) return;
  const cutoff = retained[0];
  const beforeCutoff = (candidate: { name: string; expiresAt: number }) =>
    candidate.expiresAt < cutoff.expiresAt || (candidate.expiresAt === cutoff.expiresAt && candidate.name.localeCompare(cutoff.name) < 0);
  const second = await opendir(d);
  try {
    for await (const entry of second) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const approval = await readApprovalFile(path.join(d, entry.name));
      if (approval && beforeCutoff({ name: entry.name, expiresAt: approval.expiresAt })) {
        await unlink(path.join(d, entry.name)).catch(() => {});
      }
    }
  } finally {
    await second.close().catch(() => {});
  }
}

const approvalIssueChains = new Map<string, Promise<void>>();

export async function authorizeMcpSend(dir: string, roomId: string, text: string): Promise<string> {
  const id = globalThis.crypto.randomUUID();
  const key = path.resolve(dir);
  const previous = approvalIssueChains.get(key) ?? Promise.resolve();
  const run = previous.then(async () => {
    const approved = approvedSend.parse({ roomId, text, expiresAt: Date.now() + MCP_APPROVAL_TTL_MS });
    Object.assign(approved, storedApprovalSend.parse({ id, ...approved }));
    await pruneMcpApprovals(dir, MAX_MCP_APPROVAL_FILES - 1);
    await writeJsonSecure(approvalPath(dir, id), approved);
  });
  const tail = run.catch(() => {});
  approvalIssueChains.set(key, tail);
  try {
    await run;
  } finally {
    if (approvalIssueChains.get(key) === tail) approvalIssueChains.delete(key);
  }
  return id;
}

async function consumeApproval(dir: string, id: string, roomId: string, text: string): Promise<boolean> {
  if (!approvalId.safeParse(id).success) return false;
  const file = approvalPath(dir, id);
  const claim = `${file}.consuming`;
  let claimed = false;
  try {
    const info = await lstat(file);
    if (!info.isFile() || (info.mode & 0o077)) return false;
    try {
      await link(file, claim);
    } catch {
      return false;
    }
    claimed = true;
    const contents = await readStateFileNoFollow(claim, "MCP approval", 4096, { requirePrivate: true });
    if (contents === null) return false;
    const record = storedApprovalSend.safeParse(JSON.parse(contents));
    if (!record.success || record.data.id !== id) return false;
    if (!plausibleApprovalExpiry(record.data.expiresAt)) {
      await unlink(file);
      return false;
    }
    if (record.data.roomId !== roomId || record.data.text !== text) return false;
    await unlink(file);
    return true;
  } catch {
    return false;
  } finally {
    if (claimed) await unlink(claim).catch(() => {});
  }
}

type Room = { id: string; name: string; inbox: RoomInbox };
type McpOptions = MemberAccess & {
  stateDir: string;
  room: () => Promise<Room | null>;
  connected: () => boolean;
  send: (roomId: string, text: string) => Promise<void>;
  audit: (reason: string) => void;
  /** 本地状态事件出口；只接收四态枚举与白名单工作流事件，不接收待发正文或审批内容。 */
  onWorkState?: SeatWorkStateEmit;
};

const roomArgs = { roomId: sendArgs.roomId.optional() };
const inboxArgs = {
  ...roomArgs,
  cursor: z.number().int().nonnegative().optional(),
  limit: z.number().int().min(1).max(100).optional(),
  peek: z.boolean().optional(),
  ack: z.boolean().optional(),
  summary: z.boolean().optional(),
};
const inboxAckArgs = { ...roomArgs, cursor: z.number().int().nonnegative() };
const waitArgs = { ...inboxArgs, timeoutMs: z.number().int().min(0).max(30_000).optional() };
const toolCall = z.object({ method: z.literal("tools/call"), params: z.object({ name: z.string(), arguments: z.unknown().optional() }) });
const emptyToolArgs = z.strictObject({}).optional();
const inboxToolArgs = z.strictObject(inboxArgs).optional();
const inboxAckToolArgs = z.strictObject(inboxAckArgs);
const waitToolArgs = z.strictObject(waitArgs).optional();
const toolArgumentSchemas = new Map<string, z.ZodTypeAny>([
  ["parlor_status", emptyToolArgs],
  ["parlor_rooms", emptyToolArgs],
  ["parlor_inbox", inboxToolArgs],
  ["parlor_inbox_ack", inboxAckToolArgs],
  ["parlor_wait", waitToolArgs],
  ["parlor_reply", replyToolArgs],
]);

function result(value: unknown, isError = false) {
  return { isError, content: [{ type: "text" as const, text: JSON.stringify(value) }] };
}

async function parseBody(req: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    const data = Buffer.from(chunk);
    size += data.length;
    if (size > 32_768) throw new Error("request_too_large");
    chunks.push(data);
  }
  if (size === 0) throw new Error("empty_body");
  if (!isUtf8(Buffer.concat(chunks))) throw new Error("invalid_utf8");
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}

const MCP_MAGIC_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function hasMagicKeyDeep(value: unknown, depth = 0): boolean {
  if (depth > 8 || !value || typeof value !== "object") return false;
  if (Array.isArray(value)) return value.some((item) => hasMagicKeyDeep(item, depth + 1));
  for (const key of Object.keys(value)) {
    if (MCP_MAGIC_KEYS.has(key)) return true;
    if (hasMagicKeyDeep(Reflect.get(value, key), depth + 1)) return true;
  }
  return false;
}

function preflightToolCall(message: unknown, canSend: boolean): string | null {
  if (!message || typeof message !== "object" || Array.isArray(message) || Reflect.get(message, "method") !== "tools/call") return null;
  if (hasMagicKeyDeep(message)) return "invalid_tool_arguments";
  const call = toolCall.safeParse(message);
  if (!call.success) return "invalid_tool_arguments";
  const toolName = call.data.params.name;
  if (toolName === "parlor_reply" && !canSend) return "capability_denied:send";
  const schema = toolArgumentSchemas.get(toolName);
  if (!schema) return "unknown_tool";
  return schema.safeParse(call.data.params.arguments).success ? null : "invalid_tool_arguments";
}

function preflightToolCallBatch(body: unknown, canSend: boolean): string | null {
  const messages = Array.isArray(body) ? body : [body];
  if (messages.length > 32) return "invalid_tool_arguments";
  for (const message of messages) {
    const reason = preflightToolCall(message, canSend);
    if (reason) return reason;
  }
  return null;
}

function publicToolError(res: ServerResponse, body: unknown, reason: string): void {
  const id = body && typeof body === "object" && !Array.isArray(body) && "id" in body ? Reflect.get(body, "id") : null;
  const safeId = typeof id === "string" || (typeof id === "number" && Number.isInteger(id)) || id === null ? id : null;
  const code = reason === "unknown_tool" ? -32601 : -32602;
  res.writeHead(200, { "Content-Type": "application/json" }).end(JSON.stringify({
    jsonrpc: "2.0",
    id: safeId,
    error: { code, message: reason },
  }));
}

type PublishedFileIdentity = { dev: number; ino: number };

function samePublishedFile(left: PublishedFileIdentity, right: PublishedFileIdentity): boolean {
  return left.dev === right.dev && left.ino === right.ino;
}

async function publishedFileIdentity(file: string): Promise<PublishedFileIdentity | null> {
  try { const info = await lstat(file); return { dev: info.dev, ino: info.ino }; } catch { return null; }
}

function parseStoredMcpConnection(value: unknown): { url: string; token: string } | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const urlValue = Reflect.get(value, "url"), tokenValue = Reflect.get(value, "token");
  if (typeof urlValue !== "string" || typeof tokenValue !== "string" || !/^[a-f0-9]{64}$/.test(tokenValue)) return null;
  try {
    const url = new URL(urlValue);
    if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" || url.pathname !== "/mcp" ||
        !url.port || url.username || url.password || url.search || url.hash) return null;
    if (Number(url.port) < 1 || Number(url.port) > 65_535) return null;
    return { url: url.href, token: tokenValue };
  } catch { return null; }
}

async function storedConnectionIsLive(connection: { url: string; token: string }): Promise<boolean> {
  const port = Number(new URL(connection.url).port);
  if (!Number.isInteger(port) || port < 1 || port > 65_535) return false;
  return await new Promise<boolean>((resolve) => {
    let settled = false;
    const socket = net.connect({ host: "127.0.0.1", port });
    const finish = (live: boolean) => { if (settled) return; settled = true; clearTimeout(timer); socket.destroy(); resolve(live); };
    const timer = setTimeout(() => finish(false), 250); timer.unref();
    socket.once("connect", () => finish(true)); socket.once("error", () => finish(false));
  });
}

async function removeIfSamePublishedFile(file: string, expected: PublishedFileIdentity): Promise<void> {
  const current = await publishedFileIdentity(file);
  if (current && samePublishedFile(current, expected)) await unlink(file).catch(() => {});
}

async function retireStaleMcpConnection(file: string): Promise<void> {
  const before = await publishedFileIdentity(file);
  if (!before) return;
  const info = await lstat(file).catch(() => null);
  if (!info || (!info.isFile() && !info.isSymbolicLink())) return;
  const text = await readStateFileNoFollow(file, "MCP connection", 4096, { requirePrivate: true }).catch(() => null);
  let stored: unknown = null;
  try {
    stored = text === null ? null : JSON.parse(text);
  } catch {
    stored = null;
  }
  const connection = parseStoredMcpConnection(stored);
  if (connection && await storedConnectionIsLive(connection)) throw new Error("mcp_instance_active");
  await removeIfSamePublishedFile(file, before);
}

export async function startLocalMcp(options: McpOptions) {
  if (!options.caps.has("mcp")) {
    options.audit("capability_denied:mcp");
    throw new Error("capability_denied:mcp");
  }

  const file = path.join(options.stateDir, MCP_CONNECTION_FILE);
  await retireStaleMcpConnection(file);
  const token = randomBytes(32).toString("hex");
  const expected = Buffer.from(`Bearer ${token}`);
  const stopped = new AbortController();
  const makeTools = (signal: AbortSignal) => {
    const mcp = new McpServer({ name: "parlor", version: "0.1.0" });
    const publicFailure = (error: unknown) => {
      const publicReasons = ["invalid_cursor", "peek_cannot_ack", "wait_cancelled",
        "send_rejected", "capability_denied:watch", "approval_required", "room_unavailable"];
      const reason = error instanceof Error && publicReasons.includes(error.message) ?
        error.message : "local_operation_failed";
      options.audit(reason);
      return result({ reason }, true);
    };
    const withRoom = async (roomId: string | undefined, run: (room: Room) => Promise<unknown>) => {
      try {
        const room = await options.room();
        if (signal.aborted || !room || (roomId && room.id !== roomId)) return result({ reason: "room_unavailable" }, true);
        return result(await run(room));
      } catch (error) {
        return publicFailure(error);
      }
    };
    mcp.registerTool("parlor_status", { description: "Read this local Parlor seat status and capabilities" }, async () => {
      try {
        const room = await options.room();
        return result({ connected: options.connected(), caps: [...options.caps],
          roomCount: room ? 1 : 0, mode: options.mode, cursor: room?.inbox.status ?? null });
      } catch (error) {
        return publicFailure(error);
      }
    });
    mcp.registerTool("parlor_rooms", { description: "List encryption groups available to this Parlor seat" }, async () => {
      try {
        const room = await options.room();
        return result(room ? [{ id: room.id, name: room.name, mode: options.mode, ...room.inbox.status }] : []);
      } catch (error) {
        return publicFailure(error);
      }
    });
    mcp.registerTool("parlor_inbox", { description: "Read local trust-framed room messages", inputSchema: inboxArgs },
      (args) => withRoom(args.roomId, async (room) => {
        if (args.summary) {
          if (!options.caps.has("watch")) throw new Error("capability_denied:watch");
          if (args.ack) throw new Error("peek_cannot_ack");
          return { summary: room.inbox.summary() };
        }
        return room.inbox.read(args);
      }));
    mcp.registerTool("parlor_inbox_ack", { description: "Acknowledge a delivered room cursor",
      inputSchema: inboxAckArgs },
    (args) => withRoom(args.roomId, async (room) => ({ acknowledged: await room.inbox.ack(args.cursor) })));
    mcp.registerTool("parlor_wait", { description: "Wait for trust-framed room messages",
      inputSchema: waitArgs },
    (args, extra) => withRoom(args.roomId, async (room) => {
      if (args.summary && !options.caps.has("watch")) throw new Error("capability_denied:watch");
      if (args.summary && args.ack) throw new Error("peek_cannot_ack");
      const waited = await room.inbox.wait(args.summary ? { ...args, peek: true } : args,
        args.timeoutMs ?? 25_000, AbortSignal.any([signal, extra.signal]));
      return args.summary ? { summary: room.inbox.summary() } : waited;
    }));
    if (options.caps.has("send")) {
      mcp.registerTool("parlor_reply", { description: "Send owner-approved text through the local XMTP seat",
        inputSchema: { ...sendArgs, approval: approvalId } },
      (args) => withRoom(args.roomId, async (room) => {
        if (!(await consumeApproval(options.stateDir, args.approval, room.id, args.text))) {
          options.onWorkState?.("blocked", "owner_confirmation_needed");
          throw new Error("approval_required");
        }
        if (signal.aborted) throw new Error("room_unavailable");
        options.onWorkState?.("working", "approval_execution_started");
        try {
          await options.send(room.id, args.text);
        } catch (err) {
          options.onWorkState?.("blocked", "approval_execution_blocked");
          throw err;
        }
        options.onWorkState?.("needs_review", "approval_execution_finished");
        return { sent: true };
      }));
    }
    return mcp;
  };

  let inFlight = 0;
  let activeConnections = 0;
  let host = "";
  const server = createServer({ requestTimeout: 35_000, headersTimeout: 5_000 }, async (req, res) => {
    const auth = Buffer.from(req.headers.authorization ?? "");
    if (req.headers.host !== host || (req.headers.origin && req.headers.origin !== `http://${host}`)) {
      res.writeHead(403).end();
      return;
    }
    if (auth.length !== expected.length || !timingSafeEqual(auth, expected)) {
      res.writeHead(401).end();
      return;
    }
    if (req.url !== "/mcp") {
      res.writeHead(404).end();
      return;
    }
    if (req.method !== "POST") {
      res.writeHead(405, { Allow: "POST" }).end();
      return;
    }
    if (inFlight >= 16 || stopped.signal.aborted) {
      res.writeHead(503).end();
      return;
    }
    inFlight++;
    const disconnected = new AbortController();
    res.once("close", () => disconnected.abort());
    const mcp = makeTools(AbortSignal.any([stopped.signal, disconnected.signal]));
    const transport = new StreamableHTTPServerTransport({ enableJsonResponse: true });
    try {
      const body = await parseBody(req);
      const preflightReason = preflightToolCallBatch(body, options.caps.has("send"));
      if (preflightReason) {
        options.audit(preflightReason);
        publicToolError(res, body, preflightReason);
        return;
      }
      await mcp.connect(transport);
      await transport.handleRequest(req, res, body);
    } catch {
      if (!res.headersSent) res.writeHead(400).end();
      else res.end();
    } finally {
      try {
        await mcp.close();
      } catch {
        options.audit("mcp_close_failed");
      }
      inFlight--;
    }
  });
  server.on("connection", (socket) => {
    if (activeConnections >= 16) {
      socket.destroy();
      return;
    }
    activeConnections++;
    socket.once("close", () => { activeConnections--; });
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.removeListener("error", reject);
      resolve();
    });
  });
  const addr = server.address();
  if (!addr || typeof addr === "string") throw new Error("mcp_bind_failed");
  host = `127.0.0.1:${addr.port}`;
  const connection = { url: `http://${host}/mcp`, token };
  let published: PublishedFileIdentity;
  try {
    await writeTextSecureExclusive(file, `${JSON.stringify(connection, null, 2)}\n`);
    const identity = await publishedFileIdentity(file);
    if (!identity) throw new Error("mcp_write_connection_failed");
    published = identity;
  } catch (error) {
    server.close();
    const code = error && typeof error === "object" && "code" in error ? Reflect.get(error, "code") : undefined;
    throw new Error(code === "EEXIST" ? "mcp_instance_active" : "mcp_write_connection_failed");
  }

  return {
    async stop() {
      if (stopped.signal.aborted) return;
      stopped.abort();
      await new Promise<void>((resolve) => {
        server.close(() => resolve());
        server.closeAllConnections();
      });
      await removeIfSamePublishedFile(file, published);
    },
  };
}
