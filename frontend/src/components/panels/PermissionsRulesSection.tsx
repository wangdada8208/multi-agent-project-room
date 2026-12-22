import { useMemo } from "react";
import { ScrollText, X } from "lucide-react";
import type { HouseRuleDecision } from "../../lib/api";
import { detectHouseRuleConflicts } from "../../lib/domain/commandPaletteAndPermissions";
import {
  plainScopeLabel,
  summarizeHouseRules,
  validateHouseRuleDraft,
} from "../../lib/domain/roomPermissionsMembers";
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
  const validation = useMemo(() => validateHouseRuleDraft(hrScopes, hrNotes), [hrScopes, hrNotes]);
  const summaryPoints = useMemo(() => summarizeHouseRules(hrScopes, hrNotes), [hrScopes, hrNotes]);
  const conflictReport = useMemo(() => detectHouseRuleConflicts(hrScopes), [hrScopes]);

  return (
    <section className="permissions-section-card" aria-labelledby="permissions-rules-heading">
      <div className="permissions-section-card__header">
        <span id="permissions-rules-heading" className="permissions-section-card__heading">
          <ScrollText size={15} strokeWidth={1.9} aria-hidden="true" />
          <span>房间规则建议</span>
        </span>
        <span className="permissions-section-card__meta">
          {summaryPoints.length > 0 ? `${summaryPoints.length} 条要点` : "暂未设置"}
        </span>
      </div>

      <p className="permissions-section-card__hint">
        这里只是发给各个助手的建议；你的本机规则和当场决定才是权威，平台不能放大任何人的权限。保存会整体覆盖当前建议。
      </p>

      {savedSettings == null && (
        <p className="permissions-section-card__warn">
          服务器暂不提供现有建议内容的回读，这里无法预填房间已有的模板配置；保存后现有建议会被你填写的内容整体替换。
        </p>
      )}

      {summaryPoints.length > 0 && (
        <div className="permissions-rules__summary-box" aria-label="当前房规要点">
          <strong className="permissions-rules__summary-title">当前房规要点</strong>
          <ul className="permissions-rules__summary-list">
            {summaryPoints.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {validation.warningText && (
        <p className="permissions-section-card__warn" role="status">
          {validation.warningText}
        </p>
      )}

      {conflictReport.summaryText && (
        <p className="permissions-section-card__warn" role="status" data-rule-conflicts={conflictReport.conflicts.length}>
          {conflictReport.summaryText}
        </p>
      )}

      {hrScopes.length > 0 && (
        <div className="permissions-rules__list">
          {hrScopes.map((row, idx) => {
            const friendly = row.scope.trim() ? plainScopeLabel(row.scope) : "";
            return (
              <div key={idx} className="permissions-rules__row">
                <div className="permissions-rules__input-wrap">
                  <input
                    className="input permissions-rules__scope-input"
                    value={row.scope}
                    onChange={(e) =>
                      setHrScopes((prev) => prev.map((r, i) => (i === idx ? { ...r, scope: e.target.value } : r)))
                    }
                    placeholder="填写需要提醒的操作，如发邮件"
                    aria-label={`第 ${idx + 1} 条规则操作`}
                  />
                  {friendly && friendly !== row.scope.trim().toLowerCase() && (
                    <span className="permissions-rules__scope-hint">对应操作：{friendly}</span>
                  )}
                </div>
                <select
                  className="role-select permissions-rules__select"
                  value={row.decision}
                  onChange={(e) =>
                    setHrScopes((prev) =>
                      prev.map((r, i) => (i === idx ? { ...r, decision: e.target.value as HouseRuleDecision } : r)),
                    )
                  }
                  aria-label={`第 ${idx + 1} 条规则处理方式`}
                >
                  <option value="ask">{HOUSE_RULE_DECISION_LABEL.ask}</option>
                  <option value="cannot">{HOUSE_RULE_DECISION_LABEL.cannot}</option>
                </select>
                <button
                  type="button"
                  className="icon-btn permissions-rules__remove"
                  onClick={() => setHrScopes((prev) => prev.filter((_, i) => i !== idx))}
                  aria-label={`删除第 ${idx + 1} 条规则建议`}
                  title="删除此条建议"
                >
                  <X size={15} strokeWidth={1.9} aria-hidden="true" />
                </button>
              </div>
            );
          })}
        </div>
      )}

      <button
        type="button"
        className="btn btn-ghost btn-sm permissions-rules__add"
        onClick={() => setHrScopes((prev) => [...prev, { scope: "", decision: "ask" }])}
      >
        + 添加规则建议
      </button>

      <textarea
        className="input permissions-rules__notes"
        value={hrNotes}
        onChange={(e) => setHrNotes(e.target.value)}
        placeholder="备注（每行一条，纯建议文字）"
        rows={2}
        aria-label="规则补充备注"
      />

      <button
        type="button"
        className="btn btn-primary btn-sm permissions-rules__save"
        disabled={savingRules}
        onClick={() => void handleSaveHouseRules()}
      >
        {savingRules ? "保存中…" : "保存规则建议"}
      </button>

      {rulesFeedback && (
        <p className={`${rulesFeedback.kind === "ok" ? "ok-text" : "panel-error"} permissions-feedback-text`}>
          {rulesFeedback.text}
        </p>
      )}

      {settingsVersion != null && (
        <details className="permissions-tech-details">
          <summary className="permissions-tech-details__summary">技术详情</summary>
          <div className="permissions-tech-details__body">
            <span>规则格式版本 v{settingsVersion}；平台服务不能放大任何人的权限。</span>
          </div>
        </details>
      )}
    </section>
  );
}
