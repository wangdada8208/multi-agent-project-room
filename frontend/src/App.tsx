import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useVisualViewport } from "./hooks/useVisualViewport";
import { useAuthStore } from "./stores/authStore";
import { loadRoomPage } from "./lib/routeLoaders";

const TooltipProvider = lazy(() => import("./components/ui/base/TooltipProvider"));
const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const HomePage = lazy(() => import("./pages/HomePage"));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage"));
const AgentsPage = lazy(() => import("./pages/AgentsPage"));
const ApprovalsPage = lazy(() => import("./pages/ApprovalsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const HelperPage = lazy(() => import("./pages/HelperPage"));
const SetupPage = lazy(() => import("./pages/SetupPage"));
const RoomPage = lazy(() => loadRoomPage());
const SharedRoomPage = lazy(() => import("./pages/SharedRoomPage"));
const ConnectDemoPage = lazy(() => import("./pages/ConnectDemoPage"));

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
        <TooltipProvider>
          <Routes>
            <Route path="/login" element={<LoginRoute />} />
            <Route path="/register" element={<LoginRoute />} />
            <Route path="/shared/:token" element={<SharedRoomPage />} />
            <Route path="/connect-demo" element={<ConnectDemoPage />} />

            <Route path="/" element={<LandingPage />} />
            <Route path="/home" element={<RequireAuth><HomePage /></RequireAuth>} />
            <Route path="/agents" element={<RequireAuth><AgentsPage /></RequireAuth>} />
            <Route path="/settings" element={<RequireAuth><SettingsPage /></RequireAuth>} />
            <Route path="/approvals" element={<RequireAuth><ApprovalsPage /></RequireAuth>} />
            <Route path="/setup" element={<RequireAuth><OnboardingPage /></RequireAuth>} />
            <Route path="/setup/:roomId" element={<RequireAuth><SetupPage /></RequireAuth>} />
            <Route path="/rooms/:roomId" element={<RequireAuth><RoomRoute /></RequireAuth>} />
            <Route path="/helper" element={<RequireAuth><HelperPage /></RequireAuth>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </TooltipProvider>
      </Suspense>
    </ErrorBoundary>
  );
}
