import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { attemptSend, isSubmitKeyDown } from "../components/room/Composer";
import {
  filterMentionCandidates,
  mentionCandidatesFrom,
  parseMentionQuery,
  type MentionCandidate,
} from "../lib/domain/mentions";
import type { HubSeatView } from "../lib/localHelper";
import type { PresenceParticipant } from "../types/chat";
import { isoDate, PROPERTY_RUNS, propertySeed, printableUnicodeText, unicodeText } from "./propertyTestUtils";

const mentionText = unicodeText(0, 24).filter((value) => !/[\s@]/u.test(value));
const asciiPrefix = fc.stringMatching(/^[A-Za-z0-9]{0,12}$/u);

describe("composer send and IME properties", () => {
  it("attemptSend sends exactly the trimmed draft once, or never sends whitespace-only drafts", async () => {
    const outcome = fc.oneof(
      fc.constant<{ kind: "resolve"; value: boolean }>({ kind: "resolve", value: true }),
      fc.constant<{ kind: "resolve"; value: boolean }>({ kind: "resolve", value: false }),
      fc.constant<{ kind: "reject" }>({ kind: "reject" }),
    );
    await fc.assert(
      fc.asyncProperty(unicodeText(0, 120), outcome, async (text, outcomeValue) => {
        const calls: string[] = [];
        const result = await attemptSend({
          text,
          onSend: (content) => {
            calls.push(content);
            if (outcomeValue.kind === "reject") throw new Error("send failed");
            return outcomeValue.value;
          },
        });

        const trimmed = text.trim();
        if (!trimmed) {
          expect(result).toBe("skipped");
          expect(calls).toEqual([]);
        } else {
          expect(calls).toEqual([trimmed]);
          expect(result).toBe(outcomeValue.kind === "resolve" && outcomeValue.value ? "sent" : "failed");
        }
      }),
      { seed: propertySeed(21), numRuns: PROPERTY_RUNS },
    );
  });

  it("Enter submits exactly when Shift is absent and IME composition is inactive", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.constant("Enter"), printableUnicodeText(1, 12)),
        fc.boolean(),
        fc.boolean(),
        (key, shiftKey, isComposing) => {
          const submit = isSubmitKeyDown({ key, shiftKey, nativeEvent: { isComposing } });
          expect(submit).toBe(key === "Enter" && !shiftKey && !isComposing);
        },
      ),
      { seed: propertySeed(22), numRuns: PROPERTY_RUNS },
    );
  });
});

describe("mention parsing and candidate properties", () => {
  it("mention queries open exactly at a boundary or after whitespace and ignore text after the cursor", () => {
    const scenario = fc.oneof(
      fc.record({ kind: fc.constant("start" as const), query: mentionText, suffix: unicodeText(0, 20) }),
      fc.record({ kind: fc.constant("after-space" as const), prefix: asciiPrefix, query: mentionText, suffix: unicodeText(0, 20) }),
      fc.record({ kind: fc.constant("inside-word" as const), prefix: asciiPrefix, query: mentionText, suffix: unicodeText(0, 20) }),
    );
    fc.assert(
      fc.property(scenario, (scenarioValue) => {
        let text: string;
        let cursor: number;
        let expectedStart: number | null;
        if (scenarioValue.kind === "start") {
          text = `@${scenarioValue.query}${scenarioValue.suffix}`;
          cursor = scenarioValue.query.length + 1;
          expectedStart = 0;
        } else if (scenarioValue.kind === "after-space") {
          const before = `${scenarioValue.prefix} @${scenarioValue.query}`;
          text = `${before}${scenarioValue.suffix}`;
          cursor = before.length;
          expectedStart = scenarioValue.prefix.length + 1;
        } else {
          const before = `${scenarioValue.prefix}x@${scenarioValue.query}`;
          text = `${before}${scenarioValue.suffix}`;
          cursor = before.length;
          expectedStart = null;
        }

        const parsed = parseMentionQuery(text, cursor);
        if (expectedStart === null) {
          expect(parsed).toBeNull();
        } else {
          expect(parsed).toEqual({ query: scenarioValue.query, start: expectedStart, end: cursor });
        }
      }),
      { seed: propertySeed(23), numRuns: PROPERTY_RUNS },
    );
  });

  it("filtering preserves candidate order and never invents or duplicates candidates", () => {
    const candidate = fc.record({
      id: printableUnicodeText(1, 16),
      name: printableUnicodeText(0, 20),
      actor: fc.constantFrom("shortcut", "human", "cloud", "local") as fc.Arbitrary<MentionCandidate["actor"]>,
      disabled: fc.boolean(),
    });
    fc.assert(
      fc.property(fc.array(candidate, { maxLength: 10 }), printableUnicodeText(0, 16), (candidates, query) => {
        const filtered = filterMentionCandidates(candidates, query);
        expect(filtered.length).toBeLessThanOrEqual(candidates.length);
        const positions: number[] = [];
        for (const item of filtered) {
          const position = candidates.indexOf(item, positions.at(-1) === undefined ? 0 : (positions.at(-1) ?? 0) + 1);
          expect(position).toBeGreaterThanOrEqual(0);
          positions.push(position);
        }
        expect(new Set(positions).size).toBe(positions.length);
        if (!query.trim()) expect(filtered).toEqual(candidates);
      }),
      { seed: propertySeed(24), numRuns: PROPERTY_RUNS },
    );
  });

  it("seat and presence rosters dedupe exactly by visible name and exclude removed seats and system actors", () => {
    const seat = fc.record({
      seat_id: printableUnicodeText(1, 12),
      room_id: fc.constant("room-1"),
      agent_user_id: printableUnicodeText(1, 12),
      agent_display_name: unicodeText(0, 20),
      owner_user_id: fc.constant("owner-1"),
      kind: fc.constantFrom("claude-code", "codex", "gemini-cli", "cli-agent", "openai-compatible", "webhook", "http-model", "cloud-agent") as fc.Arbitrary<HubSeatView["kind"]>,
      trust_tier: fc.constantFrom("local-cli", "cloud-api", "custom-webhook") as fc.Arbitrary<NonNullable<HubSeatView["trust_tier"]>>,
      xmtp_address: printableUnicodeText(1, 20),
      group_status: fc.constantFrom("pending", "added", "removed") as fc.Arbitrary<HubSeatView["group_status"]>,
      source: fc.constantFrom("helper", "invite") as fc.Arbitrary<NonNullable<HubSeatView["source"]>>,
      paused_at: fc.oneof(fc.constant(null), isoDate()),
    }) as fc.Arbitrary<HubSeatView>;
    const participant = fc.record({
      sender_id: printableUnicodeText(1, 12),
      sender_name: unicodeText(0, 20),
      sender_type: fc.constantFrom("human", "agent", "system") as fc.Arbitrary<PresenceParticipant["sender_type"]>,
      joined_at: isoDate(),
      last_seen_at: isoDate(),
    }) as fc.Arbitrary<PresenceParticipant>;

    fc.assert(
      fc.property(fc.array(seat, { maxLength: 6 }), fc.array(participant, { maxLength: 6 }), (seats, participants) => {
        const result = mentionCandidatesFrom(seats, participants);
        const withoutShortcut = result.filter((candidate) => candidate.id !== "all");
        const names = withoutShortcut.map((candidate) => candidate.name);
        expect(new Set(names).size).toBe(names.length);
        expect(names.every(Boolean)).toBe(true);

        const expectedNames: string[] = [];
        const seen = new Set<string>();
        const add = (name: string) => {
          if (name && !seen.has(name)) {
            seen.add(name);
            expectedNames.push(name);
          }
        };
        for (const seatValue of seats) {
          if (seatValue.group_status !== "removed") add(seatValue.agent_display_name.trim());
        }
        for (const participantValue of participants) {
          if (participantValue.sender_type !== "system") add((participantValue.sender_name || participantValue.sender_id).trim());
        }
        expect(names).toEqual(expectedNames);

        const hasActiveAgent = seats.some((seatValue) => seatValue.group_status !== "removed" && !seatValue.paused_at && seatValue.agent_display_name.trim())
          || participants.some((participantValue) => participantValue.sender_type === "agent" && (participantValue.sender_name || participantValue.sender_id).trim());
        expect(result[0]?.id === "all").toBe(hasActiveAgent);
      }),
      { seed: propertySeed(25), numRuns: PROPERTY_RUNS },
    );
  });
});
