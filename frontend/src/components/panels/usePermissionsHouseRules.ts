import {
  plainPermissionErrorMessage,
  summarizeHouseRulesPlain,
} from "../../domain/shellPanelsAndPermissionsUx";
import { useMemo, useState } from "react";
import { updateRoomSettings, type RoomSettings } from "../../lib/api";
import type { Room } from "../../types/chat";
import { draftFromHouseRules, houseRulesFromDraft, type RuleScopeDraft } from "./permissionsPanelShared";

interface PermissionsHouseRulesInput {
  roomId: string;
  room?: Room | null;
}

export function usePermissionsHouseRules({ roomId, room }: PermissionsHouseRulesInput) {
  // 房间规则建议（house_rules 元数据，只是建议；本机规则与主人决定才是权威）
  const [savedSettings, setSavedSettings] = useState<Record<string, unknown> | null>(
    (room?.settings_json as Record<string, unknown> | undefined) ?? null,
  );
  const [settingsVersion, setSettingsVersion] = useState<number | undefined>(room?.settings_version);
  const [hrScopes, setHrScopes] = useState<RuleScopeDraft[]>(
    () => draftFromHouseRules((room?.settings_json as RoomSettings | undefined)?.house_rules).scopes,
  );
  const [hrNotes, setHrNotes] = useState(
    () => draftFromHouseRules((room?.settings_json as RoomSettings | undefined)?.house_rules).notes,
  );
  const [savingRules, setSavingRules] = useState(false);
  const [rulesFeedback, setRulesFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const rulesSummary = useMemo(
    () => summarizeHouseRulesPlain(houseRulesFromDraft(hrScopes, hrNotes)),
    [hrScopes, hrNotes],
  );

  // ── 房间规则建议 ──
  async function handleSaveHouseRules() {
    setSavingRules(true);
    setRulesFeedback(null);
    try {
      const base = savedSettings ?? (room?.settings_json as Record<string, unknown> | undefined) ?? {};
      const next: Record<string, unknown> = {
        ...base,
        house_rules: houseRulesFromDraft(hrScopes, hrNotes),
      };
      const result = await updateRoomSettings(roomId, next);
      setSavedSettings(result.settings_json);
      setSettingsVersion(result.settings_version);
      setRulesFeedback({ kind: "ok", text: "已保存规则建议" });
    } catch (err) {
      setRulesFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : plainPermissionErrorMessage(null, "保存规则建议失败"),
      });
    } finally {
      setSavingRules(false);
    }
  }

  return {
    savedSettings,
    settingsVersion,
    hrScopes,
    setHrScopes,
    hrNotes,
    setHrNotes,
    savingRules,
    rulesFeedback,
    rulesSummary,
    handleSaveHouseRules,
  };
}
