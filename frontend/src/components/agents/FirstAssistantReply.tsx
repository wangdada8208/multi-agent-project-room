import { useCallback, useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useXmtpMessages } from "../../hooks/room/useXmtpMessages";
import { useXmtpSession } from "../../hooks/room/useXmtpSession";
import {
  revocationGateMessage,
  revocationGateSnapshot,
  sendXmtpMessage,
  type RevocationGateSnapshot,
} from "../../lib/xmtpSend";
import { listRoomRevocations } from "../../lib/seatGroupSync";
import {
  deriveEchoVerificationState,
  echoVerificationMeta,
  matchesAssistantEcho,
} from "../../lib/domain/homeAttentionTriage";
import type { HubSeatView } from "../../lib/localHelper";
import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { XmtpUnlock } from "../XmtpUnlock";
import { Button } from "../ui/Button";

type Step = ComponentType<{ number: number; title: string; status: string; done: boolean; children?: ReactNode }>;

function useFirstAssistantRevocationGate(roomId: string | undefined, enabled: boolean) {
  const active = enabled && Boolean(roomId);
  const query = useQuery({
    queryKey: ["rooms", roomId ?? "", "revocations"],
    queryFn: () => roomId ? listRoomRevocations(roomId) : Promise.resolve([]),
    enabled: active,
    staleTime: 2_000,
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const { data, isError, isPending, refetch } = query;
  const gate = useMemo<RevocationGateSnapshot>(() => {
    if (!active) return { state: "clear", revocations: [] };
    return revocationGateSnapshot({ isPending, isError, revocations: data });
  }, [active, isPending, isError, data]);
  const check = useCallback(async (): Promise<RevocationGateSnapshot> => {
    if (!active) return { state: "clear", revocations: [] };
    const refreshed = await refetch();
    return revocationGateSnapshot({
      isPending: refreshed.isPending,
      isError: refreshed.isError,
      revocations: refreshed.data,
    });
  }, [active, refetch]);
  const recheck = useCallback(async () => {
    await refetch();
  }, [refetch]);
  return { gate, check, recheck };
}

type FirstAssistantRevocationGate = ReturnType<typeof useFirstAssistantRevocationGate>;

export function FirstAssistantReply({ room, seat, step: Step }: { room?: Room; seat?: HubSeatView; step: Step }) {
  const [checking, setChecking] = useState(false);
  const revocationGate = useFirstAssistantRevocationGate(room?.id, Boolean(room?.xmtp_group_id && seat));
  if (room?.xmtp_group_id && seat && checking) {
    return <ReplyCheck roomId={room.id} groupId={room.xmtp_group_id} seat={seat} step={Step} revocationGate={revocationGate} />;
  }
  return <Step number={4} title="收到首条真实回复" done={false}
    status={!seat ? "等助手进入加密聊天后发送测试消息。" : "发一条点名消息，等待这位助手在加密聊天中回复。"}>
    {seat && room?.xmtp_group_id && <Button onClick={() => setChecking(true)}>验证助手回复</Button>}
    {seat && room && !room.xmtp_group_id && <Link className="ui-button ui-button--secondary" to={`/rooms/${encodeURIComponent(room.id)}`}>打开房间检查加密连接</Link>}
  </Step>;
}

const noRefresh = () => Promise.resolve();

function ReplyCheck({ roomId, groupId, seat, step: Step, revocationGate }: {
  roomId: string; groupId: string; seat: HubSeatView; step: Step; revocationGate: FirstAssistantRevocationGate;
}) {
  const userId = useAuthStore((state) => state.user?.id);
  const { session, xmtpClient, setUnlockedKey, reconnect, listenRetry, dispatch, draftKeyMaterial } =
    useXmtpSession({ roomId, userId, groupId, enabled: true, refreshRoom: noRefresh });
  const ready = session.kind === "ready" && Boolean(xmtpClient);
  const { rawXmtpMessages, inboxAddresses } = useXmtpMessages({
    client: xmtpClient, groupId, retry: listenRetry, dispatch,
    identityUnlocked: Boolean(draftKeyMaterial), plaintextVisible: ready,
  });
  const [test, setTest] = useState<string>();
  const [sending, setSending] = useState(false);
  const [timedOut, setTimedOut] = useState(false);
  const [error, setError] = useState(false);
  const reply = test && rawXmtpMessages.find((message) =>
    matchesAssistantEcho(
      inboxAddresses[message.senderInboxId],
      seat.xmtp_address,
      message.content,
      test,
    ),
  );
  const gateState = revocationGate.gate.state;
  const gateMessage = revocationGateMessage(gateState);
  const gateClear = gateState === "clear";
  const echoState = deriveEchoVerificationState({
    hasSeat: true,
    hasGroup: true,
    checking: true,
    unlocked: Boolean(draftKeyMaterial),
    ready,
    gateState,
    sending,
    hasChallenge: Boolean(test),
    hasReply: Boolean(reply),
    timedOut,
    sendError: error,
  });
  const echoMeta = echoVerificationMeta(echoState, seat.agent_display_name);

  useEffect(() => {
    if (!test || reply) return;
    const timer = window.setTimeout(() => setTimedOut(true), 90_000);
    return () => window.clearTimeout(timer);
  }, [test, reply]);

  async function sendTest() {
    if (!ready || !xmtpClient || sending) return;
    setSending(true);
    setError(false);
    try {
      const freshGate = await revocationGate.check();
      if (freshGate.state !== "clear") return;
      const code = `PARLOR-${crypto.randomUUID()}`;
      setTest(code);
      setTimedOut(false);
      await sendXmtpMessage({
        client: xmtpClient,
        groupId,
        content: `@${seat.agent_display_name} 测试连接。请只回复 ${code}`,
        revocationGate: freshGate,
      });
    } catch {
      setError(true);
    } finally {
      setSending(false);
    }
  }

  return <Step number={4} title="收到首条真实回复" done={Boolean(reply)}
    status={reply ? `已收到 ${seat.agent_display_name} 在加密聊天中的回复。` :
      gateMessage ? gateMessage :
      error ? "暂时无法确认测试消息已发送，可以重新发送。" :
      timedOut ? "测试消息已发送，暂未收到匹配回复。请检查助手是否在线，再重试。" :
      test ? `已发送测试消息，等待 ${seat.agent_display_name} 回复…` :
      ready ? `向 ${seat.agent_display_name} 发送测试消息。` : "正在连接房间的加密聊天。"}>
    <span className="sr-only" data-echo-state={echoMeta.state}>{echoMeta.label}</span>
    {reply ? <Link className="ui-button ui-button--secondary" to={`/rooms/${encodeURIComponent(roomId)}`}>在房间查看回复</Link> :
      !draftKeyMaterial ? <XmtpUnlock onUnlock={setUnlockedKey} /> :
      ready ? gateClear ? <Button loading={sending} disabled={Boolean(test && !timedOut && !error)} onClick={() => void sendTest()}>
        {timedOut || error ? "重新发送测试消息" : "发送测试消息"}
      </Button> :
      <Button variant="secondary" disabled={gateState === "loading"} onClick={() => void revocationGate.recheck()}>重新核对</Button> :
      <Button variant="secondary" onClick={reconnect}>重新连接加密聊天</Button>}
  </Step>;
}
