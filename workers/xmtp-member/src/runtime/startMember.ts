import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { existsSync } from "node:fs";
import path from "node:path";
import { Agent, AgentStreamingError } from "@xmtp/agent-sdk";
import { AccountStore, resolveCredentialPath } from "../accounts.ts";
import {
  persistCrashRecoveryReceipts,
  resendReceipt,
} from "../consentActions.ts";
import { ConsentQueue, consentTtl } from "../consentQueue.ts";
import {
  buildActionRequestEnvelope,
  encodeEnvelope,
  isAddress,
  type TaskEnvelope,
} from "../envelope.ts";
import { hashPayload } from "../grant.ts";
import { invalidateGroupMembershipCacheUpdate, isSelfRemovalUpdate } from "../groupUpdates.ts";
import { inboundTaskRoundClaimKey, type HandleEnvelopeDeps } from "../handleEnvelope.ts";
import { PointerBeaconReducer } from "../pointerBeacon.ts";
import { appendInboxOnce, readInbox } from "../inbox.ts";
import { appendLedger, buildLedgerEntry, readLedger, type LedgerEntry } from "../ledger.ts";
import {
  createLocalLoop,
  loadLoopState,
  parseLoopGuardLimit,
  type LocalLoopState,
} from "../localLoop.ts";
import { createReplyEngine, engineConfigFromEnv, engineToComplete } from "../engines/index.ts";
import { buildRequestEnvelope } from "../outgoingRequest.ts";
import { OutgoingRequests } from "../outgoingRequests.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { ownerNotesBindAddress, readOwnerNotesFile } from "../ownerNotesHttp.ts";
import { loadPolicy, type Policy } from "../policy.ts";
import {
  applyMemberRevoked,
  RevocationDedup,
  RevocationReconciler,
  RevocationRetries,
  RevocationStore,
} from "../revocations.ts";
import { loadHubRoomSettings, mergeHubHouseRules, type HubRoomSettings } from "../rulesEngine.ts";
import { scoreboard } from "../scoreboard.ts";
import { GroupMemberCache, parseAllowedSenders } from "../senderPolicy.ts";
import { TaskStore } from "../taskStore.ts";
import { TriggerEngine, TriggerStore } from "../triggers.ts";
import { createSeatLease } from "./lease.ts";
import { createMemberShutdown, installParentDisconnectShutdown, startManagedSeatLease } from "./process.ts";
import { createRoomEventRuntime } from "./roomEvents.ts";
import { createConsentLifecycleReconciler, createLedgerCheckpointWriter, createMaintenanceTimer } from "./maintenance.ts";
import { connectRoomRuntime } from "./roomConnection.ts";
import { createStreamRestartSupervisor } from "./streamRestart.ts";
import { createConsentRuntime } from "./consentRuntime.ts";
import { ROOM_SETTINGS_FILENAME } from "../helper/up.ts";
import type { Connector } from "../connectors/types.ts";
import { LocalCalendarConnector } from "../connectors/localCalendar.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { GmailSendConnector } from "../connectors/gmailSend.ts";
import { validateActionParams } from "../connectors/actionSchemas.ts";
import { memberAccess } from "../capabilities.ts";
import type { RoomInbox } from "../roomInbox.ts";
import type { MessageSource } from "../trustFrame.ts";
import { completeWithWorkState } from "../workState.ts";
import { loadConfigFromEnv, normalizeOwnerNotesPort, type MemberConfig } from "./config.ts";

export async function startMember(): Promise<void> {
  let terminalShutdown: (() => Promise<void>) | undefined;
  const beginTerminalShutdown = () => {
    void terminalShutdown?.().catch(() => {}).finally(() => process.exit(0));
  };
  const uninstallParentShutdown = installParentDisconnectShutdown(async () => {
    if (!terminalShutdown) return;
    await terminalShutdown();
  });
  try {
    const config = loadConfigFromEnv();
    await startConfiguredMember(config, (stop) => { terminalShutdown = stop; }, beginTerminalShutdown, uninstallParentShutdown);
  } catch (error) {
    uninstallParentShutdown?.();
    await terminalShutdown?.().catch(() => {});
    throw error;
  }
}

async function startConfiguredMember(
  config: MemberConfig,
  setShutdown: (stop: () => Promise<void>) => void,
  beginTerminalShutdown: () => void,
  uninstallParentShutdown: (() => void) | undefined,
): Promise<void> {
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
  const localSeatId = (process.env.MAPR_HELPER_SEAT_ID || "").trim();
  const cloudSeatId = (process.env.MAPR_SEAT_ID || "").trim();
  const managedSeatId = localSeatId || cloudSeatId;
  const lease = createSeatLease(managedSeatId);
  const { lifetime, operation, seatSignal, operationSignal, seatUnavailable, guardedFetch } = lease;
  const engineConfig = engineConfigFromEnv(process.env);
  const engine = engineConfig ? createReplyEngine(engineConfig) : undefined;
  const complete = engine && engineConfig
    ? completeWithWorkState((prompt) => {
        const signal = operationSignal();
        signal.throwIfAborted();
        return engineToComplete(engine, engineConfig.timeoutMs, signal)(prompt);
      }, (state, event) => emitWorkState(state, event))
    : undefined;
  const agent = await Agent.createFromEnv();
  setShutdown(createMemberShutdown({ lease, agent, inbound: () => undefined }));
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
      }),
      { baseSignerKey: walletKey }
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

  const writeLedger = (entry: LedgerEntry) => appendLedger(ledgerPath, entry, { baseSignerKey: walletKey });
  const consentRuntime = createConsentRuntime({
    selfAddress,
    privateKey: walletKey,
    queue,
    connectors,
    calendarPath,
    send: sendToConversation,
    appendLedger: writeLedger,
    isRequesterRevoked: (requester, conversationId) => revokedStore.has(requester, conversationId),
    lease,
  });
  const {
    actionDeps,
    emitWorkState,
    consentWorkState,
    emitConsentSettledWorkState,
    approveWithWorkState,
    denyWithWorkState,
  } = consentRuntime;

  // watch 也要保留响应引擎：它仍不主动接话，但明确点名时需要给出真实回答，不能用占位回复假报处理。
  const groupMembers = new GroupMemberCache();
  const revokedDedup = new RevocationDedup();
  let activeGroupId: string | null = null;
  let activeGroupTerminal = false;
  const terminateActiveGroup = () => {
    if (activeGroupTerminal) return;
    activeGroupTerminal = true;
    beginTerminalShutdown();
  };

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

  const reportRevocationError = (_error: unknown) => {
    console.error("Revocation reconcile error: reconcile_failed");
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
    await ctx.conversation.sync();
    if (!ctx.conversation.isActive) {
      if (conversationId === activeGroupId) terminateActiveGroup();
      throw new Error("room_unavailable");
    }
    signal.throwIfAborted();
    await ctx.conversation.sendText(text);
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
    // Wave 133D P0-3：指针信标归约。发送者已在 roomEvents 入口按 senderPolicy
    // （allowedSenders + 群成员缓存）裁决放行；归约器再以同步成员集合复核——
    // 集合来源与入口裁决同源（seatPeerAddresses），异房指针在此丢弃。
    onPointerBeacon: (() => {
      const reducer = new PointerBeaconReducer({
        isMember: (sender) => seatPeerAddresses.has(sender) || sender === selfAddress,
      });
      return ({ sender, beacon }) => reducer.apply({ sender, beacon });
    })(),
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
    claimInboundTask: (task) => roomInbox.claim(`inbound-task:${task.request_id}`),
    claimInboundTaskRound: (task) => roomInbox.claim(inboundTaskRoundClaimKey(task)),
    hubRoomSettings: () => hubRoomSettings,
    now: () => new Date(),
  };

  consentRuntime.emitInitialConsentState(recovered.length);

  // M1：给崩溃恢复的 uncertain 条目补签真实回执——状态留终态，只补发不重放；
  // 发送交给 resendPendingReceipts（启动后 + 周期对账）。
  await persistCrashRecoveryReceipts(recovered, actionDeps)
    .catch(() => console.error("Recovery receipt error: recovery_receipt_failed"));

  // M5：把已验链头签成锚点落盘，/api/activity 拿它检出相对锚点的截断与改写。
  // 链校验不过或为空时不刷新——宁可留旧锚点让问题暴露，也不用可疑状态盖掉它。
  const writeLedgerCheckpoint = createLedgerCheckpointWriter({
    ledgerPath,
    checkpointPath,
    walletKey,
    selfAddress,
    hubRoomId: config.hubRoomId,
    activeGroupId: () => activeGroupId,
    hubBaseUrl: config.hubBaseUrl,
    currentHubToken: () => currentHubToken,
    lifetimeSignal: lifetime.signal,
    authorizationSignal: seatSignal,
  });
  await writeLedgerCheckpoint().catch(() => console.error("Checkpoint error: checkpoint_failed"));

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
      const acceptance: string[] = [];
      for (const item of body.acceptance) {
        if (typeof item !== "string") return { ok: false, reason: "invalid_acceptance" };
        const trimmed = item.trim();
        if (!trimmed || trimmed.length > 200) return { ok: false, reason: "invalid_acceptance" };
        acceptance.push(trimmed);
      }
      const taskEnv: TaskEnvelope = {
        kind: "task",
        request_id: randomUUID(),
        to: body.to.toLowerCase(),
        goal: body.goal.trim(),
        acceptance,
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
      if (!await taskStore.add(taskEnv)) return { ok: false, reason: "task_store_full" };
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
  const consolePort = Number(normalizeOwnerNotesPort(config.ownerNotesPort));

  const reconcileConsent = createConsentLifecycleReconciler({
    actionDeps,
    consentWorkState,
    emitConsentSettledWorkState,
    authorizationSignal: operationSignal,
  });
  const reconcileConsentLifecycle = () => operation.run(seatSignal(), reconcileConsent);

  let revocationReady = false;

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
  const loopGuardLimit = parseLoopGuardLimit(process.env.XMTP_LOOP_GUARD_LIMIT);

  let roomInbox: RoomInbox;
  const messageSource = (sender: string, roomId: string, sentAt: Date): MessageSource => ({
    sender,
    role: seatPeerAddresses.has(sender) ? "agent" : sender && sender === ownerAddress ? "human" : "unknown",
    seat: seatNamesByAddress.get(sender),
    roomId,
    sentAt: sentAt.toISOString(),
  });
  type TextContext = Parameters<Parameters<typeof agent.on<"text">>[1]>[0];
  const roomEvents = createRoomEventRuntime<TextContext>({
    selfAddress,
    ownerAddress,
    access,
    captureRoom,
    roomSeat,
    activeGroupId: () => activeGroupId,
    activeGroupTerminal: () => activeGroupTerminal,
    allowedSenders: config.allowedSenders,
    dmHandoffEnabled,
    dmHandoffSenders,
    allowGroupMembers,
    groupMembers,
    revokedStore,
    writeLedger,
    config,
    seatPeerAddresses,
    seatPeerNames: () => seatPeerNames,
    loopGuardLimit,
    roomInbox: () => roomInbox,
    loopState: () => loopState,
    setLoopState: (nextState) => {
      loopState = nextState;
    },
    statePath,
    seatUnavailable,
    seatSignal,
    operation,
    operationSignal,
    messageSource,
    envelopeDeps,
    complete,
    hubRoomSettings: () => hubRoomSettings,
    ownerNotesPath,
    emitWorkState,
  });
  const enqueue = roomEvents.enqueue;
  agent.on("text", enqueue);
  if (captureRoom) agent.on("markdown", (ctx) => enqueue(ctx, true));

  const roomRuntime = await connectRoomRuntime({
    agent,
    config,
    access,
    captureRoom,
    managedSeatId,
    selfAddress,
    ownerAddress,
    stateDir,
    currentHubToken: () => currentHubToken,
    activeGroupId: () => activeGroupId,
    setActiveGroupId: (groupId) => {
      activeGroupId = groupId;
    },
    activeGroupTerminal: () => activeGroupTerminal,
    markActiveGroupTerminal: terminateActiveGroup,
    seatUnavailable,
    seatSignal,
    seatPeerAddresses,
    seatNamesByAddress,
    setSeatPeerNames: (names) => {
      seatPeerNames = names;
    },
    messageSource,
    emitWorkState,
  });
  roomInbox = roomRuntime.roomInbox;
  const { restoreInbox, historyTimer, peerTimer, mcp } = roomRuntime;

  const streamRestarts = createStreamRestartSupervisor({
    start: () => agent.start(),
    stop: () => agent.stop(),
    isStopped: () => lease.stopping(),
    onStopFailure: () => console.error("XMTP stream stop failed; restart deferred"),
    onStarted: () => {
      void restoreInbox();
      if (access.mode === "active" && !seatUnavailable()) {
        void reconcileConsentLifecycle();
        triggerEngine.refresh();
      }
    },
  });
  // 流错误必须由这里接管。若交给 SDK 默认错误处理器，它会在监督器之外自行重试。
  agent.errors.use((error, _ctx, next) => {
    if (error instanceof AgentStreamingError) {
      void streamRestarts.noteStreamError();
      return;
    }
    return next(error);
  });
  agent.on("group-update", (ctx) => {
    invalidateGroupMembershipCacheUpdate(ctx, {
      activeGroupId: () => activeGroupId,
      invalidateGroupMembers: (groupId) => groupMembers.invalidate(groupId),
    });
    if (ctx.conversation.id === activeGroupId && isSelfRemovalUpdate(ctx.message.content, agent.client.inboxId)) {
      terminateActiveGroup();
    }
  });

  const seatHubOrigin = (config.hubBaseUrl || "").trim().replace(/\/+$/, "");
  const expiryTimer = createMaintenanceTimer({
    accessMode: access.mode,
    seatUnavailable,
    reconcileConsentLifecycle,
    writeLedgerCheckpoint,
    hubRoomSettingsPath,
    applyHubRoomSettings: (next) => {
      hubRoomSettings = next;
      runtimePolicy.rules = mergeHubHouseRules(policy, next);
    },
    revocationReady: () => revocationReady,
    revocationReconciler,
    reportRevocationError,
    lifetimeSignal: lifetime.signal,
  });
  const shutdown = createMemberShutdown({
    lease,
    emitWorkState,
    expiryTimer,
    historyTimer,
    peerTimer,
    triggerEngine,
    consoleServer,
    agent,
    mcp,
    inbound: roomEvents.inbound,
    streamRestarts,
    uninstallParentShutdown,
  });
  const stopTimers = async () => {
    try {
      await shutdown();
    } finally {
      process.off("SIGINT", beginTerminalShutdown);
      process.off("SIGTERM", beginTerminalShutdown);
    }
  };
  setShutdown(stopTimers);
  if (activeGroupTerminal) {
    beginTerminalShutdown();
    return;
  }
  process.on("SIGINT", beginTerminalShutdown);
  process.on("SIGTERM", beginTerminalShutdown);
  lease.setPoller(startManagedSeatLease({
    managedSeatId,
    seatHubOrigin,
    currentHubToken,
    cloudSeatId,
    localSeatId,
    stateDir,
    connected: roomRuntime.connected,
    accessMode: access.mode,
    reconcileConsentLifecycle,
    triggerEngine,
    emitWorkState,
    setCurrentHubToken: (nextToken) => {
      currentHubToken = nextToken;
    },
    stop: stopTimers,
  }));
  await lease.poller()?.checkNow();
  if (lease.stopping()) return;
  await agent.start();
  if (lease.stopping()) return;
  await once(consoleServer.listen(consolePort, ownerNotesBindAddress()), "listening", { signal: lifetime.signal });
  if (lease.stopping()) return;
  console.log(`[member] address ${selfAddress}`);
  console.log(`[member] owner console http://127.0.0.1:${consolePort}/`);
  void restoreInbox();
  // Reconcile existing receipts and triggers only for active seats.
  if (access.mode === "active" && !seatUnavailable()) {
    void reconcileConsentLifecycle();
    triggerEngine.refresh();
  }
  revocationReady = true;
  if (revokedRetries.size() > 0) revocationReconciler.start();
}
