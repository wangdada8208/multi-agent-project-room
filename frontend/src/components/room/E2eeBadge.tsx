import { Check, LockKeyhole, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Glass } from "glisse";
import { CopyButton } from "../CopyButton";
import "../ui/glisseCompat";
import { Button } from "../ui/Button";
import { toast } from "../ui/Toast";

type EncryptionReadyState =
  | { ready: true; connecting?: never }
  | { ready: false; connecting?: boolean };

export type EncryptionDetailsProps = EncryptionReadyState & {
  groupId?: string | null;
  address?: string;
  onLock?: () => void;
};

const LOCK_EXIT_MS = 170;
const LOCKING_CLASS = "parlor-room-locking";
const DRAFT_KEY_PREFIX = "mapr-draft-v1:";

function encryptionStatusLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已端到端加密";
  if (connecting) return "正在连接加密…";
  return "加密未解锁";
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function hasEncryptedDraftForIdentity(address: string | undefined): boolean {
  if (!address) return false;
  const suffix = `:${address.toLowerCase()}`;
  try {
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index);
      if (key?.startsWith(DRAFT_KEY_PREFIX) && key.endsWith(suffix)) return true;
    }
  } catch {
    return false;
  }
  return false;
}

function lockToastMessage(address: string | undefined): string {
  const base = "已上锁，这台设备上的聊天内容已收起";
  return hasEncryptedDraftForIdentity(address) ? `${base}。草稿已安全保留` : base;
}

function useTactileLock(onLock: (() => void) | undefined, address: string | undefined) {
  const [sealing, setSealing] = useState(false);
  const sealingRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof window.setTimeout> | null>(null);
  const onLockRef = useRef(onLock);
  const addressRef = useRef(address);

  useEffect(() => {
    onLockRef.current = onLock;
    addressRef.current = address;
  }, [address, onLock]);

  const finishLock = useCallback(() => {
    const wasSealing = sealingRef.current;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    document.body.classList.remove(LOCKING_CLASS);
    sealingRef.current = false;
    setSealing(false);
    if (!wasSealing) return;
    onLockRef.current?.();
    toast(lockToastMessage(addressRef.current), "ok");
  }, []);

  const beginLock = useCallback(() => {
    if (!onLock || sealingRef.current) return;
    sealingRef.current = true;
    setSealing(true);
    if (prefersReducedMotion()) {
      finishLock();
      return;
    }
    document.body.classList.add(LOCKING_CLASS);
    timerRef.current = window.setTimeout(finishLock, LOCK_EXIT_MS);
  }, [finishLock, onLock]);

  useEffect(() => () => finishLock(), [finishLock]);

  return { beginLock, sealing };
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
    <details><summary>本机入场信息</summary>
      <dl>
        <dt>房间编号</dt><dd>{groupId || "尚未绑定"}</dd>
        <dt>我的入场地址</dt><dd>{address || "尚未解锁"} {address && <CopyButton text={address} label="复制身份" />}</dd>
        <dt>正文保存</dt><dd>聊天内容只以加密形式离开这台设备</dd>
      </dl>
    </details>
  </div>;
}

export function E2eeBadge({ humans, agents, ...details }: EncryptionDetailsProps & { humans: number; agents: number }) {
  const id = useId();
  const label = encryptionStatusLabel(details);
  const { beginLock, sealing } = useTactileLock(details.onLock, details.address);
  const beginLockRef = useRef(beginLock);
  const canLockRef = useRef(Boolean(details.onLock));

  useEffect(() => {
    beginLockRef.current = beginLock;
    canLockRef.current = Boolean(details.onLock);
  }, [beginLock, details.onLock]);

  useEffect(() => {
    const listener = (event: Event) => {
      const detail = (event as CustomEvent<unknown>).detail;
      if (!detail || typeof detail !== "object") return;
      if ((detail as { type?: unknown }).type !== "room.lock" || !canLockRef.current) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      beginLockRef.current();
    };
    window.addEventListener("parlor:room-command", listener, true);
    return () => window.removeEventListener("parlor:room-command", listener, true);
  }, []);

  const lockDetails = details.onLock ? { ...details, onLock: beginLock } : details;

  return <div className="wb-encryption">
    {details.address && details.onLock && <Button
      variant="secondary"
      size="sm"
      className={sealing ? "wb-encryption__lock-button wb-encryption__lock-button--sealing" : "wb-encryption__lock-button"}
      aria-label="立即锁定并清除本机解密内容"
      aria-busy={sealing || undefined}
      disabled={sealing}
      onClick={beginLock}
    >{sealing ? "正在上锁" : "立即锁定"}</Button>}
    <span className="wb-encryption__capsule">
      <Glass variant="regular" className="wb-encryption__capsule-glass" aria-hidden />
      <button type="button" popoverTarget={id} className="wb-encryption__badge">
        <LockKeyhole size={13} />
        <span className="wb-desktop">{label}</span>
        <span className="wb-mobile">{label}&nbsp; <i>· {humans} 人 · {agents} 个助手</i></span>
      </button>
    </span>
    <div popover="auto" id={id} role="region" aria-label="加密说明" className="wb-encryption__popover">
      <EncryptionDetails {...lockDetails} />
    </div>
  </div>;
}
