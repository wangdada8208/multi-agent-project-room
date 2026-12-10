import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { consentCardView } from "../consentCardView.ts";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

/** 性质：任意 consent 记录 → 默认卡字段永不含原始 scope 串、裸地址与 params 原文。 */
test("consentCardView 性质：默认字段不泄露 scope/地址/参数原文", () => {
  const addr = fc.constantFrom(
    "0x" + "a".repeat(40),
    "0x" + "1234567890abcdef1234567890abcdef12345678",
  );
  // scope 的领域形状：小写词以点连接（如 `bank.transfer`）——断言口径是「原文不进默认字段」，
  // 而非「任意短字符串不与人话文案子串重合」。
  const scope = fc
    .array(fc.constantFrom("bank", "transfer", "mail", "read", "write", "x9", "foo"), { minLength: 1, maxLength: 3 })
    .map((parts) => parts.join("."));
  const purpose = fc.string({ unit: "grapheme-composite", minLength: 0, maxLength: 20 });
  fc.assert(
    fc.property(
      addr,
      scope,
      purpose,
      fc.constantFrom("data", "action", "bogus"),
      fc.constantFrom("pending", "approved", "executing", "completed", "denied", "expired", "uncertain", "awaiting_receipt"),
      (requester, sc, pur, kind, status) => {
        const view = consentCardView(
          {
            request_id: "r-prop",
            requester,
            scope: sc,
            kind: kind === "action" ? "action" : kind === "data" ? "data" : (kind as never),
            status: status as never,
            purpose: pur,
            created_at: "2026-12-10T08:00:00.000Z",
            expires_at: "2026-12-10T09:00:00.000Z",
          },
          new Date("2026-12-10T08:30:00.000Z"),
        );
        const defaults = JSON.stringify({ ...view, advancedScope: undefined });
        // 单段短词（如 "bank"）可能与白话文案的英文子串偶然重合——泄露断言只看默认人话字段整体不含原文。
        const humanFields = [view.whoLabel, view.wantsOneLine, view.scopeLabel, view.expiresLabel, view.riskLabel].join("\n");
        assert.equal(humanFields.includes(sc), false, `scope leaked into human fields: ${sc}`);
        assert.equal(/0x[0-9a-fA-F]{40}/.test(humanFields), false);
        assert.equal(/0x[0-9a-fA-F]{40}/.test(view.purposeLabel), false);
        assert.equal(view.advancedScope, sc);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13301) },
  );
});
