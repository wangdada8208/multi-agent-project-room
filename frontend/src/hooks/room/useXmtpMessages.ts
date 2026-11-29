import { useCallback, useEffect, useState } from "react";
import { describeEnvelope } from "../../lib/envelopeView";
import { buildInboxAddressMap, type XmtpMemberLike } from "../../lib/roomIdentity";
import { extractXmtpMessageText } from "../../lib/xmtpSearch";
import type { RawXmtpMessage } from "../../lib/domain/displayMessages";
import type { XmtpSessionEvent } from "../../lib/domain/xmtpSession";
import {
  createXmtpDeadline,
  withXmtpDeadline,
  type RoomXmtpClient,
} from "./useXmtpSession";
import type { DecodedMessage } from "@xmtp/browser-sdk";
import { XMTP_RECOVERY_ERROR_MESSAGE } from "../../lib/xmtpLocalIdentity";

const emptyMessages: RawXmtpMessage[] = [];
const emptyAddresses: Record<string, string> = {};

export function useXmtpMessages(client: RoomXmtpClient | null, groupId: string | null | undefined, retry: number, dispatch: (event: XmtpSessionEvent) => void) {
  const [history, setHistory] = useState<{ groupId: string; messages: RawXmtpMessage[] }>();
  const [addresses, setAddresses] = useState<{ groupId: string; map: Record<string, string> }>();
  const updateInboxMap = useCallback((members: XmtpMemberLike[]) => {
    if (!groupId) return;
    const map = buildInboxAddressMap(members);
    setAddresses((previous) => {
      if (previous?.groupId === groupId && Object.keys(previous.map).length === Object.keys(map).length &&
        Object.entries(map).every(([key, value]) => previous.map[key] === value)) return previous;
      return { groupId, map };
    });
  }, [groupId]);

  useEffect(() => {
    if (!client || !groupId) return;
    let active = true;
    let stop: (() => void) | undefined;
    dispatch({ type: "connect" });

    function toEntry(message: DecodedMessage): RawXmtpMessage | null {
      if (message.conversationId !== groupId) return null;
      const extracted = extractXmtpMessageText(message);
      if (!extracted) return null;
      return {
        id: String(message.id),
        senderInboxId: String(message.senderInboxId ?? ""),
        content: describeEnvelope(extracted.text) ?? extracted.text,
        createdAt: message.sentAt instanceof Date ? message.sentAt.toISOString() : new Date().toISOString(),
        ...(extracted.replyToId ? { replyToId: extracted.replyToId } : {}),
      };
    }

    function upsert(targetGroupId: string, entries: RawXmtpMessage[]) {
      if (entries.length === 0) return;
      setHistory((previous) => {
        const byId = new Map(previous?.groupId === targetGroupId ? previous.messages.map((entry) => [entry.id, entry]) : []);
        const oldSize = byId.size;
        for (const entry of entries) if (!byId.has(entry.id)) byId.set(entry.id, entry);
        if (byId.size === oldSize) return previous;
        const messages = [...byId.values()].sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt) || a.id.localeCompare(b.id));
        return { groupId: targetGroupId, messages };
      });
    }

    async function listen(targetGroupId: string, listeningClient: RoomXmtpClient) {
      const deadline = createXmtpDeadline();
      try {
        await withXmtpDeadline(listeningClient.conversations.syncAll(), deadline);
        const group = await withXmtpDeadline(listeningClient.conversations.getConversationById(targetGroupId), deadline);
        if (!active) return;
        if (!group) {
          dispatch({ type: "notInGroup", groupId: targetGroupId });
          return;
        }
        await withXmtpDeadline(group.sync(), deadline);
        const members = typeof group.members === "function" ? await withXmtpDeadline(group.members(), deadline) : [];
        const readEntries = async () => (await group.messages()).map(toEntry).filter((entry) => entry !== null);
        const initial = await withXmtpDeadline(readEntries(), deadline);
        const stream = await withXmtpDeadline(listeningClient.conversations.streamAllMessages(), deadline);
        stop = () => { void stream.return().catch(() => {}); };
        if (!active) return;
        updateInboxMap(members);
        upsert(targetGroupId, initial);
        dispatch({ type: "ready", groupId: targetGroupId });

        void (async () => {
          if (initial.length === 0 && typeof listeningClient.sendSyncRequest === "function") {
            await listeningClient.sendSyncRequest().catch(() => {});
          }
          for (let attempt = 0; attempt < 8; attempt += 1) {
            await new Promise((resolve) => setTimeout(resolve, 900));
            if (!active) return;
            await listeningClient.conversations.syncAll();
            await group.sync();
            if (!active) return;
            upsert(targetGroupId, await readEntries());
          }
        })().catch(() => {});

        let knownAddresses = buildInboxAddressMap(members);
        for await (const message of stream) {
          if (!active) return;
          if (!message) continue;
          const entry = toEntry(message);
          if (!entry) continue;
          upsert(targetGroupId, [entry]);
          if (entry.senderInboxId !== listeningClient.inboxId && !knownAddresses[entry.senderInboxId]) {
            void group.sync().then(async () => {
              const updated = typeof group.members === "function" ? await group.members() : [];
              if (!active) return;
              knownAddresses = buildInboxAddressMap(updated);
              updateInboxMap(updated);
            }).catch(() => {});
          }
        }
        if (active) {
          active = false;
          listeningClient.close();
          dispatch({ type: "failed", message: XMTP_RECOVERY_ERROR_MESSAGE, reason: "stream" });
        }
      } catch {
        if (active) {
          active = false;
          listeningClient.close();
          dispatch({ type: "failed", message: XMTP_RECOVERY_ERROR_MESSAGE, reason: "stream" });
        }
      } finally {
        stop?.();
        stop = undefined;
      }
    }

    void listen(groupId, client);
    return () => {
      active = false;
      stop?.();
      stop = undefined;
    };
  }, [client, groupId, retry, dispatch, updateInboxMap]);

  return {
    rawXmtpMessages: history?.groupId === groupId && history ? history.messages : emptyMessages,
    inboxAddresses: addresses?.groupId === groupId && addresses ? addresses.map : emptyAddresses,
    updateInboxMap,
  };
}
