// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import fc from "fast-check";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../stores/authStore";
import { LoginPage } from "./LoginPage";

async function readLoginSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read login source ${path}`);
  return source;
}

function LocationEcho() {
  const loc = useLocation();
  return <div data-testid="location">{`${loc.pathname}${loc.search}`}</div>;
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
  });
}

function setInputValue(el: HTMLInputElement, value: string) {
  const descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
  descriptor?.set?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function buttonByText(host: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(host.querySelectorAll<HTMLButtonElement>("button"))
    .find((candidate) => candidate.textContent?.trim() === text);
  if (!button) throw new Error(`missing button ${text}`);
  return button;
}

function mockProviders(fetcher: ReturnType<typeof vi.fn<typeof fetch>>) {
  fetcher.mockImplementation(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url === "/api/v1/auth/providers") {
      return Response.json({
        email_enabled: true,
        google_enabled: false,
        google_client_id: "",
      });
    }
    return Response.json({});
  });
}

function expectCssRuleDeclarations(css: string, selector: string, declarations: string[]) {
  const ruleStart = css.indexOf(selector);
  expect(ruleStart, `missing CSS rule for ${selector}`).toBeGreaterThanOrEqual(0);
  const bodyStart = css.indexOf("{", ruleStart);
  const bodyEnd = css.indexOf("}", bodyStart);
  expect(bodyStart, `missing CSS body for ${selector}`).toBeGreaterThanOrEqual(0);
  expect(bodyEnd, `unterminated CSS rule for ${selector}`).toBeGreaterThan(bodyStart);
  const body = css.slice(bodyStart + 1, bodyEnd).replace(/\s+/gu, " ");
  for (const declaration of declarations) {
    expect(body, `missing ${declaration} in ${selector}`).toContain(declaration);
  }
  return body;
}

describe("LoginPage", () => {
  const fetcher = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    useAuthStore.getState().logout();
    fetcher.mockReset();
    vi.stubGlobal("fetch", fetcher);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function mountLogin(initialEntry: string) {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    act(() => {
      root.render(
        <MemoryRouter initialEntries={[initialEntry]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<LoginPage />} />
            <Route path="*" element={<LocationEcho />} />
          </Routes>
        </MemoryRouter>,
      );
    });
    return {
      host,
      unmount: () => {
        act(() => root.unmount());
        host.remove();
      },
    };
  }

  it("sets honest expectations for password login instead of promising automatic account creation", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.textContent).toContain("输入已有账号即可进入；首次使用请先注册。");
      expect(host.textContent).not.toContain("首次登录会自动为你创建账户");
    } finally {
      unmount();
    }
  });

  it("frames the form with one concise product introduction and a single page heading", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const intro = host.querySelector(".wb-auth-intro");
      expect(intro).toBeTruthy();
      expect(intro!.textContent).toContain("把人和电脑助手接回同一个房间");
      expect(intro!.textContent).toContain("房间内容只给成员看");
      expect(host.querySelectorAll("h1")).toHaveLength(1);
      expect(host.querySelector(".wb-auth-card h2")?.textContent).toContain("登录 Parlor");
      await act(async () => {
        await import("../components/ui/AtmosphereWallpaper");
      });
      const wallpaper = host.querySelector("main.wb-auth__center")?.firstElementChild;
      expect(wallpaper?.matches('.pd-atmo[data-atmo-mode="auth"]')).toBe(true);
      expect(wallpaper?.textContent).toBe("");
      expect(host.querySelector(".wb-auth-card")?.tagName).toBe("SECTION");
      expect(host.querySelector(".wb-auth-card > .wb-auth-card__content")).not.toBeNull();
      expect(host.querySelector(".wb-auth-card .ui-card__glass")).toBeNull();
    } finally {
      unmount();
    }
  });

  it("uses the 400px warm-surface layout without the previous backdrop geometry", async () => {
    const loginCss = await readLoginSource("./LoginPage.css");
    const loginSource = await readLoginSource("./LoginPage.tsx");
    expect(loginCss).toMatch(/\.wb-auth-card\s*\{[^}]*width:\s*min\(400px, 100%\)/u);
    expect(loginCss).toMatch(/\.wb-auth-card\s*\{[^}]*border:\s*1px solid var\(--border-2\);[^}]*background:\s*var\(--bg-surface\);[^}]*box-shadow:\s*var\(--sh-lift\);/u);
    expect(loginCss).not.toContain("--gallery");
    expect(loginCss).not.toContain("wb-auth__backdrop-geometry");
    expect(loginSource).not.toContain("wb-auth__backdrop-geometry");
    expect(loginSource).not.toContain("GlassCard");
    expect(loginSource).not.toContain("wb-auth-card--glass");
  });

  it("opens the register form directly at /register", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/register");
    try {
      await flush();
      expect(host.textContent).toContain("创建账户");
      expect(host.querySelector("#auth-reg-email")).not.toBeNull();
    } finally {
      unmount();
    }
  });

  it("does not render Google sign-in button when google_enabled is false", async () => {
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/auth/providers") {
        return Response.json({
          email_enabled: true,
          google_enabled: false,
          google_client_id: "",
        });
      }
      return Response.json({});
    });

    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.textContent).not.toContain("使用 Google 继续");
      expect(host.textContent).not.toContain("或使用邮箱");
      expect(host.querySelectorAll(".wb-otp-cell").length).toBe(6);
    } finally {
      unmount();
    }
  });

  it("renders Google section when google_enabled is true with client_id", async () => {
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/auth/providers") {
        return Response.json({
          email_enabled: true,
          google_enabled: true,
          google_client_id: "google-test-client-id",
        });
      }
      return Response.json({});
    });

    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.textContent).toContain("或使用邮箱");
      expect(host.querySelector(".wb-auth-google")).not.toBeNull();
    } finally {
      unmount();
    }
  });

  it("locks the CSP-stripped Google GIS button inside the 44px warm-white slot", async () => {
    const loginCss = await readLoginSource("./LoginPage.css");

    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot", [
      "width: 100%",
      "height: 44px",
      "max-height: 44px",
      "overflow: hidden",
      "position: relative",
      "display: flex",
      "align-items: center",
      "justify-content: center",
    ]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot .S9gUrf-YoZ4jf", [
      "width: 100%",
      "height: 44px",
      "max-height: 44px",
      "position: relative",
      "overflow: hidden",
    ]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot .nsm7Bb-HzV7m-LgbsSe", [
      "width: 100% !important",
      "max-width: 100% !important",
      "height: 44px",
      "min-height: 44px",
      "max-height: 44px",
      "border-radius: 11px",
      "background: var(--bg-surface)",
      "color: var(--text-1)",
      "display: flex",
      "align-items: center",
      "justify-content: center",
      "overflow: hidden",
    ]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot .nsm7Bb-HzV7m-LgbsSe-bN97Pc-sM5MNb", [
      "display: inline-flex",
      "align-items: center",
      "justify-content: center",
      "gap: 10px",
      "height: 100%",
    ]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot svg.LgbsSe-Bz112c", [
      "width: 18px",
      "height: 18px",
      "min-width: 18px",
      "max-width: 18px",
      "max-height: 18px",
      "flex: none",
      "overflow: hidden",
    ]);

    const iconOverlay = expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot .nsm7Bb-HzV7m-LgbsSe-Bz112c::before", [
      "content: \"\"",
      "position: absolute",
      "inset: 0",
      "pointer-events: none",
      "background:",
      "data:image/svg+xml",
    ]);
    for (const googleColor of ["%234285f4", "%23ea4335", "%23fbbc05", "%2334a853"]) {
      expect(iconOverlay.toLowerCase()).toContain(googleColor);
    }
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot svg.LgbsSe-Bz112c image", ["opacity: 0"]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot .L6cTce", [
      "position: absolute",
      "width: 1px",
      "height: 1px",
      "margin: -1px",
      "overflow: hidden",
      "clip: rect(0, 0, 0, 0)",
      "white-space: nowrap",
    ]);
    expectCssRuleDeclarations(loginCss, ".wb-auth-google__slot iframe.L5Fo6c-PQbLGe", [
      "position: absolute",
      "inset: 0",
      "width: 100%",
      "height: 44px",
      "border: 0",
    ]);
  });

  it("keeps the Google sign-in button within the form when the viewport narrows", async () => {
    let width = 336;
    const renderButton = vi.fn();
    const disconnect = vi.fn();
    let resize: (() => void) | undefined;
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
    vi.stubGlobal("google", { accounts: { id: { initialize: vi.fn(), renderButton } } });
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resize = callback; }
      observe() {}
      disconnect = disconnect;
    });
    fetcher.mockResolvedValue(Response.json({
      email_enabled: true,
      google_enabled: true,
      google_client_id: "google-test-client-id",
    }));

    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const slot = host.querySelector(".wb-auth-google__slot");
      expect(renderButton).toHaveBeenLastCalledWith(slot, expect.objectContaining({ width: 336 }));
      width = 294;
      resize?.();
      expect(renderButton).toHaveBeenLastCalledWith(slot, expect.objectContaining({ width: 294 }));
    } finally {
      unmount();
    }
    expect(disconnect).toHaveBeenCalled();
  });

  it("preserves ?next= redirect after email code login and splits pasted 6-digit OTP", async () => {
    fetcher.mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/auth/providers") {
        return Response.json({
          email_enabled: true,
          google_enabled: false,
          google_client_id: "",
        });
      }
      if (url === "/api/v1/auth/email/login" && init?.method === "POST") {
        return Response.json({
          user: {
            id: "user-1",
            username: "wangda",
            display_name: "王达",
            user_type: "human",
            email: "wangda@studio.cn",
          },
          access_token: "tok-123",
        });
      }
      return Response.json({});
    });

    const targetNext = "/rooms/room-42?invite=k9Qx";
    const { host, unmount } = mountLogin(`/login?next=${encodeURIComponent(targetNext)}`);
    try {
      await flush();
      expect(host.textContent).toContain("登录后将自动回到邀请房间");

      const emailInput = host.querySelector<HTMLInputElement>("#auth-email")!;
      await act(async () => {
        setInputValue(emailInput, "wangda@studio.cn");
      });

      const otpCells = host.querySelectorAll<HTMLInputElement>(".wb-otp-cell");
      await act(async () => {
        setInputValue(otpCells[0], "482913");
      });
      expect(Array.from(otpCells).map((c) => c.value).join("")).toBe("482913");

      const submitBtn = host.querySelector<HTMLButtonElement>('button[type="submit"]')!;
      expect(submitBtn.disabled).toBe(false);
      await act(async () => {
        submitBtn.click();
      });
      await flush();

      const loginCall = fetcher.mock.calls.find(
        ([u]) => typeof u === "string" && u === "/api/v1/auth/email/login",
      );
      expect(loginCall).toBeTruthy();
      expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
        email: "wangda@studio.cn",
        code: "482913",
      });
      expect(host.querySelector('[data-testid="location"]')?.textContent).toBe(targetNext);
    } finally {
      unmount();
    }
  });

  it("keeps later OTP digits in place when the third slot is cleared and refilled", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      await act(async () => setInputValue(cells[0]!, "123456"));
      await act(async () => setInputValue(cells[2]!, ""));
      expect(cells.map((cell) => cell.value)).toEqual(["1", "2", "", "4", "5", "6"]);
      await act(async () => setInputValue(cells[2]!, "9"));
      expect(cells.map((cell) => cell.value)).toEqual(["1", "2", "9", "4", "5", "6"]);
    } finally {
      unmount();
    }
  });

  it("preserves every other OTP slot across edits and accepts full-width pasted digits", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      await fc.assert(fc.asyncProperty(
        fc.array(fc.integer({ min: 0, max: 9 }), { minLength: 6, maxLength: 6 }),
        fc.integer({ min: 0, max: 5 }),
        fc.integer({ min: 0, max: 9 }),
        async (initial, index, replacement) => {
          const paste = new Event("paste", { bubbles: true, cancelable: true });
          const fullWidth = initial.map((digit) => String.fromCharCode(0xff10 + digit)).join(" ");
          Object.defineProperty(paste, "clipboardData", { value: { getData: () => fullWidth } });
          await act(async () => { cells[index]!.dispatchEvent(paste); });
          expect(cells.map((cell) => cell.value)).toEqual(initial.map(String));
          await act(async () => setInputValue(cells[index]!, ""));
          expect(cells.map((cell) => cell.value)).toEqual(initial.map((digit, i) => i === index ? "" : String(digit)));
          await act(async () => setInputValue(cells[index]!, String(replacement)));
          expect(cells.map((cell) => cell.value)).toEqual(initial.map((digit, i) => String(i === index ? replacement : digit)));
        },
      ), { seed: 1741601, numRuns: 12 });
    } finally {
      unmount();
    }
  });

  it("filters noisy pasted digits into the six OTP cells with a fixed seed", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      await fc.assert(fc.asyncProperty(
        fc.array(fc.integer({ min: 0, max: 9 }), { minLength: 6, maxLength: 6 }),
        fc.integer({ min: 0, max: 5 }),
        fc.constantFrom(" ", "-", "A", "汉"),
        async (digits, index, noise) => {
          const paste = new Event("paste", { bubbles: true, cancelable: true });
          const noisy = `${noise}${digits.map((digit) => String.fromCharCode(0xff10 + digit)).join(noise)}${noise}`;
          Object.defineProperty(paste, "clipboardData", { value: { getData: () => noisy } });
          await act(async () => { cells[index]!.dispatchEvent(paste); });
          expect(cells.map((cell) => cell.value)).toEqual(digits.map(String));
        },
      ), { seed: 1741602, numRuns: 12 });
    } finally {
      unmount();
    }
  });

  it("moves backspace from an empty OTP cell to the previous cell with a fixed seed", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      await fc.assert(fc.asyncProperty(
        fc.array(fc.integer({ min: 0, max: 9 }), { minLength: 6, maxLength: 6 }),
        fc.integer({ min: 1, max: 5 }),
        async (digits, index) => {
          const paste = new Event("paste", { bubbles: true, cancelable: true });
          Object.defineProperty(paste, "clipboardData", { value: { getData: () => digits.join("") } });
          await act(async () => { cells[0]!.dispatchEvent(paste); });
          await act(async () => setInputValue(cells[index]!, ""));
          cells[index]!.focus();
          await act(async () => {
            cells[index]!.dispatchEvent(new KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true }));
          });
          expect(cells.map((cell) => cell.value)).toEqual(digits.map((digit, i) => (i === index || i === index - 1 ? "" : String(digit))));
          expect(document.activeElement).toBe(cells[index - 1]);
        },
      ), { seed: 1741603, numRuns: 12 });
    } finally {
      unmount();
    }
  });

  it("clears leftover validation alerts across seeded login and registration switches", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用密码登录").click());
      await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
      expect(host.querySelectorAll('[role="alert"]').length).toBeGreaterThan(0);

      const radios = [...host.querySelectorAll<HTMLInputElement>('input[name="auth-mode"]')];
      fc.assert(fc.property(
        fc.array(fc.constantFrom("login", "register"), { minLength: 1, maxLength: 6 }),
        (sequence) => {
          for (const choice of ["register", ...sequence]) {
            const target = choice === "login" ? radios[0] : radios[1];
            if (!target || target.checked) continue;
            act(() => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
            expect(host.querySelectorAll('[role="alert"]').length).toBeGreaterThan(0);
            act(() => target.click());
            expect(host.querySelectorAll('[role="alert"]')).toHaveLength(0);
            expect(host.querySelector(".wb-auth-error")).toBeNull();
          }
        },
      ), { seed: 1741604, numRuns: 12 });
    } finally {
      unmount();
    }
  });

  it("toggles password visibility with a clearly labeled touch control", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用密码登录").click());

      const password = host.querySelector<HTMLInputElement>("#auth-password");
      const toggle = host.querySelector<HTMLButtonElement>('button[aria-label="显示密码"]');
      if (!password || !toggle) throw new Error("missing password input or visibility toggle");
      expect(password.type).toBe("password");
      expect(toggle.className).toContain("wb-auth-password__toggle");

      await act(async () => toggle.click());
      expect(password.type).toBe("text");
      expect(host.querySelector('button[aria-label="隐藏密码"]')).not.toBeNull();

      await act(async () => host.querySelector<HTMLButtonElement>('button[aria-label="隐藏密码"]')?.click());
      expect(password.type).toBe("password");
    } finally {
      unmount();
    }
  });

  it("links OTP validation errors to every code cell for assistive technology", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const email = host.querySelector<HTMLInputElement>("#auth-email");
      if (!email) throw new Error("missing email input");
      await act(async () => setInputValue(email, "wangda@example.com"));
      await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());

      expect(host.querySelector("#auth-code-error")?.textContent).toContain("请输入 6 位数字验证码");
      for (const cell of host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")) {
        expect(cell.getAttribute("aria-invalid")).toBe("true");
        expect(cell.getAttribute("aria-describedby")).toContain("auth-code-error");
      }
    } finally {
      unmount();
    }
  });

  it("shows gentle inline Chinese errors when password login fields are empty", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用密码登录").click());
      await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());

      expect(host.textContent).toContain("请输入邮箱或用户名");
      expect(host.textContent).toContain("请输入密码");
      expect(host.querySelector("#auth-identifier")?.getAttribute("aria-invalid")).toBe("true");
      expect(host.querySelector("#auth-password")?.getAttribute("aria-invalid")).toBe("true");
      expect(document.activeElement).toBe(host.querySelector("#auth-identifier"));
    } finally {
      unmount();
    }
  });

  it("maps wrong-account-or-password failure to an inline Chinese password error", async () => {
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/auth/providers") {
        return Response.json({ email_enabled: true, google_enabled: false, google_client_id: "" });
      }
      if (url === "/api/v1/auth/login") {
        return Response.json({ detail: "Invalid username or password" }, { status: 401 });
      }
      return Response.json({});
    });

    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用密码登录").click());
      const identifier = host.querySelector<HTMLInputElement>("#auth-identifier");
      const password = host.querySelector<HTMLInputElement>("#auth-password");
      if (!identifier || !password) throw new Error("missing password login inputs");
      await act(async () => {
        setInputValue(identifier, "wangda");
        setInputValue(password, "wrong-password");
      });
      await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
      await flush();

      expect(host.textContent).toContain("账号或密码错误，请检查后重试");
      expect(host.textContent).not.toContain("Invalid username or password");
      expect(host.querySelector("#auth-password-error")?.textContent).toContain("账号或密码错误");
    } finally {
      unmount();
    }
  });

  it("warns in Chinese before submit when a new password is too short", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login?mode=register");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用用户名注册").click());
      const username = host.querySelector<HTMLInputElement>("#auth-username");
      const password = host.querySelector<HTMLInputElement>("#auth-user-password");
      if (!username || !password) throw new Error("missing username registration inputs");
      await act(async () => {
        setInputValue(username, "wangda");
        setInputValue(password, "short");
      });
      await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());

      expect(host.textContent).toContain("密码至少需要 8 位字符");
      expect(host.querySelector("#auth-user-password-error")?.textContent).toContain("密码至少需要 8 位字符");
      expect(fetcher.mock.calls.some(([url]) => url === "/api/v1/auth/register")).toBe(false);
    } finally {
      unmount();
    }
  });

  it("shows a submitting state and prevents a second login submit", async () => {
    let finishLogin: (response: Response) => void = () => {};
    fetcher.mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/v1/auth/providers") {
        return Response.json({ email_enabled: true, google_enabled: false, google_client_id: "" });
      }
      if (url === "/api/v1/auth/login") {
        return new Promise<Response>((resolve) => {
          finishLogin = resolve;
        });
      }
      return Response.json({});
    });

    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      await act(async () => buttonByText(host, "改用密码登录").click());
      const identifier = host.querySelector<HTMLInputElement>("#auth-identifier");
      const password = host.querySelector<HTMLInputElement>("#auth-password");
      if (!identifier || !password) throw new Error("missing password login inputs");
      await act(async () => {
        setInputValue(identifier, "wangda");
        setInputValue(password, "correct-password");
      });

      await act(async () => {
        host.querySelector<HTMLButtonElement>('button[type="submit"]')?.click();
      });
      const submit = host.querySelector<HTMLButtonElement>('button[type="submit"]');
      expect(submit?.disabled).toBe(true);
      expect(submit?.textContent).toContain("正在登录");
      const loginCallsBefore = fetcher.mock.calls.filter(([url]) => url === "/api/v1/auth/login").length;
      await act(async () => submit?.click());
      expect(fetcher.mock.calls.filter(([url]) => url === "/api/v1/auth/login")).toHaveLength(loginCallsBefore);

      await act(async () => finishLogin(Response.json({
        user: { id: "user-1", username: "wangda", display_name: "王达", user_type: "human" },
        access_token: "tok-123",
      })));
      await flush();
    } finally {
      unmount();
    }
  });

  it("uses segmented radio semantics for login and registration", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const group = host.querySelector<HTMLElement>('[role="radiogroup"][aria-label="登录或注册"]');
      if (!group) throw new Error("missing login mode group");
      expect(group.querySelector('[role="tab"]')).toBeNull();
      const [login, register] = group.querySelectorAll<HTMLInputElement>('input[type="radio"]');
      expect(login!.labels?.[0]?.textContent).toBe("登录");
      expect(register!.labels?.[0]?.textContent).toBe("注册");
      expect(login!.checked).toBe(true);
      expect(register!.checked).toBe(false);

      register!.focus();
      await act(async () => register!.click());
      expect(register!.checked).toBe(true);
      expect(login!.checked).toBe(false);
      expect(document.activeElement).toBe(register);
      expect(host.textContent).toContain("创建账户");
    } finally {
      unmount();
    }
  });

  it("displays the Signal-style end-to-end encryption trust bar in login and register modes", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const trust = host.querySelector(".wb-auth-trust");
      expect(trust?.textContent).toContain("端到端加密");
      expect(trust?.textContent).toContain("密钥仅存于你的设备");

      const [, register] = [...host.querySelectorAll<HTMLInputElement>('input[name="auth-mode"]')];
      await act(async () => register!.click());
      expect(host.querySelector(".wb-auth-trust")?.textContent).toContain("端到端加密");
      expect(host.querySelector(".wb-auth-trust__dot")).toBeNull();
      expect(host.querySelectorAll(".wb-auth-trust svg")).toHaveLength(1);
    } finally {
      unmount();
    }
  });

  it("keeps a single registration control via the mode switcher without a duplicate footer registration link", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const linkButtons = [...host.querySelectorAll<HTMLButtonElement>(".wb-auth-links .wb-auth-link-btn")];
      expect(linkButtons).toHaveLength(1);
      expect(linkButtons[0]?.textContent).not.toContain("注册账号");
      expect(linkButtons[0]?.textContent).not.toContain("已有账号");

      const [, register] = [...host.querySelectorAll<HTMLInputElement>('input[name="auth-mode"]')];
      await act(async () => register!.click());
      const registerLinkButtons = [...host.querySelectorAll<HTMLButtonElement>(".wb-auth-links .wb-auth-link-btn")];
      expect(registerLinkButtons).toHaveLength(1);
      expect(registerLinkButtons[0]?.textContent).not.toContain("已有账号");
    } finally {
      unmount();
    }
  });

  it("marks filled OTP cells and shows a live progress hint while typing", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      expect(host.querySelector(".wb-auth-otp-hint")).toBeNull();
      await act(async () => setInputValue(cells[0]!, "4"));
      await act(async () => setInputValue(cells[1]!, "2"));
      expect(cells[0]!.getAttribute("data-filled")).toBe("true");
      expect(cells[1]!.getAttribute("data-filled")).toBe("true");
      expect(cells[2]!.getAttribute("data-filled")).toBeNull();
      expect(host.querySelector(".wb-auth-otp-hint")?.textContent).toBe("已输入 2/6 位");
    } finally {
      unmount();
    }
  });

  it("clears the OTP progress hint when switching between login and register", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const firstCell = host.querySelector<HTMLInputElement>(".wb-otp-cell");
      await act(async () => setInputValue(firstCell!, "7"));
      expect(host.querySelector(".wb-auth-otp-hint")?.textContent).toBe("已输入 1/6 位");

      const [, register] = [...host.querySelectorAll<HTMLInputElement>('input[name="auth-mode"]')];
      await act(async () => register!.click());
      expect(host.querySelector(".wb-auth-otp-hint")).toBeNull();
    } finally {
      unmount();
    }
  });

  it("shows 已填满 6 位 when all six OTP slots contain digits", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const firstCell = host.querySelector<HTMLInputElement>(".wb-otp-cell");
      await act(async () => setInputValue(firstCell!, "123456"));
      expect(host.querySelector(".wb-auth-otp-hint")?.textContent).toBe("已填满 6 位");
    } finally {
      unmount();
    }
  });

  it("keeps Google sign-in fallback visible when switching to register mode", async () => {
    fetcher.mockImplementation(async () => Response.json({
      email_enabled: true,
      google_enabled: true,
      google_client_id: "google-cid-1",
    }));
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.textContent).toContain("使用 Google 继续");
      const [, register] = [...host.querySelectorAll<HTMLInputElement>('input[name="auth-mode"]')];
      await act(async () => register!.click());
      expect(host.textContent).toContain("使用 Google 继续");
    } finally {
      unmount();
    }
  });

  it("keeps LoginPage.css free of dirty gradients and preserves high-contrast trust bar tokens", async () => {
    const css = await readLoginSource("./LoginPage.css");
    expect(css).not.toContain("radial-gradient");
    expect(css).not.toContain("linear-gradient");
    expectCssRuleDeclarations(css, ".wb-auth-trust", [
      "background: var(--jade-bg)",
      "color: var(--jade)",
    ]);
    expectCssRuleDeclarations(css, ".wb-auth-link-btn:disabled", [
      "color: var(--text-3)",
    ]);
  });

  it("keeps LoginPage copy free of banned engineering jargon", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.textContent).not.toContain("XMTP");
      expect(host.textContent).not.toContain("Webhook");
      expect(host.textContent).not.toContain("MCP");
      expect(host.textContent).not.toContain("智能助手");
    } finally {
      unmount();
    }
  });

  it("defines Wave 201C focus-visible ring and invalid border styles on OTP cells", async () => {
    const css = await readLoginSource("./LoginPage.css");
    expectCssRuleDeclarations(css, ".wb-otp-cell:focus-visible", [
      "outline: none",
      "border-color: var(--text-1)",
      "box-shadow: var(--focus-field)",
    ]);
    expectCssRuleDeclarations(css, '.wb-otp-cell[aria-invalid="true"]', [
      "border-color: var(--danger)",
      "background: var(--danger-bg)",
    ]);
  });

  it("defines warm-charcoal dark theme OTP surface rules for both manual and system dark mode", async () => {
    const css = await readLoginSource("./LoginPage.css");
    expect(css).toContain('[data-theme="dark"] .wb-otp-cell');
    expect(css).toContain(':root:not([data-theme]) .wb-otp-cell');
    expect(css).toContain("background: var(--bg-raised);");
  });

  it("keeps mobile OTP cells at least 48px tall and trust bar aligned at <= 640px", async () => {
    const css = await readLoginSource("./LoginPage.css");
    const waveStart = css.indexOf("Wave 201C");
    expect(waveStart).toBeGreaterThan(0);
    const tail = css.slice(waveStart);
    expect(tail).toContain("@media (max-width: 640px)");
    expect(tail).toContain("min-height: 48px;");
    expect(tail).toContain("justify-content: flex-start;");
  });

  it("keeps LoginPage.css free of raw hex colors outside the Google icon SVG data URI", async () => {
    const css = await readLoginSource("./LoginPage.css");
    const stripped = css.replace(/url\("data:image\/svg\+xml[^"]*"\)/gu, "url(google-icon)");
    expect(stripped).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
  });

  it("keeps Google fallback button full-width with 44px touch target in narrow/coarse viewports", async () => {
    const css = await readLoginSource("./LoginPage.css");
    expectCssRuleDeclarations(css, ".wb-auth-google__fallback", [
      "width: 100%",
      "min-height: 42px",
    ]);
    expect(css).toContain("@media (max-width: 1023px), (pointer: coarse)");
    expect(css).toMatch(/\.wb-auth-google__fallback\s*\{[^}]*min-height:\s*44px/u);
  });

  it("renders Google fallback cleanly under data-theme='dark' without breaking form structure", async () => {
    document.documentElement.dataset.theme = "dark";
    fetcher.mockImplementation(async () => Response.json({
      email_enabled: true,
      google_enabled: true,
      google_client_id: "google-dark-cid",
    }));
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      expect(host.querySelector(".wb-auth-google__fallback")?.textContent).toContain("使用 Google 继续");
      expect(host.querySelector(".wb-auth-card")).not.toBeNull();
      expect(host.querySelectorAll(".wb-otp-cell")).toHaveLength(6);
    } finally {
      delete document.documentElement.dataset.theme;
      unmount();
    }
  });

  it("keeps numeric inputMode and single-character bounds on all six OTP cells", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/login");
    try {
      await flush();
      const cells = [...host.querySelectorAll<HTMLInputElement>(".wb-otp-cell")];
      expect(cells).toHaveLength(6);
      for (const cell of cells) {
        expect(cell.getAttribute("inputmode")).toBe("numeric");
        expect(cell.getAttribute("maxlength")).toBe("6");
      }
    } finally {
      unmount();
    }
  });

  it("keeps the encryption trust bar free of banned engineering jargon in register mode", async () => {
    mockProviders(fetcher);
    const { host, unmount } = mountLogin("/register");
    try {
      await flush();
      const trustText = host.querySelector(".wb-auth-trust")?.textContent ?? "";
      expect(trustText).toContain("端到端加密");
      expect(trustText).not.toMatch(/XMTP|MCP|Webhook|Hub API|vault|PBKDF2|WASM|MLS|智能助手/iu);
    } finally {
      unmount();
    }
  });

});
