import { useEffect, useRef, useState } from "react";
import { CalendarClock, Clock, Play, Sparkles } from "lucide-react";
import {
  buildRoutineDefinition,
  fetchRoutineState,
  formatRoutineTime,
  MAX_ROUTINES_PER_ROOM,
  ROUTINE_PRESET_CARDS,
  routinePresetCard,
  routinesSettings,
  routineRunStatusLabel,
  runRoutineNow,
  toRoutineDefinition,
  type RoutineDefinition,
  type RoutineMode,
  type RoutineStateItem,
} from "../../lib/api/routines";
import { updateRoomSettings } from "../../lib/api/permissions";
import { evaluateRoutineAutonomy } from "../../lib/domain/agentSteeringAutonomyTrust";
import {
  describeRoutineEmptyState,
  formatRoutineCadencePlain,
  formatRoutineHourHint,
  routineModeCopy,
  routineQuotaSummary,
  sortRoutinesForDisplay,
} from "../../lib/domain/roomCreationRoutines";
import { Button } from "../ui/Button";
import "./RoutinesPanel.css";

export interface RoutinesPanelAssistant {
  id: string;
  name: string;
  source: "cloud" | "local";
}

type PanelFeedback =
  | { kind: "idle" }
  | { kind: "busy"; action: string }
  | { kind: "ok"; text: string }
  | { kind: "err"; text: string };

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function RoutinesHeader({ quota }: { quota: ReturnType<typeof routineQuotaSummary> }) {
  return (
    <header className="wb-routines__head">
      <div className="wb-routines__head-copy">
        <h3 id="routines-title">
          <CalendarClock size={16} strokeWidth={1.9} aria-hidden="true" />
          <span>定时帮忙</span>
        </h3>
        <p className="wb-routines__lead">安排助手定时做一件事，或只在有变化时提醒你。</p>
      </div>
      <span className="wb-routines__quota" data-full={quota.full}>{quota.label}</span>
    </header>
  );
}

/**
 * 房间定时帮忙面板（Wave 128B 后端已就绪，Wave 141C 正式接通）：
 * 列表读 GET /routines/state，新建/暂停/恢复/删除走房间设置 PATCH（合并保留其他设置键），
 * 立即试跑走 POST /routines/{id}/run-now。短指令模板由后端常量或 ≤240 字模板承载，
 * 前端从不提交聊天正文。房主才能改与试跑；其他成员只看运行记录。
 */
export function RoutinesPanel({ enabled, roomId, assistants = [], isOwner = false, settings }: {
  enabled: boolean;
  roomId?: string;
  assistants?: readonly RoutinesPanelAssistant[];
  isOwner?: boolean;
  settings?: Record<string, unknown> | null;
}) {
  const [mode, setMode] = useState<RoutineMode>("execute");
  const [selectedPreset, setSelectedPreset] = useState<string>("morning-brief");
  const [maxRuns, setMaxRuns] = useState(1);
  const [selectedSeat, setSelectedSeat] = useState("");
  const [hourText, setHourText] = useState("");
  const [feedback, setFeedback] = useState<PanelFeedback>({ kind: "idle" });
  const [items, setItems] = useState<RoutineStateItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [savedSettings, setSavedSettings] = useState<Record<string, unknown> | null>(settings ?? null);
  const settingsPropRef = useRef(settings);
  if (settingsPropRef.current !== settings && feedback.kind === "idle") {
    settingsPropRef.current = settings;
    setSavedSettings(settings ?? null);
  }

  const presetCard = routinePresetCard(selectedPreset) ?? ROUTINE_PRESET_CARDS[0];
  const effectiveSeat = selectedSeat || assistants[0]?.id || "";
  const busy = feedback.kind === "busy";
  const quota = routineQuotaSummary({ currentCount: items.length, maxAllowed: MAX_ROUTINES_PER_ROOM });
  const emptyState = describeRoutineEmptyState({ isOwner, assistantCount: assistants.length });
  const sortedItems = sortRoutinesForDisplay(items);
  const schedulePreview = formatRoutineHourHint(hourText, presetCard.cadence);
  const autonomyDecision = evaluateRoutineAutonomy(mode, maxRuns);

  async function reload() {
    if (!roomId) return;
    setLoading(true);
    setLoadError("");
    try {
      setItems(await fetchRoutineState(roomId));
    } catch {
      setLoadError("暂时读不到定时帮忙，请稍后再打开看看。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!enabled || !roomId) return;
    void reload();
    // 只在房间变化/首次挂载时读取一次；保存与试跑后由本组件主动刷新。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, roomId]);

  async function persistRoutines(nextDefinitions: RoutineDefinition[], successText: string) {
    if (!roomId) throw new Error("还没有打开房间，无法保存定时帮忙。");
    const result = await updateRoomSettings(roomId, routinesSettings(savedSettings, nextDefinitions));
    setSavedSettings(result.settings_json);
    setFeedback({ kind: "ok", text: successText });
    await reload();
  }

  async function handleCreate() {
    if (busy) return;
    setFeedback({ kind: "busy", action: "create" });
    try {
      if (items.length >= MAX_ROUTINES_PER_ROOM) {
        throw new Error("一个房间最多 4 个定时帮忙，先删掉一个再新建。");
      }
      const hourOverride = hourText.trim() === "" ? undefined : Number(hourText);
      const definition = buildRoutineDefinition({
        uiPresetId: selectedPreset,
        seatRef: effectiveSeat,
        mode,
        maxRunsPerDay: maxRuns,
        ...(hourOverride !== undefined && Number.isFinite(hourOverride) ? { hourOverride } : {}),
      });
      const existing = items.map(toRoutineDefinition);
      if (existing.some((item) => item.id === definition.id)) {
        throw new Error("这个定时帮忙已经有了，不用重复新建。");
      }
      await persistRoutines([...existing, definition], "已保存，助手会按安排运行。");
    } catch (error) {
      setFeedback({ kind: "err", text: errorText(error, "保存失败，请稍后重试") });
    }
  }

  async function handleToggle(item: RoutineStateItem) {
    if (busy) return;
    setFeedback({ kind: "busy", action: `toggle-${item.id}` });
    try {
      const next = items.map((entry) => entry.id === item.id
        ? { ...toRoutineDefinition(entry), enabled: entry.enabled === false }
        : toRoutineDefinition(entry));
      await persistRoutines(next, item.enabled === false ? "已恢复运行。" : "已暂停自动运行。");
    } catch (error) {
      setFeedback({ kind: "err", text: errorText(error, "操作失败，请稍后重试") });
    }
  }

  async function handleDelete(item: RoutineStateItem) {
    if (busy) return;
    setFeedback({ kind: "busy", action: `delete-${item.id}` });
    try {
      const next = items.filter((entry) => entry.id !== item.id).map(toRoutineDefinition);
      await persistRoutines(next, "已删掉这个定时帮忙。");
      setConfirmDeleteId(null);
    } catch (error) {
      setFeedback({ kind: "err", text: errorText(error, "删除失败，请稍后重试") });
    }
  }

  async function handleRunNow(item: RoutineStateItem) {
    if (busy || !roomId) return;
    setFeedback({ kind: "busy", action: `run-${item.id}` });
    try {
      const result = await runRoutineNow(roomId, item.id);
      setFeedback({ kind: "ok", text: `${item.name}：${routineRunStatusLabel(result.status)}。` });
      await reload();
    } catch (error) {
      setFeedback({ kind: "err", text: errorText(error, "试跑没有成功，请稍后再试") });
    }
  }

  if (!enabled) return null;
  const executeCopy = routineModeCopy("execute");
  const monitorCopy = routineModeCopy("monitor");
  return (
    <section className="wb-routines" aria-labelledby="routines-title">
      <RoutinesHeader quota={quota} />
      {roomId && loading && <p className="wb-routines__runs" role="status">正在读取定时帮忙…</p>}
      {roomId && loadError && <p className="wb-routines__feedback wb-routines__feedback--err" role="alert">{loadError}</p>}
      {roomId && sortedItems.length > 0 && (
        <ul className="wb-routines__list" aria-label="已保存的定时帮忙">
          {sortedItems.map((item) => (
            <li key={item.id} className="wb-routines__item" data-paused={item.enabled === false}>
              <div className="wb-routines__item-main">
                <div className="wb-routines__item-title"><strong>{item.name}</strong><span className="wb-routines__cadence">{formatRoutineCadencePlain(item.cadence)}</span></div>
                <span className="wb-routines__badge" data-paused={item.enabled === false}><span className="wb-routines__badge-dot" aria-hidden="true" />{item.enabled === false ? "已暂停" : "运行中"}</span>
                <p className="wb-routines__runs">上次运行：{formatRoutineTime(item.last_run_at)}{item.last_run_at ? `（${routineRunStatusLabel(item.last_status)}）` : ""}{" · "}下次运行：{item.enabled === false ? "已暂停" : formatRoutineTime(item.next_run_at)}{" · "}今天运行了 {item.runs_today ?? 0} 次</p>
              </div>
              {isOwner && (
                <div className="wb-routines__item-actions">
                  <Button variant="secondary" size="sm" loading={busy && feedback.action === `run-${item.id}`} disabled={busy} onClick={() => void handleRunNow(item)}>
                    <Play size={13} strokeWidth={2} aria-hidden="true" />
                    立即试跑一次
                  </Button>
                  <Button variant="ghost" size="sm" disabled={busy} onClick={() => void handleToggle(item)}>
                    {item.enabled === false ? "恢复运行" : "暂停"}
                  </Button>
                  {confirmDeleteId === item.id ? (
                    <>
                      <Button variant="danger" size="sm" loading={busy && feedback.action === `delete-${item.id}`} disabled={busy} onClick={() => void handleDelete(item)}>
                        确认删除
                      </Button>
                      <Button variant="ghost" size="sm" disabled={busy} onClick={() => setConfirmDeleteId(null)}>留着</Button>
                    </>
                  ) : (
                    <Button variant="ghost" size="sm" disabled={busy} onClick={() => setConfirmDeleteId(item.id)}>删除</Button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {!loading && !loadError && items.length === 0 && (
        <div className="wb-routines__empty">
          <strong>{emptyState.text}</strong>
          <span>{emptyState.nextStep}</span>
        </div>
      )}

      {!isOwner && (
        <p className="wb-routines__hint" role="note">只有房主可以新建、暂停或试跑定时帮忙；上面能看到每一次的运行结果。</p>
      )}

      {isOwner && (
        <div className="wb-routines__builder">
          <div className="wb-routines__builder-head">
            <Sparkles size={14} strokeWidth={1.9} aria-hidden="true" />
            <span>新增快捷例程</span>
          </div>
          <div className="wb-routines__presets" role="radiogroup" aria-label="预置模板">
            {ROUTINE_PRESET_CARDS.map((preset) => (
              <label key={preset.uiId} className={`pd-row wb-routines__preset${selectedPreset === preset.uiId ? " wb-routines__preset--on" : ""}`}>
                <input type="radio" name="routine-preset" value={preset.uiId} checked={selectedPreset === preset.uiId} onChange={() => { setSelectedPreset(preset.uiId); setMode(preset.defaultMode); setHourText(""); }} />
                <span className="wb-routines__preset-copy">
                  <span className="wb-routines__preset-title">
                    <strong>{preset.name}</strong>
                    <span className="wb-routines__cadence">{formatRoutineCadencePlain(preset.cadence)}</span>
                  </span>
                  <small>{preset.desc}</small>
                </span>
              </label>
            ))}
          </div>
          <div className="wb-routines__row">
            <span id="routines-mode-label" className="wb-routines__row-label">方式：</span>
            <div role="radiogroup" aria-labelledby="routines-mode-label" className="wb-routines__modes">
              <label className={`wb-routines__mode-card${mode === "execute" ? " wb-routines__mode-card--on" : ""}`}>
                <input type="radio" name="routine-mode" checked={mode === "execute"} onChange={() => setMode("execute")} />
                <span>
                  <strong>{executeCopy.title}</strong>
                  <small>{executeCopy.hint}</small>
                </span>
              </label>
              <label className={`wb-routines__mode-card${mode === "monitor" ? " wb-routines__mode-card--on" : ""}`}>
                <input type="radio" name="routine-mode" checked={mode === "monitor"} onChange={() => setMode("monitor")} />
                <span>
                  <strong>{monitorCopy.title}</strong>
                  <small>{monitorCopy.hint}</small>
                </span>
              </label>
            </div>
          </div>
          {assistants.length > 0 ? (
            <label className="wb-routines__field">
              <span>帮手</span>
              <select className="input" value={effectiveSeat} onChange={(event) => setSelectedSeat(event.target.value)}>
                {assistants.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} · {a.source === "cloud" ? "云端助手（关机也能帮忙）" : "本机助手（需这台电脑开着）"}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p className="wb-routines__hint" role="note">先接入一位助手，才能把定时帮忙交给它。</p>
          )}
          <label className="wb-routines__field">
            <span>每天最多运行几次</span>
            <input className="input" type="number" min={1} max={24} value={maxRuns} onChange={(e) => setMaxRuns(Math.max(1, Math.min(24, Number(e.target.value) || 1)))} />
          </label>
          {presetCard.cadence.kind !== "interval_hours" && (
            <details className="wb-routines__advanced">
              <summary>调整运行时间</summary>
              <label className="wb-routines__field">
                <span>整点小时（协调世界时，0–23）</span>
                <input className="input" type="number" min={0} max={23} placeholder="留空使用模板的时间"
                  value={hourText} onChange={(event) => setHourText(event.target.value)} />
              </label>
            </details>
          )}
          <p className="wb-routines__schedule-preview">
            <Clock size={13} strokeWidth={2} aria-hidden="true" />
            <span>模板时间：{schedulePreview} · {autonomyDecision.badgeLabel}</span>
          </p>
          <p className="wb-routines__runs">{autonomyDecision.explanation}</p>
          <div className="wb-routines__actions">
            <Button variant="primary" size="sm" loading={busy && feedback.action === "create"} disabled={busy || !roomId || assistants.length === 0} onClick={() => void handleCreate()}>
              保存这个定时帮忙
            </Button>
          </div>
        </div>
      )}

      {feedback.kind === "ok" && <p className="wb-routines__feedback wb-routines__feedback--ok" role="status">{feedback.text}</p>}
      {feedback.kind === "err" && <p className="wb-routines__feedback wb-routines__feedback--err" role="alert">{feedback.text}</p>}
    </section>
  );
}
