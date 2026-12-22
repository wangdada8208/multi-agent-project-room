import { applicantIdentityFrom } from "../../hooks/useApprovalCenter";
import { describeRedemptionRequest } from "../../lib/domain/commandPaletteAndPermissions";
import type { PermissionsPanelController } from "./usePermissionsPanelController";

type PermissionsRedemptionsSectionProps = PermissionsPanelController;

function formatRequestTime(value: string | null | undefined): string {
  if (!value) return "";
  const ts = Date.parse(value);
  if (!Number.isFinite(ts)) return "";
  return new Date(ts).toLocaleString();
}

export function PermissionsRedemptionsSection({
  redemptions,
  redemptionBusyId,
  redemptionError,
  handleDecideRedemption,
}: PermissionsRedemptionsSectionProps) {
  return (
    <section className="permissions-redemptions" aria-labelledby="permissions-redemptions-heading">
      <strong id="permissions-redemptions-heading" className="permissions-redemptions__title">
        待审批的入群申请（{redemptions.length}）
      </strong>
      {redemptions.map((red) => {
        const applicant = red.kind === "human" ? applicantIdentityFrom(red) : null;
        const applicantName =
          red.kind === "agent" && "displayName" in red && typeof red.displayName === "string"
            ? red.displayName
            : red.kind === "agent"
              ? "云端助手"
              : (applicant?.name ?? "协作者");
        const formattedTime = formatRequestTime(red.created_at);
        const plainRequest = describeRedemptionRequest({
          kind: red.kind,
          name: applicantName,
          username: applicant?.username,
        });
        return (
          <div key={red.id} className="permissions-redemptions__row" title={plainRequest.plainSummary}>
            <span className="permissions-pill permissions-pill--warn">
              {red.kind === "agent" ? "云端助手" : "真人"}
            </span>
            <span className="permissions-redemptions__name">{applicantName}</span>
            {applicant?.username && (
              <span className="permissions-redemptions__meta">@{applicant.username}</span>
            )}
            {formattedTime && (
              <span className="permissions-redemptions__meta">{formattedTime}</span>
            )}
            <div className="permissions-redemptions__actions">
              <button
                type="button"
                className="btn btn-primary btn-sm permissions-redemptions__btn"
                disabled={redemptionBusyId === red.id}
                onClick={() => void handleDecideRedemption(red, "approve")}
              >
                批准
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm permissions-redemptions__btn"
                disabled={redemptionBusyId === red.id}
                onClick={() => void handleDecideRedemption(red, "deny")}
              >
                拒绝
              </button>
            </div>
          </div>
        );
      })}
      {redemptionError && <p className="panel-error permissions-feedback-text">{redemptionError}</p>}
    </section>
  );
}
