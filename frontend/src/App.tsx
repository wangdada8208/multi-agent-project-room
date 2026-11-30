import { lazy, Suspense, type ComponentType, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useVisualViewport } from "./hooks/useVisualViewport";
import { useAuthStore } from "./stores/authStore";

function lazyWorkspace<P extends object>(load: () => Promise<ComponentType<P>>) {
  return lazy(async () => {
    const [Component, { withWorkspaceQuery }] = await Promise.all([
      load(),
      import("./components/WorkspaceQueryBoundary"),
    ]);
    return { default: withWorkspaceQuery(Component) };
  });
}

const LandingPage = lazy(() =>
  import("./pages/LandingPage").then((m) => ({ default: m.LandingPage })),
);
const LoginPage = lazy(() =>
  import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })),
);
const SharedRoomPage = lazy(() =>
  import("./pages/SharedRoomPage").then((m) => ({ default: m.SharedRoomPage })),
);
const ConnectDemoPage = lazy(() =>
  import("./pages/ConnectDemoPage").then((m) => ({ default: m.ConnectDemoPage })),
);

const HomePage = lazyWorkspace(() => import("./pages/HomePage").then((m) => m.HomePage));
const AgentsPage = lazyWorkspace(() => import("./pages/AgentsPage").then((m) => m.AgentsPage));
const ApprovalsPage = lazyWorkspace(() => import("./pages/ApprovalsPage").then((m) => m.ApprovalsPage));
const OnboardingPage = lazyWorkspace(() => import("./pages/OnboardingPage").then((m) => m.OnboardingPage));
const SetupPage = lazyWorkspace(() => import("./pages/SetupPage").then((m) => m.SetupPage));
const RoomPage = lazyWorkspace(() => import("./pages/RoomPage").then((m) => m.RoomPage));

function RequireAuth({ children }: { children: ReactNode }) {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const location = useLocation();
  if (!isAuthenticated) {
    const target = `${location.pathname}${location.search}${location.hash}`;
    return <Navigate to={`/login?next=${encodeURIComponent(target)}`} replace />;
  }
  return children;
}

function RoomRoute() {
  const { roomId } = useParams();
  const userId = useAuthStore((state) => state.user?.id);
  return <RoomPage key={`${userId}:${roomId}`} />;
}

export function App() {
  useVisualViewport();
  return (
    <ErrorBoundary>
      <Suspense
        fallback={
          <div className="loading-center loading-center--full">
            <span className="spinner" />
          </div>
        }
      >
        <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/shared/:token" element={<SharedRoomPage />} />
        <Route path="/connect-demo" element={<ConnectDemoPage />} />

        <Route path="/" element={<LandingPage />} />
        <Route path="/home" element={<RequireAuth><HomePage /></RequireAuth>} />
        <Route path="/agents" element={<RequireAuth><AgentsPage /></RequireAuth>} />
        <Route path="/approvals" element={<RequireAuth><ApprovalsPage /></RequireAuth>} />
        <Route path="/setup" element={<RequireAuth><OnboardingPage /></RequireAuth>} />
        <Route path="/setup/:roomId" element={<RequireAuth><SetupPage /></RequireAuth>} />
        <Route path="/rooms/:roomId" element={<RequireAuth><RoomRoute /></RequireAuth>} />
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}
