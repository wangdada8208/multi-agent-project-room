import fc from "fast-check";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  beginXmtpUnlockTiming,
  constrainedByNetwork,
  createXmtpModulePrewarmer,
  finishXmtpUnlockTiming,
  formatXmtpUnlockDiagnosticText,
  markXmtpUnlockStage,
  shouldStartXmtpPrewarm,
  xmtpUnlockTimingSnapshot,
  type XmtpNetworkSignal,
  type XmtpPrewarmIntent,
} from "./xmtpModulePrewarm";

afterEach(() => {
  vi.restoreAllMocks();
});

const signalArb = fc.record({
  online: fc.boolean(),
  saveData: fc.boolean(),
  effectiveType: fc.constantFrom(null, "slow-2g", "2g", "3g", "4g"),
  narrowScreen: fc.boolean(),
  downlinkMbps: fc.oneof(fc.constant(null), fc.double({ min: 0, max: 20, noNaN: true })),
}) as fc.Arbitrary<XmtpNetworkSignal>;

const intentArb = fc.constantFrom<XmtpPrewarmIntent>("none", "focus", "type", "submit");

describe("xmtpModulePrewarm policy", () => {
  it("never starts before intent and always allows an actual submit", () => {
    fc.assert(fc.property(intentArb, signalArb, (intent, signal) => {
      const allowed = shouldStartXmtpPrewarm(intent, signal);
      if (intent === "none") expect(allowed).toBe(false);
      if (intent === "submit") expect(allowed).toBe(true);
    }));
  });

  it("defers focus and typing exactly when the network is constrained", () => {
    fc.assert(fc.property(signalArb, (signal) => {
      const expected = !constrainedByNetwork(signal);
      expect(shouldStartXmtpPrewarm("focus", signal)).toBe(expected);
      expect(shouldStartXmtpPrewarm("type", signal)).toBe(expected);
    }));
  });

  it("is an idempotent state machine across arbitrary intent sequences", async () => {
    await fc.assert(fc.asyncProperty(fc.array(intentArb, { maxLength: 30 }), signalArb, async (intents, signal) => {
      const load = vi.fn(async () => {});
      const prewarmer = createXmtpModulePrewarmer({ load, network: () => signal });
      let loadMayHappen = false;
      for (const intent of intents) {
        const before = load.mock.calls.length;
        const result = prewarmer.warm(intent);
        if (shouldStartXmtpPrewarm(intent, signal)) loadMayHappen = true;
        if (!loadMayHappen) expect(load).not.toHaveBeenCalled();
        if (result.kind === "started") await result.done;
        expect(load.mock.calls.length).toBeLessThanOrEqual(1);
        expect(load.mock.calls.length - before).toBeLessThanOrEqual(1);
      }
      if (!loadMayHappen) expect(load).not.toHaveBeenCalled();
    }));
  });

  it("shares one in-flight download and retries after a failure", async () => {
    let rejectFirst!: (error: Error) => void;
    const load = vi.fn()
      .mockImplementationOnce(() => new Promise<void>((_resolve, reject) => { rejectFirst = reject; }))
      .mockResolvedValueOnce(undefined);
    const fast: XmtpNetworkSignal = { online: true, saveData: false, effectiveType: "4g", narrowScreen: false, downlinkMbps: 10 };
    const prewarmer = createXmtpModulePrewarmer({ load, network: () => fast });

    const first = prewarmer.warm("focus");
    const second = prewarmer.warm("type");
    expect(load).toHaveBeenCalledTimes(1);
    expect(first.kind).toBe("started");
    expect(second.kind).toBe("started");
    rejectFirst(new Error("offline"));
    await expect(first.kind === "started" ? first.done : Promise.resolve()).rejects.toThrow("offline");

    const third = prewarmer.warm("submit");
    expect(load).toHaveBeenCalledTimes(2);
    if (third.kind === "started") await third.done;
  });
});

describe("xmtp unlock timing marks", () => {
  it("records ordered stage marks without throwing when repeated", () => {
    beginXmtpUnlockTiming();
    markXmtpUnlockStage("connecting");
    markXmtpUnlockStage("syncing");
    markXmtpUnlockStage("ready");
    markXmtpUnlockStage("ready");

    expect(performance.getEntriesByName("mapr-unlock-stage:opening")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-stage:connecting")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-stage:ready")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-duration:ready")).toHaveLength(1);
  });
});


describe("xmtp unlock sanitized timing diagnostics", () => {
  it("reports per-stage milliseconds and the terminal state without plaintext material", () => {
    let now = 1_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const secretCanary = `0x${"cd".repeat(32)}`;
    const draftCanary = "不能出现在诊断里的房间正文";
    const emailCanary = "person@example.test";

    beginXmtpUnlockTiming();
    now += 120;
    markXmtpUnlockStage("connecting");
    now += 340;
    markXmtpUnlockStage("syncing");
    now += 920;
    finishXmtpUnlockTiming("syncing", "timeout");

    const snapshot = xmtpUnlockTimingSnapshot();
    expect(snapshot?.outcome).toBe("timeout");
    expect(snapshot?.stages).toEqual([
      { stage: "opening", state: "completed", durationMs: 120 },
      { stage: "connecting", state: "completed", durationMs: 340 },
      { stage: "syncing", state: "timeout", durationMs: 920 },
      { stage: "ready", state: "not-started" },
    ]);

    const text = formatXmtpUnlockDiagnosticText(snapshot!, {
      online: true,
      saveData: false,
      effectiveType: `4g ${secretCanary}`,
    });
    expect(text).toContain("结果：同步历史消息超时");
    expect(text).toContain("打开本地锁：120 ms（已完成）");
    expect(text).toContain("连接私密房间：340 ms（已完成）");
    expect(text).toContain("同步历史消息：920 ms（超时）");
    expect(text).toContain("类型：未知");
    expect(text).not.toContain(secretCanary);
    expect(text).not.toContain(draftCanary);
    expect(text).not.toContain(emailCanary);
    expect(text).not.toMatch(/0x[0-9a-fA-F]{64}/);
    expect(text).not.toMatch(/口令|私钥|邮箱|令牌/);
  });

  it("keeps the legacy cumulative marks while deriving honest ready-state segments", () => {
    let now = 5_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    beginXmtpUnlockTiming();
    now += 200;
    markXmtpUnlockStage("connecting");
    now += 300;
    markXmtpUnlockStage("syncing");
    now += 400;
    markXmtpUnlockStage("ready");

    const snapshot = xmtpUnlockTimingSnapshot();
    expect(snapshot?.outcome).toBe("ready");
    expect(snapshot?.stages).toEqual([
      { stage: "opening", state: "completed", durationMs: 200 },
      { stage: "connecting", state: "completed", durationMs: 300 },
      { stage: "syncing", state: "completed", durationMs: 400 },
      { stage: "ready", state: "completed", durationMs: 0 },
    ]);
    expect(performance.getEntriesByName("mapr-unlock-duration:connecting")).toHaveLength(1);
    expect(performance.getEntriesByName("mapr-unlock-duration:ready")).toHaveLength(1);
  });
});
