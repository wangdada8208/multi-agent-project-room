import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { CheckCircle2, ChevronRight, Gavel, LockKeyhole, MessageCircle, TriangleAlert } from "lucide-react";
import { selectVisibleMobileCommands } from "../../lib/domain/messageStreamPresence";
import { mobileCommandStatusLabel, mobileCommandTone } from "../../lib/domain/mobileDeckHeaderLayout";
import "./MobileCommandDeck.css";

export type MobileCommandKind = "unlock" | "decide" | "review" | "blocked" | "reply";

const COMPLETE_EVENT = "parlor:complete-mobile-command";

export function completeMobileCommandDeckAction(id: string) {
  window.dispatchEvent(new CustomEvent(COMPLETE_EVENT, { detail: id }));
}

export interface MobileCommandDeckSecondaryAction {
  label: string;
  ariaLabel?: string;
  onPress: () => void;
}

export interface MobileCommandDeckAction {
  id: string;
  kind: MobileCommandKind;
  label: string;
  hint?: string;
  onPress: () => void;
  secondary?: MobileCommandDeckSecondaryAction;
}

function actionIcon(kind: MobileCommandKind): ReactNode {
  const props = { size: 18, strokeWidth: 2.1, "aria-hidden": true } as const;
  if (kind === "unlock") return <LockKeyhole {...props} />;
  if (kind === "decide") return <Gavel {...props} />;
  if (kind === "review") return <CheckCircle2 {...props} />;
  if (kind === "blocked") return <TriangleAlert {...props} />;
  return <MessageCircle {...props} />;
}

function activate(event: MouseEvent<HTMLButtonElement>, onPress: () => void) {
  event.preventDefault();
  event.stopPropagation();
  onPress();
}

export function MobileCommandDeck({ actions }: { actions: readonly MobileCommandDeckAction[] }) {
  const [deferredIds, setDeferredIds] = useState<readonly string[]>([]);
  const [completedIds, setCompletedIds] = useState<readonly string[]>([]);

  useEffect(() => {
    const completionTimers = new Set<ReturnType<typeof window.setTimeout>>();
    function complete(event: Event) {
      const id = (event as CustomEvent<string>).detail;
      if (typeof id !== "string" || !id) return;
      setCompletedIds((current) => current.includes(id) ? current : [...current, id]);
      const timer = window.setTimeout(() => {
        completionTimers.delete(timer);
        setCompletedIds((current) => current.filter((item) => item !== id));
      }, 2500);
      completionTimers.add(timer);
    }
    window.addEventListener(COMPLETE_EVENT, complete);
    return () => {
      window.removeEventListener(COMPLETE_EVENT, complete);
      for (const timer of completionTimers) window.clearTimeout(timer);
      completionTimers.clear();
    };
  }, []);

  const uniqueActions = selectVisibleMobileCommands(actions, [], []).visible;
  const visibleActions = actions.filter((action) => !completedIds.includes(action.id));
  const actionIds = new Set(visibleActions.map((action) => action.id));
  const deferred = new Set(deferredIds.filter((id) => actionIds.has(id)));
  const firstOpen = visibleActions.find((action) => !deferred.has(action.id));
  const completedCycle = visibleActions.length > 0 && !firstOpen;

  useEffect(() => {
    if (completedCycle) setDeferredIds((current) => current.length === 0 ? current : []);
  }, [completedCycle, visibleActions]);

  if (visibleActions.length === 0) return null;

  const active = firstOpen ?? visibleActions[0];
  const uniqueVisible = uniqueActions.filter((action) => !completedIds.includes(action.id));
  const total = uniqueVisible.length;
  const queued = total > 1;
  const remaining = total - 1;
  const hasFooter = Boolean(active.secondary) || queued;
  const tone = mobileCommandTone(active.kind);
  const statusLabel = mobileCommandStatusLabel(active.kind);
  const labelParts = [active.label, active.hint, queued ? `还有 ${remaining} 件待处理` : undefined]
    .filter((part): part is string => Boolean(part));

  function showNext() {
    setDeferredIds((current) => {
      const next = new Set(current.filter((id) => actionIds.has(id)));
      if (!firstOpen) next.clear();
      next.add(active.id);
      return next.size >= total ? [] : [...next];
    });
  }

  return <div className={`wb-mobile-command-deck${hasFooter ? " wb-mobile-command-deck--with-footer" : ""}`}
    data-action={active.kind} role="region" aria-label="房间待办操作">
    <div className="wb-mobile-command-deck__content" key={active.id}>
      {tone !== "neutral" && <div className={`wb-mobile-command-deck__meta wb-mobile-command-deck__meta--${tone}`} aria-hidden="true">
        <span className="wb-mobile-command-deck__dot" />
        <span>{statusLabel}</span>
      </div>}
      <button type="button" className="wb-mobile-command-deck__button" onClick={(event) => activate(event, active.onPress)}
        aria-label={labelParts.join("，")}>
        <span className="wb-mobile-command-deck__icon">{actionIcon(active.kind)}</span>
        <span className="wb-mobile-command-deck__copy">
          <strong>{active.label}</strong>
          {active.hint && <small>{active.hint}</small>}
        </span>
        {queued && <span className="wb-mobile-command-deck__count" aria-hidden="true">还有 {remaining} 件</span>}
      </button>
      {hasFooter && <div className="wb-mobile-command-deck__footer">
        {active.secondary && <button type="button" className="wb-mobile-command-deck__secondary"
          aria-label={active.secondary.ariaLabel ?? active.secondary.label}
          onClick={(event) => activate(event, active.secondary?.onPress ?? (() => {}))}>
          {active.secondary.label}
        </button>}
        {queued && <button type="button" className="wb-mobile-command-deck__next"
          aria-label={`查看下一条事项。还有 ${remaining} 件待处理`}
          onClick={(event) => activate(event, showNext)}>
          下一条
          <ChevronRight size={16} strokeWidth={2.1} aria-hidden="true" />
        </button>}
      </div>}
    </div>
  </div>;
}
