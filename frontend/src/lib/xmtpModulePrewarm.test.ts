import fc from "fast-check";
import { describe, expect, it, vi } from "vitest";
import {
  constrainedByNetwork,
  createXmtpModulePrewarmer,
  shouldStartXmtpPrewarm,
  type XmtpNetworkSignal,
  type XmtpPrewarmIntent,
} from "./xmtpModulePrewarm";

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
