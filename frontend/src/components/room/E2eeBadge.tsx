import { Check, LockKeyhole, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  describeEncryptionTrust,
  formatIdentifierSafe,
} from "../../lib/domain/roomHeaderTrust";
import { Button } from "../ui/Button";
import "../ui/surfaces.css";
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

export function encryptionStatusLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已端到端加密";
  if (connecting) return "正在连接加密…";
  return "加密未解锁";
}

export function encryptionShortLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已加密";
  if (connecting) return "连接中";
  return "未解锁";
}

/**
 * Signal 式受众说明（Wave 184C / 194C）：只讲谁能看到，不出现协议名与地址。
 * 连接中/未解锁时如实带上时态，避免把未就绪说成已加密。
 */
export function encryptionAudienceLine({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";
  if (connecting) return "正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";
  return "解锁后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。";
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
      if (key?.startsWith(DRAFT_KEY_PREFIX) && key.split(":revision:")[0].endsWith(suffix)) return true;
    }
  } catch {
    return false;
  }
  return false;
}

function lockToastMessage(address: string | undefined): string {
  const base = "已上锁，同一浏览器中的聊天内容已收起";
  return hasEncryptedDraftForIdentity(address) ? `${base}。草稿已安全保留` : base;
}

export function useTactileLock(onLock: (() => void) | undefined, address: string | undefined) {
  const [sealing, setSealing] = useState(false);
  const sealingRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof window.setTimeout> | null>(null);
  const finishLock = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    document.body.classList.remove(LOCKING_CLASS);
    sealingRef.current = false;
    setSealing(false);
  }, []);

  const beginLock = useCallback(() => {
    if (!onLock || sealingRef.current) return;
    sealingRef.current = true;
    const message = lockToastMessage(address);
    onLock();
    toast(message, "ok");
    if (prefersReducedMotion()) {
      finishLock();
      return;
    }
    setSealing(true);
    document.body.classList.add(LOCKING_CLASS);
    timerRef.current = window.setTimeout(finishLock, LOCK_EXIT_MS);
  }, [address, finishLock, onLock]);

  useEffect(() => () => finishLock(), [finishLock]);

  return { beginLock, sealing };
}

function encryptionTrustTitle({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "这间房已端到端加密";
  if (connecting) return "正在连接加密";
  return "加密还未解锁";
}

function fullIdentifier(value: string | null | undefined, emptyText: string): string {
  return value?.trim() || emptyText;
}

function sessionKeyState({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已在这台设备解锁；只保存在本机加密保管箱";
  if (connecting) return "正在准备；准备好前不会解开聊天";
  return "已收起；重新解锁后才能阅读";
}

export function EncryptionDetails({ ready, connecting, groupId, address, onLock }: EncryptionDetailsProps) {
  const detailsId = useId();
  const [technicalOpen, setTechnicalOpen] = useState(false);
  const state = { ready, connecting } as Pick<EncryptionDetailsProps, "ready" | "connecting">;
  const trust = describeEncryptionTrust(state);
  return <div className="wb-privacy" data-trust-tone={trust.tone} data-trust-state={trust.state}>
    <h4><span className="wb-privacy__lockmark" aria-hidden="true"><ShieldCheck size={16} /></span>{encryptionTrustTitle(state)}</h4>
    <p className="wb-privacy__audience">{encryptionAudienceLine(state)}</p>
    <ul>
      <li><Check size={14} />只有房间里的人能解开，平台看不到聊天内容。</li>
      <li><Check size={14} />图片和文件也会先在这台设备上加锁，再发给房间里的人。</li>
      <li><Check size={14} />新成员或助手进入前，需要房主邀请。</li>
    </ul>
    {address && onLock && <div className="wb-privacy__session">
      <span>此标签页已解锁</span>
      <button type="button" className="wb-privacy__lock-action" title="锁定同一浏览器中的所有标签页" onClick={onLock}>立即锁定</button>
    </div>}
    <div className="wb-privacy__technical">
      <button type="button" className="wb-privacy__tech-toggle" aria-expanded={technicalOpen} aria-controls={detailsId}
        onClick={() => setTechnicalOpen((current) => !current)}>高级：完整标识</button>
      {technicalOpen && <dl id={detailsId}>
        <dt>房间完整标识</dt><dd>{fullIdentifier(groupId, formatIdentifierSafe(null, "尚未生成"))}</dd>
        <dt>这台设备完整标识</dt><dd>{fullIdentifier(address, formatIdentifierSafe(null, "尚未解锁"))}</dd>
        <dt>解锁状态</dt><dd>{sessionKeyState(state)}</dd>
      </dl>}
    </div>
  </div>;
}

export function E2eeBadge({ roomHeader, ...details }: EncryptionDetailsProps & { roomHeader?: boolean }) {
  const id = useId();
  const trust = describeEncryptionTrust(details);
  const label = trust.badgeLabel;
  const shortLabel = trust.shortLabel;
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [open, setOpen] = useState(false);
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

  useEffect(() => {
    if (!open) return undefined;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      setOpen(false);
      rootRef.current?.querySelector<HTMLButtonElement>(".wb-encryption__badge")?.focus();
    };
    const closeOnOutside = (event: Event) => {
      const target = event.target;
      if (target instanceof Node && rootRef.current?.contains(target)) return;
      setOpen(false);
    };
    document.addEventListener("keydown", closeOnEscape);
    document.addEventListener("pointerdown", closeOnOutside, true);
    return () => {
      document.removeEventListener("keydown", closeOnEscape);
      document.removeEventListener("pointerdown", closeOnOutside, true);
    };
  }, [open]);

  const lockDetails = details.onLock ? { ...details, onLock: beginLock } : details;

  return <div className="wb-encryption" ref={rootRef}>
    <Button
      variant="secondary"
      size="sm"
      className={open ? "wb-encryption__badge wb-encryption__badge--open" : "wb-encryption__badge"}
      icon={<LockKeyhole />}
      aria-label={`${label}，点按查看说明`}
      aria-haspopup="dialog"
      aria-expanded={open}
      aria-controls={open ? id : undefined}
      data-state={details.ready ? "ready" : details.connecting ? "connecting" : "locked"}
      onClick={() => setOpen((current) => !current)}
    >
      <span className="wb-encryption__label-full">{roomHeader && details.ready ? "只有房间里的人能看到" : label}</span>
      <span className="wb-encryption__label-short">{shortLabel}</span>
    </Button>
    {open && <div id={id} role="dialog" aria-label="加密说明" className="wb-encryption__popover pd-paper-lift">
      <EncryptionDetails {...lockDetails} />
      {sealing && <span className="sr-only" role="status" aria-live="polite">正在上锁</span>}
    </div>}
  </div>;
}
