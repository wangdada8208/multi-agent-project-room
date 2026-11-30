import { QueryClient, QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { useContext, type ComponentType, type ReactNode } from "react";

const workspaceQueryClient = new QueryClient();

export function WorkspaceQueryBoundary({ children }: { children: ReactNode }) {
  const parentClient = useContext(QueryClientContext);
  if (parentClient) return children;
  return <QueryClientProvider client={workspaceQueryClient}>{children}</QueryClientProvider>;
}

export function withWorkspaceQuery<P extends object>(Component: ComponentType<P>) {
  return function WorkspaceQueryPage(props: P) {
    return (
      <WorkspaceQueryBoundary>
        <Component {...props} />
      </WorkspaceQueryBoundary>
    );
  };
}
