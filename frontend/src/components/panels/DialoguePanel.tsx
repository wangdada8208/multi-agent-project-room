import { useEffect, useId, useRef, useState } from "react";
import { Activity, CheckCircle2, CircleOff, Play, SkipForward, Square } from "lucide-react";
import { apiFetch } from "../../lib/api";
import { computePanelEmptyState, resolveDialogueBounds, validateDialogueTopic } from "../../lib/domain/panelShellAndCloudConnect";
import type { MessageLoopState } from "../../types/chat";
import "./RoomPanel.css";

interface DialoguePanelProps {
  roomId: string;
  onlineAgents: string[];
}

async function dialogueRpc(method: string, params: Record<string, unknown>) {
  const res = await apiFetch("/a2a/dialogue-rpc", {
    method: "POST",
    body: JSON.stringify({
      jsonrpc: "2.0",
      method,
      params,
      id: Date.now(),
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error("暂时无法连接对话服务，请稍后重试。");
  if (data.error) throw new Error(data.error.message ?? "操作未完成，请重试。");
  return data.result;
}

export function DialoguePanel({ roomId, onlineAgents }: DialoguePanelProps) {
  const fieldId = useId();
  const topicId = `${fieldId}-topic`;
  const initiatorId = `${fieldId}-initiator`;
  const participantId = `${fieldId}-participant`;
  const maxTurnsId = `${fieldId}-max-turns`;
  const injectId = `${fieldId}-inject`;
  const [topic, setTopic] = useState("");
  const [initiator, setInitiator] = useState(onlineAgents[0] ?? "");
  const [participant, setParticipant] = useState(onlineAgents[1] ?? "");
  const [maxTurns, setMaxTurns] = useState(6);
  const [loop, setLoop] = useState<MessageLoopState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [injectText, setInjectText] = useState("");
  const pollRef = useRef<number | null>(null);
  const inFlightRef = useRef(false);
  const mountedRef = useRef(true);

  const allParticipants = 2; // initiator + participant
  const bounds = resolveDialogueBounds(maxTurns, onlineAgents.length);
  const emptyHint = computePanelEmptyState("dialogue", { onlineAgentCount: onlineAgents.length });

  const stopPolling = () => {
    if (pollRef.current !== null) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, []);

  useEffect(() => {
    if (!onlineAgents.includes(initiator)) setInitiator(onlineAgents[0] ?? "");
    if (!onlineAgents.includes(participant) || participant === initiator) {
      setParticipant(onlineAgents.find((a) => a !== initiator) ?? "");
    }
  }, [onlineAgents, initiator, participant]);

  async function startDialogue() {
    if (!topic.trim()) return;
    if (inFlightRef.current) return;
    const check = validateDialogueTopic(topic, initiator, participant, onlineAgents);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    inFlightRef.current = true;
    setLoading(true);
    setError("");
    try {
      const result = await dialogueRpc("dialogues/run", {
        room_id: roomId,
        initiator_agent: check.initiator,
        participants: [check.participant],
        topic: check.topic,
        max_turns: bounds.turns,
      });
      if (!mountedRef.current) return;
      const dialogueId = result.dialogue_id;
      setLoop({
        loop_id: dialogueId,
        room_id: roomId,
        topic: check.topic,
        status: "active",
        current_round: 0,
        max_turns: result.max_turns,
        turns: [],
      });
      stopPolling();
      pollRef.current = window.setInterval(async () => {
        try {
          const status = await dialogueRpc("dialogues/status", { dialogue_id: dialogueId });
          if (!mountedRef.current) return;
          if (status) {
            setLoop((prev) => prev ? {
              ...prev,
              status: status.status,
              current_round: Math.floor((status.turns?.length ?? 0) / allParticipants),
              turns: (status.turns ?? []).map((t: Record<string, unknown>, index: number) => ({
                agent_name: t.agent as string,
                content: t.content as string,
                turn_number: index + 1,
                signals_consensus: t.consensus as boolean,
                conflicts: [],
                timestamp: new Date().toISOString(),
              })),
            } : null);
            if (status.status !== "active") stopPolling();
          }
        } catch { /* 瞬时轮询失败，下一拍重试 */ }
      }, 5000);
    } catch (err) {
      if (mountedRef.current) setError(err instanceof Error ? err.message : "启动失败，请重试。");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }

  async function endDialogue() {
    if (!loop || inFlightRef.current) return;
    inFlightRef.current = true;
    setLoading(true);
    setError("");
    try {
      await dialogueRpc("dialogues/end", { dialogue_id: loop.loop_id });
      if (!mountedRef.current) return;
      setLoop((prev) => prev ? { ...prev, status: "canceled" } : null);
      stopPolling();
    } catch (err) {
      if (mountedRef.current) setError(err instanceof Error ? err.message : "停止失败，请重试。");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }

  async function injectHumanMessage() {
    if (!loop || !injectText.trim()) return;
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setLoading(true);
    setError("");
    try {
      await dialogueRpc("dialogues/inject", {
        dialogue_id: loop.loop_id,
        content: injectText.trim(),
        sender_type: "human",
      });
      if (mountedRef.current) setInjectText("");
    } catch (err) {
      if (mountedRef.current) setError(err instanceof Error ? err.message : "发送失败，请重试。");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }

  async function skipTurn() {
    if (!loop || inFlightRef.current) return;
    inFlightRef.current = true;
    setLoading(true);
    setError("");
    try {
      await dialogueRpc("dialogues/skip", { dialogue_id: loop.loop_id });
    } catch (err) {
      if (mountedRef.current) setError(err instanceof Error ? err.message : "跳过失败，请重试。");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }

  const isActive = loop?.status === "active";

  return (
    <div className="panel-section dialogue-panel">
      {!loop && (
        <>
          <div className="field">
            <label htmlFor={topicId}>对话主题</label>
            <input
              id={topicId}
              className="input"
              maxLength={200}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="例如：设计登录页面方案"
            />
          </div>
          <div className="dialogue-panel__pair">
            <div className="field">
              <label htmlFor={initiatorId}>发起方</label>
              <select id={initiatorId} className="input" value={initiator} onChange={(e) => setInitiator(e.target.value)}>
                {onlineAgents.map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor={participantId}>参与方</label>
              <select id={participantId} className="input" value={participant} onChange={(e) => setParticipant(e.target.value)}>
                {onlineAgents.filter((a) => a !== initiator).map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            </div>
          </div>
          <div className="field">
            <label htmlFor={maxTurnsId}>最大轮数：{bounds.turns}</label>
            <input
              id={maxTurnsId}
              className="dialogue-panel__range"
              type="range"
              min={2}
              max={20}
              value={bounds.turns}
              onChange={(e) => setMaxTurns(Number(e.target.value))}
            />
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void startDialogue()}
            disabled={loading || !topic.trim() || onlineAgents.length < 2}
          >
            <Play size={14} strokeWidth={2} aria-hidden="true" />
            <span>{loading ? "启动中…" : "自动运行对话"}</span>
          </button>
          {onlineAgents.length < 2 && (
            <p className="panel-hint" role="status">{emptyHint.body}</p>
          )}
          {bounds.canStart && <p className="panel-hint" role="status">{bounds.hint}</p>}
        </>
      )}

      {loop && (
        <>
          <div
            role="status"
            aria-live="polite"
            className={`dialogue-status dialogue-panel__status-row dialogue-status--${loop.status === "active" ? "active" : loop.status === "consensus" ? "consensus" : ""}`}
          >
            {isActive ? (
              <>
                <Activity size={14} strokeWidth={2} aria-hidden="true" />
                <span>自动运行中</span>
              </>
            ) : loop.status === "consensus" ? (
              <>
                <CheckCircle2 size={14} strokeWidth={2} aria-hidden="true" />
                <span>已达成共识</span>
              </>
            ) : (
              <>
                <CircleOff size={14} strokeWidth={2} aria-hidden="true" />
                <span>已结束</span>
              </>
            )}
            <span>· 第 ~{loop.current_round}/{loop.max_turns} 轮</span>
          </div>
          <p className="dialogue-panel__topic">{loop.topic}</p>
          <p className="panel-hint">助手回复会实时出现在聊天区。</p>

          {isActive && (
            <>
              <div className="dialogue-panel__controls">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => void skipTurn()} disabled={loading}>
                  <SkipForward size={13} strokeWidth={2} aria-hidden="true" />
                  <span>跳过当前轮</span>
                </button>
                <button type="button" className="btn btn-danger btn-sm" onClick={() => void endDialogue()} disabled={loading}>
                  <Square size={12} strokeWidth={2} aria-hidden="true" />
                  <span>停止对话</span>
                </button>
              </div>
              <div className="field">
                <label htmlFor={injectId}>补充我的意见</label>
                <div className="dialogue-panel__inject">
                  <input
                    id={injectId}
                    className="input"
                    value={injectText}
                    onChange={(e) => setInjectText(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && void injectHumanMessage()}
                    placeholder="输入你的意见或引导方向…"
                  />
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => void injectHumanMessage()}
                    disabled={!injectText.trim() || loading}
                  >
                    发送
                  </button>
                </div>
              </div>
            </>
          )}
          {!isActive && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setLoop(null)}>
              开始新对话
            </button>
          )}
        </>
      )}

      {error && <p className="panel-error" role="alert">{error}</p>}
    </div>
  );
}
