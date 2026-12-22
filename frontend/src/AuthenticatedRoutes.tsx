import { lazy } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { loadRoomPage } from "./lib/routeLoaders";
import { useAuthStore } from "./stores/authStore";

const HomePage = lazy(() => import("./pages/HomePage"));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage"));
const AgentsPage = lazy(() => import("./pages/AgentsPage"));
const ApprovalsPage = lazy(() => import("./pages/ApprovalsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const HelperPage = lazy(() => import("./pages/HelperPage"));
const SetupPage = lazy(() => import("./pages/SetupPage"));
const RoomPage = lazy(() => loadRoomPage());

function RoomRoute() {
  const { roomId } = useParams();
  const userId = useAuthStore((state) => state.user?.id);
  return <RoomPage key={`${userId}:${roomId}`} />;
}

export default function AuthenticatedRoutes() {
  return (
    <Routes>
      <Route path="/home" element={<HomePage />} />
      <Route path="/agents" element={<AgentsPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/approvals" element={<ApprovalsPage />} />
      <Route path="/setup" element={<OnboardingPage />} />
      <Route path="/setup/:roomId" element={<SetupPage />} />
      <Route path="/rooms/:roomId" element={<RoomRoute />} />
      <Route path="/helper" element={<HelperPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
