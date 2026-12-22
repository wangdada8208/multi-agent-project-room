import type { LedgerEntry } from "./ledger.ts";
import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

export interface ScoreboardItem {
  peer: string;
  accepted: number;
  rejected: number;
}

export const SCOREBOARD_MAX_PEERS = 512;
const SCOREBOARD_PEER_MAX_BYTES = 256;
const CONTROL_OR_WHITESPACE_RE = /[\p{C}\s]/u;

function usableScoreboardPeer(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 &&
    Buffer.byteLength(value, "utf8") <= SCOREBOARD_PEER_MAX_BYTES &&
    !CONTROL_OR_WHITESPACE_RE.test(value);
}

export function scoreboard(entries:LedgerEntry[]):ScoreboardItem[]{
  const map=new Map<string,C>();entries=ce(entries);
  for (const entry of entries) {
    if (entry.kind !== "verdict_sent") continue;
    if (!usableScoreboardPeer(entry.peer)) continue;
    const peer = entry.peer.toLowerCase();
    const curr = map.get(peer) || { accepted: 0, rejected: 0 };
    if (entry.reason === "accepted") {
      curr.accepted += 1;
    } else if (entry.reason === "rejected") {
      curr.rejected += 1;
    }
    map.set(peer, curr);
  }

  const result: ScoreboardItem[] = [];
  for (const [peer, counts] of map.entries()) {
    result.push({
      peer,
      accepted: counts.accepted,
      rejected: counts.rejected,
    });
  }

  // 排序：优先按 accepted 降序，其次按 rejected 升序，最后按 peer 字典序
  return result.sort((a, b) => {
    if (b.accepted !== a.accepted) {
      return b.accepted - a.accepted;
    }
    if (a.rejected !== b.rejected) {
      return a.rejected - b.rejected;
    }
    if (a.peer < b.peer) return -1;
    if (a.peer > b.peer) return 1;
    return 0;
  }).slice(0, SCOREBOARD_MAX_PEERS);
}

type C={accepted:number;rejected:number};
function ce(raw: LedgerEntry[]): LedgerEntry[] {
  return (Array.isArray(raw) ? raw : []).filter(
    (entry) => Boolean(entry) && typeof entry === "object" &&
      Object.hasOwn(entry, "kind") && Object.hasOwn(entry, "peer") && Object.hasOwn(entry, "reason") &&
      (entry.kind !== "verdict_sent" || entry.reason === "accepted" || entry.reason === "rejected") &&
      (entry.kind !== "verdict_sent" || typeof entry.peer !== "string" || !HIDDEN_IDENTIFIER_RE.test(entry.peer))
  );
}
