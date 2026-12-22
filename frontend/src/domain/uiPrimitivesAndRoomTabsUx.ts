/**
 * Pure domain helpers for Wave 214C Direction C UI primitives & room tabs.
 * Zero React/DOM side effects, zero runtime deps, zero engineering jargon.
 */

export type AvatarActorKind = "me" | "human" | "cloud" | "local";
export type AvatarPresenceKind = "online" | "paused" | "pending";
export type AvatarSize = "sm" | "md" | "lg";
export type StatusDotKind = "working" | "attention" | "idle" | "done" | "offline";
export type LogRowKind = "running" | "done" | "failed" | "waiting";
export type DockToneKind = "attention" | "neutral";
export type EmptySceneKind = "room" | "assistants" | "search";
export type RoomTabId = "activity" | "invite" | "members" | "rules";
export type ActivityFilterId = "all" | "approvals" | "dialogue" | "files";
export type SeatWorkStateId = "idle" | "working" | "blocked" | "needs_review";
export type ConfirmActionKind =
  | "remove_member"
  | "revoke_invite"
  | "pause_assistant"
  | "leave_room"
  | "delete_room"
  | "generic";

export const AVATAR_ACTOR_LABELS: Readonly<Record<AvatarActorKind, string>> = Object.freeze({
  me: "我",
  human: "人类",
  cloud: "云端助手",
  local: "电脑端助手",
});

export const AVATAR_PRESENCE_LABELS: Readonly<Record<AvatarPresenceKind, string>> = Object.freeze({
  online: "在线",
  paused: "已暂停",
  pending: "待入群",
});

export const STATUS_DOT_LABELS: Readonly<Record<StatusDotKind, string>> = Object.freeze({
  working: "推进中",
  attention: "等你处理",
  idle: "空闲",
  done: "已完成",
  offline: "离线",
});

export const LOG_ROW_STATE_LABELS: Readonly<Record<LogRowKind, string>> = Object.freeze({
  running: "正在进行",
  done: "已完成",
  failed: "需要重试",
  waiting: "等待开始",
});

export const DOCK_CARD_TONE_LABELS: Readonly<Record<DockToneKind, string>> = Object.freeze({
  attention: "需要你确认",
  neutral: "房间提示",
});

export const CONFIRM_INLINE_DEFAULT_TIMEOUT_MS = 8_000;
export const CONFIRM_INLINE_MIN_TIMEOUT_MS = 1_500;
export const CONFIRM_INLINE_MAX_TIMEOUT_MS = 30_000;

export const ACTIVITY_FILTER_META: readonly {
  readonly id: ActivityFilterId;
  readonly label: string;
  readonly hint: string;
}[] = Object.freeze([
  { id: "all", label: "全部", hint: "查看房间里最近的协作记录" },
  { id: "approvals", label: "审批", hint: "查看等你拍板的请求" },
  { id: "dialogue", label: "助手对话", hint: "查看助手之间的协作进展" },
  { id: "files", label: "文件", hint: "查看房间里的共享附件" },
]);

export const SEAT_WORK_STATE_META: Readonly<Record<
  SeatWorkStateId,
  { readonly label: string; readonly tone: "neutral" | "ok" | "warn"; readonly dotKind: StatusDotKind }
>> = Object.freeze({
  idle: { label: "空闲", tone: "neutral", dotKind: "idle" },
  working: { label: "干活中", tone: "neutral", dotKind: "working" },
  blocked: { label: "等你拍板", tone: "warn", dotKind: "attention" },
  needs_review: { label: "等你验收", tone: "ok", dotKind: "done" },
});

const CONTROL_AND_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/gu;
const JARGON_RE = /\b(?:xmtp|mcp|webhook|hub\s+api|scope|vault)\b|0x[0-9a-f]{4,}/iu;
const APPLE_PLATFORM_RE = /Mac|iPhone|iPad|iPod/u;

const RAW_STATUS_MAP: Readonly<Record<string, StatusDotKind>> = Object.freeze({
  working: "working",
  running: "working",
  active: "working",
  in_progress: "working",
  attention: "attention",
  blocked: "attention",
  pending: "attention",
  needs_decision: "attention",
  waiting: "attention",
  done: "done",
  completed: "done",
  online: "done",
  ready: "done",
  needs_review: "done",
  offline: "offline",
  paused: "offline",
  stopped: "offline",
  removed: "offline",
  idle: "idle",
});

const CONFIRM_COPY_MAP: Readonly<Record<
  ConfirmActionKind,
  { readonly confirmLabel: string; readonly cancelLabel: string; readonly pendingHint: string }
>> = Object.freeze({
  remove_member: { confirmLabel: "移出", cancelLabel: "取消", pendingHint: "再次确认后会移出成员，超时将自动取消。" },
  revoke_invite: { confirmLabel: "撤销邀请", cancelLabel: "取消", pendingHint: "撤销后链接立即失效，超时将自动复位。" },
  pause_assistant: { confirmLabel: "暂停助手", cancelLabel: "取消", pendingHint: "暂停后随时可恢复，超时将自动复位。" },
  leave_room: { confirmLabel: "离开房间", cancelLabel: "取消", pendingHint: "你的成员资格会保留，超时将自动取消。" },
  delete_room: { confirmLabel: "删除房间", cancelLabel: "取消", pendingHint: "此操作无法撤销，超时将自动取消。" },
  generic: { confirmLabel: "确认", cancelLabel: "取消", pendingHint: "请再次确认，超时将自动取消。" },
});

const KEY_SYMBOL_APPLE: Readonly<Record<string, string>> = Object.freeze({
  mod: "⌘",
  meta: "⌘",
  cmd: "⌘",
  command: "⌘",
  ctrl: "⌃",
  control: "⌃",
  alt: "⌥",
  option: "⌥",
  shift: "⇧",
  enter: "↵",
  return: "↵",
  escape: "Esc",
  esc: "Esc",
  backspace: "⌫",
  delete: "⌦",
  tab: "⇥",
  space: "Space",
  arrowup: "↑",
  arrowdown: "↓",
  arrowleft: "←",
  arrowright: "→",
});

const KEY_SYMBOL_OTHER: Readonly<Record<string, string>> = Object.freeze({
  mod: "Ctrl",
  meta: "Ctrl",
  cmd: "Ctrl",
  command: "Ctrl",
  ctrl: "Ctrl",
  control: "Ctrl",
  alt: "Alt",
  option: "Alt",
  shift: "Shift",
  enter: "↵",
  return: "↵",
  escape: "Esc",
  esc: "Esc",
  backspace: "⌫",
  delete: "Del",
  tab: "Tab",
  space: "Space",
  arrowup: "↑",
  arrowdown: "↓",
  arrowleft: "←",
  arrowright: "→",
});

const KEY_ARIA_LABEL: Readonly<Record<string, string>> = Object.freeze({
  "⌘": "Command",
  "⌃": "Control",
  "⌥": "Option",
  "⇧": "Shift",
  "↵": "Enter",
  "⌫": "Backspace",
  "⌦": "Delete",
  "⇥": "Tab",
  "↑": "上方向键",
  "↓": "下方向键",
  "←": "左方向键",
  "→": "右方向键",
  Esc: "Escape",
});

export function stripControlChars(input: string): string {
  return input.replace(CONTROL_AND_BIDI_RE, "");
}

export function extractSafeInitial(name: string): string {
  const cleaned = stripControlChars(String(name ?? "")).trim();
  if (!cleaned) return "?";
  const first = Array.from(cleaned)[0];
  if (!first) return "?";
  return /^[a-z]$/u.test(first) ? first.toUpperCase() : first;
}

export function avatarToneIndex(seed: string, buckets = 6): number {
  const safeBuckets = Number.isFinite(buckets) && buckets >= 1 ? Math.floor(buckets) : 1;
  const cleaned = stripControlChars(String(seed ?? "")).trim();
  let hash = 0x811c9dc5;
  for (const ch of cleaned) {
    hash ^= ch.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash % safeBuckets;
}

export function formatAvatarAriaLabel(input: {
  name: string;
  actor: AvatarActorKind;
  presence?: AvatarPresenceKind;
}): string {
  const cleanedName = stripControlChars(String(input.name ?? "")).trim() || "成员";
  const actorText = AVATAR_ACTOR_LABELS[input.actor];
  const presenceText = input.presence ? AVATAR_PRESENCE_LABELS[input.presence] : "";
  return [cleanedName, actorText, presenceText].filter(Boolean).join(" · ");
}

export function resolveAvatarIconSize(size: AvatarSize): number {
  if (size === "lg") return 23;
  if (size === "sm") return 15;
  return 18;
}

export function resolveAvatarStack<T>(
  items: readonly T[],
  max = 4,
): { visible: T[]; remaining: number; overflowLabel: string | null } {
  const safeMax = Number.isFinite(max) ? Math.max(0, Math.floor(max)) : 4;
  const visible = items.slice(0, safeMax);
  const remaining = Math.max(0, items.length - visible.length);
  return {
    visible,
    remaining,
    overflowLabel: remaining > 0 ? `另有 ${remaining} 人` : null,
  };
}

export function isApplePlatform(platformOrUa?: string): boolean {
  if (typeof platformOrUa === "string") {
    return APPLE_PLATFORM_RE.test(platformOrUa);
  }
  if (typeof navigator === "undefined") return false;
  return APPLE_PLATFORM_RE.test(navigator.platform ?? navigator.userAgent ?? "");
}

export function normalizeKeyLabel(rawKey: string, opts?: { apple?: boolean }): string {
  const cleaned = stripControlChars(String(rawKey ?? "")).trim();
  if (!cleaned) return "";
  const lower = cleaned.toLowerCase();
  const apple = opts?.apple ?? isApplePlatform();
  const table = apple ? KEY_SYMBOL_APPLE : KEY_SYMBOL_OTHER;
  const mapped = Object.prototype.hasOwnProperty.call(table, lower) ? table[lower] : undefined;
  if (mapped) return mapped;
  if (cleaned.length === 1 && /^[a-z]$/u.test(cleaned)) return cleaned.toUpperCase();
  return cleaned;
}

export function normalizeShortcutKeys(keys: readonly string[], opts?: { apple?: boolean }): string[] {
  return keys
    .map((key) => normalizeKeyLabel(key, opts))
    .filter((key) => key.length > 0);
}

export function formatShortcutAriaLabel(keys: readonly string[], opts?: { apple?: boolean }): string {
  const normalized = normalizeShortcutKeys(keys, opts);
  if (normalized.length === 0) return "";
  return normalized
    .map((key) => (Object.prototype.hasOwnProperty.call(KEY_ARIA_LABEL, key) ? KEY_ARIA_LABEL[key] : key))
    .join(" + ");
}

export function isImeOrComposingEvent(event: { isComposing?: boolean; keyCode?: number }): boolean {
  return Boolean(event.isComposing || event.keyCode === 229);
}

export function resolveNextRovingIndex(input: {
  currentIndex: number;
  total: number;
  key: string;
  disabledIndices?: readonly number[];
  orientation?: "horizontal" | "vertical";
  isComposing?: boolean;
  keyCode?: number;
}): number {
  const { total, key, disabledIndices = [], orientation = "horizontal" } = input;
  if (!Number.isFinite(total) || total <= 0) return -1;
  const safeTotal = Math.floor(total);
  const disabled = new Set(
    disabledIndices.filter((idx) => Number.isInteger(idx) && idx >= 0 && idx < safeTotal),
  );
  const enabled: number[] = [];
  for (let i = 0; i < safeTotal; i += 1) {
    if (!disabled.has(i)) enabled.push(i);
  }
  if (enabled.length === 0) return -1;

  const fallback = enabled[0];
  const rawCurrent = Number.isInteger(input.currentIndex) && input.currentIndex >= 0 && input.currentIndex < safeTotal
    ? input.currentIndex
    : fallback;
  const current = disabled.has(rawCurrent) ? fallback : rawCurrent;
  if (isImeOrComposingEvent(input)) return current;

  if (key === "Home") return enabled[0];
  if (key === "End") return enabled[enabled.length - 1];

  const nextKey = orientation === "vertical" ? "ArrowDown" : "ArrowRight";
  const prevKey = orientation === "vertical" ? "ArrowUp" : "ArrowLeft";
  if (key !== nextKey && key !== prevKey) return current;

  const delta = key === nextKey ? 1 : -1;
  const pos = enabled.indexOf(current);
  if (pos === -1) {
    return delta === 1 ? enabled[0] : enabled[enabled.length - 1];
  }
  const nextPos = (pos + delta + enabled.length) % enabled.length;
  return enabled[nextPos];
}

export function resolveRovingTabIndex(index: number, activeIndex: number): 0 | -1 {
  return index === activeIndex ? 0 : -1;
}

export function resolveFocusTrapTarget(input: {
  currentIndex: number;
  total: number;
  shiftKey: boolean;
}): number | null {
  const { currentIndex, total, shiftKey } = input;
  if (!Number.isFinite(total) || total <= 0) return null;
  const safeTotal = Math.floor(total);
  if (currentIndex < 0 || currentIndex >= safeTotal) {
    return shiftKey ? safeTotal - 1 : 0;
  }
  if (shiftKey && currentIndex === 0) return safeTotal - 1;
  if (!shiftKey && currentIndex === safeTotal - 1) return 0;
  return null;
}

export function shouldDismissOnEscape(
  event: { key: string; isComposing?: boolean; keyCode?: number; defaultPrevented?: boolean },
  dismissible = true,
): boolean {
  if (!dismissible || event.defaultPrevented || isImeOrComposingEvent(event)) return false;
  return event.key === "Escape";
}

export function clampConfirmResetTimeoutMs(raw?: number): number {
  if (raw === undefined || !Number.isFinite(raw)) return CONFIRM_INLINE_DEFAULT_TIMEOUT_MS;
  if (raw <= 0) return 0;
  return Math.min(CONFIRM_INLINE_MAX_TIMEOUT_MS, Math.max(CONFIRM_INLINE_MIN_TIMEOUT_MS, Math.round(raw)));
}

export function computeConfirmCountdownSeconds(remainingMs: number): number {
  if (!Number.isFinite(remainingMs) || remainingMs <= 0) return 0;
  return Math.ceil(remainingMs / 1000);
}

export function resolveConfirmInlineCopy(kind: ConfirmActionKind): {
  readonly confirmLabel: string;
  readonly cancelLabel: string;
  readonly pendingHint: string;
} {
  return CONFIRM_COPY_MAP[kind];
}

export function nextConfirmInlineState(
  state: { armed: boolean; loading: boolean },
  action: "arm" | "cancel" | "timeout" | "confirm",
): { armed: boolean; triggerConfirm: boolean } {
  if (state.loading) return { armed: state.armed, triggerConfirm: false };
  if (action === "arm") return { armed: true, triggerConfirm: false };
  if (action === "cancel" || action === "timeout") return { armed: false, triggerConfirm: false };
  if (action === "confirm") {
    return state.armed ? { armed: true, triggerConfirm: true } : { armed: true, triggerConfirm: false };
  }
  return { armed: state.armed, triggerConfirm: false };
}

export function resolveButtonAriaBusy(loading?: boolean): boolean | undefined {
  return loading ? true : undefined;
}

export function resolveIconButtonLabel(label: string): string {
  return stripControlChars(String(label ?? "")).trim();
}

export function resolveStatusDotKindFromRaw(raw: string): StatusDotKind {
  const key = stripControlChars(String(raw ?? "")).trim().toLowerCase();
  return Object.prototype.hasOwnProperty.call(RAW_STATUS_MAP, key) ? RAW_STATUS_MAP[key] : "idle";
}

export function formatStatusDotAriaLabel(kind: StatusDotKind, customLabel?: string): string {
  const cleaned = customLabel ? stripControlChars(customLabel).trim() : "";
  if (cleaned && !hasDisallowedTechnicalJargon(cleaned)) return cleaned;
  return STATUS_DOT_LABELS[kind];
}

export function resolveLogRowAriaLive(state: LogRowKind): "polite" | "assertive" | "off" {
  if (state === "failed") return "assertive";
  if (state === "running" || state === "done") return "polite";
  return "off";
}

export function normalizeBadgeCount(count: number, max = 99): string | null {
  if (!Number.isFinite(count) || count <= 0) return null;
  const safeCount = Math.floor(count);
  const safeMax = Number.isFinite(max) && max >= 1 ? Math.floor(max) : 99;
  if (safeCount <= 0) return null;
  return safeCount > safeMax ? `${safeMax}+` : String(safeCount);
}

export function resolveEmptyStateScene(scene?: string): EmptySceneKind {
  if (scene === "assistants" || scene === "search") return scene;
  return "room";
}

export function resolveEmptyStateRole(scene: EmptySceneKind): "status" | "region" {
  return scene === "search" ? "status" : "region";
}

export function clampNavDrawerWidth(viewportWidthPx: number): number {
  if (!Number.isFinite(viewportWidthPx) || viewportWidthPx <= 0) return 320;
  return Math.max(240, Math.min(320, Math.round(viewportWidthPx * 0.86)));
}

export function resolveActivityFilterSelection(
  selected: ActivityFilterId,
  visibleIds: readonly ActivityFilterId[],
): ActivityFilterId {
  if (visibleIds.includes(selected)) return selected;
  return visibleIds[0] ?? "all";
}

export function resolveSeatWorkStateMeta(workState: SeatWorkStateId): {
  readonly label: string;
  readonly tone: "neutral" | "ok" | "warn";
  readonly dotKind: StatusDotKind;
} {
  return SEAT_WORK_STATE_META[workState];
}

export function resolveSeatStatusMeta(input: {
  paused: boolean;
  pending: boolean;
  responseMode?: "active" | "watch";
}): {
  readonly label: string;
  readonly hint: string;
  readonly dotKind: StatusDotKind;
} {
  if (input.paused) return { label: "已停用", hint: "进程已暂停", dotKind: "offline" };
  if (input.pending) return { label: "待入群", hint: "等待加入加密房间", dotKind: "attention" };
  if (input.responseMode === "watch") {
    return { label: "安静旁听", hint: "只看不主动发言，点名才回应", dotKind: "idle" };
  }
  if (input.responseMode === "active") {
    return { label: "积极发言", hint: "会主动接话", dotKind: "done" };
  }
  return { label: "已入群", hint: "发言状态请在接入这台助手的电脑上查看", dotKind: "done" };
}

export function resolveRoomRuleActionSummary(action: "leave" | "delete"): {
  readonly confirmLabel: string;
  readonly description: string;
  readonly confirmKind: ConfirmActionKind;
} {
  if (action === "delete") {
    return {
      confirmLabel: "删除房间",
      description: "删除后，所有成员将失去房间入口。此操作无法撤销。",
      confirmKind: "delete_room",
    };
  }
  return {
    confirmLabel: "离开房间",
    description: "返回房间并锁定此设备的加密身份。你的成员资格将保留。",
    confirmKind: "leave_room",
  };
}

export function resolveInviteShareExpiryLabel(hours = 72): string {
  const safeHours = Number.isFinite(hours) ? Math.min(720, Math.max(1, Math.round(hours))) : 72;
  return `分享链接 ${safeHours} 小时内有效。`;
}

export function getRoomTabEmptyState(
  tab: RoomTabId,
  context?: { filtered?: boolean; locked?: boolean },
): {
  readonly scene: EmptySceneKind;
  readonly title: string;
  readonly description: string;
  readonly actionLabel: string;
} {
  if (tab === "activity") {
    if (context?.filtered) {
      return {
        scene: "search",
        title: "这一类暂时没有记录",
        description: "切回“全部”查看最近的房间动态与协作进展。",
        actionLabel: "查看全部",
      };
    }
    return {
      scene: "room",
      title: "还没有新的房间动态",
      description: "成员发言、助手进度和拍板记录会汇总在这里。",
      actionLabel: "刷新动态",
    };
  }
  if (tab === "invite") {
    return {
      scene: "assistants",
      title: "随时邀请成员或助手入房",
      description: "生成链接发给信任的人，或一键接入你的常用助手。",
      actionLabel: "接入电脑端助手",
    };
  }
  if (tab === "members") {
    if (context?.locked) {
      return {
        scene: "assistants",
        title: "解锁后查看最近摘要",
        description: "房间内容仅在成员设备上解开，解锁即可看到助手最新进展。",
        actionLabel: "去解锁",
      };
    }
    return {
      scene: "assistants",
      title: "暂无助手",
      description: "先接入一位助手，就能在房间里直接 @ 它帮你分担工作。",
      actionLabel: "邀请成员或接入助手",
    };
  }
  return {
    scene: "room",
    title: "暂未设置额外规则",
    description: "规则仅供协作参考，实际授权由每位主人的本机规则和确认决定。",
    actionLabel: "了解权限",
  };
}

export function hasDisallowedTechnicalJargon(text: string): boolean {
  return JARGON_RE.test(stripControlChars(String(text ?? "")));
}
