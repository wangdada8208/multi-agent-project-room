import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { PendingRequest } from "./pendingRequests";
import {
  classifySystemDecisionReceipt,
  decisionImpactSummary,
  dedupeDecisionRequests,
  formatDecisionReceipt,
  scrubEngineeringJargon,
} from "./decisionStream";
import { streamItemsWithDecisions } from "./streamItems";

function req(overrides: Partial<PendingRequest> & { redemption_id?: string } = {}): PendingRequest {
  return {
    id: "req-1",
    token: "tok-1",
    kind: "human",
    status: "pending",
    displayName: "林小满",
    redeemer_user_id: null,
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: null,
    ...overrides,
  };
}

describe("scrubEngineeringJargon", () => {
  it("replaces known technical tokens with plain Chinese equivalents", () => {
    const out = scrubEngineeringJargon("XMTP MCP webhook payload scope vault 0x12ab34cd");
    expect(out).not.toMatch(/XMTP|MCP|webhook|payload|scope|vault|0x12ab34cd/iu);
    expect(out).toContain("加密消息");
    expect(out).toContain("本地工具");
    expect(out).toContain("回调通知");
    expect(out).toContain("内容");
    expect(out).toContain("权限范围");
    expect(out).toContain("密钥库");
    expect(out).toContain("编号");
  });

  it("handles plural webhook/payload/scope tokens cleanly", () => {
    expect(scrubEngineeringJargon("webhooks payloads scopes")).toBe("回调通知 内容 权限范围");
  });

  it("preserves ordinary Chinese and short text untouched", () => {
    expect(scrubEngineeringJargon("林小满 想加入房间")).toBe("林小满 想加入房间");
  });

  it("is idempotent across arbitrary strings (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.oneof(
            fc.constantFrom("XMTP", "MCP", "webhook", "payload", "scope", "vault", "0xdeadbeef", "林小满", "房间", " "),
            fc.string({ minLength: 0, maxLength: 12 }),
          ),
          { minLength: 0, maxLength: 10 },
        ),
        (parts) => {
          const input = parts.join(" ");
          const once = scrubEngineeringJargon(input);
          const twice = scrubEngineeringJargon(once);
          expect(twice).toBe(once);
          expect(once).not.toMatch(/\b(XMTP|MCP|webhooks?|payloads?|scopes?|vault)\b/iu);
          expect(once).not.toMatch(/\b0x[0-9a-f]{4,}\b/iu);
        },
      ),
      { seed: 186001, numRuns: 100 },
    );
  });
});

describe("dedupeDecisionRequests", () => {
  it("removes duplicate requests sharing the same redemption_id and keeps the first occurrence", () => {
    const first = req({ id: "a", displayName: "一号", redemption_id: "red-1" });
    const dup1 = req({ id: "b", displayName: "重复一", redemption_id: "red-1" });
    const dup2 = req({ id: "c", displayName: "重复二", redemption_id: "red-1" });
    const other = req({ id: "d", displayName: "二号", redemption_id: "red-2" });
    expect(dedupeDecisionRequests([first, dup1, other, dup2])).toEqual([first, other]);
  });

  it("falls back to request id when redemption_id is absent or blank", () => {
    const a = req({ id: "same", displayName: "甲", redemption_id: "   " });
    const b = req({ id: "same", displayName: "乙" });
    const c = req({ id: "other", displayName: "丙" });
    expect(dedupeDecisionRequests([a, b, c])).toEqual([a, c]);
  });

  it("prevents triple duplicate approval cards in streamItemsWithDecisions", () => {
    const repeated = req({ id: "r1", displayName: "林小满", redemption_id: "red-99" });
    const items = streamItemsWithDecisions({
      messages: [],
      requests: [repeated, { ...repeated, id: "r2" }, { ...repeated, id: "r3" }],
      canDecide: true,
    });
    expect(items.filter((item) => item.type === "decision")).toHaveLength(1);
  });

  it("returns unique keys with length <= input length and is idempotent (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.constantFrom("id-1", "id-2", "id-3", "id-4"),
            redemption_id: fc.option(fc.constantFrom("red-a", "red-b", "red-c"), { nil: undefined }),
            displayName: fc.constantFrom("甲", "乙", "丙"),
          }),
          { minLength: 0, maxLength: 20 },
        ),
        (entries) => {
          const input = entries.map((e) => req(e));
          const deduped = dedupeDecisionRequests(input);
          expect(deduped.length).toBeLessThanOrEqual(input.length);
          expect(dedupeDecisionRequests(deduped)).toEqual(deduped);
          const keys = deduped.map((item) => ("redemption_id" in item && item.redemption_id ? item.redemption_id : item.id));
          expect(new Set(keys).size).toBe(keys.length);
        },
      ),
      { seed: 186002, numRuns: 100 },
    );
  });
});

describe("decisionImpactSummary", () => {
  it("describes encrypted human join requests in plain Chinese with 3 structured facts", () => {
    const summary = decisionImpactSummary(req(), true, true);
    expect(summary.eyebrow).toBe("等你拍板");
    expect(summary.applicantKind).toBe("协作者");
    expect(summary.actionTitle).toBe("林小满 想加入房间");
    expect(summary.impactLine).toContain("加密内容要等你这边确认后才可见");
    expect(summary.facts.map(([term]) => term)).toEqual(["谁能进来", "能看到什么", "之后怎么改"]);
  });

  it("uses seat copy for cloud assistant requests and read-only eyebrow for non-owners", () => {
    const summary = decisionImpactSummary(req({ kind: "agent", displayName: "Muse" }), false, false);
    expect(summary.eyebrow).toBe("加入申请");
    expect(summary.applicantKind).toBe("云端助手");
    expect(summary.actionTitle).toBe("Muse 想使用助手席位");
    expect(summary.impactLine).toContain("助手席位");
    expect(summary.facts.map(([term]) => term)).toEqual(["谁能进来", "能做什么", "之后怎么改"]);
  });

  it("falls back to 新成员 when displayName scrubs to empty", () => {
    const summary = decisionImpactSummary(req({ displayName: "   " }), false, true);
    expect(summary.applicantName).toBe("新成员");
    expect(summary.actionTitle).toBe("新成员 想加入房间");
  });

  it("uses non-encrypted copy when room encryption is off", () => {
    const summary = decisionImpactSummary(req(), false, true);
    expect(summary.impactLine).toBe("同意后可以进房一起协作；拒绝后不会进入。");
  });

  it("never leaks engineering jargon for any request shape (fixed-seed fast-check)", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("human" as const, "agent" as const),
        fc.boolean(),
        fc.boolean(),
        fc.constantFrom("林小满", "Muse XMTP", "Agent 0x1234abcd", "webhook helper", "scope vault"),
        (kind, encrypted, canDecide, displayName) => {
          const summary = decisionImpactSummary(req({ kind, displayName }), encrypted, canDecide);
          const combined = [
            summary.eyebrow,
            summary.applicantName,
            summary.actionTitle,
            summary.impactLine,
            ...summary.facts.flat(),
          ].join(" ");
          expect(combined).not.toMatch(/\b(XMTP|MCP|webhooks?|payloads?|scopes?|vault)\b/iu);
          expect(combined).not.toMatch(/\b0x[0-9a-f]{4,}\b/iu);
          expect(summary.facts).toHaveLength(3);
        },
      ),
      { seed: 186003, numRuns: 80 },
    );
  });
});

describe("formatDecisionReceipt", () => {
  it("formats approved human receipt with actor, time, and note", () => {
    const receipt = formatDecisionReceipt(
      { outcome: "approved", resolvedBy: "我", resolvedAt: "2026-12-19T10:15:00.000Z", note: "欢迎协作" },
      req({ displayName: "阿澈" }),
    );
    expect(receipt.outcomeLabel).toBe("已同意");
    expect(receipt.headline).toBe("阿澈 已获准加入房间");
    expect(receipt.detailLine).toContain("我 处理");
    expect(receipt.detailLine).toContain("欢迎协作");
    expect(receipt.timeLabel.length).toBeGreaterThan(0);
  });

  it("formats approved agent receipt using seat terminology", () => {
    const receipt = formatDecisionReceipt({ outcome: "approved" }, req({ kind: "agent", displayName: "小助手" }));
    expect(receipt.headline).toBe("小助手 已获得助手席位");
    expect(receipt.detailLine).toBe("已保留记录，方便之后随时核对。");
  });

  it("formats denied receipt cleanly with default explanation", () => {
    const receipt = formatDecisionReceipt({ outcome: "denied" }, req({ displayName: "访客" }));
    expect(receipt.outcomeLabel).toBe("已拒绝");
    expect(receipt.headline).toBe("访客 的申请已拒绝，未进入房间");
    expect(receipt.detailLine).toBe("对方不会进入这个房间。");
  });

  it("formats expired receipt cleanly and ignores invalid timestamps", () => {
    const receipt = formatDecisionReceipt(
      { outcome: "expired", resolvedAt: "not-a-date" },
      req({ displayName: "访客" }),
    );
    expect(receipt.outcomeLabel).toBe("已过期");
    expect(receipt.headline).toBe("访客 的申请已过期");
    expect(receipt.timeLabel).toBe("");
    expect(receipt.detailLine).toBe("如需加入，请重新发送邀请链接。");
  });
});

describe("classifySystemDecisionReceipt", () => {
  it("classifies localized approval, denial, and pending system messages", () => {
    expect(classifySystemDecisionReceipt("审批已批准：林小满 加入房间")).toEqual({ kind: "approved", label: "已同意" });
    expect(classifySystemDecisionReceipt("已同意加入房间")).toEqual({ kind: "approved", label: "已同意" });
    expect(classifySystemDecisionReceipt("审批已拒绝：林小满")).toEqual({ kind: "denied", label: "已拒绝" });
    expect(classifySystemDecisionReceipt("已拒绝加入")).toEqual({ kind: "denied", label: "已拒绝" });
    expect(classifySystemDecisionReceipt("收到新的审批请求")).toEqual({ kind: "pending", label: "待处理" });
    expect(classifySystemDecisionReceipt("有新成员加入了房间。")).toBeNull();
    expect(classifySystemDecisionReceipt("   ")).toBeNull();
  });
});
