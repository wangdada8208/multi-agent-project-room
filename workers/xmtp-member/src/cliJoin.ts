import { randomBytes } from "node:crypto";
import path from "node:path";
import { cleanDisplayName } from "./helper/displayName.ts";
import type { CliIO, CliOutputMode, JoinDeps } from "./cli.ts";
import type { Policy } from "./policy.ts";
import { readStateFileNoFollow, writeJsonSecure, writeTextSecure as writeTextSecureBase, prepareUserStateDirectory } from "./secureFile.ts";

type JoinFailureKind = "invite_required" | "invite_invalid" | "network" | "pending" | "denied" | "registration_failed";

const JOIN_FAILURE_COPY: Record<JoinFailureKind, { title: string; next: string }> = {
  invite_required: {
    title: "邀请链接缺失",
    next: "从 Parlor 房间重新复制完整邀请链接，然后运行：mapr join \"粘贴邀请链接\"",
  },
  invite_invalid: {
    title: "链接已过期或失效",
    next: "请房主重新生成邀请链接。拿到新链接后，重新运行同一条 mapr join 命令。",
  },
  network: {
    title: "网络连不上",
    next: "检查电脑是否联网，确认 Parlor 服务器地址正确，然后重新运行同一条命令。",
  },
  pending: {
    title: "等待房主审批",
    next: "房主还没有批准。请房主在 Parlor 里批准；批准后，这个命令会自动继续。",
  },
  denied: {
    title: "房主没有批准这次加入",
    next: "请联系房主确认。若仍要加入，请房主重新生成邀请链接后再试。",
  },
  registration_failed: {
    title: "注册没有完成",
    next: "请复制这条错误，发给 Parlor 房间的主人排查。",
  },
};

function joinFailureText(kind: JoinFailureKind, detail = ""): string {
  const copy = JOIN_FAILURE_COPY[kind];
  const lines = [copy.title, `下一步：${copy.next}`];
  if (detail && kind === "registration_failed") lines.push(`细节：${detail}`);
  return lines.join("\n");
}

function writeJoinFailure(
  io: CliIO,
  mode: CliOutputMode,
  kind: JoinFailureKind,
  payload: Record<string, unknown>,
  detail = ""
): void {
  if (mode === "json") {
    io.stderr(JSON.stringify(payload));
  } else {
    io.stderr(joinFailureText(kind, detail));
  }
}

function classifyJoinHttpStatus(status: number): JoinFailureKind {
  if (status === 0) return "network";
  if (status === 404 || status === 410) return "invite_invalid";
  if (status === 409) return "denied";
  return "registration_failed";
}

function classifyJoinReason(reason: string): JoinFailureKind {
  if (reason === "invite_required") return "invite_required";
  if (reason === "invite_token_not_found" || reason === "invalid_invite_url") return "invite_invalid";
  const nonceFailure = reason.match(/^nonce_failed:(\d+)$/);
  if (nonceFailure) return classifyJoinHttpStatus(Number(nonceFailure[1]));
  return "registration_failed";
}

export { classifyJoinReason, joinFailureText };

// ── mapr join：云端 Agent 持邀请链接自助注册（WP6） ──

const JOIN_ENV_MAX_BYTES = 64 * 1024;

async function readEnvVars(file: string): Promise<Map<string, string>> {
  const vars = new Map<string, string>();
  let text: string | null;
  try {
    text = await readStateFileNoFollow(file, "join env", JOIN_ENV_MAX_BYTES, { requirePrivate: true });
  } catch {
    throw new Error("unsafe_join_env_file");
  }
  if (text === null) return vars;
  for (const line of text.split("\n")) {
    const t = line.trim();
    if (!t || t.startsWith("#")) continue;
    const eq = t.indexOf("=");
    if (eq <= 0) continue;
    vars.set(t.slice(0, eq).trim(), t.slice(eq + 1).trim());
  }
  scrubInvalidEnvKeys(vars);
  return vars;
}

function scrubInvalidEnvKeys(vars: Map<string, string>): void {
  for (const key of vars.keys()) {
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(key) || MAGIC_JOIN_SCOPE_KEYS.has(key)) vars.delete(key);
  }
}

const JOIN_ENV_ORDER = [
  "XMTP_WALLET_KEY",
  "XMTP_DB_ENCRYPTION_KEY",
  "XMTP_ENV",
  "XMTP_GROUP_ID",
  "XMTP_ALLOW_GROUP_MEMBERS",
  "HUB_BASE_URL",
  "HUB_ROOM_ID",
  "HUB_TOKEN",
  "MAPR_HUB_URL",
  "MAPR_SEAT_ID",
  "MAPR_AGENT_TOKEN",
];

function envTextSafe(value: string): boolean {
  return !/[\r\n\0]/.test(value);
}

async function writeTextSecure(file: string, text: string): Promise<void> {
  await writeTextSecureBase(file, text, { tightenDirectory: false });
}

/** .env 原子重写（0600）：含私钥与 agent_token，权限与原子性与 seat.json 同一标准。 */
async function writeEnvVars(file: string, vars: Map<string, string>): Promise<void> {
  const keys = [
    ...JOIN_ENV_ORDER.filter((k) => vars.has(k)),
    ...[...vars.keys()].filter((k) => !JOIN_ENV_ORDER.includes(k)),
  ];
  if (keys.some((key) => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(key) || !envTextSafe(vars.get(key) || ""))) {
    throw new Error("unsafe_env_value");
  }
  const content = keys.map((k) => `${k}=${vars.get(k)}`).join("\n") + "\n";
  await writeTextSecure(file, content);
}

function strictIntegerFlag(raw: string | undefined, fallback: number, min: number, max: number, reason: string): number {
  if (raw === undefined) return fallback;
  if (!/^\d+$/.test(raw)) throw new Error(reason);
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new Error(reason);
  return value;
}

function strictHubOrigin(raw: string): string {
  if (
    raw.length > 2048 ||
    raw !== raw.trim() ||
    /\s/u.test(raw) ||
    /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(raw)
  ) {
    throw new Error("invalid_hub_origin");
  }
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("invalid_hub_origin");
  }
  if (
    (url.protocol !== "https:" && url.protocol !== "http:") ||
    url.username || url.password || url.pathname !== "/" || url.search || url.hash
  ) {
    throw new Error("invalid_hub_origin");
  }
  return url.origin;
}

const JOIN_SEAT_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const JOIN_XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;
const JOIN_REDEMPTION_ID_RE = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;

const MAGIC_JOIN_SCOPE_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const UNICODE_SCOPE_CONTROL_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;

function validJoinRoomId(value: string): boolean {
  if (value === "." || value === ".." || MAGIC_JOIN_SCOPE_KEYS.has(value)) return false;
  if (value.includes("/") || value.includes("\\")) return false;
  return value.length > 0 && value.length <= 128 && !/\s/u.test(value) && !/[\x00-\x1F\x7F\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(value);
}

/**
 * `mapr join <invite-url-or-token> [--hub <url>] [--name <name>] [--state-dir <dir>]
 *              [--wait <seconds>] [--poll <ms>]`
 *
 * 流程：本地 XMTP 钱包（有则复用）→ 服务器 nonce → EIP-191 签名 →
 * POST agent-register；需要主人审批时（pending）用同样的签名 GET 轮询，
 * 直到 consumed 或 --wait 到期。成功后落盘 .env（0600）与 .state/policy.json（0600）。
 * 任何输出/错误都不含私钥、签名、令牌或 Hub 响应正文。
 */
async function joinWithInvite(
  invite: string,
  flags: Record<string, string>,
  io: CliIO,
  deps: JoinDeps = {},
  outputMode: CliOutputMode = "json"
): Promise<number> {
  const fetchImpl = deps.fetchImpl ?? fetch;
  const sleep = deps.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const [
    { generatePrivateKey, privateKeyToAccount },
    { inviteRoomId, joinHubCall, parseInviteInput, signedProof },
    { recordPairingKeys },
    { defaultPolicy, normalizePolicy },
    { isHardForbiddenScope },
    { DEFAULT_HUB_ORIGIN },
  ] = await Promise.all([
    import("viem/accounts"),
    import("./inviteRegistration.ts"),
    import("./pairingCredentials.ts"),
    import("./policy.ts"),
    import("./rulesEngine.ts"),
    import("./helper/up.ts"),
  ]);

  const { token, origin } = parseInviteInput(invite);
  const expectedRoom = origin ? inviteRoomId(invite) : undefined;
  const hubOrigin = strictHubOrigin(
    flags.hub !== undefined ? flags.hub : origin || process.env.MAPR_HUB_URL || process.env.MAPR_HUB_ORIGIN || DEFAULT_HUB_ORIGIN
  );
  const dir = (flags["state-dir"] || ".").trim();
  if (!dir || /[\x00-\x1F\x7F]/.test(dir)) throw new Error("invalid_state_dir");
  const displayName = cleanDisplayName(flags.name) ?? undefined;
  const waitSec = strictIntegerFlag(flags.wait, 600, 0, 86_400, "invalid_join_wait");
  const pollMs = strictIntegerFlag(flags.poll, 5_000, 50, 60_000, "invalid_join_poll");
  await prepareUserStateDirectory(dir);

  // 1. 本机 XMTP 身份：.env 已有 XMTP_WALLET_KEY 就复用，没有就生成；私钥绝不打印。
  const envFile = path.join(dir, ".env");
  const vars = await readEnvVars(envFile);
  const generatedKeys: string[] = [];
  let walletKey = vars.get("XMTP_WALLET_KEY") ?? "";
  if (!/^0x[0-9a-fA-F]{64}$/.test(walletKey)) {
    walletKey = generatePrivateKey();
    vars.set("XMTP_WALLET_KEY", walletKey);
    generatedKeys.push("XMTP_WALLET_KEY");
  }
  if (!/^0x[0-9a-fA-F]{64}$/.test(vars.get("XMTP_DB_ENCRYPTION_KEY") ?? "")) {
    vars.set("XMTP_DB_ENCRYPTION_KEY", "0x" + randomBytes(32).toString("hex"));
    generatedKeys.push("XMTP_DB_ENCRYPTION_KEY");
  }
  if (!vars.get("XMTP_ENV")) vars.set("XMTP_ENV", "dev");
  const account = privateKeyToAccount(walletKey as `0x${string}`);
  const address = account.address.toLowerCase();

  // 2. 服务器一次性 nonce + EIP-191 签名注册；每次轮询都领新 nonce。
  const regPath = `/api/v1/invites/${encodeURIComponent(token)}/agent-register`;
  let res = await (async () => {
    const proof = await signedProof(fetchImpl, hubOrigin, token, account);
    return joinHubCall(fetchImpl, hubOrigin, regPath, {
      method: "POST",
      body: {
        xmtp_address: address,
        nonce: proof.nonce,
        signature: proof.signature,
        ...(displayName ? { display_name: displayName } : {}),
      },
    });
  })();

  // pending = 主人审批中：同样的签名 GET 轮询，直到出结果或 --wait 到期。
  if (outputMode === "human" && res.status === 200 && res.body?.status === "pending") {
    io.stderr(joinFailureText("pending"));
  }
  const monotonicNow = (() => {
    let highWater: number | undefined;
    return () => {
      let raw: number;
      try {
        raw = deps.now ? deps.now() : performance.now();
      } catch {
        raw = performance.now();
      }
      if (!Number.isFinite(raw)) raw = performance.now();
      if (highWater === undefined || raw > highWater) highWater = raw;
      return highWater;
    };
  })();
  const waitStartedAt = monotonicNow();
  const waitMs = waitSec * 1000;
  while (res.status === 200 && res.body?.status === "pending" && monotonicNow() - waitStartedAt < waitMs) {
    await sleep(pollMs);
    const proof = await signedProof(fetchImpl, hubOrigin, token, account);
    res = await joinHubCall(fetchImpl, hubOrigin, regPath, {
      method: "GET",
      headers: {
        "X-MAPR-Address": address,
        "X-MAPR-Nonce": proof.nonce,
        "X-MAPR-Signature": proof.signature,
      },
    });
  }

  if (res.status !== 200) {
    // 失败只回 HTTP 状态码：Hub 422 会照抄请求字段，响应正文不回显。
    writeJoinFailure(
      io,
      outputMode,
      classifyJoinHttpStatus(res.status),
      { ok: false, reason: "register_failed", status: res.status },
      `HTTP ${res.status}`
    );
    return 1;
  }
  const body = res.body ?? {};
  const status = typeof body.status === "string" ? body.status : "";
  if (status === "pending") {
    const id = body.redemption_id;
    const redemptionId = typeof id === "string" && JOIN_REDEMPTION_ID_RE.test(id) ? id : null;
    io.stdout(JSON.stringify({ ok: true, status: "pending", redemption_id: redemptionId, address }));
    return 0;
  }
  if (status !== "consumed" && status !== "approved") {
    writeJoinFailure(
      io,
      outputMode,
      "registration_failed",
      { ok: false, reason: "registration_not_completed", status: "unknown" }
    );
    return 1;
  }
  const agentToken = typeof body.agent_token === "string" ? body.agent_token : "";
  const seatId = typeof body.seat_id === "string" ? body.seat_id : "";
  const roomId = typeof body.room_id === "string" ? body.room_id : "";
  if (expectedRoom !== undefined && roomId !== expectedRoom) {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "invite_room_mismatch" });
    return 1;
  }
  if (body.xmtp_group_id != null && typeof body.xmtp_group_id !== "string") {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "invalid_registration_field" });
    return 1;
  }
  if (!agentToken || !seatId) {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "incomplete_registration" });
    return 1;
  }
  const groupId = typeof body.xmtp_group_id === "string" ? body.xmtp_group_id : "";
  if (![hubOrigin, agentToken, seatId, roomId, groupId].every(envTextSafe)) {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "invalid_registration_field" });
    return 1;
  }
  // 合法字段都是短 ASCII（JWT/uuid/群 hex id）。超界或带空白/控制字符的响应字段
  // 在落盘前拒掉——否则写出的 .env 可能超过 JOIN_ENV_MAX_BYTES，下次读取必然 fail closed。
  const registrationFieldBounded = (value: string): boolean => value.length <= 2048 && !/[^\x21-\x7E]/.test(value);
  if (![agentToken, seatId, roomId, groupId].every(registrationFieldBounded)) {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "invalid_registration_field" });
    return 1;
  }
  if (!JOIN_SEAT_ID_RE.test(seatId) || !validJoinRoomId(roomId) || (groupId !== "" && !JOIN_XMTP_GROUP_ID_RE.test(groupId))) {
    writeJoinFailure(io, outputMode, "registration_failed", { ok: false, reason: "invalid_registration_field" });
    return 1;
  }

  // 3. 落盘 .env（0600）：成员进程要的 XMTP_* + HUB_*，加云端席位自查用的 MAPR_*。
  vars.set("HUB_BASE_URL", hubOrigin);
  vars.set("HUB_ROOM_ID", roomId);
  vars.set("HUB_TOKEN", agentToken);
  vars.set("MAPR_HUB_URL", hubOrigin);
  vars.set("MAPR_SEAT_ID", seatId);
  vars.set("MAPR_AGENT_TOKEN", agentToken);
  if (groupId) {
    vars.set("XMTP_GROUP_ID", groupId);
  } else {
    vars.delete("XMTP_GROUP_ID");
  }
  // 云端席位没有 helper 下发 allowed_senders；群成员名单就是信任边界。
  vars.set("XMTP_ALLOW_GROUP_MEMBERS", "1");
  await writeEnvVars(envFile, vars);
  await recordPairingKeys(path.join(dir, ".state"), seatId, vars, generatedKeys);

  // 4. .state/policy.json（0600）：approved_scopes 滤掉硬禁区后写成本机 actor 建议（一律 ask）。
  const approved = (Array.isArray(body.approved_scopes) ? body.approved_scopes : [])
    .filter((s): s is string => typeof s === "string")
    .filter((s) => s.length > 0 && s.length <= 64 && !/[\x00-\x1F\x7F]/.test(s))
    .filter((s) => !isHardForbiddenScope(s))
    .slice(0, 128);
  const policyFile = path.join(dir, ".state", "policy.json");
  let policy: Policy;
  try {
    const priorPolicy = await readStateFileNoFollow(policyFile, "join policy", JOIN_ENV_MAX_BYTES, { requirePrivate: true });
    policy = normalizePolicy(JSON.parse(priorPolicy ?? "null"));
  } catch {
    policy = defaultPolicy();
  }
  const rules = policy.rules ?? { house: {}, actors: {} };
  const actorRules = (rules.actors[address] ??= {});
  for (const scope of approved) {
    if (MAGIC_JOIN_SCOPE_KEYS.has(scope) || UNICODE_SCOPE_CONTROL_RE.test(scope)) continue;
    if (!(scope in actorRules)) actorRules[scope] = "ask"; // 建议只填空；本机已有裁决永远优先。
  }
  policy.rules = rules;
  await writeJsonSecure(policyFile, policy);

  io.stdout(JSON.stringify({ ok: true, status: "consumed", seat_id: seatId, room_id: roomId, address }));
  return 0;
}

export async function runJoinCommand(
  invite: string,
  flags: Record<string, string>,
  io: CliIO,
  mode: CliOutputMode,
  deps: JoinDeps = {}
): Promise<number> {
  if (!invite) {
    writeJoinFailure(io, mode, "invite_required", { ok: false, reason: "invite_required" });
    return 1;
  }
  return joinWithInvite(invite, flags, io, deps, mode);
}
