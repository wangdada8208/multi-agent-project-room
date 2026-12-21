// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { changePassword, fetchRooms, getHomeSummary } from "../lib/api";
import { useAuthStore } from "../stores/authStore";
import { SettingsPage } from "./SettingsPage";

vi.mock("../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../lib/api")>(),
  changePassword: vi.fn(),
  fetchRooms: vi.fn(),
  getHomeSummary: vi.fn(),
}));

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;
let priorAuth: ReturnType<typeof useAuthStore.getState>;

function inputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

async function flush() {
  await act(async () => Promise.resolve());
}

async function renderSettings() {
  await act(async () => root.render(<QueryClientProvider client={queryClient}>
    <MemoryRouter initialEntries={["/settings"]}><SettingsPage /></MemoryRouter>
  </QueryClientProvider>));
  await flush();
}

function button(label: string): HTMLButtonElement {
  const found = [...container.querySelectorAll("button")].find((el) => el.textContent?.includes(label));
  if (!found) throw new Error(`missing button ${label}`);
  return found;
}

beforeEach(() => {
  priorAuth = useAuthStore.getState();
  useAuthStore.setState({
    user: { id: "user-1", username: "owner", display_name: "房主", user_type: "human" },
    token: "test-token", displayName: "房主", userType: "human", isAuthenticated: true,
  });
  vi.clearAllMocks();
  vi.mocked(fetchRooms).mockResolvedValue([]);
  vi.mocked(getHomeSummary).mockResolvedValue(null);
  vi.mocked(changePassword).mockResolvedValue({ changed: true, revoked_other_sessions: true });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  queryClient = new QueryClient();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  useAuthStore.setState(priorAuth);
  container.remove();
  vi.unstubAllGlobals();
});

it("collects account, theme, password, session, and encryption recovery in settings", async () => {
  await renderSettings();
  expect(container.textContent).toContain("设置");
  expect(container.textContent).toContain("房主");
  expect(container.textContent).toContain("外观");
  expect(container.textContent).toContain("登录密码");
  expect(container.textContent).toContain("加密恢复");
  expect(container.textContent).toContain("登录设备");

  const light = container.querySelector<HTMLInputElement>('.settings-theme-grid input[value="light"]');
  expect(light).toBeTruthy();
  await act(async () => light!.click());
  expect(localStorage.getItem("mapr-theme")).toBe("light");
  expect(document.documentElement.dataset.theme).toBe("light");
});

it("requires matching new passwords before calling the password change API", async () => {
  await renderSettings();
  const inputs = [...container.querySelectorAll<HTMLInputElement>(".settings-form input")];
  await act(async () => {
    inputValue(inputs[0], "old-password");
    inputValue(inputs[1], "new-password-1");
    inputValue(inputs[2], "new-password-2");
  });
  await act(async () => button("保存新密码").click());
  expect(changePassword).not.toHaveBeenCalled();
  expect(container.textContent).toContain("两次输入的新密码不一致");

  await act(async () => inputValue(inputs[2], "new-password-1"));
  await act(async () => button("保存新密码").click());
  await flush();
  expect(changePassword).toHaveBeenCalledWith({ current_password: "old-password", new_password: "new-password-1" });
  expect(container.textContent).toContain("密码已修改，其他浏览器已退出");
});

it("exposes theme choices as one keyboard-friendly radio group", async () => {
  await renderSettings();
  const group = container.querySelector<HTMLElement>('[role="radiogroup"][aria-label="外观颜色"]');
  expect(group).toBeTruthy();
  const choices = [...group!.querySelectorAll<HTMLInputElement>('input[type="radio"]')];
  expect(choices.map((choice) => choice.value)).toEqual(["system", "light", "dark"]);

  const light = choices.find((choice) => choice.value === "light");
  expect(light).toBeTruthy();
  await act(async () => light!.click());
  expect(light!.checked).toBe(true);
  expect(localStorage.getItem("mapr-theme")).toBe("light");
});

it("links password mismatch feedback to the confirmation field and moves focus there", async () => {
  await renderSettings();
  const current = container.querySelector<HTMLInputElement>("#settings-current-password");
  const next = container.querySelector<HTMLInputElement>("#settings-new-password");
  const confirmInput = container.querySelector<HTMLInputElement>("#settings-confirm-password");
  expect(current && next && confirmInput).toBeTruthy();
  await act(async () => {
    inputValue(current!, "old-password");
    inputValue(next!, "new-password-1");
    inputValue(confirmInput!, "new-password-2");
  });
  await act(async () => button("保存新密码").click());

  expect(changePassword).not.toHaveBeenCalled();
  expect(container.querySelector("#settings-confirm-password-error")?.textContent).toContain("两次输入的新密码不一致");
  expect(confirmInput!.getAttribute("aria-invalid")).toBe("true");
  expect(confirmInput!.getAttribute("aria-describedby")).toContain("settings-confirm-password-error");
  expect(document.activeElement).toBe(confirmInput);
});

it("focuses the reset confirmation input when the recovery panel opens", async () => {
  await renderSettings();
  await act(async () => button("忘记口令，重设房间锁").click());
  const input = container.querySelector<HTMLInputElement>("#settings-reset-confirmation");
  expect(input).toBeTruthy();
  expect(document.activeElement).toBe(input);
  expect(input!.getAttribute("aria-describedby")).toContain("settings-reset-confirmation-hint");
});

it("explains and links an inexact reset confirmation instead of failing silently", async () => {
  await renderSettings();
  await act(async () => button("忘记口令，重设房间锁").click());
  const input = container.querySelector<HTMLInputElement>("#settings-reset-confirmation");
  expect(input).toBeTruthy();
  await act(async () => inputValue(input!, "重来"));
  await act(async () => {
    input!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  });

  expect(container.querySelector("#settings-reset-confirmation-error")?.textContent).toContain("请一字不差输入「重设」");
  expect(input!.getAttribute("aria-invalid")).toBe("true");
  expect(input!.getAttribute("aria-describedby")).toContain("settings-reset-confirmation-hint");
  expect(input!.getAttribute("aria-describedby")).toContain("settings-reset-confirmation-error");
  expect(document.activeElement).toBe(input);
});

it("requires the exact Chinese confirmation word before resetting the local room lock", async () => {
  localStorage.setItem("mapr-xmtp-vault", JSON.stringify({
    version: 1,
    salt: "0x1234",
    iv: "0x1234",
    ciphertext: "0x1234",
    iterations: 310000,
  }));
  await renderSettings();
  expect(container.textContent).toContain("这台设备的房间锁");
  expect(container.textContent).toContain("已设置");

  await act(async () => button("忘记口令，重设房间锁").click());
  const input = container.querySelector<HTMLInputElement>("#settings-reset-confirmation");
  expect(input).toBeTruthy();
  const confirm = button("确认重设");
  expect(confirm.disabled).toBe(true);

  await act(async () => inputValue(input!, "重来"));
  expect(confirm.disabled).toBe(true);
  await act(async () => inputValue(input!, " 重设"));
  expect(confirm.disabled).toBe(true);
  await act(async () => inputValue(input!, "重设"));
  expect(confirm.disabled).toBe(false);
  await act(async () => confirm.click());
  expect(localStorage.getItem("mapr-xmtp-vault")).toBeNull();
  expect(container.textContent).toContain("还没有设置");
});

it("leaves extra room-lock guidance folded and keeps the reset consequences visible", async () => {
  await renderSettings();
  const disclosure = [...container.querySelectorAll("details")]
    .find((details) => details.querySelector("summary")?.textContent === "更多关于房间锁的说明");
  expect(disclosure?.open).toBe(false);
  expect(disclosure?.textContent).toContain("在新设备上重新设置房间口令");
  const consequences = container.querySelector('[aria-label="重设前先看清楚"]');
  expect(consequences?.closest("details")).toBeNull();
  expect(consequences?.textContent).toContain("旧聊天");
});

it("renders the encryption posture summary card with unset state and privacy promises", async () => {
  await renderSettings();
  const posture = container.querySelector<HTMLElement>(".settings-posture");
  expect(posture?.dataset.posture).toBe("unset");
  expect(posture?.textContent).toContain("待设置");
  expect(posture?.textContent).toContain("还没有在这台设备设置房间锁");
  expect(posture?.textContent).toContain("口令只留在这台设备");
  expect(posture?.textContent).toContain("服务器看不到明文");
  expect(posture?.textContent).toContain("重设只影响当前设备");
});

it("updates the encryption posture summary card to locked when a local vault exists", async () => {
  localStorage.setItem("mapr-xmtp-vault", JSON.stringify({
    version: 1,
    salt: "0x1234",
    iv: "0x1234",
    ciphertext: "0x1234",
    iterations: 310000,
  }));
  await renderSettings();
  const posture = container.querySelector<HTMLElement>(".settings-posture");
  expect(posture?.dataset.posture).toBe("locked");
  expect(posture?.textContent).toContain("已上锁");
  expect(posture?.textContent).toContain("房间锁已设置，目前处于锁定状态");
});

it("provides five in-page section jump links pointing to rendered cards", async () => {
  await renderSettings();
  const nav = container.querySelector<HTMLElement>('nav[aria-label="设置分组"]');
  expect(nav).toBeTruthy();
  const links = [...nav!.querySelectorAll<HTMLAnchorElement>("a")];
  expect(links).toHaveLength(5);
  for (const link of links) {
    const targetId = link.getAttribute("href")?.replace(/^#/, "");
    expect(targetId).toBeTruthy();
    expect(container.querySelector(`#${targetId}`)).not.toBeNull();
  }
});

it("switches to dark theme and keeps settings labels free of engineering jargon", async () => {
  await renderSettings();
  const dark = container.querySelector<HTMLInputElement>('.settings-theme-grid input[value="dark"]');
  expect(dark).toBeTruthy();
  await act(async () => dark!.click());
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(container.textContent).not.toMatch(/\b(?:XMTP|vault|MCP|CLI|token|endpoint|payload)\b|0x[0-9a-fA-F]{4,}/i);
});

it("sanitizes backend password errors containing engineering jargon", async () => {
  vi.mocked(changePassword).mockRejectedValueOnce(new Error("JWT token rejected at endpoint"));
  await renderSettings();
  const inputs = [...container.querySelectorAll<HTMLInputElement>(".settings-form input")];
  await act(async () => {
    inputValue(inputs[0], "old-password");
    inputValue(inputs[1], "new-password-1");
    inputValue(inputs[2], "new-password-1");
  });
  await act(async () => button("保存新密码").click());
  await flush();
  const alert = container.querySelector('[role="alert"]');
  expect(alert?.textContent).toBe("修改密码失败，请重试。");
});

it("maps short-password backend error to the new password field", async () => {
  vi.mocked(changePassword).mockRejectedValueOnce(new Error("新密码长度至少需要 8 位"));
  await renderSettings();
  const inputs = [...container.querySelectorAll<HTMLInputElement>(".settings-form input")];
  await act(async () => {
    inputValue(inputs[0], "old-password");
    inputValue(inputs[1], "new-password-1");
    inputValue(inputs[2], "new-password-1");
  });
  await act(async () => button("保存新密码").click());
  await flush();
  expect(container.querySelector("#settings-new-password-error")?.textContent).toContain("至少需要 8 位");
  expect(document.activeElement).toBe(container.querySelector("#settings-new-password"));
});

it("keeps SettingsPage CSS purely tokenized with zero hardcoded hex colors", async () => {
  const nodeFs = await import(["node", "fs"].join(":"));
  const css: string = nodeFs.readFileSync("src/pages/SettingsPage.css", "utf8");
  expect(css).not.toMatch(/#[0-9a-f]{3,8}/iu);
  expect(css).toContain("background: var(--bg-subtle);");
  expect(css).toContain("border-radius: var(--r-lg);");
});

it("keeps the three privacy promises visible inside the encryption posture card", async () => {
  await renderSettings();
  const list = container.querySelector(".settings-posture__promises");
  expect(list?.textContent).toContain("口令只留在这台设备");
  expect(list?.textContent).toContain("服务器看不到明文");
  expect(list?.textContent).toContain("重设只影响当前设备");
});

it("uses calm tabular metrics inside the posture card summary band", async () => {
  await renderSettings();
  const metrics = container.querySelectorAll(".settings-posture__metrics > div");
  expect(metrics).toHaveLength(3);
  expect(container.querySelector(".settings-posture__metrics")?.textContent).toContain("房间锁");
  expect(container.querySelector(".settings-posture__metrics")?.textContent).toContain("当前会话");
  expect(container.querySelector(".settings-posture__metrics")?.textContent).toContain("恢复演练");
});

it("folds additional room-lock details behind a native disclosure element", async () => {
  await renderSettings();
  const details = container.querySelector<HTMLDetailsElement>(".settings-advanced");
  expect(details).toBeTruthy();
  expect(details?.open).toBe(false);
  expect(details?.querySelector("summary")?.textContent).toContain("更多关于房间锁的说明");
});

it("renders the section navigation with five plain-language anchor links", async () => {
  await renderSettings();
  const links = [...container.querySelectorAll(".settings-section-nav__link")];
  expect(links).toHaveLength(5);
  expect(links.map((l) => l.textContent)).toEqual(["账号", "外观", "登录密码", "加密保护", "登录设备"]);
});

it("renders zero engineering jargon anywhere in default Settings copy", async () => {
  await renderSettings();
  expect(container.textContent).not.toMatch(/\b(?:XMTP|vault|MCP|Webhook|Hub API|scope|token|endpoint)\b|0x[0-9a-fA-F]{4,}/i);
});
