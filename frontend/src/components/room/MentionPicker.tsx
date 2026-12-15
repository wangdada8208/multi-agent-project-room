import { useEffect } from "react";
import { AtSign } from "lucide-react";
import { scrollComposerOptionIntoView } from "./composerMenuScroll";
import { composerMenuHint } from "./composerMenuKeys";
import type { MentionCandidate } from "../../lib/domain/mentions";
import type { RecipientRef } from "../../lib/domain/composerCommands";
import { Avatar } from "../ui/Avatar";

const groups = [
  { label: "快捷", matches: (item: MentionCandidate) => item.actor === "shortcut" },
  { label: "助手", matches: (item: MentionCandidate) => item.actor === "cloud" || item.actor === "local" },
  { label: "人类", matches: (item: MentionCandidate) => item.actor === "human" },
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
  if (!active || active.actor === "shortcut" || active.actor === "human" || active.disabled) return null;
  const state = workStateOf(workStates, active);
  if (!isBusyWorkState(state)) return null;
  const substitute = items.find((item) =>
    item.id !== active.id
    && item.actor !== "shortcut"
    && item.actor !== "human"
    && !item.disabled
    && !isBusyWorkState(workStateOf(workStates, item)));
  return {
    text: state === "blocked"
      ? `「${active.name}」卡住了，你可以先看看旁边的助手。`
      : `「${active.name}」正在干活，可能会回复慢一点。`,
    ...(substitute ? { substitute } : {}),
  };
}

export function MentionPicker({ id, groups, activeId, onChoose, seatWorkStates }: {
  id: string;
  groups: ReturnType<typeof groupMentionCandidates>;
  activeId?: string;
  onChoose: (item: MentionCandidate) => void;
  seatWorkStates?: MentionWorkStateMap;
}) {
  useEffect(() => {
    if (!activeId) return;
    const option = document.getElementById(mentionOptionId(id, activeId));
    if (option) scrollComposerOptionIntoView(option);
  }, [activeId, id]);

  const items = groups.flatMap((group) => group.items);
  const busyHint = mentionBusyHint(items.find((item) => item.id === activeId), items, seatWorkStates);
  const substitute = busyHint?.substitute;

  return (
    <div className="composer-command-menu-shell wb-mentions-shell">
      <div className="wb-mentions composer-menu__options" id={id} role="listbox" aria-label="提及候选">
        {groups.map(({ label, items: group }) =>
          group.length > 0 && (
            <div key={label} role="group" aria-label={label}>
              <h6>{label}</h6>
              {group.map((item) => (
                <button key={item.id} id={mentionOptionId(id, item.id)} type="button" tabIndex={-1} role="option" className="pd-row"
                  aria-selected={activeId === item.id} disabled={item.disabled}
                  onMouseDown={(event) => event.preventDefault()} onClick={() => onChoose(item)}>
                  {item.actor === "shortcut" ? <AtSign size={19} /> : <Avatar actor={item.actor} name={item.name} size="sm" />}
                  <span>{item.name}{item.actor === "shortcut" ? "助手" : ""}</span>
                  {item.actor !== "shortcut" && item.actor !== "human" && <small>{item.disabled ? "已暂停" : mentionWorkLabel(workStateOf(seatWorkStates, item)) ?? (item.status === "待入群" ? item.status : "在线")}</small>}
                </button>
              ))}
            </div>
          ),
        )}
      </div>
      {items.length === 0 && <p className="composer-menu__empty" role="status">没找到可提及的人或助手</p>}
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
}
