import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Lock, RotateCcw, SendHorizonal, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import {
  PRACTICE_CHIP_OPTIONS,
  advanceStreamSlice,
  derivePracticeStage,
  resolvePracticeConfirmText,
  resolvePracticeReply,
  type PracticeFocusKey,
} from "../lib/domain/onboardingFlow";
import "./ui/glisseCompat";
import "./PracticeRoom.css";

const PRACTICE_DEMO_DISCLAIMER = "这是演示，替身助手不会真的干活，连上真助手后就由它接手。";
const PRACTICE_CTA = "把真的助手接进来";
const PRACTICE_HEADING = "先试 30 秒，不用装任何东西";
const PRACTICE_DONE = "已完成一次对话";
const PRACTICE_DONE_KEY = "mapr-practice-done-v1";
const PRACTICE_INITIAL_ASSISTANT_TEXT = "你好，我是演示助手。先随便点一句下面建议的话试试，我会立刻回你。";

const PRACTICE_STAGE_STEPS = [
  { key: "pick", label: "选一句试派" },
  { key: "replying", label: "看助手回复" },
  { key: "confirm", label: "点确认完成" },
] as const;

interface PracticeTurn {
  role: "user" | "assistant";
  text: string;
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function readPracticeDone(): boolean {
  try {
    return localStorage.getItem(PRACTICE_DONE_KEY) === "1";
  } catch {
    return false;
  }
}

function markPracticeDone(): void {
  try {
    localStorage.setItem(PRACTICE_DONE_KEY, "1");
  } catch {
    return;
  }
}

function clearPracticeDone(): void {
  try {
    localStorage.removeItem(PRACTICE_DONE_KEY);
  } catch {
    return;
  }
}

/**
 * 练习房（P0-1 · Superhuman 60 秒）：纯本地脚本化演示，零网络真派单。
 * 与 Composer 真发送路径完全独立；点选/输入后逐字流式出现（reduced-motion 时整段出现），
 * 助手以选择卡反问一句，点答即标记完成并给出接真助手的 CTA。
 */
export function PracticeRoom({
  onComplete,
  preferredFocus,
}: {
  onComplete?: () => void;
  preferredFocus?: PracticeFocusKey;
}) {
  const [done, setDone] = useState<boolean>(() => readPracticeDone());
  const [turns, setTurns] = useState<PracticeTurn[]>([
    { role: "assistant", text: PRACTICE_INITIAL_ASSISTANT_TEXT },
  ]);
  const [streamed, setStreamed] = useState("");
  const [question, setQuestion] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const timerRef = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  const stage = derivePracticeStage({
    done,
    isStreaming: Boolean(streamed),
    hasQuestion: Boolean(question),
  });

  function finishPractice() {
    if (!done) {
      markPracticeDone();
      setDone(true);
      onComplete?.();
    }
  }

  function resetPractice() {
    window.clearTimeout(timerRef.current);
    clearPracticeDone();
    setDone(false);
    setTurns([{ role: "assistant", text: PRACTICE_INITIAL_ASSISTANT_TEXT }]);
    setStreamed("");
    setQuestion(null);
    setDraft("");
  }

  function assistantReplyFor(prompt: string): string {
    return resolvePracticeReply(prompt);
  }

  function askUser(prompt: string) {
    window.clearTimeout(timerRef.current);
    const reply = assistantReplyFor(prompt);
    setTurns((prev) => [...prev, { role: "user", text: prompt }]);
    const confirmLabel = resolvePracticeConfirmText(prompt);
    setQuestion(null);
    if (prefersReducedMotion()) {
      setTurns((prev) => [...prev, { role: "assistant", text: reply }]);
      setQuestion(confirmLabel);
      return;
    }
    setStreamed("");
    let index = 0;
    const step = () => {
      index += 2;
      const slice = advanceStreamSlice(reply, index - 2, 2);
      setStreamed(slice.text);
      if (!slice.finished) {
        timerRef.current = window.setTimeout(step, 18);
      } else {
        setTurns((prev) => [...prev, { role: "assistant", text: reply }]);
        setStreamed("");
        setQuestion(confirmLabel);
      }
    };
    timerRef.current = window.setTimeout(step, 18);
  }

  function answerQuestion() {
    const chosen = question ?? "就按这三件办";
    setTurns((prev) => [
      ...prev,
      { role: "user", text: chosen },
      { role: "assistant", text: "好，就这么定了。演示先到这里——真助手接进来以后，会在真的房间里接着干。" },
    ]);
    setQuestion(null);
    finishPractice();
  }

  const stageOrder = ["pick", "replying", "confirm", "done"] as const;
  const activeStageIndex = stageOrder.indexOf(stage);

  return (
    <section className="wb-practice pd-card" aria-labelledby="practice-heading" data-practice-stage={stage}>
      <header className="wb-practice__head">
        <div className="wb-practice__title-row">
          <h2 id="practice-heading">{PRACTICE_HEADING}</h2>
          <span className="wb-practice__badge">
            <Lock size={12} strokeWidth={2} aria-hidden="true" />
            <span>本地加密演示</span>
          </span>
        </div>
        <p className="wb-practice__disclaimer">{PRACTICE_DEMO_DISCLAIMER}</p>
        <ol className="wb-practice__stages" aria-label="体验步骤">
          {PRACTICE_STAGE_STEPS.map((item, idx) => {
            const isComplete = stage === "done" || idx < activeStageIndex;
            const isCurrent = item.key === stage;
            return (
              <li
                key={item.key}
                className={`wb-practice__stage${isComplete ? " wb-practice__stage--done" : ""}${isCurrent ? " wb-practice__stage--active" : ""}`}
              >
                <span className="wb-practice__stage-num" aria-hidden="true">{idx + 1}</span>
                <span>{item.label}</span>
              </li>
            );
          })}
        </ol>
      </header>

      <div className="wb-practice__room" role="log" aria-label="练习房对话记录" aria-live="polite">
        {turns.map((turn, index) => (
          <p key={`${turn.role}-${index}`} className={`wb-practice__turn wb-practice__turn--${turn.role}`}>
            <strong>{turn.role === "assistant" && <Sparkles size={11} aria-hidden="true" />}{turn.role === "assistant" ? "演示助手" : "你"}</strong>
            <span>{turn.text}</span>
          </p>
        ))}
        {streamed && (
          <p className="wb-practice__turn wb-practice__turn--assistant wb-practice__turn--streaming">
            <strong>
              <Sparkles size={11} strokeWidth={2} aria-hidden="true" />
              演示助手
            </strong>
            <span>
              {streamed}
              <span className="wb-practice__caret" aria-hidden="true" />
            </span>
          </p>
        )}
      </div>

      {!done && (
        <>
          <div className="wb-practice__chips" role="group" aria-label="建议试试的话">
            {PRACTICE_CHIP_OPTIONS.map((item) => {
              const chip = item.prompt;
              const recommended = preferredFocus === item.focus;
              return (
                <button
                  key={chip}
                  type="button"
                  className="wb-practice__chip"
                  data-focus={item.focus}
                  data-recommended={recommended ? "true" : undefined}
                  onClick={() => askUser(chip)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !(event.nativeEvent as KeyboardEvent).isComposing) {
                      event.preventDefault();
                      askUser(chip);
                    }
                  }}
                >
                  <span className="wb-practice__chip-mention" aria-hidden="true">@助手</span>
                  <span className="wb-practice__chip-text">{chip}</span>
                  {recommended && <span className="wb-practice__chip-tag">推荐</span>}
                </button>
              );
            })}
          </div>

          <form
            className="wb-practice__input-row"
            onSubmit={(event) => {
              event.preventDefault();
              const value = draft.trim();
              if (!value) return;
              setDraft("");
              askUser(value);
            }}
          >
            <label className="wb-practice__sr" htmlFor="practice-input">输入一句话试试</label>
            <input
              id="practice-input"
              className="wb-practice__input"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="输入一句话试试，比如：整理今天的重点"
              aria-describedby="practice-disclaimer-note"
            />
            <button type="submit" className="wb-practice__send" aria-label="发送练习消息" disabled={!draft.trim()}>
              <SendHorizonal size={16} aria-hidden="true" />
              <span>试试</span>
            </button>
          </form>
          <p id="practice-disclaimer-note" className="wb-practice__note">练习只在本机演示，不会真的派单给任何助手。</p>
        </>
      )}

      {question && !done && (
        <div className="wb-practice__question" role="group" aria-label="演示助手反问">
          <p>演示助手问你：{question}？</p>
          <button type="button" className="wb-practice__answer" onClick={answerQuestion}>
            {question}
          </button>
        </div>
      )}

      {done && (
        <div className="wb-practice__done" role="status">
          <p>
            <CheckCircle2 size={16} aria-hidden="true" />
            <span>{PRACTICE_DONE} · {PRACTICE_DEMO_DISCLAIMER}</span>
          </p>
          <div className="wb-practice__done-actions">
            <Link className="ui-button ui-button--primary" to="/helper">
              {PRACTICE_CTA}
            </Link>
            <button type="button" className="ui-button ui-button--ghost ui-button--sm wb-practice__replay" onClick={resetPractice}>
              <RotateCcw size={14} strokeWidth={1.9} aria-hidden="true" />
              <span>再试一次</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
