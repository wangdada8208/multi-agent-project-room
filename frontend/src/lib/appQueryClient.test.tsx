// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "./api";
import { appQueryClient } from "./appQueryClient";
import { useAuthStore, type AuthUser } from "../stores/authStore";

vi.mock("../components/ui/Toast", () => ({ toast: vi.fn() }));

const accountA: AuthUser = { id: "user-a", username: "a", display_name: "账号甲", user_type: "human" };
const accountB: AuthUser = { id: "user-b", username: "b", display_name: "账号乙", user_type: "human" };
const homeKey = ["home-summary"] as const;

function seedAccountAData() {
  appQueryClient.setQueryData(homeKey, { rooms: [{ id: "room-a", name: "账号甲的房间" }] });
}

function cachedRoomNames(): string {
  return JSON.stringify(appQueryClient.getQueryData(homeKey) ?? null);
}

describe("AppQueryProvider account isolation", () => {
  let priorAuth: ReturnType<typeof useAuthStore.getState>;

  beforeEach(() => {
    priorAuth = useAuthStore.getState();
    localStorage.clear();
    sessionStorage.clear();
    appQueryClient.clear();
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(Response.json({ ok: true })));
  });

  afterEach(() => {
    appQueryClient.clear();
    useAuthStore.setState(priorAuth);
    localStorage.clear();
    sessionStorage.clear();
    vi.unstubAllGlobals();
  });

  it("clears every cached query synchronously when the user signs out", () => {
    useAuthStore.getState().setSession(accountA, "token-a");
    seedAccountAData();
    expect(cachedRoomNames()).toContain("账号甲的房间");

    useAuthStore.getState().logout();

    expect(appQueryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(cachedRoomNames()).not.toContain("账号甲的房间");
  });

  it("clears every cached query synchronously when a 401 invalidates the session", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(Response.json({ detail: "expired" }, { status: 401 })));
    useAuthStore.getState().setSession(accountA, "expired-token");
    seedAccountAData();

    await appQueryClient.fetchQuery({
      queryKey: homeKey,
      queryFn: () => apiFetch("/api/v1/home-summary"),
      retry: false,
    }).catch(() => undefined);

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(appQueryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(cachedRoomNames()).not.toContain("账号甲的房间");
  });

  it("drops account A cache before account B can read it", () => {
    useAuthStore.getState().setSession(accountA, "token-a");
    seedAccountAData();

    useAuthStore.getState().setSession(accountB, "token-b");

    expect(appQueryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(appQueryClient.getQueryData(homeKey)).toBeUndefined();
  });

  it("keeps the cache stable when the same account refreshes its session", () => {
    useAuthStore.getState().setSession(accountA, "token-a");
    seedAccountAData();

    useAuthStore.getState().setSession(accountA, "token-a-renewed");

    expect(appQueryClient.getQueryData(homeKey)).toEqual({ rooms: [{ id: "room-a", name: "账号甲的房间" }] });
  });
});
