import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildRoomSearchEmptyState,
  buildShortcutFilterEmptyState,
  clampCountBadge,
  clampInviteMaxUses,
  filterAndRankRooms,
  isSafePlainUiCopy,
  isUnsafeObjectKey,
  normalizePairingSteps,
  normalizePairingUrl,
  normalizeSearchText,
  plainAttentionLabel,
  plainCapabilityLabel,
  plainEncryptionLockStatus,
  plainHouseRuleDecision,
  plainPermissionErrorMessage,
  plainRevocationPhaseLabel,
  plainRoleLabel,
  plainRoleReversibility,
  resolveAssistantBrandPresentation,
  sanitizeCommandDisplay,
  splitSafeHighlightSegments,
  stripControlAndZeroWidth,
  summarizeHouseRulesPlain,
  summarizeInviteUrlPlain,
  summarizeSeatCounts,
  tokenizeSearchQuery,
  truncatePlainText,
} from "./shellPanelsAndPermissionsUx";

const SEED = 20261221;
const RUNS = 80;

const protoKeyArb = fc.constantFrom("__proto__", "constructor", "prototype", "toString", "valueOf", "hasOwnProperty");
const safeKeyArb = fc.constantFrom("gmail.send", "calendar.free_busy", "email.receipt", "task.run", "files.read", "files.write");
const roleArb = fc.constantFrom("owner", "member", "viewer", "__proto__", "constructor", "guest");
const decisionArb = fc.constantFrom("ask", "cannot", "allow", "unknown");
const unsafeSchemeArb = fc.constantFrom("javascript:alert(1)", "data:text/html,hi", "vbscript:x", "ftp://host/path");
const ethAddrArb = fc
  .array(fc.constantFrom(..."0123456789abcdef"), { minLength: 40, maxLength: 40 })
  .map((chars) => `0x${chars.join("")}`);

const CONTROL_CHAR_RE = /[\u0000-\u001F\u007F]/u;
const ZERO_WIDTH_RE = /[\u200B-\u200D\uFEFF]/u;

describe("shellPanelsAndPermissionsUx property tests (fixed seed)", () => {
  it("normalizeSearchText is idempotent", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        const once = normalizeSearchText(s);
        expect(normalizeSearchText(once)).toBe(once);
      }),
      { seed: SEED, numRuns: RUNS },
    );
  });

  it("normalizeSearchText removes control and zero-width characters", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        const out = normalizeSearchText(s);
        expect(CONTROL_CHAR_RE.test(out)).toBe(false);
        expect(ZERO_WIDTH_RE.test(out)).toBe(false);
      }),
      { seed: SEED + 1, numRuns: RUNS },
    );
  });

  it("normalizeSearchText is always trimmed and lowercase", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        const out = normalizeSearchText(s);
        expect(out).toBe(out.trim());
        expect(out).toBe(out.toLowerCase());
      }),
      { seed: SEED + 2, numRuns: RUNS },
    );
  });

  it("stripControlAndZeroWidth removes zero-width chars", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        expect(ZERO_WIDTH_RE.test(stripControlAndZeroWidth(s))).toBe(false);
      }),
      { seed: SEED + 3, numRuns: RUNS },
    );
  });

  it("tokenizeSearchQuery produces at most 12 unique non-empty tokens", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 200 }), (s) => {
        const tokens = tokenizeSearchQuery(s);
        expect(tokens.length).toBeLessThanOrEqual(12);
        expect(new Set(tokens).size).toBe(tokens.length);
        for (const token of tokens) {
          expect(token.length).toBeGreaterThan(0);
        }
      }),
      { seed: SEED + 4, numRuns: RUNS },
    );
  });

  it("truncatePlainText respects max char bound", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 200 }), fc.integer({ min: 1, max: 60 }), (s, max) => {
        const out = truncatePlainText(s, max);
        expect(Array.from(out).length).toBeLessThanOrEqual(max);
      }),
      { seed: SEED + 5, numRuns: RUNS },
    );
  });

  it("splitSafeHighlightSegments preserves exact input string round-trip", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 100 }), fc.string({ maxLength: 40 }), (text, query) => {
        const segments = splitSafeHighlightSegments(text, query);
        expect(segments.map((seg) => seg.text).join("")).toBe(text);
      }),
      { seed: SEED + 6, numRuns: RUNS },
    );
  });

  it("splitSafeHighlightSegments never emits empty segments", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 100 }), fc.string({ maxLength: 40 }), (text, query) => {
        for (const seg of splitSafeHighlightSegments(text, query)) {
          expect(seg.text.length).toBeGreaterThan(0);
        }
      }),
      { seed: SEED + 7, numRuns: RUNS },
    );
  });

  it("splitSafeHighlightSegments returns matched=false for empty query", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 1, maxLength: 60 }), (text) => {
        const segments = splitSafeHighlightSegments(text, "   \t  ");
        expect(segments.every((seg) => !seg.matched)).toBe(true);
      }),
      { seed: SEED + 8, numRuns: RUNS },
    );
  });

  it("buildRoomSearchEmptyState bounds queryPreview and never leaks control chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 150 }), fc.boolean(), (query, hasRooms) => {
        const state = buildRoomSearchEmptyState(query, hasRooms);
        expect(Array.from(state.queryPreview).length).toBeLessThanOrEqual(40);
        expect(CONTROL_CHAR_RE.test(state.title)).toBe(false);
        expect(state.actionLabel.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 9, numRuns: RUNS },
    );
  });

  it("buildShortcutFilterEmptyState always returns non-empty plain copy", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 100 }), (query) => {
        const state = buildShortcutFilterEmptyState(query);
        expect(state.title.length).toBeGreaterThan(0);
        expect(state.hint.length).toBeGreaterThan(0);
        expect(state.actionLabel.length).toBeGreaterThan(0);
      }),
      { seed: SEED + 10, numRuns: RUNS },
    );
  });

  it("filterAndRankRooms returns a subset with no duplicates", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.integer(), name: fc.string({ maxLength: 30 }) }), { maxLength: 25 }),
        fc.string({ maxLength: 20 }),
        (rows, query) => {
          const indexed = rows.map((r, i) => ({ ...r, idx: i }));
          const out = filterAndRankRooms(indexed, query, (r) => [r.name]);
          expect(out.length).toBeLessThanOrEqual(indexed.length);
          expect(new Set(out.map((r) => r.idx)).size).toBe(out.length);
          for (const item of out) {
            expect(indexed.some((orig) => orig.idx === item.idx)).toBe(true);
          }
        },
      ),
      { seed: SEED + 11, numRuns: RUNS },
    );
  });

  it("filterAndRankRooms preserves all items when query is empty", () => {
    fc.assert(
      fc.property(fc.array(fc.string({ maxLength: 20 }), { maxLength: 20 }), (items) => {
        expect(filterAndRankRooms(items, "", (x) => [x])).toEqual(items);
      }),
      { seed: SEED + 12, numRuns: RUNS },
    );
  });

  it("filterAndRankRooms keeps original order for identical items", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 15 }), fc.string({ minLength: 1, maxLength: 8 }), (count, word) => {
        const items = Array.from({ length: count }, (_, i) => ({ i, name: word }));
        const out = filterAndRankRooms(items, word, (x) => [x.name]);
        expect(out.map((x) => x.i)).toEqual(items.map((x) => x.i));
      }),
      { seed: SEED + 13, numRuns: RUNS },
    );
  });

  it("clampCountBadge produces empty string for non-positive integers", () => {
    fc.assert(
      fc.property(fc.integer({ min: -10000, max: 0 }), (n) => {
        expect(clampCountBadge(n)).toBe("");
      }),
      { seed: SEED + 14, numRuns: RUNS },
    );
  });

  it("clampCountBadge formats 1..99 verbatim and >99 as 99+", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 10000 }), (n) => {
        const badge = clampCountBadge(n);
        if (n <= 99) expect(badge).toBe(String(n));
        else expect(badge).toBe("99+");
      }),
      { seed: SEED + 15, numRuns: RUNS },
    );
  });

  it("clampCountBadge numeric interpretation is monotonic", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 500 }), fc.integer({ min: 1, max: 500 }), (a, b) => {
        const lo = Math.min(a, b);
        const hi = Math.max(a, b);
        const val = (s: string) => (s === "99+" ? 100 : Number(s || 0));
        expect(val(clampCountBadge(lo))).toBeLessThanOrEqual(val(clampCountBadge(hi)));
      }),
      { seed: SEED + 16, numRuns: RUNS },
    );
  });

  it("plainAttentionLabel never returns empty string", () => {
    fc.assert(
      fc.property(fc.constantFrom("decide", "blocked", "review", "working", "idle", "other"), fc.integer({ min: -5, max: 200 }), (kind, count) => {
        const label = plainAttentionLabel(kind, count);
        expect(label.length).toBeGreaterThan(0);
        expect(isSafePlainUiCopy(label)).toBe(true);
      }),
      { seed: SEED + 17, numRuns: RUNS },
    );
  });

  it("isUnsafeObjectKey always blocks prototype keys", () => {
    fc.assert(
      fc.property(protoKeyArb, (key) => {
        expect(isUnsafeObjectKey(key)).toBe(true);
        expect(isUnsafeObjectKey(`  ${key.toUpperCase()}  `)).toBe(true);
      }),
      { seed: SEED + 18, numRuns: RUNS },
    );
  });

  it("clampInviteMaxUses always returns integer in [1, 32]", () => {
    fc.assert(
      fc.property(fc.double({ min: -1000, max: 1000 }), (n) => {
        const out = clampInviteMaxUses(n);
        expect(Number.isInteger(out)).toBe(true);
        expect(out).toBeGreaterThanOrEqual(1);
        expect(out).toBeLessThanOrEqual(32);
      }),
      { seed: SEED + 19, numRuns: RUNS },
    );
  });

  it("clampInviteMaxUses is idempotent and monotonic", () => {
    fc.assert(
      fc.property(fc.integer({ min: -100, max: 100 }), fc.integer({ min: -100, max: 100 }), (a, b) => {
        const ca = clampInviteMaxUses(a);
        const cb = clampInviteMaxUses(b);
        expect(clampInviteMaxUses(ca)).toBe(ca);
        if (a <= b) expect(ca).toBeLessThanOrEqual(cb);
      }),
      { seed: SEED + 20, numRuns: RUNS },
    );
  });

  it("plainRoleLabel always returns plain Chinese label without jargon", () => {
    fc.assert(
      fc.property(fc.oneof(roleArb, fc.string({ maxLength: 20 })), (role) => {
        const label = plainRoleLabel(role);
        expect(["管理员", "成员", "观察者"]).toContain(label);
        expect(isSafePlainUiCopy(label)).toBe(true);
      }),
      { seed: SEED + 21, numRuns: RUNS },
    );
  });

  it("plainRoleReversibility always returns safe copy", () => {
    fc.assert(
      fc.property(fc.oneof(roleArb, fc.string({ maxLength: 20 })), (role) => {
        const info = plainRoleReversibility(role);
        expect(info.reversible).toBe(true);
        expect(isSafePlainUiCopy(`${info.label} ${info.badge} ${info.hint}`)).toBe(true);
      }),
      { seed: SEED + 22, numRuns: RUNS },
    );
  });

  it("plainHouseRuleDecision is total over arbitrary inputs", () => {
    fc.assert(
      fc.property(fc.oneof(decisionArb, fc.string({ maxLength: 20 })), (decision) => {
        const info = plainHouseRuleDecision(decision);
        expect(["ask", "cannot"]).toContain(info.decision);
        expect(["confirm", "block"]).toContain(info.riskLevel);
        expect(isSafePlainUiCopy(`${info.label} ${info.hint}`)).toBe(true);
      }),
      { seed: SEED + 23, numRuns: RUNS },
    );
  });

  it("plainCapabilityLabel always returns plain copy", () => {
    fc.assert(
      fc.property(fc.oneof(safeKeyArb, protoKeyArb, fc.string({ maxLength: 30 })), (key) => {
        const label = plainCapabilityLabel(key);
        expect(label.length).toBeGreaterThan(0);
        expect(isSafePlainUiCopy(label)).toBe(true);
      }),
      { seed: SEED + 24, numRuns: RUNS },
    );
  });

  it("summarizeHouseRulesPlain keeps counts consistent and excludes prototype keys", () => {
    fc.assert(
      fc.property(
        fc.array(fc.tuple(fc.oneof(safeKeyArb, protoKeyArb), decisionArb), { maxLength: 20 }),
        fc.array(fc.string({ maxLength: 30 }), { maxLength: 10 }),
        (entries, notes) => {
          const scopes = Object.create(null) as Record<string, unknown>;
          for (const [k, v] of entries) scopes[k] = v;
          const summary = summarizeHouseRulesPlain({ scopes, notes });
          expect(summary.totalCount).toBe(summary.confirmCount + summary.blockCount);
          expect(summary.items.length).toBe(summary.totalCount);
          for (const item of summary.items) {
            expect(isUnsafeObjectKey(item.rawKey)).toBe(false);
            expect(isSafePlainUiCopy(item.plainLabel)).toBe(true);
          }
          expect(isSafePlainUiCopy(summary.headline)).toBe(true);
        },
      ),
      { seed: SEED + 25, numRuns: RUNS },
    );
  });

  it("summarizeInviteUrlPlain keeps tail <= 4 and accepts only http/https", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_-]{1,24}$/), (token) => {
        const res = summarizeInviteUrlPlain(`https://parlor.example/rooms/r1?invite=${token}`);
        expect(res.safe).toBe(true);
        expect(res.tail.length).toBeLessThanOrEqual(4);
        if (token.length > 8) {
          expect(res.summary).not.toContain(token);
        }
      }),
      { seed: SEED + 26, numRuns: RUNS },
    );
  });

  it("summarizeInviteUrlPlain rejects non-http(s) protocols", () => {
    fc.assert(
      fc.property(unsafeSchemeArb, (url) => {
        expect(summarizeInviteUrlPlain(url).safe).toBe(false);
      }),
      { seed: SEED + 27, numRuns: RUNS },
    );
  });

  it("summarizeSeatCounts invariants hold for arbitrary member lists", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            user_type: fc.constantFrom("human", "agent", "assistant", undefined),
            role: fc.constantFrom("owner", "member", "viewer"),
            xmtp_address: fc.oneof(ethAddrArb, fc.constant(null), fc.constant("bad")),
          }),
          { maxLength: 30 },
        ),
        (members) => {
          const counts = summarizeSeatCounts(members);
          expect(counts.totalCount).toBe(counts.humanCount + counts.assistantCount);
          expect(counts.totalCount).toBe(counts.verifiedLockCount + counts.pendingLockCount);
          expect(counts.ownerCount).toBeLessThanOrEqual(counts.totalCount);
        },
      ),
      { seed: SEED + 28, numRuns: RUNS },
    );
  });

  it("plainEncryptionLockStatus never leaks 0x or engineering jargon", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.option(ethAddrArb, { nil: null }), fc.option(ethAddrArb, { nil: null }), (isEncrypted, boundAddress, unlockedAddress) => {
        const vm = plainEncryptionLockStatus({ isEncrypted, boundAddress, unlockedAddress });
        expect(["unencrypted", "verified", "needs-rebind", "missing"]).toContain(vm.state);
        expect(isSafePlainUiCopy(`${vm.badge} ${vm.title} ${vm.summary}`)).toBe(true);
        expect(`${vm.title} ${vm.summary}`).not.toContain("0x");
      }),
      { seed: SEED + 29, numRuns: RUNS },
    );
  });

  it("plainRevocationPhaseLabel always returns non-empty plain copy", () => {
    fc.assert(
      fc.property(fc.oneof(fc.constantFrom("sync", "remove", "verify", "confirm", "notify"), fc.string({ maxLength: 20 })), (phase) => {
        const label = plainRevocationPhaseLabel(phase);
        expect(label.length).toBeGreaterThan(0);
        expect(isSafePlainUiCopy(label)).toBe(true);
      }),
      { seed: SEED + 30, numRuns: RUNS },
    );
  });

  it("plainPermissionErrorMessage always returns calm non-empty string", () => {
    fc.assert(
      fc.property(fc.option(fc.integer({ min: 100, max: 599 }), { nil: null }), fc.string({ maxLength: 60 }), (status, fallback) => {
        const msg = plainPermissionErrorMessage(status, fallback);
        expect(msg.length).toBeGreaterThan(0);
        expect(CONTROL_CHAR_RE.test(msg)).toBe(false);
      }),
      { seed: SEED + 31, numRuns: RUNS },
    );
  });

  it("sanitizeCommandDisplay always redacts invite query parameter values", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_-]{6,24}$/), (secret) => {
        const res = sanitizeCommandDisplay(`curl https://example.com/r?invite=${secret}`);
        expect(res.redactedCount).toBeGreaterThanOrEqual(1);
        expect(res.safeText).not.toContain(secret);
      }),
      { seed: SEED + 32, numRuns: RUNS },
    );
  });

  it("sanitizeCommandDisplay is idempotent on plain single-line text", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9 _./:-]{0,60}$/), (plain) => {
        const once = sanitizeCommandDisplay(plain);
        const twice = sanitizeCommandDisplay(once.safeText);
        expect(twice.safeText).toBe(once.safeText);
        expect(once.hadControlChars).toBe(false);
      }),
      { seed: SEED + 33, numRuns: RUNS },
    );
  });

  it("normalizePairingUrl rejects unsafe schemes", () => {
    fc.assert(
      fc.property(unsafeSchemeArb, (url) => {
        const res = normalizePairingUrl(url);
        expect(res.valid).toBe(false);
        expect(res.url).toBe("");
      }),
      { seed: SEED + 34, numRuns: RUNS },
    );
  });

  it("normalizePairingUrl accepts clean https URLs and redacts invite token in displayText", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_-]{8,24}$/), (token) => {
        const res = normalizePairingUrl(`https://parlor.example/join?invite=${token}`);
        expect(res.valid).toBe(true);
        expect(res.protocol).toBe("https:");
        expect(res.displayText).not.toContain(token);
      }),
      { seed: SEED + 35, numRuns: RUNS },
    );
  });

  it("normalizePairingSteps keeps progress in [0,1] and at most one current step", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.string({ maxLength: 10 }), label: fc.string({ maxLength: 20 }), done: fc.boolean() }), { minLength: 1, maxLength: 10 }),
        fc.option(fc.integer({ min: -10, max: 20 }), { nil: undefined }),
        (steps, activeIndex) => {
          const out = normalizePairingSteps(steps, activeIndex);
          expect(out).toHaveLength(steps.length);
          const currentCount = out.filter((s) => s.status === "current").length;
          expect(currentCount).toBeLessThanOrEqual(1);
          for (const s of out) {
            expect(s.progress).toBeGreaterThanOrEqual(0);
            expect(s.progress).toBeLessThanOrEqual(1);
            expect(Number.isInteger(s.progressPercent)).toBe(true);
            expect(s.progressPercent).toBeGreaterThanOrEqual(0);
            expect(s.progressPercent).toBeLessThanOrEqual(100);
          }
          // Monotonicity: no "done" may appear after "upcoming" or "current".
          let seenIncomplete = false;
          for (const s of out) {
            if (s.status !== "done") seenIncomplete = true;
            else expect(seenIncomplete).toBe(false);
          }
        },
      ),
      { seed: SEED + 36, numRuns: RUNS },
    );
  });

  it("resolveAssistantBrandPresentation always yields non-empty name, monogram and valid tone", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (name) => {
        const res = resolveAssistantBrandPresentation(name);
        expect(res.displayName.length).toBeGreaterThan(0);
        expect(Array.from(res.monogram).length).toBeGreaterThanOrEqual(1);
        expect(Array.from(res.monogram).length).toBeLessThanOrEqual(2);
        expect(["ink", "jade", "amber", "danger", "neutral"]).toContain(res.tone);
        expect(isSafePlainUiCopy(res.accessLabel)).toBe(true);
      }),
      { seed: SEED + 37, numRuns: RUNS },
    );
  });

  it("resolveAssistantBrandPresentation matches known aliases regardless of surrounding spaces or case", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(
          ["Claude Code", "claude-code"],
          ["Gemini CLI", "gemini-cli"],
          ["Codex", "codex"],
          ["Grok", "grok"],
          ["Cursor", "cursor"],
          ["DeepSeek", "deepseek"],
          ["Qwen", "qwen"],
          ["Kimi", "kimi"],
          ["OpenCode", "opencode"],
        ),
        fc.stringMatching(/^[ ]{0,4}$/),
        ([alias, expected], pad) => {
          expect(resolveAssistantBrandPresentation(`${pad}${alias.toUpperCase()}${pad}`).brandId).toBe(expected);
        },
      ),
      { seed: SEED + 38, numRuns: RUNS },
    );
  });

  it("sanitizeCommandDisplay always redacts --pair token arguments", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9_]{6,20}$/), (code) => {
        const res = sanitizeCommandDisplay(`sh install.sh --pair '${code}'`);
        expect(res.redactedCount).toBeGreaterThanOrEqual(1);
        expect(res.safeText).not.toContain(code);
      }),
      { seed: SEED + 39, numRuns: RUNS },
    );
  });

  it("sanitizeCommandDisplay always redacts Bearer token values", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9._-]{8,24}$/), (tok) => {
        const res = sanitizeCommandDisplay(`curl -H "Authorization: Bearer ${tok}" https://example.com`);
        expect(res.redactedCount).toBeGreaterThanOrEqual(1);
        expect(res.safeText).not.toContain(tok);
      }),
      { seed: SEED + 40, numRuns: RUNS },
    );
  });

  it("sanitizeCommandDisplay strips ANSI color escape sequences", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[A-Za-z0-9 ]{0,20}$/), fc.integer({ min: 30, max: 37 }), (body, code) => {
        const res = sanitizeCommandDisplay(`\u001b[${code}m${body}\u001b[0m`);
        expect(res.safeText).toBe(body);
        expect(res.hadControlChars).toBe(true);
      }),
      { seed: SEED + 41, numRuns: RUNS },
    );
  });

  it("summarizeInviteUrlPlain preserves exact host for valid https origins", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z]{3,12}$/), fc.stringMatching(/^[A-Za-z0-9]{4,16}$/), (sub, tok) => {
        const host = `${sub}.example.com`;
        const res = summarizeInviteUrlPlain(`https://${host}/rooms/r?invite=${tok}`);
        expect(res.safe).toBe(true);
        expect(res.host).toBe(host);
        expect(res.tail).toBe(tok.slice(-4));
      }),
      { seed: SEED + 42, numRuns: RUNS },
    );
  });

  it("summarizeHouseRulesPlain ignores whitespace-only notes", () => {
    fc.assert(
      fc.property(fc.array(fc.stringMatching(/^[ \t\n]{0,6}$/), { maxLength: 10 }), (blankNotes) => {
        const res = summarizeHouseRulesPlain({ notes: blankNotes });
        expect(res.noteCount).toBe(0);
      }),
      { seed: SEED + 43, numRuns: RUNS },
    );
  });

  it("plainEncryptionLockStatus is case-insensitive for matching addresses", () => {
    fc.assert(
      fc.property(ethAddrArb, (addr) => {
        const upper = `0x${addr.slice(2).toUpperCase()}`;
        const res = plainEncryptionLockStatus({
          isEncrypted: true,
          boundAddress: addr,
          unlockedAddress: upper,
        });
        expect(res.state).toBe("verified");
        expect(res.tone).toBe("jade");
      }),
      { seed: SEED + 44, numRuns: RUNS },
    );
  });

  it("splitSafeHighlightSegments handles non-matching queries with single segment", () => {
    fc.assert(
      fc.property(fc.stringMatching(/^[a-z]{1,30}$/), fc.stringMatching(/^[0-9]{1,8}$/), (text, query) => {
        const segs = splitSafeHighlightSegments(text, query);
        expect(segs).toEqual([{ text, matched: false }]);
      }),
      { seed: SEED + 45, numRuns: RUNS },
    );
  });

  it("normalizePairingSteps gives identical progress across all steps in one run", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.string({ maxLength: 8 }), label: fc.string({ maxLength: 16 }), done: fc.boolean() }), { minLength: 2, maxLength: 8 }),
        (steps) => {
          const out = normalizePairingSteps(steps);
          const first = out[0].progress;
          for (const s of out) {
            expect(s.progress).toBe(first);
          }
        },
      ),
      { seed: SEED + 46, numRuns: RUNS },
    );
  });
});
