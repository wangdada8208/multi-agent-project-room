import { describe, expect, it } from "vitest";
import {
  LOCAL_ONLY_HINT,
  LOCAL_ONLY_PIN_LABEL,
  PERMISSION_RECEIPT_DO,
  PERMISSION_RECEIPT_NEVER,
  PERMISSION_RECEIPT_STOP,
  PRACTICE_CTA,
  PRACTICE_DEMO_DISCLAIMER,
  PRACTICE_HEADING,
  RECOVERY_BADGE_PENDING,
  RECOVERY_SAVED_LABEL,
  ROUTINES_ENABLED,
  UNREAD_LOCAL_RULE,
  recoveryPassedBadge,
} from "./wave121cCopy";

describe("wave121c copy locks", () => {
  it("locks the honest local-only labels", () => {
    expect(LOCAL_ONLY_PIN_LABEL).toBe("钉在房顶（只对我）");
    expect(LOCAL_ONLY_HINT).toContain("只保存在这台设备上");
    expect(UNREAD_LOCAL_RULE).toBe("标为未读只影响这台设备");
  });

  it("locks practice-room copy", () => {
    expect(PRACTICE_HEADING).toBe("先试 30 秒，不用装任何东西");
    expect(PRACTICE_DEMO_DISCLAIMER).toContain("这是演示");
    expect(PRACTICE_DEMO_DISCLAIMER).toContain("替身助手");
    expect(PRACTICE_CTA).toBe("把真的助手接进来");
  });

  it("locks permission receipt three columns", () => {
    expect(PERMISSION_RECEIPT_DO).toContain("在本机运行");
    expect(PERMISSION_RECEIPT_DO).toContain("只连你批准的房间");
    expect(PERMISSION_RECEIPT_NEVER).toContain("不上传本机文件到云端");
    expect(PERMISSION_RECEIPT_NEVER).toContain("不读浏览器密码");
    expect(PERMISSION_RECEIPT_STOP).toContain("暂停");
    expect(PERMISSION_RECEIPT_STOP).toContain("撤销");
  });

  it("locks recovery drill copy", () => {
    expect(RECOVERY_SAVED_LABEL).toBe("我已保存");
    expect(RECOVERY_BADGE_PENDING).toBe("就差一步");
    expect(recoveryPassedBadge(Date.parse("2026-12-10T10:00:00+08:00"))).toBe("演练通过 · 12 月 10 日");
  });

  it("keeps routines hidden until the 128B channel lands", () => {
    expect(ROUTINES_ENABLED).toBe(false);
  });
});
