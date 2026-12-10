import { useEffect, useRef, useState } from "react";
import { CheckCircle2, SendHorizonal } from "lucide-react";
import { Link } from "react-router-dom";
import "./ui/glisseCompat";
const PRACTICE_DEMO_DISCLAIMER = "这是演示，替身助手不会真的干活，连上真助手后就由它接手。";
const PRACTICE_CTA = "把真的助手接进来";
const PRACTICE_HEADING = "先试 30 秒，不用装任何东西";
const PRACTICE_DONE = "已完成一次对话";
import "./PracticeRoom.css";

const PRACTICE_DONE_KEY = "mapr-practice-done-v1";

const PROMPT_CHIPS = [
  "帮我把这周待办理成一张清单",
  "开会前帮我准备三句开场白",
  "总结一下刚才聊的重点",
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

/**
 * 练习房（P0-1 · Superhuman 60 秒）：纯本地脚本化演示，零网络真派单。
 * 与 Composer 真发送路径完全独立；点选/输入后逐字流式出现（reduced-motion 时整段出现），
 * 助手以选择卡反问一句，点答即标记完成并给出接真助手的 CTA。
 */
export function PracticeRoom({ onComplete }: { onComplete?: () => void }) {
  const [done, setDone] = useState<boolean>(() => readPracticeDone());
  const [turns, setTurns] = useState<PracticeTurn[]>([
    { role: "assistant", text: "你好，我是演示助手。先随便点一句下面建议的话试试，我会立刻回你。" },
  ]);
  const [streamed, setStreamed] = useState("");
  const [question, setQuestion] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const timerRef = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  function finishPractice() {
    if (!done) {
      markPracticeDone();
      setDone(true);
      onComplete?.();
    }
  }

  function assistantReplyFor(prompt: string): string {
    if (prompt.includes("清单")) return "好的，我先按演示给你列三件：先把最急的一件写清楚，再拆成下一步，最后留一个确认时间。清单我已经放进演示房了，你看看顺不顺手。";
    if (prompt.includes("开场白")) return "好的，开场白可以这样开：先说今天要解决什么，再说需要谁配合，最后约好什么时候确认。演示版我先写了三句，你点下面就能直接用。";
    if (prompt.includes("总结")) return "好的，我把刚才聊的重点浓缩成三句：目标是什么、卡在哪里、下一步谁来做。演示房里已经贴好摘要卡了。";
    return `收到：「${prompt}」我先按演示回你一句——这件事可以拆成三步，先做第一步，我在这里等你确认。`;
  }

  function askUser(prompt: string) {
    const reply = assistantReplyFor(prompt);
    setTurns((prev) => [...prev, { role: "user", text: prompt }]);
    setQuestion(null);
    if (prefersReducedMotion()) {
      setTurns((prev) => [...prev, { role: "assistant", text: reply }]);
      setQuestion("就按这三件办");
      return;
    }
    setStreamed("");
    let index = 0;
    const step = () => {
      index += 2;
      const slice = reply.slice(0, index);
      setStreamed(slice);
      if (index < reply.length) {
        timerRef.current = window.setTimeout(step, 18);
      } else {
        setTurns((prev) => [...prev, { role: "assistant", text: reply }]);
        setStreamed("");
        setQuestion("就按这三件办");
      }
    };
    timerRef.current = window.setTimeout(step, 18);
  }

  function answerQuestion() {
    setTurns((prev) => [...prev, { role: "user", text: "就按这三件办" }, { role: "assistant", text: "好，就这么定了。演示先到这里——真助手接进来以后，会在真的房间里接着干。" }]);
    setQuestion(null);
    finishPractice();
  }

  return (
    <section className="wb-practice pd-card" aria-labelledby="practice-heading">
      <header className="wb-practice__head">
        <h2 id="practice-heading">{PRACTICE_HEADING}</h2>
        <p className="wb-practice__disclaimer">{PRACTICE_DEMO_DISCLAIMER}</p>
      </header>

      <div className="wb-practice__room" role="log" aria-label="练习房对话记录" aria-live="polite">
        {turns.map((turn, index) => (
          <p key={`${turn.role}-${index}`} className={`wb-practice__turn wb-practice__turn--${turn.role}`}>
            <strong>{turn.role === "assistant" ? "演示助手" : "你"}</strong>
            <span>{turn.text}</span>
          </p>
        ))}
        {streamed && (
          <p className="wb-practice__turn wb-practice__turn--assistant">
            <strong>演示助手</strong>
            <span>{streamed}</span>
          </p>
        )}
      </div>

      {!done && (
        <>
          <div className="wb-practice__chips" role="group" aria-label="建议试试的话">
            {PROMPT_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                className="wb-practice__chip"
                onClick={() => askUser(chip)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !(event.nativeEvent as KeyboardEvent).isComposing) {
                    event.preventDefault();
                    askUser(chip);
                  }
                }}
              >
                {chip}
              </button>
            ))}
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
              placeholder="输入一句话，看看演示助手怎么回"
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
          <Link className="ui-button ui-button--primary" to="/helper">
            {PRACTICE_CTA}
          </Link>
        </div>
      )}
    </section>
  );
}
