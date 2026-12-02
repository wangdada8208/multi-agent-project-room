import { create } from "zustand";
import { lockXmtpIdentity, subscribeSessionInvalidation } from "../lib/xmtpUnlockSession";

export interface AuthUser {
  id: string;
  username: string;
  display_name: string;
  user_type: "human" | "agent";
  email?: string | null;
  email_verified?: boolean;
  avatar_url?: string | null;
  last_seen_at?: string | null;
}

interface AuthState {
  user: AuthUser | null;
  token: string | null;
  displayName: string;
  userType: "human" | "agent";
  isAuthenticated: boolean;
  setSession: (user: AuthUser, token: string) => void;
  logout: () => void;
}

const safeStorage =
  typeof localStorage !== "undefined" && typeof localStorage?.getItem === "function"
    ? localStorage
    : null;

let storedToken = safeStorage?.getItem("mapr-auth-token") ?? null;
const storedUser = safeStorage?.getItem("mapr-auth-user") ?? null;
let initialUser: AuthUser | null = null;
if (storedUser) {
  try {
    initialUser = JSON.parse(storedUser) as AuthUser;
  } catch {
    safeStorage?.removeItem("mapr-auth-user");
    safeStorage?.removeItem("mapr-auth-token");
    storedToken = null;
  }
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

function revokeSessionOnServer(token: string | null): void {
  if (!token) return;
  // Raw fetch intentionally avoids api.ts: api.ts imports this store for logout
  // on 401, so importing it here would create a circular module dependency.
  void fetch(`${API_BASE_URL}/api/v1/auth/logout`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    credentials: "omit",
    keepalive: true,
  }).catch(() => {
    // Local logout must still complete when the network or server is unavailable.
  });
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: initialUser,
  token: storedToken,
  displayName: initialUser?.display_name ?? "Human Demo",
  userType: initialUser?.user_type ?? "human",
  isAuthenticated: Boolean(storedToken && initialUser),
  setSession: (user, token) => {
    safeStorage?.setItem("mapr-auth-token", token);
    safeStorage?.setItem("mapr-auth-user", JSON.stringify(user));
    set({
      user,
      token,
      displayName: user.display_name,
      userType: user.user_type,
      isAuthenticated: true,
    });
  },
  logout: () => {
    revokeSessionOnServer(get().token);
    try {
      safeStorage?.removeItem("mapr-auth-token");
      safeStorage?.removeItem("mapr-auth-user");
    } catch {
      // A storage access failure must not prevent the in-memory logout.
    }
    lockXmtpIdentity("logout");
  },
}));

subscribeSessionInvalidation((reason) => {
  if (reason !== "logout") return;
  useAuthStore.setState({
    user: null,
    token: null,
    displayName: "Human Demo",
    userType: "human",
    isAuthenticated: false,
  });
});
