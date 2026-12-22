import { useCallback, useEffect, useRef, type RefObject } from "react";
import { AtSign } from "lucide-react";
import { scrollComposerOptionIntoView } from "./composerMenuScroll";
import { composerMenuHint } from "./composerMenuKeys";
import type { MentionCandidate } from "../../lib/domain/mentions";
import type { RecipientRef } from "../../lib/domain/composerCommands";
import { Avatar } from "../ui/Avatar";
import { renderBodyPortal, useAnchoredOverlay } from "./roomOverlayPortal";

const groups = [
  { label: "快捷", matches: (item: MentionCandidate) => item.actor === "shortcut" },
  { label: "助手", matches: (item: MentionCandidate) => item.actor === "cloud" || item.actor === "local" },
  { label: "成员", matches: (item: MentionCandidate) => item.actor === "human" },
];

export function groupMentionCandidates(items: readonly MentionCandidate[]) {
  return groups.map(({ label, matches }) => ({ label, items: items.filter(matches) }));
}

export function recipientRefFromMentionCandidate(item: MentionCandidate): RecipientRef {
  return {
    key: item.id,
    label: item.name,
    kind: item.actor === "human" ? "human" : "assistant",
  };
}

export function mentionOptionId(pickerId: string, itemId: string): string {
  return `${pickerId}-${encodeURIComponent(itemId)}`;
}

export type MentionWorkStateMap = ReadonlyMap<string, { workState?: string } | string | undefined>;

export interface MentionBusyHint {
  text: string;
  substitute?: MentionCandidate;
}

function workStateOf(workStates: MentionWorkStateMap | undefined, candidate: MentionCandidate): string | undefined {
  const value = workStates?.get(candidate.id);
  if (!value) return undefined;
  return typeof value === "string" ? value : value.workState;
}

function isBusyWorkState(state: string | undefined): boolean {
  return state === "working" || state === "blocked";
}

function mentionWorkLabel(state: string | undefined): string | null {
  if (state === "idle") return "空闲";
  if (state === "working") return "正在干活";
  if (state === "blocked") return "等你拍板";
  if (state === "needs_review") return "等你验收";
  return null;
}

/**
 * 忙碌助手替补建议（Multica 式）：当前高亮的助手正在干活/卡住了时，
 * 给一句温和提示，并在同房有空闲助手时给出「改找 TA」——只在用户点击时才切换，
 * 绝不自动改派、绝不拦截原本的 Enter 选择。
 */
export function mentionBusyHint(
  active: MentionCandidate | undefined,
  items: readonly MentionCandidate[],
  workStates?: MentionWorkStateMap,
): MentionBusyHint | null {
  if (!active || active.status === "待入群" || active.actor === "shortcut" || active.actor === "human" || active.disabled) return null;
  const state = workStateOf(workStates, active);
  if (!isBusyWorkState(state)) return null;
  const substitute = items.find((item) =>
    item.id !== active.id
    && item.actor !== "shortcut"
    && item.actor !== "human"
    && !item.disabled
    && item.status !== "待入群"
    && !isBusyWorkState(workStateOf(workStates, item)));
  return {
    text: state === "blocked"
      ? `「${active.name}」卡住了，你可以先看看旁边的助手。`
      : `「${active.name}」正在干活，可能会回复慢一点。`,
    ...(substitute ? { substitute } : {}),
  };
}

export function MentionPicker({ id, groups, activeId, onChoose, seatWorkStates, anchorRef }: {
  id: string;
  groups: ReturnType<typeof groupMentionCandidates>;
  activeId?: string;
  onChoose: (item: MentionCandidate) => void;
  seatWorkStates?: MentionWorkStateMap;
  anchorRef?: RefObject<HTMLElement | null>;
}) {
  const shellRef = useRef<HTMLDivElement | null>(null);
  const portaled = Boolean(anchorRef);

  const syncPosition = useCallback((anchor: HTMLElement, overlay: HTMLElement) => {
    const rect = anchor.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) return;
    const gap = window.innerWidth <= 767 ? 6 : 8;
    const bottom = Math.max(8, Math.round(window.innerHeight - rect.top + gap));
    const width = Math.max(200, Math.min(window.innerWidth - 16, Math.round(rect.width)));
    const left = Math.max(8, Math.min(Math.max(8, window.innerWidth - width - 8), Math.round(rect.left)));
    overlay.style.setProperty("--wb-composer-overlay-left", `${left}px`);
    overlay.style.setProperty("--wb-composer-overlay-bottom", `${bottom}px`);
    overlay.style.setProperty("--wb-composer-overlay-width", `${width}px`);
  }, []);

  useAnchoredOverlay(portaled, anchorRef, shellRef, syncPosition);

  useEffect(() => {
    if (!activeId) return;
    const option = document.getElementById(mentionOptionId(id, activeId));
    if (option) scrollComposerOptionIntoView(option);
  }, [activeId, id]);

  const items = groups.flatMap((group) => group.items);
  const busyHint = mentionBusyHint(items.find((item) => item.id === activeId), items, seatWorkStates);
  const substitute = busyHint?.substitute;

  const shell = (
    <div ref={shellRef} className={`composer-command-menu-shell wb-mentions-shell${portaled ? " composer-command-menu-shell--portaled" : ""}`}>
      <div className="wb-mentions composer-menu__options" id={id} role="listbox" aria-label="提及候选">
        {groups.map(({ label, items: group }) =>
          group.length > 0 && (
            <div key={label} role="group" aria-label={label}>
              <div className="composer-menu__group-label" aria-hidden="true">{label}</div>
              {group.map((item) => {
                const isAssistant = item.actor === "local" || item.actor === "cloud";
                const state = workStateOf(seatWorkStates, item);
                const status = item.disabled ? "已暂停" : item.status === "待入群" ? "待入群" : mentionWorkLabel(state) ?? "可呼叫";
                const tone = item.disabled || item.status === "待入群" ? "neutral" : isBusyWorkState(state) || state === "needs_review" ? "attention" : "ready";
                return (
                  <button key={item.id} id={mentionOptionId(id, item.id)} type="button" tabIndex={-1} role="option" className="pd-row"
                    aria-selected={activeId === item.id} disabled={item.disabled}
                    onMouseDown={(event) => event.preventDefault()} onClick={() => onChoose(item)}>
                    {item.actor === "shortcut"
                      ? <span className="composer-command-menu__icon"><AtSign aria-hidden="true" size={17} /></span>
                      : <Avatar actor={item.actor} name={item.name} size="sm" />}
                    <span className="composer-command-menu__copy">
                      <strong>{item.name}{item.actor === "shortcut" ? "助手" : ""}</strong>
                      {isAssistant && <small>{item.actor === "local" ? "本机助手" : "远程助手"}</small>}
                    </span>
                    {isAssistant && <small className={`wb-mentions__status wb-mentions__status--${tone}`}>{status}</small>}
                  </button>
                );
              })}
            </div>
          ),
        )}
      </div>
      {items.length === 0 && <p className="composer-menu__empty" role="status" aria-live="polite">没找到可提及的人或助手</p>}
      {busyHint && (
        <div className="wb-mentions__busy">
          <span role="status">{busyHint.text}</span>
          {substitute && (
            <button type="button" className="wb-mentions__busy-switch"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => onChoose(substitute)}>
              改找 {substitute.name}
            </button>
          )}
        </div>
      )}
      <footer>{composerMenuHint}</footer>
    </div>
  );

  return portaled ? renderBodyPortal(shell) : shell;
}
