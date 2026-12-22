import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { useVisualViewport } from "./hooks/useVisualViewport";
import { useAuthStore } from "./stores/authStore";

const AppProviders = lazy(() =>
  Promise.all([
    import("./components/motion/WorkspaceMotion"),
    import("./components/ui/base/TooltipProvider"),
  ]).then(([motionMod, tooltipMod]) => {
    const WorkspaceMotion = motionMod.default;
    const TooltipProvider = tooltipMod.default;
    return {
      default: function AppProviders({ children }: { children: ReactNode }) {
        return (
          <WorkspaceMotion>
            <TooltipProvider>{children}</TooltipProvider>
          </WorkspaceMotion>
        );
      },
    };
  }),
);
const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const SharedRoomPage = lazy(() => import("./pages/SharedRoomPage"));
const ConnectDemoPage = lazy(() => import("./pages/ConnectDemoPage"));
const AuthenticatedRoutes = lazy(() => import("./AuthenticatedRoutes"));

const AUTH_PATH = /^\/(?:home|agents|settings|approvals|setup|rooms|helper)(?:\/|$)/;

function RequireAuth({ children }: { children: ReactNode }) {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const location = useLocation();
  if (!AUTH_PATH.test(location.pathname)) {
    return <Navigate to="/" replace />;
  }
  if (!isAuthenticated) {
    const target = `${location.pathname}${location.search}${location.hash}`;
    return <Navigate to={`/login?next=${encodeURIComponent(target)}`} replace />;
  }
  return children;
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
        <AppProviders>
          <Routes>
            <Route path="/login" element={<LoginRoute />} />
            <Route path="/register" element={<LoginRoute />} />
            <Route path="/shared/:token" element={<SharedRoomPage />} />
            <Route path="/connect-demo" element={<ConnectDemoPage />} />
            <Route path="/" element={<LandingPage />} />
            <Route path="*" element={<RequireAuth><AuthenticatedRoutes /></RequireAuth>} />
          </Routes>
        </AppProviders>
      </Suspense>
    </ErrorBoundary>
  );
}
