import { useLayoutEffect, useMemo, useState } from "react";
import { StatusDot } from "../ui/StatusDot";
import { TextShimmer } from "../ui/TextShimmer";
import "../ui/glisseCompat";
import {
  assistantActivitySummaryText,
  assistantRowsWithActivity,
  assistantWorkStateActionLabel,
  assistantWorkStateLabel,
  latestAssistantActivities,
  type AssistantStatusRow,
} from "../../lib/domain/streamItems";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { rhythmStripLanes, type AssistantWorkstream as WorkstreamLane } from "../../lib/domain/assistantWorkstream";
import {
  buildLivingBreadcrumbs,
  buildMidTaskSteeringDraft,
  steeringAriaLabel,
} from "../../lib/domain/agentSteeringAutonomyTrust";
import { sanitizePresenceText } from "../../lib/domain/messageStreamPresence";
import { useRoomWorkstreams } from "../../hooks/room/useRoomWorkstreams";
import { AssistantWorkstream } from "./AssistantWorkstream";
import { writeToRoomComposer } from "./roomComposerWrite";
import { focusRoomChecklistItem } from "./roomChecklistFocus";
import { focusRoomEncryptedAttachment } from "./roomAttachmentFocus";
import "./AssistantStatusStrip.css";

type RenderedMessageSnapshot = Pick<DisplayMessage,
  "id" | "room_id" | "sender_id" | "sender_type" | "sender_name" | "content" | "msg_type" | "created_at" | "actor"
>;

function encryptionBadgeState(doc: Document): string | null {
  return doc.querySelector(".wb-encryption__badge")?.getAttribute("data-state") ?? null;
}

function encryptedSummariesLocked(doc: Document): boolean {
  const badge = doc.querySelector(".wb-encryption__badge");
  if (!badge) return false;
  return doc.body.classList.contains("parlor-room-locking") || badge.getAttribute("data-state") !== "ready";
}

function levelOneOpen(doc: Document): boolean {
  return Boolean(doc.querySelector(".wb-inspector--peek, .wb-inspector-dialog--peek"));
}

function encryptedRoomUnlocked(doc: Document): boolean {
  return encryptionBadgeState(doc) === "ready" && !doc.body.classList.contains("parlor-room-locking");
}

function readWorkstreamAccess(doc: Document): { levelOneOpen: boolean; unlocked: boolean } {
  return { levelOneOpen: levelOneOpen(doc), unlocked: encryptedRoomUnlocked(doc) };
}

function useWorkstreamAccess(): { levelOneOpen: boolean; unlocked: boolean } {
  const [access, setAccess] = useState(() => (
    typeof document === "undefined" ? { levelOneOpen: false, unlocked: false } : readWorkstreamAccess(document)
  ));

  useLayoutEffect(() => {
    if (typeof document === "undefined") return undefined;
    const update = () => setAccess((current) => {
      const next = readWorkstreamAccess(document);
      return current.levelOneOpen === next.levelOneOpen && current.unlocked === next.unlocked ? current : next;
    });
    update();
    if (typeof MutationObserver === "undefined") return undefined;
    const observer = new MutationObserver(update);
    const roomRoot = document.querySelector(".wb-room");
    if (roomRoot) observer.observe(roomRoot, { childList: true, subtree: true, characterData: true });
    observer.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

  return access;
}

function roomIdFromLocation(): string | null {
  if (typeof window === "undefined") return null;
  const match = /^\/rooms\/([^/?#]+)/u.exec(window.location.pathname);
  if (!match?.[1]) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

function legacyWorkStateForLane(lane: WorkstreamLane): AssistantStatusRow["workState"] {
  if (lane.workState === "review") return "needs_review";
  if (lane.workState === "blocked") return "blocked";
  return "working";
}

function statusRowForLane(lane: WorkstreamLane, rows: readonly AssistantStatusRow[]): AssistantStatusRow {
  const existing = rows.find((row) => row.seatId === lane.seatId);
  if (existing) return existing;
  return {
    seatId: lane.seatId,
    label: lane.seatName,
    workState: legacyWorkStateForLane(lane),
    updatedAt: lane.updatedAt,
  };
}

function snapshotContent(element: Element): string {
  const content = element.querySelector(".wb-message__content");
  if (!(content instanceof HTMLElement)) return "";
  const clone = content.cloneNode(true);
  if (!(clone instanceof HTMLElement)) return "";
  clone.querySelectorAll("header, .wb-quote, .ui-tag, button").forEach((node) => node.remove());
  return (clone.textContent ?? "").replace(/\s+/gu, " ").trim();
}

function renderedAssistantSnapshots(doc: Document): RenderedMessageSnapshot[] {
  const snapshots: RenderedMessageSnapshot[] = [];
  let currentSender = "";
  for (const element of doc.querySelectorAll(".wb-message[data-message-id]")) {
    const headerName = element.querySelector("header strong")?.textContent?.trim();
    if (headerName) currentSender = headerName;
    const actor = element.classList.contains("wb-message--cloud") ? "cloud" as const
      : element.classList.contains("wb-message--local") ? "local" as const
      : null;
    if (!actor) continue;
    const id = element instanceof HTMLElement ? element.dataset.messageId ?? "" : "";
    const content = snapshotContent(element);
    if (!id || !currentSender || !content) continue;
    snapshots.push({
      id,
      room_id: "rendered-local-room",
      sender_id: currentSender,
      sender_type: "agent",
      sender_name: currentSender,
      content,
      msg_type: "text",
      created_at: element.querySelector("time[datetime]")?.getAttribute("datetime") ?? "",
      actor,
    });
  }
  return snapshots;
}

export function useAssistantActivityRows(rows: readonly AssistantStatusRow[]): {
  rows: AssistantStatusRow[];
  summariesLocked: boolean;
} {
  const [revision, setRevision] = useState(0);

  useLayoutEffect(() => {
    if (typeof document === "undefined") return undefined;
    const update = () => setRevision((current) => current + 1);
    const timer = window.setTimeout(update, 0);
    if (typeof MutationObserver === "undefined") return () => window.clearTimeout(timer);
    const observer = new MutationObserver(update);
    const targets = [
      document.querySelector(".wb-stream__inner"),
      document.querySelector(".wb-room-head-wrap"),
    ].filter((target): target is Element => Boolean(target));
    for (const target of targets) {
      observer.observe(target, { childList: true, subtree: true, characterData: true });
    }
    return () => {
      window.clearTimeout(timer);
      observer.disconnect();
    };
  }, []);

  return useMemo(() => {
    if (typeof document === "undefined") return { rows: [...rows], summariesLocked: false };
    if (encryptedSummariesLocked(document)) {
      return { rows: rows.map((row) => ({ ...row, activity: undefined })), summariesLocked: true };
    }
    const activities = latestAssistantActivities(renderedAssistantSnapshots(document));
    return { rows: assistantRowsWithActivity(rows, activities), summariesLocked: false };
  }, [rows, revision]);
}

export function AssistantStatusStrip({ rows, onSelect, onStalledAction }: {
  rows: readonly AssistantStatusRow[];
  onSelect: (row: AssistantStatusRow) => void;
  onStalledAction?: (lane: WorkstreamLane, action: "continue" | "retry" | "switch" | "answer" | "later") => void;
}) {
  const activity = useAssistantActivityRows(rows);
  const access = useWorkstreamAccess();
  const roomId = roomIdFromLocation();
  const workstreams = useRoomWorkstreams(roomId, access.levelOneOpen || access.unlocked, access.levelOneOpen);
  const lanes = rhythmStripLanes(workstreams.workstreams);

  if (lanes.length > 0) {
    const openLane = (lane: WorkstreamLane) => {
      onSelect(statusRowForLane(lane, activity.rows));
      if (!roomId || lane.workState !== "review" || !lane.artifactRef) return;
      const artifact = lane.artifactRef;
      window.setTimeout(() => {
        if (artifact.kind === "checklist_item") focusRoomChecklistItem(roomId, artifact.id);
        else if (artifact.kind === "encrypted_attachment") focusRoomEncryptedAttachment(roomId, artifact.id);
      }, 0);
    };
    const askLane = (lane: WorkstreamLane) => {
      if (roomId) writeToRoomComposer(roomId, buildMidTaskSteeringDraft({ assistantName: lane.seatName }));
    };
    return <AssistantWorkstream lanes={lanes} onOpenLane={openLane} onAskLane={askLane} onStalledAction={onStalledAction} />;
  }
  if (activity.rows.length === 0) return null;
  const visible = activity.rows.slice(0, 2);
  const overflow = activity.rows.length - visible.length;
  const breadcrumbSummary = buildLivingBreadcrumbs(
    activity.rows.map((row) => ({
      seatId: row.seatId,
      seatName: row.label,
      workState: row.workState,
      stepSummary: assistantActivitySummaryText(row, activity.summariesLocked),
      updatedAt: activity.summariesLocked ? null : (row.activity?.createdAt ?? row.updatedAt),
    })),
    { locked: activity.summariesLocked, maxVisible: 2 },
  );
  const breadcrumbBySeat = new Map(breadcrumbSummary.visible.map((item) => [item.seatId, item]));

  return <div className="wb-assistant-strip" aria-label="助手状态" data-steering-headline={breadcrumbSummary.headline}>
    {visible.map((row) => {
      const stateLabel = assistantWorkStateLabel[row.workState];
      const actionLabel = assistantWorkStateActionLabel[row.workState];
      const summary = sanitizePresenceText(assistantActivitySummaryText(row, activity.summariesLocked), "", 96);
      const safeName = sanitizePresenceText(row.label, "未命名助手", 48);
      const crumb = breadcrumbBySeat.get(row.seatId);
      const rowAria = crumb
        ? `${steeringAriaLabel(crumb)}，${actionLabel}`
        : `${safeName} ${stateLabel}，${summary}，${actionLabel}`;
      const elapsedSuffix = !activity.summariesLocked && crumb?.elapsedLabel ? ` · ${crumb.elapsedLabel}` : "";
      return <button key={row.seatId} type="button"
        className={`pd-logrow wb-assistant-strip__row wb-assistant-strip__row--${row.workState}`}
        data-assistant-seat-id={row.seatId}
        title={crumb?.actionHint ?? actionLabel}
        aria-label={rowAria}
        onClick={() => onSelect(row)}>
        <StatusDot kind={row.workState === "working" ? "working" : row.workState === "needs_review" ? "done" : "attention"} />
        <span className="wb-assistant-strip__name">{safeName}</span>
        <span className="wb-assistant-strip__state">
          {row.workState === "working" ? <>
            <span className="sr-only">{stateLabel}</span>
            <span aria-hidden="true"><TextShimmer text={stateLabel} active /></span>
          </> : stateLabel}
        </span>
        <span className="wb-assistant-strip__summary">{summary}{elapsedSuffix}</span>
      </button>;
    })}
    {overflow > 0 && <button type="button" className="wb-assistant-strip__more"
      aria-label={`还有 ${overflow} 位助手，打开现在概览`}
      onClick={() => onSelect(activity.rows[visible.length] ?? activity.rows[0])}>
      还有 {overflow} 位
    </button>}
  </div>;
}
