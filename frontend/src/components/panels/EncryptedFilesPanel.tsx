import { useId } from "react";
import { LockKeyhole, ShieldCheck } from "lucide-react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { computeEncryptedFilesBadge } from "../../lib/domain/panelShellAndCloudConnect";
import { encryptedFilesTrustCopy } from "../../lib/domain/roomCreationRoutines";
import { EncryptedAttachmentMessage, resolveAttachment } from "../room/EncryptedAttachmentMessage";

export function EncryptedFilesPanel({ roomId, messages }: {
  roomId: string;
  messages: readonly DisplayMessage[];
}) {
  const headingId = useId();
  const files = messages.filter((message) => message.room_id === roomId && resolveAttachment(message));
  const trust = encryptedFilesTrustCopy(files.length);
  const badgeText = computeEncryptedFilesBadge(files.length);

  return (
    <section className="panel-section wb-files wb-files--encrypted" aria-labelledby={headingId}>
      <div className="wb-files__header">
        <div className="wb-files__heading">
          <h3 id={headingId}><LockKeyhole size={16} strokeWidth={1.9} aria-hidden="true" /><span>加密文件</span></h3>
          <span className="wb-files__trust-pill" aria-label={badgeText}><ShieldCheck size={12} strokeWidth={2.2} aria-hidden="true" /><span>{trust.badge}</span></span>
        </div>
      </div>
      <div className="wb-files__trust-banner"><strong>{trust.headline}</strong><p>{trust.detail}</p></div>
      {files.length > 0 ? (
        <ul className="wb-files__list" aria-label="已接收的加密附件">
          {files.map((message) => (
            <li key={message.id}>
              <EncryptedAttachmentMessage message={message} senderLabel={message.sender_name || "房间成员"} inFileList />
            </li>
          ))}
        </ul>
      ) : (
        <div className="wb-files__empty" role="status">
          <strong>还没有收到附件。用聊天输入框旁的回形针分享文件。</strong>
          <span>{trust.detail}</span>
        </div>
      )}
    </section>
  );
}
