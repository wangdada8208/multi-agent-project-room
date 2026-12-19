import { describe, expect, it } from "vitest";
import {
  assessPassphraseStrength,
  classifyPasswordChangeError,
  deriveEncryptionPosture,
  evaluateResetWord,
  firstPasswordChangeError,
  formatRecoveryTimestampLabel,
  hasPrivacyJargon,
  isValidNewAccountPassword,
  MIN_ACCOUNT_PASSWORD_LENGTH,
  MIN_ROOM_LOCK_PASSPHRASE_LENGTH,
  PRIVACY_GUARANTEES,
  RESET_CONFIRMATION_WORD,
  sanitizeAccountLabel,
  SETTINGS_SECTIONS,
  validatePasswordChange,
} from "./privacySettings";

describe("privacySettings domain", () => {
  it("keeps all privacy guarantee copy free of engineering jargon", () => {
    expect(PRIVACY_GUARANTEES).toHaveLength(3);
    for (const item of PRIVACY_GUARANTEES) {
      expect(hasPrivacyJargon(item.title)).toBe(false);
      expect(hasPrivacyJargon(item.description)).toBe(false);
    }
  });

  it("exposes five distinct settings navigation sections with plain labels", () => {
    const ids = new Set(SETTINGS_SECTIONS.map((s) => s.id));
    const targets = new Set(SETTINGS_SECTIONS.map((s) => s.targetId));
    expect(SETTINGS_SECTIONS).toHaveLength(5);
    expect(ids.size).toBe(5);
    expect(targets.size).toBe(5);
    for (const item of SETTINGS_SECTIONS) {
      expect(hasPrivacyJargon(item.label)).toBe(false);
    }
  });

  it("derives unlocked encryption posture with ok tone when vault exists and unlocked", () => {
    const posture = deriveEncryptionPosture({ vaultExists: true, unlocked: true });
    expect(posture.level).toBe("unlocked");
    expect(posture.tone).toBe("ok");
    expect(posture.deviceLockValue).toBe("已设置");
    expect(posture.sessionStateValue).toBe("已解锁");
    expect(hasPrivacyJargon(`${posture.badgeLabel} ${posture.headline} ${posture.detail}`)).toBe(false);
  });

  it("derives locked encryption posture with attn tone when vault exists but locked", () => {
    const posture = deriveEncryptionPosture({ vaultExists: true, unlocked: false });
    expect(posture.level).toBe("locked");
    expect(posture.tone).toBe("attn");
    expect(posture.deviceLockValue).toBe("已设置");
    expect(posture.sessionStateValue).toBe("未解锁");
    expect(hasPrivacyJargon(`${posture.badgeLabel} ${posture.headline} ${posture.detail}`)).toBe(false);
  });

  it("derives unset encryption posture when no vault exists even if unlocked flag is stale", () => {
    const posture = deriveEncryptionPosture({ vaultExists: false, unlocked: true });
    expect(posture.level).toBe("unset");
    expect(posture.tone).toBe("neutral");
    expect(posture.deviceLockValue).toBe("还没有设置");
    expect(posture.sessionStateValue).toBe("未解锁");
  });

  it("detects engineering jargon terms cleanly", () => {
    expect(hasPrivacyJargon("XMTP 密钥已保存")).toBe(true);
    expect(hasPrivacyJargon("local vault error")).toBe(true);
    expect(hasPrivacyJargon("address 0x1234abcd")).toBe(true);
    expect(hasPrivacyJargon("run CLI command")).toBe(true);
    expect(hasPrivacyJargon("MCP bridge offline")).toBe(true);
    expect(hasPrivacyJargon("2026-12-19T12:30:00Z")).toBe(true);
    expect(hasPrivacyJargon("口令只留在这台设备")).toBe(false);
  });

  it("validates minimum account password length strictly", () => {
    expect(isValidNewAccountPassword("a".repeat(MIN_ACCOUNT_PASSWORD_LENGTH - 1))).toBe(false);
    expect(isValidNewAccountPassword("a".repeat(MIN_ACCOUNT_PASSWORD_LENGTH))).toBe(true);
    expect(isValidNewAccountPassword("longer-passphrase-123")).toBe(true);
  });

  it("reports missing password fields in deterministic order", () => {
    const res = validatePasswordChange({ currentPassword: "", newPassword: "", confirmPassword: "" });
    expect(res.isValid).toBe(false);
    expect(res.firstError).toBe("current");
    expect(res.errors.current).toBe("请输入当前密码。");
    expect(res.errors.next).toBe("请输入新密码。");
    expect(res.errors.confirm).toBe("请再输入一次新密码。");
  });

  it("reports short new password error before mismatch", () => {
    const res = validatePasswordChange({
      currentPassword: "old-password",
      newPassword: "short",
      confirmPassword: "other",
    });
    expect(res.firstError).toBe("next");
    expect(res.errors.next).toBe("新密码至少需要 8 位字符。");
    expect(res.errors.confirm).toBe("两次输入的新密码不一致。");
  });

  it("reports confirmation mismatch when current and next are valid", () => {
    const res = validatePasswordChange({
      currentPassword: "old-password",
      newPassword: "new-password-1",
      confirmPassword: "new-password-2",
    });
    expect(res.firstError).toBe("confirm");
    expect(res.errors.confirm).toBe("两次输入的新密码不一致。");
  });

  it("accepts a valid password change payload", () => {
    const res = validatePasswordChange({
      currentPassword: "old-password",
      newPassword: "new-password-1",
      confirmPassword: "new-password-1",
    });
    expect(res.isValid).toBe(true);
    expect(res.firstError).toBeNull();
    expect(res.errors).toEqual({});
  });

  it("returns null from firstPasswordChangeError when no errors exist", () => {
    expect(firstPasswordChangeError({})).toBeNull();
    expect(firstPasswordChangeError({ confirm: "不一致" })).toBe("confirm");
    expect(firstPasswordChangeError({ next: "太短", confirm: "不一致" })).toBe("next");
  });

  it("classifies backend password errors and strips engineering jargon", () => {
    expect(classifyPasswordChangeError("当前密码不正确")).toEqual({
      field: "current",
      message: "当前密码不正确",
    });
    expect(classifyPasswordChangeError("新密码至少 8 位")).toEqual({
      field: "next",
      message: "新密码至少 8 位",
    });
    expect(classifyPasswordChangeError("网络异常，请稍后再试")).toEqual({
      field: "form",
      message: "网络异常，请稍后再试",
    });
    expect(classifyPasswordChangeError("JWT token invalid at endpoint")).toEqual({
      field: "form",
      message: "修改密码失败，请重试。",
    });
    expect(classifyPasswordChangeError(null)).toEqual({
      field: "form",
      message: "修改密码失败，请重试。",
    });
  });

  it("requires exact reset confirmation word in exact mode", () => {
    expect(evaluateResetWord(RESET_CONFIRMATION_WORD, RESET_CONFIRMATION_WORD, "exact")).toEqual({
      matched: true,
      error: "",
    });
    expect(evaluateResetWord(" 重设", RESET_CONFIRMATION_WORD, "exact").matched).toBe(false);
    expect(evaluateResetWord("重设 ", RESET_CONFIRMATION_WORD, "exact").matched).toBe(false);
    expect(evaluateResetWord("重来", RESET_CONFIRMATION_WORD, "exact").error).toBe("请一字不差输入「重设」。");
  });

  it("supports trimmed reset confirmation word when explicitly requested", () => {
    expect(evaluateResetWord("  重设  ", RESET_CONFIRMATION_WORD, "trimmed")).toEqual({
      matched: true,
      error: "",
    });
    expect(evaluateResetWord("取消", RESET_CONFIRMATION_WORD, "trimmed").matched).toBe(false);
  });

  it("scores empty passphrase as 0 and short passphrase as weak", () => {
    expect(assessPassphraseStrength("")).toMatchObject({ score: 0, tone: "empty", meetsMinimum: false });
    expect(assessPassphraseStrength("abc123")).toMatchObject({
      score: 1,
      tone: "weak",
      meetsMinimum: false,
      hint: `还差 ${MIN_ROOM_LOCK_PASSPHRASE_LENGTH - 6} 个字符才能达到最低安全长度。`,
    });
  });

  it("scores minimum-length plain passphrase as fair and mixed longer passphrases higher", () => {
    const fair = assessPassphraseStrength("abcdefghij");
    const good = assessPassphraseStrength("Abcdefgh1234");
    const strong = assessPassphraseStrength("Quiet Morning Tea 2026!");
    expect(fair).toMatchObject({ score: 2, tone: "fair", meetsMinimum: true });
    expect(good).toMatchObject({ score: 3, tone: "good", meetsMinimum: true });
    expect(strong).toMatchObject({ score: 4, tone: "strong", meetsMinimum: true });
  });

  it("keeps passphrase strength labels free of jargon", () => {
    for (const sample of ["", "short", "abcdefghij", "Abcdefgh1234", "Quiet Morning Tea 2026!"]) {
      const s = assessPassphraseStrength(sample);
      expect(hasPrivacyJargon(s.label)).toBe(false);
      expect(hasPrivacyJargon(s.hint)).toBe(false);
    }
  });

  it("formats valid and invalid recovery timestamps into plain Chinese labels", () => {
    expect(formatRecoveryTimestampLabel(null)).toBe("尚未完成演练");
    expect(formatRecoveryTimestampLabel(undefined)).toBe("尚未完成演练");
    expect(formatRecoveryTimestampLabel(0)).toBe("尚未完成演练");
    expect(formatRecoveryTimestampLabel(Number.NaN)).toBe("尚未完成演练");
    const stamp = new Date(2026, 11, 19).getTime();
    expect(formatRecoveryTimestampLabel(stamp)).toBe("最近通过 · 12 月 19 日");
  });

  it("sanitizes account labels against empty or jargon-laden inputs", () => {
    expect(sanitizeAccountLabel("  房主  ", "我的账号")).toBe("房主");
    expect(sanitizeAccountLabel("", "我的账号")).toBe("我的账号");
    expect(sanitizeAccountLabel("0xabcdef123456", "我的账号")).toBe("我的账号");
    expect(sanitizeAccountLabel("XMTP user", "我的账号")).toBe("我的账号");
    expect(sanitizeAccountLabel(undefined, "我的账号")).toBe("我的账号");
  });
});
