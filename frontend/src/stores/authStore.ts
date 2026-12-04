import { create } from "zustand";
import { toast } from "../components/ui/Toast";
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
  logoutNotice: string | null;
  setSession: (user: AuthUser, token: string) => void;
  logout: () => void;
  revokeOtherSessions: () => Promise<boolean>;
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

async function postSessionRevocation(token: string, path: string): Promise<boolean> {
  // Raw fetch intentionally avoids api.ts: api.ts imports this store for logout
  // on 401, so importing it here would create a circular module dependency.
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      credentials: "omit",
      keepalive: true,
    });
    return response.ok;
  } catch {
    return false;
  }
}

const LOGOUT_NOTICE = "已退出当前浏览器，暂未确认远端会话注销。";
let sessionGeneration = 0;

export const useAuthStore = create<AuthState>((set, get) => ({
  user: initialUser,
  token: storedToken,
  displayName: initialUser?.display_name ?? "Human Demo",
  userType: initialUser?.user_type ?? "human",
  isAuthenticated: Boolean(storedToken && initialUser),
  logoutNotice: null,
  setSession: (user, token) => {
    sessionGeneration += 1;
    safeStorage?.setItem("mapr-auth-token", token);
    safeStorage?.setItem("mapr-auth-user", JSON.stringify(user));
    set({
      user,
      token,
      displayName: user.display_name,
      userType: user.user_type,
      isAuthenticated: true,
      logoutNotice: null,
    });
  },
  logout: () => {
    const { token, userType } = get();
    const generation = sessionGeneration;
    try {
      safeStorage?.removeItem("mapr-auth-token");
      safeStorage?.removeItem("mapr-auth-user");
    } catch {
      // A storage access failure must not prevent the in-memory logout.
    }
    lockXmtpIdentity("logout");
    if (token && userType === "human") {
      void postSessionRevocation(token, "/api/v1/auth/logout").then((confirmed) => {
        if (confirmed || generation !== sessionGeneration) return;
        set({ logoutNotice: LOGOUT_NOTICE });
        toast(LOGOUT_NOTICE, "danger");
      });
    }
  },
  revokeOtherSessions: async () => {
    const { token, userType } = get();
    if (!token || userType !== "human") return false;
    return postSessionRevocation(token, "/api/v1/auth/revoke-other-sessions");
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
