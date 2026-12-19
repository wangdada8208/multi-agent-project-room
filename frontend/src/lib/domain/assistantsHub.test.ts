import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { ActivityItem } from "../../hubContracts.generated";
import {
  ASSISTANT_HUB_STATE_ORDER,
  buildAssistantOnboardingSteps,
  extractLatestOutcomeSummary,
  fleetPauseActionCopy,
  groupAssistantsByState,
  hasEngineeringJargon,
  sanitizePlainSummary,
  summarizeAssistantHubCounts,
  type AssistantHubState,
} from "./assistantsHub";

function activity(overrides: Partial<ActivityItem> = {}): ActivityItem {
  return {
    id: "act-1",
    source: "room",
    actor_kind: "agent",
    actor_id: "agent-1",
    kind: "task.completed",
    status: "completed",
    subject_id: null,
    stream_seq: 1,
    reported_by: null,
    created_at: "2026-12-19T10:00:00Z",
    title: "已整理好本周需求清单",
    ...overrides,
  };
}

describe("hasEngineeringJargon", () => {
  it.each([
    "Connected via XMTP group",
    "Call MCP tool now",
    "Hub API returned 502",
    "Set webhook endpoint",
    "Pass bearer token",
    "Missing scope read",
    "Wallet 0x1234abcd99",
    "Updated at 2026-12-19T10:00Z",
    "Check API key config",
    "PostgreSQL query timeout",
    "Invalid JWT signature",
  ])("flags engineering jargon: %s", (sample) => {
    expect(hasEngineeringJargon(sample)).toBe(true);
  });

  it.each([
    "已整理好本周需求清单",
    "正在核对设计稿细节",
    "等待你确认发布时间",
    "在「产品讨论」里刚回复过消息",
    "已完成 3 份文档摘要",
  ])("allows plain-language Chinese copy: %s", (sample) => {
    expect(hasEngineeringJargon(sample)).toBe(false);
  });
});

describe("sanitizePlainSummary", () => {
  it("returns null for empty, whitespace, or non-string values", () => {
    expect(sanitizePlainSummary(null)).toBeNull();
    expect(sanitizePlainSummary(undefined)).toBeNull();
    expect(sanitizePlainSummary("   \n\t  ")).toBeNull();
  });

  it("collapses internal whitespace and preserves clean summaries", () => {
    expect(sanitizePlainSummary("  已完成\n  设计评审摘要  ")).toBe("已完成 设计评审摘要");
  });

  it("rejects summaries containing engineering terms or raw timestamps", () => {
    expect(sanitizePlainSummary("同步到 XMTP 群成功")).toBeNull();
    expect(sanitizePlainSummary("配置 webhook 失败")).toBeNull();
    expect(sanitizePlainSummary("调用 Hub API 超时")).toBeNull();
    expect(sanitizePlainSummary("地址 0xdeadbeef 已验证")).toBeNull();
    expect(sanitizePlainSummary("完成于 2026-12-19T08:30:00Z")).toBeNull();
  });

  it("truncates long plain summaries with an ellipsis at maxLength", () => {
    const longText = "这是一段非常非常长的白话成果摘要用于验证截断逻辑不会撑爆卡片布局也不出现横向溢出";
    const result = sanitizePlainSummary(longText, 18);
    expect(result).not.toBeNull();
    expect(result?.length).toBeLessThanOrEqual(18);
    expect(result?.endsWith("…")).toBe(true);
  });

  it("never emits engineering jargon across fixed-seed arbitrary strings", () => {
    const jargonArb = fc.constantFrom("XMTP", "MCP", "webhook", "token", "scope", "0xabcdef12", "Hub API");
    const cleanArb = fc.constantFrom("已整理会议纪要", "完成草稿", "等待你确认", "正在检查附件");
    fc.assert(
      fc.property(
        fc.boolean(),
        jargonArb,
        cleanArb,
        fc.integer({ min: 8, max: 60 }),
        (injectJargon, jargon, clean, maxLen) => {
          const input = injectJargon ? `${clean} ${jargon}` : `${clean} ${clean}`;
          const out = sanitizePlainSummary(input, maxLen);
          if (injectJargon) expect(out).toBeNull();
          else {
            expect(out).not.toBeNull();
            expect(hasEngineeringJargon(out!)).toBe(false);
            expect(out!.length).toBeLessThanOrEqual(maxLen);
          }
        },
      ),
      { seed: 187_001, numRuns: 60 },
    );
  });
});

describe("extractLatestOutcomeSummary", () => {
  it("returns null when activity items are absent or match no seat", () => {
    expect(extractLatestOutcomeSummary({ seat_id: "seat-1" }, undefined)).toBeNull();
    expect(extractLatestOutcomeSummary({ seat_id: "seat-1" }, [])).toBeNull();
    expect(
      extractLatestOutcomeSummary(
        { seat_id: "seat-1", agent_user_id: "agent-1" },
        [activity({ actor_id: "other-agent" })],
      ),
    ).toBeNull();
  });

  it("picks the newest matching item by timestamp and breaks ties with stream_seq", () => {
    const summary = extractLatestOutcomeSummary(
      { seat_id: "seat-1", agent_user_id: "agent-1" },
      [
        activity({ id: "a1", created_at: "2026-12-19T09:00:00Z", stream_seq: 10, title: "较早的结果" }),
        activity({ id: "a2", created_at: "2026-12-19T10:00:00Z", stream_seq: 2, title: "同时刻较早序号" }),
        activity({ id: "a3", created_at: "2026-12-19T10:00:00Z", stream_seq: 5, title: "最新成果摘要" }),
      ],
    );
    expect(summary).toBe("最新成果摘要");
  });

  it("matches seats by seat_id, agent_user_id, subject_id, or reported_by", () => {
    expect(extractLatestOutcomeSummary({ seat_id: "s-1" }, [activity({ actor_id: "s-1", title: "匹配 actor" })])).toBe("匹配 actor");
    expect(extractLatestOutcomeSummary({ seat_id: "s-1", agent_user_id: "u-9" }, [activity({ actor_id: "u-9", title: "匹配 user" })])).toBe("匹配 user");
    expect(extractLatestOutcomeSummary({ seat_id: "s-1" }, [activity({ actor_id: null, subject_id: "s-1", title: "匹配 subject" })])).toBe("匹配 subject");
    expect(extractLatestOutcomeSummary({ seat_id: "s-1" }, [activity({ actor_id: null, reported_by: "s-1", title: "匹配 reporter" })])).toBe("匹配 reporter");
  });

  it("falls back to plain kind copy when title contains engineering jargon", () => {
    const summary = extractLatestOutcomeSummary(
      { seat_id: "seat-1" },
      [activity({ actor_id: "seat-1", kind: "approval.requested", title: "Need scope token for XMTP" })],
    );
    expect(summary).toBe("有事项正在等你确认");
  });

  it("falls back to status copy when kind is unknown and title is missing", () => {
    const summary = extractLatestOutcomeSummary(
      { seat_id: "seat-1" },
      [activity({ actor_id: "seat-1", kind: "custom.event", status: "needs_review", title: null })],
    );
    expect(summary).toBe("做完了，等你验收");
  });

  it("returns null when title is jargon and neither kind nor status has plain copy", () => {
    const summary = extractLatestOutcomeSummary(
      { seat_id: "seat-1" },
      [activity({ actor_id: "seat-1", kind: "internal.sync", status: "unknown", title: "MCP payload 0x1234" })],
    );
    expect(summary).toBeNull();
  });
});

describe("summarizeAssistantHubCounts", () => {
  it("counts every state and unique rooms accurately", () => {
    const counts = summarizeAssistantHubCounts([
      { state: "blocked", roomId: "r1" },
      { state: "needs_review", roomId: "r2" },
      { state: "working", roomId: "r1" },
      { state: "idle", roomId: "r3" },
      { state: "paused", roomId: "r2" },
    ]);
    expect(counts).toEqual({
      total: 5,
      working: 1,
      blocked: 1,
      needs_review: 1,
      idle: 1,
      paused: 1,
      attention: 2,
      uniqueRoomCount: 3,
    });
  });

  it("preserves conservation invariants across fixed-seed rosters", () => {
    const stateArb = fc.constantFrom<AssistantHubState>("blocked", "needs_review", "working", "idle", "paused");
    const roomArb = fc.constantFrom("room-a", "room-b", "room-c", "room-d");
    fc.assert(
      fc.property(
        fc.array(fc.record({ state: stateArb, roomId: roomArb }), { maxLength: 30 }),
        (rows) => {
          const counts = summarizeAssistantHubCounts(rows);
          expect(counts.total).toBe(rows.length);
          expect(counts.blocked + counts.needs_review + counts.working + counts.idle + counts.paused).toBe(counts.total);
          expect(counts.attention).toBe(counts.blocked + counts.needs_review);
          expect(counts.uniqueRoomCount).toBe(new Set(rows.map((row) => row.roomId)).size);
        },
      ),
      { seed: 187_002, numRuns: 50 },
    );
  });
});

describe("groupAssistantsByState", () => {
  it("orders non-empty groups by attention priority and omits empty states", () => {
    const groups = groupAssistantsByState([
      { id: "p", state: "paused" as const },
      { id: "w", state: "working" as const },
      { id: "b", state: "blocked" as const },
    ]);
    expect(groups.map((g) => g.state)).toEqual(["blocked", "working", "paused"]);
    expect(groups.map((g) => g.rows.map((r) => r.id))).toEqual([["b"], ["w"], ["p"]]);
  });

  it("matches ASSISTANT_HUB_STATE_ORDER and keeps every item exactly once", () => {
    const stateArb = fc.constantFrom<AssistantHubState>(...ASSISTANT_HUB_STATE_ORDER);
    fc.assert(
      fc.property(
        fc.array(stateArb, { maxLength: 25 }),
        (states) => {
          const rows = states.map((state, index) => ({ id: `${index}`, state }));
          const groups = groupAssistantsByState(rows);
          expect(groups.every((group) => group.rows.length > 0)).toBe(true);
          const flattened = groups.flatMap((group) => group.rows.map((row) => row.id));
          expect(flattened.length).toBe(rows.length);
          expect(new Set(flattened).size).toBe(rows.length);
          const orderIndices = groups.map((group) => ASSISTANT_HUB_STATE_ORDER.indexOf(group.state));
          for (let i = 1; i < orderIndices.length; i += 1) {
            expect(orderIndices[i]).toBeGreaterThan(orderIndices[i - 1]);
          }
        },
      ),
      { seed: 187_003, numRuns: 40 },
    );
  });
});

describe("fleetPauseActionCopy", () => {
  it("returns resume copy only for paused assistants", () => {
    expect(fleetPauseActionCopy("paused")).toMatchObject({ action: "resume", label: "恢复", ariaVerb: "恢复" });
    for (const state of ["working", "blocked", "needs_review", "idle"] as const) {
      expect(fleetPauseActionCopy(state)).toMatchObject({ action: "pause", label: "暂停", ariaVerb: "暂停" });
    }
  });
});

describe("buildAssistantOnboardingSteps", () => {
  it("produces exactly 3 plain-language steps progressing from download to pair to mention", () => {
    const s0 = buildAssistantOnboardingSteps({ hasHelper: false, hasPaired: false, hasRoom: false, isMobile: false });
    expect(s0.map((s) => [s.number, s.title, s.state])).toEqual([
      [1, "下载小助手", "current"],
      [2, "电脑上打开连一下", "upcoming"],
      [3, "在房间里 @ 它干活", "upcoming"],
    ]);

    const s1 = buildAssistantOnboardingSteps({ hasHelper: true, hasPaired: false, hasRoom: true, roomName: "设计室", isMobile: false });
    expect(s1.map((s) => s.state)).toEqual(["done", "current", "upcoming"]);
    expect(s1[2].description).toContain("「设计室」");

    const s2 = buildAssistantOnboardingSteps({ hasHelper: true, hasPaired: true, hasRoom: true, roomName: "设计室", isMobile: false });
    expect(s2.map((s) => s.state)).toEqual(["done", "done", "current"]);
  });

  it("uses zero engineering jargon across all onboarding combinations", () => {
    fc.assert(
      fc.property(
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.constantFrom(undefined, "产品讨论", "发布准备"),
        (hasHelper, hasPaired, hasRoom, isMobile, roomName) => {
          const steps = buildAssistantOnboardingSteps({ hasHelper, hasPaired, hasRoom, roomName, isMobile });
          expect(steps).toHaveLength(3);
          for (const step of steps) {
            expect(hasEngineeringJargon(step.title)).toBe(false);
            expect(hasEngineeringJargon(step.description)).toBe(false);
          }
          expect(steps.filter((step) => step.state === "current")).toHaveLength(1);
        },
      ),
      { seed: 187_004, numRuns: 32 },
    );
  });
});
