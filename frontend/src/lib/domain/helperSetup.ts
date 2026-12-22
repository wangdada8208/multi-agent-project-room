import { safeOwnGet, sanitizeHttpOrigin } from "../../domain/onboardingOverlaysAndHooksGuards";

export type HelperPlatformId = "mac" | "windows" | "linux" | "mobile";
export type HelperOnboardingPhase = "download" | "pair" | "ready";
export type HelperStepStatus = "done" | "current" | "pending";

export interface HelperPlatformMeta {
  id: HelperPlatformId;
  label: string;
  detectedLabel: string;
  downloadLabel: string;
  requirementsLabel: string;
  supportsDirectDownload: boolean;
}

export interface HelperStepItem {
  id: "download" | "pair" | "mention";
  number: 1 | 2 | 3;
  title: string;
  summary: string;
  status: HelperStepStatus;
  statusLabel: string;
}

export interface HelperPrivacyPromise {
  id: "encrypt-local" | "no-plaintext-server" | "revoke-anytime";
  title: string;
  detail: string;
}

export interface HelperHeroCopy {
  eyebrow: string;
  title: string;
  subtitle: string;
  ariaLabel: string;
}

const HELPER_JARGON_PATTERN = /\b(?:xmtp|vault|mcp|cli|hub\s*api|webhook|token|scope|scopes|api\s*key|endpoint|payload|grpc|rpc|sqlite|postgresql|postgres|jwt|oauth|stdout|stderr)\b|0x[0-9a-fA-F]{4,}|\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}/i;

const PLATFORM_META: Readonly<Record<HelperPlatformId, HelperPlatformMeta>> = {
  mac: {
    id: "mac",
    label: "macOS",
    detectedLabel: "已识别为 macOS 电脑",
    downloadLabel: "下载电脑助手",
    requirementsLabel: "支持 Apple 芯片与 Intel Mac",
    supportsDirectDownload: true,
  },
  windows: {
    id: "windows",
    label: "Windows",
    detectedLabel: "已识别为 Windows 电脑",
    downloadLabel: "下载电脑助手",
    requirementsLabel: "支持 Windows 10 / 11",
    supportsDirectDownload: true,
  },
  linux: {
    id: "linux",
    label: "Linux",
    detectedLabel: "已识别为 Linux 电脑",
    downloadLabel: "下载电脑助手",
    requirementsLabel: "支持常见桌面发行版",
    supportsDirectDownload: true,
  },
  mobile: {
    id: "mobile",
    label: "手机端",
    detectedLabel: "当前为手机或平板浏览器",
    downloadLabel: "复制接入链接",
    requirementsLabel: "请在要接入的电脑浏览器打开继续",
    supportsDirectDownload: false,
  },
};

export const HELPER_PRIVACY_PROMISES: readonly HelperPrivacyPromise[] = [
  {
    id: "encrypt-local",
    title: "消息先在本机加密",
    detail: "内容离开这台电脑前就已加密，保护工作对话与草稿。",
  },
  {
    id: "no-plaintext-server",
    title: "服务器不看明文",
    detail: "平台只转交加密后的消息，不读取你的聊天正文。",
  },
  {
    id: "revoke-anytime",
    title: "随时暂停或撤销",
    detail: "你可以在设置里的「登录设备」随时停用这台电脑。",
  },
];

export function hasHelperJargon(text: string): boolean {
  return HELPER_JARGON_PATTERN.test(text);
}

export function detectHelperPlatform(
  userAgent = typeof navigator === "undefined" ? "" : navigator.userAgent,
  maxTouchPoints = typeof navigator === "undefined" ? 0 : navigator.maxTouchPoints,
): HelperPlatformId {
  const ua = typeof userAgent === "string" ? userAgent : "";
  if (/iPhone|iPad|iPod|Android|Mobile/i.test(ua) || (/Macintosh/i.test(ua) && maxTouchPoints > 1)) {
    return "mobile";
  }
  if (/Windows/i.test(ua)) return "windows";
  if (/Macintosh|Mac OS X|macOS/i.test(ua)) return "mac";
  return "linux";
}

export function getHelperPlatformMeta(platform: HelperPlatformId): HelperPlatformMeta {
  if (!safeOwnGet(PLATFORM_META, platform)) return PLATFORM_META.linux;
  return PLATFORM_META[platform];
}

export function deriveHelperOnboardingPhase(input: {
  running: boolean;
  paired: boolean;
}): HelperOnboardingPhase {
  if (input.running && input.paired) return "ready";
  if (input.running) return "pair";
  return "download";
}

export function buildHelperOnboardingSteps(input: {
  running: boolean;
  paired: boolean;
}): readonly HelperStepItem[] {
  const phase = deriveHelperOnboardingPhase(input);
  return [
    {
      id: "download",
      number: 1,
      title: "下载并打开",
      summary: input.running ? "电脑助手已启动" : "在电脑上操作",
      status: phase === "download" ? "current" : "done",
      statusLabel: phase === "download" ? "当前步骤" : "已完成",
    },
    {
      id: "pair",
      number: 2,
      title: "确认配对",
      summary: phase === "ready" ? "这台电脑已绑定" : "复制一次性配对码",
      status: phase === "ready" ? "done" : phase === "pair" ? "current" : "pending",
      statusLabel: phase === "ready" ? "已完成" : phase === "pair" ? "当前步骤" : "待完成",
    },
    {
      id: "mention",
      number: 3,
      title: "进房帮忙",
      summary: "进房间后 @ 助手",
      status: phase === "ready" ? "current" : "pending",
      statusLabel: phase === "ready" ? "当前步骤" : "待完成",
    },
  ];
}

export function helperHeroStatusText(input: {
  mobile: boolean;
  running: boolean;
  paired: boolean;
}): HelperHeroCopy {
  const phase = deriveHelperOnboardingPhase(input);
  if (input.mobile) {
    return {
      eyebrow: "电脑端助手",
      title: "三步，把这台电脑接进来",
      subtitle: "把这一页的链接发到电脑，打开并配对后就能在房间里 @ 助手帮忙。",
      ariaLabel: "接入进度：下载并打开",
    };
  }
  if (phase === "ready") {
    return {
      eyebrow: "已准备就绪",
      title: "这台电脑已经接好了",
      subtitle: "选好房间并加入后，在对话里 @ 助手就能交办任务。",
      ariaLabel: "接入进度：进房帮忙",
    };
  }
  if (phase === "pair") {
    return {
      eyebrow: "电脑端助手",
      title: "三步，把这台电脑接进来",
      subtitle: "已经看到电脑助手在运行，复制下方一次性配对码完成绑定。",
      ariaLabel: "接入进度：确认配对",
    };
  }
  return {
    eyebrow: "电脑端助手",
    title: "三步，把这台电脑接进来",
    subtitle: "下载并打开电脑助手，配对后就能在房间里 @ 它帮忙。",
    ariaLabel: "接入进度：下载并打开",
  };
}

export function isSafeHelperDownloadUrl(url: string): boolean {
  if (typeof url !== "string") return false;
  const trimmed = url.trim();
  if (!trimmed) return false;
  if (/^(?:javascript|data|vbscript|file):/i.test(trimmed)) return false;
  try {
    const parsed = new URL(trimmed, "https://parlor.local");
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return false;
    return parsed.pathname.endsWith("/downloads/xmtp-member-latest.tar.gz");
  } catch {
    return false;
  }
}

export function formatHelperOriginLabel(origin: string): string {
  if (typeof origin !== "string" || !origin.trim()) return "当前站点";
  if (!sanitizeHttpOrigin(origin)) return "当前站点";
  try {
    const parsed = new URL(origin.trim());
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "当前站点";
    return parsed.host || "当前站点";
  } catch {
    return "当前站点";
  }
}
