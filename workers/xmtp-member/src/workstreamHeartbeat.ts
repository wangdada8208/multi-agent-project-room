export const WORKSTREAM_WORK_STATES = ["working", "blocked", "review", "idle"] as const;
export type WorkstreamWorkState = typeof WORKSTREAM_WORK_STATES[number];

export const WORKSTREAM_PHASE_CODES = [
  "analyzing",
  "editing",
  "testing",
  "awaiting_review",
  "blocked_input",
  "idle",
] as const;
export type WorkstreamPhaseCode = typeof WORKSTREAM_PHASE_CODES[number];

export const WORKSTREAM_ARTIFACT_KINDS = [
  "checklist_item",
  "encrypted_attachment",
  "link_meta",
] as const;
export type WorkstreamArtifactKind = typeof WORKSTREAM_ARTIFACT_KINDS[number];

export const WORKSTREAM_EVENT_KINDS = [
  "instruction_received",
  "assistant_started",
  "assistant_finished",
  "owner_confirmation_needed",
  "approval_execution_started",
  "approval_execution_finished",
  "approval_execution_blocked",
  "reply_blocked",
  "loop_guard_paused",
  "processing_failed",
  "idle",
] as const;
export type WorkstreamEventKind = typeof WORKSTREAM_EVENT_KINDS[number];

export interface WorkstreamEventInput {
  kind: WorkstreamEventKind;
  artifact?: unknown;
}

export interface WorkstreamArtifactRef {
  kind: WorkstreamArtifactKind;
  id: string;
  label: string;
}

export interface WorkstreamHeartbeatPayload {
  seat_id: string;
  work_state: WorkstreamWorkState;
  phase_code: WorkstreamPhaseCode;
  current_action: string;
  next_step: string;
  blocker_hint: string | null;
  artifact_ref: WorkstreamArtifactRef | null;
  epoch: number;
  seq: number;
}

type EventCopy = {
  workState: WorkstreamWorkState;
  phaseCode: WorkstreamPhaseCode;
  currentAction: string;
  nextStep: string;
  blockerHint: string | null;
};

const EVENT_COPY: Record<WorkstreamEventKind, EventCopy> = {
  instruction_received: {
    workState: "working",
    phaseCode: "analyzing",
    currentAction: "正在理解新指令",
    nextStep: "梳理要处理的事项",
    blockerHint: null,
  },
  assistant_started: {
    workState: "working",
    phaseCode: "editing",
    currentAction: "正在编写回复",
    nextStep: "核对后给出结果",
    blockerHint: null,
  },
  assistant_finished: {
    workState: "review",
    phaseCode: "awaiting_review",
    currentAction: "已整理好结果",
    nextStep: "等待主人核对",
    blockerHint: null,
  },
  owner_confirmation_needed: {
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "有一件事等待确认",
    nextStep: "主人确认后继续",
    blockerHint: "等待主人确认",
  },
  approval_execution_started: {
    workState: "working",
    phaseCode: "editing",
    currentAction: "正在处理已确认的事项",
    nextStep: "完成后整理结果",
    blockerHint: null,
  },
  approval_execution_finished: {
    workState: "review",
    phaseCode: "awaiting_review",
    currentAction: "已完成已确认的事项",
    nextStep: "等待主人核对",
    blockerHint: null,
  },
  approval_execution_blocked: {
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "处理已确认事项时卡住",
    nextStep: "等待主人查看",
    blockerHint: "执行没有顺利完成",
  },
  reply_blocked: {
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "回复没有发出去",
    nextStep: "等待主人查看",
    blockerHint: "内容检查没有通过",
  },
  loop_guard_paused: {
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "连续讨论先暂停",
    nextStep: "等待人类发言",
    blockerHint: "需要人类说一句话",
  },
  processing_failed: {
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "处理时遇到卡点",
    nextStep: "等待主人查看或补充",
    blockerHint: "需要主人检查一下",
  },
  idle: {
    workState: "idle",
    phaseCode: "idle",
    currentAction: "现在空闲",
    nextStep: "等待新的指令",
    blockerHint: null,
  },
};

const SAFE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;
const CATEGORY_OTHER_RE = /\p{C}/u;
const WHITESPACE_RE = /\s+/gu;
const MEANINGFUL_JOINERS = new Set(["\u200c", "\u200d"]);

const JWT_RE = /eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/;
const BEARER_RE = /\bbearer\s+[A-Za-z0-9_\-.]{8,}/i;
const API_KEY_RE = /\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{8,}\b/i;
const HELPER_SECRET_RE = /\b(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/i;
const PRIVATE_KEY_RE = /-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----/i;
const CAPABILITY_TOKEN_RE = /[A-Za-z0-9_-]{40,128}/g;
const COMMON_TOKEN_RE = /\b(?:github_pat_[A-Za-z0-9_]{16,}|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{8,}|glpat-[A-Za-z0-9_-]{8,}|npm_[A-Za-z0-9]{20,}|(?:xox[baprs]|xapp)-[A-Za-z0-9-]{8,}|AIza[A-Za-z0-9_-]{8,}|ya29\.[A-Za-z0-9_-]{8,}|(?:AKIA|ASIA)[0-9A-Z]{16})\b/;
const ETH_HEX_RE = /\b0x[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?\b/;
const SECRET_ASSIGNMENT_RE = /["']?(?:x[_-]?api[_-]?key|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|set[_-]?cookie|cookie|proxy[_-]?authorization|authorization|session|token|private[_-]?key)["']?\s*[:=]/i;
const URL_USERINFO_RE = /\b[a-z][a-z0-9+.-]{0,20}:\/\/[^\s/@:]+:[^\s/@]+@/i;

function looksLikeCapabilityToken(candidate: string): boolean {
  if (candidate.length < 40 || candidate.length > 128) return false;
  if (!/^[A-Za-z0-9_-]+$/.test(candidate)) return false;
  const hasUpper = /[A-Z]/.test(candidate);
  const hasLower = /[a-z]/.test(candidate);
  const hasDigit = /[0-9]/.test(candidate);
  if (/^[a-fA-F0-9]{64}$/.test(candidate)) return true;
  return [hasUpper, hasLower, hasDigit].filter(Boolean).length >= 2;
}

export function containsHeartbeatSecretLikeText(value: string): boolean {
  if (typeof value !== "string") return true;
  if (
    JWT_RE.test(value) ||
    BEARER_RE.test(value) ||
    API_KEY_RE.test(value) ||
    HELPER_SECRET_RE.test(value) ||
    PRIVATE_KEY_RE.test(value) ||
    COMMON_TOKEN_RE.test(value) ||
    ETH_HEX_RE.test(value) ||
    SECRET_ASSIGNMENT_RE.test(value) ||
    URL_USERINFO_RE.test(value)
  ) {
    return true;
  }
  if (EXTENDED_URL_USERINFO_RE.test(value)) return true;
  CAPABILITY_TOKEN_RE.lastIndex = 0;
  for (const match of value.matchAll(CAPABILITY_TOKEN_RE)) {
    if (looksLikeCapabilityToken(match[0])) return true;
  }
  return false;
}

function truncateCodePoints(value: string, maxLength: number): string {
  const chars = [...value];
  return chars.length > maxLength ? chars.slice(0, maxLength).join("") : value;
}

export function normalizeHeartbeatText(value: unknown, maxLength = 120): string | null {
  if (typeof value !== "string") return null;
  maxLength = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 120;
  const printable = [...value]
    .map((char) => (MEANINGFUL_JOINERS.has(char) || !CATEGORY_OTHER_RE.test(char) ? char : " "))
    .join("");
  const cleaned = printable.replace(WHITESPACE_RE, " ").trim();
  const visible = [...cleaned].some((char) => !/\s/u.test(char) && (!CATEGORY_OTHER_RE.test(char) || MEANINGFUL_JOINERS.has(char)));
  if (!visible) return null;
  if (containsHeartbeatSecretLikeText(cleaned)) return null;
  const bounded = truncateCodePoints(cleaned, maxLength);
  return containsHeartbeatSecretLikeText(bounded) ? null : bounded;
}

function requiredFixedText(value: string, maxLength = 120): string {
  const cleaned = normalizeHeartbeatText(value, maxLength);
  if (cleaned === null) throw new Error("invalid fixed workstream heartbeat text");
  return cleaned;
}

function isSafeIdentifier(value: unknown): value is string {
  return typeof value === "string" && SAFE_ID_RE.test(value) && !containsHeartbeatSecretLikeText(value);
}

function isPositiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function isWorkstreamArtifactKind(value: unknown): value is WorkstreamArtifactKind {
  return typeof value === "string" && (WORKSTREAM_ARTIFACT_KINDS as readonly string[]).includes(value);
}

function isWorkstreamEventKind(value: unknown): value is WorkstreamEventKind {
  return typeof value === "string" && (WORKSTREAM_EVENT_KINDS as readonly string[]).includes(value);
}

export function parseWorkstreamEvent(value: unknown): WorkstreamEventInput | null {
  if (!value || typeof value !== "object") return null;
  if (!("kind" in value) || !isWorkstreamEventKind(value.kind)) return null;
  if (!("artifact" in value)) return { kind: value.kind };
  const artifact = value.artifact;
  if (artifact && typeof artifact === "object") {
    const metadata: Record<string, unknown> = {};
    if ("kind" in artifact) metadata.kind = artifact.kind;
    if ("id" in artifact) metadata.id = artifact.id;
    return { kind: value.kind, artifact: metadata };
  }
  return { kind: value.kind, artifact };
}

export function parseWorkstreamEventStrict(value: unknown): WorkstreamEventInput | null {
  const projected = projectOwnEventInput(value);
  return projected ? parseWorkstreamEvent(projected) : null;
}

const ARTIFACT_LABELS: Record<WorkstreamArtifactKind, string> = {
  checklist_item: "验收清单条目",
  encrypted_attachment: "加密附件",
  link_meta: "链接信息",
};

function projectOwnArtifactInput(value: unknown): Record<string, unknown> | null {
  if (!isPlainObject(value) || !Object.hasOwn(value, "kind") || !Object.hasOwn(value, "id")) return null;
  return { kind: value.kind, id: value.id };
}

export function sanitizeWorkstreamArtifactRef(value: unknown): WorkstreamArtifactRef | null {
  if (!value || typeof value !== "object") return null;
  if (!("kind" in value) || typeof value.kind !== "string") return null;
  if (!isWorkstreamArtifactKind(value.kind)) return null;
  if (!("id" in value) || !isSafeIdentifier(value.id)) return null;
  const kind = value.kind;
  return {
    kind,
    id: value.id,
    label: requiredFixedText(ARTIFACT_LABELS[kind], 80),
  };
}

export function sanitizeWorkstreamArtifactRefStrict(value: unknown): WorkstreamArtifactRef | null {
  const projected = projectOwnArtifactInput(value);
  return projected ? sanitizeWorkstreamArtifactRef(projected) : null;
}

const EXTENDED_URL_USERINFO_RE = /\b[a-z][a-z0-9+.-]{0,20}:\/\/[^\s/?#]+@/i;

export function buildWorkstreamHeartbeat(input: {
  seatId: unknown;
  event: unknown;
  epoch: unknown;
  seq: unknown;
}): WorkstreamHeartbeatPayload | null {
  if (!isSafeIdentifier(input.seatId)) return null;
  const event = parseWorkstreamEvent(input.event);
  if (!event) return null;
  if (!isPositiveInteger(input.epoch) || !isPositiveInteger(input.seq)) return null;
  const copy = EVENT_COPY[event.kind];
  const blocker = copy.workState === "blocked"
    ? requiredFixedText(copy.blockerHint ?? "需要主人检查一下")
    : null;
  return {
    seat_id: input.seatId,
    work_state: copy.workState,
    phase_code: copy.phaseCode,
    current_action: requiredFixedText(copy.currentAction),
    next_step: requiredFixedText(copy.nextStep),
    blocker_hint: blocker,
    artifact_ref: event.artifact === undefined ? null : sanitizeWorkstreamArtifactRef(event.artifact),
    epoch: input.epoch,
    seq: input.seq,
  };
}

export function buildWorkstreamHeartbeatStrict(input: unknown): WorkstreamHeartbeatPayload | null {
  if (!isPlainObject(input)) return null;
  if (!Object.hasOwn(input, "seatId") || !Object.hasOwn(input, "event") || !Object.hasOwn(input, "epoch") || !Object.hasOwn(input, "seq")) {
    return null;
  }
  const event = parseWorkstreamEventStrict(input.event);
  if (!event) return null;
  return buildWorkstreamHeartbeat({ seatId: input.seatId, event, epoch: input.epoch, seq: input.seq });
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function projectOwnEventInput(value: unknown): Record<string, unknown> | null {
  if (!isPlainObject(value) || !Object.hasOwn(value, "kind")) return null;
  const projected: Record<string, unknown> = { kind: value.kind };
  if (Object.hasOwn(value, "artifact")) {
    const artifact = value.artifact;
    if (isPlainObject(artifact)) {
      const metadata: Record<string, unknown> = {};
      if (Object.hasOwn(artifact, "kind")) metadata.kind = artifact.kind;
      if (Object.hasOwn(artifact, "id")) metadata.id = artifact.id;
      projected.artifact = metadata;
    } else if (artifact !== null && typeof artifact === "object") {
      projected.artifact = undefined;
    } else {
      projected.artifact = artifact;
    }
  }
  return projected;
}

export function workstreamHeartbeatFingerprint(payload: WorkstreamHeartbeatPayload): string {
  const artifact = payload.artifact_ref
    ? [payload.artifact_ref.kind, payload.artifact_ref.id, payload.artifact_ref.label]
    : null;
  return JSON.stringify([
    payload.seat_id,
    payload.work_state,
    payload.phase_code,
    payload.current_action,
    payload.next_step,
    payload.blocker_hint,
    artifact,
  ]);
}
