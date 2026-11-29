import { Hand } from "lucide-react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { formatRelativeTime } from "../components/rooms/templateMeta";
import { Avatar } from "../components/ui/Avatar";
import { Button } from "../components/ui/Button";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import {
  useApprovalCenter,
  useApprovalDecision,
  type ApprovalCenterItem,
} from "../hooks/useApprovalCenter";
import "./ApprovalsPage.css";

function LoadingSkeleton() {
  return (
    <div className="approvals-loading" role="status" aria-label="正在读取审批">
      <span className="sr-only">正在读取审批…</span>
      {[0, 1].map((group) => (
        <section className="approvals-skeleton-group" key={group} aria-hidden="true">
          <div className="approvals-skeleton approvals-skeleton--heading" />
          {[0, 1].map((row) => (
            <div className="approvals-skeleton-row" key={row}>
              <div className="approvals-skeleton approvals-skeleton--avatar" />
              <div className="approvals-skeleton-row__lines">
                <div className="approvals-skeleton approvals-skeleton--line" />
                <div className="approvals-skeleton approvals-skeleton--line approvals-skeleton--short" />
              </div>
              <div className="approvals-skeleton approvals-skeleton--button" />
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

function EmptyState() {
  return (
    <section className="approvals-empty">
      <span className="approvals-empty__icon" aria-hidden="true"><Hand size={22} strokeWidth={1.7} /></span>
      <h2>目前没有需要你处理的审批</h2>
      <p>新的入房或助手接入申请出现后，会显示在这里。</p>
      <Link className="ui-button ui-button--secondary approvals-empty__button" to="/home">回到房间</Link>
    </section>
  );
}

function ApprovalRow({ item, deciding, disabled, onDecide }: {
  item: ApprovalCenterItem;
  deciding: boolean;
  disabled: boolean;
  onDecide: (item: ApprovalCenterItem, approved: boolean) => void;
}) {
  const when = formatRelativeTime(item.createdAt);
  const roomPath = `/rooms/${encodeURIComponent(item.roomId)}?panel=members`;
  return (
    <article className="approval-item">
      <Avatar actor={item.kind === "agent" ? "cloud" : "human"} name={item.displayName} size="sm" />
      <div className="approval-item__copy">
        <strong>{item.displayName}</strong>
        <small>{item.actionLabel}{when ? ` · ${when}` : ""}</small>
        <Link className="approval-item__room-link" to={roomPath}>进入房间查看</Link>
      </div>
      <div className="approval-item__actions">
        <Button variant="secondary" disabled={disabled} onClick={() => onDecide(item, false)}>拒绝</Button>
        <Button loading={deciding} disabled={disabled} onClick={() => onDecide(item, true)}>批准</Button>
      </div>
    </article>
  );
}

export function ApprovalsPage() {
  useDocumentTitle("待审批 · Parlor");
  const center = useApprovalCenter();
  const decision = useApprovalDecision();
  const decidingId = decision.isPending && decision.variables ? decision.variables.redemptionId : null;

  function handleDecide(item: ApprovalCenterItem, approved: boolean) {
    if (decision.isPending) return;
    decision.mutate({ roomId: item.roomId, redemptionId: item.id, approved });
  }

  return (
    <AppShell>
      <div className="approvals-page">
        <header className="approvals-head">
          <div>
            <h1>待审批</h1>
            <p>这里集中展示需要你同意的事情。批准后，对方才能进入房间或接入助手。</p>
          </div>
          {!center.isPending && !center.isError && center.totalCount > 0 && (
            <span className="approvals-head__count">{center.totalCount} 条待处理</span>
          )}
        </header>

        {decision.isError && (
          <p className="approvals-error" role="alert">
            处理审批失败，请重试。若你刚在别处处理过，这条申请可能已不存在。
          </p>
        )}

        {center.isPending ? <LoadingSkeleton /> : center.isError ? (
          <section className="approvals-error-state">
            <h2>暂时没能读取审批列表</h2>
            <p>检查网络连接后再试。</p>
            <Button variant="secondary" onClick={() => void center.reload()}>重新加载</Button>
          </section>
        ) : center.groups.length === 0 ? <EmptyState /> : (
          <div className="approvals-list">
            {center.groups.map((group) => (
              <section className="approvals-room" key={group.room.id} aria-labelledby={`approvals-room-${group.room.id}`}>
                <header className="approvals-room__head">
                  <h2 id={`approvals-room-${group.room.id}`}>{group.room.name}</h2>
                  <span>{group.items.length} 条</span>
                </header>
                {group.items.map((item) => (
                  <ApprovalRow
                    key={item.id}
                    item={item}
                    deciding={decidingId === item.id}
                    disabled={decision.isPending}
                    onDecide={handleDecide}
                  />
                ))}
              </section>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
