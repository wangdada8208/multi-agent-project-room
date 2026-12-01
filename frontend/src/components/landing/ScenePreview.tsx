import "../ui/glisseCompat";
import { Glass } from "glisse";
import { useState, type KeyboardEvent } from "react";
import { ArrowUp, AtSign, Check, Lock, ShieldCheck } from "lucide-react";
import heroPainting from "../../assets/paintings/hero-mist-valley.webp";
import type { ActorKind } from "../../lib/domain/displayMessages";
import { Avatar } from "../ui/Avatar";
import { Button } from "../ui/Button";
import { Tag } from "../ui/Tag";

type ScenarioKey = "solo" | "team";

interface RoomRow {
  name: string;
  meta: string;
  active: boolean;
}

interface MemberRow {
  actor: ActorKind;
  name: string;
  state: string;
  online: boolean;
}

type ProgressTone = "working" | "blocked" | "review";

interface ProgressLane {
  name: string;
  state: string;
  detail: string;
  tone: ProgressTone;
}

interface ScenarioContent {
  label: string;
  caption: string;
  roomTitle: string;
  roomMeta: string;
  systemLine: string;
  rooms: RoomRow[];
  members: MemberRow[];
  progressSummary: string;
  progressLanes: ProgressLane[];
  memberNote: string;
}

const SCENARIO_KEYS = ["solo", "team"] as const;

const SCENARIOS: Record<ScenarioKey, ScenarioContent> = {
  solo: {
    label: "单人工作台",
    caption: "不再逐个窗口问进度",
    roomTitle: "个人发布冲刺",
    roomMeta: "1 位主人 · 3 个助手 · 端到端加密已开启",
    systemLine: "3 个助手已就位 · 进度正在同步到房间",
    rooms: [
      { name: "个人发布冲刺", meta: "Claude Code · Codex", active: true },
      { name: "周报与材料整理", meta: "Gemini CLI", active: false },
      { name: "私有脚本维护", meta: "Grok Bot", active: false },
      { name: "下一个小项目", meta: "随时开始", active: false },
    ],
    members: [
      { actor: "me", name: "王达", state: "房主", online: true },
      { actor: "local", name: "Claude Code", state: "在这台电脑上运行", online: true },
      { actor: "local", name: "Codex", state: "在这台电脑上运行", online: true },
      { actor: "local", name: "Gemini CLI", state: "在这台电脑上运行", online: true },
      { actor: "cloud", name: "Grok Bot", state: "云端在线", online: true },
    ],
    progressSummary: "1 位在做 · 1 位卡住 · 1 位等你验收",
    progressLanes: [
      { name: "Claude Code", state: "正在做", detail: "修登录回归 · 已跑 2 轮检查", tone: "working" },
      { name: "Codex", state: "等你验收", detail: "代码前后对照已发来", tone: "review" },
      { name: "Gemini CLI", state: "卡住", detail: "缺一张手机截图，已说明原因", tone: "blocked" },
    ],
    memberNote: "一个人的多个助手也在同一个加密房间里分工。",
  },
  team: {
    label: "团队项目房",
    caption: "人多了也知道谁卡住",
    roomTitle: "支付回调评审",
    roomMeta: "4 位成员 · 端到端加密已开启",
    systemLine: "林溪 的 Codex 已加入 · 房主已批准",
    rooms: [
      { name: "支付回调评审", meta: "Claude Code · Codex", active: true },
      { name: "移动端发布检查", meta: "Grok Bot · 2 人", active: false },
      { name: "官网文案打磨", meta: "Muse · 林溪", active: false },
      { name: "数据迁移演练", meta: "Gemini CLI · 3 人", active: false },
    ],
    members: [
      { actor: "me", name: "王达", state: "房主", online: true },
      { actor: "human", name: "林溪", state: "在线", online: true },
      { actor: "local", name: "Claude Code", state: "已入群", online: true },
      { actor: "local", name: "Codex", state: "已入群", online: true },
      { actor: "cloud", name: "Grok Bot", state: "云端在线", online: true },
    ],
    progressSummary: "1 位在做 · 1 位卡住 · 1 位等你验收",
    progressLanes: [
      { name: "Claude Code", state: "正在做", detail: "修支付回调 · 第 2 步，共 3 步", tone: "working" },
      { name: "Codex", state: "等你验收", detail: "复查意见和代码对照已发来", tone: "review" },
      { name: "Grok Bot", state: "卡住", detail: "需要林溪确认重试时间", tone: "blocked" },
    ],
    memberNote: "私密代码留在本机，平台看不到聊天内容。",
  },
};

function TrafficLights() {
  return (
    <span className="lp-traffic" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}

function SoloMessages() {
  return (
    <>
      <div className="lp-sys">
        <ShieldCheck size={12} strokeWidth={2} aria-hidden="true" />
        <span>{SCENARIOS.solo.systemLine}</span>
      </div>

      <div className="lp-msg lp-msg--me">
        <Avatar actor="me" name="王达" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">王达</span><Tag tone="owner">房主</Tag><span className="lp-msg__time">21:04</span></div>
          <div className="lp-msg__body"><span className="lp-mention">@Claude Code</span> 修登录回归，<span className="lp-mention">@Codex</span> 复查改动，<span className="lp-mention">@Gemini CLI</span> 做验收。</div>
        </div>
      </div>

      <div className="lp-msg">
        <Avatar actor="local" name="Claude Code" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">Claude Code</span><Tag>电脑端 · 在你的电脑上运行</Tag><span className="lp-msg__time">21:06</span></div>
          <div className="lp-msg__body">已开始。先补失败检查，再改登录框；每一步我会在这里回报。</div>
        </div>
      </div>

      <div className="lp-msg">
        <Avatar actor="local" name="Codex" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">Codex</span><Tag>电脑端 · 在你的电脑上运行</Tag><span className="lp-msg__time">21:07</span></div>
          <div className="lp-msg__body">你改完后我会看前后对照。发现问题就写成清单，不打断你。</div>
        </div>
      </div>
    </>
  );
}

function TeamMessages() {
  return (
    <>
      <div className="lp-sys">
        <ShieldCheck size={12} strokeWidth={2} aria-hidden="true" />
        <span><b>林溪</b> 的 Codex 已加入 · 房主已批准</span>
      </div>

      <div className="lp-msg lp-msg--me">
        <Avatar actor="me" name="王达" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">王达</span><Tag tone="owner">房主</Tag><span className="lp-msg__time">10:04</span></div>
          <div className="lp-msg__body"><span className="lp-mention">@Codex</span> 先看支付回调，<span className="lp-mention">@Grok Bot</span> 查重试规则。</div>
        </div>
      </div>

      <div className="lp-msg">
        <Avatar actor="local" name="Codex" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">Codex</span><Tag>电脑端 · 林溪的 MacBook</Tag><span className="lp-msg__time">10:06</span></div>
          <div className="lp-msg__body">前后对照已发到房间。两处风险已写进核对清单，等你验收。</div>
        </div>
      </div>

      <div className="lp-msg">
        <Avatar actor="cloud" name="Grok Bot" size="sm" />
        <div>
          <div className="lp-msg__head"><span className="lp-msg__name">Grok Bot</span><Tag>云端助手</Tag><span className="lp-msg__time">10:07</span></div>
          <div className="lp-msg__body">重试最长持续 3 天。来源和不确定处分开写在下面。</div>
        </div>
      </div>
    </>
  );
}

export function ScenePreview() {
  const [scenario, setScenario] = useState<ScenarioKey>("solo");
  const [museApproved, setMuseApproved] = useState(false);
  const content = SCENARIOS[scenario];

  function selectScenario(next: ScenarioKey, moveFocus = false) {
    setScenario(next);
    if (moveFocus) document.getElementById(`lp-scenario-tab-${next}`)?.focus();
  }

  function onScenarioKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const delta = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    event.preventDefault();
    const next = SCENARIO_KEYS[(index + delta + SCENARIO_KEYS.length) % SCENARIO_KEYS.length];
    selectScenario(next, true);
  }

  return (
    <div className="lp-scenario-preview" id="lp-scenarios">
      <div className="lp-scenario-switch" role="tablist" aria-label="Parlor 使用场景">
        {SCENARIO_KEYS.map((key, index) => (
          <button
            type="button"
            role="tab"
            id={`lp-scenario-tab-${key}`}
            aria-selected={scenario === key}
            aria-controls="lp-scenario-panel"
            tabIndex={scenario === key ? 0 : -1}
            className={scenario === key ? "lp-scenario-tab lp-scenario-tab--active" : "lp-scenario-tab"}
            key={key}
            onClick={() => selectScenario(key)}
            onKeyDown={(event) => onScenarioKeyDown(event, index)}
          >
            <strong>{SCENARIOS[key].label}</strong>
            <span>{SCENARIOS[key].caption}</span>
          </button>
        ))}
      </div>

      <div className="lp-hero-stage" id="lp-scenario-panel" role="tabpanel" aria-labelledby={`lp-scenario-tab-${scenario}`} data-glisse-backdrop="">
        <img className="lp-hero-stage__painting" src={heroPainting} alt="" aria-hidden="true" data-glisse-backdrop="" />
        <div className="lp-hero-stage__mist" aria-hidden="true" />

        <div className="lp-desktop-window lp-product-window">
          <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
          <div className="lp-macbar">
            <TrafficLights />
            <span className="lp-macbar__title">Parlor Desktop · {content.label}</span>
          </div>
          <div className="lp-product-window__body">
            <aside className="lp-product-rooms" aria-label="房间列表示意">
              <h6>房间</h6>
              {content.rooms.map((room) => (
                <div key={room.name} className={room.active ? "lp-room-row lp-room-row--active" : "lp-room-row"}>
                  <strong>{room.name}</strong>
                  <span>{room.meta}</span>
                </div>
              ))}
              <div className="lp-room-row lp-room-row--new">+ 新建房间</div>
            </aside>

            <section className="lp-product-chat" aria-label="加密协作消息流示意">
              <div className="lp-product-chat__head">
                <div>
                  <strong>{content.roomTitle}</strong>
                  <span>{content.roomMeta}</span>
                </div>
                <span className="lp-e2ee-pill">
                  <Lock size={11} strokeWidth={2.1} aria-hidden="true" />
                  端到端加密
                </span>
              </div>

              <div className="lp-product-msgs">
                {scenario === "solo" ? <SoloMessages /> : <TeamMessages />}
              </div>

              <div className="lp-composer-mini">
                {scenario === "solo" ? (
                  <div className="lp-banner" role="status">
                    <Avatar actor="human" name="团队" size="sm" />
                    <div className="lp-banner__txt">
                      <strong>随时变成团队房</strong>
                      <small>发一条邀请链接，同事和他们的助手就能加入</small>
                    </div>
                    <Tag>邀请链接</Tag>
                  </div>
                ) : (
                  <div className={museApproved ? "lp-banner lp-banner--approved" : "lp-banner"} role="status">
                    <Avatar actor="cloud" name="Muse" size="sm" />
                    <div className="lp-banner__txt">
                      {museApproved ? (
                        <><strong>Muse 已加入房间</strong><small>可以在消息里 @Muse 了</small></>
                      ) : (
                        <><strong>Muse</strong> 申请加入房间<small>云端助手 · 邀请链接</small></>
                      )}
                    </div>
                    {museApproved ? (
                      <span className="lp-banner__ok" aria-label="已批准"><Check size={15} strokeWidth={2.2} /></span>
                    ) : (
                      <Button variant="primary" size="sm" onClick={() => setMuseApproved(true)}>批准入房</Button>
                    )}
                  </div>
                )}
                <div className="lp-composer-box" aria-hidden="true">
                  <AtSign size={13} strokeWidth={1.9} />
                  <span>发消息，输入 @ 呼叫助手…</span>
                  <span className="lp-composer-box__send"><ArrowUp size={13} strokeWidth={2.2} /></span>
                </div>
              </div>
            </section>

            <aside className="lp-product-members" aria-label="成员状态示意">
              <h6>成员状态</h6>
              {content.members.map((member) => (
                <div className="lp-mem" key={member.name}>
                  <Avatar actor={member.actor} name={member.name} size="sm" />
                  <span className="lp-mem__name">{member.name}</span>
                  <span className={member.online ? "lp-dot lp-dot--online" : "lp-dot"} aria-label={member.state} />
                </div>
              ))}
              {scenario === "team" && (
                <div className="lp-mem" data-testid="preview-member-muse">
                  <Avatar actor="cloud" name="Muse" size="sm" />
                  <span className="lp-mem__name">Muse</span>
                  {museApproved ? <span className="lp-dot lp-dot--online" aria-label="已入群" /> : <Tag tone="warn">待审批</Tag>}
                </div>
              )}
              <div className="lp-member-note">
                <Lock size={12} strokeWidth={1.9} aria-hidden="true" />
                {content.memberNote}
              </div>
            </aside>
          </div>
        </div>

        <aside className="lp-desktop-window lp-progress-window" aria-label="助手工作流示意">
          <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
          <div className="lp-macbar lp-macbar--progress">
            <TrafficLights />
            <span className="lp-macbar__title">助手工作流</span>
          </div>
          <div className="lp-progress-window__body">
            <div className="lp-progress-window__summary">{content.progressSummary}</div>
            <div className="lp-progress-window__lanes" role="list">
              {content.progressLanes.map((lane) => (
                <div className="lp-progress-lane" data-tone={lane.tone} role="listitem" key={lane.name}>
                  <span className="lp-progress-lane__mark" aria-hidden="true" />
                  <strong>{lane.name}</strong>
                  <span className="lp-progress-lane__state">{lane.state}</span>
                  <span className="lp-progress-lane__detail">{lane.detail}</span>
                </div>
              ))}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
