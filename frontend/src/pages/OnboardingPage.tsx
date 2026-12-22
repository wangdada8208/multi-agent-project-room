import { AppQueryProvider } from "../lib/appQueryClient";
import "../components/ui/glisseCompat";
import { useQueries, useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Check, LayoutGrid, Link2 } from "lucide-react";
import { ParlorBadge } from "../components/BrandMark";
import { Button } from "../components/ui/Button";
import { useErrorShake } from "../components/ui/formErrors";
import type { RoomPermissionMember } from "../hubContracts.generated";
import { fetchRooms } from "../lib/api";
import { apiJson } from "../lib/apiError";
import { listRoomSeats } from "../lib/localHelper";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import {
  buildEncryptionReassurance,
  summarizeAutonomyMatrix,
} from "../lib/domain/agentSteeringAutonomyTrust";
import {
  ONBOARDING_SCENARIOS,
  countCompletedSteps,
  resolveNextOnboardingAction,
  type OnboardingScenarioKey,
} from "../lib/domain/onboardingFlow";
import { useAuthStore } from "../stores/authStore";
import "../components/rooms/Rooms.css";

const PracticeRoom = lazy(() => import("../components/PracticeRoom").then((m) => ({ default: m.PracticeRoom })));

/** 解析用户粘贴的邀请链接（支持完整 URL 或 /rooms/:id?invite=... 路径），仅放行安全的站内房间路径。 */
export function parseInviteLinkTarget(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  let pathname = "";
  let search = "";
  if (trimmed.startsWith("/")) {
    const idx = trimmed.indexOf("?");
    pathname = idx >= 0 ? trimmed.slice(0, idx) : trimmed;
    search = idx >= 0 ? trimmed.slice(idx) : "";
  } else if (/^https?:\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      pathname = parsed.pathname;
      search = parsed.search;
    } catch {
      return null;
    }
  } else {
    return null;
  }

  const match = pathname.match(/^\/rooms\/([^/?#]+)\/?$/);
  if (!match) return null;
  const roomId = match[1];
  const invite = new URLSearchParams(search).get("invite")?.trim();
  try {
    if (/^\.{1,2}$/.test(decodeURIComponent(roomId))) return null;
    const basePath = `/rooms/${encodeURIComponent(decodeURIComponent(roomId))}`;
    return invite ? `${basePath}?invite=${encodeURIComponent(invite)}` : basePath;
  } catch {
    return null;
  }
}

export interface OnboardingProgress {
  roomCount: number;
  hasAgentSeat: boolean;
  hasInvitedMember: boolean;
  isLoading: boolean;
  allComplete: boolean;
  firstRoomId: string | null;
}

export interface OnboardingStep {
  key: "room" | "agent" | "invite";
  index: 1 | 2 | 3;
  label: string;
  done: boolean;
}

const emptyProgress: OnboardingProgress = {
  roomCount: 0,
  hasAgentSeat: false,
  hasInvitedMember: false,
  isLoading: false,
  allComplete: false,
  firstRoomId: null,
};

const ONBOARDING_DISMISSED_KEY = "mapr-onboarding-dismissed";

export function isOnboardingDismissed(): boolean {
  try {
    return localStorage.getItem(ONBOARDING_DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

export function markOnboardingDismissed(): void {
  try {
    localStorage.setItem(ONBOARDING_DISMISSED_KEY, "1");
  } catch {
    return;
  }
}

type OnboardingScenario = OnboardingScenarioKey;

const scenarioCopy = ONBOARDING_SCENARIOS;

type RoomPermissionsResponse = {
  members?: Array<Pick<RoomPermissionMember, "user_id" | "user_type">>;
};

export function useOnboardingProgress(enabled = true): OnboardingProgress {
  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchRooms,
    enabled,
  });
  const rooms = roomsQuery.data ?? [];

  const seatQueries = useQueries({
    queries: rooms.map((room) => ({
      queryKey: ["rooms", room.id, "seats"],
      queryFn: () => listRoomSeats(room.id),
      staleTime: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const permissionQueries = useQueries({
    queries: rooms.map((room) => ({
      queryKey: ["rooms", room.id, "permissions"],
      queryFn: () => apiJson<RoomPermissionsResponse>(`/api/v1/rooms/${encodeURIComponent(room.id)}/permissions`),
      staleTime: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const hasAgentSeat = seatQueries.some((query) =>
    (query.data ?? []).some((seat) => seat.group_status !== "removed"),
  );
  const hasInvitedMember = permissionQueries.some((query) => {
    const humans = (query.data?.members ?? []).filter((member) => member.user_type !== "agent");
    return humans.length > 1;
  });
  const detailLoading = rooms.length > 0 && (
    seatQueries.some((query) => query.isPending) || permissionQueries.some((query) => query.isPending)
  );
  const roomCount = rooms.length;
  const allComplete = roomCount > 0 && hasAgentSeat && hasInvitedMember;

  return {
    roomCount,
    hasAgentSeat,
    hasInvitedMember,
    isLoading: roomsQuery.isLoading || detailLoading,
    allComplete,
    firstRoomId: rooms[0]?.id ?? null,
  };
}

export function onboardingSteps(progress: Pick<OnboardingProgress, "roomCount" | "hasAgentSeat" | "hasInvitedMember">): OnboardingStep[] {
  return [
    { key: "room", index: 1, label: "开第一个房间", done: progress.roomCount > 0 },
    { key: "agent", index: 2, label: "接入一个助手", done: progress.hasAgentSeat },
    { key: "invite", index: 3, label: "邀请一位同事", done: progress.hasInvitedMember },
  ];
}

function ProgressSteps({ steps }: { steps: OnboardingStep[] }) {
  const currentKey = steps.find((step) => !step.done)?.key;
  const doneCount = countCompletedSteps(steps);
  return (
    <ol
      className="wb-onb-progress"
      aria-label={`新手进度（已完成 ${doneCount}/${steps.length}）`}
      data-progress-done={doneCount}
      data-progress-total={steps.length}
    >
      {steps.map((step) => {
        const active = step.key === currentKey;
        return (
          <li
            key={step.key}
            aria-current={active ? "step" : undefined}
            className={`wb-onb-progress__step${step.done ? " wb-onb-progress__step--done" : ""}${active ? " wb-onb-progress__step--active" : ""}`}
            aria-label={`第 ${step.index} 步：${step.label}，${step.done ? "已完成" : "未完成"}`}
          >
            <span className="wb-onb-progress__index" aria-hidden="true">
              {step.done ? <Check size={11} strokeWidth={2.4} /> : step.index}
            </span>
            {step.label}
          </li>
        );
      })}
    </ol>
  );
}

function DismissButton({ onDismiss }: { onDismiss?: () => void }) {
  if (!onDismiss) return null;
  return (
    <Button type="button" variant="ghost" size="sm" onClick={onDismiss}>
      我知道了，收起引导
    </Button>
  );
}

export interface OnboardingViewProps {
  embedded?: boolean;
  onStartTemplate?: () => void;
  onDismiss?: () => void;
  progress?: OnboardingProgress;
}

export function OnboardingView({ embedded = false, onStartTemplate, onDismiss, progress = emptyProgress }: OnboardingViewProps) {
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const userName = user?.display_name || user?.username || "你";
  const [inviteInput, setInviteInput] = useState("");
  const [inviteError, setInviteError] = useState("");
  const [inviteShakeKey, setInviteShakeKey] = useState(0);
  const [scenario, setScenario] = useState<OnboardingScenario>("solo");
  const inviteInputRef = useRef<HTMLInputElement | null>(null);
  const inviteFormRef = useErrorShake<HTMLFormElement>(Boolean(inviteError), inviteShakeKey);
  const steps = onboardingSteps(progress);
  const nextAction = resolveNextOnboardingAction(progress);

  function handleTemplateClick() {
    if (onStartTemplate) {
      onStartTemplate();
    } else {
      navigate("/home?create=1");
    }
  }

  function handleInviteSubmit(event: FormEvent) {
    event.preventDefault();
    const target = parseInviteLinkTarget(inviteInput);
    if (!target) {
      setInviteError("请粘贴有效的房间邀请链接（直接粘贴同事发给你的完整链接）");
      setInviteShakeKey((count) => count + 1);
      inviteInputRef.current?.focus();
      inviteInputRef.current?.select();
      return;
    }
    setInviteError("");
    navigate(target);
  }

  if (progress.allComplete) {
    return (
      <section className="wb-onb-next wb-onb-next--done pd-card" aria-label="新手进度">
        <div className="wb-onb-next__copy">
          <h2>新手设置已完成</h2>
          <p>房间、助手和同事都已经准备好了。</p>
          <ProgressSteps steps={steps} />
        </div>
        <div className="wb-onb-next__actions">
          <Link to="/home" className="ui-button ui-button--secondary ui-button--sm">返回房间</Link>
          <DismissButton onDismiss={onDismiss} />
        </div>
      </section>
    );
  }

  if (progress.roomCount > 0) {
    return (
      <section className="wb-onb-next pd-card" aria-label="新手进度">
        <div className="wb-onb-next__copy">
          <h2>继续完成新手设置</h2>
          <p>完成后，你就能和助手、同事在同一个房间里协作。</p>
          <ProgressSteps steps={steps} />
        </div>
        <div className="wb-onb-next__actions">
          <Link to={nextAction.href} className="ui-button ui-button--primary ui-button--sm">
            {nextAction.label}
            <ArrowRight size={14} strokeWidth={2} aria-hidden="true" />
          </Link>
          <DismissButton onDismiss={onDismiss} />
        </div>
      </section>
    );
  }

  const HeadingTag = embedded ? "h2" : "h1";

  return (
    <div
      className={embedded ? "wb-onb wb-onb--embedded pd-card" : "wb-onb pd-card"}
      data-onboarding-scenario={scenario}
    >
      <div className="wb-onb__title-row">
        <div>
          <HeadingTag>欢迎，{userName}。{scenarioCopy[scenario].heading}</HeadingTag>
          <p className="wb-onb__lead">{scenarioCopy[scenario].lead}</p>
        </div>
        <DismissButton onDismiss={onDismiss} />
      </div>

      <div className="wb-onb-scenarios" role="radiogroup" aria-label="选择使用方式">
        {([
          { value: "solo" as const, title: "一个人先开始", detail: "先带自己的多个助手干活" },
          { value: "team" as const, title: "和同事一起", detail: "随时拉同事进同一间房" },
        ]).map((option) => (
          <label key={option.value} className={`wb-onb-scenario${scenario === option.value ? " wb-onb-scenario--on" : ""}`}>
            <input
              type="radio"
              name="onboarding-scenario"
              value={option.value}
              checked={scenario === option.value}
              onChange={() => setScenario(option.value)}
            />
            <span>
              <strong>{option.title}</strong>
              <small>{option.detail}</small>
            </span>
          </label>
        ))}
      </div>
      <p className="wb-onb-scenario-hint" aria-live="polite">{scenarioCopy[scenario].hint}</p>
      <p className="wb-onb-scenario-hint">
        {buildEncryptionReassurance({ encrypted: true, ready: true }).headline}
        {" · "}
        {summarizeAutonomyMatrix().find((row) => row.tier === "ask_first")?.title ?? "重要动作先问你"}
      </p>

      <Suspense fallback={null}><PracticeRoom /></Suspense>

      <ProgressSteps steps={steps} />

      <div className="wb-onb-primary-action">
        <Button type="button" variant="primary" size="lg" onClick={handleTemplateClick}>
          <LayoutGrid size={17} strokeWidth={1.9} aria-hidden="true" />
          用模板开第一个房间
        </Button>
      </div>

      <form ref={inviteFormRef} className="wb-onb-invite t-error-shake" onSubmit={handleInviteSubmit}>
        <Link2 size={16} strokeWidth={1.8} aria-hidden="true" />
        <span className="wb-onb-invite__label">收到了邀请链接？</span>
        <input
          ref={inviteInputRef}
          className="wb-onb-invite__input"
          value={inviteInput}
          onChange={(e) => {
            setInviteInput(e.target.value);
            if (inviteError) setInviteError("");
          }}
          placeholder="粘贴邀请链接，直接进入对应房间"
          aria-label="粘贴邀请链接"
          aria-invalid={inviteError ? "true" : undefined}
          aria-describedby={inviteError ? "onboarding-invite-error" : undefined}
        />
        <Button type="submit" variant="secondary" size="sm" disabled={!inviteInput.trim()}>
          粘贴邀请链接加入
        </Button>
      </form>
      {inviteError && (
        <p className="wb-onb-invite__error t-alert-reveal" id="onboarding-invite-error" role="alert">
          {inviteError}
        </p>
      )}
    </div>
  );
}

function OnboardingPageContent() {
  useDocumentTitle("开始使用 · Parlor");
  const progress = useOnboardingProgress();
  return (
    <div className="wb-onb-shell" data-glisse-backdrop="">
      <header className="wb-onb-shell__top">
        <Link to="/home" className="wb-onb-shell__brand">
          <span className="wb-onb-shell__mark" aria-hidden="true">
            <ParlorBadge size={26} />
          </span>
          <span>Parlor</span>
        </Link>
        <Link to="/home" className="ui-button ui-button--ghost ui-button--sm">
          返回房间
        </Link>
      </header>
      <main className="wb-onb-shell__center">
        <OnboardingView progress={progress} />
      </main>
    </div>
  );
}

export function OnboardingPage() {
  return <AppQueryProvider><OnboardingPageContent /></AppQueryProvider>;
}

export default OnboardingPage;
