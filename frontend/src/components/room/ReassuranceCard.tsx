import { CheckCircle2, Clock3 } from "lucide-react";
import { formatReassuranceSummary } from "../../lib/domain/messageStreamPresence";
import { buildReassuranceCopy } from "../../domain/roomStreamAndCreationUx";
import { Avatar } from "../ui/Avatar";
import "./ReassuranceCard.css";

export interface ReassuranceMember {
  id: string;
  name: string;
  kind: "human" | "agent";
}

/**
 * 安心状态卡（P0-3 · Signal 平静绿勾）：绿勾图标+文字双标（不靠颜色）+「只有 N 个人/助手能解开」。
 * 成员名一律用姓名不用编号；完整标识只在高级折叠内以截断预览出现（复用 E2eeBadge identifierPreview 范式）。
 */
export function ReassuranceCard({ ready, members, checkedAtLabel, groupIdPreview }: {
  ready: boolean;
  members: readonly ReassuranceMember[];
  checkedAtLabel?: string | null;
  groupIdPreview?: string | null;
}) {
  const summary = formatReassuranceSummary(ready, members.length);
  const copy = buildReassuranceCopy(ready, members.length, checkedAtLabel);
  return (
    <section
      className={`wb-reassurance${ready ? " wb-reassurance--ready" : " wb-reassurance--pending"}`}
      aria-labelledby="reassurance-title"
      data-reassurance-note={copy.statusNote}
    >
      <div className="wb-reassurance__head">
        <span className={`wb-reassurance__mark${ready ? "" : " wb-reassurance__mark--pending"}`} aria-hidden="true">
          {ready ? <CheckCircle2 size={20} /> : <Clock3 size={20} />}
        </span>
        <div className="wb-reassurance__head-copy">
          <div className="wb-reassurance__title-row">
            <h3 id="reassurance-title">{summary.title}</h3>
            <span className="wb-reassurance__badge">{summary.badgeLabel}</span>
          </div>
          <p>{summary.countLabel}</p>
          {copy.checkedLabel ? <p className="wb-reassurance__checked">{copy.checkedLabel}</p> : null}
        </div>
      </div>
      <ul className="wb-reassurance__members" aria-label="能解开这间房的人">
        {members.map((member) => (
          <li key={member.id}>
            <Avatar actor={member.kind === "agent" ? "cloud" : "human"} name={member.name} size="sm" />
            <span>{member.name}</span>
          </li>
        ))}
      </ul>
      <details className="wb-reassurance__advanced">
        <summary>高级：完整标识</summary>
        <p>{groupIdPreview ? `房间编号（截断预览）：${groupIdPreview}` : "完整编号只在这里显示，其余地方只显示「已生成」。 "}</p>
      </details>
    </section>
  );
}

export function identifierPreview(value: string | null | undefined, emptyText: string): string {
  const compact = (value ?? "").replace(/\s+/gu, "");
  if (!compact) return emptyText;
  const chars = [...compact];
  if (chars.length <= 4) return "已生成，完整值不展示";
  return `${chars.slice(0, 4).join("")}…${chars.slice(-4).join("")}`;
}
