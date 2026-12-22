import { useRef, type KeyboardEvent } from "react";
import { Check } from "lucide-react";
import type { RoomTemplateInfo } from "../../lib/api";
import { plainTemplateText, templatePlainDescription } from "../../lib/domain/roomCreationRoutines";
import {
  buildTemplateRecommendationMeta,
  stripRoomJargon,
} from "../../domain/roomStreamAndCreationUx";
import { TemplateIcon } from "./templateMeta";

export interface TemplatePickerProps {
  templates: readonly RoomTemplateInfo[];
  selectedKey: string | null;
  onSelect: (template: RoomTemplateInfo | null) => void;
}

export function plainTemplateLanguage(value: string): string {
  const cleaned = value
    .replace(/\s*\bAgents?\b\s*/giu, "助手")
    .replace(/\s*\bXMTP\b\s*/giu, "加密聊天")
    .replace(/\s*\bHub\b\s*/giu, "服务中心")
    .replace(/\s*\bscopes?\b\s*/giu, "权限")
    .trim();
  return stripRoomJargon(cleaned);
}

export function TemplatePicker({ templates, selectedKey, onSelect }: TemplatePickerProps) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const options: readonly (RoomTemplateInfo | null)[] = [...templates, null];
  const match = templates.findIndex((template) => template.key === selectedKey);
  const selectedIndex = match === -1 ? options.length - 1 : match;

  function moveSelection(nextIndex: number) {
    const bounded = Math.max(0, Math.min(options.length - 1, nextIndex));
    const template = options[bounded] ?? null;
    onSelect(template);
    const buttons = listRef.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
    buttons?.[bounded]?.focus();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      moveSelection(selectedIndex + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      moveSelection(selectedIndex - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      moveSelection(0);
    } else if (event.key === "End") {
      event.preventDefault();
      moveSelection(options.length - 1);
    }
  }

  return (
    <div className="wb-tpl-list" role="radiogroup" aria-label="选择模板" ref={listRef} onKeyDown={handleKeyDown}>
      {options.map((template, index) => {
        const selected = index === selectedIndex;
        const meta = buildTemplateRecommendationMeta(template);
        return (
          <button
            key={template?.key ?? "blank"}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={index === selectedIndex ? 0 : -1}
            data-template-tag={meta.tag}
            className={`wb-tpl-opt pd-row${selected ? " wb-tpl-opt--selected" : ""}`}
            onClick={() => onSelect(template)}
          >
            <span className="wb-tpl-opt__icon">
              <TemplateIcon templateKey={template?.key ?? null} name={template?.name ?? ""} size={16} />
            </span>
            <span className="wb-tpl-opt__copy">
              <strong>{template ? stripRoomJargon(plainTemplateText(template.name)) : "空白房间"}</strong>
              <small>{template ? stripRoomJargon(templatePlainDescription(template)) : "不预置规则，适合任意讨论"}</small>
            </span>
            <span className="wb-tpl-opt__check-wrap" aria-hidden="true">
              {selected && <Check className="wb-tpl-opt__check" size={14} strokeWidth={2.6} />}
            </span>
          </button>
        );
      })}
    </div>
  );
}
