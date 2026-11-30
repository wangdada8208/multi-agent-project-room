import { Check, LockKeyhole, ShieldCheck } from "lucide-react";
import { useId } from "react";
import { CopyButton } from "../CopyButton";
import { Button } from "../ui/Button";

type EncryptionReadyState =
  | { ready: true; connecting?: never }
  | { ready: false; connecting?: boolean };

export type EncryptionDetailsProps = EncryptionReadyState & {
  groupId?: string | null;
  address?: string;
  onLock?: () => void;
};

function encryptionStatusLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已端到端加密";
  if (connecting) return "正在连接加密…";
  return "加密未解锁";
}

export function EncryptionDetails({ ready, connecting, groupId, address, onLock }: EncryptionDetailsProps) {
  return <div className="wb-privacy">
    <h4><ShieldCheck size={17} />{encryptionStatusLabel({ ready, connecting })}</h4>
    <ul>
      <li><Check size={14} />只有房间成员可以读取对话。</li>
      <li><Check size={14} />服务器只负责房间和成员管理，看不到聊天正文。</li>
      <li><Check size={14} />新成员要由房主设备确认后才能看到聊天。</li>
    </ul>
    {address && onLock && <div className="wb-privacy__session">
      <span>本机加密身份已解锁</span>
      <Button variant="secondary" size="sm" onClick={onLock}>立即锁定</Button>
    </div>}
    <details><summary>技术详情</summary>
      <dl>
        <dt>协议</dt><dd>XMTP · MLS 群组</dd>
        <dt>群 ID</dt><dd>{groupId || "尚未绑定"}</dd>
        <dt>我的加密身份</dt><dd>{address || "尚未解锁"} {address && <CopyButton text={address} label="复制身份" />}</dd>
        <dt>正文存储</dt><dd>XMTP 网络仅保存密文</dd>
      </dl>
    </details>
  </div>;
}

export function E2eeBadge({ humans, agents, ...details }: EncryptionDetailsProps & { humans: number; agents: number }) {
  const id = useId();
  const label = encryptionStatusLabel(details);
  return <div className="wb-encryption">
    {details.address && details.onLock && <Button
      variant="secondary"
      size="sm"
      aria-label="立即锁定并清除本机解密内容"
      onClick={details.onLock}
    >立即锁定</Button>}
    <button type="button" popoverTarget={id} className="wb-encryption__badge">
      <LockKeyhole size={12} />
      <span className="wb-desktop">{label}</span>
      <span className="wb-mobile">{label}&nbsp; <i>· {humans} 人 · {agents} 个助手</i></span>
    </button>
    <div popover="auto" id={id} role="region" aria-label="加密说明" className="wb-encryption__popover">
      <EncryptionDetails {...details} />
    </div>
  </div>;
}
