import "../ui/glisseCompat";
import { Glass } from "glisse";
import { ArrowRight, Bot, Clock3, MessagesSquare } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { HomeStatusSummary } from "../../lib/domain/homeStatus";
import { homeAssistantsDetail, homeWaitingDetail } from "../home/plainStatus";
import "./HomeStatusStrip.css";

function Metric({ icon, label, value, detailText, tone = "neutral" }: {
  icon: ReactNode;
  label: string;
  value: number;
  detailText: string;
  tone?: "neutral" | "attention";
}) {
  return (
    <>
      <span className={`wb-home-status__icon wb-home-status__icon--${tone}`} aria-hidden="true">{icon}</span>
      <span className="wb-home-status__copy">
        <span className="wb-home-status__label">{label}</span>
        <strong>{value}</strong>
        <small>{detailText}</small>
      </span>
    </>
  );
}

export function HomeStatusStrip({ summary }: { summary: HomeStatusSummary }) {
  if (summary.totalRooms === 0) return null;
  const waitingDetail = homeWaitingDetail(summary);
  const assistantsDetail = homeAssistantsDetail(summary);
  const attentionTo = summary.pendingApprovals > 0
    ? "/approvals"
    : summary.firstAttentionRoomId
      ? `/rooms/${encodeURIComponent(summary.firstAttentionRoomId)}`
      : "/approvals";

  return (
    <section className="wb-home-status" aria-label="协作状态总览">
      <Glass variant="regular" className="wb-glass-bg" aria-hidden="true" />
      <Link
        to={attentionTo}
        className={`wb-home-status__metric wb-home-status__metric--link${summary.waitingCount ? " wb-home-status__metric--attention" : ""}`}
        aria-label={`等你处理 ${summary.waitingCount} 项，${waitingDetail}`}
      >
        <Metric
          icon={<Clock3 size={17} strokeWidth={1.9} />}
          label="等你处理"
          value={summary.waitingCount}
          detailText={waitingDetail}
          tone={summary.waitingCount ? "attention" : "neutral"}
        />
        <ArrowRight className="wb-home-status__arrow" size={15} strokeWidth={2} aria-hidden="true" />
      </Link>
      <div className="wb-home-status__metric" aria-label={`活跃房间 ${summary.activeRooms} 个，${summary.activeRoomsDetail}`}>
        <Metric
          icon={<MessagesSquare size={17} strokeWidth={1.9} />}
          label="活跃房间"
          value={summary.activeRooms}
          detailText={summary.activeRoomsDetail}
        />
      </div>
      <Link
        to="/agents"
        className="wb-home-status__metric wb-home-status__metric--link"
        aria-label={`协作助手 ${summary.assistantCount} 位，${assistantsDetail}`}
      >
        <Metric
          icon={<Bot size={17} strokeWidth={1.9} />}
          label="协作助手"
          value={summary.assistantCount}
          detailText={assistantsDetail}
        />
        <ArrowRight className="wb-home-status__arrow" size={15} strokeWidth={2} aria-hidden="true" />
      </Link>
    </section>
  );
}
