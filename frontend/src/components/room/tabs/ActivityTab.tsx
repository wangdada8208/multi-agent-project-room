import { useRef, useState, type KeyboardEvent } from "react";
import {
  ACTIVITY_FILTER_META,
  resolveActivityFilterSelection,
  resolveNextRovingIndex,
  resolveRovingTabIndex,
  type ActivityFilterId,
} from "../../../domain/uiPrimitivesAndRoomTabsUx";
import { filterVisibleInRoom } from "../../../lib/roomTabs";
import { ActivityPanel } from "../../panels/ActivityPanel";
import { OwnerApprovalPanel } from "../../panels/OwnerApprovalPanel";
import { DialoguePanel } from "../../panels/DialoguePanel";
import type { DisplayMessage } from "../../../lib/domain/displayMessages";
import { EncryptedFilesPanel } from "../../panels/EncryptedFilesPanel";
import { FilesPanel } from "../../panels/FilesPanel";

function stepFilterFocus(
  event: KeyboardEvent<HTMLDivElement>,
  group: HTMLDivElement | null,
  visibleFilters: typeof ACTIVITY_FILTER_META,
  activeIndex: number,
  onSelect: (id: ActivityFilterId) => void,
) {
  const nextIndex = resolveNextRovingIndex({
    currentIndex: activeIndex, total: visibleFilters.length, key: event.key,
    isComposing: event.nativeEvent.isComposing, keyCode: event.nativeEvent.keyCode,
  });
  const nextItem = nextIndex !== activeIndex ? visibleFilters[nextIndex] : undefined;
  if (!nextItem) return;
  event.preventDefault();
  onSelect(nextItem.id);
  group?.querySelectorAll<HTMLButtonElement>("button")[nextIndex]?.focus();
}

export function ActivityTab({ roomId, encrypted, agents, attachmentMessages }: {
  roomId: string; encrypted: boolean; agents: string[];
  attachmentMessages?: readonly DisplayMessage[];
}) {
  const [selected, setSelected] = useState<ActivityFilterId>("all");
  const filterGroupRef = useRef<HTMLDivElement | null>(null);
  const filters = ACTIVITY_FILTER_META;
  const filesAvailable = !encrypted || attachmentMessages !== undefined;
  const isVisible = (id: (typeof filters)[number]["id"]) =>
    id === "files" ? filesAvailable : filterVisibleInRoom(id, encrypted);
  const visibleFilters = filters.filter(({ id }) => isVisible(id));
  const filter = isVisible(selected) ? selected : "all";
  const resolvedFilter = resolveActivityFilterSelection(filter, visibleFilters.map((item) => item.id));
  const activeIndex = Math.max(0, visibleFilters.findIndex((item) => item.id === resolvedFilter));
  const activeMeta = visibleFilters[activeIndex];
  return <div className="wb-tab-content">
    <div ref={filterGroupRef} className="wb-filters" role="group" aria-label="动态筛选"
      onKeyDown={(event) => stepFilterFocus(event, filterGroupRef.current, visibleFilters, activeIndex, setSelected)}>
      {visibleFilters.map(({ id, label, hint }, index) => (
        <button type="button" key={id} title={hint} aria-pressed={id === filter}
          tabIndex={resolveRovingTabIndex(index, activeIndex)} onClick={() => setSelected(id)}>{label}</button>
      ))}
    </div>
    {activeMeta && filter !== "all" && <p className="wb-muted" aria-live="polite">{activeMeta.hint}</p>}
    <ActivityPanel roomId={roomId} integrityOnly={filter !== "all"} />
    {filter === "approvals" && <OwnerApprovalPanel roomId={roomId} />}
    {filter === "dialogue" && <DialoguePanel roomId={roomId} onlineAgents={agents} />}
    {filter === "files" && (encrypted
      ? <EncryptedFilesPanel key={roomId} roomId={roomId} messages={attachmentMessages ?? []} />
      : <FilesPanel key={roomId} roomId={roomId} />)}
  </div>;
}
