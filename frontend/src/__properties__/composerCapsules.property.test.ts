import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  classifyComposerAttachment,
  COMPOSER_PRIVACY_COPY,
  computeComposerCapsuleState,
  dedupeRecipients,
  describeComposerAttachment,
  describeComposerDraft,
  describeRecipientPill,
  formatComposerHint,
  hasComposerEngineeringJargon,
  planSlashQuickTrigger,
  safeAttachmentByteSize,
  sanitizeComposerDisplayName,
  summarizePendingAttachments,
} from "../lib/domain/composerCapsules";
import { parseComposerActionQuery } from "../lib/domain/composerCommands";
import { PROPERTY_RUNS, propertySeed, printableUnicodeText, unicodeText } from "./propertyTestUtils";

describe("composerCapsules properties", () => {
  it("sanitizeComposerDisplayName is idempotent and strips all ASCII control and BiDi override chars", () => {
    fc.assert(
      fc.property(unicodeText(0, 60), (raw) => {
        const once = sanitizeComposerDisplayName(raw);
        const twice = sanitizeComposerDisplayName(once);
        expect(once.length).toBeGreaterThan(0);
        expect(twice).toBe(once);
        expect(once).not.toMatch(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u);
      }),
      { seed: propertySeed(18801), numRuns: PROPERTY_RUNS },
    );
  });

  it("safeAttachmentByteSize always yields a non-negative integer", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.double(), fc.integer({ min: -100000, max: 50_000_000 }), fc.constant(Number.NaN)),
        (byteSize) => {
          const safe = safeAttachmentByteSize(byteSize);
          expect(Number.isInteger(safe)).toBe(true);
          expect(safe).toBeGreaterThanOrEqual(0);
          if (Number.isFinite(byteSize) && byteSize > 0) {
            expect(safe).toBe(Math.floor(byteSize));
          } else {
            expect(safe).toBe(0);
          }
        },
      ),
      { seed: propertySeed(18802), numRuns: PROPERTY_RUNS },
    );
  });

  it("classifyComposerAttachment always returns one of the four plain categories", () => {
    fc.assert(
      fc.property(unicodeText(0, 32), printableUnicodeText(0, 24), (fileName, mimeType) => {
        const kind = classifyComposerAttachment(fileName, mimeType);
        expect(["image", "code", "document", "file"]).toContain(kind);
      }),
      { seed: propertySeed(18803), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeComposerAttachment always includes the exact plain-language privacy note and clean labels", () => {
    fc.assert(
      fc.property(
        printableUnicodeText(0, 40),
        fc.integer({ min: -100, max: 12_000_000 }),
        (fileName, byteSize) => {
          const view = describeComposerAttachment({ fileName, byteSize });
          expect(view.privacyNote).toBe(COMPOSER_PRIVACY_COPY);
          expect(hasComposerEngineeringJargon(view.privacyNote)).toBe(false);
          expect(hasComposerEngineeringJargon(view.statusLabel)).toBe(false);
          expect(hasComposerEngineeringJargon(view.kindLabel)).toBe(false);
          expect(view.openAriaLabel).toContain(view.displayName);
          expect(view.removeAriaLabel).toContain(view.displayName);
          expect(view.byteSize).toBeGreaterThanOrEqual(0);
        },
      ),
      { seed: propertySeed(18804), numRuns: PROPERTY_RUNS },
    );
  });

  it("summarizePendingAttachments returns null iff empty and preserves count and non-negative sum", () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: -50, max: 5_000_000 }), { maxLength: 10 }), (sizes) => {
        const summary = summarizePendingAttachments(sizes.map((byteSize) => ({ byteSize })));
        if (sizes.length === 0) {
          expect(summary).toBeNull();
          return;
        }
        const expected = sizes.reduce((sum, size) => sum + Math.max(0, Math.floor(size)), 0);
        expect(summary?.count).toBe(sizes.length);
        expect(summary?.totalBytes).toBe(expected);
        expect(summary?.privacyNote).toBe(COMPOSER_PRIVACY_COPY);
      }),
      { seed: propertySeed(18805), numRuns: PROPERTY_RUNS },
    );
  });

  it("dedupeRecipients is idempotent and yields strictly unique non-empty keys", () => {
    const recipient = fc.record({
      key: unicodeText(0, 12),
      label: unicodeText(0, 16),
      kind: fc.constantFrom("human", "assistant") as fc.Arbitrary<"human" | "assistant">,
    });
    fc.assert(
      fc.property(fc.array(recipient, { maxLength: 12 }), (items) => {
        const once = dedupeRecipients(items);
        const twice = dedupeRecipients(once);
        expect(twice).toEqual(once);
        const keys = once.map((item) => item.key);
        expect(new Set(keys).size).toBe(keys.length);
        expect(keys.every(Boolean)).toBe(true);
        expect(once.every((item) => item.label.length > 0)).toBe(true);
      }),
      { seed: propertySeed(18806), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeRecipientPill keeps consistent display and removal labels without jargon", () => {
    const recipient = fc.record({
      key: fc.oneof(fc.constant("all"), printableUnicodeText(1, 10)),
      label: unicodeText(0, 16),
      kind: fc.constantFrom("human", "assistant") as fc.Arbitrary<"human" | "assistant">,
    });
    fc.assert(
      fc.property(recipient, (item) => {
        const pill = describeRecipientPill(item);
        expect(pill.displayText).toBe(`给 ${pill.label}`);
        expect(pill.removeAriaLabel).toBe(`不再发给 ${pill.label}`);
        expect(hasComposerEngineeringJargon(pill.kindLabel)).toBe(false);
      }),
      { seed: propertySeed(18807), numRuns: PROPERTY_RUNS },
    );
  });

  it("describeComposerDraft allows sending iff trimmed text is non-empty or an attachment is staged", () => {
    fc.assert(
      fc.property(unicodeText(0, 120), fc.boolean(), (text, hasAttachment) => {
        const summary = describeComposerDraft({ text, hasAttachment });
        const expectedEmpty = text.replace(/\r\n/gu, "\n").trim().length === 0;
        expect(summary.isEmpty).toBe(expectedEmpty);
        expect(summary.canSend).toBe(!expectedEmpty || hasAttachment);
        expect(summary.charCount).toBeGreaterThanOrEqual(0);
        if (text.length > 0) expect(summary.lineCount).toBeGreaterThanOrEqual(1);
        else expect(summary.lineCount).toBe(0);
      }),
      { seed: propertySeed(18808), numRuns: PROPERTY_RUNS },
    );
  });

  it("planSlashQuickTrigger preserves every existing draft prefix and always resolves to an active slash query", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), fc.integer({ min: -5, max: 100 }), (text, cursor) => {
        const plan = planSlashQuickTrigger(text, cursor);
        expect(plan.nextText.startsWith(text)).toBe(true);
        expect(plan.nextCursor).toBeGreaterThanOrEqual(0);
        expect(plan.nextCursor).toBeLessThanOrEqual(plan.nextText.length);
        const parsed = parseComposerActionQuery(plan.nextText, plan.nextCursor);
        expect(parsed).not.toBeNull();
      }),
      { seed: propertySeed(18809), numRuns: PROPERTY_RUNS },
    );
  });

  it("formatComposerHint and computeComposerCapsuleState stay free of jargon across both intents", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("chat", "handoff") as fc.Arbitrary<"chat" | "handoff">,
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (intent, disabled, hasMentionMenu, hasCommandMenu) => {
          const hint = formatComposerHint(intent);
          expect(hint.secondary).toBe("Shift+Enter 换行");
          expect(hasComposerEngineeringJargon(hint.combined)).toBe(false);
          const state = computeComposerCapsuleState({ disabled, hasMentionMenu, hasCommandMenu, intent });
          expect(hasComposerEngineeringJargon(state.modeNote)).toBe(false);
          if (disabled) {
            expect(state.mentionActive).toBe(false);
            expect(state.actionsActive).toBe(false);
          }
        },
      ),
      { seed: propertySeed(18810), numRuns: PROPERTY_RUNS },
    );
  });
});
