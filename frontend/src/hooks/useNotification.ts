import { useCallback, useEffect, useRef, useState } from "react";
import { buildSafeNotificationPayload, sanitizeEntityId } from "../domain/onboardingOverlaysAndHooksGuards";
import { useAuthStore } from "../stores/authStore";
import { useChatStore } from "../stores/chatStore";
import type { ChatMessage } from "../types/chat";

const PERMISSION_KEY = "mapr-notification-enabled";

export interface UseNotificationOptions {
  ready?: boolean;
  scopeKey?: string;
  encrypted?: boolean;
}

export interface NotificationTrackerState {
  scopeKey?: string;
  initialized: boolean;
  seenIds: Set<string>;
}

export interface NotificationPayload {
  title: string;
  body: string;
  tag: string;
}

function readNotificationPref(): boolean {
  try {
    return (
      typeof localStorage !== "undefined" &&
      typeof localStorage?.getItem === "function" &&
      localStorage.getItem(PERMISSION_KEY) === "true" &&
      typeof Notification !== "undefined" &&
      Notification.permission === "granted"
    );
  } catch {
    return false;
  }
}

function writeNotificationPref(enabled: boolean): void {
  try {
    if (typeof localStorage !== "undefined" && typeof localStorage?.setItem === "function") {
      localStorage.setItem(PERMISSION_KEY, enabled ? "true" : "false");
    }
  } catch {
    // Storage may be unavailable or restricted.
  }
}

function hasEncryptedSender(msg: ChatMessage): boolean {
  const candidate = msg as { xmtpSenderInboxId?: unknown };
  return typeof candidate.xmtpSenderInboxId === "string" && candidate.xmtpSenderInboxId.trim().length > 0;
}

export function createNotificationTrackerState(): NotificationTrackerState {
  return {
    scopeKey: undefined,
    initialized: false,
    seenIds: new Set(),
  };
}

export function evaluateNotificationPayloads(
  tracker: NotificationTrackerState,
  params: {
    messages: ChatMessage[];
    scopeKey: string;
    ready: boolean;
    enabled: boolean;
    currentUserId?: string;
    encrypted?: boolean;
  },
): NotificationPayload[] {
  const { messages, scopeKey, ready, enabled, currentUserId, encrypted } = params;

  if (tracker.scopeKey !== scopeKey) {
    tracker.scopeKey = scopeKey;
    tracker.initialized = false;
    tracker.seenIds = new Set();
  }

  if (!scopeKey) return [];

  // While history is still loading (ready === false), keep syncing IDs without notifying.
  if (!ready) {
    for (const msg of messages) {
      const safeId = sanitizeEntityId(msg?.id);
      if (safeId) tracker.seenIds.add(safeId);
    }
    tracker.initialized = false;
    return [];
  }

  // First ready pass marks all existing history as seen without firing notifications.
  if (!tracker.initialized) {
    for (const msg of messages) {
      const safeId = sanitizeEntityId(msg?.id);
      if (safeId) tracker.seenIds.add(safeId);
    }
    tracker.initialized = true;
    return [];
  }

  const newMessages = messages.filter((msg) => {
    const safeId = sanitizeEntityId(msg?.id);
    return safeId !== null && !tracker.seenIds.has(safeId);
  });
  for (const msg of newMessages) {
    const safeId = sanitizeEntityId(msg.id);
    if (safeId) tracker.seenIds.add(safeId);
  }
  if (tracker.seenIds.size > 5000) {
    tracker.seenIds = new Set(
      messages
        .slice(-2000)
        .map((msg) => sanitizeEntityId(msg?.id))
        .filter((id): id is string => id !== null),
    );
  }

  if (!enabled) return [];

  const payloads: NotificationPayload[] = [];
  for (const msg of newMessages) {
    if (msg.sender_id === currentUserId || msg.sender_type === "system") continue;
    if (msg.sender_type !== "agent") continue;

    const safe = buildSafeNotificationPayload({
      senderName: msg.sender_name,
      content: msg.content,
      id: msg.id,
      encrypted,
      hasXmtpSender: hasEncryptedSender(msg),
    });

    payloads.push({
      title: safe.title,
      body: safe.body,
      tag: safe.tag,
    });
  }
  return payloads;
}

export function useNotification(
  messagesOrRoomId: ChatMessage[] | string,
  options?: UseNotificationOptions,
) {
  const storeMessages = useChatStore((state) => state.messages);
  const messages = Array.isArray(messagesOrRoomId)
    ? messagesOrRoomId
    : storeMessages.filter((m) => m.room_id === messagesOrRoomId);
  const scopeKey =
    options?.scopeKey ?? (typeof messagesOrRoomId === "string" ? messagesOrRoomId : "");
  const ready = options?.ready ?? true;
  const encrypted = options?.encrypted;

  const trackerRef = useRef<NotificationTrackerState>(createNotificationTrackerState());

  const [enabled, setEnabledState] = useState(readNotificationPref);

  const requestPermission = useCallback(async () => {
    if (typeof Notification === "undefined") return false;
    const result = await Notification.requestPermission();
    const granted = result === "granted";
    setEnabledState(granted);
    writeNotificationPref(granted);
    return granted;
  }, []);

  const toggle = async () => {
    if (enabled) {
      setEnabledState(false);
      writeNotificationPref(false);
      return false;
    }
    return requestPermission();
  };

  useEffect(() => {
    const payloads = evaluateNotificationPayloads(trackerRef.current, {
      messages,
      scopeKey,
      ready,
      enabled,
      currentUserId: useAuthStore.getState().user?.id,
      encrypted,
    });

    for (const payload of payloads) {
      try {
        new Notification(payload.title, {
          body: payload.body,
          tag: payload.tag,
          silent: false,
        });
      } catch {
        // Notification API may not be available
      }
    }
  }, [messages, enabled, scopeKey, ready, encrypted]);

  return { enabled, requestPermission, toggle };
}
