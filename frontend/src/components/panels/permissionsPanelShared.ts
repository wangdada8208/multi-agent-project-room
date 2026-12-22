import {
  isUnsafeObjectKey,
  plainEncryptionLockStatus,
  plainHouseRuleDecision,
  plainRevocationPhaseLabel,
  plainRoleLabel,
  plainRoleReversibility,
  summarizeHouseRulesPlain,
  summarizeInviteUrlPlain,
  type EncryptionLockStatusVm,
  type HouseRulesPlainSummary,
  type RoleReversibilityInfo,
} from "../../domain/shellPanelsAndPermissionsUx";
import { apiFetch } from "../../lib/api";
import type { HouseRuleDecision, HouseRules } from "../../lib/api";
import type { RevocationPhase, RoomRevocationView } from "../../lib/seatGroupSync";
import { isEthAddress } from "../../lib/xmtpGroup";
import type { RoomPermissionMember as RoomMember } from "../../hooks/room/useRoomData";

export const ROLE_LABELS: Record<string, string> = {
  owner: plainRoleLabel("owner"),
  member: plainRoleLabel("member"),
  viewer: plainRoleLabel("viewer"),
};

export {
  plainEncryptionLockStatus,
  plainRevocationPhaseLabel,
  plainRoleLabel,
  plainRoleReversibility,
  summarizeHouseRulesPlain,
  type EncryptionLockStatusVm,
  type HouseRulesPlainSummary,
  type RoleReversibilityInfo,
};

/** 已知的授权范围建议（worker 规则引擎注册的 scope；只是建议元数据，不授予任何实际权限）。 */
export const KNOWN_SCOPE_OPTIONS = ["gmail.send", "calendar.free_busy", "email.receipt", "task.run"];

export const HOUSE_RULE_DECISION_LABEL: Record<HouseRuleDecision, string> = {
  ask: plainHouseRuleDecision("ask").label,
  cannot: plainHouseRuleDecision("cannot").label,
};

/** 成员的加密地址移除计划（纯函数，可测）。
 *
 * Wave 56A 起 Hub 授权先终止并持久化 revoking 意图；已登记地址不再要求
 * 浏览器先完成群移出。只有地址缺失、无法自动核实时才需要二次确认。
 */
export function planMemberRemoval(
  member: Pick<RoomMember, "xmtp_address">,
  isEncrypted: boolean,
): "direct" | "needs-confirm" {
  if (!isEncrypted) return "direct";
  if (member.xmtp_address && isEthAddress(member.xmtp_address)) return "direct";
  return "needs-confirm";
}

export const REVOCATION_PHASE_LABEL: Record<RevocationPhase, string> = {
  sync: "正在同步加密群成员",
  remove: "正在移出加密群",
  verify: "正在重新核对群成员",
  confirm: "正在记录撤权确认",
  notify: "正在通知其他成员刷新",
};

export type RevocationUiState = {
  state: "working" | "retry" | "done" | "blocked";
  message: string;
  phase?: RevocationPhase | "hub";
};

export function revocationTargetLabel(revocation: RoomRevocationView, members: RoomMember[]): string {
  const member = members.find((item) => item.user_id === revocation.target_user_id);
  if (member) return member.display_name || member.username || member.user_id;
  const address = revocation.target_xmtp_address;
  if (address) return `${address.slice(0, 8)}…${address.slice(-4)}`;
  return revocation.target_type === "seat" ? "一个助手席位" : "一位未登记地址的成员";
}

export type MemberRemovalWiring = {
  roomId: string;
  isEncrypted: boolean;
  confirmRemoveId: string | null;
  setConfirmRemoveId: (value: string | null) => void;
  setRemovingId: (value: string | null) => void;
  setRemoveError: (value: string) => void;
  setMessage: (value: string) => void;
  writeRevocationUi: (key: string, value: RevocationUiState) => void;
  fetchPermissions: () => Promise<void>;
  onPermissionsChanged?: () => void;
  refreshRevocations: () => Promise<void>;
  settleRevocations: (rows: RoomRevocationView[]) => Promise<boolean>;
};

export type CreateMemberRemovalHandler = (wiring: MemberRemovalWiring) => (member: RoomMember) => Promise<boolean | undefined>;

export async function apiFetchWithTimeout(input: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await apiFetch(input, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

export interface RuleScopeDraft {
  scope: string;
  decision: HouseRuleDecision;
}

export type GeneratedInviteLink = {
  url: string;
  copyState: "copied" | "manual";
};

export function inviteLinkSummary(url: string): string {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      return summarizeInviteUrlPlain(url).summary;
    }
    const token = parsed.searchParams.get("invite");
    const tail = (token ?? parsed.pathname).slice(-4);
    return tail ? `${parsed.host} · 链接尾号 ${tail}` : parsed.host;
  } catch {
    return "邀请链接已生成";
  }
}

export function houseRulesFromDraft(scopes: RuleScopeDraft[], notes: string): HouseRules {
  const scopeMap: Record<string, HouseRuleDecision> = {};
  for (const row of scopes) {
    const key = row.scope.trim().toLowerCase();
    if (key && !isUnsafeObjectKey(key)) scopeMap[key] = row.decision;
  }
  const noteList = notes
    .split("\n")
    .map((n) => n.trim())
    .filter(Boolean);
  return { scopes: scopeMap, notes: noteList };
}

export function draftFromHouseRules(rules: HouseRules | undefined | null): {
  scopes: RuleScopeDraft[];
  notes: string;
} {
  return {
    scopes: Object.entries(rules?.scopes ?? {})
      .filter(([scope]) => !isUnsafeObjectKey(scope))
      .map(([scope, decision]) => ({
        scope,
        decision: decision === "cannot" ? "cannot" : "ask",
      })),
    notes: (rules?.notes ?? []).join("\n"),
  };
}
