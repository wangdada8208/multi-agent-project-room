import { randomBytes, timingSafeEqual } from "node:crypto";
import { link, lstat, opendir, unlink } from "node:fs/promises";
import { createServer, type IncomingMessage } from "node:http";
import path from "node:path";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z } from "zod";
import type { MemberAccess } from "./capabilities.ts";
import type { RoomInbox } from "./roomInbox.ts";
import { readStateFileNoFollow, writeJsonSecure } from "./secureFile.ts";
import type { SeatWorkStateEmit } from "./workState.ts";

export const MCP_CONNECTION_FILE = "mcp.json";
const approvalId = z.uuid();
const MCP_ROOM_ID_MAX_CHARS = 128;
const MCP_APPROVAL_TTL_MS = 5 * 60_000;
const roomIdSchema = z.string().min(1).max(MCP_ROOM_ID_MAX_CHARS).regex(/^[^\x00-\x1F\x7F]+$/);
const sendArgs = { roomId: roomIdSchema, text: z.string().min(1).max(4000) };
const approvedSend = z.object({ ...sendArgs, expiresAt: z.number().int().positive().safe() });

function plausibleApprovalExpiry(expiresAt: number, now = Date.now()): boolean {
  return expiresAt > now && expiresAt <= now + MCP_APPROVAL_TTL_MS + 1_000;
}
const approvalPath = (dir: string, id: string) => path.join(dir, "mcp-approvals", id + ".json");
export const MAX_MCP_APPROVAL_FILES = 64;

async function readApprovalFile(file: string): Promise<{ expiresAt: number } | null> {
  try {
    const text = await readStateFileNoFollow(file, "MCP approval", 4096, { requirePrivate: true });
    if (text === null) return null;
    const parsed = approvedSend.safeParse(JSON.parse(text));
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

async function pruneMcpApprovals(dir: string, maxFiles = MAX_MCP_APPROVAL_FILES): Promise<void> {
  if (!Number.isInteger(maxFiles) || maxFiles <= 0) throw new Error("invalid_mcp_approval_limit");
  const approvalDir = path.join(dir, "mcp-approvals");
  const now = Date.now();
  const retained: { name: string; expiresAt: number }[] = [];
  let listing;
  try {
    listing = await opendir(approvalDir);
  } catch {
    return;
  }
  try {
    for await (const entry of listing) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const file = path.join(approvalDir, entry.name);
      const approval = await readApprovalFile(file);
      if (!approval || !plausibleApprovalExpiry(approval.expiresAt, now)) {
        await unlink(file).catch(() => {});
        continue;
      }
      retained.push({ name: entry.name, expiresAt: approval.expiresAt });
      retained.sort((a, b) => a.expiresAt - b.expiresAt || a.name.localeCompare(b.name));
      if (retained.length > maxFiles) retained.shift();
    }
  } finally {
    await listing.close().catch(() => {});
  }
  if (retained.length < maxFiles) return;
  const cutoff = retained[0];
  const beforeCutoff = (candidate: { name: string; expiresAt: number }) =>
    candidate.expiresAt < cutoff.expiresAt || (candidate.expiresAt === cutoff.expiresAt && candidate.name.localeCompare(cutoff.name) < 0);
  const second = await opendir(approvalDir);
  try {
    for await (const entry of second) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const approval = await readApprovalFile(path.join(approvalDir, entry.name));
      if (approval && beforeCutoff({ name: entry.name, expiresAt: approval.expiresAt })) {
        await unlink(path.join(approvalDir, entry.name)).catch(() => {});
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
    const record = approvedSend.safeParse(JSON.parse(contents));
    if (!record.success) return false;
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

const roomArgs = { roomId: roomIdSchema.optional() };
const inboxArgs = {
  ...roomArgs,
  cursor: z.number().int().nonnegative().optional(),
  limit: z.number().int().min(1).max(100).optional(),
  peek: z.boolean().optional(),
  ack: z.boolean().optional(),
  summary: z.boolean().optional(),
};
const toolCall = z.object({ method: z.literal("tools/call"), params: z.object({ name: z.string() }) });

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
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}

export async function startLocalMcp(options: McpOptions) {
  if (!options.caps.has("mcp")) {
    options.audit("capability_denied:mcp");
    throw new Error("capability_denied:mcp");
  }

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
      inputSchema: { ...roomArgs, cursor: z.number().int().nonnegative() } },
    (args) => withRoom(args.roomId, async (room) => ({ acknowledged: await room.inbox.ack(args.cursor) })));
    mcp.registerTool("parlor_wait", { description: "Wait for trust-framed room messages",
      inputSchema: { ...inboxArgs, timeoutMs: z.number().int().min(0).max(30_000).optional() } },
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
      const call = toolCall.safeParse(body);
      if (call.success && call.data.params.name === "parlor_reply" && !options.caps.has("send")) {
        options.audit("capability_denied:send");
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
  const file = path.join(options.stateDir, MCP_CONNECTION_FILE);
  try {
    await writeJsonSecure(file, connection);
  } catch {
    server.close();
    throw new Error("mcp_write_connection_failed");
  }

  return {
    async stop() {
      if (stopped.signal.aborted) return;
      stopped.abort();
      await new Promise<void>((resolve) => {
        server.close(() => resolve());
        server.closeAllConnections();
      });
      await unlink(file).catch(() => {});
    },
  };
}
