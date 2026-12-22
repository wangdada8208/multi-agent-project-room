import type { ReactNode } from "react";
import {
  resolveEmptyStateRole,
  resolveEmptyStateScene,
  type EmptySceneKind,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./EmptyState.css";

export type EmptyStateScene = EmptySceneKind;

export interface EmptyStateProps {
  scene: EmptyStateScene;
  title: string;
  description?: string;
  action?: ReactNode;
  secondaryAction?: ReactNode;
  compact?: boolean;
  className?: string;
}

function SceneArt({ scene }: { scene: EmptyStateScene }) {
  const common = {
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.5,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
  return (
    <svg className="pd-empty__art" viewBox="0 0 120 84" width="120" height="84" aria-hidden="true" focusable="false" {...common}>
      {scene === "room" ? (
        <>
          <path d="M14 58h92M20 58v-8a10 10 0 0 1 10 10M100 58v-8a10 10 0 0 0-10 10" />
          <path d="M28 58v-14a8 8 0 0 1 8-8h48a8 8 0 0 1 8 8v14" />
          <path d="M44 36h24l4-12h22v24H70l-8 8v-8H44z" />
          <circle className="pd-empty__accent" cx="84" cy="36" r="3.5" stroke="none" />
        </>
      ) : scene === "assistants" ? (
        <>
          <rect x="18" y="16" width="84" height="52" rx="8" />
          <path d="M18 28h84M28 44l10 8-10 8M48 62h18" />
          <circle cx="90" cy="22" r="2" />
          <circle className="pd-empty__accent" cx="96" cy="22" r="2" stroke="none" />
        </>
      ) : (
        <>
          <path d="M22 30a24 24 0 0 1 24-24h28a20 20 0 0 1 20 20v24a20 20 0 0 1-20 20H52L34 84v-14H46" />
          <circle cx="58" cy="38" r="14" />
          <path d="m68 48 12 12" />
        </>
      )}
    </svg>
  );
}

export function EmptyState({ scene, title, description, action, secondaryAction, compact = false, className = "" }: EmptyStateProps) {
  const safeScene = resolveEmptyStateScene(scene);
  const role = resolveEmptyStateRole(safeScene);
  const classes = ["pd-empty", compact ? "pd-empty--compact" : "", className].filter(Boolean).join(" ");
  return (
    <div className={classes} data-scene={safeScene} role={role} aria-live={role === "status" ? "polite" : undefined}>
      <SceneArt scene={safeScene} />
      <h3 className="pd-empty__title">{title}</h3>
      {description ? <p className="pd-empty__description">{description}</p> : null}
      {action || secondaryAction ? (
        <div className="pd-empty__action">
          {action}
          {secondaryAction}
        </div>
      ) : null}
    </div>
  );
}
