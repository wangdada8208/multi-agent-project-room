import { X } from "lucide-react";
import type { HouseRuleDecision } from "../../lib/api";
import { HOUSE_RULE_DECISION_LABEL } from "./permissionsPanelShared";
import type { PermissionsPanelController } from "./usePermissionsPanelController";

type PermissionsRulesSectionProps = PermissionsPanelController;

export function PermissionsRulesSection({
  savedSettings,
  settingsVersion,
  hrScopes,
  setHrScopes,
  hrNotes,
  setHrNotes,
  savingRules,
  rulesFeedback,
  handleSaveHouseRules,
}: PermissionsRulesSectionProps) {
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 8,
        padding: "12px",
        borderRadius: 12,
        background: "var(--bg-canvas)",
        border: "1px solid var(--border-1)",
      }}
    >
      <strong style={{ fontSize: 13, color: "var(--text-1)" }}>房间规则建议</strong>
      <p style={{ fontSize: 11.5, color: "var(--text-2)", lineHeight: 1.5 }}>
        这里只是发给各个助手的建议；你的本机规则和当场决定才是权威，平台不能放大任何人的权限。 保存会整体覆盖当前建议。
      </p>
      {savedSettings == null && (
        <p style={{ fontSize: 11.5, color: "var(--warn)", lineHeight: 1.5 }}>
          服务器暂不提供现有建议内容的回读，这里无法预填房间已有的模板配置； 保存后现有建议会被你填写的内容整体替换。
        </p>
      )}
      {hrScopes.map((row, idx) => (
        <div key={idx} style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input
            className="input"
            value={row.scope}
            onChange={(e) =>
              setHrScopes((prev) => prev.map((r, i) => (i === idx ? { ...r, scope: e.target.value } : r)))
            }
            placeholder="授权范围，例如 gmail.send"
            style={{ fontSize: 12, fontFamily: "var(--font-mono-compact)", flex: 1 }}
          />
          <select
            className="role-select"
            value={row.decision}
            onChange={(e) =>
              setHrScopes((prev) =>
                prev.map((r, i) => (i === idx ? { ...r, decision: e.target.value as HouseRuleDecision } : r)),
              )
            }
          >
            <option value="ask">{HOUSE_RULE_DECISION_LABEL.ask}</option>
            <option value="cannot">{HOUSE_RULE_DECISION_LABEL.cannot}</option>
          </select>
          <button
            type="button"
            className="icon-btn"
            style={{ width: 24, height: 24 }}
            onClick={() => setHrScopes((prev) => prev.filter((_, i) => i !== idx))}
            title="删除此条建议"
          >
            <X size={12} strokeWidth={1.9} />
          </button>
        </div>
      ))}
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        onClick={() => setHrScopes((prev) => [...prev, { scope: "", decision: "ask" }])}
        style={{ alignSelf: "flex-start", fontSize: 11.5 }}
      >
        + 添加范围建议
      </button>
      <textarea
        className="input"
        value={hrNotes}
        onChange={(e) => setHrNotes(e.target.value)}
        placeholder="备注（每行一条，纯建议文字）"
        rows={2}
        style={{ fontSize: 12 }}
      />
      <button
        type="button"
        className="btn btn-primary btn-sm"
        disabled={savingRules}
        onClick={() => void handleSaveHouseRules()}
        style={{ alignSelf: "flex-start" }}
      >
        {savingRules ? "保存中…" : "保存规则建议"}
      </button>
      {rulesFeedback && (
        <p className={rulesFeedback.kind === "ok" ? "ok-text" : "panel-error"} style={{ fontSize: 12 }}>
          {rulesFeedback.text}
        </p>
      )}
      {settingsVersion != null && (
        <details style={{ fontSize: 11.5, color: "var(--text-2)" }}>
          <summary style={{ cursor: "pointer" }}>技术详情</summary>
          <p style={{ margin: "4px 0 0" }}>规则格式版本 v{settingsVersion}；平台服务不能放大任何人的权限。</p>
        </details>
      )}
    </div>
  );
}
