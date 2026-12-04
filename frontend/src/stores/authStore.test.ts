// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "./authStore";

vi.mock("../components/ui/Toast", () => ({ toast: vi.fn() }));

const user = { id: "u1", username: "human", display_name: "Human", user_type: "human" } as const;

afterEach(() => vi.unstubAllGlobals());

describe("authStore logout", () => {
  it.each(["offline", "server error"])("clears local state and reports unconfirmed revocation after %s", async (failure) => {
    const fetchMock = failure === "offline"
      ? vi.fn().mockRejectedValue(new Error("offline"))
      : vi.fn().mockResolvedValue({ ok: false });
    vi.stubGlobal("fetch", fetchMock);
    useAuthStore.getState().setSession(user, "session-token");

    useAuthStore.getState().logout();

    expect(fetchMock).toHaveBeenCalledWith("/api/v1/auth/logout", expect.objectContaining({
      method: "POST",
      headers: { Authorization: "Bearer session-token" },
    }));
    expect(localStorage.getItem("mapr-auth-token")).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    await vi.waitFor(() => expect(useAuthStore.getState().logoutNotice).toContain("暂未确认远端会话注销"));
  });

  it("does not carry a prior logout failure into a new login", async () => {
    let rejectLogout: (reason: Error) => void = () => { throw new Error("Missing logout request"); };
    const pending = new Promise<Response>((_, reject) => { rejectLogout = reject; });
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(pending));
    useAuthStore.getState().setSession(user, "first");
    useAuthStore.getState().logout();
    useAuthStore.getState().setSession(user, "second");
    rejectLogout(new Error("offline"));
    await pending.catch(() => undefined);
    expect(useAuthStore.getState().logoutNotice).toBeNull();
    expect(useAuthStore.getState().token).toBe("second");
  });

  it("clears local state without a notice after confirmed revocation", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    useAuthStore.getState().setSession(user, "confirmed");
    useAuthStore.getState().logout();
    await Promise.resolve();
    expect(useAuthStore.getState().logoutNotice).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
  });

  it("revokes other browser sessions without clearing the current session", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    useAuthStore.getState().setSession(user, "current-session");

    await expect(useAuthStore.getState().revokeOtherSessions()).resolves.toBe(true);

    expect(fetchMock).toHaveBeenCalledWith("/api/v1/auth/revoke-other-sessions", expect.objectContaining({
      method: "POST",
      headers: { Authorization: "Bearer current-session" },
    }));
    expect(useAuthStore.getState().token).toBe("current-session");
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });

  it.each(["offline", "server error"])("keeps the current session when revoking others is unconfirmed after %s", async (failure) => {
    const fetchMock = failure === "offline"
      ? vi.fn().mockRejectedValue(new Error("offline"))
      : vi.fn().mockResolvedValue({ ok: false });
    vi.stubGlobal("fetch", fetchMock);
    useAuthStore.getState().setSession(user, "current-session");

    await expect(useAuthStore.getState().revokeOtherSessions()).resolves.toBe(false);

    expect(useAuthStore.getState().token).toBe("current-session");
    expect(useAuthStore.getState().logoutNotice).toBeNull();
  });
});
