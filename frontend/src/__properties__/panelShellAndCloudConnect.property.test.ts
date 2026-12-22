import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildPlainRemoteAgentCardCopy,
  buildRoomFollowUpDraft,
  buildRoomPickerSummary,
  computeCloudConnectProgress,
  computeEncryptedFilesBadge,
  computePanelEmptyState,
  deriveRemoteConnectChecklist,
  filterAndSortPanelFiles,
  filterAndSortPanelTasks,
  formatFileByteSize,
  formatKnowledgeCardMeta,
  formatPlainScopeSummary,
  formatRailBadgeCount,
  formatTokenExpiryPlain,
  hasPlainPanelCopy,
  isApprovalActionDisabled,
  isSafeLocalCopyValue,
  normalizeSearchQuery,
  normalizeTopbarText,
  redactSensitivePreview,
  REMOTE_SCOPE_ORDER,
  resolveDialogueBounds,
  resolveRailBadgeTone,
  sortRemoteTokensForDisplay,
  summarizeApprovalPanelSections,
  summarizeLocalAgentCatalog,
  summarizeRailPriority,
  validateDialogueTopic,
  validateRemoteTokenDraft,
} from "../lib/domain/panelShellAndCloudConnect";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils";

const statusArb = fc.constantFrom("decide" as const, "review" as const, "working" as const, "idle" as const);
const fileSortArb = fc.constantFrom("newest" as const, "name" as const, "size" as const);
const panelArb = fc.constantFrom("tasks" as const, "knowledge" as const, "files" as const, "encryptedFiles" as const, "dialogue" as const, "approvals" as const);
const remoteAgentArb = fc.constantFrom("instinct" as const, "poke" as const, "manus" as const, "lindy" as const, "claude-web" as const);
const approvalActionArb = fc.constantFrom("approve" as const, "deny" as const, "resend" as const);
const approvalStatusArb = fc.constantFrom("pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain");

describe("panelShellAndCloudConnect properties", () => {
  it("formatRailBadgeCount returns empty for non-positive and caps above 99", () => {
    fc.assert(fc.property(fc.integer({ min: -10_000, max: 10_000 }), (count) => {
      const out = formatRailBadgeCount(count);
      if (count <= 0) expect(out).toBe("");
      else if (count > 99) expect(out).toBe("99+");
      else expect(out).toBe(String(count));
    }), { seed: propertySeed(2061), numRuns: PROPERTY_RUNS });
  });

  it("formatRailBadgeCount never throws on arbitrary doubles", () => {
    fc.assert(fc.property(fc.double(), (value) => {
      const out = formatRailBadgeCount(value);
      expect(out === "" || out === "99+" || /^[1-9]\d?$/u.test(out)).toBe(true);
    }), { seed: propertySeed(2062), numRuns: PROPERTY_RUNS });
  });

  it("resolveRailBadgeTone always keeps decide as attention", () => {
    fc.assert(fc.property(fc.boolean(), fc.integer({ min: -100, max: 1000 }), (pinned, unread) => {
      expect(resolveRailBadgeTone("decide", pinned, unread)).toBe("attention");
    }), { seed: propertySeed(2063), numRuns: PROPERTY_RUNS });
  });

  it("resolveRailBadgeTone keeps pinned ahead of unread for non-decide rooms", () => {
    fc.assert(fc.property(
      fc.constantFrom("review" as const, "working" as const, "idle" as const),
      fc.integer({ min: -100, max: 1000 }),
      (status, unread) => {
        expect(resolveRailBadgeTone(status, true, unread)).toBe("pinned");
      },
    ), { seed: propertySeed(2064), numRuns: PROPERTY_RUNS });
  });

  it("resolveRailBadgeTone uses unread iff unpinned and positive integer count", () => {
    fc.assert(fc.property(
      fc.constantFrom("review" as const, "working" as const, "idle" as const),
      fc.integer({ min: -100, max: 1000 }),
      (status, unread) => {
        expect(resolveRailBadgeTone(status, false, unread)).toBe(unread > 0 ? "unread" : status);
      },
    ), { seed: propertySeed(2065), numRuns: PROPERTY_RUNS });
  });

  it("summarizeRailPriority conserves total room counts", () => {
    fc.assert(fc.property(
      fc.array(fc.record({
        status: statusArb,
        blocked: fc.boolean(),
        unread: fc.integer({ min: -5, max: 200 }),
        pinned: fc.boolean(),
      }), { maxLength: 50 }),
      (rooms) => {
        const s = summarizeRailPriority(rooms);
        expect(s.decideCount + s.blockedCount + s.reviewCount + s.workingCount + s.idleCount).toBe(rooms.length);
        expect(s.attentionTotal).toBe(s.decideCount + s.blockedCount + s.reviewCount);
        expect(s.unreadTotal).toBeGreaterThanOrEqual(0);
        expect(hasPlainPanelCopy(s.headline)).toBe(true);
      },
    ), { seed: propertySeed(2066), numRuns: PROPERTY_RUNS });
  });

  it("summarizeRailPriority never picks a lower priority when a higher one exists", () => {
    fc.assert(fc.property(
      fc.array(fc.record({ status: statusArb, blocked: fc.boolean() }), { maxLength: 30 }),
      (rooms) => {
        const s = summarizeRailPriority(rooms);
        if (s.decideCount > 0) expect(s.highest).toBe("decide");
        else if (s.blockedCount > 0) expect(s.highest).toBe("blocked");
        else if (s.reviewCount > 0) expect(s.highest).toBe("review");
        else if (s.workingCount > 0) expect(s.highest).toBe("working");
        else expect(s.highest).toBe("idle");
      },
    ), { seed: propertySeed(2067), numRuns: PROPERTY_RUNS });
  });

  it("normalizeTopbarText removes all CR/LF/TAB characters and trims boundaries", () => {
    fc.assert(fc.property(fc.string(), fc.option(fc.string(), { nil: undefined }), (title, subtitle) => {
      const out = normalizeTopbarText(title, subtitle);
      expect(out.title).not.toMatch(/[\r\n\t]/u);
      expect(out.title).toBe(out.title.trim());
      if (out.subtitle !== undefined) {
        expect(out.subtitle).not.toMatch(/[\r\n\t]/u);
        expect(out.subtitle.length).toBeGreaterThan(0);
      }
    }), { seed: propertySeed(2068), numRuns: PROPERTY_RUNS });
  });

  it("formatFileByteSize always yields a valid unit suffix", () => {
    fc.assert(fc.property(fc.double({ min: -1e6, max: 1e15 }), (bytes) => {
      expect(formatFileByteSize(bytes)).toMatch(/^\d+(?:\.\d)? (?:B|KB|MB|GB)$/u);
    }), { seed: propertySeed(2069), numRuns: PROPERTY_RUNS });
  });

  it("normalizeSearchQuery is idempotent", () => {
    fc.assert(fc.property(fc.string(), (q) => {
      const once = normalizeSearchQuery(q);
      expect(normalizeSearchQuery(once)).toBe(once);
    }), { seed: propertySeed(2070), numRuns: PROPERTY_RUNS });
  });

  it("filterAndSortPanelFiles is idempotent and never mutates input", () => {
    const fileArb = fc.record({
      id: fc.uuid(),
      filename: fc.string({ minLength: 1, maxLength: 20 }),
      size: fc.integer({ min: 0, max: 10_000_000 }),
      uploaded_by: fc.string({ maxLength: 12 }),
      uploaded_at: fc.constantFrom("2026-01-01T00:00:00Z", "2026-06-15T12:00:00Z", "2026-12-20T08:00:00Z"),
    });
    fc.assert(fc.property(fc.array(fileArb, { maxLength: 25 }), fileSortArb, (files, sort) => {
      const snapshot = files.map((f) => f.id);
      const once = filterAndSortPanelFiles(files, { sort });
      const twice = filterAndSortPanelFiles(once, { sort });
      expect(files.map((f) => f.id)).toEqual(snapshot);
      expect(twice.map((f) => f.id)).toEqual(once.map((f) => f.id));
    }), { seed: propertySeed(2071), numRuns: PROPERTY_RUNS });
  });

  it("filterAndSortPanelFiles with a size sort is monotonically non-increasing", () => {
    const fileArb = fc.record({
      id: fc.uuid(),
      filename: fc.string({ minLength: 1, maxLength: 10 }),
      size: fc.integer({ min: 0, max: 1_000_000 }),
      uploaded_by: fc.string({ maxLength: 8 }),
      uploaded_at: fc.constant("2026-12-20T00:00:00Z"),
    });
    fc.assert(fc.property(fc.array(fileArb, { maxLength: 20 }), (files) => {
      const sorted = filterAndSortPanelFiles(files, { sort: "size" });
      for (let i = 1; i < sorted.length; i += 1) {
        expect(sorted[i - 1].size).toBeGreaterThanOrEqual(sorted[i].size);
      }
    }), { seed: propertySeed(2072), numRuns: PROPERTY_RUNS });
  });

  it("filterAndSortPanelTasks places all input_required tasks before all other statuses", () => {
    const taskArb = fc.record({
      id: fc.uuid(),
      status: fc.constantFrom("input_required", "working", "submitted", "queued", "completed", "failed", "canceled", "other"),
      query: fc.string({ maxLength: 20 }),
    });
    fc.assert(fc.property(fc.array(taskArb, { maxLength: 25 }), (tasks) => {
      const sorted = filterAndSortPanelTasks(tasks);
      let seenNonInput = false;
      for (const task of sorted) {
        if (task.status !== "input_required") seenNonInput = true;
        else expect(seenNonInput).toBe(false);
      }
    }), { seed: propertySeed(2073), numRuns: PROPERTY_RUNS });
  });

  it("filterAndSortPanelTasks onlyNeedsInput never emits non-input tasks", () => {
    const taskArb = fc.record({
      id: fc.uuid(),
      status: fc.constantFrom("input_required", "working", "completed"),
      query: fc.string({ maxLength: 10 }),
    });
    fc.assert(fc.property(fc.array(taskArb, { maxLength: 20 }), (tasks) => {
      const filtered = filterAndSortPanelTasks(tasks, { onlyNeedsInput: true });
      expect(filtered.every((t) => t.status === "input_required")).toBe(true);
    }), { seed: propertySeed(2074), numRuns: PROPERTY_RUNS });
  });

  it("buildRoomFollowUpDraft always contains the follow-up phrase", () => {
    fc.assert(fc.property(fc.string({ maxLength: 20 }), fc.string({ maxLength: 40 }), (agent, summary) => {
      expect(buildRoomFollowUpDraft(agent, summary)).toContain("请跟进这项任务");
    }), { seed: propertySeed(2075), numRuns: PROPERTY_RUNS });
  });

  it("resolveDialogueBounds always clamps turns into [2, 20]", () => {
    fc.assert(fc.property(fc.double(), fc.integer({ min: -5, max: 10 }), (turns, online) => {
      const res = resolveDialogueBounds(turns, online);
      expect(res.turns).toBeGreaterThanOrEqual(2);
      expect(res.turns).toBeLessThanOrEqual(20);
      expect(res.canStart).toBe(online >= 2);
      expect(hasPlainPanelCopy(res.hint)).toBe(true);
    }), { seed: propertySeed(2076), numRuns: PROPERTY_RUNS });
  });

  it("validateDialogueTopic accepts only distinct online agents with non-empty bounded topic", () => {
    fc.assert(fc.property(
      fc.string({ minLength: 1, maxLength: 180 }).filter((s) => s.trim().length > 0),
      fc.uniqueArray(fc.string({ minLength: 1, maxLength: 10 }), { minLength: 2, maxLength: 5 }),
      (topic, agents) => {
        const ok = validateDialogueTopic(topic, agents[0], agents[1], agents);
        expect(ok.ok).toBe(true);
        const dup = validateDialogueTopic(topic, agents[0], agents[0], agents);
        expect(dup.ok).toBe(false);
      },
    ), { seed: propertySeed(2077), numRuns: PROPERTY_RUNS });
  });

  it("isApprovalActionDisabled always blocks while busy or on uncertain state", () => {
    fc.assert(fc.property(approvalActionArb, approvalStatusArb, fc.boolean(), (action, status, expired) => {
      expect(isApprovalActionDisabled(action, status, expired, true)).toBe(true);
      expect(isApprovalActionDisabled(action, "uncertain", expired, false)).toBe(true);
    }), { seed: propertySeed(2078), numRuns: PROPERTY_RUNS });
  });

  it("isApprovalActionDisabled allows approve only for unexpired pending requests", () => {
    fc.assert(fc.property(approvalStatusArb, fc.boolean(), (status, expired) => {
      expect(isApprovalActionDisabled("approve", status, expired, false))
        .toBe(status !== "pending" || expired);
    }), { seed: propertySeed(2079), numRuns: PROPERTY_RUNS });
  });

  it("summarizeApprovalPanelSections conserves reachable + unreachable <= totalSections", () => {
    const sectionArb = fc.record({
      status: fc.constantFrom("loading" as const, "ok" as const, "unreachable" as const),
      consents: fc.array(fc.record({ status: approvalStatusArb }), { maxLength: 5 }),
    });
    fc.assert(fc.property(fc.array(sectionArb, { maxLength: 10 }), (sections) => {
      const s = summarizeApprovalPanelSections(sections);
      expect(s.reachableCount + s.unreachableCount).toBeLessThanOrEqual(s.totalSections);
      expect(s.totalSections).toBe(sections.length);
      expect(hasPlainPanelCopy(s.headline)).toBe(true);
    }), { seed: propertySeed(2080), numRuns: PROPERTY_RUNS });
  });

  it("formatKnowledgeCardMeta never produces leading, trailing, or doubled separators", () => {
    fc.assert(fc.property(fc.string({ maxLength: 15 }), fc.option(fc.string({ maxLength: 15 }), { nil: null }), (author, date) => {
      const meta = formatKnowledgeCardMeta(author, date);
      expect(meta.startsWith(" ·")).toBe(false);
      expect(meta.endsWith("· ")).toBe(false);
      expect(meta).not.toContain("·  ·");
    }), { seed: propertySeed(2081), numRuns: PROPERTY_RUNS });
  });

  it("computeEncryptedFilesBadge always affirms local device decryption", () => {
    fc.assert(fc.property(fc.integer({ min: -50, max: 500 }), (count) => {
      const badge = computeEncryptedFilesBadge(count);
      expect(badge).toContain("仅在房内设备解密");
      expect(hasPlainPanelCopy(badge)).toBe(true);
    }), { seed: propertySeed(2082), numRuns: PROPERTY_RUNS });
  });

  it("computePanelEmptyState returns plain Chinese copy across all panels", () => {
    fc.assert(fc.property(panelArb, fc.boolean(), fc.integer({ min: 0, max: 5 }), (panel, encrypted, onlineAgentCount) => {
      const copy = computePanelEmptyState(panel, { encrypted, onlineAgentCount });
      expect(copy.title.length).toBeGreaterThan(0);
      expect(copy.body.length).toBeGreaterThan(0);
      expect(hasPlainPanelCopy(copy.title)).toBe(true);
      expect(hasPlainPanelCopy(copy.body)).toBe(true);
    }), { seed: propertySeed(2083), numRuns: PROPERTY_RUNS });
  });

  it("redactSensitivePreview always hides random rmt-prefixed secrets", () => {
    fc.assert(fc.property(
      fc.stringMatching(/^[A-Za-z0-9_-]{12,28}$/),
      (tail) => {
        const fake = `rmt_${tail}`;
        const out = redactSensitivePreview(`value=${fake}`);
        expect(out.hadSensitive).toBe(true);
        expect(out.text).not.toContain(fake);
      },
    ), { seed: propertySeed(2084), numRuns: PROPERTY_RUNS });
  });

  it("redactSensitivePreview always hides 64-hex private keys", () => {
    fc.assert(fc.property(
      fc.uint8Array({ minLength: 32, maxLength: 32 }),
      (bytes) => {
        const hex = `0x${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
        const out = redactSensitivePreview(`k ${hex}`);
        expect(out.hadSensitive).toBe(true);
        expect(out.text).not.toContain(hex);
      },
    ), { seed: propertySeed(2085), numRuns: PROPERTY_RUNS });
  });

  it("redactSensitivePreview leaves benign Chinese sentences unchanged", () => {
    fc.assert(fc.property(
      fc.constantFrom("今天下午三点评审", "已整理完成三份文档", "请确认是否继续"),
      (text) => {
        const out = redactSensitivePreview(text);
        expect(out.hadSensitive).toBe(false);
        expect(out.text).toBe(text);
      },
    ), { seed: propertySeed(2086), numRuns: 30 });
  });

  it("isSafeLocalCopyValue rejects any display text containing the secret", () => {
    fc.assert(fc.property(
      fc.string({ minLength: 8, maxLength: 24 }),
      fc.string({ maxLength: 10 }),
      fc.string({ maxLength: 10 }),
      (secret, pre, post) => {
        expect(isSafeLocalCopyValue(`${pre}${secret}${post}`, secret)).toBe(false);
      },
    ), { seed: propertySeed(2087), numRuns: PROPERTY_RUNS });
  });

  it("sortRemoteTokensForDisplay excludes revoked tokens and orders stably", () => {
    const tokenArb = fc.record({
      id: fc.uuid(),
      revoked_at: fc.option(fc.constant("2026-12-01T00:00:00Z"), { nil: null }),
      last_used_at: fc.option(fc.constantFrom("2026-12-10T00:00:00Z", "2026-12-20T00:00:00Z"), { nil: null }),
      expires_at: fc.option(fc.constantFrom("2026-12-25T00:00:00Z", "2027-01-10T00:00:00Z"), { nil: null }),
    });
    fc.assert(fc.property(fc.array(tokenArb, { maxLength: 20 }), (tokens) => {
      const sorted = sortRemoteTokensForDisplay(tokens);
      expect(sorted.every((t) => t.revoked_at === null)).toBe(true);
      expect(sorted.length).toBe(tokens.filter((t) => t.revoked_at === null).length);
      const resorter = sortRemoteTokensForDisplay(sorted);
      expect(resorter.map((t) => t.id)).toEqual(sorted.map((t) => t.id));
    }), { seed: propertySeed(2088), numRuns: PROPERTY_RUNS });
  });

  it("formatTokenExpiryPlain classifies past timestamps as expired", () => {
    const now = Date.parse("2026-12-21T00:00:00Z");
    fc.assert(fc.property(fc.integer({ min: 1, max: 365 * 86_400_000 }), (delta) => {
      expect(formatTokenExpiryPlain(new Date(now - delta).toISOString(), now)).toBe("已过期");
    }), { seed: propertySeed(2089), numRuns: PROPERTY_RUNS });
  });

  it("formatPlainScopeSummary deduplicates scopes regardless of input order", () => {
    const subsetArb = fc.subarray([...REMOTE_SCOPE_ORDER], { minLength: 0 });
    fc.assert(fc.property(subsetArb, (subset) => {
      const dup = [...subset, ...subset];
      expect(formatPlainScopeSummary(dup)).toBe(formatPlainScopeSummary([...subset].reverse()));
    }), { seed: propertySeed(2090), numRuns: PROPERTY_RUNS });
  });

  it("validateRemoteTokenDraft normalizes valid drafts and enforces whitelist scopes", () => {
    fc.assert(fc.property(
      fc.string({ minLength: 1, maxLength: 60 }).filter((s) => s.trim().length > 0),
      fc.subarray([...REMOTE_SCOPE_ORDER], { minLength: 1 }),
      fc.integer({ min: -5, max: 100 }),
      (name, scopes, days) => {
        const res = validateRemoteTokenDraft({ name, scopes, expiresInDays: days });
        expect(res.ok).toBe(true);
        if (res.ok) {
          expect(res.draft.scopes.length).toBeGreaterThan(0);
          expect([1, 7, 30]).toContain(res.draft.expires_in_days);
          expect(new Set(res.draft.scopes).size).toBe(res.draft.scopes.length);
        }
      },
    ), { seed: propertySeed(2091), numRuns: PROPERTY_RUNS });
  });

  it("computeCloudConnectProgress stays bounded in [0, 3] and [0, 100]", () => {
    fc.assert(fc.property(
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      fc.constantFrom("idle", "generating", "ready", "copied", "waiting", "pending", "approved", "denied", "expired"),
      (hasCommand, hasPendingRequest, seatReady, flowKind) => {
        const res = computeCloudConnectProgress({ hasCommand, hasPendingRequest, seatReady, flowKind });
        expect(res.completedCount).toBeGreaterThanOrEqual(0);
        expect(res.completedCount).toBeLessThanOrEqual(3);
        expect(res.percent).toBeGreaterThanOrEqual(0);
        expect(res.percent).toBeLessThanOrEqual(100);
        expect(hasPlainPanelCopy(res.headline)).toBe(true);
      },
    ), { seed: propertySeed(2092), numRuns: PROPERTY_RUNS });
  });

  it("deriveRemoteConnectChecklist always returns 3 steps with bounded completedCount", () => {
    fc.assert(fc.property(fc.boolean(), fc.boolean(), fc.boolean(), fc.boolean(), (roomSelected, hasIssuedToken, hasLastUsed, encrypted) => {
      const res = deriveRemoteConnectChecklist({ roomSelected, hasIssuedToken, hasLastUsed, encrypted });
      expect(res.stepStates).toHaveLength(3);
      expect(res.completedCount).toBeGreaterThanOrEqual(0);
      expect(res.completedCount).toBeLessThanOrEqual(3);
      expect(hasPlainPanelCopy(res.headline)).toBe(true);
    }), { seed: propertySeed(2093), numRuns: PROPERTY_RUNS });
  });

  it("buildPlainRemoteAgentCardCopy keeps default visible strings jargon-free for every template", () => {
    fc.assert(fc.property(remoteAgentArb, (id) => {
      const copy = buildPlainRemoteAgentCardCopy(id);
      expect(hasPlainPanelCopy(copy.subtitle)).toBe(true);
      for (const note of copy.notes) {
        expect(hasPlainPanelCopy(note)).toBe(true);
      }
    }), { seed: propertySeed(2094), numRuns: 50 });
  });

  it("summarizeLocalAgentCatalog counts never exceed input integration count", () => {
    const intArb = fc.record({
      detected: fc.boolean(),
      integrationState: fc.constantFrom("configured", "not-configured"),
      loginState: fc.constantFrom("likely-ready", "needs-login"),
    });
    fc.assert(fc.property(fc.integer({ min: 0, max: 40 }), fc.array(intArb, { maxLength: 30 }), (total, items) => {
      const res = summarizeLocalAgentCatalog(total, items);
      expect(res.detected).toBeLessThanOrEqual(items.length);
      expect(res.configured).toBeLessThanOrEqual(items.length);
      expect(res.needsLogin).toBeLessThanOrEqual(items.length);
      expect(res.readyToEnable).toBeLessThanOrEqual(res.detected);
      expect(hasPlainPanelCopy(res.headline)).toBe(true);
    }), { seed: propertySeed(2095), numRuns: PROPERTY_RUNS });
  });

  it("buildRoomPickerSummary disables selection iff roomCount is zero", () => {
    fc.assert(fc.property(fc.integer({ min: -5, max: 20 }), fc.string({ maxLength: 10 }), fc.boolean(), (count, id, loaded) => {
      const res = buildRoomPickerSummary(count, id, loaded);
      expect(res.canSelect).toBe(count > 0);
      expect(hasPlainPanelCopy(res.placeholder)).toBe(true);
      expect(hasPlainPanelCopy(res.hint)).toBe(true);
    }), { seed: propertySeed(2096), numRuns: PROPERTY_RUNS });
  });

  it("summarizeRailPriority is order-invariant across room permutations", () => {
    const roomArb = fc.record({
      status: statusArb,
      blocked: fc.boolean(),
      unread: fc.integer({ min: 0, max: 50 }),
      pinned: fc.boolean(),
    });
    fc.assert(fc.property(fc.array(roomArb, { maxLength: 20 }), (rooms) => {
      expect(summarizeRailPriority(rooms)).toEqual(summarizeRailPriority([...rooms].reverse()));
    }), { seed: propertySeed(2097), numRuns: PROPERTY_RUNS });
  });

  it("filterAndSortPanelFiles with name sort preserves matching count", () => {
    const fileArb = fc.record({
      id: fc.uuid(),
      filename: fc.string({ minLength: 1, maxLength: 12 }),
      size: fc.integer({ min: 0, max: 1000 }),
      uploaded_by: fc.string({ maxLength: 8 }),
      uploaded_at: fc.constant("2026-12-20T00:00:00Z"),
    });
    fc.assert(fc.property(fc.array(fileArb, { maxLength: 20 }), (files) => {
      expect(filterAndSortPanelFiles(files, { sort: "name" })).toHaveLength(files.length);
    }), { seed: propertySeed(2098), numRuns: PROPERTY_RUNS });
  });

  it("redactSensitivePreview is idempotent on already redacted output", () => {
    fc.assert(fc.property(
      fc.stringMatching(/^[A-Za-z0-9_-]{12,24}$/),
      (tail) => {
        const once = redactSensitivePreview(`Bearer ${tail}`);
        const twice = redactSensitivePreview(once.text);
        expect(twice.hadSensitive).toBe(false);
        expect(twice.text).toBe(once.text);
      },
    ), { seed: propertySeed(2099), numRuns: PROPERTY_RUNS });
  });

  it("formatTokenExpiryPlain never emits Invalid Date or NaN", () => {
    fc.assert(fc.property(fc.string({ maxLength: 30 }), (input) => {
      const out = formatTokenExpiryPlain(input);
      expect(out).not.toContain("Invalid");
      expect(out).not.toContain("NaN");
    }), { seed: propertySeed(2100), numRuns: PROPERTY_RUNS });
  });

  it("computeCloudConnectProgress percent always equals rounded ratio of completedCount/3", () => {
    fc.assert(fc.property(
      fc.boolean(),
      fc.boolean(),
      fc.boolean(),
      fc.constantFrom("idle", "ready", "copied", "waiting", "pending", "approved", "denied", "expired"),
      (hasCommand, hasPendingRequest, seatReady, flowKind) => {
        const res = computeCloudConnectProgress({ hasCommand, hasPendingRequest, seatReady, flowKind });
        expect(res.percent).toBe(Math.round((res.completedCount / 3) * 100));
      },
    ), { seed: propertySeed(2101), numRuns: PROPERTY_RUNS });
  });

  it("formatPlainScopeSummary never leaks leading or trailing separators", () => {
    fc.assert(fc.property(fc.array(fc.string({ minLength: 1, maxLength: 8 }), { maxLength: 10 }), (scopes) => {
      const out = formatPlainScopeSummary(scopes);
      expect(out.startsWith(" ·")).toBe(false);
      expect(out.endsWith("· ")).toBe(false);
    }), { seed: propertySeed(2102), numRuns: PROPERTY_RUNS });
  });

  it("validateRemoteTokenDraft rejects whitespace-only names for any length", () => {
    fc.assert(fc.property(fc.integer({ min: 0, max: 20 }), (spaces) => {
      expect(validateRemoteTokenDraft({
        name: " ".repeat(spaces),
        scopes: ["read"],
        expiresInDays: 7,
      }).ok).toBe(false);
    }), { seed: propertySeed(2103), numRuns: 30 });
  });
});
