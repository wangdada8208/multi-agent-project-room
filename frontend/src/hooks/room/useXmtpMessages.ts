import { useCallback, useEffect, useRef, useState } from "react";
import { describeEnvelope } from "../../lib/envelopeView";
import { buildInboxAddressMap, type XmtpMemberLike } from "../../lib/roomIdentity";
import { extractXmtpMessageText } from "../../lib/xmtpSearch";
import type { RawXmtpMessage } from "../../lib/domain/displayMessages";
import { clearEncryptedAttachmentMessages, prepareIncomingXmtpMessage } from "../../lib/xmtp/attachmentMessages";
import type { XmtpSessionEvent } from "../../lib/domain/xmtpSession";
import {
  createXmtpDeadline,
  withXmtpDeadline,
  XmtpTimeoutError,
  xmtpDeadlineForClient,
  closeXmtpClientOnce,
  markXmtpGroupStartupSynced,
  syncXmtpConversationList,
  wasXmtpGroupCreatedLocally,
  type RoomXmtpClient,
} from "./useXmtpSession";
import type { DecodedMessage } from "@xmtp/browser-sdk";
import { parseRoomChecklistEventEnvelope } from "../../lib/domain/roomChecklist";
import { receiveRoomChecklistEvent, registerRoomChecklistTransport } from "../../lib/encryptedRoomChecklist";
import { sendXmtpMessage } from "../../lib/xmtpSend";
import { isValidInboxId, isValidIsoTimestamp, normalizeNonEmptyId } from "../../domain/xmtpE2eeAndSeatSyncGuards";

const emptyMessages: RawXmtpMessage[] = [];
const emptyAddresses: Record<string, string> = {};
const INITIAL_MESSAGE_PAGE_SIZE = 120n;
const OLDER_MESSAGE_PAGE_SIZE = 120n;
export const XMTP_LOAD_OLDER_MESSAGES_EVENT = "parlor:xmtp-load-older-messages";

function insertSorted(messages: RawXmtpMessage[], additions: RawXmtpMessage[]): RawXmtpMessage[] {
  if (additions.length === 0) return messages;
  if (messages.length === 0) return [...additions].sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt) || a.id.localeCompare(b.id));
  const sorted = [...additions].sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt) || a.id.localeCompare(b.id));
  const first = messages[0];
  const last = messages[messages.length - 1];
  const compare = (a: RawXmtpMessage, b: RawXmtpMessage) => Date.parse(a.createdAt) - Date.parse(b.createdAt) || a.id.localeCompare(b.id);
  if (compare(sorted[0], last) >= 0) {
    const append = sorted.filter((entry) => compare(entry, last) > 0);
    return append.length ? [...messages, ...append] : messages;
  }
  if (compare(sorted[sorted.length - 1], first) < 0) return [...sorted, ...messages];
  const output = [...messages];
  for (const entry of sorted) {
    let low = 0;
    let high = output.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (compare(output[middle], entry) < 0) low = middle + 1;
      else high = middle;
    }
    if (output[low]?.id !== entry.id) output.splice(low, 0, entry);
  }
  return output;
}

function sameInboxAddressMap(previous: { groupId: string; map: Record<string, string> } | undefined, groupId: string, map: Record<string, string>): boolean {
  return previous?.groupId === groupId
    && Object.keys(previous.map).length === Object.keys(map).length
    && Object.entries(map).every(([key, value]) => previous.map[key] === value);
}


class XmtpGroupInactiveError extends Error {
  constructor() {
    super("xmtp group membership is no longer active");
    this.name = "XmtpGroupInactiveError";
  }
}

async function xmtpConversationIsActive(group: any): Promise<boolean> {
  const value = group?.isActive;
  if (typeof value === "function") return Boolean(await value.call(group));
  if (typeof value === "boolean") return value;
  return true;
}

function streamFailureMessage(error: unknown): string {
  if (error instanceof XmtpTimeoutError) {
    return "加密网络没有及时回应，同步这间房间的私密消息超时。你的口令和本机数据还在。请点“重试连接”；如果需要退出，点页面顶部的“立即锁定”。";
  }
  return "加密连接中断，私密消息没有同步完成。你的口令和本机数据还在。请点“重试连接”；如果需要退出，点页面顶部的“立即锁定”。";
}

function normalizeDecodedEntry(message: DecodedMessage, content: string, replyToId?: string): RawXmtpMessage | null {
  const safeMessageId = normalizeNonEmptyId(String(message.id ?? ""), 512);
  if (!safeMessageId) return null;
  const rawSenderInboxId = String(message.senderInboxId ?? "");
  const createdAt = message.sentAt instanceof Date && isValidIsoTimestamp(message.sentAt.toISOString())
    ? message.sentAt.toISOString()
    : new Date().toISOString();
  return {
    id: safeMessageId,
    senderInboxId: isValidInboxId(rawSenderInboxId) ? rawSenderInboxId : "",
    content: describeEnvelope(content) ?? content,
    createdAt,
    ...(replyToId ? { replyToId } : {}),
  };
}

export function useXmtpMessages({ client, groupId, retry, dispatch, identityUnlocked, plaintextVisible }: {
  client: RoomXmtpClient | null;
  groupId: string | null | undefined;
  retry: number;
  dispatch: (event: XmtpSessionEvent) => void;
  identityUnlocked: boolean;
  plaintextVisible: boolean;
}) {
  const [history, setHistory] = useState<{ groupId: string; messages: RawXmtpMessage[] }>();
  const [addresses, setAddresses] = useState<{ groupId: string; map: Record<string, string> }>();
  const generation = useRef(0);
  const clear = useCallback(() => {
    generation.current += 1;
    clearEncryptedAttachmentMessages();
    setHistory(undefined);
    setAddresses(undefined);
  }, []);
  const updateInboxMap = useCallback((members: XmtpMemberLike[]) => {
    if (!groupId) return;
    const map = buildInboxAddressMap(members);
    const writeGeneration = generation.current;
    setAddresses((previous) => {
      if (writeGeneration !== generation.current || sameInboxAddressMap(previous, groupId, map)) return previous;
      return { groupId, map };
    });
  }, [groupId]);

  useEffect(() => {
    if (!client || !groupId || !identityUnlocked || !plaintextVisible) clear();
  }, [client, groupId, identityUnlocked, plaintextVisible, clear]);

  useEffect(() => {
    if (!client || !groupId || !identityUnlocked) return;
    let active = true;
    const generationAtStart = generation.current;
    const isCurrent = () => active && generationAtStart === generation.current;
    let stop: (() => void) | undefined;
    dispatch({ type: "connect" });

    function toEntry(message: DecodedMessage): RawXmtpMessage | null {
      if (message.conversationId !== groupId) return null;
      const extracted = extractXmtpMessageText(message);
      if (!extracted) return null;
      const checklistEvent = parseRoomChecklistEventEnvelope(extracted.text);
      if (checklistEvent) {
        receiveRoomChecklistEvent(checklistEvent, {
          physicalGroupId: message.conversationId,
          senderInboxId: String(message.senderInboxId ?? ""),
        });
        return null;
      }
      return normalizeDecodedEntry(message, extracted.text, extracted.replyToId);
    }

    const knownMessageIds = new Set<string>();
    function upsert(targetGroupId: string, entries: RawXmtpMessage[]) {
      if (!isCurrent() || entries.length === 0) return;
      const displayEntries = entries
        .filter((entry) => !knownMessageIds.has(entry.id))
        .map((entry) => ({
          ...entry,
          content: prepareIncomingXmtpMessage(entry.id, entry.content),
        }));
      if (!displayEntries.length) return;
      for (const entry of displayEntries) knownMessageIds.add(entry.id);
      setHistory((previous) => {
        if (!isCurrent()) return previous;
        const base = previous?.groupId === targetGroupId ? previous.messages : [];
        const messages = insertSorted(base, displayEntries);
        return messages === base ? previous : { groupId: targetGroupId, messages };
      });
    }

    const resyncAfterGapRef = { current: null as null | (() => void) };

    let discardStartupStream = false;
    let startupStream: Awaited<ReturnType<RoomXmtpClient["conversations"]["streamAllMessages"]>> | null = null;
    let startupStreamOwned = false;
    const discardPendingStartupStream = () => {
      discardStartupStream = true;
      if (!startupStreamOwned) void startupStream?.return().catch(() => {});
    };

    async function listen(targetGroupId: string, listeningClient: RoomXmtpClient) {
      const deadline = xmtpDeadlineForClient(listeningClient) ?? createXmtpDeadline();
      const handleInactiveGroup = () => {
        if (!isCurrent()) return;
        active = false;
        stop?.();
        stop = undefined;
        clear();
        closeXmtpClientOnce(listeningClient);
        dispatch({ type: "notInGroup", groupId: targetGroupId });
      };
      try {
        const streamPromise = withXmtpDeadline(
          listeningClient.conversations.streamAllMessages({
            disableSync: true,
            onRestart: () => resyncAfterGapRef.current?.(),
          }),
          deadline,
        );
        void streamPromise.then((stream) => {
          startupStream = stream;
          if (discardStartupStream || !isCurrent()) void stream.return().catch(() => {});
        }).catch(() => {});

        const createdLocally = wasXmtpGroupCreatedLocally(listeningClient, targetGroupId);
        let group = await withXmtpDeadline(listeningClient.conversations.getConversationById(targetGroupId), deadline);
        if (!isCurrent()) return;
        if (!group) {
          await withXmtpDeadline(syncXmtpConversationList(listeningClient), deadline);
          if (!isCurrent()) return;
          group = await withXmtpDeadline(listeningClient.conversations.getConversationById(targetGroupId), deadline);
          if (!isCurrent()) return;
        }
        if (!group) {
          discardPendingStartupStream();
          dispatch({ type: "notInGroup", groupId: targetGroupId });
          return;
        }
        const unregisterChecklistTransport = registerRoomChecklistTransport(targetGroupId, {
          sendText: (content, options) => sendXmtpMessage({
            groupId: targetGroupId,
            content,
            client: listeningClient,
            idempotencyKey: options?.idempotencyKey,
          }),
        });
        let oldestSentAtNs: bigint | null = null;
        let olderHistoryExhausted = false;
        let olderLoading: Promise<unknown> | null = null;
        const rememberPageBounds = (messages: readonly DecodedMessage[]) => {
          for (const message of messages) {
            const ns = typeof message.sentAtNs === "bigint" ? message.sentAtNs : null;
            if (ns !== null && (oldestSentAtNs === null || ns < oldestSentAtNs)) oldestSentAtNs = ns;
          }
        };
        const readEntries = async () => {
          const page = await group.messages({ limit: INITIAL_MESSAGE_PAGE_SIZE, direction: 1 });
          rememberPageBounds(page);
          return page.map(toEntry).filter((entry) => entry !== null);
        };
        const loadOlderMessages = () => {
          if (!isCurrent() || oldestSentAtNs === null || olderHistoryExhausted || olderLoading) return olderLoading;
          olderLoading = Promise.resolve().then(async () => {
            await group.sync();
            if (!(await xmtpConversationIsActive(group))) throw new XmtpGroupInactiveError();
            const page = await group.messages({ limit: OLDER_MESSAGE_PAGE_SIZE, direction: 1, sentBeforeNs: oldestSentAtNs ?? undefined });
            if (!isCurrent()) return;
            if (!(await xmtpConversationIsActive(group))) throw new XmtpGroupInactiveError();
            rememberPageBounds(page);
            if (page.length < Number(OLDER_MESSAGE_PAGE_SIZE)) olderHistoryExhausted = true;
            upsert(targetGroupId, page.map(toEntry).filter((entry) => entry !== null));
          }).catch((error) => {
            if (error instanceof XmtpGroupInactiveError) handleInactiveGroup();
          }).finally(() => {
            olderLoading = null;
          });
          return olderLoading;
        };
        const onLoadOlder = () => void loadOlderMessages();
        window.addEventListener(XMTP_LOAD_OLDER_MESSAGES_EVENT, onLoadOlder);
        let messageSyncTail: Promise<unknown> = Promise.resolve();
        const syncMessages = (startupDeadline?: ReturnType<typeof createXmtpDeadline>, beforeRead?: Promise<unknown>) => {
          const run = messageSyncTail.then(async (): Promise<RawXmtpMessage[] | null> => {
            if (!isCurrent()) return null;
            const syncDeadline = startupDeadline ?? createXmtpDeadline();
            await withXmtpDeadline(group.sync(), syncDeadline);
            if (!isCurrent()) return null;
            if (!(await withXmtpDeadline(xmtpConversationIsActive(group), syncDeadline))) {
              throw new XmtpGroupInactiveError();
            }
            if (beforeRead) await beforeRead;
            if (!isCurrent()) return null;
            const entries = await withXmtpDeadline(readEntries(), syncDeadline);
            if (!isCurrent()) return null;
            if (!(await xmtpConversationIsActive(group))) throw new XmtpGroupInactiveError();
            upsert(targetGroupId, entries);
            return entries;
          });
          messageSyncTail = run.catch(() => {});
          return run;
        };
        resyncAfterGapRef.current = () => {
          void syncMessages().catch((error) => {
            if (error instanceof XmtpGroupInactiveError) handleInactiveGroup();
          });
        };
        const initial = createdLocally
          ? Promise.resolve<RawXmtpMessage[]>([])
          : syncMessages(deadline, streamPromise);
        void initial.catch(() => {});
        const stream = await streamPromise;
        startupStreamOwned = true;
        const onVisibilityResume = () => {
          if (document.visibilityState !== "hidden") resyncAfterGapRef.current?.();
        };
        document.addEventListener("visibilitychange", onVisibilityResume);
        stop = () => {
          document.removeEventListener("visibilitychange", onVisibilityResume);
          window.removeEventListener(XMTP_LOAD_OLDER_MESSAGES_EVENT, onLoadOlder);
          unregisterChecklistTransport();
          void stream.return().catch(() => {});
        };
        if (!isCurrent()) return;
        const initialEntries = await initial;
        if (!isCurrent() || initialEntries === null) return;
        const members = typeof group.members === "function" ? await withXmtpDeadline(group.members(), deadline) : [];
        if (!isCurrent()) return;
        updateInboxMap(members);
        markXmtpGroupStartupSynced(listeningClient, targetGroupId);
        dispatch({ type: "ready", groupId: targetGroupId });

        if (!createdLocally && initialEntries.length === 0 && typeof listeningClient.sendSyncRequest === "function") {
          void listeningClient.sendSyncRequest().catch(() => {});
        }

        let knownAddresses = buildInboxAddressMap(members);
        for await (const message of stream) {
          if (!isCurrent()) return;
          if (!message) continue;
          const entry = toEntry(message);
          if (!entry) continue;
          upsert(targetGroupId, [entry]);
          if (entry.senderInboxId !== listeningClient.inboxId && !knownAddresses[entry.senderInboxId]) {
            void group.sync().then(async () => {
              const updated = typeof group.members === "function" ? await group.members() : [];
              if (!isCurrent()) return;
              knownAddresses = buildInboxAddressMap(updated);
              updateInboxMap(updated);
            }).catch(() => {});
          }
        }
        if (isCurrent()) {
          active = false;
          closeXmtpClientOnce(listeningClient);
          dispatch({ type: "failed", message: streamFailureMessage(undefined), reason: "stream" });
        }
      } catch (error) {
        discardPendingStartupStream();
        if (isCurrent()) {
          if (error instanceof XmtpGroupInactiveError) {
            handleInactiveGroup();
          } else {
            active = false;
            closeXmtpClientOnce(listeningClient);
            dispatch({ type: "failed", message: streamFailureMessage(error), reason: "stream" });
          }
        }
      } finally {
        resyncAfterGapRef.current = null;
        stop?.();
        stop = undefined;
      }
    }

    void listen(groupId, client);
    return () => {
      active = false;
      clearEncryptedAttachmentMessages();
      discardPendingStartupStream();
      stop?.();
      stop = undefined;
    };
  }, [client, groupId, retry, dispatch, updateInboxMap, identityUnlocked]);

  const visible = identityUnlocked && plaintextVisible;
  return {
    rawXmtpMessages: visible && history?.groupId === groupId && history ? history.messages : emptyMessages,
    inboxAddresses: visible && addresses?.groupId === groupId && addresses ? addresses.map : emptyAddresses,
    updateInboxMap,
    clear,
  };
}
