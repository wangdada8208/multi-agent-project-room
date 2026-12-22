import type { ReactNode } from "react";
import {
  LOG_ROW_STATE_LABELS,
  resolveLogRowAriaLive,
  type LogRowKind,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import { Collapsible } from "./base/Collapsible";
import { TextShimmer } from "./TextShimmer";
import "./LogRow.css";

export type LogRowState = LogRowKind;

export interface LogRowProps {
  state: LogRowState;
  title: string;
  subtitle?: string;
  icon?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  className?: string;
}

function StateIcon({ state }: { state: LogRowState }) {
  if (state === "running") {
    return (
      <svg className="pd-logrow__loader" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true" focusable="false">
        <path d="M21 12a9 9 0 1 1-2.6-6.4" />
      </svg>
    );
  }
  if (state === "done") {
    return (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
        <path d="M20 6.5 9.5 17 4 11.5" />
      </svg>
    );
  }
  if (state === "failed") {
    return (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true" focusable="false">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    );
  }
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="8.5" />
    </svg>
  );
}

export function LogRow({ state, title, subtitle, icon, actions, children, defaultOpen, open, onOpenChange, className = "" }: LogRowProps) {
  const stateLabel = LOG_ROW_STATE_LABELS[state];
  const ariaLive = resolveLogRowAriaLive(state);
  const head = (
    <span className="pd-logrow__head">
      <span className="pd-logrow__icon" role="img" aria-label={stateLabel}>{icon ?? <StateIcon state={state} />}</span>
      {state === "running" ? (
        <TextShimmer text={title} active />
      ) : (
        <span className="pd-logrow__title">{title}</span>
      )}
      {subtitle ? <span className="pd-logrow__subtitle">{subtitle}</span> : null}
    </span>
  );
  return (
    <div
      className={`pd-logrow ${className}`}
      data-state={state}
      data-state-label={stateLabel}
      aria-live={ariaLive === "off" ? undefined : ariaLive}
    >
      <div className="pd-logrow__row">
        {children ? (
          <Collapsible className="pd-logrow__collapsible" trigger={head} defaultOpen={defaultOpen} open={open} onOpenChange={onOpenChange}>
            <div className="pd-logrow__body">
              <div className="pd-logrow__body-inner">{children}</div>
            </div>
          </Collapsible>
        ) : (
          <div className="pd-logrow__collapsible">{head}</div>
        )}
        {actions ? <div className="pd-logrow__actions">{actions}</div> : null}
      </div>
    </div>
  );
}
