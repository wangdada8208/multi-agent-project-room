import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { PROPERTY_RUNS, propertySeed } from "../../__properties__/propertyTestUtils";
import {
  COMMAND_PALETTE_PRIVACY_NOTE,
  COMMAND_PALETTE_RECENTS_LIMIT,
  COMMAND_PALETTE_SKELETON_ROW_COUNT,
  PALETTE_SEARCH_GROUPS,
  cleanPaletteQueryLabel,
  commandPaletteEmptyStateModel,
  commandPaletteLoadingModel,
  containsEngineeringTerm,
  isRecentRoom,
  movePaletteActiveIndex,
  normalizePaletteQuery,
  orderRoomsByRecents,
  paletteEndIndex,
  paletteHomeIndex,
  paletteOptionDomId,
  paletteRowShortcut,
  paletteSearchGroupFor,
  parsePaletteRecentRoomIds,
  recordPaletteRecentRoom,
  resolvePaletteActiveIndex,
  scorePaletteFuzzyMatch,
  serializePaletteRecentRoomIds,
} from "./commandPaletteSearch";

describe("normalizePaletteQuery", () => {
  it.each([
    ["ＡＢＣ", "abc"],
    ["  Da\tKai\n Fang ", "dakaifang"],
    ["房间 助手", "房间助手"],
    ["", ""],
    ["   ", ""],
    ["ＱＪＲＹＣＳＤＮＺＳ", "qjrycsdnzs"],
  ])("normalizes %j to %j", (input, expected) => {
    expect(normalizePaletteQuery(input)).toBe(expected);
  });
});

describe("scorePaletteFuzzyMatch", () => {
  it("scores an exact match below every other match", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "发布冲刺")).toBe(-1);
  });

  it("scores a prefix match at zero", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "发布")).toBe(0);
  });

  it("scores a substring match at one", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "冲刺")).toBe(1);
  });

  it("scores a subsequence-only match at four", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "发刺")).toBe(4);
  });

  it("returns null when the query cannot match", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "不存在")).toBeNull();
  });

  it("returns zero for an empty query instead of filtering anything out", () => {
    expect(scorePaletteFuzzyMatch("发布冲刺", "")).toBe(0);
    expect(scorePaletteFuzzyMatch("", "")).toBe(0);
  });

  it("is case and width insensitive through normalization", () => {
    expect(scorePaletteFuzzyMatch("Home 首页", "home")).toBe(0);
    expect(scorePaletteFuzzyMatch("ｈｏｍｅ", "home")).toBe(-1);
  });

  it("fixed-seed property: every prefix of a matching query still matches", async () => {
    await fc.assert(fc.asyncProperty(
      fc.string({ unit: "grapheme-composite", maxLength: 24 }),
      fc.string({ unit: "grapheme-composite", maxLength: 12 }),
      async (text, query) => {
        const normalized = normalizePaletteQuery(query);
        if (!normalized) return;
        const score = scorePaletteFuzzyMatch(text, normalized);
        for (let length = 1; length <= normalized.length; length += 1) {
          const prefixScore = scorePaletteFuzzyMatch(text, normalized.slice(0, length));
          if (score === null) {
            expect(prefixScore !== null || length > 0).toBe(true);
          } else {
            expect(prefixScore).not.toBeNull();
          }
        }
      },
    ), { seed: propertySeed(18501), numRuns: PROPERTY_RUNS });
  });
});

describe("parsePaletteRecentRoomIds", () => {
  it.each([
    [null],
    [undefined],
    ["not-json"],
    ["{}"],
    ["[]"],
    ['"room-a"'],
    [42],
    [{ room: "a" }],
  ])("returns an empty list for unusable stored value %j", (raw) => {
    expect(parsePaletteRecentRoomIds(raw)).toEqual([]);
  });

  it("keeps only non-empty strings, trimmed, from a mixed list", () => {
    expect(parsePaletteRecentRoomIds([" room-a ", "", 7, null, "room-b", "  "])).toEqual(["room-a", "room-b"]);
  });

  it("deduplicates while keeping the most recent occurrence first", () => {
    expect(parsePaletteRecentRoomIds(["a", "b", "a", "c", "b"])).toEqual(["a", "b", "c"]);
  });

  it("parses a JSON string payload", () => {
    expect(parsePaletteRecentRoomIds('["room-1","room-2"]')).toEqual(["room-1", "room-2"]);
  });

  it("caps the list at the recents limit", () => {
    const many = Array.from({ length: 20 }, (_, index) => `room-${index}`);
    expect(parsePaletteRecentRoomIds(many)).toHaveLength(COMMAND_PALETTE_RECENTS_LIMIT);
  });
});

describe("serializePaletteRecentRoomIds", () => {
  it("round-trips through parsePaletteRecentRoomIds", async () => {
    await fc.assert(fc.asyncProperty(
      fc.array(fc.string({ unit: "grapheme-composite", maxLength: 10 }), { maxLength: 12 }),
      async (ids) => {
        expect(parsePaletteRecentRoomIds(serializePaletteRecentRoomIds(ids)))
          .toEqual(parsePaletteRecentRoomIds(ids));
      },
    ), { seed: propertySeed(18502), numRuns: PROPERTY_RUNS });
  });
});

describe("recordPaletteRecentRoom", () => {
  it("prepends a newly visited room", () => {
    expect(recordPaletteRecentRoom(["room-b"], "room-a")).toEqual(["room-a", "room-b"]);
  });

  it("moves a revisited room to the front without duplicating it", () => {
    expect(recordPaletteRecentRoom(["room-a", "room-b", "room-c"], "room-c")).toEqual(["room-c", "room-a", "room-b"]);
  });

  it("trims the room id before recording it", () => {
    expect(recordPaletteRecentRoom([], "  room-a  ")).toEqual(["room-a"]);
  });

  it("ignores blank room ids", () => {
    expect(recordPaletteRecentRoom(["room-a"], "   ")).toEqual(["room-a"]);
    expect(recordPaletteRecentRoom(["room-a"], "")).toEqual(["room-a"]);
  });

  it("caps the recorded list at the limit", () => {
    const current = Array.from({ length: COMMAND_PALETTE_RECENTS_LIMIT }, (_, index) => `room-${index}`);
    const next = recordPaletteRecentRoom(current, "room-new");
    expect(next).toHaveLength(COMMAND_PALETTE_RECENTS_LIMIT);
    expect(next[0]).toBe("room-new");
    expect(next).not.toContain(`room-${COMMAND_PALETTE_RECENTS_LIMIT - 1}`);
  });

  it("fixed-seed property: recording never duplicates and always surfaces the room first", async () => {
    const roomId = fc.string({ unit: "grapheme-composite", minLength: 1, maxLength: 12 })
      .map((value) => value.trim())
      .filter((value) => value.length > 0);
    await fc.assert(fc.asyncProperty(
      fc.array(roomId, { maxLength: 10 }),
      roomId,
      async (current, nextRoomId) => {
        const next = recordPaletteRecentRoom(current, nextRoomId);
        expect(new Set(next).size).toBe(next.length);
        expect(next.length).toBeLessThanOrEqual(COMMAND_PALETTE_RECENTS_LIMIT);
        expect(next[0]).toBe(nextRoomId.trim());
      },
    ), { seed: propertySeed(18503), numRuns: PROPERTY_RUNS });
  });
});

describe("orderRoomsByRecents", () => {
  const rooms = [{ id: "a" }, { id: "b" }, { id: "c" }, { id: "d" }];

  it("keeps the original order when nothing was visited recently", () => {
    expect(orderRoomsByRecents(rooms, []).map((room) => room.id)).toEqual(["a", "b", "c", "d"]);
  });

  it("puts recent rooms first in recency order, then the rest in original order", () => {
    expect(orderRoomsByRecents(rooms, ["c", "a"]).map((room) => room.id)).toEqual(["c", "a", "b", "d"]);
  });

  it("ignores recent ids that no longer name an existing room", () => {
    expect(orderRoomsByRecents(rooms, ["gone", "b"]).map((room) => room.id)).toEqual(["b", "a", "c", "d"]);
  });

  it("returns every room exactly once", async () => {
    await fc.assert(fc.asyncProperty(
      fc.array(fc.string({ unit: "grapheme-composite", maxLength: 6 }), { maxLength: 8 }),
      fc.array(fc.string({ unit: "grapheme-composite", maxLength: 6 }), { maxLength: 8 }),
      async (roomIds, recentIds) => {
        const unique = [...new Set(roomIds.map((id) => id.trim()).filter(Boolean))]
          .map((id) => ({ id }));
        const ordered = orderRoomsByRecents(unique, recentIds);
        expect(ordered.map((room) => room.id).sort()).toEqual(unique.map((room) => room.id).sort());
      },
    ), { seed: propertySeed(18504), numRuns: PROPERTY_RUNS });
  });
});

describe("isRecentRoom", () => {
  it("recognizes visited rooms and rejects others", () => {
    expect(isRecentRoom("room-a", ["room-a", "room-b"])).toBe(true);
    expect(isRecentRoom("room-c", ["room-a", "room-b"])).toBe(false);
    expect(isRecentRoom("room-a", [])).toBe(false);
  });
});

describe("movePaletteActiveIndex", () => {
  it.each([
    [0, 1, 5, 1],
    [4, 1, 5, 0],
    [0, -1, 5, 4],
    [2, -1, 5, 1],
    [0, 1, 1, 0],
    [0, -1, 1, 0],
    [-1, 1, 5, 0],
    [-1, -1, 5, 4],
    [3, 7, 5, 0],
  ])("moves from %s by %s within %s rows to %s", (current, delta, count, expected) => {
    expect(movePaletteActiveIndex(current, delta, count)).toBe(expected);
  });

  it("has no active row when the list is empty", () => {
    expect(movePaletteActiveIndex(0, 1, 0)).toBe(-1);
    expect(movePaletteActiveIndex(-1, -1, 0)).toBe(-1);
  });

  it("fixed-seed property: the result always lands in range and stays congruent", async () => {
    await fc.assert(fc.asyncProperty(
      fc.integer({ min: 0, max: 40 }),
      fc.integer({ min: -60, max: 60 }),
      fc.integer({ min: 1, max: 40 }),
      async (currentRaw, delta, count) => {
        const current = currentRaw % count;
        const next = movePaletteActiveIndex(current, delta, count);
        expect(next).toBeGreaterThanOrEqual(0);
        expect(next).toBeLessThan(count);
        expect((((next - current - delta) % count) + count) % count).toBe(0);
      },
    ), { seed: propertySeed(18505), numRuns: PROPERTY_RUNS });
  });
});

describe("palette home/end and resolve helpers", () => {
  it("home goes to the first row, or -1 when empty", () => {
    expect(paletteHomeIndex(3)).toBe(0);
    expect(paletteHomeIndex(0)).toBe(-1);
  });

  it("end goes to the last row, or -1 when empty", () => {
    expect(paletteEndIndex(3)).toBe(2);
    expect(paletteEndIndex(0)).toBe(-1);
  });

  it("resolve clamps a stale index after the list shrinks", () => {
    expect(resolvePaletteActiveIndex(9, 4)).toBe(3);
  });

  it("resolve lifts a missing index back to the first row", () => {
    expect(resolvePaletteActiveIndex(-1, 4)).toBe(0);
  });

  it("resolve has no active row for an empty list", () => {
    expect(resolvePaletteActiveIndex(2, 0)).toBe(-1);
  });

  it("option dom ids are built for real rows only", () => {
    expect(paletteOptionDomId(0)).toBe("command-palette-option-0");
    expect(paletteOptionDomId(17)).toBe("command-palette-option-17");
    expect(paletteOptionDomId(-1)).toBeNull();
  });
});

describe("paletteSearchGroupFor", () => {
  it.each([
    ["room", undefined, "rooms"],
    ["attention", undefined, "attention"],
    ["command", "working-assistants", "assistants"],
    ["command", "agents", "assistants"],
    ["command", "rescan-assistants", "assistants"],
    ["command", "create-room", "actions"],
    ["command", "home", "actions"],
    ["room-action", undefined, "actions"],
    ["theme", undefined, "actions"],
  ] as const)("maps %s rows to the %s group", (kind, commandId, expected) => {
    expect(paletteSearchGroupFor(kind, commandId)).toBe(expected);
  });

  it("exposes the four plain group titles in display order", () => {
    expect(PALETTE_SEARCH_GROUPS.map((group) => group.title)).toEqual([
      "快速切房", "等你处理", "助手总览", "常用操作",
    ]);
  });
});

describe("paletteRowShortcut", () => {
  it.each([
    ["command", "create-room", "N"],
    ["room", undefined, "↵"],
    ["command", "home", "↵"],
    ["attention", undefined, "↵"],
    ["room-action", undefined, "↵"],
    ["theme", undefined, "↵"],
  ] as const)("shows %s on %s rows", (kind, commandId, expected) => {
    expect(paletteRowShortcut(kind, commandId)).toBe(expected);
  });
});

describe("privacy note and engineering terms", () => {
  it("states the local-only privacy boundary in plain words", () => {
    expect(COMMAND_PALETTE_PRIVACY_NOTE).toBe("只在这台电脑已解锁的消息里查找，平台看不到聊天内容");
  });

  it("the privacy note itself contains no engineering term", () => {
    expect(containsEngineeringTerm(COMMAND_PALETTE_PRIVACY_NOTE)).toBe(false);
  });

  for (const term of ["XMTP", "vault", "E2EE", "index", "payload", "token", "Webhook", "RPC"]) {
    it(`flags the engineering term ${term} in any casing`, () => {
      expect(containsEngineeringTerm(`正在同步 ${term.toLowerCase()} 数据`)).toBe(true);
      expect(containsEngineeringTerm(`正在同步 ${term} 数据`)).toBe(true);
    });
  }

  it("passes plain Chinese palette copy", () => {
    expect(containsEngineeringTerm("去首页 · 回到房间总览 · 按方向键选择")).toBe(false);
    expect(containsEngineeringTerm("没有找到匹配操作，试试换个说法")).toBe(false);
  });

  it("passes the four group titles", () => {
    for (const group of PALETTE_SEARCH_GROUPS) {
      expect(containsEngineeringTerm(group.title)).toBe(false);
    }
  });
});

describe("cleanPaletteQueryLabel", () => {
  it("trims outer whitespace and collapses inner runs", () => {
    expect(cleanPaletteQueryLabel("  新 房间\n想法  ")).toBe("新 房间 想法");
  });

  it("strips control characters", () => {
    expect(cleanPaletteQueryLabel("房\u0001间\u007f")).toBe("房间");
  });

  it("truncates long labels with an ellipsis", () => {
    const label = cleanPaletteQueryLabel("房".repeat(40));
    expect(label.endsWith("…")).toBe(true);
    expect([...label].length).toBeLessThanOrEqual(25);
  });

  it("keeps short labels untouched", () => {
    expect(cleanPaletteQueryLabel("发布冲刺")).toBe("发布冲刺");
  });
});

describe("commandPaletteEmptyStateModel", () => {
  it("always titles the no-match state in plain words", () => {
    expect(commandPaletteEmptyStateModel("不存在的操作").title).toBe("没有找到匹配操作");
    expect(commandPaletteEmptyStateModel("").title).toBe("没有找到匹配操作");
  });

  it("always offers clearing the search text as one-step exit", () => {
    expect(commandPaletteEmptyStateModel("xyz").clearLabel).toBe("清空搜索词");
  });

  it("offers creating a room with the searched name", () => {
    const model = commandPaletteEmptyStateModel("  周末计划  ");
    expect(model.createLabel).toBe("用「周末计划」新建房间");
    expect(model.createRoomName).toBe("周末计划");
  });

  it("keeps the full room name even when the display label is truncated", () => {
    const query = "房".repeat(40);
    const model = commandPaletteEmptyStateModel(query);
    expect(model.queryLabel.endsWith("…")).toBe(true);
    expect(model.createRoomName).toBe("房".repeat(40));
  });

  it("caps the carried room name at sixty characters", () => {
    const model = commandPaletteEmptyStateModel("房".repeat(90));
    expect(model.createRoomName).toHaveLength(60);
  });

  it("offers a plain new-room action when the query is empty", () => {
    const model = commandPaletteEmptyStateModel("   ");
    expect(model.createRoomName).toBeNull();
    expect(model.createLabel).toBe("新建房间");
    expect(model.queryLabel).toBe("");
  });

  it("fixed-seed property: the empty state always has an exit and never leaks banned terms on its own copy", async () => {
    await fc.assert(fc.asyncProperty(
      fc.string({ unit: "grapheme-composite", maxLength: 40 }),
      async (query) => {
        const model = commandPaletteEmptyStateModel(query);
        expect(model.title).toBe("没有找到匹配操作");
        expect(model.clearLabel).toBe("清空搜索词");
        expect(containsEngineeringTerm(model.title)).toBe(false);
        expect(containsEngineeringTerm(model.detail)).toBe(false);
        if (model.queryLabel.length === 0) {
          expect(model.createRoomName).toBeNull();
        } else {
          expect(model.createRoomName).not.toBeNull();
        }
      },
    ), { seed: propertySeed(18506), numRuns: PROPERTY_RUNS });
  });
});

describe("commandPaletteLoadingModel", () => {
  it("shows fixed skeleton rows while loading with nothing cached", () => {
    const model = commandPaletteLoadingModel({ isLoading: true, entryCount: 0 });
    expect(model.showSkeleton).toBe(true);
    expect(model.skeletonRowCount).toBe(COMMAND_PALETTE_SKELETON_ROW_COUNT);
    expect(COMMAND_PALETTE_SKELETON_ROW_COUNT).toBe(4);
  });

  it("keeps stale cached entries visible instead of skeleton rows", () => {
    const model = commandPaletteLoadingModel({ isLoading: true, entryCount: 3 });
    expect(model.showSkeleton).toBe(false);
    expect(model.skeletonRowCount).toBe(0);
  });

  it("shows no skeleton once loading finished", () => {
    expect(commandPaletteLoadingModel({ isLoading: false, entryCount: 0 })).toMatchObject({
      showSkeleton: false,
      skeletonRowCount: 0,
    });
  });

  it("announces loading in plain words", () => {
    const model = commandPaletteLoadingModel({ isLoading: true, entryCount: 0 });
    expect(model.statusLabel).toBe("正在加载房间和常用操作");
    expect(containsEngineeringTerm(model.statusLabel)).toBe(false);
  });
});
