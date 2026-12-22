import { useMemo, useState } from "react";
import type { HubSeatView } from "../../lib/localHelper";
import {
  assistantQuickCommandText,
  assistantQuickEntries,
} from "../../lib/domain/assistantQuickStart";
import { normalizeQuickStartSuggestions } from "../../domain/roomWorkstreamAndAttachmentUx";

const STORAGE_PREFIX = "mapr-assistant-quick-start:";

function loadPreferredSeat(roomId: string): string | null {
  try {
    return localStorage.getItem(`${STORAGE_PREFIX}${roomId}`);
  } catch {
    return null;
  }
}

function savePreferredSeat(roomId: string, seatId: string) {
  try {
    localStorage.setItem(`${STORAGE_PREFIX}${roomId}`, seatId);
  } catch {
  }
}

export function AssistantQuickStart({ seats, roomId, onCommand }: {
  seats: readonly HubSeatView[];
  roomId: string;
  onCommand?: (text: string) => void;
}) {
  const entries = useMemo(() => assistantQuickEntries(seats), [seats]);
  const [preferredSeatId, setPreferredSeatId] = useState(() => loadPreferredSeat(roomId));
  if (!onCommand || entries.length === 0) return null;
  const selected = entries.find((entry) => entry.seatId === preferredSeatId) ?? entries[0];
  const suggestions = normalizeQuickStartSuggestions(
    selected.role.commands.map((command) => ({
      label: command.label,
      prompt: assistantQuickCommandText(selected, command),
    })),
    { maxItems: 6, maxLabelLength: 36, maxPromptLength: 180 },
  );

  function chooseSeat(seatId: string) {
    setPreferredSeatId(seatId);
    savePreferredSeat(roomId, seatId);
  }

  return (
    <section className="wb-assistant-start" aria-label="助手快捷指令" data-seat-count={entries.length}>
      <div className="wb-assistant-start__head">
        <strong>不知道怎么开口？</strong>
        <small>点一句会先填进输入框，你确认后再发送；内容只在这台设备解锁后可见</small>
      </div>
      {entries.length > 1 && (
        <div className="wb-assistant-start__choices" aria-label="选择助手">
          {entries.map((entry) => (
            <button
              key={entry.seatId}
              type="button"
              aria-pressed={entry.seatId === selected.seatId}
              onClick={() => chooseSeat(entry.seatId)}
            >
              {entry.displayName}
            </button>
          ))}
        </div>
      )}
      <div className="wb-assistant-start__role">
        <strong>{selected.displayName}</strong>
        <small>{selected.role.skill}</small>
      </div>
      <div className="wb-assistant-start__commands" data-suggestion-count={suggestions.length}>
        {suggestions.map((suggestion) => (
          <button
            key={suggestion.label}
            type="button"
            className="pd-row wb-suggestion"
            title={suggestion.prompt}
            aria-label={`填入：${suggestion.prompt}`}
            onClick={() => onCommand(suggestion.prompt)}
          >
            {suggestion.label}
          </button>
        ))}
      </div>
    </section>
  );
}
