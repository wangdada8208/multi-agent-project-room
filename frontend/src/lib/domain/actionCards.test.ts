import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  clipActionDetail,
  deriveOverallActionStatus,
  extractAssistantActionCard,
  formatActionCardMeta,
  type ActionCardStep,
} from "./actionCards";

describe("deriveOverallActionStatus", () => {
  it("prioritizes attention > running > pending > done", () => {
    const mk = (status: ActionCardStep["status"], id: string = status): ActionCardStep => ({ id, label: "步骤", status });
    expect(deriveOverallActionStatus([])).toBe("pending");
    expect(deriveOverallActionStatus([mk("done"), mk("done", "2")])).toBe("done");
    expect(deriveOverallActionStatus([mk("done"), mk("pending")])).toBe("pending");
    expect(deriveOverallActionStatus([mk("done"), mk("running"), mk("pending")])).toBe("running");
    expect(deriveOverallActionStatus([mk("done"), mk("running"), mk("attention")])).toBe("attention");
  });
});

describe("extractAssistantActionCard", () => {
  it("extracts an explicit fenced progress block and preserves surrounding text", () => {
    const input = [
      "我先帮你核对了一下：",
      "```progress 整理上线前检查",
      "- [x] 核对文案与标题",
      "- [~] 检查深浅色对比度",
      "  已查完 4 个页面，正在看手机端",
      "- [ ] 汇总最终结论",
      "```",
      "完成后会立刻在房内通知你。",
    ].join("\n");

    const extracted = extractAssistantActionCard(input);
    expect(extracted).not.toBeNull();
    expect(extracted?.card.title).toBe("整理上线前检查");
    expect(extracted?.card.status).toBe("running");
    expect(extracted?.card.steps).toHaveLength(3);
    expect(extracted?.card.steps[1].detail).toContain("正在看手机端");
    expect(extracted?.remainderText).toBe("我先帮你核对了一下：\n\n完成后会立刻在房内通知你。");
  });

  it("extracts fenced steps and action blocks with numbered emoji markers", () => {
    const input = [
      "```steps 处理文档",
      "1. ✅ 读取附件",
      "2. ⚠️ 需要你确认删除旧段落",
      "```",
    ].join("\n");

    const extracted = extractAssistantActionCard(input);
    expect(extracted?.card.status).toBe("attention");
    expect(extracted?.card.steps.map((s) => s.status)).toEqual(["done", "attention"]);
    expect(extracted?.remainderText).toBe("");
  });

  it("extracts strict Chinese progress headers followed by >=2 step lines", () => {
    const input = [
      "执行步骤：核对房间设置",
      "- [x] 确认成员名单",
      "- [x] 核对欢迎说明",
      "",
      "全部已完成，可以直接开始协作。",
    ].join("\n");

    const extracted = extractAssistantActionCard(input);
    expect(extracted?.card.title).toBe("核对房间设置");
    expect(extracted?.card.status).toBe("done");
    expect(extracted?.card.steps).toHaveLength(2);
    expect(extracted?.remainderText).toBe("全部已完成，可以直接开始协作。");
  });

  it("scrubs engineering jargon from extracted card titles, summaries, and step details", () => {
    const input = [
      "```progress 检查 XMTP 与 MCP",
      "- [x] 清理 webhook payload",
      "- [ ] 复核 scope vault 0xabcdef12",
      "> 详细检查 payload 内容",
      "```",
    ].join("\n");

    const extracted = extractAssistantActionCard(input);
    const serialized = JSON.stringify(extracted?.card);
    expect(serialized).not.toMatch(/\b(XMTP|MCP|webhooks?|payloads?|scopes?|vault)\b/iu);
    expect(serialized).not.toMatch(/0xabcdef12/iu);
  });

  it("keeps raw non-step lines inside a progress fence as collapsible rawDetail", () => {
    const input = [
      "```action 批量处理",
      "- [x] 第一步完成",
      "- [x] 第二步完成",
      "log line 1",
      "log line 2",
      "```",
    ].join("\n");

    const extracted = extractAssistantActionCard(input);
    expect(extracted?.card.rawDetail).toBe("log line 1\nlog line 2");
  });

  it("ignores ordinary prose, single-step blocks, and regular code blocks", () => {
    expect(extractAssistantActionCard("")).toBeNull();
    expect(extractAssistantActionCard("   ")).toBeNull();
    expect(extractAssistantActionCard("这是一条普通的助手回复，不包含步骤块。")).toBeNull();
    expect(extractAssistantActionCard("```ts\nconst a = 1;\nconst b = 2;\n```")).toBeNull();
    expect(extractAssistantActionCard("```progress\n- [x] 只有一步\n```")).toBeNull();
    expect(extractAssistantActionCard("执行步骤：\n普通说明，不是步骤列表")).toBeNull();
    expect(extractAssistantActionCard("执行步骤：\n- [x] 只有一个勾选")).toBeNull();
  });

  it("never produces cards with fewer than 2 steps (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom("- [x] 完成", "- [~] 进行", "- [!] 确认", "- [ ] 等待", "普通行"), {
          minLength: 0,
          maxLength: 8,
        }),
        fc.constantFrom("progress", "steps", "action", "ts", "text"),
        (lines, lang) => {
          const input = `\`\`\`${lang} 示例\n${lines.join("\n")}\n\`\`\``;
          const result = extractAssistantActionCard(input);
          if (lang === "ts" || lang === "text") {
            expect(result).toBeNull();
          } else if (result) {
            expect(result.card.steps.length).toBeGreaterThanOrEqual(2);
            expect(["pending", "running", "done", "attention"]).toContain(result.card.status);
          }
        },
      ),
      { seed: 186004, numRuns: 100 },
    );
  });
});

describe("formatActionCardMeta", () => {
  it("formats done, running, attention, and pending summaries cleanly", () => {
    expect(
      formatActionCardMeta({
        title: "核对",
        summary: "已完成全部",
        status: "done",
        steps: [
          { id: "1", label: "一", status: "done" },
          { id: "2", label: "二", status: "done" },
        ],
      }),
    ).toMatchObject({ statusLabel: "已完成", countLabel: "2/2 步" });

    expect(
      formatActionCardMeta({
        title: "核对",
        summary: "正在检查对比度",
        status: "running",
        steps: [
          { id: "1", label: "一", status: "done" },
          { id: "2", label: "正在检查对比度", status: "running" },
        ],
      }),
    ).toMatchObject({ statusLabel: "进行中", countLabel: "第 2/2 步" });

    expect(
      formatActionCardMeta({
        title: "核对",
        summary: "请确认",
        status: "attention",
        steps: [
          { id: "1", label: "一", status: "attention" },
          { id: "2", label: "二", status: "attention" },
        ],
      }),
    ).toMatchObject({ statusLabel: "需你留意", countLabel: "2 项待确认" });

    expect(
      formatActionCardMeta({
        title: "核对",
        summary: "",
        status: "pending",
        steps: [
          { id: "1", label: "第一步", status: "pending" },
          { id: "2", label: "第二步", status: "pending" },
        ],
      }),
    ).toMatchObject({ statusLabel: "待开始", countLabel: "共 2 步", compactSummary: "第一步" });
  });
});

describe("clipActionDetail", () => {
  it("clips long details above the limit and leaves short details untouched", () => {
    const short = "a\nb\nc";
    expect(clipActionDetail(short, 5)).toEqual({ visible: short, hiddenLineCount: 0, clipped: false });

    const long = Array.from({ length: 12 }, (_, i) => `row-${i + 1}`).join("\n");
    const clipped = clipActionDetail(long, 8);
    expect(clipped.clipped).toBe(true);
    expect(clipped.hiddenLineCount).toBe(4);
    expect(clipped.visible.split("\n")).toHaveLength(8);
  });

  it("satisfies line-count conservation (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.array(fc.string({ minLength: 1, maxLength: 16 }).filter((s) => !s.includes("\n") && !s.includes("\r")), {
          minLength: 1,
          maxLength: 30,
        }),
        fc.integer({ min: 1, max: 15 }),
        (lines, limit) => {
          const result = clipActionDetail(lines.join("\n"), limit);
          const visibleCount = result.visible.split("\n").length;
          expect(visibleCount + result.hiddenLineCount).toBe(lines.length);
          expect(result.clipped).toBe(lines.length > limit);
          expect(visibleCount).toBeLessThanOrEqual(limit);
        },
      ),
      { seed: 186005, numRuns: 100 },
    );
  });
});
