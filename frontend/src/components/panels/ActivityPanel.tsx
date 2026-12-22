import { useEffect, useId, useMemo, useState } from "react";
import { AlertTriangle, Clock, RefreshCw, ShieldAlert, ShieldCheck, X } from "lucide-react";
import {
  fetchHubActivity,
  fetchLocalActivity,
  mergeActivityFeeds,
  type ActivityFilterParams,
  type HubActivityFeed,
  type LocalActivityResult,
  type MergedActivityEntry,
} from "../../lib/activityApi";
import { countActiveActivityFilters, groupActivityByDay } from "../../lib/domain/roomCreationRoutines";
import { isMobileBrowser, listLocalSeats } from "../../lib/localHelper";
import "./ActivityPanel.css";

const SOURCE_LABEL: Record<string, string> = {
  local_ledger: "本机记录",
  activity: "房间记录",
  task_event: "房间任务",
  approval: "房间审批",
};

const APP_LABEL: Record<string, string> = {
  gmail: "Gmail",
  calendar: "日历",
  xmtp: "加密聊天",
  hub: "平台",
};

const STATUS_LABEL: Record<string, string> = {
  pending: "待审批",
  ok: "成功",
  completed: "成功",
  approved: "成功",
  denied: "已拒绝",
  rejected: "已拒绝",
  failed: "失败",
  expired: "已过期",
  uncertain: "状态不明",
};

const KIND_LABEL: Record<string, string> = {
  action_finished: "操作已完成",
  action_queued: "操作等待审批",
  action_result_received: "操作结果已收到",
  action_result_rejected: "操作结果未通过检查",
  action_tampered: "操作记录被改动",
  approval: "审批更新",
  auto_approved: "已按规则自动批准",
  auto_approve_failed: "自动批准失败",
  consent_approved: "申请已批准",
  consent_denied: "申请已拒绝",
  consent_expired: "申请已过期",
  denial_received: "收到拒绝结果",
  disclosure_rejected: "确认消息未通过检查",
  disclosure_stored: "确认消息已保存",
  member_revoked_received: "成员移除通知已收到",
  pending_received: "收到待审批请求",
  receipt_resent: "确认消息已重发",
  recovered_uncertain: "恢复结果不明",
  request_denied: "请求已拒绝",
  request_queued: "请求等待审批",
  request_sent: "请求已发送",
  sender_dropped: "消息未发送",
  send_failed: "发送失败",
  task_created: "新建了任务",
  status_changed: "更新了任务状态",
  task_updated: "更新了任务",
  task_failed: "任务未能完成",
  task_canceled: "取消了任务",
  approval_linked: "任务已提交审批",
  late_result_discarded: "收到迟到的任务结果",
  late_failure_discarded: "收到迟到的失败通知",
  task_completed: "任务已完成",
  task_escalated: "任务等你确认",
  task_sent: "任务已派发",
  unmatched_response: "收到无法匹配的回复",
  verdict_sent: "验收结果已发送",
};

function appLabel(app: string): string {
  return Object.hasOwn(APP_LABEL, app) ? APP_LABEL[app] : "其他应用";
}

function statusLabel(status: string): string {
  return Object.hasOwn(STATUS_LABEL, status) ? STATUS_LABEL[status] : "处理中";
}

function kindLabel(kind: string): string {
  return Object.hasOwn(KIND_LABEL, kind) ? KIND_LABEL[kind] : "更新了房间活动";
}

function actorLabel(actorKind: string | null): string {
  if (actorKind === "agent") return "助手";
  if (actorKind === "helper") return "本机助手";
  if (actorKind === "human") return "房间成员";
  if (actorKind === "system") return "系统";
  return "房间成员";
}

const SINCE_OPTIONS = [
  { value: "", label: "全部时间" },
  { value: "1h", label: "最近 1 小时" },
  { value: "24h", label: "最近 24 小时" },
  { value: "7d", label: "最近 7 天" },
] as const;

function resolveSinceIso(preset: string): string | undefined {
  const now = Date.now();
  if (preset === "1h") return new Date(now - 3_600_000).toISOString();
  if (preset === "24h") return new Date(now - 86_400_000).toISOString();
  if (preset === "7d") return new Date(now - 7 * 86_400_000).toISOString();
  return undefined;
}

export function activityTimelineRow(item: MergedActivityEntry) {
  const timestamp = item.created_at ? Date.parse(item.created_at) : NaN;
  const date = Number.isFinite(timestamp) ? new Date(timestamp) : null;
  const tone = item.status === "ok" || item.status === "completed" || item.status === "approved"
    ? "ok"
    : item.status === "denied" || item.status === "failed" || item.status === "rejected" || item.status === "uncertain"
      ? "danger"
      : "warn";
  return {
    action: kindLabel(item.kind),
    source: Object.hasOwn(SOURCE_LABEL, item.source) ? SOURCE_LABEL[item.source] : "房间记录",
    actor: item.actor_kind ? actorLabel(item.actor_kind) : null,
    app: item.app ? appLabel(item.app) : null,
    status: item.status ? statusLabel(item.status) : null,
    tone: item.status ? tone : null,
    time: date?.toLocaleString() ?? null,
    dateTime: date?.toISOString() ?? null,
  };
}

export function ActivityPanel(props: { roomId: string; integrityOnly?: boolean }) {
  return <RoomActivity key={props.roomId} {...props} />;
}

function RoomActivity({ roomId, integrityOnly = false }: { roomId: string; integrityOnly?: boolean }) {
  const kindOptionsId = useId();
  const [actorFilter, setActorFilter] = useState("");
  const [appFilter, setAppFilter] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sincePreset, setSincePreset] = useState("");

  const [hubFeed, setHubFeed] = useState<HubActivityFeed | null>(null);
  const [localResults, setLocalResults] = useState<LocalActivityResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [refreshCount, setRefreshCount] = useState(0);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError(false);
    const kind = Object.entries(KIND_LABEL).find(([, label]) => label === kindFilter.trim())?.[0] ?? kindFilter.trim();
    const filters: ActivityFilterParams = {
      actor: actorFilter.trim() || undefined,
      app: appFilter || undefined,
      kind: kind || undefined,
      status: statusFilter || undefined,
      since: resolveSinceIso(sincePreset),
      limit: 100,
    };
    async function load() {
      try {
        const [hub, seats] = await Promise.all([
          fetchHubActivity(roomId, filters),
          isMobileBrowser() ? Promise.resolve([]) : listLocalSeats().catch(() => []),
        ]);
        if (!current) return;
        const roomPorts = new Map(
          seats.filter((seat) => seat.roomId === roomId && Number.isInteger(seat.consolePort))
            .map((seat) => [seat.consolePort, seat.seatId]),
        );
        const locals = await Promise.all(
          [...roomPorts].map(([port, seatId]) => fetchLocalActivity(port, filters, { seatId })),
        );
        if (!current) return;
        setHubFeed(hub);
        setLocalResults(locals);
      } catch {
        if (current) setError(true);
      } finally {
        if (current) setLoading(false);
      }
    }
    void load();
    return () => { current = false; };
  }, [actorFilter, appFilter, kindFilter, refreshCount, roomId, sincePreset, statusFilter]);

  const merged = useMemo(
    () => mergeActivityFeeds(hubFeed, localResults, { appFilter }),
    [appFilter, hubFeed, localResults],
  );

  const { integrity } = merged;
  const activeFilterCount = countActiveActivityFilters({
    actor: actorFilter,
    app: appFilter,
    kind: kindFilter,
    status: statusFilter,
    since: sincePreset,
  });
  const dayGroups = useMemo(() => groupActivityByDay(merged.items), [merged.items]);
  const hasTamper = !integrity.ok || integrity.issues.length > 0;
  const integrityTone = hasTamper ? "danger"
    : integrity.legacyUnverifiedCount > 0 || integrity.checkedPorts === 0 || integrity.unreachablePorts > 0
      ? "warn" : "ok";
  const IntegrityIcon = hasTamper ? ShieldAlert : integrityTone === "warn" ? AlertTriangle : ShieldCheck;
  const integritySummary = hasTamper ? "本机活动记录可能有改动或缺失"
    : integrity.checkedPorts === 0 ? "暂时无法核对本机记录"
      : integrity.unreachablePorts > 0 ? "部分助手的记录暂时无法核对"
        : integrity.legacyUnverifiedCount > 0 ? "部分旧记录还未核对"
          : "本机活动记录已核对";

  function clearFilters() {
    setActorFilter("");
    setAppFilter("");
    setKindFilter("");
    setStatusFilter("");
    setSincePreset("");
  }

  return (
    <section className="room-activity" aria-label="活动记录" aria-busy={loading}>
      <header className="room-activity__header">
        <div className="room-activity__title-group">
          <h2>
            <Clock size={16} strokeWidth={1.9} aria-hidden="true" />
            <span>活动记录</span>
          </h2>
          {!loading && !error && merged.items.length > 0 && (
            <span className="room-activity__count">{merged.items.length} 条</span>
          )}
        </div>
        <div className="room-activity__header-actions">
          {!integrityOnly && activeFilterCount > 0 && (
            <button type="button" className="room-activity__clear-btn" onClick={clearFilters}>
              <X size={14} aria-hidden="true" />
              清空筛选 ({activeFilterCount})
            </button>
          )}
          <button type="button" onClick={() => setRefreshCount((count) => count + 1)} disabled={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            刷新
          </button>
        </div>
      </header>

      {error && <p className="room-activity__notice room-activity__tone--danger" role="alert">暂时无法读取活动记录，请刷新再试。</p>}
      {loading && <p className="room-activity__empty" role="status">正在查看活动记录…</p>}
      {hubFeed && (
        <div className={`room-activity__notice room-activity__tone--${integrityTone}`} role={hasTamper ? "alert" : undefined}>
          <IntegrityIcon size={18} aria-hidden="true" />
          <div>
            <strong>{integritySummary}</strong>
            <p>{integrity.checkedPorts === 0
              ? "这里显示房间里的活动。"
              : `已查看 ${integrity.checkedPorts} 位助手的记录，核对了 ${integrity.chainedCount} 条活动。`}</p>
          </div>
        </div>
      )}

      {!integrityOnly && <>
        <div className="room-activity__filters">
          <input type="text" aria-label="按操作方过滤" placeholder="查找操作方" value={actorFilter}
            onChange={(event) => setActorFilter(event.target.value)} />
          <select aria-label="按应用过滤" value={appFilter} onChange={(event) => setAppFilter(event.target.value)}>
            <option value="">全部应用</option>
            <option value="gmail">Gmail</option>
            <option value="calendar">日历</option>
            <option value="xmtp">加密聊天</option>
            <option value="hub">平台任务/审批</option>
          </select>
          <input type="text" aria-label="按活动类型过滤" placeholder="查找活动类型" list={kindOptionsId} value={kindFilter}
            onChange={(event) => setKindFilter(event.target.value)} />
          <datalist id={kindOptionsId}>
            {Object.entries(KIND_LABEL).map(([kind, label]) => <option key={kind} value={label} />)}
          </datalist>
          <select aria-label="按状态过滤" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="">全部状态</option>
            <option value="pending">待审批</option>
            <option value="ok">成功</option>
            <option value="denied">已拒绝</option>
            <option value="failed">失败</option>
            <option value="expired">已过期</option>
            <option value="uncertain">状态不明</option>
          </select>
          <select aria-label="按时间范围过滤" value={sincePreset} onChange={(event) => setSincePreset(event.target.value)}>
            {SINCE_OPTIONS.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>

        {!loading && !error && merged.items.length === 0 && (
          <p className="room-activity__empty">没有符合条件的活动。只读整理会自动留痕，会影响外部的动作都会先问你。</p>
        )}
        {!loading && !error && merged.items.length > 0 && (
          <div className="room-activity__groups" aria-label="最近的活动">
            {dayGroups.map((group) => (
              <div key={group.bucket} className="room-activity__day-group">
                <div className="room-activity__day-head">
                  <h3>{group.label}</h3>
                  <span>{group.items.length}</span>
                </div>
                <ol className="room-activity__timeline" aria-label={`${group.label}的活动`}>
                  {group.items.map((item) => {
                    const row = activityTimelineRow(item);
                    return (
                      <li key={item.id} className="room-activity__entry">
                        <span className={`room-activity__dot room-activity__tone--${row.tone ?? "neutral"}`} aria-hidden="true" />
                        <div className="room-activity__entry-copy">
                          <strong>{row.action}</strong>
                          <p>{[row.actor, row.app, row.source].filter(Boolean).join(" · ")}</p>
                          {row.dateTime && <time dateTime={row.dateTime}>{row.time}</time>}
                        </div>
                        {row.status && <span className={`room-activity__status room-activity__tone--${row.tone}`}>{row.status}</span>}
                      </li>
                    );
                  })}
                </ol>
              </div>
            ))}
          </div>
        )}
      </>}
    </section>
  );
}
