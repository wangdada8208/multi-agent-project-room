// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { probeHelper, type HelperProbe } from "../../lib/localHelper";
import { PairingGuide } from "./PairingGuide";

vi.mock("../../lib/localHelper", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../lib/localHelper")>(),
  probeHelper: vi.fn(),
}));
vi.mock("../HelperIntroDemo", () => ({ HelperIntroDemo: () => null }));

const blockedProbe: HelperProbe = { state: "blocked" };
const runningProbe: HelperProbe = {
  state: "running",
  hello: {
    app: "mapr-helper",
    version: "0.1.0",
    paired: false,
    hub_origin: null,
    owner_display_name: null,
  },
};

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.mocked(probeHelper).mockReset().mockResolvedValue(blockedProbe);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  queryClient.clear();
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function renderGuide(onGenerate = vi.fn(), guided = false) {
  const pairing = {
    code: "mpc_test.code",
    expires_at: new Date(Date.now() + 600_000).toISOString(),
    remainingSeconds: 600,
    issuedAtMs: Date.now(),
  };
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <PairingGuide
          mobile={false}
          running={false}
          pairing={pairing}
          error=""
          hubOrigin="http://localhost:8000"
          presentation={guided ? "guided" : "standard"}
          onGenerate={onGenerate}
        />
      </QueryClientProvider>,
    );
  });
  await act(async () => {
    await Promise.resolve();
  });
}

async function advanceTime(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds);
  });
}

function buttonByText(text: string): HTMLButtonElement {
  const button = [...container.querySelectorAll<HTMLButtonElement>("button")]
    .find((candidate) => candidate.textContent?.trim() === text);
  if (!button) throw new Error(`找不到按钮「${text}」`);
  return button;
}

describe("Q14 pairing wait feedback", () => {
  it("shows elapsed wait time and the latest local probe state", async () => {
    await renderGuide();
    expect(container.textContent).toContain("已等待 0 秒");

    await advanceTime(15_000);

    expect(container.textContent).toContain("已等待 15 秒");
    expect(container.textContent).toContain("最近一次检查：浏览器暂时无法访问电脑助手");
    expect(buttonByText("立即重新检查")).toBeTruthy();
  });

  it("switches to an actionable troubleshooting card after waiting ninety seconds", async () => {
    await renderGuide();
    await advanceTime(74_000);
    expect(container.textContent).not.toContain("等了 75 秒，还没有找到电脑助手");

    await advanceTime(16_000);

    expect(container.textContent).toContain("等了 75 秒，还没有找到电脑助手");
    expect(container.textContent).toContain("命令有没有完整运行");
    expect(container.textContent).toContain("电脑有没有装好运行环境");
    expect(container.textContent).toContain("命令是不是在这台电脑上运行");
    expect(container.textContent).toContain("点此重新生成配对码");
    expect(container.textContent).not.toContain("正在等待电脑助手连接… 终端命令运行成功后，这个页面会自动更新。");
  });

  it("keeps the exact command folded in guided mode and labels the copy action plainly", async () => {
    await renderGuide(vi.fn(), true);
    await advanceTime(1);

    expect(buttonByText("复制安装指令")).toBeTruthy();
    expect(container.textContent).not.toContain("一键复制终端配对命令");
    const advanced = container.querySelector<HTMLDetailsElement>("details.wb-pairing__advanced");
    expect(advanced).toBeTruthy();
    expect(advanced!.open).toBe(false);
    expect(advanced!.textContent).toContain("查看完整安装命令");
    expect(container.textContent).toContain("页面还没连上电脑助手");
  });

  it("manually retries detection and renders the fresh probe result", async () => {
    await renderGuide();
    await advanceTime(1);
    const callsBefore = vi.mocked(probeHelper).mock.calls.length;
    vi.mocked(probeHelper).mockResolvedValue(runningProbe);

    await act(async () => buttonByText("立即重新检查").click());
    await act(async () => {
      await Promise.resolve();
    });

    expect(vi.mocked(probeHelper).mock.calls.length).toBeGreaterThan(callsBefore);
    expect(container.textContent).toContain("最近一次检查：已经找到电脑助手");
  });

  it("sets data-pairing-state=waiting then troubleshooting after 75s", async () => {
    await renderGuide();
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("waiting");
    await advanceTime(75_000);
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("troubleshooting");
  });

  it("disables copy command and foregrounds regenerate when pairing code is expired", async () => {
    const onGenerate = vi.fn();
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile={false}
            running={false}
            pairing={{
              code: "mpc_expired.code",
              expires_at: new Date(Date.now() - 1000).toISOString(),
              remainingSeconds: 0,
              issuedAtMs: Date.now() - 600_000,
            }}
            error=""
            hubOrigin="http://localhost:8000"
            onGenerate={onGenerate}
          />
        </QueryClientProvider>,
      );
    });
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("expired");
    const copyBtn = buttonByText("一键复制终端配对命令");
    expect(copyBtn.disabled).toBe(true);
    await act(async () => buttonByText("重新生成配对码").click());
    expect(onGenerate).toHaveBeenCalledTimes(1);
  });

  it("skips local helper probing and troubleshooting on mobile", async () => {
    vi.mocked(probeHelper).mockClear();
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile
            running={false}
            pairing={{
              code: "mpc_mobile.code",
              expires_at: new Date(Date.now() + 600_000).toISOString(),
              remainingSeconds: 600,
              issuedAtMs: Date.now(),
            }}
            error=""
            hubOrigin="http://localhost:8000"
            onGenerate={vi.fn()}
          />
        </QueryClientProvider>,
      );
    });
    await advanceTime(90_000);
    expect(vi.mocked(probeHelper)).not.toHaveBeenCalled();
    expect(container.textContent).not.toContain("等了 75 秒，还没有找到电脑助手");
    expect(container.textContent).toContain("请把安装指令发到电脑");
  });

  it("renders error state with retry action when pairing code generation fails", async () => {
    const onGenerate = vi.fn();
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile={false}
            running={false}
            pairing={null}
            error="暂时无法生成配对码"
            hubOrigin="http://localhost:8000"
            onGenerate={onGenerate}
          />
        </QueryClientProvider>,
      );
    });
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("error");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("暂时无法生成配对码");
    await act(async () => buttonByText("重试生成配对命令").click());
    expect(onGenerate).toHaveBeenCalledTimes(1);
  });

  it("renders generating state while pairing code is null and error is empty", async () => {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile={false}
            running={false}
            pairing={null}
            error=""
            hubOrigin="http://localhost:8000"
            onGenerate={vi.fn()}
          />
        </QueryClientProvider>,
      );
    });
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("generating");
    expect(container.textContent).toContain("正在生成专属一次性配对命令");
  });

  it("switches install command syntax when changing OS selector to Windows", async () => {
    await renderGuide();
    const select = container.querySelector<HTMLSelectElement>('select[aria-label="选择操作系统"]')!;
    await act(async () => {
      select.value = "windows";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(container.querySelector(".wb-command")?.textContent).toMatch(/powershell|iex|irm/iu);
  });

  it("marks data-pairing-state=helper_running when helper is already running", async () => {
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile={false}
            running
            pairing={{
              code: "mpc_run.code",
              expires_at: new Date(Date.now() + 600_000).toISOString(),
              remainingSeconds: 600,
              issuedAtMs: Date.now(),
            }}
            error=""
            hubOrigin="http://localhost:8000"
            onGenerate={vi.fn()}
          />
        </QueryClientProvider>,
      );
    });
    expect(container.querySelector(".wb-pairing")?.getAttribute("data-pairing-state")).toBe("helper_running");
    expect(container.textContent).toContain("完成配对");
  });

  it("shows stage hints progressively at 10s and 30s before the troubleshooting card at 75s", async () => {
    await renderGuide();
    await advanceTime(12_000);
    expect(container.textContent).toContain("还粘贴回车了吗");
    await advanceTime(22_000);
    expect(container.textContent).toContain("node --version");
  });

  it("shows guided expired notice and regenerate action cleanly", async () => {
    const onGenerate = vi.fn();
    await act(async () => {
      root.render(
        <QueryClientProvider client={queryClient}>
          <PairingGuide
            mobile={false}
            running={false}
            pairing={{
              code: "mpc_old.code",
              expires_at: new Date(Date.now() - 5000).toISOString(),
              remainingSeconds: 0,
              issuedAtMs: Date.now() - 600_000,
            }}
            error=""
            hubOrigin="http://localhost:8000"
            presentation="guided"
            onGenerate={onGenerate}
          />
        </QueryClientProvider>,
      );
    });
    expect(container.textContent).toContain("配对码已过期，请换一个");
    await act(async () => buttonByText("换一个配对码").click());
    expect(onGenerate).toHaveBeenCalledTimes(1);
  });
});
