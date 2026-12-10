import { useRef, type KeyboardEvent } from "react";
import { Check } from "lucide-react";
import type { RoomTemplateInfo } from "../../lib/api";
import { TemplateIcon } from "./templateMeta";

export interface TemplatePickerProps {
  templates: readonly RoomTemplateInfo[];
  selectedKey: string | null;
  onSelect: (template: RoomTemplateInfo | null) => void;
}

export function plainTemplateLanguage(value: string): string {
  return value
    .replace(/\s*\bAgents?\b\s*/giu, "助手")
    .replace(/\s*\bXMTP\b\s*/giu, "加密聊天")
    .replace(/\s*\bHub\b\s*/giu, "服务中心")
    .replace(/\s*\bscopes?\b\s*/giu, "权限")
    .trim();
}

function humanTemplateDescription(template: RoomTemplateInfo): string {
  const normalized = `${template.key} ${template.name}`.toLowerCase();
  if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) {
    return "几位助手互相检查代码，找出问题和改进建议";
  }
  if (normalized.includes("brainstorm") || normalized.includes("头脑") || normalized.includes("创意")) {
    return "几位助手从不同角度出主意，帮你打开思路";
  }
  if (normalized.includes("debate") || normalized.includes("辩论")) {
    return "几位助手分别说明利弊，帮你看清取舍";
  }
  if (normalized.includes("dev_team") || normalized.includes("开发") || normalized.includes("架构")) {
    return "几位助手分工协作，陪你推进开发任务";
  }
  return plainTemplateLanguage(template.description || "预置分工，适合快速开始");
}

export function TemplatePicker({ templates, selectedKey, onSelect }: TemplatePickerProps) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const options: readonly (RoomTemplateInfo | null)[] = [...templates, null];
  const selectedIndex = Math.max(
    0,
    options.findIndex((template) => (template ? template.key === selectedKey : selectedKey === null)),
  );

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
        const selected = template ? selectedKey === template.key : selectedKey === null;
        return (
          <button
            key={template?.key ?? "blank"}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={index === selectedIndex ? 0 : -1}
            className={`wb-tpl-opt pd-row${selected ? " wb-tpl-opt--selected" : ""}`}
            onClick={() => onSelect(template)}
          >
            {selected && (
              <span className="wb-tpl-opt__check" aria-hidden="true">
                <Check size={11} strokeWidth={2.6} />
              </span>
            )}
            <span className="wb-tpl-opt__icon">
              <TemplateIcon templateKey={template?.key ?? null} name={template?.name ?? ""} size={16} />
            </span>
            <span className="wb-tpl-opt__copy">
              <strong>{template?.name ?? "空白房间"}</strong>
              <small>{template ? humanTemplateDescription(template) : "不预置规则，适合任意讨论"}</small>
            </span>
          </button>
        );
      })}
    </div>
  );
}
