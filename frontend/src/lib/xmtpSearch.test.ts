import { describe, expect, it } from "vitest";
import { extractXmtpMessageText, searchXmtpHistory, XMTP_SEARCH_PAGE_SIZE } from "./xmtpSearch";

const now = Date.parse("2026-11-20T12:00:00Z");

function entry(id: string, timestamp = now, senderInboxId = "inbox-a") {
  return { id, content: "Hello MAPR", createdAt: new Date(timestamp).toISOString(), senderInboxId };
}

describe("searchXmtpHistory", () => {
  it("returns no matches for a blank query", () => {
    expect(searchXmtpHistory([entry("m1")], "   ").matches).toEqual([]);
  });

  it("includes loaded history from eight days ago and filters by sender", () => {
    const eightDaysAgo = now - 8 * 24 * 60 * 60 * 1000;
    const { matches, range } = searchXmtpHistory([entry("old", eightDaysAgo), entry("new", now, "inbox-b")], "mapr", "inbox-a");
    expect(matches.map(({ id }) => id)).toEqual(["old"]);
    expect(range).toEqual({ count: 2, oldest: eightDaysAgo, newest: now });
  });

  it("searches the 2,001st message and returns every hit for pagination", () => {
    const entries = Array.from({ length: 2001 }, (_, index) => entry(`m${index}`, now + index));
    const { matches, range } = searchXmtpHistory(entries, "mapr");
    expect(range?.count).toBe(2001);
    expect(matches.slice(0, XMTP_SEARCH_PAGE_SIZE).at(-1)?.id).toBe("m1901");
    expect(matches.slice(XMTP_SEARCH_PAGE_SIZE)[0]?.id).toBe("m1900");
    expect(matches.at(-1)?.id).toBe("m0");
  });
});

describe("extractXmtpMessageText", () => {
  it("passes through plain text content", () => {
    expect(extractXmtpMessageText({ content: "hello" })).toEqual({ text: "hello" });
  });

  it("extracts inner text and reference id from a text reply", () => {
    const message = {
      content: { referenceId: "ref-9", content: "reply body" },
    };
    expect(extractXmtpMessageText(message)).toEqual({ text: "reply body", replyToId: "ref-9" });
  });

  it("falls back gracefully for replies wrapping non-text content", () => {
    const message = {
      content: { referenceId: "ref-1", content: { kind: "attachment" } },
      fallback: "sent an attachment",
    };
    expect(extractXmtpMessageText(message)).toEqual({ text: "sent an attachment", replyToId: "ref-1" });
  });

  it("returns null for non-text non-reply content types", () => {
    expect(extractXmtpMessageText({ content: { action: "added" } })).toBeNull();
    expect(extractXmtpMessageText({ content: undefined })).toBeNull();
    expect(extractXmtpMessageText({ content: null })).toBeNull();
  });
});
