import { AsyncLocalStorage } from "node:async_hooks";
import { createHash, randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { appendFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { Agent } from "@xmtp/agent-sdk";
import { checkpointFromVerification, projectHubCheckpoint, signLedgerCheckpoint } from "./activity.ts";
import { AccountStore, resolveCredentialPath } from "./accounts.ts";
import { loadCalendar } from "./calendar.ts";
import {
  approveConsent,
  denyConsent,
  expireDue,
  persistCrashRecoveryReceipts,
  resendPendingReceipts,
  resendReceipt,
  type ConsentActionDeps,
} from "./consentActions.ts";
import { ConsentQueue, consentTtl } from "./consentQueue.ts";
import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  encodeEnvelope,
  ENVELOPE_PREFIX,
  isAddress,
  type TaskEnvelope,
} from "./envelope.ts";
import { hashPayload } from "./grant.ts";
import { missingMembers } from "./groupMembers.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "./groupPlan.ts";
import { handleEnvelope, type HandleEnvelopeDeps } from "./handleEnvelope.ts";
import { appendInboxOnce, readInbox } from "./inbox.ts";
import { appendLedger, buildLedgerEntry, readLedger, verifyLedger, type LedgerEntry } from "./ledger.ts";
import {
  createLocalLoop,
  ingest,
  loadLoopState,
  saveLoopState,
  type LocalLoopState,
} from "./localLoop.ts";
import { createReplyEngine, engineConfigFromEnv, engineToComplete } from "./engines/index.ts";
import { onInboundText } from "./onInboundText.ts";
import { decideReply } from "./turnPolicy.ts";
import { buildRequestEnvelope } from "./outgoingRequest.ts";
import { OutgoingRequests } from "./outgoingRequests.ts";
import type { OwnerNote } from "./ownerNote.ts";
import { createOwnerConsoleServer } from "./ownerConsole.ts";
import { ownerNotesBindAddress, readOwnerNotesFile } from "./ownerNotesHttp.ts";
import { loadPolicy, type Policy } from "./policy.ts";
import {
  applyMemberRevoked,
  RevocationDedup,
  RevocationReconciler,
  RevocationRetries,
  RevocationStore,
} from "./revocations.ts";
import { loadHubRoomSettings, mergeHubHouseRules, type HubRoomSettings } from "./rulesEngine.ts";
import { scoreboard } from "./scoreboard.ts";
import { writeJsonSecure } from "./secureFile.ts";
import { GroupMemberCache, parseAllowedSenders } from "./senderPolicy.ts";
import { authorizeInboundSender, ingressSkipLog } from "./roomIngress.ts";
import { BoundedIdentityCache } from "./identityCache.ts";
import { syncRoomHistory, type HistoryConversationLike } from "./roomHistorySync.ts";
import { TaskStore } from "./taskStore.ts";
import { TriggerEngine, TriggerStore } from "./triggers.ts";
import { startCloudSeatPolling, type CloudSeatPoller } from "./helper/cloudSeat.ts";
import { ROOM_SETTINGS_FILENAME } from "./helper/up.ts";
import type { Connector } from "./connectors/types.ts";
import { LocalCalendarConnector } from "./connectors/localCalendar.ts";
import { GoogleCalendarConnector } from "./connectors/googleCalendar.ts";
import { GmailReceiptConnector } from "./connectors/gmailReceipt.ts";
import { GmailSendConnector } from "./connectors/gmailSend.ts";
import { validateActionParams } from "./connectors/actionSchemas.ts";
import { memberAccess } from "./capabilities.ts";
import { startLocalMcp } from "./mcp.ts";
import { RoomInbox, routeLiveMessage, type RoomMessage } from "./roomInbox.ts";
import type { MessageSource } from "./trustFrame.ts";
import { filterOutbound } from "./outboundFilter.ts";
import { clearRevokedPairing } from "./pairingCredentials.ts";
import { completeWithWorkState, emitSeatWorkState, type SeatWorkState, type SeatWorkStateEmit } from "./workState.ts";

export interface MemberConfig {
  selfName?: string;
  participants?: string[];
  xmtpWalletKey?: string;
  xmtpDbEncryptionKey?: string;
  xmtpEnv?: string;
  xmtpPeerAddresses?: string[];
  xmtpGroupId?: string;
  allowedSenders: string[];
  hubBaseUrl?: string;
  hubToken?: string;
  hubRoomId?: string;
  loopStatePath?: string;
  memberModelApiKey?: string;
  memberModelUrl?: string;
  approvedDays?: string[];
  sensitiveKeywords?: string[];
  ownerNotesPort?: string;
  calendarFile?: string;
  role?: string;
}

function splitList(raw: string | undefined): string[] {
  return (raw || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function loadConfigFromEnv(env: NodeJS.ProcessEnv = process.env): MemberConfig {
  const rawParticipants = (env.XMTP_PARTICIPANTS || "").trim();
  const participants = splitList(rawParticipants);
  const mentionOnly = env.XMTP_MENTION_ONLY === "1" && !rawParticipants;
  const approvedDays = splitList(env.XMTP_APPROVED_DAYS);
  const sensitiveKeywords = splitList(env.XMTP_SENSITIVE_KEYWORDS);

  const defaultStatePath = existsSync("workers/xmtp-member")
    ? path.resolve("workers/xmtp-member/.state/loop.json")
    : path.resolve(".state/loop.json");

  return {
    selfName: env.XMTP_SELF_NAME || "Codex",
    participants: participants.length > 0 ? participants : mentionOnly ? [] : ["Codex", "Claude"],
    xmtpWalletKey: env.XMTP_WALLET_KEY,
    xmtpDbEncryptionKey: env.XMTP_DB_ENCRYPTION_KEY,
    xmtpEnv: env.XMTP_ENV || "dev",
    xmtpPeerAddresses: splitList(env.XMTP_PEER_ADDRESSES).map((s) => s.toLowerCase()),
    xmtpGroupId: env.XMTP_GROUP_ID || undefined,
    allowedSenders: parseAllowedSenders(env.XMTP_ALLOWED_SENDERS),
    hubBaseUrl: env.HUB_BASE_URL || env.MAPR_HUB_URL || undefined,
    hubToken: env.HUB_TOKEN || env.MAPR_AGENT_TOKEN || undefined,
    hubRoomId: env.HUB_ROOM_ID,
    loopStatePath: env.XMTP_LOOP_STATE_PATH || defaultStatePath,
    memberModelApiKey: env.MEMBER_MODEL_API_KEY,
    memberModelUrl: env.MEMBER_MODEL_URL,
    approvedDays: approvedDays.length > 0 ? approvedDays : undefined,
    sensitiveKeywords: sensitiveKeywords.length > 0 ? sensitiveKeywords : undefined,
    ownerNotesPort: env.OWNER_NOTES_PORT,
    calendarFile: env.MAPR_CALENDAR_FILE || undefined,
    role: env.XMTP_ROLE || "member",
  };
}

export async function appendOwnerNote(
  filePath: string,
  note: OwnerNote
): Promise<void> {
  await mkdir(path.dirname(filePath), { recursive: true });
  await appendFile(filePath, JSON.stringify(note) + "\n", "utf8");
}

export async function bindGroupToHub(
  hubBaseUrl: string,
  hubRoomId: string,
  hubToken: string,
  groupId: string
): Promise<void> {
  const url = `${hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${hubRoomId}/xmtp-binding`;

  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${hubToken}`,
    },
    body: JSON.stringify({ xmtp_group_id: groupId }),
  });

  if (!resp.ok) {
    throw new Error(`Failed to bind group to hub: HTTP status ${resp.status}`);
  }
}

export async function startMember(): Promise<void> {
  const config = loadConfigFromEnv();
  const access = memberAccess(process.env.MAPR_CAPS, process.env.MAPR_RESPONSE_MODE);
  const captureRoom = access.caps.has("mcp") || access.mode === "watch";
  const ownerAddress = process.env.MAPR_OWNER_XMTP_ADDRESS?.toLowerCase();
  // 白名单为空时，只有 XMTP_ALLOW_GROUP_MEMBERS=1 才能启动：席位走 via=local 建座时
  // Hub 返回空 allowed_senders，群成员放行本来就交给群成员缓存（决定 D3）。
  if (config.allowedSenders.length === 0 && process.env.XMTP_ALLOW_GROUP_MEMBERS !== "1") {
    throw new Error("XMTP_ALLOWED_SENDERS is empty; refusing to start");
  }
  if (!config.xmtpWalletKey) {
    throw new Error("XMTP_WALLET_KEY is required");
  }
  const walletKey = config.xmtpWalletKey; // 收窄成 string，闭包内可用
  const agent = await Agent.createFromEnv();
  const selfAddress = (agent.address || "").toLowerCase();

  const statePath =
    config.loopStatePath ||
    (existsSync("workers/xmtp-member")
      ? path.resolve("workers/xmtp-member/.state/loop.json")
      : path.resolve(".state/loop.json"));
  const stateDir = path.dirname(statePath);
  if (!(process.env.MAPR_DIAGNOSTIC_LOG || "").trim()) {
    process.env.MAPR_DIAGNOSTIC_LOG = path.join(stateDir, "diagnostics.jsonl");
  }
  const ownerNotesPath = path.join(stateDir, "owner-notes.jsonl");
  const ledgerPath = path.join(stateDir, "ledger.jsonl");
  const policyPath = path.join(stateDir, "policy.json");
  const consentsPath = path.join(stateDir, "consents.json");
  const inboxPath = path.join(stateDir, "inbox.json");
  const tasksPath = path.join(stateDir, "tasks.json");
  const outgoingPath = path.join(stateDir, "outgoing-requests.json");
  const revokedPath = path.join(stateDir, "revoked.json");
  const revocationRetriesPath = path.join(stateDir, "revocation-retries.json");
  const calendarPath = config.calendarFile || path.join(stateDir, "calendar.json");
  const accountsPath = path.join(stateDir, "accounts.json");
  const triggersPath = path.join(stateDir, "triggers.json");
  const checkpointPath = path.join(stateDir, "ledger-checkpoint.json");
  const hubRoomSettingsPath = path.join(stateDir, ROOM_SETTINGS_FILENAME);

  const policy = config.role === "observer"
    ? { allow: {}, max_range_days: 0 }
    : await loadPolicy(policyPath);
  let hubRoomSettings: HubRoomSettings | null = await loadHubRoomSettings(hubRoomSettingsPath);
  const runtimePolicy: Policy = {
    allow: policy.allow,
    max_range_days: policy.max_range_days,
    rules: mergeHubHouseRules(policy, hubRoomSettings),
  };
  let currentHubToken = config.hubToken || "";
  const localSeatId = (process.env.MAPR_HELPER_SEAT_ID || "").trim();
  const cloudSeatId = (process.env.MAPR_SEAT_ID || "").trim();
  const managedSeatId = localSeatId || cloudSeatId;
  const lifetime = new AbortController();
  const unverified = AbortSignal.abort(new DOMException("stale_lease", "AbortError"));
  const operation = new AsyncLocalStorage<AbortSignal>();
  const approvals = new Set<Promise<unknown>>();
  let seatPoller: CloudSeatPoller | undefined;
  let stopping = false;
  const seatSignal = () => stopping ? lifetime.signal
    : managedSeatId ? seatPoller?.signal() ?? unverified : lifetime.signal;
  const operationSignal = () => operation.getStore() ?? seatSignal();
  const seatUnavailable = () => seatSignal().aborted;
  const guardedFetch: typeof fetch = (input, init) => {
    const signal = operationSignal();
    signal.throwIfAborted();
    return fetch(input, { ...init, signal: init?.signal ? AbortSignal.any([signal, init.signal]) : signal });
  };
  let lastUploadedCheckpointSeq = -1;
  const queue = new ConsentQueue(consentsPath);
  await queue.load();
  // 崩溃恢复对账：停在 executing 的条目结果不明 ⇒ uncertain，绝不自动重放。
  const recovered = await queue.recoverAfterLoad();
  for (const item of recovered) {
    await appendLedger(
      ledgerPath,
      buildLedgerEntry({
        now: new Date(),
        kind: "recovered_uncertain",
        requestId: item.request_id,
        peer: item.requester,
        scope: item.scope,
        reason: "crash_recovery_uncertain",
      })
    ).catch(() => {});
  }
  const outgoing = new OutgoingRequests(outgoingPath);
  await outgoing.load();
  const revokedStore = new RevocationStore(revokedPath);
  await revokedStore.load();
  const revokedRetries = new RevocationRetries({ file: revocationRetriesPath });
  await revokedRetries.load();
  const taskStore = new TaskStore(tasksPath);
  await taskStore.load();
  const accountStore = new AccountStore(accountsPath);
  await accountStore.load();
  const triggerStore = new TriggerStore(triggersPath);
  await triggerStore.load();

  const credDir = path.join(stateDir, "credentials");
  const googleCred = path.join(credDir, "google.json");
  const gmailCred = path.join(credDir, "gmail.json");

  const connectors: Connector[] = [];
  if (existsSync(googleCred)) {
    connectors.push(new GoogleCalendarConnector({ fetchImpl: guardedFetch, credentialPath: googleCred }));
  } else {
    connectors.push(new LocalCalendarConnector(calendarPath));
  }
  if (existsSync(gmailCred)) {
    connectors.push(new GmailReceiptConnector({ fetchImpl: guardedFetch, credentialPath: gmailCred }));
    connectors.push(new GmailSendConnector({ fetchImpl: guardedFetch, credentialPath: gmailCred }));
  }
  // WP7 多账户：accounts.json 里每个登记账户额外挂一个 accountId 绑定的连接器。
  // cred_path 非法（目录穿越等）时该账户不挂连接器——路由自然落空成 no_connector。
  for (const account of accountStore.list()) {
    let credPath: string;
    try {
      credPath = resolveCredentialPath(credDir, account.cred_path);
    } catch {
      continue;
    }
    if (account.service === "gmail") {
      connectors.push(new GmailReceiptConnector({ fetchImpl: guardedFetch, credentialPath: credPath, accountId: account.id }));
      connectors.push(new GmailSendConnector({ fetchImpl: guardedFetch, credentialPath: credPath, accountId: account.id }));
    } else if (account.service === "google_calendar") {
      connectors.push(new GoogleCalendarConnector({ fetchImpl: guardedFetch, credentialPath: credPath, accountId: account.id }));
    }
  }

  let loopState: LocalLoopState;
  if (existsSync(statePath)) {
    loopState = await loadLoopState(statePath);
    if (process.env.XMTP_MENTION_ONLY === "1" && !(process.env.XMTP_PARTICIPANTS || "").trim()) {
      loopState = { ...loopState, participants: [] };
    }
  } else {
    loopState = createLocalLoop({
      participants: config.participants ?? ["Codex", "Claude"],
      selfName: config.selfName || "Codex",
    });
  }

  let reviewPending = false;
  const emitWorkState: SeatWorkStateEmit = (state, event) => {
    if (state === "needs_review") reviewPending = true;
    if (state === "working" || state === "idle") reviewPending = false;
    emitSeatWorkState(state, undefined, event);
  };

  // watch 也要保留响应引擎：它仍不主动接话，但明确点名时需要给出真实回答，不能用占位回复假报处理。
  const engineConfig = engineConfigFromEnv(process.env);
  const engine = engineConfig ? createReplyEngine(engineConfig) : undefined;
  const complete = engine && engineConfig
    ? completeWithWorkState((prompt) => {
        const signal = operationSignal();
        signal.throwIfAborted();
        return engineToComplete(engine, engineConfig.timeoutMs, signal)(prompt);
      }, emitWorkState)
    : undefined;

  const writeLedger = (entry: LedgerEntry) => appendLedger(ledgerPath, entry);
  const groupMembers = new GroupMemberCache();
  const revokedDedup = new RevocationDedup();
  let activeGroupId: string | null = null;

  async function runRevocationProbe(
    input: { address: string; conversationId: string; sender: string; requestId: string },
    fromRetry = false
  ) {
    const result = await applyMemberRevoked(input, {
      activeGroupId: () => activeGroupId,
      getConversation: async (id) => (await agent.getConversationContext(id)) ?? null,
      syncAll: async () => {
        await agent.client.conversations.syncAll();
      },
      policy,
      allowedSenders: config.allowedSenders,
      revoked: revokedStore,
      dedup: revokedDedup,
      queue,
      fromRetry,
      now: () => new Date(),
    });
    for (const requestId of result.deniedRequestIds) {
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "consent_denied",
          requestId,
          peer: input.address,
          sender: input.sender,
          reason: "member_revoked",
        })
      );
    }
    if (result.deniedRequestIds.length > 0) emitConsentSettledWorkState();
    return result;
  }

  const reportRevocationError = (error: unknown) => {
    console.error("Revocation reconcile error:", error instanceof Error ? error.message : "unknown error");
  };
  const revocationReconciler = new RevocationReconciler({
    retries: revokedRetries,
    probe: (input) => runRevocationProbe(input, true),
    onApplied: async (pending) => {
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "member_revoked_received",
          requestId: pending.requestId,
          peer: pending.address,
          sender: pending.sender,
          reason: "retry_reconcile",
        })
      );
    },
    onStalled: async (pending) => {
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "member_revoked_received",
          requestId: pending.requestId,
          peer: pending.address,
          sender: pending.sender,
          reason: "stalled",
        })
      );
    },
    onError: reportRevocationError,
  });

  async function sendToConversation(conversationId: string, text: string): Promise<void> {
    const signal = operationSignal();
    signal.throwIfAborted();
    let ctx = await agent.getConversationContext(conversationId);
    if (!ctx) {
      await agent.client.conversations.syncAll();
      ctx = await agent.getConversationContext(conversationId);
    }
    signal.throwIfAborted();
    if (!ctx) throw new Error("seat_unavailable");
    await ctx.conversation.sendText(text);
  }

  async function ensurePeersInGroup(groupId: string, peers: string[]): Promise<void> {
    if (peers.length === 0) return;
    await agent.client.conversations.syncAll();
    const ctx = await agent.getConversationContext(groupId);
    if (!ctx || !ctx.isGroup()) {
      console.warn(`[member] group ${groupId} not found locally; is this member in the group?`);
      return;
    }
    const members = await ctx.conversation.members();
    const present = members.flatMap((m) => m.accountIdentifiers.map((i) => i.identifier));
    const missing = missingMembers(present, peers);
    if (missing.length === 0) return;
    await agent.addMembersWithAddresses(ctx.conversation, missing as `0x${string}`[]);
    console.log(`[member] added ${missing.length} peer(s) to group`);
  }

  const envelopeDeps: HandleEnvelopeDeps = {
    selfAddress,
    policy,
    queue,
    taskStore,
    completeModel: complete,
    send: sendToConversation,
    appendLedger: writeLedger,
    storeDisclosure: (disclosure, from) =>
      appendInboxOnce(inboxPath, {
        received_at: new Date().toISOString(),
        from,
        request_id: disclosure.request_id,
        grant_id: disclosure.grant.grant_id,
        payload: disclosure.payload,
      }),
    storeActionResult: (env, from) =>
      appendInboxOnce(inboxPath, {
        received_at: new Date().toISOString(),
        from,
        request_id: env.request_id,
        grant_id: env.grant.grant_id,
        payload: { kind: "action_result", status: env.status, receipt: env.receipt, summary: env.summary },
      }),
    canExecuteAction: (action) =>
      connectors.some((c) => c.scopes.includes(action) && typeof c.execute === "function"),
    autoApprove: (id) => approveWithWorkState(id),
    onMemberRevoked: async (address, conversationId, sender, requestId) => {
      groupMembers.invalidate(conversationId);
      const result = await runRevocationProbe({ address, conversationId, sender, requestId });
      if ((result.outcome === "unconfirmed" && !result.subjectPresent) || result.outcome === "rate_limited") {
        // 核实不通过/被限速 ⇒ 有界重试对账；伪造最坏只多几次 members()，绝不误清授权。
        await revokedRetries.schedule({ address, conversationId, sender, requestId }, Date.now());
      }
      return result.outcome;
    },
    outgoing,
    hubRoomSettings: () => hubRoomSettings,
    now: () => new Date(),
  };

  const actionDeps: ConsentActionDeps = {
    selfAddress,
    privateKey: config.xmtpWalletKey,
    queue,
    connectors,
    loadCalendar: () => loadCalendar(calendarPath),
    send: sendToConversation,
    appendLedger: writeLedger,
    isRequesterRevoked: (requester, conversationId) => revokedStore.has(requester, conversationId),
    now: () => new Date(),
  };

  const consentWorkState = (): SeatWorkState | null => {
    const items = queue.list();
    if (items.some((item) => item.status === "pending" || item.status === "approved")) return "blocked";
    if (items.some((item) => item.status === "executing" || item.status === "awaiting_receipt")) return "working";
    return null;
  };
  const consentSettledWorkState = (): SeatWorkState =>
    consentWorkState() ?? (reviewPending ? "needs_review" : "idle");
  const consentWorkstreamEvent = (state: SeatWorkState) => {
    if (state === "blocked") {
      const items = queue.list();
      return items.some((item) => item.status === "pending" || item.status === "approved")
        ? "owner_confirmation_needed" as const
        : "approval_execution_blocked" as const;
    }
    if (state === "working") return "approval_execution_started" as const;
    if (state === "needs_review") return "assistant_finished" as const;
    return "idle" as const;
  };
  const emitConsentWorkState = (state: SeatWorkState): void => {
    emitWorkState(state, consentWorkstreamEvent(state));
  };
  const emitConsentSettledWorkState = (): void => {
    emitConsentWorkState(consentSettledWorkState());
  };

  emitConsentWorkState(consentWorkState() ?? (recovered.length > 0 ? "blocked" : "idle"));

  const approveWithWorkState = async (id: string) => {
    const signal = operationSignal();
    signal.throwIfAborted();
    const wasPending = queue.get(id)?.status === "pending";
    if (wasPending) emitWorkState("working", "approval_execution_started");
    const executionBlocked = () => {
      const item = queue.get(id);
      return item?.status === "uncertain" || item?.result_status === "failed" || item?.result_summary === "auth_required";
    };
    try {
      const approval = operation.run(signal, () => approveConsent(id, actionDeps));
      approvals.add(approval);
      const result = await approval.finally(() => approvals.delete(approval));
      if (wasPending) {
        if (result.ok && executionBlocked()) {
          emitWorkState("blocked", "approval_execution_blocked");
        } else {
          const settled = consentWorkState();
          if (settled) emitConsentWorkState(settled);
          else emitWorkState(result.ok ? "needs_review" : "blocked", result.ok ? "approval_execution_finished" : "approval_execution_blocked");
        }
      }
      return result;
    } catch (err) {
      if (wasPending) {
        const settled = consentWorkState();
        if (settled) emitConsentWorkState(settled);
        else emitWorkState("blocked", "approval_execution_blocked");
      }
      throw err;
    }
  };

  const denyWithWorkState = async (id: string) => {
    const result = await denyConsent(id, "owner_denied", actionDeps);
    if (result.ok) emitConsentSettledWorkState();
    return result;
  };

  // M1：给崩溃恢复的 uncertain 条目补签真实回执——状态留终态，只补发不重放；
  // 发送交给 resendPendingReceipts（启动后 + 周期对账）。
  await persistCrashRecoveryReceipts(recovered, actionDeps)
    .catch((err) => console.error("Recovery receipt error:", err.message));

  // M5：把已验链头签成锚点落盘，/api/activity 拿它检出相对锚点的截断与改写。
  // 链校验不过或为空时不刷新——宁可留旧锚点让问题暴露，也不用可疑状态盖掉它。
  const writeLedgerCheckpoint = async (): Promise<void> => {
    const result = await verifyLedger(ledgerPath);
    if (!result.ok || !result.head) return;
    const roomId = config.hubRoomId || activeGroupId || "local";
    const checkpoint = await signLedgerCheckpoint(
      checkpointFromVerification(result, {
        room_id: roomId,
        stream_id: selfAddress,
      }),
      walletKey
    );
    await writeJsonSecure(checkpointPath, checkpoint);
    const cloudSeatId = (process.env.MAPR_SEAT_ID || "").trim();
    const hubOrigin = (config.hubBaseUrl || "").trim().replace(/\/+$/, "");
    if (cloudSeatId && hubOrigin && config.hubRoomId && currentHubToken && checkpoint.head_seq > lastUploadedCheckpointSeq) {
      try {
        const res = await fetch(
          `${hubOrigin}/api/v1/rooms/${encodeURIComponent(config.hubRoomId)}/activity/checkpoints`,
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${currentHubToken}`,
            },
            body: JSON.stringify({ checkpoints: [projectHubCheckpoint(checkpoint)] }),
            signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(10_000)]),
          }
        );
        if (res.ok) lastUploadedCheckpointSeq = checkpoint.head_seq;
      } catch {
        // 检查点上传失败不致命，下轮定时刷新会自动重传。
      }
    }
  };
  await writeLedgerCheckpoint().catch((err) => console.error("Checkpoint error:", err.message));

  // WP7：触发器引擎——与 approveConsent 完全同一条批准执行路径；start 是幂等的，
  // 只有存在启用中的触发器才会真正起巡检定时器。
  const triggerEngine = new TriggerEngine({
    store: triggerStore,
    accounts: accountStore,
    credDir,
    selfAddress,
    policy: runtimePolicy,
    queue,
    appendLedger: writeLedger,
    approve: (id) => approveWithWorkState(id),
    appendInbox: (entry) => appendInboxOnce(inboxPath, entry),
  });

  const consoleServer = createOwnerConsoleServer({
    selfAddress,
    privateKey: config.xmtpWalletKey,
    connectors,
    role: config.role,
    queue,
    accounts: accountStore,
    triggers: triggerStore,
    credDir,
    ledgerFile: ledgerPath,
    ledgerCheckpointFile: checkpointPath,
    activitySeatId: process.env.MAPR_HELPER_SEAT_ID,
    policy: runtimePolicy,
    onTriggersChanged: () => { if (access.mode === "active" && !seatUnavailable()) triggerEngine.refresh(); },
    readLedger: () => readLedger(ledgerPath),
    readInbox: () => readInbox(inboxPath),
    readOwnerNotes: () => readOwnerNotesFile(ownerNotesPath),
    readScoreboard: async () => scoreboard(await readLedger(ledgerPath)),
    readTasks: () => taskStore.list(),
    appendLedger: writeLedger,
    approve: (id) => approveWithWorkState(id),
    deny: (id) => denyWithWorkState(id),
    resend: (id) => resendReceipt(id, actionDeps),
    sendRequest: async (body) => {
      if (!activeGroupId) return { ok: false, reason: "no_group" };
      const built = buildRequestEnvelope(body, selfAddress);
      if (!built.ok) return { ok: false, reason: built.reason };
      const sentAt = new Date();
      // 先落盘再发送：快速回执和发送结果不明的崩溃窗口都不能绕过请求绑定。
      const registered = await outgoing.register({
        request_id: built.envelope.request_id,
        to: built.envelope.to,
        kind: "data",
        scope: built.envelope.scope,
        created_at: sentAt.toISOString(),
        expires_at: new Date(sentAt.getTime() + consentTtl("data")).toISOString(),
      });
      if (!registered) return { ok: false, reason: "request_not_registered" };
      await sendToConversation(activeGroupId, encodeEnvelope(built.envelope));
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "request_sent",
          requestId: built.envelope.request_id,
          peer: built.envelope.to,
          scope: built.envelope.scope,
        })
      );
      return { ok: true, request_id: built.envelope.request_id };
    },
    sendActionRequest: async (body) => {
      if (!activeGroupId) return { ok: false, reason: "no_group" };
      const built = buildActionRequestEnvelope(body ?? {}, selfAddress);
      if (!built.ok) return { ok: false, reason: built.reason };
      // 本地先过 schema：对端收到畸形 params 只会拒，不如发出前就 fail fast。
      const paramCheck = validateActionParams(built.envelope.action, built.envelope.params);
      if (!paramCheck.ok) return { ok: false, reason: `invalid_params:${paramCheck.reason}` };
      const sentAt = new Date();
      // R0 不变量：先在出站登记里落盘（含 params_hash），再把请示发出去——
      // 之后的 action_result 才能按「请求-回执绑定」被验签收纳。
      const registered = await outgoing.register({
        request_id: built.envelope.request_id,
        to: built.envelope.to,
        kind: "action",
        scope: built.envelope.action,
        params_hash: hashPayload(built.envelope.params),
        created_at: sentAt.toISOString(),
        expires_at: new Date(sentAt.getTime() + consentTtl("action")).toISOString(),
      });
      if (!registered) return { ok: false, reason: "request_not_registered" };
      await sendToConversation(activeGroupId, encodeEnvelope(built.envelope));
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "request_sent",
          requestId: built.envelope.request_id,
          peer: built.envelope.to,
          scope: built.envelope.action,
        })
      );
      return { ok: true, request_id: built.envelope.request_id };
    },
    sendTask: async (body) => {
      if (!activeGroupId) return { ok: false, reason: "no_group" };
      if (!isAddress(body?.to)) return { ok: false, reason: "invalid_to" };
      if (typeof body?.goal !== "string" || body.goal.trim().length === 0 || body.goal.length > 500) {
        return { ok: false, reason: "invalid_goal" };
      }
      if (!Array.isArray(body?.acceptance) || body.acceptance.length === 0 || body.acceptance.length > 5) {
        return { ok: false, reason: "invalid_acceptance" };
      }
      const taskEnv: TaskEnvelope = {
        kind: "task",
        request_id: randomUUID(),
        to: body.to.toLowerCase(),
        goal: body.goal.trim(),
        acceptance: body.acceptance.map((a: any) => String(a).slice(0, 200)),
        round: 1,
      };
      const sentAt = new Date();
      const registered = await outgoing.register({
        request_id: taskEnv.request_id,
        to: taskEnv.to,
        kind: "task",
        scope: "task.run",
        created_at: sentAt.toISOString(),
        expires_at: new Date(sentAt.getTime() + consentTtl("action")).toISOString(),
      });
      if (!registered) return { ok: false, reason: "request_not_registered" };
      await taskStore.add(taskEnv);
      await sendToConversation(activeGroupId, encodeEnvelope(taskEnv));
      await writeLedger(
        buildLedgerEntry({
          now: new Date(),
          kind: "task_sent",
          requestId: taskEnv.request_id,
          peer: taskEnv.to,
          scope: "task.run",
        })
      );
      return { ok: true, request_id: taskEnv.request_id };
    },
  });
  const consolePort = parseInt(config.ownerNotesPort || "8787", 10);
  consoleServer.listen(consolePort, ownerNotesBindAddress());

  const reconcileConsentLifecycle = async (): Promise<void> => {
    const before = consentWorkState();
    let changed = 0;
    try {
      changed += await expireDue(actionDeps);
    } catch (err) {
      console.error("Expiry error:", err instanceof Error ? err.message : "unknown error");
    }
    try {
      changed += await resendPendingReceipts(actionDeps);
    } catch (err) {
      console.error("Receipt resend error:", err instanceof Error ? err.message : "unknown error");
    }
    if (changed > 0 && before !== consentWorkState()) emitConsentSettledWorkState();
  };

  let revocationReady = false;
  const expiryTimer = setInterval(() => {
    if (access.mode === "active" && !seatUnavailable()) void reconcileConsentLifecycle();
    writeLedgerCheckpoint().catch((err) => console.error("Checkpoint error:", err.message));
    loadHubRoomSettings(hubRoomSettingsPath)
      .then((next) => {
        hubRoomSettings = next;
        runtimePolicy.rules = mergeHubHouseRules(policy, next);
      })
      .catch(() => {});
    if (revocationReady) revocationReconciler.reconcile().catch(reportRevocationError);
  }, 30_000);
  expiryTimer.unref();

  const allowGroupMembers = process.env.XMTP_ALLOW_GROUP_MEMBERS === "1";
  // 房间席位默认没有私聊交接通道。只有显式开关和独立白名单同时存在时才允许 DM。
  const dmHandoffEnabled = process.env.XMTP_DM_HANDOFF === "1";
  const dmHandoffSenders = parseAllowedSenders(process.env.XMTP_DM_HANDOFF_SENDERS);
  const roomSeat = Boolean(config.hubRoomId || config.xmtpGroupId);
  // 本房其他席位的 XMTP 地址（连环护栏区分人/Agent 发言）。Hub 连不上时为空——
  // 全部发送者按人类处理，护栏不起作用，行为与旧版一致。
  const seatPeerAddresses = new Set<string>();
  const seatNamesByAddress = new Map<string, string>();
  let seatPeerNames: string[] = [];
  const loopGuardLimit = (() => {
    const n = Number.parseInt(process.env.XMTP_LOOP_GUARD_LIMIT || "", 10);
    return Number.isFinite(n) ? n : undefined;
  })();

  let roomInbox: RoomInbox;
  const messageSource = (sender: string, roomId: string, sentAt: Date): MessageSource => ({
    sender,
    role: seatPeerAddresses.has(sender) ? "agent" : sender && sender === ownerAddress ? "human" : "unknown",
    seat: seatNamesByAddress.get(sender),
    roomId,
    sentAt: sentAt.toISOString(),
  });
  type TextContext = Parameters<Parameters<typeof agent.on<"text">>[1]>[0];
  const processText = async (ctx: TextContext, markdown: boolean) => {
    const isGroup = ctx.isGroup();
    // SEC-P0-04：房间席位先按物理群绑定裁决入口。这里故意不读取正文；
    // 非绑定会话在进入去重、工具、推理引擎或私聊策略之前就被丢弃。
    const admissionProbe = {
      seatAvailable: !seatUnavailable(),
      roomSeat,
      activeGroupId,
      conversationId: ctx.conversation.id,
      conversationActive: ctx.conversation.isActive,
      isGroup,
      dmHandoffEnabled,
    };
    const sender = ((await ctx.getSenderAddress().catch(() => undefined)) || "").toLowerCase();
    if (sender && sender === selfAddress) return;
    const admission = await authorizeInboundSender(
      { ...admissionProbe, sender, conversationMembers: ctx.conversation.members?.bind(ctx.conversation) },
      {
        allowedSenders: config.allowedSenders,
        dmHandoffSenders,
        allowGroupMembers,
        groupMembers,
        revoked: revokedStore,
      }
    );
    if (admission.kind === "drop") {
      console.info(`[member] ${ingressSkipLog(admission.reason, isGroup)}`);
      if (admission.reason === "sender_not_allowed" && access.mode === "active" && !markdown) {
        await writeLedger(
          buildLedgerEntry({
            now: new Date(),
            kind: "sender_dropped",
            peer: sender || null,
            reason: "sender_not_allowed",
          })
        );
      }
      return;
    }
    const text = ctx.message.content;
    const isRoom = admission.channel === "bound-group";
    const source = messageSource(sender, isRoom ? config.hubRoomId || ctx.conversation.id : ctx.conversation.id,
      ctx.message.sentAt);
    const plain = !text.startsWith(ENVELOPE_PREFIX);
    const message = isRoom && plain && captureRoom
      ? { id: ctx.message.id, text, source, verifiedOwner: ownerAddress } : undefined;
    const mentioned = !markdown && decideReply({
      text,
      selfName: config.selfName || "Codex",
      participants: [],
      peerNames: seatPeerNames,
      turnIndex: 0,
    }).reason === "mentioned";
    // 安静旁听不主动接话；主人或同房成员明确点名时仍给一次回应。
    const active = (access.mode === "active" || (access.mode === "watch" && mentioned)) && !markdown;
    const senderAllowed = active;
    if (seatUnavailable() || (!senderAllowed && !message)) return;
    await routeLiveMessage({
      inbox: roomInbox, id: ctx.message.id, message, mode: senderAllowed ? "active" : "watch",
      observe: isRoom && plain && access.mode === "watch" && !senderAllowed ? async () => {
        // 旁听席位即使不回应，也要继续观察房间节奏。这里在去重成功后运行，
        // 重启回放旧消息不会重复计数；被点名消息走 dispatchText，也不会双重计数。
        loopState = ingest(loopState, text, {
          senderIsAgent: seatPeerAddresses.has(sender),
          guardLimit: loopGuardLimit,
        }).state;
        await saveLoopState(statePath, loopState);
      } : undefined,
      arrived: isRoom && plain && access.caps.has("notify") ?
        () => console.info("[member] new encrypted room message available") : undefined,
      dispatch: async () => {
        const signal = seatSignal();
        if (!signal.aborted && !markdown) await operation.run(signal, () => dispatchText(ctx, text, source));
      },
    });
  };

  const dispatchText = async (ctx: TextContext, text: string, source: MessageSource) => {
    const sender = source.sender;
    const envelope = decodeEnvelope(text);
    if (envelope) {
      try {
        const outcome = await handleEnvelope({
          envelope, sender, conversationId: ctx.conversation.id, source, verifiedOwner: ownerAddress,
        }, envelopeDeps);
        if (outcome === "queued") {
          emitWorkState("blocked", "owner_confirmation_needed");
        } else if (outcome === "auto_failed") {
          emitWorkState("blocked", "approval_execution_blocked");
        } else if (outcome === "auto_approved") {
          emitWorkState("needs_review", "approval_execution_finished");
        } else if (outcome === "task_executed" || outcome === "verdict_processed") {
          emitWorkState("needs_review", "assistant_finished");
        }
      } catch {
        emitWorkState("blocked", "processing_failed");
        console.error("[member] envelope processing failed");
      }
      return;
    }
    if (text.startsWith(ENVELOPE_PREFIX)) return;

    try {
      loopState = await onInboundText({
        state: loopState,
        text,
        source,
        verifiedOwner: ownerAddress,
        senderIsAgent: seatPeerAddresses.has(sender),
        peerNames: seatPeerNames,
        guardLimit: loopGuardLimit,
        complete,
        approvedDays: config.approvedDays,
        sensitiveKeywords: config.sensitiveKeywords,
        teamConfigMarkdown: hubRoomSettings?.teamConfigMarkdown,
        recordOwner: async (note) => {
          await appendOwnerNote(ownerNotesPath, note);
        },
        onWorkState: emitWorkState,
        sendText: async (body: string) => {
          operationSignal().throwIfAborted();
          await ctx.conversation.sendText(body);
        },
        saveState: async (nextState: LocalLoopState) => {
          await saveLoopState(statePath, nextState);
        },
      });
    } catch {
      emitWorkState("blocked", "processing_failed");
      console.error("[member] reply processing failed");
    }
  };
  let inbound = Promise.resolve();
  const enqueue = (ctx: TextContext, markdown = false) => {
    inbound = inbound.then(() => processText(ctx, markdown)).catch(() => {
      console.error("[member] inbound message processing failed");
    });
  };
  agent.on("text", enqueue);
  if (captureRoom) agent.on("markdown", (ctx) => enqueue(ctx, true));

  const hubConfigured = Boolean(config.hubBaseUrl && config.hubRoomId && config.hubToken);
  const hubGroupId = hubConfigured && !config.xmtpGroupId
    ? await fetchHubGroupId({
        hubBaseUrl: config.hubBaseUrl!,
        hubRoomId: config.hubRoomId!,
        hubToken: config.hubToken!,
      })
    : null;

  if (hubConfigured) {
    const refreshSeatPeers = async () => {
      try {
        const peers = await fetchHubSeatPeers({
          hubBaseUrl: config.hubBaseUrl!,
          hubRoomId: config.hubRoomId!,
          hubToken: currentHubToken,
        });
        if (peers === null) return; // 旧版 Hub 没有此接口或暂时失败，保留上一份名单
        seatPeerAddresses.clear();
        seatNamesByAddress.clear();
        for (const p of peers) {
          const addr = p.xmtp_address.toLowerCase();
          if (addr !== selfAddress) seatPeerAddresses.add(addr);
          seatNamesByAddress.set(addr, p.agent_display_name);
        }
        seatPeerNames = peers.map((p) => p.agent_display_name.trim()).filter(Boolean);
      } catch {
        // 网络抖动不致命，下一轮再试。
      }
    };
    await refreshSeatPeers();
    const peerTimer = setInterval(refreshSeatPeers, 60_000);
    peerTimer.unref();
  }

  const peerAddresses = managedSeatId ? [] : config.xmtpPeerAddresses || [];
  const plan = resolveGroupPlan({ envGroupId: config.xmtpGroupId, hubGroupId, peerAddresses });

  if (plan.action === "create") {
    const group = await agent.createGroupWithAddresses(
      peerAddresses as `0x${string}`[]
    );
    activeGroupId = group.id;
    console.log(`[member] created group ${group.id}`);
    if (hubConfigured) {
      await bindGroupToHub(config.hubBaseUrl!, config.hubRoomId!, config.hubToken!, group.id);
    }
  } else if (plan.action === "use") {
    activeGroupId = plan.groupId;
    console.log(`[member] using group ${plan.groupId} from ${plan.source}`);
    await ensurePeersInGroup(plan.groupId, peerAddresses);
  } else {
    console.log("[member] no group configured; listening only");
  }

  const journalId = createHash("sha256")
    .update(JSON.stringify([selfAddress, config.xmtpEnv, activeGroupId])).digest("hex").slice(0, 24);
  roomInbox = await RoomInbox.open(path.join(stateDir, `room-inbox-${journalId}.json`));
  const joinedRoom = async () => {
    if (!activeGroupId || seatUnavailable()) return null;
    const ctx = await agent.getConversationContext(activeGroupId);
    if (!ctx || !ctx.isGroup() || !ctx.conversation.isActive) return null;
    return {
      id: config.hubRoomId || ctx.conversation.id,
      name: process.env.MAPR_ROOM_NAME || ctx.conversation.name || config.hubRoomId || ctx.conversation.id,
      inbox: roomInbox,
      conversation: ctx.conversation,
    };
  };
  let syncing = false;
  const senderIdentities = new BoundedIdentityCache(512);
  const restoreInbox = async () => {
    if (syncing || seatUnavailable()) return;
    syncing = true;
    try {
      await agent.client.conversations.sync();
      const room = await joinedRoom();
      if (!room) return;
      await room.conversation.sync();
      if (!seatUnavailable()) {
        await syncRoomHistory({
          conversation: room.conversation as unknown as HistoryConversationLike,
          selfInboxId: agent.client.inboxId,
          inbox: roomInbox,
          sourceFor: (sender, item) => messageSource(sender, room.id, item.sentAt),
          verifiedOwner: ownerAddress,
          isEnvelope: (text) => text.startsWith(ENVELOPE_PREFIX),
          resolveSender: (inboxId) => senderIdentities.resolve(inboxId, async (id) => {
            const [state] = await agent.client.preferences.getInboxStates([id]).catch(() => []);
            return state?.identifiers[0]?.identifier.toLowerCase() || "";
          }),
        });
      }
    } catch {
      console.error("[member] encrypted room history sync failed; retrying");
    } finally {
      syncing = false;
    }
  };
  let connected = false;
  const mcp = access.caps.has("mcp") ? await startLocalMcp({
    ...access,
    stateDir,
    room: () => connected ? joinedRoom() : Promise.resolve(null),
    connected: () => connected && !seatUnavailable(),
    audit: (reason) => console.warn(`[member] MCP: ${reason}`),
    onWorkState: emitWorkState,
    send: async (id, text) => {
      const signal = seatSignal();
      const room = await joinedRoom();
      signal.throwIfAborted();
      if (!room || room.id !== id) throw new Error("room_unavailable");
      const filtered = filterOutbound({ content: text, approvedDays: config.approvedDays,
        sensitiveKeywords: config.sensitiveKeywords });
      if (filtered.blocked || filtered.text !== text || !text.trim() || text.trimStart().startsWith(ENVELOPE_PREFIX)) {
        throw new Error("send_rejected");
      }
      await room.conversation.sendText(text);
    },
  }) : null;
  agent.on("start", () => { connected = true; });
  agent.on("stop", () => { connected = false; });
  const historyTimer = captureRoom ? setInterval(() => void restoreInbox(), 30_000) : undefined;
  historyTimer?.unref();

  console.log(`[member] address ${selfAddress}`);
  console.log(`[member] owner console http://127.0.0.1:${consolePort}/`);
  const seatHubOrigin = (config.hubBaseUrl || "").trim().replace(/\/+$/, "");
  process.on("SIGINT", stopTimers);
  process.on("SIGTERM", stopTimers);
  if (managedSeatId && seatHubOrigin && currentHubToken) {
    console.info("[member] authorization lease: stale_lease");
    seatPoller = startCloudSeatPolling({
      hubOrigin: seatHubOrigin,
      seatId: managedSeatId,
      agentToken: currentHubToken,
      renewToken: true,
      onToken: (nextToken) => {
        currentHubToken = nextToken;
      },
      onState: (state) => {
        console.info(`[member] authorization lease: ${state}`);
        if (state === "online") {
          if (connected && access.mode === "active") {
            void reconcileConsentLifecycle();
            triggerEngine.refresh();
          }
        } else {
          triggerEngine.stop();
          emitWorkState("idle", "idle");
        }
      },
      onRemoved: async (confirmed) => {
        await stopTimers();
        if (confirmed && cloudSeatId && !localSeatId) {
          await clearRevokedPairing({
            envFile: path.resolve(process.env.MAPR_PAIRING_ENV_FILE || ".env"),
            stateDir,
            seatId: cloudSeatId,
            token: config.hubToken || "",
          }).catch(() => console.error("[member] could not clear revoked credentials from the local pairing file"));
        }
        process.exit(0);
      },
    });
    await seatPoller.checkNow();
  }
  if (stopping) return;
  await agent.start();
  if (captureRoom) void restoreInbox();
  // Reconcile existing receipts and triggers only for active seats.
  if (access.mode === "active" && !seatUnavailable()) {
    void reconcileConsentLifecycle();
    triggerEngine.refresh();
  }
  revocationReady = true;
  if (revokedRetries.size() > 0) revocationReconciler.start();
  async function stopTimers() {
    if (stopping) return;
    stopping = true;
    lifetime.abort();
    emitWorkState("idle", "idle");
    clearInterval(expiryTimer);
    clearInterval(historyTimer);
    triggerEngine.stop();
    seatPoller?.stop();
    consoleServer.close();
    consoleServer.closeAllConnections();
    await Promise.allSettled([agent.stop(), mcp?.stop(), ...approvals, inbound]);
    if (process.connected) process.disconnect?.();
  }
}

if (process.argv[1] && process.argv[1].endsWith("index.ts")) {
  startMember().catch((err) => {
    console.error("Worker process error:", err.message);
    process.exit(1);
  });
}
