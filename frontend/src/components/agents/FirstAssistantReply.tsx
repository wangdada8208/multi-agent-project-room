import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useXmtpMessages } from "../../hooks/room/useXmtpMessages";
import { useXmtpSession } from "../../hooks/room/useXmtpSession";
import { sendXmtpMessage } from "../../lib/xmtpSend";
import type { HubSeatView } from "../../lib/localHelper";
import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { XmtpUnlock } from "../XmtpUnlock";
import { Button } from "../ui/Button";

type Step = ComponentType<{ number: number; title: string; status: string; done: boolean; children?: ReactNode }>;

export function FirstAssistantReply({ room, seat, step: Step }: { room?: Room; seat?: HubSeatView; step: Step }) {
  const [checking, setChecking] = useState(false);
  if (room?.xmtp_group_id && seat && checking) {
    return <ReplyCheck roomId={room.id} groupId={room.xmtp_group_id} seat={seat} step={Step} />;
  }
  return <Step number={4} title="收到首条真实回复" done={false}
    status={!seat ? "等助手进入加密聊天后发送测试消息。" : "发一条点名消息，等待这位助手在加密聊天中回复。"}>
    {seat && room?.xmtp_group_id && <Button onClick={() => setChecking(true)}>验证助手回复</Button>}
    {seat && room && !room.xmtp_group_id && <Link className="ui-button ui-button--secondary" to={`/rooms/${encodeURIComponent(room.id)}`}>打开房间检查加密连接</Link>}
  </Step>;
}

const noRefresh = () => Promise.resolve();

function ReplyCheck({ roomId, groupId, seat, step: Step }: {
  roomId: string; groupId: string; seat: HubSeatView; step: Step;
}) {
  const userId = useAuthStore((state) => state.user?.id);
  const { session, xmtpClient, setUnlockedKey, reconnect, listenRetry, dispatch, draftKeyMaterial } =
    useXmtpSession({ roomId, userId, groupId, enabled: true, refreshRoom: noRefresh });
  const ready = session.kind === "ready" && Boolean(xmtpClient);
  const { rawXmtpMessages, inboxAddresses } = useXmtpMessages({
    client: xmtpClient, groupId, retry: listenRetry, dispatch,
    identityUnlocked: Boolean(draftKeyMaterial), plaintextVisible: ready,
  });
  const [test, setTest] = useState<{ code: string; sentAt: number }>();
  const [sending, setSending] = useState(false);
  const [timedOut, setTimedOut] = useState(false);
  const [error, setError] = useState(false);
  const reply = test && rawXmtpMessages.find((message) =>
    Date.parse(message.createdAt) >= test.sentAt &&
    inboxAddresses[message.senderInboxId]?.toLowerCase() === seat.xmtp_address.toLowerCase() &&
    message.content.trim() === test.code
  );

  useEffect(() => {
    if (!test || reply) return;
    const timer = window.setTimeout(() => setTimedOut(true), 90_000);
    return () => window.clearTimeout(timer);
  }, [test, reply]);

  async function sendTest() {
    if (!ready || !xmtpClient || sending) return;
    const code = `PARLOR-${crypto.randomUUID().slice(0, 8)}`;
    setTest({ code, sentAt: Date.now() });
    setSending(true);
    setTimedOut(false);
    setError(false);
    try {
      await sendXmtpMessage({
        client: xmtpClient, groupId, content: `@${seat.agent_display_name} 测试连接。请只回复 ${code}`,
      });
    } catch {
      setError(true);
    } finally {
      setSending(false);
    }
  }

  return <Step number={4} title="收到首条真实回复" done={Boolean(reply)}
    status={reply ? `已收到 ${seat.agent_display_name} 在加密聊天中的回复。` :
      error ? "暂时无法确认测试消息已发送，可以重新发送。" :
      timedOut ? "测试消息已发送，暂未收到匹配回复。请检查助手是否在线，再重试。" :
      test ? `已发送测试消息，等待 ${seat.agent_display_name} 回复…` :
      ready ? `向 ${seat.agent_display_name} 发送测试消息。` : "正在连接房间的加密聊天。"}>
    {reply ? <Link className="ui-button ui-button--secondary" to={`/rooms/${encodeURIComponent(roomId)}`}>在房间查看回复</Link> :
      !draftKeyMaterial ? <XmtpUnlock onUnlock={setUnlockedKey} /> :
      ready ? <Button loading={sending} disabled={Boolean(test && !timedOut && !error)} onClick={() => void sendTest()}>
        {timedOut || error ? "重新发送测试消息" : "发送测试消息"}
      </Button> :
      <Button variant="secondary" onClick={reconnect}>重新连接加密聊天</Button>}
  </Step>;
}
