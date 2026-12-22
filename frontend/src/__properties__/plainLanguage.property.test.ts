import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { applicantIdentityFrom, approvalCenterItemFrom } from "../hooks/useApprovalCenter";
import { localizeSystemMessageText } from "../lib/domain/systemMessageText";
import type { RedemptionView } from "../lib/localHelper";
import { XmtpIdentityError, xmtpIdentityErrorMessage, type XmtpIdentityErrorCode } from "../lib/xmtpLocalIdentity";
import { ethAddress, PROPERTY_RUNS, propertySeed, printableUnicodeText, unicodeText } from "./propertyTestUtils";

const nullableText = fc.oneof(fc.constant(null), fc.constant(undefined), unicodeText(0, 40));

function redemption(overrides: Record<string, unknown>): RedemptionView {
  return {
    id: "redemption-1",
    token: "token-1",
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-1",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-30T00:00:00.000Z",
    ...overrides,
  } as RedemptionView;
}

describe("applicant display-name normalization properties", () => {
  it("arbitrary blank, control, and Unicode applicant fields normalize without throwing or keeping outer whitespace", () => {
    fc.assert(
      fc.property(nullableText, nullableText, (displayName, username) => {
        const row = redemption({ redeemer_display_name: displayName, redeemer_username: username });
        const identity = applicantIdentityFrom(row);
        const cleanDisplay = typeof displayName === "string" && displayName.trim() ? displayName.trim() : null;
        const cleanUsername = typeof username === "string" && username.trim() ? username.trim() : null;
        expect(identity).toEqual({ name: cleanDisplay ?? cleanUsername, username: cleanUsername });
      }),
      { seed: propertySeed(31), numRuns: PROPERTY_RUNS },
    );
  });

  it("pending human applicants never fall back to raw addresses or empty visible names", () => {
    fc.assert(
      fc.property(ethAddress(), nullableText, nullableText, printableUnicodeText(1, 16), (address, displayName, username, id) => {
        const row = redemption({
          id,
          redeemer_address: address,
          redeemer_display_name: displayName,
          redeemer_username: username,
        });
        const item = approvalCenterItemFrom(row, "room-1");
        expect(item).not.toBeNull();
        expect(item?.displayName.trim()).toBeTruthy();
        const cleanDisplay = typeof displayName === "string" && displayName.trim() ? displayName.trim() : null;
        const cleanUsername = typeof username === "string" && username.trim() ? username.trim() : null;
        if (cleanDisplay) expect(item?.displayName).toBe(cleanDisplay);
        else if (cleanUsername) expect(item?.displayName).toBe(cleanUsername);
        else {
          expect(item?.displayName).toBe("协作者");
          expect(item?.displayName).not.toBe(address);
        }
      }),
      { seed: propertySeed(32), numRuns: PROPERTY_RUNS },
    );
  });
});

describe("plain-Chinese error and system notice properties", () => {
  it("unknown arbitrary unlock failures collapse to the fixed plain-Chinese fallback without echoing jargon", () => {
    const unknownError = fc.oneof(
      unicodeText(0, 120).map((message) => new Error(`XMTP 0xdead HTTP 500 ${message}`)),
      fc.constant(null),
      fc.constant(undefined),
      unicodeText(0, 80),
      fc.record({ message: unicodeText(0, 80), code: printableUnicodeText(0, 20) }),
    );
    fc.assert(
      fc.property(unknownError, (error) => {
        const message = xmtpIdentityErrorMessage(error);
        expect(message).toBe("无法解锁本机加密身份，请稍后重试");
        expect(message).not.toMatch(/XMTP|0x|HTTP|PBKDF|AES|private key/iu);
      }),
      { seed: propertySeed(33), numRuns: PROPERTY_RUNS },
    );
  });

  it("every structured unlock error code maps to non-empty plain Chinese without implementation jargon", () => {
    const code = fc.constantFrom(
      "incorrect-password",
      "missing-vault",
      "unsupported-vault",
      "password-too-short",
      "invalid-legacy-identity",
      "identity-save-failed",
    ) as fc.Arbitrary<XmtpIdentityErrorCode>;
    fc.assert(
      fc.property(code, (errorCode) => {
        const message = xmtpIdentityErrorMessage(new XmtpIdentityError(errorCode));
        expect(message.trim().length).toBeGreaterThan(0);
        expect(message).not.toMatch(/XMTP|0x|HTTP|PBKDF|AES|private key/iu);
      }),
      { seed: propertySeed(34), numRuns: PROPERTY_RUNS },
    );
  });

  it("known legacy English system notices localize even with ordinary surrounding whitespace", () => {
    const known = fc.constantFrom(
      ["A participant joined the room.", "有新成员加入了房间。可以发消息欢迎他。"] as const,
      ["A participant left the room.", "有成员离开了房间。"] as const,
      ["Connection error", "连接出现异常，请稍后重试。"] as const,
    );
    const outerWhitespace = fc.stringMatching(/^[ \t\n\r]{0,4}$/u);
    fc.assert(
      fc.property(known, outerWhitespace, outerWhitespace, ([english, chinese], before, after) => {
        expect(localizeSystemMessageText(`${before}${english}${after}`)).toBe(chinese);
      }),
      { seed: propertySeed(35), numRuns: PROPERTY_RUNS },
    );
  });

  it("unknown arbitrary system text passes through unchanged and never crashes the display boundary", () => {
    fc.assert(
      fc.property(unicodeText(0, 120), (content) => {
        fc.pre(!new Set([
          "A participant joined the room.",
          "A participant left the room.",
          "Connection error",
        ]).has(content.trim()));
        expect(localizeSystemMessageText(content)).toBe(content);
      }),
      { seed: propertySeed(36), numRuns: PROPERTY_RUNS },
    );
  });
});
