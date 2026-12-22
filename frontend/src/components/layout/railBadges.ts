import { describeRailBadgeAria } from "../../lib/domain/commandPaletteAndPermissions";
import { HOME_STATUS_LABELS, type HomePlainStatusKind } from "../home/plainStatus";
import type { StatusKind } from "../ui/StatusDot";

const statusDots: Record<HomePlainStatusKind, StatusKind> = {
  decide: "attention",
  review: "done",
  working: "working",
  idle: "idle",
};

export function railBadgeFor(status: HomePlainStatusKind, pinned: boolean, unread: number) {
  const tone = status === "decide" ? "attention" : pinned ? "pinned" : unread > 0 ? "unread" : status;
  return { pillLabel: HOME_STATUS_LABELS[status], tone, dotKind: statusDots[status] };
}

export function railBadgeAriaLabel(status: HomePlainStatusKind, pinned: boolean, unread: number): string {
  return describeRailBadgeAria(HOME_STATUS_LABELS[status], pinned, unread);
}
