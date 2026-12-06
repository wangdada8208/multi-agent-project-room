import { QueryClient, QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { useContext, type ReactNode } from "react";

export const appQueryClient = new QueryClient();

export function AppQueryProvider({ children }: { children: ReactNode }) {
  const existingClient = useContext(QueryClientContext);
  if (existingClient) return <>{children}</>;
  return <QueryClientProvider client={appQueryClient}>{children}</QueryClientProvider>;
}
