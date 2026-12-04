import { applicantIdentityFrom } from "../../hooks/useApprovalCenter";
import type { PermissionsPanelController } from "./usePermissionsPanelController";

type PermissionsRedemptionsSectionProps = PermissionsPanelController;

export function PermissionsRedemptionsSection({
  redemptions,
  redemptionBusyId,
  redemptionError,
  handleDecideRedemption,
}: PermissionsRedemptionsSectionProps) {
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 8,
        padding: "12px",
        borderRadius: 12,
        background: "var(--warn-bg)",
        border: "1px solid var(--border-1)",
      }}
    >
      <strong style={{ fontSize: 13, color: "var(--text-1)" }}>待审批的入群申请 ({redemptions.length})</strong>
      {redemptions.map((red) => {
        const applicant = red.kind === "human" ? applicantIdentityFrom(red) : null;
        const applicantName =
          red.kind === "agent" && "displayName" in red && typeof red.displayName === "string"
            ? red.displayName
            : red.kind === "agent"
              ? "云端助手"
              : (applicant?.name ?? "协作者");
        return (
          <div
            key={red.id}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              fontSize: 12,
              color: "var(--text-1)",
              flexWrap: "wrap",
            }}
          >
            <span className="trust-badge" style={{ marginLeft: 0, border: "1px solid var(--border-2)" }}>
              {red.kind === "agent" ? "云端助手" : "真人"}
            </span>
            <span style={{ fontSize: 12, fontWeight: 600 }}>{applicantName}</span>
            {applicant?.username && <span style={{ color: "var(--text-2)", fontSize: 11 }}>@{applicant.username}</span>}
            <span style={{ color: "var(--text-2)", fontSize: 11 }}>
              {red.created_at ? new Date(red.created_at).toLocaleString() : ""}
            </span>
            <div style={{ display: "flex", gap: 6, marginLeft: "auto" }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={redemptionBusyId === red.id}
                onClick={() => void handleDecideRedemption(red, "approve")}
                style={{ fontSize: 11, padding: "2px 10px" }}
              >
                批准
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={redemptionBusyId === red.id}
                onClick={() => void handleDecideRedemption(red, "deny")}
                style={{ fontSize: 11, padding: "2px 10px" }}
              >
                拒绝
              </button>
            </div>
          </div>
        );
      })}
      {redemptionError && <p className="panel-error">{redemptionError}</p>}
    </div>
  );
}
