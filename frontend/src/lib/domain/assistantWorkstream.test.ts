import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  ASSISTANT_WORKSTREAM_PHASES,
  ASSISTANT_WORKSTREAM_STATES,
  assistantWorkstreamLaneView,
  formatWorkstreamRelativeTime,
  groupAssistantWorkstreams,
  parseAssistantWorkstreamFeed,
  rhythmStripLanes,
  sortAssistantWorkstreams,
  workstreamImportance,
  workstreamOverviewText,
  type AssistantWorkstream,
} from "./assistantWorkstream";
import { PROPERTY_RUNS, isoDate, propertySeed } from "../../__properties__/propertyTestUtils";

const NOW = Date.parse("2026-12-01T12:00:00.000Z");

function lane(overrides: Partial<AssistantWorkstream> = {}): AssistantWorkstream {
  return {
    seatId: "seat-1",
    seatName: "小林",
    workState: "working",
    phaseCode: "editing",
    currentAction: "正在整理验收清单",
    nextStep: "改完先自己检查",
    blockerHint: null,
    artifactRef: null,
    activeTask: null,
    updatedAt: "2026-12-01T11:58:00.000Z",
    collapsedHeartbeats: 1,
    ...overrides,
  };
}

function wire(row: AssistantWorkstream) {
  return {
    seat_id: row.seatId,
    seat_name: row.seatName,
    work_state: row.workState,
    phase_code: row.phaseCode,
    current_action: row.currentAction,
    next_step: row.nextStep,
    blocker_hint: row.blockerHint,
    artifact_ref: row.artifactRef,
    active_task: row.activeTask,
    updated_at: row.updatedAt,
    collapsed_heartbeats: row.collapsedHeartbeats,
  };
}

function feed(rows: AssistantWorkstream[]) {
  return {
    room_id: "room-1",
    count: rows.length,
    workstreams: rows.map((row) => wire(row)),
  };
}

describe("assistantWorkstream boundary parsing", () => {
  it("parses the backend wire shape into the client domain shape", () => {
    const row = lane({
      seatId: "seat-9",
      seatName: "Muse",
      workState: "review",
      phaseCode: "awaiting_review",
      artifactRef: { kind: "checklist_item", id: "item-1", label: "验收清单第一项" },
      activeTask: { id: "task-1", status: "working", title: null },
      collapsedHeartbeats: 5,
    });

    const parsed = parseAssistantWorkstreamFeed(feed([row]));

    expect(parsed.roomId).toBe("room-1");
    expect(parsed.count).toBe(1);
    expect(parsed.workstreams[0]).toEqual(row);
  });

  it("fails closed on unknown fields and never echoes secret-looking input in the error", () => {
    const secret = "sk-abcdefghijklmnop";
    const payload = feed([lane()]) as unknown as Record<string, unknown>;
    payload.content = secret;

    expect(() => parseAssistantWorkstreamFeed(payload)).toThrowError("invalid assistant workstream metadata");
    try {
      parseAssistantWorkstreamFeed(payload);
      expect.unreachable();
    } catch (error) {
      expect(error instanceof Error ? error.message : "").not.toContain(secret);
    }
  });

  it("accepts the backend's full display-name length while keeping artifact labels bounded", () => {
    const longName = "很长的助手名字".repeat(12);
    const parsed = parseAssistantWorkstreamFeed(feed([lane({ seatName: longName })]));
    expect(parsed.workstreams[0]?.seatName).toBe(longName);

    const longArtifact = feed([lane({
      artifactRef: { kind: "checklist_item", id: "item-1", label: "超长的验收标签".repeat(12) },
    })]);
    expect(() => parseAssistantWorkstreamFeed(longArtifact)).toThrowError("invalid assistant workstream metadata");
  });

  it("rejects plaintext-shaped task titles and malformed counts", () => {
    const withTitle = feed([lane()]);
    withTitle.workstreams[0].active_task = { id: "task-1", status: "working", title: "不能回显的任务正文" } as never;
    expect(() => parseAssistantWorkstreamFeed(withTitle)).toThrowError("invalid assistant workstream metadata");

    const wrongCount = feed([lane()]);
    wrongCount.count = 2;
    expect(() => parseAssistantWorkstreamFeed(wrongCount)).toThrowError("invalid assistant workstream metadata");
  });
});

describe("assistantWorkstream plain-language model", () => {
  it("sorts by human importance, then freshness, without mutating the input", () => {
    const rows = [
      lane({ seatId: "seat-idle", seatName: "休息", workState: "idle", phaseCode: "idle", updatedAt: "2026-12-01T11:59:00.000Z" }),
      lane({ seatId: "seat-working", seatName: "工作", workState: "working", updatedAt: "2026-12-01T11:59:30.000Z" }),
      lane({ seatId: "seat-review", seatName: "验收", workState: "review", phaseCode: "awaiting_review", updatedAt: "2026-12-01T11:55:00.000Z" }),
      lane({ seatId: "seat-blocked", seatName: "卡住", workState: "blocked", phaseCode: "blocked_input", blockerHint: "等你补一句预算", updatedAt: "2026-12-01T11:50:00.000Z" }),
    ];
    const before = rows.map((row) => row.seatId);

    const sorted = sortAssistantWorkstreams(rows);

    expect(sorted.map((row) => row.workState)).toEqual(["blocked", "review", "working", "idle"]);
    expect(rows.map((row) => row.seatId)).toEqual(before);
    expect(rhythmStripLanes(rows).map((row) => row.workState)).toEqual(["blocked", "review", "working"]);
  });

  it("groups rows into needs-you, moving and resting buckets", () => {
    const groups = groupAssistantWorkstreams([
      lane({ seatId: "seat-1", workState: "idle", phaseCode: "idle" }),
      lane({ seatId: "seat-2", workState: "working" }),
      lane({ seatId: "seat-3", workState: "review", phaseCode: "awaiting_review" }),
      lane({ seatId: "seat-4", workState: "blocked", phaseCode: "blocked_input", blockerHint: "缺一句范围" }),
    ]);

    expect(groups.needsYou.map((row) => row.workState)).toEqual(["blocked", "review"]);
    expect(groups.inMotion).toHaveLength(1);
    expect(groups.resting).toHaveLength(1);
    expect(workstreamImportance("working")).toBe("in_motion");
  });

  it("turns every machine phase into short plain Chinese and explains a blocked lane", () => {
    const blocked = assistantWorkstreamLaneView(lane({
      workState: "blocked",
      phaseCode: "blocked_input",
      currentAction: null,
      nextStep: null,
      blockerHint: "等你补一句验收范围",
    }), NOW);

    expect(blocked.stateLabel).toBe("卡住了");
    expect(blocked.phaseLabel).toBe("需要你补一句");
    expect(blocked.currentActionText).toBe("差一句关键说明");
    expect(blocked.blockedHelpText).toBe("怎么处理：等你补一句验收范围");
    expect(blocked.ctaLabel).toBe("去帮忙");
    expect([
      blocked.stateLabel,
      blocked.phaseLabel,
      blocked.currentActionText,
      blocked.nextStepText,
      blocked.blockedHelpText,
    ].join(" ")).not.toMatch(/analyzing|editing|testing|awaiting_review|blocked_input|idle|heartbeat|workstream/iu);
  });

  it("uses artifact labels for review fallback and collapses repeated progress restrainedly", () => {
    const review = assistantWorkstreamLaneView(lane({
      workState: "review",
      phaseCode: "awaiting_review",
      currentAction: null,
      nextStep: null,
      artifactRef: { kind: "checklist_item", id: "item-1", label: "首页验收" },
      collapsedHeartbeats: 4,
    }), NOW);

    expect(review.nextStepText).toBe("验收「首页验收」");
    expect(review.collapsedText).toBe("已合并 4 条同类进度");
    expect(review.ctaLabel).toBe("去验收");
  });

  it("formats calm relative time", () => {
    expect(formatWorkstreamRelativeTime("2026-12-01T11:59:40.000Z", NOW)).toBe("刚刚");
    expect(formatWorkstreamRelativeTime("2026-12-01T11:58:00.000Z", NOW)).toBe("2 分钟前");
    expect(formatWorkstreamRelativeTime("2026-12-01T09:00:00.000Z", NOW)).toBe("3 小时前");
    expect(formatWorkstreamRelativeTime(null, NOW)).toBe("时间待同步");
  });

  it("summarizes several concurrent assistants without engineering terms", () => {
    expect(workstreamOverviewText([
      lane({ seatId: "s1", workState: "blocked", phaseCode: "blocked_input" }),
      lane({ seatId: "s2", workState: "review", phaseCode: "awaiting_review" }),
      lane({ seatId: "s3", workState: "working" }),
    ])).toBe("1 位卡住 · 1 项待验收 · 1 位正在干活");
    expect(workstreamOverviewText([lane({ workState: "idle", phaseCode: "idle" })])).toBe("1 位在休息");
  });
});

const safeTextArb = fc.stringMatching(/^[A-Za-z0-9中文检查改做验收补一句 ]{1,20}$/u).map((text) => text.trim() || "继续");
const laneArb = fc.record({
  seatId: fc.stringMatching(/^seat-[a-z0-9]{2,8}$/u),
  seatName: safeTextArb,
  workState: fc.constantFrom(...ASSISTANT_WORKSTREAM_STATES),
  phaseCode: fc.option(fc.constantFrom(...ASSISTANT_WORKSTREAM_PHASES), { nil: null }),
  currentAction: fc.option(safeTextArb, { nil: null }),
  nextStep: fc.option(safeTextArb, { nil: null }),
  blockerHint: fc.constant(null),
  artifactRef: fc.constant(null),
  activeTask: fc.constant(null),
  updatedAt: fc.option(isoDate(), { nil: null }),
  collapsedHeartbeats: fc.integer({ min: 0, max: 30 }),
});

describe("assistantWorkstream properties", () => {
  it("keeps importance ordering total for arbitrary lane sets", () => {
    fc.assert(
      fc.property(fc.array(laneArb, { maxLength: 14 }), (rows) => {
        const sorted = sortAssistantWorkstreams(rows);
        const priority = { blocked: 0, review: 1, working: 2, idle: 3 } as const;
        expect(sorted).toHaveLength(rows.length);
        for (let index = 1; index < sorted.length; index += 1) {
          const left = sorted[index - 1];
          const right = sorted[index];
          expect(priority[left.workState]).toBeLessThanOrEqual(priority[right.workState]);
          if (left.workState === right.workState && left.updatedAt && right.updatedAt) {
            expect(Date.parse(left.updatedAt)).toBeGreaterThanOrEqual(Date.parse(right.updatedAt));
          }
        }
      }),
      { seed: propertySeed(401), numRuns: PROPERTY_RUNS },
    );
  });

  it("always produces non-empty plain-language fallback copy without machine enum leakage", () => {
    fc.assert(
      fc.property(laneArb, (row) => {
        const view = assistantWorkstreamLaneView(row, NOW);
        const visible = [
          view.stateLabel,
          view.phaseLabel,
          view.currentActionText,
          view.nextStepText,
          view.blockedHelpText ?? "",
          view.collapsedText ?? "",
          view.ctaLabel,
        ].join(" ");
        expect(view.currentActionText.trim()).not.toBe("");
        expect(view.nextStepText.trim()).not.toBe("");
        expect(visible).not.toMatch(/analyzing|editing|testing|awaiting_review|blocked_input|heartbeat|workstream/iu);
        expect(visible).not.toMatch(/NaN|Invalid/iu);
        if (row.collapsedHeartbeats > 1) expect(view.collapsedText).toBe(`已合并 ${row.collapsedHeartbeats} 条同类进度`);
        else expect(view.collapsedText).toBeNull();
      }),
      { seed: propertySeed(402), numRuns: PROPERTY_RUNS },
    );
  });

  it("never accepts an unwhitelisted extra field, whatever it contains", () => {
    fc.assert(
      fc.property(fc.anything(), (extra) => {
        const payload = feed([lane()]) as unknown as Record<string, unknown>;
        payload.content = extra;
        expect(() => parseAssistantWorkstreamFeed(payload)).toThrowError("invalid assistant workstream metadata");
      }),
      { seed: propertySeed(403), numRuns: PROPERTY_RUNS },
    );
  });

  it("keeps relative-time output bounded and readable for valid timestamps", () => {
    fc.assert(
      fc.property(isoDate(), fc.integer({ min: Date.parse("2025-01-01T00:00:00Z"), max: Date.parse("2027-12-31T23:59:59Z") }), (updatedAt, nowMs) => {
        const text = formatWorkstreamRelativeTime(updatedAt, nowMs);
        expect(text.trim()).not.toBe("");
        expect(text).not.toMatch(/NaN|Invalid/iu);
        expect([...text].length).toBeLessThanOrEqual(12);
      }),
      { seed: propertySeed(404), numRuns: PROPERTY_RUNS },
    );
  });
});
