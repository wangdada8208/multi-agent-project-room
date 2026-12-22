import { Check, Lock, Pause, Play, SquareTerminal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { awaitFontsReady } from "../lib/ui-generation/helpers";
import { scan, type UIGenerationHandle } from "../lib/ui-generation/ui-generation";
import { AssistantBrand } from "./agents/CloudAgentCard";
import { normalizeHelperIntroSteps } from "../domain/roomWorkstreamAndAttachmentUx";
import "./HelperIntroDemo.css";

type DemoStepId = "discover" | "pair" | "collaborate";

type DemoStep = {
  id: DemoStepId;
  label: string;
  title: string;
  body: string;
  durationMs: number;
};

const RAW_DEMO_STEPS: readonly [DemoStep, DemoStep, DemoStep] = [
  {
    id: "discover",
    label: "发现",
    title: "找到电脑上的助手",
    body: "Parlor 会先查看这台电脑，自动找到已经装好的 Claude Code、Codex 和 Gemini CLI。",
    durationMs: 4200,
  },
  {
    id: "pair",
    label: "配对",
    title: "点一下加入加密房间",
    body: "确认配对后，助手就能进入你选好的房间。不需要手动复制钥匙或房间地址。",
    durationMs: 3600,
  },
  {
    id: "collaborate",
    label: "协作",
    title: "在房间里一起协作",
    body: "助手会在房间里接任务、回消息、互相补位。聊天内容经过加密，只给房间成员看。",
    durationMs: 5200,
  },
];

const NORMALIZED_DEMO_STEPS = normalizeHelperIntroSteps(RAW_DEMO_STEPS);
const DEMO_STEPS: readonly DemoStep[] = NORMALIZED_DEMO_STEPS.map((step) => ({
  id: step.id as DemoStepId,
  label: step.label,
  title: step.title,
  body: step.body,
  durationMs: step.durationMs,
}));

const ASSISTANTS = ["Claude Code", "Codex", "Gemini CLI"] as const;

const HUMAN_MEMBERS = ["我", "林蔚"] as const;
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

const ASSISTANT_STATUS: Record<DemoStepId, string> = {
  discover: "已发现",
  pair: "正在配对",
  collaborate: "已加入",
};

function readReducedMotion() {
  return typeof window !== "undefined"
    && typeof window.matchMedia === "function"
    && window.matchMedia(REDUCED_MOTION_QUERY).matches;
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(readReducedMotion);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia(REDUCED_MOTION_QUERY);
    const update = () => setReduced(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  return reduced;
}

function stepAfter(step: DemoStep) {
  const index = DEMO_STEPS.indexOf(step);
  return DEMO_STEPS[(index + 1) % DEMO_STEPS.length];
}

function DevicePane({ step, scanning }: { step: DemoStep; scanning: boolean }) {
  const paneRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!scanning) return undefined;
    const el = paneRef.current;
    if (!el) return undefined;
    let cancelled = false;
    let run: UIGenerationHandle | null = null;
    void awaitFontsReady().then(() => {
      if (cancelled) return;
      run = scan(el);
    });
    return () => {
      cancelled = true;
      run?.cancel();
    };
  }, [scanning]);

  return (
    <section ref={paneRef} className="helper-intro__panel helper-intro__device">
      <header className="helper-intro__panel-head">
        <span className="helper-intro__panel-title">
          <SquareTerminal size={14} strokeWidth={1.8} />
          这台电脑
        </span>
        <span className="helper-intro__panel-meta">自动发现</span>
      </header>
      <div className="helper-intro__assistant-list">
        {ASSISTANTS.map((assistant) => (
          <div className="helper-intro__assistant-row" key={assistant}>
            <span className="helper-intro__assistant-icon"><AssistantBrand name={assistant} size={24} fallback={SquareTerminal} /></span>
            <span className="helper-intro__assistant-copy">
              <strong>{assistant}</strong>
              <small>在这台电脑上</small>
            </span>
            <span className="helper-intro__assistant-status">
              {step.id === "collaborate" && <Check size={11} strokeWidth={2.4} />}
              {ASSISTANT_STATUS[step.id]}
            </span>
          </div>
        ))}
      </div>
      <div className="helper-intro__mock-action">
        {step.id === "collaborate" && <Check size={13} strokeWidth={2.2} />}
        {step.id === "collaborate" ? `${ASSISTANTS.length} 位助手已加入` : "一键加入加密房间"}
      </div>
    </section>
  );
}

function RoomPane({ step }: { step: DemoStep }) {
  const memberCount = HUMAN_MEMBERS.length + (step.id === "collaborate" ? ASSISTANTS.length : 0);

  return (
    <section className="helper-intro__panel helper-intro__room">
      <header className="helper-intro__panel-head">
        <span className="helper-intro__panel-title">
          <Lock size={13} strokeWidth={2} />
          项目讨论
        </span>
        <span className="helper-intro__panel-meta">加密房间 · {memberCount} 位成员</span>
      </header>
      <div className="helper-intro__members">
        {HUMAN_MEMBERS.map((name) => (
          <div className="helper-intro__member" key={name}>
            <span className={`helper-intro__member-avatar${name === "我" ? " helper-intro__member-avatar--me" : ""}`}>{name.slice(0, 1)}</span>
            <span>{name}</span>
          </div>
        ))}
        {ASSISTANTS.map((assistant) => (
          <div className="helper-intro__member helper-intro__member--assistant" key={assistant}>
            <span className="helper-intro__member-avatar helper-intro__member-avatar--assistant">
              <SquareTerminal size={10} strokeWidth={2} />
            </span>
            <span>{assistant}</span>
          </div>
        ))}
      </div>
      <div className="helper-intro__room-footer">
        <div className="helper-intro__waiting">
          <span>助手加入后，会在这里回复和协作</span>
        </div>
        <div className="helper-intro__chat">
          <p>
            <strong>Claude Code</strong>
            <span>我先整理方案。</span>
          </p>
          <p>
            <strong>Codex</strong>
            <span>我来检查遗漏。</span>
          </p>
          <div className="helper-intro__privacy">
            <Lock size={11} strokeWidth={2} />
            聊天内容只给房间成员看
          </div>
        </div>
      </div>
    </section>
  );
}

export function HelperIntroDemo() {
  const reducedMotion = useReducedMotion();
  const [activeStep, setActiveStep] = useState<DemoStep>(() => reducedMotion ? DEMO_STEPS[2] : DEMO_STEPS[0]);
  const [playing, setPlaying] = useState(() => !reducedMotion);

  useEffect(() => {
    if (!reducedMotion) return;
    setActiveStep(DEMO_STEPS[2]);
    setPlaying(false);
  }, [reducedMotion]);

  useEffect(() => {
    if (!playing || reducedMotion) return;
    const timer = window.setTimeout(() => {
      setActiveStep((current) => stepAfter(current));
    }, activeStep.durationMs);
    return () => window.clearTimeout(timer);
  }, [activeStep, playing, reducedMotion]);

  return (
    <div className="helper-intro">
      <div className="helper-intro__card">
        <div className="helper-intro__copy" aria-live="polite">
          <div className="helper-intro__copy-text" key={activeStep.id}>
            <h4>{activeStep.title}</h4>
            <p>{activeStep.body}</p>
          </div>
        </div>

        <div className="helper-intro__scene" data-step={activeStep.id} aria-hidden="true">
          <DevicePane step={activeStep} scanning={activeStep.id === "discover" && playing && !reducedMotion} />
          <div className="helper-intro__connector">
            <span className="helper-intro__connector-dot" />
          </div>
          <RoomPane step={activeStep} />
        </div>

        <div className="helper-intro__controls">
          <div className="helper-intro__steps" role="group" aria-label="选择演示步骤">
            {DEMO_STEPS.map((step, index) => (
              <button
                aria-current={step.id === activeStep.id ? "step" : undefined}
                aria-label={`查看第 ${index + 1} 步：${step.title}`}
                className="helper-intro__step"
                key={step.id}
                onClick={() => {
                  setActiveStep(step);
                  setPlaying(false);
                }}
                type="button"
              >
                <span className="helper-intro__step-number" aria-hidden="true">{index + 1}</span>
                <span>{step.label}</span>
              </button>
            ))}
          </div>
          {reducedMotion ? (
            <p className="helper-intro__motion-note">已按系统设置直接显示最终结果</p>
          ) : (
            <button
              className="helper-intro__play"
              onClick={() => setPlaying((current) => !current)}
              type="button"
            >
              {playing ? <Pause size={13} strokeWidth={2.2} /> : <Play size={13} strokeWidth={2.2} />}
              {playing ? "暂停演示" : "播放演示"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
