import { describe, expect, it } from "vitest";
import {
  assessUnlockPassphraseStrength,
  classifySharedPreviewMessage,
  evaluateUnlockTrustSteps,
  hasEngineeringJargon,
  HOME_TRIAGE_LANE_ORDER,
  mapUnlockErrorToPlainCopy,
  MAX_SHARED_TOKEN_CHARS,
  MIN_SHARED_TOKEN_CHARS,
  MIN_UNLOCK_PASSPHRASE_CHARS,
  sanitizePlainTrustCopy,
  sortHomeTriageRooms,
  summarizeHomeTriageCounts,
  summarizeRoomCardTrust,
  triageHelperConnectionState,
  triagePriorityRank,
  validateSharedReadOnlyBoundary,
  type HomeTriageRoomCandidate,
  type UnlockErrorCode,
} from "./homePrivacyTrust";

function makeRoom(overrides: Partial<HomeTriageRoomCandidate> = {}): HomeTriageRoomCandidate {
  return {
    id: "room-1",
    name: "发布冲刺",
    status: "idle",
    updatedAtMs: 1_700_000_000_000,
    pendingCount: 0,
    activeSeatCount: 1,
    isEncrypted: true,
    isGroupReady: true,
    ...overrides,
  };
}

describe("homePrivacyTrust jargon guard", () => {
  it("flags common engineering jargon tokens and addresses", () => {
    for (const sample of [
      "XMTP sync failed",
      "MCP server unreachable",
      "Webhook rejected",
      "Hub API 503",
      "missing scope read",
      "vault locked",
      "invalid token",
      "API key expired",
      "0x1234abcd",
      "2026-12-20T12:00:00Z",
    ]) {
      expect(hasEngineeringJargon(sample)).toBe(true);
    }
  });

  it("allows calm plain-language Chinese copy", () => {
    expect(hasEngineeringJargon("端到端加密已就绪，只有房间里的人能看到。")).toBe(false);
    expect(hasEngineeringJargon("1 件事等你拍板，其余房间保持安静。")).toBe(false);
    expect(hasEngineeringJargon("这台电脑已经接好了，随时可以帮忙")).toBe(false);
  });

  it("sanitizes control characters and whitespace while falling back on jargon", () => {
    expect(sanitizePlainTrustCopy("  发布\u0007冲刺  ", "未命名")).toBe("发布冲刺");
    expect(sanitizePlainTrustCopy("XMTP error", "默认文案")).toBe("默认文案");
    expect(sanitizePlainTrustCopy("   ", "默认文案")).toBe("默认文案");
    expect(sanitizePlainTrustCopy(null, "默认文案")).toBe("默认文案");
    expect(sanitizePlainTrustCopy(42, "默认文案")).toBe("默认文案");
  });
});

describe("home triage sorting & summaries", () => {
  it("maintains strict total priority order decide > working > review > idle", () => {
    expect(HOME_TRIAGE_LANE_ORDER).toEqual(["decide", "working", "review", "idle"]);
    expect(triagePriorityRank("decide")).toBe(0);
    expect(triagePriorityRank("working")).toBe(1);
    expect(triagePriorityRank("review")).toBe(2);
    expect(triagePriorityRank("idle")).toBe(3);
  });

  it("sorts by status rank, then descending timestamp, then ascending id", () => {
    const rooms = [
      makeRoom({ id: "r-idle-new", status: "idle", updatedAtMs: 900 }),
      makeRoom({ id: "r-review", status: "review", updatedAtMs: 500 }),
      makeRoom({ id: "r-working-old", status: "working", updatedAtMs: 100 }),
      makeRoom({ id: "r-working-new", status: "working", updatedAtMs: 800 }),
      makeRoom({ id: "r-decide-b", status: "decide", updatedAtMs: 300 }),
      makeRoom({ id: "r-decide-a", status: "decide", updatedAtMs: 300 }),
    ];
    expect(sortHomeTriageRooms(rooms).map((r) => r.id)).toEqual([
      "r-decide-a",
      "r-decide-b",
      "r-working-new",
      "r-working-old",
      "r-review",
      "r-idle-new",
    ]);
  });

  it("does not mutate the input array", () => {
    const rooms = [
      makeRoom({ id: "b", status: "idle", updatedAtMs: 10 }),
      makeRoom({ id: "a", status: "decide", updatedAtMs: 5 }),
    ];
    const snapshot = rooms.map((r) => r.id);
    const sorted = sortHomeTriageRooms(rooms);
    expect(rooms.map((r) => r.id)).toEqual(snapshot);
    expect(sorted.map((r) => r.id)).toEqual(["a", "b"]);
  });

  it("treats non-finite and negative timestamps as zero", () => {
    const rooms = [
      makeRoom({ id: "nan", status: "idle", updatedAtMs: Number.NaN }),
      makeRoom({ id: "neg", status: "idle", updatedAtMs: -500 }),
      makeRoom({ id: "ok", status: "idle", updatedAtMs: 100 }),
    ];
    expect(sortHomeTriageRooms(rooms).map((r) => r.id)).toEqual(["ok", "nan", "neg"]);
  });

  it("handles empty room summary and archived-only summary", () => {
    const empty = summarizeHomeTriageCounts([]);
    expect(empty.totalActive).toBe(0);
    expect(empty.archived).toBe(0);
    expect(empty.headline).toContain("还没有房间");

    const archivedOnly = summarizeHomeTriageCounts([makeRoom({ archived: true, status: "decide", pendingCount: 3 })]);
    expect(archivedOnly.totalActive).toBe(0);
    expect(archivedOnly.archived).toBe(1);
    expect(archivedOnly.totalPendingApprovals).toBe(0);
    expect(archivedOnly.headline).toContain("已收起");
  });

  it("prioritizes decide headline over working and review", () => {
    const counts = summarizeHomeTriageCounts([
      makeRoom({ id: "1", status: "decide", pendingCount: 2 }),
      makeRoom({ id: "2", status: "working" }),
      makeRoom({ id: "3", status: "review" }),
      makeRoom({ id: "4", status: "idle" }),
    ]);
    expect(counts.decide).toBe(1);
    expect(counts.working).toBe(1);
    expect(counts.review).toBe(1);
    expect(counts.idle).toBe(1);
    expect(counts.totalPendingApprovals).toBe(2);
    expect(counts.headline).toContain("2 件事等你拍板");
    expect(hasEngineeringJargon(counts.headline)).toBe(false);
  });

  it("produces calm headlines for working-only, review-only, and idle-only sets", () => {
    expect(summarizeHomeTriageCounts([makeRoom({ status: "working" })]).headline).toContain("正在干活");
    expect(summarizeHomeTriageCounts([makeRoom({ status: "review" })]).headline).toContain("做好了");
    expect(summarizeHomeTriageCounts([makeRoom({ status: "idle" })]).headline).toContain("安安静静");
  });

  it("ignores NaN or negative pendingCount values", () => {
    const counts = summarizeHomeTriageCounts([
      makeRoom({ id: "1", status: "decide", pendingCount: Number.NaN }),
      makeRoom({ id: "2", status: "decide", pendingCount: -4 }),
    ]);
    expect(counts.totalPendingApprovals).toBe(0);
    expect(counts.decide).toBe(2);
    expect(counts.headline).toContain("2 件事等你拍板");
  });
});

describe("summarizeRoomCardTrust", () => {
  it("formats decide card with amber tone and pending count", () => {
    const view = summarizeRoomCardTrust({
      name: "登录修复",
      status: "decide",
      pendingCount: 3,
      activeSeatCount: 2,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(view.tone).toBe("attn");
    expect(view.badgeText).toBe("3 件待拍板");
    expect(view.encryptionState).toBe("encrypted");
    expect(view.encryptionLabel).toBe("已端到端加密");
    expect(view.showBadge).toBe(true);
    expect(view.ariaSummary).toBe("登录修复，3 件待拍板，已端到端加密");
  });

  it("falls back to generic decide label when pendingCount is zero", () => {
    const view = summarizeRoomCardTrust({
      name: "设计评审",
      status: "decide",
      pendingCount: 0,
      activeSeatCount: 1,
      isEncrypted: true,
      isGroupReady: false,
    });
    expect(view.badgeText).toBe("等你拍板");
    expect(view.encryptionState).toBe("pending");
    expect(view.encryptionLabel).toBe("进入后开启加密");
  });

  it("formats working, review, and idle states with expected tones", () => {
    const workingSingle = summarizeRoomCardTrust({
      name: "周报",
      status: "working",
      pendingCount: 0,
      activeSeatCount: 1,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(workingSingle.tone).toBe("jade");
    expect(workingSingle.badgeText).toBe("正在干活");

    const workingMulti = summarizeRoomCardTrust({
      name: "发布",
      status: "working",
      pendingCount: 0,
      activeSeatCount: 3,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(workingMulti.badgeText).toBe("3 位干活中");

    const review = summarizeRoomCardTrust({
      name: "文档",
      status: "review",
      pendingCount: 0,
      activeSeatCount: 1,
      isEncrypted: false,
      isGroupReady: false,
    });
    expect(review.tone).toBe("jade");
    expect(review.badgeText).toBe("待验收");
    expect(review.encryptionState).toBe("plain");

    const idleEmpty = summarizeRoomCardTrust({
      name: "备忘",
      status: "idle",
      pendingCount: 0,
      activeSeatCount: 0,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(idleEmpty.showBadge).toBe(false);
    expect(idleEmpty.badgeText).toBe("空闲");

    const idleOnline = summarizeRoomCardTrust({
      name: "常驻",
      status: "idle",
      pendingCount: 0,
      activeSeatCount: 2,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(idleOnline.showBadge).toBe(true);
    expect(idleOnline.badgeText).toBe("2 位在线");
  });

  it("sanitizes room names containing engineering jargon", () => {
    const view = summarizeRoomCardTrust({
      name: "XMTP vault room",
      status: "idle",
      pendingCount: 0,
      activeSeatCount: 0,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(view.ariaSummary.startsWith("未命名房间")).toBe(true);
    expect(hasEngineeringJargon(view.ariaSummary)).toBe(false);
  });
});

describe("unlock passphrase strength, errors & steps", () => {
  it("reports empty and short passphrase states below minimum", () => {
    const empty = assessUnlockPassphraseStrength("");
    expect(empty.score).toBe(0);
    expect(empty.tone).toBe("empty");
    expect(empty.meetsMinimum).toBe(false);

    const short = assessUnlockPassphraseStrength("abc123");
    expect(short.score).toBe(1);
    expect(short.tone).toBe("weak");
    expect(short.hint).toContain(`${MIN_UNLOCK_PASSPHRASE_CHARS - 6}`);
    expect(short.meetsMinimum).toBe(false);
  });

  it("scores fair, good, and strong passphrases progressively", () => {
    expect(assessUnlockPassphraseStrength("abcdefghij").score).toBe(2);
    expect(assessUnlockPassphraseStrength("abcdefghij1234").score).toBe(3);
    expect(assessUnlockPassphraseStrength("Abcdefghij123!").score).toBe(4);
    expect(assessUnlockPassphraseStrength("warm paper room lock phrase").score).toBe(4);
  });

  it("handles invalid custom minLength safely", () => {
    const res = assessUnlockPassphraseStrength("12345", Number.NaN);
    expect(res.meetsMinimum).toBe(false);
    expect(res.hint).toContain("还差 5 个字符");
  });

  it("maps every known unlock error code to jargon-free copy that preserves local data", () => {
    const codes: readonly UnlockErrorCode[] = [
      "incorrect-password",
      "password-too-short",
      "password-mismatch",
      "invalid-legacy-identity",
      "legacy-migration-interrupted",
      "identity-save-failed",
      "opening-timeout",
      "connecting-failure",
      "connecting-timeout",
      "syncing-failure",
      "syncing-timeout",
      "cancelled",
      "unknown",
    ];
    for (const code of codes) {
      const copy = mapUnlockErrorToPlainCopy(code);
      expect(copy.code).toBe(code);
      expect(copy.preservesLocalData).toBe(true);
      expect(copy.message.length).toBeGreaterThan(0);
      expect(hasEngineeringJargon(copy.message)).toBe(false);
      if (copy.retryLabel) expect(hasEngineeringJargon(copy.retryLabel)).toBe(false);
    }
  });

  it("collapses unknown or jargon error strings safely", () => {
    const mapped = mapUnlockErrorToPlainCopy("XMTP_VAULT_TOKEN_EXPIRED");
    expect(mapped.code).toBe("unknown");
    expect(mapped.field).toBe("general");
    expect(hasEngineeringJargon(mapped.message)).toBe(false);
  });

  it("routes password errors to the matching input field", () => {
    expect(mapUnlockErrorToPlainCopy("incorrect-password").field).toBe("password");
    expect(mapUnlockErrorToPlainCopy("password-too-short").field).toBe("password");
    expect(mapUnlockErrorToPlainCopy("password-mismatch").field).toBe("confirm");
  });

  it("computes unlock trust steps accurately across idle and active stages", () => {
    const idle = evaluateUnlockTrustSteps(null);
    expect(idle).toHaveLength(4);
    expect(idle.every((s) => s.status === "pending")).toBe(true);

    const connecting = evaluateUnlockTrustSteps("connecting");
    expect(connecting.map((s) => s.status)).toEqual(["done", "current", "pending", "pending"]);

    const ready = evaluateUnlockTrustSteps("ready");
    expect(ready.map((s) => s.status)).toEqual(["done", "done", "done", "current"]);
    expect(ready.every((s) => !hasEngineeringJargon(s.label))).toBe(true);
  });
});

describe("shared room read-only boundary", () => {
  it("always keeps every write capability disabled even for valid tokens", () => {
    const valid = validateSharedReadOnlyBoundary("share_abc123-XYZ.9");
    expect(valid.kind).toBe("valid");
    if (valid.kind === "valid") expect(valid.token).toBe("share_abc123-XYZ.9");
    expect(valid.isReadOnly).toBe(true);
    expect(valid.canPost).toBe(false);
    expect(valid.canEdit).toBe(false);
    expect(valid.canDelete).toBe(false);
    expect(valid.canInvite).toBe(false);
  });

  it("trims surrounding whitespace on valid tokens", () => {
    const valid = validateSharedReadOnlyBoundary("  validToken123  ");
    expect(valid.kind).toBe("valid");
    if (valid.kind === "valid") expect(valid.token).toBe("validToken123");
  });

  it("rejects empty, non-string, short, long, and unsafe tokens", () => {
    const empty = validateSharedReadOnlyBoundary("");
    expect(empty.kind === "invalid" && empty.reason).toBe("empty");

    const nonString = validateSharedReadOnlyBoundary(undefined);
    expect(nonString.kind === "invalid" && nonString.reason).toBe("empty");

    const tooShort = validateSharedReadOnlyBoundary("a".repeat(MIN_SHARED_TOKEN_CHARS - 1));
    expect(tooShort.kind === "invalid" && tooShort.reason).toBe("too-short");

    const tooLong = validateSharedReadOnlyBoundary("a".repeat(MAX_SHARED_TOKEN_CHARS + 1));
    expect(tooLong.kind === "invalid" && tooLong.reason).toBe("too-long");

    const unsafe = validateSharedReadOnlyBoundary("bad/token?x=1");
    expect(unsafe.kind === "invalid" && unsafe.reason).toBe("invalid-chars");
    expect(unsafe.kind === "invalid" && unsafe.retryable).toBe(false);
    expect(unsafe.canPost).toBe(false);
  });

  it("classifies human and agent preview messages safely", () => {
    const agent = classifySharedPreviewMessage({
      id: "m1",
      senderName: "Codex",
      senderType: "agent",
      content: "复查完成\u0007，建议合并。",
    });
    expect(agent.isAgent).toBe(true);
    expect(agent.roleLabel).toBe("助手");
    expect(agent.senderInitial).toBe("C");
    expect(agent.content).toBe("复查完成，建议合并。");
    expect(agent.isEmptyContent).toBe(false);

    const humanFallback = classifySharedPreviewMessage({
      id: "m2",
      senderName: "XMTP user",
      senderId: "0xdeadbeef",
      senderType: "human",
      content: "   ",
    });
    expect(humanFallback.isAgent).toBe(false);
    expect(humanFallback.roleLabel).toBe("成员");
    expect(humanFallback.senderLabel).toBe("成员");
    expect(humanFallback.isEmptyContent).toBe(true);
  });
});

describe("triageHelperConnectionState", () => {
  it("maps mobile to handoff without download capability", () => {
    const state = triageHelperConnectionState({ mobile: true, running: true, paired: true });
    expect(state.phase).toBe("mobile-handoff");
    expect(state.canDownloadHere).toBe(false);
    expect(state.ctaPath).toBe("/helper");
    expect(state.stepIndex).toBe(1);
  });

  it("maps desktop waiting-install, ready-to-pair, and connected states", () => {
    const install = triageHelperConnectionState({ mobile: false, running: false, paired: false });
    expect(install.phase).toBe("waiting-install");
    expect(install.canDownloadHere).toBe(true);
    expect(install.stepIndex).toBe(1);

    const pair = triageHelperConnectionState({ mobile: false, running: true, paired: false });
    expect(pair.phase).toBe("ready-to-pair");
    expect(pair.tone).toBe("attn");
    expect(pair.stepIndex).toBe(2);

    const connected = triageHelperConnectionState({ mobile: false, running: true, paired: true });
    expect(connected.phase).toBe("connected");
    expect(connected.tone).toBe("jade");
    expect(connected.ctaPath).toBe("/agents");
    expect(connected.stepIndex).toBe(3);

    // Paired without running cannot report connected
    const stalePair = triageHelperConnectionState({ mobile: false, running: false, paired: true });
    expect(stalePair.phase).toBe("waiting-install");
  });

  it("keeps all helper triage copy free of engineering jargon", () => {
    for (const mobile of [false, true]) {
      for (const running of [false, true]) {
        for (const paired of [false, true]) {
          const state = triageHelperConnectionState({ mobile, running, paired });
          expect(hasEngineeringJargon(`${state.statusBadge} ${state.headline} ${state.nextStep} ${state.ctaLabel}`)).toBe(false);
        }
      }
    }
  });
});

describe("Wave 200C additional edge and regression coverage", () => {
  it("breaks ties deterministically with id ordering when rank and timestamp match", () => {
    const rooms = [
      makeRoom({ id: "room-c", status: "working", updatedAtMs: 500 }),
      makeRoom({ id: "room-a", status: "working", updatedAtMs: 500 }),
      makeRoom({ id: "room-b", status: "working", updatedAtMs: 500 }),
    ];
    expect(sortHomeTriageRooms(rooms).map((r) => r.id)).toEqual(["room-a", "room-b", "room-c"]);
  });

  it("handles empty sort input cleanly", () => {
    expect(sortHomeTriageRooms([])).toEqual([]);
  });

  it("treats Infinity timestamps as zero without throwing", () => {
    const rooms = [
      makeRoom({ id: "inf", status: "review", updatedAtMs: Number.POSITIVE_INFINITY }),
      makeRoom({ id: "real", status: "review", updatedAtMs: 1 }),
    ];
    expect(sortHomeTriageRooms(rooms).map((r) => r.id)).toEqual(["real", "inf"]);
  });

  it("uses room count when decide rooms exist with zero pending approvals", () => {
    const counts = summarizeHomeTriageCounts([
      makeRoom({ id: "d1", status: "decide", pendingCount: 0 }),
      makeRoom({ id: "d2", status: "decide", pendingCount: 0 }),
    ]);
    expect(counts.headline).toBe("2 件事等你拍板，其余房间保持安静。");
  });

  it("uses approval total when one decide room carries multiple pending approvals", () => {
    const counts = summarizeHomeTriageCounts([
      makeRoom({ id: "d1", status: "decide", pendingCount: 4 }),
    ]);
    expect(counts.headline).toBe("4 件事等你拍板，其余房间保持安静。");
  });

  it("floors fractional pendingCount and activeSeatCount values", () => {
    const view = summarizeRoomCardTrust({
      name: "需求整理",
      status: "decide",
      pendingCount: 2.9,
      activeSeatCount: 3.7,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(view.badgeText).toBe("2 件待拍板");

    const working = summarizeRoomCardTrust({
      name: "需求整理",
      status: "working",
      pendingCount: 0,
      activeSeatCount: 2.8,
      isEncrypted: true,
      isGroupReady: true,
    });
    expect(working.badgeText).toBe("2 位干活中");
  });

  it("supports custom minimum passphrase length and computes exact remaining chars", () => {
    const res = assessUnlockPassphraseStrength("abcd", 12);
    expect(res.score).toBe(1);
    expect(res.meetsMinimum).toBe(false);
    expect(res.hint).toContain("8 个字符");
    expect(assessUnlockPassphraseStrength("abcdefghijkl", 12).meetsMinimum).toBe(true);
  });

  it("distinguishes timeout and failure retry labels across unlock stages", () => {
    expect(mapUnlockErrorToPlainCopy("opening-timeout").retryLabel).toBe("重新尝试");
    expect(mapUnlockErrorToPlainCopy("connecting-failure").retryLabel).toBe("重新尝试连接");
    expect(mapUnlockErrorToPlainCopy("connecting-timeout").retryLabel).toBe("重新尝试连接");
    expect(mapUnlockErrorToPlainCopy("syncing-failure").retryLabel).toBe("重新尝试同步");
    expect(mapUnlockErrorToPlainCopy("syncing-timeout").retryLabel).toBe("重新尝试同步");
  });

  it("marks earlier unlock stages done when reaching syncing stage", () => {
    const steps = evaluateUnlockTrustSteps("syncing");
    expect(steps.map((s) => s.status)).toEqual(["done", "done", "current", "pending"]);
    expect(steps[2].label).toBe("同步历史");
  });

  it("accepts boundary token lengths exactly at MIN and MAX", () => {
    const minValid = validateSharedReadOnlyBoundary("a".repeat(MIN_SHARED_TOKEN_CHARS));
    expect(minValid.kind).toBe("valid");
    const maxValid = validateSharedReadOnlyBoundary("z".repeat(MAX_SHARED_TOKEN_CHARS));
    expect(maxValid.kind).toBe("valid");
  });

  it("uses senderId when senderName is absent and safe", () => {
    const msg = classifySharedPreviewMessage({
      id: "m-id",
      senderName: "   ",
      senderId: "alice",
      senderType: "human",
      content: "收到，下午确认。",
    });
    expect(msg.senderLabel).toBe("alice");
    expect(msg.senderInitial).toBe("A");
  });

  it("falls back to role initial when both senderName and senderId are empty or jargon", () => {
    const agent = classifySharedPreviewMessage({
      id: "m-a",
      senderName: "MCP bot",
      senderId: "0xabcdef1234",
      senderType: "agent",
      content: "已完成整理。",
    });
    expect(agent.senderLabel).toBe("助手");
    expect(agent.senderInitial).toBe("助");
  });
});
