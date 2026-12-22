import { ArrowDown, LockKeyhole, MessageCircle } from "lucide-react";
import { Link } from "react-router-dom";
import type { RoomStatusView } from "../../lib/domain/roomStatusView";
import { CopyButton } from "../CopyButton";
import { XmtpUnlock } from "../XmtpUnlock";
import { Button } from "../ui/Button";
import { buildRoomStatusHeadline } from "../../domain/roomStreamAndCreationUx";
import "./MessageStream.css";

const labels = {
  awaitingApproval: ["入房申请已提交，等待房主批准", "批准后，房主这里会自动让你看到加密聊天。"],
  awaitingAdd: ["这台设备的钥匙已登记", "房主在线时会自动把你加入私密对话（约 5 秒）。"],
  notInGroup: ["这台设备还看不到房间里的加密聊天", "请向房主索取邀请链接，或把这台设备的入场地址发给房主。"],
};


export interface InviteRelayProgress {
  approvalPassed: boolean;
  deviceKeyRegistered: boolean;
  groupConfirmed: boolean;
  checking: boolean;
  lastError?: string | null;
  onCheckNow?: () => void;
}

function RelaySteps({ relay }: { relay: InviteRelayProgress }) {
  const steps = [
    { label: "审批通过", done: relay.approvalPassed },
    { label: "设备钥匙已登记", done: relay.deviceKeyRegistered },
    { label: "等待加密群确认", done: relay.groupConfirmed },
  ];
  return <div className="wb-relay-steps">
    <ol className="wb-relay-steps__list">
      {steps.map((step, index) => {
        const current = !step.done && steps.slice(0, index).every((item) => item.done);
        const stateClass = step.done ? " wb-relay-step--done" : current ? " wb-relay-step--current" : "";
        return <li key={step.label} className={`wb-relay-step${stateClass}`}>
          <span className="wb-relay-step__badge" aria-hidden="true">{step.done ? "✓" : index + 1}</span>
          <span>{step.label}{current && relay.checking ? "：正在检查" : current ? "：等待中" : step.done ? "：已完成" : ""}</span>
        </li>;
      })}
    </ol>
    {relay.lastError && <p role="alert" className="wb-relay-steps__error">上次检查没有成功：{relay.lastError}</p>}
    {relay.onCheckNow && <div className="wb-actions">
      <Button className="wb-relay-steps__check" size="sm" variant="secondary" loading={relay.checking} onClick={relay.onCheckNow} style={{ minHeight: 44 }}>立即检查</Button>
    </div>}
  </div>;
}

export function RoomStatusCard({ view, address, roomId, accepted, binding, canBind, isOwner, hasOtherMembers, onUnlock, onBind, onReconnect, onRetryInvite, onInvite, starters, onStarter, inviteRelay }: {
  view: RoomStatusView;
  address: string;
  roomId: string;
  accepted: boolean;
  binding: boolean;
  canBind: boolean;
  isOwner: boolean;
  hasOtherMembers: boolean;
  onUnlock: (key: string) => void;
  onBind: () => void;
  onReconnect: () => void;
  onRetryInvite?: () => void;
  onInvite: () => void;
  starters: string[];
  onStarter?: (text: string) => void;
  inviteRelay?: InviteRelayProgress;
}) {
  const addressDetails = address ? <details><summary>我的入场地址（技术信息）</summary><code>{address}</code> <CopyButton text={address} label="复制我的加密地址" /></details> : null;

  switch (view.kind) {
    case "locked":
      return <div className="wb-unlock">
        {accepted && <div className="wb-notice">房间权限已开通。用口令打开这台设备上的房间锁后，系统会为你登记入房。</div>}
        <XmtpUnlock onUnlock={onUnlock} />
      </div>;
    case "connecting":
      return <section className="wb-status wb-skeleton" role="status" data-status-headline={buildRoomStatusHeadline("connecting")}>
        <strong>正在连接加密对话…</strong>
        <p>通常只需要几秒。如果 15 秒内没有成功，页面会给出原因和“重试连接”。你的口令只留在这台浏览器。</p>
        <i /><i /><i />
      </section>;
    case "enableGroup":
    case "waitForGroup":
      return <section className="wb-status" role={binding ? "status" : undefined} data-status-headline={view.kind === "enableGroup" ? buildRoomStatusHeadline("enableGroup", { binding }) : buildRoomStatusHeadline("waitForGroup")}>
        <LockKeyhole size={24} />
        <strong>{view.kind === "enableGroup"
          ? binding ? "正在开启端到端加密…" : "这个房间还没开启加密对话"
          : "等房主打开房间并开启加密对话"}</strong>
        {view.kind === "enableGroup" && (binding ? (
          <p>首次开启通常需要几秒。如果 15 秒内没有成功，页面会给出原因和“重试开启”。你的口令只留在这台浏览器。</p>
        ) : <>
          <p>开启后，这台设备会自动让已批准的成员看到加密聊天。</p>
          <div className="wb-actions">
            <Button size="sm" loading={binding} disabled={!canBind} onClick={onBind}>立即启用</Button>
            <Link to={`/setup/${encodeURIComponent(roomId)}`}>打开完整配置向导</Link>
          </div>
        </>)}
      </section>;
    case "awaitingApproval":
    case "awaitingAdd":
      return <section className="wb-status" data-status-headline={buildRoomStatusHeadline(view.kind)}>
        <LockKeyhole size={24} />
        <strong>{labels[view.kind][0]}</strong>
        <p>{labels[view.kind][1]}</p>
        {inviteRelay && <RelaySteps relay={inviteRelay} />}
        {addressDetails}
      </section>;
    case "notInGroup":
      if (isOwner) {
        return <section className="wb-status" data-status-headline={buildRoomStatusHeadline("notInGroup", { isOwner: true })}>
          <LockKeyhole size={24} />
          <strong>这台设备的钥匙已更换，暂时无法解密原来的对话</strong>
          <p>如果你还有另一台已解锁的电脑或手机，先在这台设备的成员页绑定新入场地址；绑定后，用那台设备打开本房间即可自动把这台设备加回群。</p>
          {!hasOtherMembers && <p>这个房间目前只有你一名成员。</p>}
          <p>如果没有其他已解锁设备，原有加密对话无法恢复。你可以新建一个房间继续。</p>
          <div className="wb-actions">
            <Button size="sm" variant="secondary" onClick={onReconnect}>重新检查入群</Button>
            <Link className="ui-button ui-button--primary ui-button--sm" to="/home">新建一个房间</Link>
          </div>
          {addressDetails}
        </section>;
      }
      return <section className="wb-status" data-status-headline={buildRoomStatusHeadline("notInGroup", { isOwner: false })}>
        <LockKeyhole size={24} />
        <strong>{labels.notInGroup[0]}</strong>
        <p>{labels.notInGroup[1]}</p>
        <Button size="sm" variant="secondary" onClick={onReconnect}>重新检查入群</Button>
        {addressDetails}
      </section>;
    case "inviteError":
    case "error": {
      const bindFailed = view.kind === "error" && view.reason === "bind";
      return <section className="wb-status" role="alert" data-status-headline={view.kind === "error" ? buildRoomStatusHeadline("error", { bindFailed }) : buildRoomStatusHeadline("inviteError")}>
        <strong>{view.kind === "error" ? bindFailed ? "端到端加密开启失败" : "加密连接中断" : "邀请链接核销失败"}</strong>
        <p>{view.message}</p>
        {view.kind === "error" && <p>你的口令和本机数据还在。平台服务器看不到聊天正文；如果需要退出，点页面顶部的“立即锁定”，这台浏览器会立刻清除已解密内容。</p>}
        <div className="wb-actions">
          {view.kind === "inviteError" && onRetryInvite && <Button size="sm" onClick={onRetryInvite}>重试核销</Button>}
          {view.kind === "error" && bindFailed
            ? <Button size="sm" loading={binding} disabled={!canBind} onClick={onBind}>重试开启</Button>
            : <Button variant="secondary" size="sm" onClick={onReconnect}>{view.kind === "error" ? "重试连接" : "重新连接"}</Button>}
          {address && <CopyButton text={address} label="复制我的加密地址" />}
        </div>
      </section>;
    }
    case "ready": {
      const roomStarters = onStarter && starters.length > 0 ? starters : undefined;
      return <RoomQuickstart encrypted roomId={roomId} onInvite={onInvite} starters={roomStarters} onStarter={onStarter} />;
    }
  }
}

const FIRST_LINES = [
  "我先说说这间房要一起做什么。",
  "我们先列出接下来要做的三件事。",
  "先说说各自手上有什么需要帮忙的事吧。",
];

export function RoomQuickstart({ roomId, onInvite, starters = FIRST_LINES, onStarter, encrypted = false }: {
  roomId: string;
  onInvite: () => void;
  starters?: readonly string[];
  encrypted?: boolean;
  onStarter?: (text: string) => void;
}) {
  return (
    <section className="wb-status wb-welcome" aria-label="开始聊天">
      <span className="wb-welcome__mark" aria-hidden="true"><MessageCircle size={24} strokeWidth={1.7} /></span>
      <h2>从第一句话开始</h2>
      {onStarter && <>
        <p>说一句话，或 @ 一位助手开始干活。</p>
        <div className="wb-welcome__suggestions" aria-label="推荐起手句">
          {starters.map((text) => (
            <button key={text} type="button" className="wb-suggestion" onClick={() => onStarter(text)}>
              <ArrowDown className="wb-suggestion__mark" size={16} aria-hidden="true" /><span>{text}</span>
            </button>
          ))}
        </div>
      </>}
      {encrypted && <strong>端到端加密对话已就绪</strong>}
      <div className="wb-actions wb-status__first-actions">
        <Link className="ui-button ui-button--ghost" to={`/agents?room=${encodeURIComponent(roomId)}`}>接入助手</Link>
        <button type="button" className="ui-button ui-button--ghost" onClick={onInvite}>邀请同事</button>
      </div>
    </section>
  );
}
