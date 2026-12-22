import { Clock3 } from "lucide-react";
import { Drawer } from "./ui/Drawer";
import { Button } from "./ui/Button";
import { normalizePeekSummary } from "../domain/roomWorkstreamAndAttachmentUx";
const PEER_LOCKED_TEXT = "先解锁这把房间锁";
import "./PeekDrawer.css";

export interface PeekItem {
  id: string;
  who: string;
  what: string;
  when: string;
  summary?: string;
  locked?: boolean;
  riskLabel?: string;
}

export function isSpacePeekKey(event: KeyboardEvent, target: EventTarget | null): boolean {
  if (event.key !== " " && event.key !== "Spacebar") return false;
  if (event.isComposing || event.keyCode === 229) return false;
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target.closest("[contenteditable]")) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return false;
  // 焦点在按钮上时 Space 走原生激活，速览不拦截
  if (target.closest("button, a, [role=\"button\"]")) return false;
  return true;
}

/**
 * 速览抽屉 Space peek（P0-4 · Linear）：聚焦行 Space 开抽屉，Esc 经 useRestoreFocus 回原行原滚动。
 * 锁定房只显示「先解锁这把房间锁」，不转圈不泄漏；抽屉内决策走既有 undo 通道（调用方传入）。
 */
export function PeekDrawer({ open, item: rawItem, onClose, onApprove, onReject, onLater }: {
  open: boolean;
  item: PeekItem | null;
  onClose: () => void;
  onApprove?: (item: PeekItem) => void;
  onReject?: (item: PeekItem) => void;
  onLater?: (item: PeekItem) => void;
}) {
  if (!rawItem) return null;
  const view = normalizePeekSummary(rawItem);
  const item: PeekItem = {
    id: rawItem.id,
    who: view.safeWho,
    what: view.safeWhat,
    when: view.safeWhen,
    ...(view.safeSummary ? { summary: view.safeSummary } : {}),
    ...(view.locked ? { locked: true } : rawItem.locked !== undefined ? { locked: false } : {}),
    ...(view.safeRiskLabel ? { riskLabel: view.safeRiskLabel } : {}),
  };
  return (
    <Drawer open={open} onClose={onClose} title="速览" className="wb-peek-drawer">
      <div className="wb-peek" data-locked={String(view.locked)} data-risk-tone={view.riskTone}>
        {item.locked ? (
          <p className="wb-peek__locked" role="status">
            <Clock3 size={16} aria-hidden="true" />
            {PEER_LOCKED_TEXT}
          </p>
        ) : (
          <>
            <dl className="wb-peek__facts">
              <div>
                <dt>谁</dt>
                <dd>{item.who}</dd>
              </div>
              <div>
                <dt>做什么</dt>
                <dd>{item.what}</dd>
              </div>
              <div>
                <dt>何时</dt>
                <dd>{item.when}</dd>
              </div>
              {item.riskLabel ? (
                <div>
                  <dt>风险提示</dt>
                  <dd>{item.riskLabel}</dd>
                </div>
              ) : null}
            </dl>
            {item.summary ? <p className="wb-peek__summary">{item.summary}</p> : null}
            <div className="wb-peek__actions">
              <Button variant="ghost" size="sm" onClick={() => onLater?.(item)}>稍后</Button>
              <Button variant="secondary" size="sm" onClick={() => onReject?.(item)}>拒绝</Button>
              <Button size="sm" onClick={() => onApprove?.(item)}>同意</Button>
            </div>
            <p className="wb-peek__hint">按 Esc 关闭，回到原来那一行。刚点过的决定 5 秒内可以撤销。</p>
          </>
        )}
      </div>
    </Drawer>
  );
}
