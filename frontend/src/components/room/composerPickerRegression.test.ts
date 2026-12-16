import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { filterMentionCandidates, parseMentionQuery, type MentionCandidate } from "../../lib/domain/mentions";
import { composerMenuKey, moveComposerOption } from "./composerMenuKeys";
import { filterComposerMenuActions, composerMenuActions } from "./composerMenuActions";

const propertyOptions = { seed: 182_1500, numRuns: 100 };

describe("mention picker boundaries", () => {
  it.each([
    ["@", 1, { query: "", start: 0, end: 1 }],
    ["看看 @墨", 5, { query: "墨", start: 3, end: 5 }],
    ["@墨 后续", 2, { query: "墨", start: 0, end: 2 }],
    ["看看\n@墨", 5, { query: "墨", start: 3, end: 5 }],
    ["mail@example", 12, null],
    ["@墨 ", 3, null],
    ["@@墨", 3, null],
  ])("checks the mention boundary in %j at %i", (draft, cursor, match) => {
    expect(parseMentionQuery(draft, cursor)).toEqual(match);
  });

  it("preserves candidate order and availability while filtering", () => {
    fc.assert(fc.property(fc.array(fc.record({ name: fc.constantFrom("墨", "MUSE", "Muse", "小麦"), disabled: fc.boolean() })), fc.constantFrom("墨", "  MU", "麦 ", "不存在"), (entries, query) => {
      const candidates: MentionCandidate[] = entries.map((entry, index) => ({ ...entry, id: String(index), actor: "local" }));
      const matching = filterMentionCandidates(candidates, query);
      expect(matching).toEqual(candidates.filter(({ name }) => name.toLowerCase().includes(query.trim().toLowerCase())));
      for (const item of matching) expect(item).toBe(candidates[Number(item.id)]);
    }), propertyOptions);
  });
});

describe("composer keyboard navigation", () => {
  it.each([
    ["ArrowDown", "next"], ["ArrowUp", "previous"], ["Enter", "confirm"], ["Escape", "dismiss"], ["Tab", "complete"], ["a", null],
  ])("interprets %s", (key, action) => {
    expect(composerMenuKey({ key, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe(action);
  });

  it.each(["shiftKey", "ctrlKey", "metaKey", "altKey"])("leaves %s shortcuts to the browser", (modifier) => {
    expect(composerMenuKey({ key: "Enter", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false, [modifier]: true })).toBeNull();
  });

  it("returns to the original row after a complete cycle in either direction", () => {
    fc.assert(fc.property(fc.integer({ min: 1, max: 40 }), fc.nat(), (count, start) => {
      const index = start % count;
      for (const direction of ["next", "previous"] as const) {
        let current = index;
        const seen = new Set<number>();
        for (let step = 0; step < count; step++) {
          seen.add(current);
          current = moveComposerOption(current, count, direction);
        }
        expect(current).toBe(index);
        expect(seen.size).toBe(count);
      }
    }), propertyOptions);
  });

  it("keeps an empty picker at its initial index", () => {
    expect(moveComposerOption(8, 0, "previous")).toBe(0);
  });
});

describe("slash action filtering", () => {
  it.each([
    [" STATUS ", ["progress"]],
    ["核对", ["open-checklist"]],
    [" file ", ["attachment"]],
    ["下一条", ["handoff"]],
    ["设备", ["attachment", "lock"]],
    ["邀请", ["invite"]],
    ["找不到", []],
  ])("matches %j by label, description or keyword", (query, ids) => {
    expect(filterComposerMenuActions(query, "chat").map(({ id }) => id)).toEqual(ids);
  });

  it("keeps action order across queries and modes", () => {
    fc.assert(fc.property(fc.constantFrom("chat", "handoff"), fc.string(), (intent, query) => {
      const items = composerMenuActions(intent);
      const matching = filterComposerMenuActions(query, intent);
      const present = new Set(matching.map(({ id }) => id));
      expect(matching).toEqual(items.filter(({ id }) => present.has(id)));
      expect(filterComposerMenuActions("   ", intent)).toEqual(items);
    }), propertyOptions);
  });

  it("finds the action to return to chat only in handoff mode", () => {
    expect(filterComposerMenuActions("切回", "chat")).toEqual([]);
    expect(filterComposerMenuActions("切回", "handoff").map(({ id }) => id)).toEqual(["handoff"]);
  });
});
