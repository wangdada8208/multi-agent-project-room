import { useId } from "react";
import { LockKeyhole } from "lucide-react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { EncryptedAttachmentMessage, resolveAttachment } from "../room/EncryptedAttachmentMessage";

export function EncryptedFilesPanel({ roomId, messages }: {
  roomId: string;
  messages: readonly DisplayMessage[];
}) {
  const headingId = useId();
  const files = messages.filter((message) => message.room_id === roomId && resolveAttachment(message));

  return (
    <section className="panel-section wb-files" aria-labelledby={headingId}>
      <h3 id={headingId}><LockKeyhole size={16} aria-hidden="true" /> 加密文件</h3>
      <p className="wb-files__intro">这里显示这台设备已收到的房间附件。打开附件即可查看或保存原文件。</p>
      {files.length > 0 ? (
        <ul className="wb-files__list">
          {files.map((message) => (
            <li key={message.id}>
              <EncryptedAttachmentMessage message={message} senderLabel={message.sender_name || "房间成员"} inFileList />
            </li>
          ))}
        </ul>
      ) : (
        <p className="wb-files__empty">还没有收到附件。用聊天输入框旁的回形针分享文件。</p>
      )}
    </section>
  );
}
