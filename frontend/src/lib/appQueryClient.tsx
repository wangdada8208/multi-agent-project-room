import { QueryClient, QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { useContext, type ReactNode } from "react";
import { useAuthStore } from "../stores/authStore";

export const appQueryClient = new QueryClient();

function authenticatedUserId(): string | null {
  const state = useAuthStore.getState();
  return state.isAuthenticated ? state.user?.id ?? null : null;
}

let cacheOwnerId = authenticatedUserId();
useAuthStore.subscribe((state) => {
  const nextOwnerId = state.isAuthenticated ? state.user?.id ?? null : null;
  if (nextOwnerId === cacheOwnerId) return;
  cacheOwnerId = nextOwnerId;
  appQueryClient.clear();
});

export function AppQueryProvider({ children }: { children: ReactNode }) {
  const existingClient = useContext(QueryClientContext);
  if (existingClient) return <>{children}</>;
  return <QueryClientProvider client={appQueryClient}>{children}</QueryClientProvider>;
}
