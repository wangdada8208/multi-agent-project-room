const DAY_MS = 24 * 60 * 60 * 1000;

type ActivityRhythmInput = {
  created_at?: string | null;
};

export interface ActivityRhythmCell {
  key: string;
  count: number;
  level: 0 | 1 | 2 | 3;
  label: string;
}

function startOfLocalDay(ms: number): number {
  const date = new Date(ms);
  date.setHours(0, 0, 0, 0);
  return date.getTime();
}

function dayLabel(ms: number): string {
  const date = new Date(ms);
  return `${date.getMonth() + 1}月${date.getDate()}日`;
}

export function buildActivityRhythm(
  items: readonly ActivityRhythmInput[],
  { days = 7, nowMs = Date.now() }: { days?: 7 | 14; nowMs?: number } = {},
): ActivityRhythmCell[] {
  const todayStart = startOfLocalDay(nowMs);
  const counts = new Array<number>(days).fill(0);
  for (const item of items) {
    if (!item.created_at) continue;
    const itemMs = Date.parse(item.created_at);
    if (!Number.isFinite(itemMs)) continue;
    const index = Math.floor((todayStart - startOfLocalDay(itemMs)) / DAY_MS);
    const dayIndex = index < 0 ? days - 1 : days - 1 - index;
    if (dayIndex >= 0 && dayIndex < days) counts[dayIndex] += 1;
  }
  return counts.map((count, index) => {
    const dayMs = todayStart - (days - 1 - index) * DAY_MS;
    const level = count === 0 ? 0 : count === 1 ? 1 : count <= 3 ? 2 : 3;
    return {
      key: `${dayMs}`,
      count,
      level: level as 0 | 1 | 2 | 3,
      label: `${dayLabel(dayMs)} ${count} 条动态`,
    };
  });
}

export function ActivityRhythmGrid({
  items,
  days = 7,
  nowMs,
  compact = false,
}: {
  items: readonly ActivityRhythmInput[];
  days?: 7 | 14;
  nowMs?: number;
  compact?: boolean;
}) {
  const cells = buildActivityRhythm(items, { days, ...(nowMs === undefined ? {} : { nowMs }) });
  const total = cells.reduce((sum, cell) => sum + cell.count, 0);
  return (
    <span
      className={`motion-rhythm${compact ? " motion-rhythm--compact" : ""}`}
      role="img"
      aria-label={`近 ${days} 天协作热度，已加载 ${total} 条动态`}
      title={`近 ${days} 天协作热度，已加载 ${total} 条动态`}
    >
      {cells.map((cell) => (
        <span
          className="motion-rhythm__cell"
          data-level={cell.level}
          title={cell.label}
          key={cell.key}
        />
      ))}
    </span>
  );
}
