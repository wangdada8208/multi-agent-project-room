import { useEffect, useState } from "react";
const ROUTINES_ENABLED = false;
import { Button } from "../ui/Button";
import "./FollowUpBar.css";

export type FollowUpKind = "checklist" | "mention" | "routine" | "export";

export interface FollowUpChip {
  kind: FollowUpKind;
  label: string;
}

export function followUpChipsFor(kind: string): FollowUpChip[] {
  const base: FollowUpChip[] = [
    { kind: "checklist", label: "记进清单" },
    { kind: "mention", label: "转给@助手" },
  ];
  if (kind === "report" || kind === "consensus") base.push({ kind: "export", label: "导出" });
  if (ROUTINES_ENABLED) base.push({ kind: "routine", label: "设为定时" });
  return base;
}

/**
 * 跟进建议条（P0-6）：交付卡下挂类型化 chips，点击只预填不自动发送；
 * 「设为定时」在 128B 通道缺失时不渲染（ROUTINES_ENABLED 开关），绝不置灰造假。
 * 用户开始打字时由 Composer 监听收起（本波通过 onDismiss 暴露关闭入口）。
 */
export function FollowUpBar({ kind, author, onPrefill, onExport, onRoutine }: {
  kind: string;
  author: string;
  onPrefill?: (text: string) => void;
  onExport?: () => void;
  onRoutine?: () => void;
}) {
  const [dismissed, setDismissed] = useState(false);
  useEffect(() => {
    const dismiss = () => setDismissed(true);
    window.addEventListener("parlor:composer-typing", dismiss);
    return () => window.removeEventListener("parlor:composer-typing", dismiss);
  }, []);
  if (dismissed) return null;
  const chips = followUpChipsFor(kind);
  function handle(chip: FollowUpChip) {
    if (chip.kind === "checklist") onPrefill?.(`@${author} 请把这条结论记进清单，我确认后再继续。`);
    else if (chip.kind === "mention") onPrefill?.(`@${author} `);
    else if (chip.kind === "export") onExport?.();
    else if (chip.kind === "routine") onRoutine?.();
  }
  return (
    <div className="wb-followup" role="group" aria-label="接下来可以这样跟进" data-follow-up-kind={kind}>
      <span className="wb-followup__label">接下来：</span>
      {chips.map((chip) => (
        <Button key={chip.kind} variant="ghost" size="sm" className="wb-followup__chip" onClick={() => handle(chip)}>
          {chip.label}
        </Button>
      ))}
      <Button variant="ghost" size="sm" className="wb-followup__dismiss" aria-label="收起跟进建议" onClick={() => setDismissed(true)}>
        收起
      </Button>
    </div>
  );
}
