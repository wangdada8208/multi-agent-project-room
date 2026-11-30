import { Hand } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { formatRelativeTime } from "../components/rooms/templateMeta";
import { Avatar } from "../components/ui/Avatar";
import { Button } from "../components/ui/Button";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import {
  useApprovalCenter,
  useApprovalDecision,
  type ApprovalCenterGroup,
  type ApprovalCenterItem,
} from "../hooks/useApprovalCenter";
import "./ApprovalsPage.css";

const DECISION_EXIT_MS = 420;

type DecisionAction = "approve" | "reject";

interface CompletedDecision {
  item: ApprovalCenterItem;
  room: ApprovalCenterGroup["room"];
}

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

function ApprovalRow({ item, decidingAction, disabled, leaving, onDecide }: {
  item: ApprovalCenterItem;
  decidingAction: DecisionAction | null;
  disabled: boolean;
  leaving: boolean;
  onDecide: (item: ApprovalCenterItem, approved: boolean) => void;
}) {
  const when = formatRelativeTime(item.createdAt);
  const roomPath = `/rooms/${encodeURIComponent(item.roomId)}?panel=members`;
  return (
    <article className={leaving ? "approval-item approval-item--leaving" : "approval-item"}>
      <Avatar actor={item.kind === "agent" ? "cloud" : "human"} name={item.displayName} size="sm" />
      <div className="approval-item__copy">
        <strong>{item.displayName}</strong>
        <small>
          {item.actionLabel}
          {item.username ? <> · <span className="approval-item__username">@{item.username}</span></> : null}
          {when ? ` · ${when}` : ""}
        </small>
        <Link className="approval-item__room-link" to={roomPath}>进入房间查看</Link>
      </div>
      <div className="approval-item__actions">
        <Button variant="secondary" aria-label={`拒绝${item.displayName}加入`} loading={decidingAction === "reject"} disabled={disabled} onClick={() => onDecide(item, false)}>拒绝</Button>
        <Button aria-label={`同意${item.displayName}加入`} loading={decidingAction === "approve"} disabled={disabled} onClick={() => onDecide(item, true)}>同意</Button>
      </div>
    </article>
  );
}

export function ApprovalsPage() {
  useDocumentTitle("待审批 · Parlor");
  const center = useApprovalCenter();
  const decision = useApprovalDecision();
  const [completed, setCompleted] = useState<Record<string, CompletedDecision>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const pendingDecisionRef = useRef<string | null>(null);
  const completionTimersRef = useRef<Record<string, ReturnType<typeof setTimeout>>>({});
  const decidingId = decision.isPending && decision.variables ? decision.variables.redemptionId : null;
  const decidingAction: DecisionAction | null = decision.isPending && decision.variables
    ? decision.variables.approved ? "approve" : "reject"
    : null;

  useEffect(() => {
    const timers = completionTimersRef.current;
    return () => {
      Object.values(timers).forEach((timer) => clearTimeout(timer));
    };
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 3200);
    return () => clearTimeout(timer);
  }, [notice]);

  const visibleGroups = useMemo<ApprovalCenterGroup[]>(() => {
    const completions = Object.values(completed);
    const groupsWithAdditions = center.groups.map((group) => {
      const additions = completions
        .filter(({ item }) => item.roomId === group.room.id && !group.items.some((existing) => existing.id === item.id))
        .map(({ item }) => item);
      return additions.length ? { ...group, items: [...group.items, ...additions] } : group;
    });
    const visibleIds = new Set(groupsWithAdditions.flatMap((group) => group.items.map((item) => item.id)));
    const extraGroups = new Map<string, ApprovalCenterGroup>();
    for (const completion of completions) {
      if (visibleIds.has(completion.item.id)) continue;
      const room = center.rooms.find(({ id }) => id === completion.item.roomId) ?? completion.room;
      const group = extraGroups.get(room.id) ?? { room, items: [] };
      group.items.push(completion.item);
      extraGroups.set(room.id, group);
    }
    return [...groupsWithAdditions, ...extraGroups.values()];
  }, [center.groups, center.rooms, completed]);

  function handleDecide(item: ApprovalCenterItem, approved: boolean) {
    if (pendingDecisionRef.current || decision.isPending) return;
    pendingDecisionRef.current = item.id;
    decision.mutate({ roomId: item.roomId, redemptionId: item.id, approved }, {
      onSuccess: () => {
        pendingDecisionRef.current = null;
        const room = center.rooms.find(({ id }) => id === item.roomId) ?? {
          id: item.roomId,
          name: "房间",
          description: "",
          created_at: "",
        };
        setCompleted((current) => ({ ...current, [item.id]: { item, room } }));
        if (completionTimersRef.current[item.id]) clearTimeout(completionTimersRef.current[item.id]);
        completionTimersRef.current[item.id] = setTimeout(() => {
          setCompleted((current) => {
            const next = { ...current };
            delete next[item.id];
            return next;
          });
          delete completionTimersRef.current[item.id];
        }, DECISION_EXIT_MS);
        setNotice(approved ? (item.kind === "agent" ? "已同意接入" : "已同意加入") : "已拒绝申请");
      },
      onError: () => {
        pendingDecisionRef.current = null;
        setNotice(null);
      },
    });
  }

  return (
    <AppShell>
      <div className="approvals-page">
        <header className="approvals-head">
          <div>
            <h1>待审批</h1>
            <p>这里集中展示需要你同意的事情。同意后，对方才能进入房间或接入助手。</p>
          </div>
          {!center.isPending && !center.isError && center.totalCount > 0 && (
            <span className="approvals-head__count">{center.totalCount} 条待处理</span>
          )}
        </header>

        {notice && <p className="approvals-notice" role="status">{notice}</p>}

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
        ) : visibleGroups.length === 0 ? <EmptyState /> : (
          <div className="approvals-list">
            {visibleGroups.map((group) => {
              const leavingCount = group.items.filter((item) => completed[item.id]).length;
              const roomLeaving = leavingCount > 0 && leavingCount === group.items.length;
              return (
                <section className={roomLeaving ? "approvals-room approvals-room--leaving" : "approvals-room"} key={group.room.id} aria-labelledby={`approvals-room-${group.room.id}`}>
                  <header className="approvals-room__head">
                    <h2 id={`approvals-room-${group.room.id}`}>{group.room.name}</h2>
                    <span>{group.items.length} 条</span>
                  </header>
                  {group.items.map((item) => (
                    <ApprovalRow
                      key={item.id}
                      item={item}
                      decidingAction={decidingId === item.id ? decidingAction : null}
                      disabled={decision.isPending || Boolean(completed[item.id])}
                      leaving={Boolean(completed[item.id])}
                      onDecide={handleDecide}
                    />
                  ))}
                </section>
              );
            })}
          </div>
        )}
      </div>
    </AppShell>
  );
}
