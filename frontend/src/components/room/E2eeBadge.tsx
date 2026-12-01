import { Check, LockKeyhole, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Glass } from "glisse";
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

function encryptionShortLabel({ ready, connecting }: Pick<EncryptionDetailsProps, "ready" | "connecting">): string {
  if (ready) return "已加密";
  if (connecting) return "连接中";
  return "未解锁";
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

function identifierPreview(value: string | null | undefined, emptyText: string): string {
  const compact = (value ?? "").replace(/\s+/gu, "");
  if (!compact) return emptyText;
  const chars = [...compact];
  if (chars.length <= 4) return "已生成，完整值不展示";
  return `${chars.slice(0, 4).join("")}…${chars.slice(-4).join("")}`;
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
  return <div className="wb-privacy">
    <h4><ShieldCheck size={17} />{encryptionStatusLabel(state)}</h4>
    <ul>
      <li><Check size={14} />消息与附件均在你的设备上加密后才发出。</li>
      <li><Check size={14} />平台与中转节点看不到聊天内容。</li>
      <li><Check size={14} />只有本房间现有成员与已授权助手能解开。</li>
    </ul>
    {address && onLock && <div className="wb-privacy__session">
      <span>本机加密身份已解锁</span>
      <button type="button" className="wb-privacy__lock-action" onClick={onLock}>立即锁定</button>
    </div>}
    <div className="wb-privacy__technical">
      <button type="button" className="wb-privacy__tech-toggle" aria-expanded={technicalOpen} aria-controls={detailsId}
        onClick={() => setTechnicalOpen((current) => !current)}>
        查看技术细节
      </button>
      {technicalOpen && <dl id={detailsId}>
        <dt>房间加密编号</dt><dd>{identifierPreview(groupId, "尚未生成")}</dd>
        <dt>本机入场身份</dt><dd>{identifierPreview(address, "尚未解锁")}</dd>
        <dt>会话钥匙状态</dt><dd>{sessionKeyState(state)}</dd>
      </dl>}
    </div>
  </div>;
}

export function E2eeBadge(details: EncryptionDetailsProps) {
  const id = useId();
  const label = encryptionStatusLabel(details);
  const shortLabel = encryptionShortLabel(details);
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
      if (event.key !== "Escape") return;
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
      <span className="wb-encryption__label-full">{label}</span>
      <span className="wb-encryption__label-short">{shortLabel}</span>
    </Button>
    {open && <Glass variant="regular" id={id} role="dialog" aria-label="加密说明" className="wb-encryption__popover">
      <EncryptionDetails {...lockDetails} />
      {sealing && <span className="sr-only" role="status">正在上锁</span>}
    </Glass>}
  </div>;
}
