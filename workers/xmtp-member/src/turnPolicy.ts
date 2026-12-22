import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

export interface TurnPolicyInput {
  text: string;
  selfName: string;
  participants: string[];
  peerNames?: string[];
  turnIndex: number;
}

export interface TurnDecision {
  reply: boolean;
  reason: "mentioned" | "turn" | "not_this_turn";
}

const WORD_OR_HYPHEN_RE = /[\p{L}\p{N}_-]/u;
const BROADCAST_MENTION_RE = /(?:^|[^\w])@(?:all|全体)(?![\p{L}\p{N}_-])/iu;

function hasBroadcastMention(text: string): boolean { return BROADCAST_MENTION_RE.test(text); }
function isSelfDirectlyMentioned(text: string, trimmedSelf: string, participants: string[], peerNames?: string[]): boolean {
const candidates: string[] = [], seenLower = new Set<string>();
for (const raw of cleanTurnNames(trimmedSelf, participants, peerNames)) {
const name = raw.trim(); if (!name) continue;
const lower = name.toLowerCase(); if (seenLower.has(lower)) continue;
seenLower.add(lower); candidates.push(name);
}
candidates.sort((a, b) => b.length - a.length); const selfLower = trimmedSelf.toLowerCase(); let pos = 0;
while (pos < text.length) {
const atIdx = text.indexOf("@", pos); if (atIdx === -1) break;
if (atIdx > 0 && /\w/.test(text[atIdx - 1])) { pos = atIdx + 1; continue; }
let matchedCandidate: string | null = null;
for (const candidate of candidates) {
const endIdx = atIdx + 1 + candidate.length; if (endIdx > text.length) continue;
if (text.slice(atIdx + 1, endIdx).toLowerCase() !== candidate.toLowerCase()) continue;
if (endIdx < text.length && WORD_OR_HYPHEN_RE.test(text[endIdx])) continue;
matchedCandidate = candidate; break;
}
if (matchedCandidate !== null) {
if (matchedCandidate.toLowerCase() === selfLower) { return true; }
pos = atIdx + 1 + matchedCandidate.length;
} else { pos = atIdx + 1; }
}
return false;
}

export function decideReply(input: TurnPolicyInput): TurnDecision {
  if (!validTurnInput(input)) return { reply: false, reason: "not_this_turn" };
  const { selfName, participants, peerNames, turnIndex } = input;
  const text = input.text.replace(new RegExp(HIDDEN_IDENTIFIER_RE, "gu"), (char) => /[\t\r\n]/.test(char) ? char : "_");
  const trimmedSelf = isHiddenSelf(selfName.trim()) ? "" : selfName.trim();
  if (trimmedSelf.length > 0 && isSelfDirectlyMentioned(text, trimmedSelf, participants, peerNames)) { return { reply: true, reason: "mentioned" }; }
  if (hasBroadcastMention(text)) { return { reply: true, reason: "mentioned" }; }

  if (trimmedSelf.length === 0) {
    return { reply: false, reason: "not_this_turn" };
  }

  if (participants.length > 0 && Number.isSafeInteger(turnIndex) && turnIndex >= 0) {
    const safeTurnIndex = Number.isSafeInteger(turnIndex) && turnIndex >= 0 ? turnIndex : 0;
    const hit = matchTrimmedTurn(participants[safeTurnIndex % participants.length], trimmedSelf);
    if (hit !== null) return hit;
    const currentParticipant = participants[safeTurnIndex % participants.length];
    if (currentParticipant.toLowerCase() === selfName.toLowerCase()) {
      return { reply: true, reason: "turn" };
    }
  }

  return { reply: false, reason: "not_this_turn" };
}

function matchTrimmedTurn(raw: unknown, trimmedSelf: string): TurnDecision | null {
  if (typeof raw !== "string") return { reply: false, reason: "not_this_turn" };
  return raw.trim().toLowerCase() === trimmedSelf.toLowerCase() ? { reply: true, reason: "turn" } : null;
}

function cleanTurnNames(self: string, participants: unknown[], peers?: unknown[]): string[] {
  return [self, ...participants, ...(Array.isArray(peers) ? peers : [])].filter((x): x is string => typeof x === "string");
}

function isHiddenSelf(name: string): boolean {
  return HIDDEN_IDENTIFIER_RE.test(name);
}

function validTurnInput(input: unknown): input is TurnPolicyInput {
  return Boolean(input && typeof input === "object"
    && typeof Reflect.get(input, "text") === "string"
    && typeof Reflect.get(input, "selfName") === "string"
    && Array.isArray(Reflect.get(input, "participants")));
}
