// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { useAuthStore } from "./authStore";

describe("authStore logout", () => {
  it("revokes the current server session and still clears local state", () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error("offline"));
    vi.stubGlobal("fetch", fetchMock);
    useAuthStore.getState().setSession({
      id: "u1",
      username: "human",
      display_name: "Human",
      user_type: "human",
    }, "session-token");

    useAuthStore.getState().logout();

    expect(fetchMock).toHaveBeenCalledWith("/api/v1/auth/logout", expect.objectContaining({
      method: "POST",
      headers: { Authorization: "Bearer session-token" },
    }));
    expect(localStorage.getItem("mapr-auth-token")).toBeNull();
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    vi.unstubAllGlobals();
  });
});
