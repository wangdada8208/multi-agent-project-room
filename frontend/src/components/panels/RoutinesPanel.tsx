import { useState } from "react";
const ROUTINE_PRESETS = [
  { id: "morning-brief", name: "每日晨间摘要", desc: "每天早上把昨天的进展汇成一页，先给你看再决定要不要继续。" },
  { id: "stalled-nudge", name: "停滞清单提醒", desc: "助手停下来超过一会儿时，提醒你去看一眼，不替你做决定。" },
  { id: "friday-review", name: "周五复盘", desc: "周五下午把这周的成果和待办整理成一份清单。" },
  { id: "keyword-watch", name: "新消息关键词触发", desc: "房间出现你关心的词时，提醒你去看那条消息。" },
] as const;
import { Button } from "../ui/Button";
import "./RoutinesPanel.css";

/**
 * 房间例行预置面板（P1-1）：后端通道（128B）就绪前整节不存在，禁止假开关。
 * 通道就绪后由调用方传入 enabled=true 才渲染；预置卡、执行/监控双模、助手标注、每日上限皆为呈现层。
 */
export function RoutinesPanel({ enabled, assistants = [] }: {
  enabled: boolean;
  assistants?: readonly { id: string; name: string; source: "cloud" | "local" }[];
}) {
  const [mode, setMode] = useState<"execute" | "monitor">("execute");
  const [selectedPreset, setSelectedPreset] = useState<string>("morning-brief");
  const [maxRuns, setMaxRuns] = useState(1);
  if (!enabled) return null;
  return (
    <section className="wb-routines" aria-labelledby="routines-title">
      <h3 id="routines-title">定时帮忙</h3>
      <p className="wb-routines__lead">到点让助手按预置模板干活，你只验收结果。执行型会真的派单，监控型只在有变化时提醒你。</p>
      <div className="wb-routines__presets" role="radiogroup" aria-label="预置模板">
        {ROUTINE_PRESETS.map((preset) => (
          <label key={preset.id} className={`pd-row wb-routines__preset${selectedPreset === preset.id ? " wb-routines__preset--on" : ""}`}>
            <input type="radio" name="routine-preset" value={preset.id} checked={selectedPreset === preset.id} onChange={() => setSelectedPreset(preset.id)} />
            <span>
              <strong>{preset.name}</strong>
              <small>{preset.desc}</small>
            </span>
          </label>
        ))}
      </div>
      <div className="wb-routines__row">
        <span id="routines-mode-label">方式：</span>
        <div role="radiogroup" aria-labelledby="routines-mode-label" className="wb-routines__modes">
          <label>
            <input type="radio" name="routine-mode" checked={mode === "execute"} onChange={() => setMode("execute")} />
            执行型（到点派单）
          </label>
          <label>
            <input type="radio" name="routine-mode" checked={mode === "monitor"} onChange={() => setMode("monitor")} />
            监控型（有变化才提醒）
          </label>
        </div>
      </div>
      {assistants.length > 0 && (
        <label className="wb-routines__field">
          <span>帮手</span>
          <select className="input" defaultValue={assistants[0].id}>
            {assistants.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} · {a.source === "cloud" ? "云端助手（关机也能跑）" : "本机助手（需这台电脑开着）"}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="wb-routines__field">
        <span>每天最多跑几次</span>
        <input className="input" type="number" min={1} max={24} value={maxRuns} onChange={(e) => setMaxRuns(Math.max(1, Math.min(24, Number(e.target.value) || 1)))} />
      </label>
      <p className="wb-routines__runs">上次运行：还没有 · 下次运行：保存后按节奏计算</p>
      <div className="wb-routines__actions">
        <Button variant="secondary" size="sm">测试运行一次</Button>
        <Button variant="ghost" size="sm">暂停</Button>
      </div>
      <details className="wb-routines__advanced">
        <summary>高级：节奏表达式</summary>
        <p>只有需要自定义时刻时才展开填写；不填就用上面的预置节奏。</p>
        <input className="input" aria-label="节奏表达式" placeholder="例如每天 9 点（留空用预置）" />
      </details>
    </section>
  );
}
