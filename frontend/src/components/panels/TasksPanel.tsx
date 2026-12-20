import { ArrowUpRight, Check, ClipboardList, Copy, UserRound } from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { isRecord } from "../../lib/api/io";
import { apiJson } from "../../lib/apiError";
import { buildRoomFollowUpDraft, filterAndSortPanelTasks } from "../../lib/domain/panelShellAndCloudConnect";
import { summarizeRoomTasks } from "../../lib/domain/roomPermissionsMembers";
import type { RoomTask } from "../../types/chat";
import { roomPanelText, roomPersonLabel } from "./roomPanelText";
import "./RoomPanel.css";

const groups = [
  { label: "等你验收", tone: "warn" },
  { label: "进行中", tone: "info" },
  { label: "已完成", tone: "ok" },
] as const;

const status = new Map([
  ["input_required", { group: 0, label: "待确认", tone: "warn" }],
  ["submitted", { group: 1, label: "已提交", tone: "info" }],
  ["queued", { group: 1, label: "等待开始", tone: "info" }],
  ["working", { group: 1, label: "处理中", tone: "info" }],
  ["completed", { group: 2, label: "已完成", tone: "ok" }],
  ["failed", { group: 2, label: "未完成", tone: "danger" }],
  ["canceled", { group: 2, label: "已取消", tone: "neutral" }],
]);

const unknownStatus = { group: 1, label: "状态待更新", tone: "neutral" };

export function taskStatus(value: string) {
  return status.get(value) ?? unknownStatus;
}

export function taskProgress(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value > 0 && value < 100 ? value : null;
}

interface Approval {
  id: string;
  room_id: string;
  title: string;
  description: string | null;
  risk_level: "low" | "medium" | "high";
  taskId: string;
  requestedAction: string;
  riskSummary: string;
}

function pendingApprovals(value: unknown): Approval[] {
  if (!isRecord(value) || !Array.isArray(value.approvals)) throw new Error("Invalid room approvals");
  return value.approvals.flatMap((row) => {
    if (!isRecord(row) || typeof row.id !== "string" || typeof row.room_id !== "string"
      || row.status !== "pending" || typeof row.title !== "string"
      || (row.description !== null && typeof row.description !== "string")
      || !isRecord(row.metadata) || typeof row.metadata.task_id !== "string"
      || (row.risk_level !== "low" && row.risk_level !== "medium" && row.risk_level !== "high")) return [];
    return [{
      id: row.id, room_id: row.room_id, title: row.title, description: row.description, risk_level: row.risk_level,
      taskId: row.metadata.task_id,
      requestedAction: roomPanelText(row.metadata.requested_action),
      riskSummary: roomPanelText(row.metadata.risk_summary),
    }];
  });
}

function ApprovalAction({ approval }: { approval: Approval }) {
  const [confirm, setConfirm] = useState(false);
  const deciding = useRef(false);
  const lowRisk = approval.risk_level === "low";
  const decision = useMutation({
    mutationFn: () => lowRisk
      ? apiJson("/api/v1/approvals/batch-decide", {
        method: "POST", body: JSON.stringify({ approval_ids: [approval.id], decision: "approved" }),
      })
      : apiJson(`/api/v1/approvals/${encodeURIComponent(approval.id)}/approve`, {
        method: "POST", body: JSON.stringify({ decision: "approved" }),
      }),
    onSettled: () => { deciding.current = false; },
  });
  function approve() {
    if (deciding.current) return;
    if (!lowRisk && !confirm) {
      setConfirm(true);
      return;
    }
    deciding.current = true;
    decision.mutate();
  }

  const title = roomPanelText(approval.title);
  if (!title) return null;
  const details = [...new Set([approval.requestedAction, roomPanelText(approval.description), approval.riskSummary])]
    .filter((text) => text && text !== title);
  return <div className="room-panel__decision">
    <p>{title}{approval.risk_level === "high" && <span className="room-panel__badge room-panel__badge--danger">高风险</span>}</p>
    {details.map((detail) => <p key={detail} className="room-panel__body">{detail}</p>)}
    {decision.isSuccess ? <span role="status">已通过</span> : <div className="room-panel__actions">
      <button type="button" disabled={decision.isPending}
        onClick={approve}>
        <Check size={15} aria-hidden="true" />{decision.isPending ? "正在通过" : confirm ? "确认通过" : "通过"}
      </button>
      {confirm && <button type="button" disabled={decision.isPending} onClick={() => setConfirm(false)}>取消</button>}
    </div>}
    {decision.isError && <p role="alert" className="room-panel__error">未能通过，请稍后再试。</p>}
  </div>;
}

interface TasksPanelProps {
  tasks: readonly RoomTask[];
  names?: ReadonlyMap<string, string>;
  roomId?: string;
  userId?: string;
  canApprove?: boolean;
  onFollow?: (text: string) => void;
  onStart?: () => void;
}

export function TasksPanel({ tasks, names, roomId, userId, canApprove, onFollow, onStart }: TasksPanelProps) {
  const [feedback, setFeedback] = useState("");
  const approvals = useQuery({
    queryKey: ["room-task-approvals", roomId, userId],
    enabled: Boolean(roomId && userId && canApprove && tasks.some((task) => task.status === "input_required" && task.approval_id)),
    queryFn: async ({ signal }) => pendingApprovals(await apiJson<unknown>(
      `/api/v1/rooms/${encodeURIComponent(roomId!)}/approvals?status=pending&limit=200`, { signal },
    )),
  });
  const approvalsById = new Map(approvals.data?.filter((approval) => approval.room_id === roomId)
    .map((approval) => [approval.id, approval]));
  const sections = groups.map((group) => ({ ...group, tasks: [] as RoomTask[] }));
  for (const task of tasks) sections[taskStatus(task.status).group].tasks.push(task);
  for (const section of sections) {
    if (section.tasks.length > 1) section.tasks = filterAndSortPanelTasks(section.tasks);
  }
  const taskCounts = summarizeRoomTasks(tasks);

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback("已复制要点");
    } catch {
      setFeedback("未能复制，请重试。");
    }
  }

  return <div className="room-panel">
    {tasks.length > 0 && (
      <div className="room-panel__summary-bar" role="status">
        <span>任务进度</span>
        <span>{taskCounts.headline}</span>
      </div>
    )}
    {tasks.length === 0 ? <section className="room-panel__empty">
      <ClipboardList size={22} aria-hidden="true" />
      <h3>{taskCounts.emptyTitle}</h3>
      <p>{taskCounts.emptyBody}</p>
      {onStart && <button type="button" className="room-panel__primary" onClick={onStart}>去对话</button>}
    </section> : sections.map((group) => group.tasks.length > 0 && <section key={group.label} className="room-panel__group">
      <h3><span className={`room-panel__dot room-panel__dot--${group.tone}`} aria-hidden="true" />{group.label}
        <span className="room-panel__count">{group.tasks.length}</span></h3>
      <ul className="room-panel__list">{group.tasks.map((task) => {
        const state = taskStatus(task.status);
        const name = roomPersonLabel(names?.get(task.target_agent || task.source_agent) || task.target_agent || task.source_agent);
        const summary = roomPanelText(task.query);
        const progress = taskProgress(task.progress?.percent);
        const approval = canApprove && task.status === "input_required" && task.approval_id
          ? approvalsById.get(task.approval_id) : undefined;
        return <li className="room-panel__card" key={task.id}>
          <h4>{summary || "助手任务"}</h4>
          <div className="room-panel__meta">
            <span><UserRound size={14} aria-hidden="true" />{name || "房间助手"}</span>
            <span className={`room-panel__badge room-panel__badge--${state.tone}`}>{state.label}</span>
          </div>
          {progress !== null && <progress aria-label="任务进度" max={100} value={progress} />}
          {approval?.taskId === task.id && <ApprovalAction key={approval.id} approval={approval} />}
          {onFollow || summary ? <div className="room-panel__actions">
            {onFollow && <button type="button" aria-label={`跟进任务：${summary || "助手任务"}`}
              onClick={() => onFollow(buildRoomFollowUpDraft(name, summary))}>
              <ArrowUpRight size={15} aria-hidden="true" />跟进
            </button>}
            {summary && <button type="button" onClick={() => void copy(summary)}><Copy size={15} aria-hidden="true" />复制要点</button>}
          </div> : null}
        </li>;
      })}</ul>
    </section>)}
    {approvals.isError && <p role="status" className="room-panel__error">暂时无法查看待确认的请求。</p>}
    {feedback && <p role="status" className="room-panel__feedback">{feedback}</p>}
  </div>;
}
