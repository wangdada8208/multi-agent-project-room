import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useVisualViewport } from "./hooks/useVisualViewport";
import { useAuthStore } from "./stores/authStore";
import { loadAgentsPage, loadApprovalsPage, loadRoomPage } from "./lib/routeLoaders";

const LandingPage = lazy(() =>
  import("./pages/LandingPage").then((m) => ({ default: m.LandingPage })),
);
const LoginPage = lazy(() =>
  import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })),
);
const HomePage = lazy(() =>
  import("./pages/HomePage").then((m) => ({ default: m.HomePage })),
);
const OnboardingPage = lazy(() =>
  import("./pages/OnboardingPage").then((m) => ({ default: m.OnboardingPage })),
);
const AgentsPage = lazy(() =>
  loadAgentsPage().then((m) => ({ default: m.AgentsPage })),
);
const ApprovalsPage = lazy(() =>
  loadApprovalsPage().then((m) => ({ default: m.ApprovalsPage })),
);
const SetupPage = lazy(() =>
  import("./pages/SetupPage").then((m) => ({ default: m.SetupPage })),
);
const RoomPage = lazy(() =>
  loadRoomPage().then((m) => ({ default: m.RoomPage })),
);
const SharedRoomPage = lazy(() =>
  import("./pages/SharedRoomPage").then((m) => ({ default: m.SharedRoomPage })),
);
const ConnectDemoPage = lazy(() =>
  import("./pages/ConnectDemoPage").then((m) => ({ default: m.ConnectDemoPage })),
);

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

function LoginRoute() {
  const { search } = useLocation();
  return <LoginPage key={search} />;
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
          <Route path="/login" element={<LoginRoute />} />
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
