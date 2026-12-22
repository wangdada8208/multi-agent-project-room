import { useAuthStore } from "../stores/authStore";
import { loadAgentsPage, loadApprovalsPage, loadRoomPage } from "./routeLoaders";
import { canStartPrefetch, isPrefetchableRoute } from "../domain/xmtpE2eeAndSeatSyncGuards";

export type PrefetchableRoute = "approvals" | "agents" | "room";

const loaders = {
  approvals: loadApprovalsPage,
  agents: loadAgentsPage,
  room: loadRoomPage,
} as const;

const prefetches = new Map<PrefetchableRoute, Promise<unknown>>();

export function prefetchAuthenticatedRoute(route: PrefetchableRoute): Promise<unknown> | null {
  if (!useAuthStore.getState().isAuthenticated) return null;
  if (!isPrefetchableRoute(route)) return null;
  const existing = prefetches.get(route);
  if (existing) return existing;
  if (!canStartPrefetch(prefetches.size, false)) return null;
  const pending = loaders[route]().catch(() => undefined);
  prefetches.set(route, pending);
  return pending;
}
