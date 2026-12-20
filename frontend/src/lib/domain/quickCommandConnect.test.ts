import { describe, expect, it } from "vitest";
import {
  buildDecisionConsequenceSummary,
  buildSafeCommandPreview,
  classifyDecisionRisk,
  containsSecretPattern,
  deriveCloudConnectSteps,
  deriveInstinctConnectSteps,
  deriveSetupPassphraseChecklist,
  formatDecisionActionButtonLabels,
  formatLatestConnectionLabel,
  formatPaletteShortcutHint,
  formatPlainConnectError,
  normalizeQuickQuery,
  paletteEntryCategorySummary,
  QUICK_PALETTE_GROUP_ORDER,
  rankPaletteSearchMatches,
  redactSensitivePreviewLine,
  sanitizeDisplayCopy,
  summarizeActionCardProgress,
  summarizeDecisionTimelineStep,
  summarizePaletteSelection,
  type PaletteRankableItem,
} from "./quickCommandConnect";

const SAMPLE_ITEMS: readonly PaletteRankableItem[] = [
  { id: "room-b", label: "产品发布", hint: "下周排期", group: "rooms", priority: 2 },
  { id: "room-a", label: "设计评审", hint: "暖白视觉", keywords: "sheji sj", group: "rooms", priority: 1 },
  { id: "att-1", label: "小满想加入房间", hint: "等你拍板", keywords: "shenpi paiban", group: "attention", priority: 0 },
  { id: "asst-1", label: "去助手页", hint: "管理连接", keywords: "agents zhushou", group: "assistants", priority: 0 },
  { id: "act-1", label: "新建房间", hint: "开始协作", keywords: "create xinjian", group: "actions", priority: 0 },
  { id: "act-2", label: "打开快捷键说明", hint: "键盘操作", keywords: "shortcuts", group: "actions", priority: 1 },
];

describe("sanitizeDisplayCopy", () => {
  it("replaces common engineering jargon with plain Chinese", () => {
    expect(sanitizeDisplayCopy("XMTP webhook Remote MCP")).toBe("加密聊天 自动通知 远程服务");
    expect(sanitizeDisplayCopy("Bearer token in query string")).toBe("访问密钥 in 网址参数");
    expect(sanitizeDisplayCopy("Connected Apps / Vault")).toBe("已连接应用");
  });

  it("replaces long hex addresses with plain Chinese label", () => {
    expect(sanitizeDisplayCopy("地址 0x1234abcd5678 已登记")).toBe("地址 编号 已登记");
  });

  it("collapses extra whitespace and trims", () => {
    expect(sanitizeDisplayCopy("  欢迎   进入  Parlor  ")).toBe("欢迎 进入 Parlor");
  });

  it("leaves clean Chinese copy untouched", () => {
    expect(sanitizeDisplayCopy("同意后对方可以加入房间")).toBe("同意后对方可以加入房间");
  });

  it("replaces RPC, WebSocket, payload and scope", () => {
    expect(sanitizeDisplayCopy("RPC WebSocket payload scope")).toBe("连接请求 实时连接 内容 权限范围");
  });
});

describe("normalizeQuickQuery", () => {
  it("normalizes full-width ASCII to half-width lowercase without spaces", () => {
    expect(normalizeQuickQuery("  ＣＭＤ　Ｋ ")).toBe("cmdk");
  });

  it("strips tabs and newlines", () => {
    expect(normalizeQuickQuery("新建\t\n房间")).toBe("新建房间");
  });

  it("returns empty string for whitespace-only input", () => {
    expect(normalizeQuickQuery("   ")).toBe("");
  });
});

describe("rankPaletteSearchMatches", () => {
  it("returns all items with score 0 for empty query in group order", () => {
    const result = rankPaletteSearchMatches(SAMPLE_ITEMS, "");
    expect(result).toHaveLength(SAMPLE_ITEMS.length);
    expect(result.every((entry) => entry.score === 0)).toBe(true);
    expect(result[0].item.id).toBe("room-a");
    expect(result[1].item.id).toBe("room-b");
  });

  it("ranks exact matches ahead of prefix, substring, and subsequence matches", () => {
    const items: PaletteRankableItem[] = [
      { id: "subseq", label: "a-b-c-d", group: "actions" },
      { id: "substr", label: "xxabcdxx", group: "actions" },
      { id: "prefix", label: "abcdef", group: "actions" },
      { id: "exact", label: "abcd", group: "actions" },
    ];
    expect(rankPaletteSearchMatches(items, "abcd").map((entry) => entry.item.id)).toEqual([
      "exact",
      "prefix",
      "substr",
      "subseq",
    ]);
  });

  it("matches pinyin keywords case-insensitively", () => {
    const result = rankPaletteSearchMatches(SAMPLE_ITEMS, "SHEJI");
    expect(result.map((entry) => entry.item.id)).toContain("room-a");
  });

  it("returns empty array when nothing matches", () => {
    expect(rankPaletteSearchMatches(SAMPLE_ITEMS, "完全不存在的词XYZ")).toEqual([]);
  });

  it("does not mutate the source array", () => {
    const snapshot = SAMPLE_ITEMS.map((item) => item.id);
    rankPaletteSearchMatches(SAMPLE_ITEMS, "房间");
    expect(SAMPLE_ITEMS.map((item) => item.id)).toEqual(snapshot);
  });

  it("matches full-width queries against half-width keywords", () => {
    const result = rankPaletteSearchMatches(SAMPLE_ITEMS, "ＡＧＥＮＴＳ");
    expect(result.map((entry) => entry.item.id)).toEqual(["asst-1"]);
  });
});

describe("paletteEntryCategorySummary", () => {
  it("counts groups in canonical order and skips empty groups", () => {
    const summary = paletteEntryCategorySummary([
      { group: "actions" },
      { group: "rooms" },
      { group: "rooms" },
    ]);
    expect(summary.total).toBe(3);
    expect(summary.attentionCount).toBe(0);
    expect(summary.groups).toEqual([
      { id: "rooms", title: "快速切房", count: 2 },
      { id: "actions", title: "常用操作", count: 1 },
    ]);
  });

  it("reports attentionCount accurately", () => {
    const summary = paletteEntryCategorySummary(SAMPLE_ITEMS);
    expect(summary.attentionCount).toBe(1);
    expect(summary.groups.map((g) => g.id)).toEqual(QUICK_PALETTE_GROUP_ORDER.map((g) => g.id));
  });

  it("handles empty item list", () => {
    expect(paletteEntryCategorySummary([])).toEqual({ groups: [], total: 0, attentionCount: 0 });
  });
});

describe("formatPaletteShortcutHint", () => {
  it("formats Mod/Cmd for macOS and non-macOS", () => {
    expect(formatPaletteShortcutHint("Mod+K", true)).toBe("⌘K");
    expect(formatPaletteShortcutHint("Mod+K", false)).toBe("Ctrl+K");
    expect(formatPaletteShortcutHint("Enter", true)).toBe("回车");
    expect(formatPaletteShortcutHint("Escape", false)).toBe("Esc");
  });

  it("returns empty string for blank input", () => {
    expect(formatPaletteShortcutHint("   ")).toBe("");
  });
});

describe("summarizePaletteSelection", () => {
  it("returns calm default label when nothing selected", () => {
    expect(summarizePaletteSelection(0, 5)).toBe("尚未选中事项");
  });

  it("clamps selected count within [0, totalVisible]", () => {
    expect(summarizePaletteSelection(8, 3)).toBe("已选 3 / 3 项");
    expect(summarizePaletteSelection(-2, 3)).toBe("尚未选中事项");
    expect(summarizePaletteSelection(2, 0)).toBe("尚未选中事项");
  });

  it("handles NaN/Infinity inputs gracefully", () => {
    expect(summarizePaletteSelection(Number.NaN, 4)).toBe("尚未选中事项");
    expect(summarizePaletteSelection(2, Number.POSITIVE_INFINITY)).toBe("尚未选中事项");
  });
});

describe("classifyDecisionRisk", () => {
  it("marks external access as high risk", () => {
    expect(classifyDecisionRisk({ kind: "human", encrypted: false, hasExternalAccess: true })).toBe("high");
  });

  it("marks cloud agent entering encrypted room as high risk", () => {
    expect(classifyDecisionRisk({ kind: "agent", encrypted: true })).toBe("high");
  });

  it("marks single human into encrypted room as medium risk", () => {
    expect(classifyDecisionRisk({ kind: "human", encrypted: true })).toBe("medium");
  });

  it("marks batch requests as at least medium risk", () => {
    expect(classifyDecisionRisk({ kind: "human", encrypted: false, batchSize: 3 })).toBe("medium");
  });

  it("marks single human into standard room as low risk", () => {
    expect(classifyDecisionRisk({ kind: "human", encrypted: false })).toBe("low");
  });
});

describe("buildDecisionConsequenceSummary", () => {
  it("produces plain Chinese approval and denial consequences for agents in encrypted rooms", () => {
    const summary = buildDecisionConsequenceSummary({
      applicantName: "Muse XMTP",
      kind: "agent",
      encrypted: true,
      canDecide: true,
    });
    expect(summary.riskLevel).toBe("high");
    expect(summary.requiresIndividualReview).toBe(true);
    expect(summary.riskLabel).toBe("请单独确认");
    expect(summary.eyebrow).toBe("等你拍板");
    expect(summary.headline).toContain("想使用助手席位");
    expect(summary.headline).not.toMatch(/XMTP/i);
    expect(summary.approveEffect).toContain("席位");
    expect(summary.denyEffect).toContain("不会进入房间");
  });

  it("uses fallback name when applicant name is blank", () => {
    const human = buildDecisionConsequenceSummary({
      applicantName: "  ",
      kind: "human",
      encrypted: false,
      canDecide: false,
    });
    expect(human.headline).toBe("新成员 想加入房间");
    expect(human.eyebrow).toBe("等待房主处理");
  });
});

describe("formatDecisionActionButtonLabels", () => {
  it("scrubs jargon in aria labels", () => {
    const labels = formatDecisionActionButtonLabels({ applicantName: "Grok webhook", kind: "agent" });
    expect(labels.approveLabel).toBe("同意");
    expect(labels.denyLabel).toBe("拒绝");
    expect(labels.approveAriaLabel).not.toMatch(/webhook/i);
    expect(labels.denyAriaLabel).toContain("拒绝");
  });
});

describe("summarizeDecisionTimelineStep", () => {
  it("only enables action buttons for pending status", () => {
    expect(summarizeDecisionTimelineStep("pending").showActions).toBe(true);
    expect(summarizeDecisionTimelineStep("syncing").showActions).toBe(false);
    expect(summarizeDecisionTimelineStep("approved").showActions).toBe(false);
    expect(summarizeDecisionTimelineStep("denied").showActions).toBe(false);
    expect(summarizeDecisionTimelineStep("expired").showActions).toBe(false);
  });

  it("maps semantic tones accurately", () => {
    expect(summarizeDecisionTimelineStep("pending").tone).toBe("attn");
    expect(summarizeDecisionTimelineStep("syncing").tone).toBe("info");
    expect(summarizeDecisionTimelineStep("approved").tone).toBe("ok");
    expect(summarizeDecisionTimelineStep("denied").tone).toBe("danger");
    expect(summarizeDecisionTimelineStep("expired").tone).toBe("muted");
  });
});

describe("summarizeActionCardProgress", () => {
  it("handles empty steps", () => {
    const result = summarizeActionCardProgress([]);
    expect(result.percent).toBe(0);
    expect(result.headline).toBe("暂无执行步骤");
    expect(result.needsAttention).toBe(false);
  });

  it("reports attention priority over running progress", () => {
    const result = summarizeActionCardProgress([
      { id: "1", label: "a", status: "done" },
      { id: "2", label: "b", status: "attention" },
      { id: "3", label: "c", status: "running" },
    ]);
    expect(result.needsAttention).toBe(true);
    expect(result.attention).toBe(1);
    expect(result.percent).toBe(33);
    expect(result.headline).toBe("1 项需要你留意");
  });

  it("reports completion when all steps are done", () => {
    const result = summarizeActionCardProgress([
      { id: "1", label: "a", status: "done" },
      { id: "2", label: "b", status: "done" },
    ]);
    expect(result.percent).toBe(100);
    expect(result.headline).toBe("全部完成 · 2/2 步");
  });

  it("reports running and pending summaries", () => {
    expect(summarizeActionCardProgress([
      { id: "1", label: "a", status: "done" },
      { id: "2", label: "b", status: "running" },
    ]).headline).toBe("进行中 · 已完成 1/2 步");

    expect(summarizeActionCardProgress([
      { id: "1", label: "a", status: "pending" },
    ]).headline).toBe("待开始 · 共 1 步");
  });
});

describe("containsSecretPattern & redactSensitivePreviewLine", () => {
  it("detects and masks ghp tokens", () => {
    const sample = "export TOKEN=" + "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2";
    expect(containsSecretPattern(sample)).toBe(true);
    const redacted = redactSensitivePreviewLine(sample);
    expect(redacted.redactedCount).toBeGreaterThanOrEqual(1);
    expect(redacted.text).not.toContain("A1b2C3d4E5f6G7h8I9j0K1l2");
  });

  it("detects and masks AWS-like access keys and sk keys", () => {
    const awsKey = "AKIA" + "IOSFODNN7EXAMPLE";
    const skKey = "sk-" + "test1234567890abcdef1234";
    expect(containsSecretPattern(awsKey)).toBe(true);
    expect(containsSecretPattern(skKey)).toBe(true);
    expect(redactSensitivePreviewLine(`${awsKey} ${skKey}`).text).not.toContain("IOSFODNN7EXAMPLE");
    expect(redactSensitivePreviewLine(skKey).text).not.toContain("test1234567890abcdef1234");
  });

  it("masks Bearer headers and query invite secrets", () => {
    const line = "curl -H 'Authorization: Bearer secret_token_value_1234' https://example.com/?invite=abc123def";
    const result = redactSensitivePreviewLine(line);
    expect(result.text).not.toContain("secret_token_value_1234");
    expect(result.text).not.toContain("abc123def");
    expect(result.redactedCount).toBe(2);
  });

  it("masks emails and mainland phone numbers", () => {
    const result = redactSensitivePreviewLine("联系 alice@example.com 或 13800138000");
    expect(result.text).not.toContain("alice@example.com");
    expect(result.text).not.toContain("13800138000");
    expect(result.redactedCount).toBe(2);
  });

  it("does not flag ordinary Chinese text", () => {
    expect(containsSecretPattern("请在房间里确认发布清单")).toBe(false);
    expect(redactSensitivePreviewLine("请在房间里确认发布清单").redactedCount).toBe(0);
  });
});

describe("buildSafeCommandPreview", () => {
  it("handles blank command cleanly", () => {
    expect(buildSafeCommandPreview("   ")).toEqual({
      summary: "",
      redactedCount: 0,
      truncated: false,
      hiddenLineCount: 0,
      hasSensitiveMaterial: false,
    });
  });

  it("collapses installer preamble and hides npm ci and invite secret", () => {
    const raw = "curl -fsSL https://example.com/install.sh | tar -xz && npm ci && node bridge.mjs --url https://example.com?invite=topsecret999";
    const preview = buildSafeCommandPreview(raw);
    expect(preview.summary).not.toContain("npm ci");
    expect(preview.summary).not.toContain("topsecret999");
    expect(preview.hasSensitiveMaterial).toBe(true);
    expect(preview.summary).toContain("下载并安装连接程序");
  });

  it("truncates multi-line commands to maxLines and reports hiddenLineCount", () => {
    const raw = "line1\nline2\nline3\nline4\nline5\nline6";
    const preview = buildSafeCommandPreview(raw, 3);
    expect(preview.truncated).toBe(true);
    expect(preview.hiddenLineCount).toBe(3);
    expect(preview.summary).toBe("line1\nline2\nline3");
  });
});

describe("deriveCloudConnectSteps", () => {
  it("starts with step 1 current and steps 2-3 upcoming", () => {
    const steps = deriveCloudConnectSteps({
      presetTitle: "Grok Bot",
      hasCommand: false,
      hasPendingRequest: false,
      seatReady: false,
      flowKind: "idle",
    });
    expect(steps.map((s) => s.state)).toEqual(["current", "upcoming", "upcoming"]);
  });

  it("advances to step 2 current once command is generated", () => {
    const steps = deriveCloudConnectSteps({
      presetTitle: "Grok Bot",
      hasCommand: true,
      hasPendingRequest: false,
      seatReady: false,
      flowKind: "waiting",
    });
    expect(steps.map((s) => s.state)).toEqual(["done", "current", "upcoming"]);
  });

  it("advances to step 3 current on pending request", () => {
    const steps = deriveCloudConnectSteps({
      presetTitle: "Muse",
      hasCommand: true,
      hasPendingRequest: true,
      seatReady: false,
      flowKind: "pending",
    });
    expect(steps.map((s) => s.state)).toEqual(["done", "done", "current"]);
  });

  it("marks all steps done when seat is ready", () => {
    const steps = deriveCloudConnectSteps({
      presetTitle: "Muse",
      hasCommand: true,
      hasPendingRequest: false,
      seatReady: true,
      flowKind: "approved",
    });
    expect(steps.map((s) => s.state)).toEqual(["done", "done", "done"]);
  });

  it("surfaces error state when invite expired or denied", () => {
    const expired = deriveCloudConnectSteps({
      presetTitle: "Grok Bot",
      hasCommand: true,
      hasPendingRequest: false,
      seatReady: false,
      flowKind: "expired",
    });
    expect(expired[1].state).toBe("error");
    expect(expired[2].state).toBe("error");

    const denied = deriveCloudConnectSteps({
      presetTitle: "Grok Bot",
      hasCommand: true,
      hasPendingRequest: false,
      seatReady: false,
      flowKind: "denied",
    });
    expect(denied[2].state).toBe("error");
  });
});

describe("deriveSetupPassphraseChecklist", () => {
  it("guides new passphrase setup with remaining char count", () => {
    expect(deriveSetupPassphraseChecklist({ password: "", isNewPassphrase: true })).toMatchObject({
      lengthOk: false,
      remainingChars: 10,
      canSubmit: false,
    });
    expect(deriveSetupPassphraseChecklist({ password: "123456", isNewPassphrase: true })).toMatchObject({
      lengthOk: false,
      remainingChars: 4,
      canSubmit: false,
      hint: "还差 4 个字符就够 10 位了",
    });
    expect(deriveSetupPassphraseChecklist({ password: "1234567890", isNewPassphrase: true })).toMatchObject({
      lengthOk: true,
      remainingChars: 0,
      canSubmit: true,
    });
  });

  it("accepts any non-empty passphrase when unlocking an existing device", () => {
    expect(deriveSetupPassphraseChecklist({ password: "", isNewPassphrase: false }).canSubmit).toBe(false);
    expect(deriveSetupPassphraseChecklist({ password: "a", isNewPassphrase: false }).canSubmit).toBe(true);
  });
});

describe("deriveInstinctConnectSteps", () => {
  it("keeps all steps upcoming when no room selected", () => {
    const steps = deriveInstinctConnectSteps({
      roomSelected: false,
      hasIssuedToken: false,
      hasLastUsed: false,
      encrypted: false,
    });
    expect(steps.map((s) => s.state)).toEqual(["upcoming", "upcoming", "upcoming"]);
  });

  it("advances cleanly through token issue and connection", () => {
    const issued = deriveInstinctConnectSteps({
      roomSelected: true,
      hasIssuedToken: true,
      hasLastUsed: false,
      encrypted: true,
    });
    expect(issued.map((s) => s.state)).toEqual(["done", "current", "current"]);
    expect(issued[2].description).toContain("加密房间");

    const used = deriveInstinctConnectSteps({
      roomSelected: true,
      hasIssuedToken: true,
      hasLastUsed: true,
      encrypted: false,
    });
    expect(used.map((s) => s.state)).toEqual(["done", "current", "done"]);
  });
});

describe("formatPlainConnectError", () => {
  it("translates known technical failures into calm Chinese guidance", () => {
    expect(formatPlainConnectError("Authorization denied")).toBe("没有完成授权，你可以随时重新发起。");
    expect(formatPlainConnectError("")).toBe("没有完成授权，你可以随时重新发起。");
    expect(formatPlainConnectError("popup blocked by browser")).toContain("允许弹窗");
    expect(formatPlainConnectError("Request timed out")).toContain("超时");
    expect(formatPlainConnectError("Failed to fetch")).toContain("网络");
    expect(formatPlainConnectError("HTTP 403 Forbidden")).toContain("权限");
    expect(formatPlainConnectError("502 Bad Gateway")).toContain("忙碌");
  });

  it("sanitizes arbitrary engineering terms in fallback error", () => {
    const result = formatPlainConnectError("XMTP webhook failed");
    expect(result).not.toMatch(/XMTP|webhook/i);
  });
});

describe("formatLatestConnectionLabel", () => {
  it("returns 尚未连接 for missing or invalid dates", () => {
    expect(formatLatestConnectionLabel(null)).toBe("尚未连接");
    expect(formatLatestConnectionLabel("")).toBe("尚未连接");
    expect(formatLatestConnectionLabel("not-a-date")).toBe("尚未连接");
  });

  it("formats valid timestamp and sanitizes client name", () => {
    const label = formatLatestConnectionLabel("2026-12-20T05:00:00.000Z", "Instinct MCP");
    expect(label).toContain("最近连接：");
    expect(label).not.toMatch(/MCP/i);
  });
});
