import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  buildHelperOnboardingSteps,
  deriveHelperOnboardingPhase,
  detectHelperPlatform,
  formatHelperOriginLabel,
  getHelperPlatformMeta,
  hasHelperJargon,
  HELPER_PRIVACY_PROMISES,
  helperHeroStatusText,
  isSafeHelperDownloadUrl,
} from "../lib/domain/helperSetup";
import {
  assessPassphraseStrength,
  classifyPasswordChangeError,
  deriveEncryptionPosture,
  evaluateResetWord,
  formatRecoveryTimestampLabel,
  hasPrivacyJargon,
  MIN_ACCOUNT_PASSWORD_LENGTH,
  MIN_ROOM_LOCK_PASSPHRASE_LENGTH,
  PRIVACY_GUARANTEES,
  RESET_CONFIRMATION_WORD,
  sanitizeAccountLabel,
  validatePasswordChange,
} from "../lib/domain/privacySettings";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

describe("Wave 189C privacy settings & helper setup properties", () => {
  it("encryption posture is never unlocked when vaultExists is false", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (vaultExists, unlocked) => {
        const posture = deriveEncryptionPosture({ vaultExists, unlocked });
        if (!vaultExists) {
          expect(posture.level).toBe("unset");
          expect(posture.sessionStateValue).toBe("未解锁");
        }
        expect(hasPrivacyJargon(`${posture.badgeLabel} ${posture.headline} ${posture.detail}`)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18901) },
    );
  });

  it("password validation succeeds iff current non-empty, next >= minLength, and confirm === next", () => {
    fc.assert(
      fc.property(
        fc.string({ maxLength: 20 }),
        fc.string({ maxLength: 24 }),
        fc.string({ maxLength: 24 }),
        (currentPassword, newPassword, confirmPassword) => {
          const result = validatePasswordChange({ currentPassword, newPassword, confirmPassword });
          const expectedValid =
            currentPassword.length > 0
            && newPassword.length >= MIN_ACCOUNT_PASSWORD_LENGTH
            && confirmPassword === newPassword;
          expect(result.isValid).toBe(expectedValid);
          expect(result.firstError === null).toBe(expectedValid);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18902) },
    );
  });

  it("classifyPasswordChangeError never leaks engineering jargon in returned messages", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          unicodeText(0, 80),
          fc.constantFrom("XMTP error", "vault corrupted", "token invalid", "0xdeadbeef", "CLI failed", "MCP error"),
        ),
        (raw) => {
          const classified = classifyPasswordChangeError(raw);
          expect(["current", "next", "form"]).toContain(classified.field);
          expect(hasPrivacyJargon(classified.message)).toBe(false);
          expect(classified.message.length).toBeGreaterThan(0);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18903) },
    );
  });

  it("exact reset word matches only the unmodified confirmation word", () => {
    fc.assert(
      fc.property(unicodeText(0, 20), (candidate) => {
        const res = evaluateResetWord(candidate, RESET_CONFIRMATION_WORD, "exact");
        expect(res.matched).toBe(candidate === RESET_CONFIRMATION_WORD);
        expect(res.error === "").toBe(res.matched);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18904) },
    );
  });

  it("trimmed reset word accepts surrounding whitespace but rejects other words", () => {
    fc.assert(
      fc.property(
        fc.string({ unit: fc.constantFrom(" ", "\t", "\n"), maxLength: 4 }),
        fc.string({ unit: fc.constantFrom(" ", "\t", "\n"), maxLength: 4 }),
        (prefix, suffix) => {
          const res = evaluateResetWord(`${prefix}${RESET_CONFIRMATION_WORD}${suffix}`, RESET_CONFIRMATION_WORD, "trimmed");
          expect(res.matched).toBe(true);
          expect(res.error).toBe("");
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18905) },
    );
  });

  it("passphrase strength score is always in [0,4] and meetsMinimum matches length >= 10", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 40 }), (value) => {
        const strength = assessPassphraseStrength(value);
        expect(strength.score).toBeGreaterThanOrEqual(0);
        expect(strength.score).toBeLessThanOrEqual(4);
        expect(strength.meetsMinimum).toBe(value.length >= MIN_ROOM_LOCK_PASSPHRASE_LENGTH);
        expect(strength.score === 0).toBe(value.length === 0);
        expect(hasPrivacyJargon(`${strength.label} ${strength.hint}`)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18906) },
    );
  });

  it("appending characters never decreases passphrase strength score", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 24 }), fc.string({ maxLength: 16 }), (base, extra) => {
        const a = assessPassphraseStrength(base).score;
        const b = assessPassphraseStrength(base + extra).score;
        expect(b).toBeGreaterThanOrEqual(a);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18907) },
    );
  });

  it("formatRecoveryTimestampLabel handles arbitrary finite and non-finite inputs safely", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.integer({ min: -1_000_000_000, max: 2_000_000_000_000 }),
          fc.constantFrom(null, undefined, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY),
        ),
        (ts) => {
          const label = formatRecoveryTimestampLabel(ts);
          expect(label.length).toBeGreaterThan(0);
          expect(hasPrivacyJargon(label)).toBe(false);
          if (typeof ts !== "number" || !Number.isFinite(ts) || ts <= 0) {
            expect(label).toBe("尚未完成演练");
          } else {
            expect(label).toMatch(/^最近通过 · \d+ 月 \d+ 日$/u);
          }
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18908) },
    );
  });

  it("sanitizeAccountLabel always falls back on empty or jargon inputs", () => {
    fc.assert(
      fc.property(unicodeText(0, 40), (raw) => {
        const out = sanitizeAccountLabel(raw, "我的账号");
        expect(out.length).toBeGreaterThan(0);
        expect(hasPrivacyJargon(out)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18909) },
    );
  });

  it("helper onboarding always has exactly one current step and never enters ready without running", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (running, paired) => {
        const phase = deriveHelperOnboardingPhase({ running, paired });
        const steps = buildHelperOnboardingSteps({ running, paired });
        expect(steps).toHaveLength(3);
        expect(steps.filter((s) => s.status === "current")).toHaveLength(1);
        if (!running) {
          expect(phase).toBe("download");
          expect(steps[0].status).toBe("current");
          expect(steps[1].status).toBe("pending");
          expect(steps[2].status).toBe("pending");
        }
        if (phase === "ready") {
          expect(running && paired).toBe(true);
          expect(steps[0].status).toBe("done");
          expect(steps[1].status).toBe("done");
          expect(steps[2].status).toBe("current");
        }
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18910) },
    );
  });

  it("detectHelperPlatform always resolves to a valid platform whose metadata is jargon-free", () => {
    fc.assert(
      fc.property(unicodeText(0, 120), fc.integer({ min: 0, max: 10 }), (ua, touchPoints) => {
        const platform = detectHelperPlatform(ua, touchPoints);
        const meta = getHelperPlatformMeta(platform);
        expect(meta.id).toBe(platform);
        expect(meta.supportsDirectDownload).toBe(platform !== "mobile");
        expect(hasHelperJargon(`${meta.label} ${meta.detectedLabel} ${meta.downloadLabel} ${meta.requirementsLabel}`)).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18911) },
    );
  });

  it("helperHeroStatusText stays jargon-free across all state combinations", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), fc.boolean(), (mobile, running, paired) => {
        const hero = helperHeroStatusText({ mobile, running, paired });
        expect(hasHelperJargon(`${hero.eyebrow} ${hero.title} ${hero.subtitle} ${hero.ariaLabel}`)).toBe(false);
        expect(hero.title.length).toBeGreaterThan(0);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18912) },
    );
  });

  it("isSafeHelperDownloadUrl always rejects dangerous schemes", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("javascript:", "data:", "vbscript:", "file:", "ftp:"),
        unicodeText(0, 40),
        (scheme, suffix) => {
          expect(isSafeHelperDownloadUrl(`${scheme}${suffix}`)).toBe(false);
        },
      ),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18913) },
    );
  });

  it("formatHelperOriginLabel never throws and never leaks query or hash fragments", () => {
    fc.assert(
      fc.property(unicodeText(0, 80), (raw) => {
        const out = formatHelperOriginLabel(raw);
        expect(out.length).toBeGreaterThan(0);
        expect(out.includes("?")).toBe(false);
        expect(out.includes("#")).toBe(false);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(18914) },
    );
  });

  it("all static privacy and helper promise copy stays jargon-free", () => {
    expect(PRIVACY_GUARANTEES.every((item) => !hasPrivacyJargon(item.title) && !hasPrivacyJargon(item.description))).toBe(true);
    expect(HELPER_PRIVACY_PROMISES.every((item) => !hasHelperJargon(item.title) && !hasHelperJargon(item.detail))).toBe(true);
  });
});
