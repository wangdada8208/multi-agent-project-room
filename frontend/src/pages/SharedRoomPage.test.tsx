// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { containsBannedJargon } from "../lib/domain/onboardingFlow";
import { SharedRoomPage } from "./SharedRoomPage";

const mockFetchSharedRoomMessages = vi.fn();

class MockSharedLinkError extends Error {
  status: number;
  constructor(message: string, status = 404) {
    super(message);
    this.name = "SharedLinkError";
    this.status = status;
  }
}

vi.mock("../lib/api", () => ({
  fetchSharedRoomMessages: (...args: unknown[]) => mockFetchSharedRoomMessages(...args),
  SharedLinkError: class SharedLinkError extends Error {
    status: number;
    constructor(message: string, status = 404) {
      super(message);
      this.name = "SharedLinkError";
      this.status = status;
    }
  },
}));

let host: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  mockFetchSharedRoomMessages.mockReset();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
  });
}

function mountShared(token = "tok-1") {
  act(() => {
    root.render(
      <MemoryRouter initialEntries={[`/shared/${token}`]}>
        <Routes>
          <Route path="/shared/:token" element={<SharedRoomPage />} />
          <Route path="/login" element={<div data-testid="login-page">login</div>} />
          <Route path="/" element={<div data-testid="landing-page">landing</div>} />
        </Routes>
      </MemoryRouter>,
    );
  });
}

describe("SharedRoomPage", () => {
  it("shows a calm loading indicator while fetching the shared preview", async () => {
    mockFetchSharedRoomMessages.mockImplementation(() => new Promise(() => {}));
    mountShared();
    expect(host.textContent).toContain("正在加载房间预览");
    expect(host.querySelector('[aria-busy="true"]')).not.toBeNull();
  });

  it("renders a trusted room preview card with single primary CTA and messages", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({
      roomName: "发布冲刺 · 登录修复",
      messages: [
        {
          id: "m1",
          room_id: "r1",
          sender_id: "u1",
          sender_name: "王达",
          sender_type: "human",
          content: "大家先核对今天的改动。",
          created_at: "2026-12-19T08:00:00.000Z",
        },
        {
          id: "m2",
          room_id: "r1",
          sender_id: "a1",
          sender_name: "助手小陈",
          sender_type: "agent",
          content: "已复查完毕，没有发现阻塞问题。",
          created_at: "2026-12-19T08:02:00.000Z",
        },
      ],
    });
    mountShared("tok-ready");
    await flush();

    expect(host.querySelector("#shared-room-title")?.textContent).toBe("发布冲刺 · 登录修复");
    expect(host.textContent).toContain("只读分享视图");
    expect(host.textContent).toContain("当前展示 2 条公开工作记录");
    expect(host.textContent).toContain("王达");
    expect(host.textContent).toContain("助手小陈");
    expect(host.querySelector(".shared-msg__role")?.textContent).toBe("助手");
    expect(host.querySelectorAll(".ui-button--primary")).toHaveLength(1);
    expect(host.querySelector(".ui-button--primary")?.textContent).toContain("登录并参与协作");
    expect(containsBannedJargon(host.textContent ?? "")).toBe(false);
  });

  it("renders a clean empty state without wireframe clipart SVG", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({
      roomName: "安静房间",
      messages: [],
    });
    mountShared("tok-empty");
    await flush();

    expect(host.querySelector(".pd-empty__art")).toBeNull();
    expect(host.textContent).toContain("暂无公开消息");
    expect(host.textContent).toContain("房主公开发布记录后会显示在这里");
    expect(host.querySelector("#shared-room-title")?.textContent).toBe("安静房间");
  });

  it("falls back to a friendly room name when backend omits roomName", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({
      roomName: "   ",
      messages: [],
    });
    mountShared("tok-blank");
    await flush();
    expect(host.querySelector("#shared-room-title")?.textContent).toBe("受邀分享的房间");
  });

  it("shows dead-end-free recovery actions for invalid/expired links without retry button", async () => {
    const api = await import("../lib/api");
    mockFetchSharedRoomMessages.mockRejectedValue(new api.SharedLinkError("share link expired", 404));
    mountShared("tok-expired");
    await flush();

    expect(host.querySelector('[role="alert"]')).not.toBeNull();
    expect(host.textContent).toContain("无法打开这个分享链接");
    expect(host.textContent).toContain("已过期");
    expect(host.textContent).not.toContain("重试加载");
    expect(host.querySelector('.shared-error a[href="/login"]')?.textContent).toContain("登录查看我的房间");
    expect(host.querySelector('.shared-error a[href="/"]')?.textContent).toContain("返回首页");
    expect(containsBannedJargon(host.textContent ?? "")).toBe(false);
  });

  it("offers retry on transient network failures and reloads on click", async () => {
    mockFetchSharedRoomMessages
      .mockRejectedValueOnce(new Error("Failed to fetch"))
      .mockResolvedValueOnce({
        roomName: "恢复的房间",
        messages: [],
      });
    mountShared("tok-retry");
    await flush();

    expect(host.textContent).toContain("网络连接暂时中断");
    const retryBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("重试加载"));
    expect(retryBtn).toBeDefined();
    await act(async () => {
      retryBtn?.click();
    });
    await flush();

    expect(mockFetchSharedRoomMessages).toHaveBeenCalledTimes(2);
    expect(host.querySelector("#shared-room-title")?.textContent).toBe("恢复的房间");
  });

  it("sanitizes technical error messages from SharedLinkError", async () => {
    const api = await import("../lib/api");
    mockFetchSharedRoomMessages.mockRejectedValue(new api.SharedLinkError("XMTP traceback failure", 500));
    mountShared("tok-tech");
    await flush();
    expect(host.textContent).toContain("这个分享链接已失效或暂无权限查看");
    expect(containsBannedJargon(host.textContent ?? "")).toBe(false);
  });

  it("navigates to login when clicking the header action", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({ roomName: "测试房间", messages: [] });
    mountShared("tok-nav");
    await flush();
    const loginLink = host.querySelector<HTMLAnchorElement>('.topbar a[href="/login"]');
    expect(loginLink).not.toBeNull();
    await act(async () => {
      loginLink?.click();
    });
    expect(host.querySelector('[data-testid="login-page"]')).not.toBeNull();
  });

  it("renders human initial for sender when sender_name is provided", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({
      roomName: "协作室",
      messages: [
        {
          id: "m1",
          room_id: "r1",
          sender_id: "u1",
          sender_name: "alice",
          sender_type: "human",
          content: "你好",
          created_at: "2026-12-19T08:00:00.000Z",
        },
      ],
    });
    mountShared("tok-init");
    await flush();
    expect(host.querySelector(".shared-msg__avatar")?.textContent?.trim()).toBe("A");
  });

  it("falls back to sender_id when sender_name is missing", async () => {
    mockFetchSharedRoomMessages.mockResolvedValue({
      roomName: "协作室",
      messages: [
        {
          id: "m1",
          room_id: "r1",
          sender_id: "member-9",
          sender_name: "",
          sender_type: "human",
          content: "测试消息",
          created_at: "invalid-date",
        },
      ],
    });
    mountShared("tok-noid");
    await flush();
    expect(host.querySelector(".shared-msg__name")?.textContent).toBe("member-9");
    expect(host.querySelector(".shared-msg__time")?.textContent).toBe("时间未知");
    expect(MockSharedLinkError).toBeDefined();
  });
});
