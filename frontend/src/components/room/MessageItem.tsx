import { Bookmark, Check, CheckCircle2, ClipboardCheck, ClipboardPlus, Copy, Info, MoreHorizontal, Pin, Reply, UserMinus, UserPlus, WifiOff, XCircle } from "lucide-react";
import { useEffect, useRef, useState, type ComponentProps } from "react";
import type { MentionCandidate } from "../../lib/domain/mentions";
import { classifySystemDecisionReceipt } from "../../lib/domain/decisionStream";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { formatMessageClockTime, parseMessageTimestamp } from "../../lib/domain/messageReadingFlow";
import type { PendingRequest } from "../../lib/domain/pendingRequests";
import type { AssistantStatusRow, StreamItem } from "../../lib/domain/streamItems";
import { localizeSystemMessageText } from "../../lib/domain/systemMessageText";
import { parseEncryptedAttachmentMessage } from "../../lib/xmtp/attachmentMessages";
import { detectConflicts } from "../ChatMessage";
import { Avatar } from "../ui/Avatar";
import { IconButton } from "../ui/IconButton";
import { Tag } from "../ui/Tag";
import { AssistantMessageBody } from "./AssistantActionCard";
import { AssistantStatusStrip } from "./AssistantStatusStrip";
import { ConclusionCard } from "./ConclusionCard";
import { InlineDecisionCard } from "./InlineDecisionCard";
import { StreamMarkdown } from "./StreamMarkdown";
import { EncryptedAttachmentMessage } from "./EncryptedAttachmentMessage";
import { useCopyFeedback } from "./useCopyFeedback";
import { stripRoomJargon, truncatePinnedSummaryText } from "../../domain/roomStreamAndCreationUx";
import "./MessageStream.css";

export interface MessageSearchHighlight {
  messageId: string;
  query: string;
}

function MessageCopyButton({ text }: { text: string }) {
  const { feedback, copy } = useCopyFeedback(text, 1500);
  const copied = feedback === "copied";

  return (
    <>
      <button type="button" className={`wb-message-copy${copied ? " wb-message-copy--copied" : ""}`}
        aria-label={copied ? "已复制" : feedback === "failed" ? "重试复制消息" : "复制消息"} onClick={() => void copy()}>
        {copied ? <Check size={13} strokeWidth={2.2} /> : <Copy size={13} strokeWidth={1.9} />}
        <span>{copied ? "已复制" : feedback === "failed" ? "重试复制" : "复制"}</span>
      </button>
      <span className="sr-only" role="status">{copied ? "消息已复制" : feedback === "failed" ? "没能复制，请重试" : ""}</span>
    </>
  );
}

function systemMessageIcon(text: string) {
  if (text.includes("加入了房间")) return UserPlus;
  if (text.includes("离开了房间")) return UserMinus;
  if (text.includes("连接出现异常")) return WifiOff;
  if (text.includes("审批请求")) return ClipboardCheck;
  if (text.includes("审批已批准")) return CheckCircle2;
  if (text.includes("审批已拒绝")) return XCircle;
  return Info;
}

function isInteractiveTarget(target: EventTarget | null) {
  return target instanceof Element && Boolean(target.closest("a,button,input,textarea,select,summary,[role=\"button\"]"));
}

function plainSourceSubtitle(sourceSubtitle: string) {
  return stripRoomJargon(sourceSubtitle
    .replaceAll("云端 Agent", "云端助手")
    .replaceAll("电脑端 Agent", "电脑端助手"));
}

function readableMessageBody(content: string): { text: string; isAttachment: boolean } {
  const parsed = parseEncryptedAttachmentMessage(content);
  if (parsed.kind === "attachment") return { text: parsed.message.text, isAttachment: true };
  if (parsed.kind === "invalid") return { text: "【无法打开的附件】", isAttachment: true };
  return { text: content, isAttachment: false };
}

export function MessageItem({ message, replyTo, owner, candidates, onReply, onPrefill, onAddToChecklist, onPin, onLater, pinned = false, continued = false, nextContinued = false, searchHighlightQuery, liveArrival = false }: {
  message: DisplayMessage;
  replyTo?: DisplayMessage;
  owner?: boolean;
  candidates?: readonly MentionCandidate[];
  onReply?: (message: DisplayMessage) => void;
  onPrefill?: (text: string) => void;
  onAddToChecklist?: (message: DisplayMessage) => void;
  onPin?: (message: DisplayMessage) => void;
  onLater?: (message: DisplayMessage, dueAt: number) => void;
  pinned?: boolean;
  continued?: boolean;
  nextContinued?: boolean;
  searchHighlightQuery?: string;
  liveArrival?: boolean;
}) {
  const [menu, setMenu] = useState(false);
  const [laterOpen, setLaterOpen] = useState(false);
  const hold = useRef<number | undefined>(undefined);
  const touchStart = useRef<{ x: number; y: number } | null>(null);
  const finishHold = () => window.clearTimeout(hold.current);
  useEffect(() => () => window.clearTimeout(hold.current), []);
  const timestampMs = parseMessageTimestamp(message.created_at);
  const time = timestampMs !== null ? formatMessageClockTime(timestampMs) : "";
  const fullTime = timestampMs !== null
    ? new Date(timestampMs).toLocaleString("zh-CN", { hour: "2-digit", minute: "2-digit", month: "short", day: "numeric" })
    : "";
  if (message.msg_type === "system") {
    const text = localizeSystemMessageText(message.content);
    const SystemIcon = systemMessageIcon(text);
    const receipt = classifySystemDecisionReceipt(text);
    return (
      <div className={receipt ? `wb-system wb-system--receipt wb-system--receipt-${receipt.kind}` : "wb-system"} data-message-id={message.id} data-receipt-kind={receipt?.kind}>
        <SystemIcon size={13} strokeWidth={1.9} aria-hidden />
        {receipt && <span className={`wb-system__badge wb-system__badge--${receipt.kind}`}>{receipt.label}</span>}
        <span className="wb-system__text">{text}</span>
        <time dateTime={message.created_at} title={fullTime}>{time}</time>
      </div>
    );
  }
  const name = message.sender_name || message.sender_id.slice(0, 8);
  const body = readableMessageBody(message.content);
  const conclusion = message.msg_type === "consensus" || message.msg_type === "report"
    || (message.sender_type === "agent" && /^\s*\[CONSENSUS\]/iu.test(body.text));
  const conflicts = conclusion ? [] : detectConflicts(body.text);
  const replyBody = replyTo ? readableMessageBody(replyTo.content) : null;
  const replyExcerpt = replyBody ? (truncatePinnedSummaryText(replyBody.text, 60) || "加密附件") : "";

  return (
    <article className={`wb-message wb-message--${message.actor}${continued ? " wb-message--continued" : ""}${nextContinued ? " wb-message--group-next" : ""}${menu ? " wb-message--actions-open" : ""}`}
      data-message-id={message.id}
      onContextMenu={(event) => { event.preventDefault(); setMenu(true); }}
      onPointerDown={(event) => {
        if (event.pointerType !== "touch") return;
        touchStart.current = { x: event.clientX, y: event.clientY };
        hold.current = window.setTimeout(() => setMenu(true), 500);
      }} onPointerMove={finishHold} onPointerUp={(event) => {
        finishHold();
        if (event.pointerType !== "touch" || !touchStart.current) return;
        const moved = Math.hypot(event.clientX - touchStart.current.x, event.clientY - touchStart.current.y);
        touchStart.current = null;
        if (moved < 12 && !isInteractiveTarget(event.target)) setMenu(true);
      }} onPointerCancel={() => { finishHold(); touchStart.current = null; }}
      onPointerLeave={() => { finishHold(); touchStart.current = null; }}>
      {continued
        ? <time className="wb-message__cont-time" dateTime={message.created_at} title={fullTime}>{time}</time>
        : <Avatar actor={message.actor} name={name} size="sm" />}
      <div className="wb-message__content">
        {continued ? <span className="sr-only">{name}</span> : (
          <header>
            <strong>{name}</strong>
            {(message.actor === "cloud" || message.actor === "local") && <Tag tone={message.actor}>{plainSourceSubtitle(message.sourceSubtitle)}</Tag>}
            {message.actor === "me" && owner && <Tag tone="owner">房主</Tag>}
            <time dateTime={message.created_at} title={fullTime}>{time}</time>
          </header>
        )}
        {message.replyToId && <div className="wb-quote">↩ 回复 {replyTo ? `${replyTo.sender_name || "一条消息"}：${replyExcerpt}` : "一条消息"}</div>}
        {conclusion
          ? <ConclusionCard content={body.text} author={name} candidates={candidates} onPrefill={onPrefill} liveArrival={liveArrival} />
          : (!body.isAttachment || body.text.trim()) && (message.actor === "cloud" || message.actor === "local"
            ? <AssistantMessageBody text={body.text} renderMarkdown={(md) => <StreamMarkdown text={md} candidates={candidates} highlightQuery={searchHighlightQuery} />} />
            : <StreamMarkdown text={body.text} candidates={candidates} highlightQuery={searchHighlightQuery} />)}
        <EncryptedAttachmentMessage message={message} senderLabel={name} />
        {conflicts.length > 0 && <Tag tone="warn">显式分歧标记</Tag>}
      </div>
      <div className={`wb-message__actions${menu ? " wb-message__actions--open" : ""}`}>
        {onAddToChecklist && <IconButton label="记为待办" size="sm" onClick={() => { onAddToChecklist(message); setMenu(false); }}><ClipboardPlus size={14} /></IconButton>}
        {onPin && <IconButton label={pinned ? "已钉在房顶（只对我）" : "钉到房顶（只对我）"} size="sm" pressed={pinned} onClick={() => { onPin(message); setMenu(false); }}><Pin size={14} /></IconButton>}
        {onLater && <IconButton label="稍后再看" size="sm" onClick={() => setLaterOpen((open) => !open)}><Bookmark size={14} /></IconButton>}
        {onReply && <IconButton label="回复此消息" size="sm" onClick={() => { onReply(message); setMenu(false); }}><Reply size={14} /></IconButton>}
        <MessageCopyButton text={body.text || (body.isAttachment ? "加密附件" : message.content)} />
        <IconButton label={menu ? "关闭消息操作" : "保持消息操作打开"} pressed={menu} size="sm" onClick={() => setMenu(!menu)}><MoreHorizontal size={15} /></IconButton>
      </div>
      {laterOpen && onLater && (
        <div className="wb-message-later" role="group" aria-label="稍后再看时间">
          {[
            { label: "30 分钟后", due: () => Date.now() + 30 * 60 * 1000 },
            { label: "今晚", due: () => { const d = new Date(); d.setHours(21, 0, 0, 0); if (d.getTime() <= Date.now()) d.setDate(d.getDate() + 1); return d.getTime(); } },
            { label: "明天早上", due: () => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); return d.getTime(); } },
          ].map((option) => (
            <button key={option.label} type="button" className="wb-message-later__btn" onClick={() => { onLater(message, option.due()); setLaterOpen(false); setMenu(false); }}>
              {option.label}
            </button>
          ))}
          <button type="button" className="wb-message-later__btn" onClick={() => { onLater(message, Date.now() + 24 * 60 * 60 * 1000); setLaterOpen(false); setMenu(false); }}>
            收藏给我自己
          </button>
        </div>
      )}
    </article>
  );
}

export interface StreamItemDecisionActions {
  busy: boolean;
  encrypted: boolean;
  error?: string;
  onDecide: (request: PendingRequest, allow: boolean) => void;
}

type MessageActionProps = Omit<ComponentProps<typeof MessageItem>, "message" | "replyTo" | "continued" | "nextContinued" | "searchHighlightQuery" | "liveArrival">;

export function StreamItemView({ item, continued, nextContinued, replyTo, decisionActions, onAssistantStatusSelect, searchHighlight, liveArrival = false, ...messageActions }: MessageActionProps & {
  item: StreamItem;
  continued: boolean;
  nextContinued?: boolean;
  replyTo?: DisplayMessage;
  decisionActions?: StreamItemDecisionActions;
  onAssistantStatusSelect?: (row: AssistantStatusRow) => void;
  searchHighlight?: MessageSearchHighlight;
  liveArrival?: boolean;
}) {
  if (item.type === "message") {
    return <MessageItem message={item.message} continued={continued} nextContinued={nextContinued} replyTo={replyTo}
      searchHighlightQuery={searchHighlight?.messageId === item.message.id ? searchHighlight.query : undefined}
      liveArrival={liveArrival} {...messageActions} />;
  }
  if (item.type === "decision") {
    return <InlineDecisionCard request={item.request} canDecide={item.canDecide} syncingName={item.syncingName}
      busy={decisionActions?.busy ?? false} encrypted={decisionActions?.encrypted ?? false}
      error={decisionActions?.error ?? ""} onDecide={decisionActions?.onDecide ?? (() => {})} />;
  }
  return <AssistantStatusStrip rows={item.rows} onSelect={onAssistantStatusSelect ?? (() => {})} />;
}
