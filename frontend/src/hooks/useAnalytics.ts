import { useCallback } from "react";
import { apiFetch } from "../lib/api";

const ANALYTICS_DEDUPE_WINDOW_MS = 500;
const recentAnalyticsEvents = new Map<string, number>();

export type AnalyticsEventMetadataMap = {
  room_enter: undefined;
  room_create: { via: "home_template_drawer" | "home_blank_drawer" };
  message_send: { sender_type: "human" | "agent" | "system" };
};

export type AnalyticsEventType = keyof AnalyticsEventMetadataMap;
export type AnalyticsTrack = <TEventType extends AnalyticsEventType>(
  eventType: TEventType,
  roomId?: string,
  metadata?: AnalyticsEventMetadataMap[TEventType],
) => Promise<void>;

function analyticsEventKey(
  eventType: AnalyticsEventType,
  roomId: string | undefined,
  metadata: AnalyticsEventMetadataMap[AnalyticsEventType] | undefined,
): string {
  return JSON.stringify([eventType, roomId ?? null, metadata ?? null]);
}

function pruneAnalyticsEvents(now: number) {
  for (const [key, seenAt] of recentAnalyticsEvents) {
    if (now - seenAt >= ANALYTICS_DEDUPE_WINDOW_MS) recentAnalyticsEvents.delete(key);
  }
}

export function useAnalytics() {
  const track = useCallback<AnalyticsTrack>(async (eventType, roomId, metadata) => {
    const now = Date.now();
    const key = analyticsEventKey(eventType, roomId, metadata);
    pruneAnalyticsEvents(now);
    const seenAt = recentAnalyticsEvents.get(key);
    if (seenAt !== undefined && now - seenAt < ANALYTICS_DEDUPE_WINDOW_MS) return;
    recentAnalyticsEvents.set(key, now);

    try {
      await apiFetch("/api/v1/analytics/track", {
        method: "POST",
        body: JSON.stringify({ event_type: eventType, room_id: roomId, metadata }),
      });
    } catch {
      // Silent fail — don't block user actions for analytics
    }
  }, []);

  return { track };
}
