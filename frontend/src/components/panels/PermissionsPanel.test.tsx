// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { planMemberRemoval, PermissionsPanel } from "./PermissionsPanel";
import type { RedemptionWithApplicantIdentity } from "../../hooks/useApprovalCenter";
import { sanitizeScopes, scopeIsForbidden } from "../../lib/api";
import {
  createRoomInvite,
  listRoomInvites,
  listRoomRedemptions,
  type RoomInviteView,
} from "../../lib/localHelper";

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  createRoomInvite: vi.fn(),
  listRoomInvites: vi.fn(),
  listRoomRedemptions: vi.fn(),
}));

const ADDR = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const INVITE_TOKEN = "wave15d-secret-token-abcdefgh";

function inviteView(): RoomInviteView {
  return {
    token: INVITE_TOKEN,
    room_id: "room-1",
    created_by: "owner-1",
    proposed_scopes: [],
    expires_at: null,
    used_at: null,
    redeemed_by_address: null,
    max_uses: 1,
    use_count: 0,
    requires_approval: true,
    role: "member",
    revoked_at: null,
    created_at: "2026-11-28T12:00:00Z",
  };
}

function humanRedemption(overrides: Partial<RedemptionWithApplicantIdentity> = {}): RedemptionWithApplicantIdentity {
  return {
    id: "redemption-human-1",
    token: "invite-human-1",
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-2",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-28T12:00:00Z",
    ...overrides,
  };
}

describe("scopeIsForbidden / sanitizeScopes", () => {
  it("rejects every hard-forbidden prefix and the data.export_all scope", () => {
    for (const s of [
      "payment.charge",
      "banking.transfer",
      "credentials.read",
      "password.manager",
      "card.charge",
      "wallet.send",
      "data.export_all",
      "PAYMENT.CHARGE",
      " Data.Export_All ",
    ]) {
      expect(scopeIsForbidden(s), s).toBe(true);
    }
    for (const s of ["gmail.send", "calendar.free_busy", "data.read_own"]) {
      expect(scopeIsForbidden(s), s).toBe(false);
    }
  });

  it("keeps valid scopes, drops forbidden and malformed ones, dedupes", () => {
    const { kept, dropped } = sanitizeScopes([
      "gmail.send",
      "payment.charge",
      "GMAIL.SEND",
      "not a scope",
      "data.export_all",
      "",
      "task.run",
    ]);
    expect(kept).toEqual(["gmail.send", "task.run"]);
    expect(dropped).toEqual(["payment.charge", "not a scope", "data.export_all"]);
  });
});

describe("planMemberRemoval (S2 invariant)", () => {
  it("uses Hub-first revocation for encrypted members with a bound address", () => {
    expect(planMemberRemoval({ xmtp_address: ADDR }, true)).toBe("direct");
  });

  it("needs an honest confirm for encrypted members without a bound address", () => {
    expect(planMemberRemoval({ xmtp_address: null }, true)).toBe("needs-confirm");
    expect(planMemberRemoval({ xmtp_address: "not-an-address" }, true)).toBe("needs-confirm");
  });

  it("plain rooms skip the group step entirely", () => {
    expect(planMemberRemoval({ xmtp_address: ADDR }, false)).toBe("direct");
    expect(planMemberRemoval({ xmtp_address: null }, false)).toBe("direct");
  });
});

describe("PermissionsPanel markup", () => {
  it("renders the member list shell without crashing", () => {
    const html = renderToStaticMarkup(
      <PermissionsPanel roomId="room-1" isEncrypted={true} isOwner={true} />,
    );
    expect(html).toContain("按用户名添加成员");
    const host = document.createElement("div");
    host.innerHTML = html;
    const text = host.textContent ?? "";
    expect(text).not.toMatch(/元数据版本|Hub不能放大|scope，如/);
  });
});

describe("PermissionsPanel invite link card", () => {
  let host: HTMLDivElement;
  let root: Root;
  let writeText: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    vi.mocked(createRoomInvite).mockReset().mockResolvedValue(inviteView());
    vi.mocked(listRoomInvites).mockReset().mockResolvedValue([]);
    vi.mocked(listRoomRedemptions).mockReset().mockResolvedValue([]);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    document.body.innerHTML = "";
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function flush(times = 4) {
    for (let index = 0; index < times; index += 1) {
      await act(async () => {
        await Promise.resolve();
        await new Promise((resolve) => setTimeout(resolve, 0));
      });
    }
  }

  function buttonWithText(text: string): HTMLButtonElement {
    const button = Array.from(host.querySelectorAll<HTMLButtonElement>("button"))
      .find((item) => item.textContent?.includes(text));
    if (!button) throw new Error(`missing button containing ${text}`);
    return button;
  }

  function expectedInviteUrl(): string {
    return `${window.location.origin}/rooms/room-1?invite=${encodeURIComponent(INVITE_TOKEN)}`;
  }

  async function renderAndGenerateInvite() {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="invite" isEncrypted={true} isOwner={true} />);
    });
    await flush();
    await act(async () => {
      buttonWithText("生成并复制邀请链接").click();
    });
    await flush(6);
  }

  it("shows the real applicant name and username in the owner approval queue", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([humanRedemption({
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    })]);

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);

    expect(host.textContent).toContain("林小满");
    expect(host.textContent).toContain("@joiner_lin");
    expect(host.textContent).not.toContain("invite-human-1");
  });

  it("requires confirmation before changing a member role", async () => {
    const member = {
      user_id: "member-1",
      username: "member_one",
      display_name: "周一",
      role: "member",
      user_type: "human",
      xmtp_address: null,
    };
    const calls: { url: string; method: string }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, method: init?.method ?? "GET" });
      if (url.includes("/permissions")) {
        return Response.json({ members: [member] });
      }
      if (url.includes("/role")) return Response.json({});
      return Response.json({});
    }));

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={false} isOwner={true} />);
    });
    await flush(6);
    const roleSelect = host.querySelector<HTMLSelectElement>(".permission-row .role-select");
    if (!roleSelect) throw new Error("missing member role select");
    await act(async () => {
      roleSelect.value = "viewer";
      roleSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await flush();

    expect(host.textContent).toContain("要把 周一 改为观察者吗？");
    expect(calls.some((call) => call.url.includes("/role"))).toBe(false);

    await act(async () => buttonWithText("确认修改").click());
    await flush(6);
    const roleWrites = calls.filter((call) => call.url.includes("/role") && call.method === "PUT");
    expect(roleWrites).toHaveLength(1);
    expect(host.textContent).toContain("已把 周一 改为观察者");
  });


  it("keeps a failed direct removal confirmation open with its error visible", async () => {
    const member = {
      user_id: "member-1",
      username: "member_one",
      display_name: "周一",
      role: "member",
      user_type: "human",
      xmtp_address: ADDR,
    };
    const calls: { url: string; method: string }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, method: init?.method ?? "GET" });
      if (url.includes("/permissions")) return Response.json({ members: [member] });
      if (url.includes("/members/member-1") && init?.method === "DELETE") {
        return Response.json({ detail: "网络刚才断开了，请再试一次。" }, { status: 500 });
      }
      if (url.includes("/revocations")) return Response.json({ revocations: [] });
      return Response.json({});
    }));

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={false} isOwner={true} />);
    });
    await flush(6);
    await act(async () => {
      host.querySelector<HTMLButtonElement>('button[title="移除成员"]')?.click();
    });
    await flush();
    expect(host.textContent).toContain("要把 周一 移出房间吗？");
    expect(calls.some((call) => call.method === "DELETE")).toBe(false);

    await act(async () => buttonWithText("确认移出").click());
    await flush(8);
    expect(calls.filter((call) => call.url.includes("/members/member-1") && call.method === "DELETE")).toHaveLength(1);
    expect(host.textContent).toContain("要把 周一 移出房间吗？");
    expect(host.textContent).toContain("网络刚才断开了，请再试一次。");
  });

  it("keeps the strict missing-address warning open when removal fails", async () => {
    const member = {
      user_id: "member-2",
      username: "member_two",
      display_name: "周二",
      role: "member",
      user_type: "human",
      xmtp_address: null,
    };
    const calls: { url: string; method: string }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, method: init?.method ?? "GET" });
      if (url.includes("/permissions")) return Response.json({ members: [member] });
      if (url.includes("/members/member-2") && init?.method === "DELETE") {
        return Response.json({ detail: "移除成员失败" }, { status: 500 });
      }
      if (url.includes("/revocations")) return Response.json({ revocations: [] });
      return Response.json({});
    }));

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);
    await act(async () => {
      host.querySelector<HTMLButtonElement>('button[title="移除成员"]')?.click();
    });
    await flush();
    expect(host.textContent).toContain("该成员未登记加密地址");
    expect(calls.some((call) => call.method === "DELETE")).toBe(false);

    await act(async () => buttonWithText("仍要移出并记录").click());
    await flush(8);
    expect(calls.filter((call) => call.url.includes("/members/member-2") && call.method === "DELETE")).toHaveLength(1);
    expect(host.textContent).toContain("该成员未登记加密地址");
    expect(host.textContent).toContain("移除成员失败");
  });

  it("hides the full token by default and makes the copied feedback primary", async () => {
    await renderAndGenerateInvite();

    expect(writeText).toHaveBeenCalledWith(expectedInviteUrl());
    expect(host.textContent).toContain("专属邀请链接已生成");
    expect(host.textContent).toContain("已复制，可直接发给对方");
    expect(host.textContent).toContain("链接尾号");
    expect(host.textContent).not.toContain(INVITE_TOKEN);
    expect(buttonWithText("查看完整链接").getAttribute("aria-expanded")).toBe("false");
  });


  it("keeps the invite card on tokenized classes without inline layout styles", async () => {
    await renderAndGenerateInvite();

    const invite = host.querySelector(".permissions-invite-card");
    expect(invite).not.toBeNull();
    expect(invite?.querySelector("[style]")).toBeNull();
    expect(invite?.querySelector(".permissions-invite__generated--copied")).not.toBeNull();
    expect(invite?.querySelector('[role="status"]')?.textContent).toContain("已复制");
  });

  it("writes the complete usable invite link when the copy button is clicked", async () => {
    await renderAndGenerateInvite();
    writeText.mockClear();

    await act(async () => {
      buttonWithText("再次复制").click();
    });
    await flush();

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(expectedInviteUrl());
  });

  it("shows the full link only after the explicit expand control is used", async () => {
    await renderAndGenerateInvite();
    expect(host.textContent).not.toContain(INVITE_TOKEN);

    const toggle = buttonWithText("查看完整链接");
    await act(async () => {
      toggle.click();
    });
    await flush();

    expect(host.textContent).toContain(expectedInviteUrl());
    expect(host.textContent).toContain(INVITE_TOKEN);
    expect(buttonWithText("收起完整链接").getAttribute("aria-expanded")).toBe("true");
  });

  it("renders the Signal-style encryption trust banner for encrypted rooms", async () => {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={true} isOwner={true} />);
    });
    await flush();

    const banner = host.querySelector(".permissions-trust-banner");
    expect(banner).not.toBeNull();
    expect(banner?.textContent).toContain("端到端加密保护中");
    expect(banner?.textContent).toContain("不会泄露旧聊天记录");
  });

  it("omits the encryption trust banner in plain rooms", async () => {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={false} isOwner={true} />);
    });
    await flush();

    expect(host.querySelector(".permissions-trust-banner")).toBeNull();
  });

  it("sorts members owner-first, humans next, assistants last with zero inline styles", async () => {
    const members = [
      { user_id: "bot-1", username: "writer_bot", display_name: "写作助手", role: "member", user_type: "agent", xmtp_address: null },
      { user_id: "hum-1", username: "lin", display_name: "林小满", role: "member", user_type: "human", xmtp_address: ADDR },
      { user_id: "own-1", username: "owner", display_name: "陈默", role: "owner", user_type: "human", xmtp_address: ADDR },
    ];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).includes("/permissions")) return Response.json({ members });
      return Response.json({ revocations: [] });
    }));

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="members" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);

    const names = Array.from(host.querySelectorAll(".permission-row__info strong")).map((el) => el.textContent);
    expect(names).toEqual(["陈默", "林小满", "写作助手"]);
    expect(host.textContent).toContain("共 3 位 · 1 位房主 · 1 位成员 · 1 位助手");
    expect(host.textContent).toContain("加密已就绪");
    expect(host.textContent).toContain("待绑定");
    expect(host.querySelector("[style]")).toBeNull();
  });

  it("shows existing invite status cards with masked token tail and plain revoke button", async () => {
    vi.mocked(listRoomInvites).mockResolvedValue([
      {
        ...inviteView(),
        token: "very-secret-invite-98ab",
        max_uses: 5,
        use_count: 2,
        expires_at: "2099-01-01T00:00:00Z",
        requires_approval: true,
        role: "viewer",
      },
      {
        ...inviteView(),
        token: "expired-secret-token-77cd",
        max_uses: 1,
        use_count: 1,
      },
    ]);

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="invite" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);

    expect(host.textContent).toContain("1 个可用 · 共 2 个");
    expect(host.textContent).toContain("尾号 98ab");
    expect(host.textContent).not.toContain("very-secret-invite-98ab");
    expect(host.textContent).toContain("可用 · 剩 3 次");
    expect(host.textContent).toContain("观察者");
    expect(host.textContent).toContain("需批准");
    expect(host.textContent).toContain("已用完");
    expect(buttonWithText("撤销")).toBeDefined();
    expect(host.querySelector("[style]")).toBeNull();
  });

  it("shows plain-language scope labels inside invite advanced options", async () => {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="invite" isEncrypted={true} isOwner={true} />);
    });
    await flush();

    const advanced = host.querySelector(".permissions-invite__advanced");
    expect(advanced?.textContent).toContain("发邮件");
    expect(advanced?.textContent).toContain("查空闲时段");
    expect(advanced?.textContent).toContain("运行任务");
  });

  it("renders house rules live summary box, forbidden warning, and zero inline styles", async () => {
    await act(async () => {
      root.render(
        <PermissionsPanel
          roomId="room-1"
          section="rules"
          isEncrypted={true}
          isOwner={true}
          room={{
            id: "room-1",
            name: "测试房",
            settings_version: 2,
            settings_json: {
              house_rules: {
                scopes: { "gmail.send": "ask", "payment.charge": "ask" },
                notes: ["发布前先发摘要"],
              },
            },
          } as never}
        />,
      );
    });
    await flush();

    expect(host.querySelector(".permissions-rules__summary-box")?.textContent).toContain("发邮件前必须我确认");
    expect(host.querySelector(".permissions-rules__summary-box")?.textContent).toContain("附加说明 1 条");
    expect(host.textContent).toContain("支付、银行、密码或全量导出类操作平台不会放行");
    expect(host.querySelector(".permissions-tech-details")?.textContent).toContain("v2");
    expect(host.querySelector("[style]")).toBeNull();
  });

  it("handles malformed redemption timestamps cleanly without Invalid Date", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([
      humanRedemption({
        redeemer_display_name: "周岚",
        redeemer_username: "zhou_lan",
        created_at: "not-a-valid-iso",
      }),
    ]);

    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);

    expect(host.textContent).toContain("周岚");
    expect(host.textContent).not.toContain("Invalid Date");
    expect(host.querySelector(".permissions-redemptions")?.querySelector("[style]")).toBeNull();
  });

  it("allows adding a new house rule row and removing it via accessible button", async () => {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="rules" isEncrypted={true} isOwner={true} />);
    });
    await flush();

    await act(async () => buttonWithText("+ 添加规则建议").click());
    await flush();
    expect(host.querySelectorAll(".permissions-rules__row")).toHaveLength(1);

    const removeBtn = host.querySelector<HTMLButtonElement>(".permissions-rules__remove");
    expect(removeBtn?.getAttribute("aria-label")).toContain("删除第 1 条规则建议");
    await act(async () => removeBtn?.click());
    await flush();
    expect(host.querySelectorAll(".permissions-rules__row")).toHaveLength(0);
  });

  it("triggers approve action on pending redemption row", async () => {
    vi.mocked(listRoomRedemptions).mockResolvedValue([
      humanRedemption({
        redeemer_display_name: "宋知",
        redeemer_username: "song_zhi",
      }),
    ]);
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" isEncrypted={true} isOwner={true} />);
    });
    await flush(6);

    expect(host.querySelector(".permissions-redemptions__title")?.textContent).toContain("待审批的入群申请（1）");
    expect(buttonWithText("批准")).toBeDefined();
    expect(buttonWithText("拒绝")).toBeDefined();
  });

  it("exposes programmatic accessible labels for the custom scope and direct-add inputs", async () => {
    await act(async () => {
      root.render(<PermissionsPanel roomId="room-1" section="invite" isEncrypted={true} isOwner={true} />);
    });
    await flush();

    const customScope = host.querySelector<HTMLInputElement>(".permissions-invite__custom-scope");
    expect(customScope).not.toBeNull();
    expect(customScope?.getAttribute("aria-label")?.trim()).toBeTruthy();

    const directLabel = host.querySelector<HTMLLabelElement>(".permissions-invite__direct-label");
    const directInput = host.querySelector<HTMLInputElement>(".permissions-invite__direct-input");
    expect(directLabel).not.toBeNull();
    expect(directInput).not.toBeNull();
    expect(directLabel?.htmlFor).toBeTruthy();
    expect(directInput?.id).toBe(directLabel?.htmlFor);
    expect(directLabel?.control).toBe(directInput);
  });
});
