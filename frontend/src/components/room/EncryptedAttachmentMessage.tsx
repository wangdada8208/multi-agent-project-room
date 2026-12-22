import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight, FileImage, FileText, GitCompareArrows, LockKeyhole, Paperclip } from "lucide-react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { formatAttachmentMetaLine } from "../../lib/domain/messageStreamPresence";
import { buildAttachmentSummaryCard } from "../../domain/roomWorkstreamAndAttachmentUx";
import {
  encryptedAttachmentForMessage,
  parseEncryptedAttachmentMessage,
  type XmtpAttachmentTransfer,
} from "../../lib/xmtp/attachmentMessages";
import { addItemToActiveRoomChecklist } from "../../hooks/room/useRoomChecklist";
import { EncryptedAttachmentPreview } from "./EncryptedAttachmentPreview";
import type { CodeChangeRequestContext } from "./CodeChangeReview";
import type { AttachmentChecklistDraft } from "../../lib/domain/attachmentReview";
import { focusRoomChecklistItem } from "./roomChecklistFocus";
import { writeToRoomComposer } from "./roomComposerWrite";
import { ROOM_ATTACHMENT_FOCUS_EVENT } from "./roomAttachmentFocus";
import "./EncryptedAttachmentMessage.css";

function attachmentTypeLabel(attachment: XmtpAttachmentTransfer): string {
  const fileName = attachment.fileName.toLowerCase();
  const mimeType = attachment.mimeType.toLowerCase();
  if (fileName.endsWith(".diff") || fileName.endsWith(".patch")) return "代码变更";
  if (mimeType.startsWith("image/")) return "图片";
  if (mimeType === "application/pdf" || fileName.endsWith(".pdf")) return "PDF 文档";
  if (mimeType.startsWith("text/") || /\.(?:md|txt|json|csv|log)$/u.test(fileName)) return "文档";
  return "附件";
}

function AttachmentIcon({ attachment }: { attachment: XmtpAttachmentTransfer }) {
  const label = attachmentTypeLabel(attachment);
  if (label === "代码变更") return <GitCompareArrows size={19} strokeWidth={1.9} aria-hidden />;
  if (label === "图片") return <FileImage size={19} strokeWidth={1.9} aria-hidden />;
  if (label === "附件") return <Paperclip size={19} strokeWidth={1.9} aria-hidden />;
  return <FileText size={19} strokeWidth={1.9} aria-hidden />;
}

export function resolveAttachment(message: DisplayMessage): XmtpAttachmentTransfer | null {
  const stored = encryptedAttachmentForMessage(message.id);
  if (stored) return stored;
  const parsed = parseEncryptedAttachmentMessage(message.content);
  return parsed.kind === "attachment" ? parsed.message.attachment : null;
}

export function EncryptedAttachmentMessage({ message, senderLabel, inFileList = false }: {
  message: DisplayMessage;
  senderLabel: string;
  inFileList?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const attachment = useMemo(() => resolveAttachment(message), [message]);

  useEffect(() => {
    if (!attachment || inFileList) return undefined;
    const onFocus = (event: Event) => {
      const detail = (event as CustomEvent<{ roomId?: string; attachmentId?: string }>).detail;
      if (detail?.roomId !== message.room_id || detail.attachmentId !== attachment.id) return;
      rootRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
      setOpen(true);
    };
    window.addEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onFocus);
    return () => window.removeEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onFocus);
  }, [attachment, inFileList, message.room_id]);

  if (!attachment) return null;
  const meta = formatAttachmentMetaLine({
    fileName: attachment.fileName,
    mimeType: attachment.mimeType,
    byteSize: attachment.byteSize,
  });
  const summary = buildAttachmentSummaryCard({
    fileName: attachment.fileName,
    mimeType: attachment.mimeType,
    byteSize: attachment.byteSize,
  });

  const openPreview = () => setOpen(true);
  const addToChecklist = (draft: AttachmentChecklistDraft) => {
    const result = addItemToActiveRoomChecklist(message.room_id, draft, { dedupeKey: attachment.id });
    if (!result) return false;
    return {
      state: result.kind,
      openChecklist: () => {
        setOpen(false);
        window.setTimeout(() => focusRoomChecklistItem(message.room_id, result.item.id), 0);
      },
    };
  };
  const requestChanges = (context: CodeChangeRequestContext) => {
    writeToRoomComposer(message.room_id, context.draftMessage);
    return true;
  };

  return (
    <div ref={rootRef} className="encrypted-attachment-message">
      <button
        type="button"
        className="encrypted-attachment-message__card"
        data-category={summary.category.category}
        data-preview-mode={summary.preview.mode}
        aria-label={`打开附件 ${attachment.fileName}`}
        title={attachment.fileName}
        onClick={openPreview}
        onKeyDown={(event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          openPreview();
        }}
      >
        <span className={`encrypted-attachment-message__icon encrypted-attachment-message__icon--${meta.kind}`}>
          <AttachmentIcon attachment={attachment} />
        </span>
        <span className="encrypted-attachment-message__copy">
          <span className="encrypted-attachment-message__meta">{attachmentTypeLabel(attachment)} · {meta.sizeLabel}</span>
          <strong>{attachment.fileName}</strong>
          <small className="encrypted-attachment-message__secure">
            <LockKeyhole size={12} strokeWidth={2.1} aria-hidden />
            <span>{meta.cardTrustLabel}</span>
          </small>
          {meta.chunkHint && (
            <small className="encrypted-attachment-message__chunk-hint">{meta.chunkHint}</small>
          )}
        </span>
        <ChevronRight size={17} strokeWidth={2} aria-hidden />
      </button>
      <EncryptedAttachmentPreview
        open={open}
        onOpenChange={setOpen}
        envelope={attachment.envelope}
        attachmentKey={attachment.key}
        senderLabel={senderLabel}
        onAddToChecklist={addToChecklist}
        onRequestChanges={requestChanges}
        requestSuccessLabel="已在输入框写好，可以补充后发送。"
      />
    </div>
  );
}
