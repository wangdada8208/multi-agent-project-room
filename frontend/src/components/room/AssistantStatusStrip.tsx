import { assistantWorkStateLabel, type AssistantStatusRow } from "../../lib/domain/streamItems";

export function AssistantStatusStrip({ rows, onSelect }: {
  rows: readonly AssistantStatusRow[];
  onSelect: (row: AssistantStatusRow) => void;
}) {
  if (rows.length === 0) return null;
  const visible = rows.slice(0, 2);
  const overflow = rows.length - visible.length;

  return <div className="wb-assistant-strip" aria-label="助手状态">
    {visible.map((row) => {
      const stateLabel = assistantWorkStateLabel[row.workState];
      const actionLabel = row.workState === "needs_review" ? "去看验收" : "打开现在概览";
      return <button key={row.seatId} type="button"
        className={`wb-assistant-strip__row wb-assistant-strip__row--${row.workState}`}
        aria-label={`${row.label} ${stateLabel}，${actionLabel}`}
        onClick={() => onSelect(row)}>
        <span className="wb-assistant-strip__mark" aria-hidden="true" />
        <span className="wb-assistant-strip__name">{row.label}</span>
        <span className="wb-assistant-strip__state">{stateLabel}</span>
      </button>;
    })}
    {overflow > 0 && <button type="button" className="wb-assistant-strip__more"
      aria-label={`还有 ${overflow} 位助手，打开现在概览`}
      onClick={() => onSelect(rows[visible.length] ?? rows[0])}>
      还有 {overflow} 位
    </button>}
  </div>;
}
