import path from "node:path";
import { privateKeyToAccount } from "viem/accounts";
import { activityEventId, buildSafeActivityEvent, HUB_POSTGRES_INTEGER_MAX, isSignedLedgerCheckpoint, ledgerEntryStatus, verifyLedgerCheckpoint } from "../activity.ts";
import { hasUnicodeControlText, HIDDEN_IDENTIFIER_RE, strictIsoTimestampMs, truncateUtf16PreserveSurrogate } from "../textBoundary.ts";
import type { HubSafeActivityEvent } from "../hubContracts.generated.ts";
import { verifyLedgerSnapshot as verifyLedger, type LedgerEntry } from "../ledger.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import type { HubClient } from "./hubClient.ts";
import { SEAT_ID_RE, type SeatStore } from "./seats.ts";
import type { SeatRecord } from "./types.ts";

export interface ActivitySyncProgress {
  checkpointSeq: Map<string, number>;
  activitySeq: Map<string, number>;
}

const XMTP_PRIVATE_KEY_RE = /^0x[0-9a-fA-F]{64}$/;

function seatLedgerSigner(seat: SeatRecord): string | null {
  if (!XMTP_PRIVATE_KEY_RE.test(seat.xmtpWalletKey)) return null;
  try {
    return privateKeyToAccount(seat.xmtpWalletKey as `0x${string}`).address.toLowerCase();
  } catch {
    return null;
  }
}

const MAX_ACTIVITY_EVENTS_PER_SEAT = 50;

function freshLedgerActivityEntries(entries: LedgerEntry[], lastSeq: number) {
  return entries
    .filter(
      (e): e is typeof e & { seq: number; entry_hash: string } =>
        strictIsoTimestampMs(e.at) !== null &&
        typeof e.seq === "number" &&
        Number.isInteger(e.seq) &&
        e.seq > lastSeq &&
        e.seq <= HUB_POSTGRES_INTEGER_MAX &&
        typeof e.entry_hash === "string" &&
        e.entry_hash.length > 0 &&
        LEDGER_ENTRY_HASH_RE.test(e.entry_hash)
    )
    .sort((a, b) => a.seq - b.seq)
    .slice(0, MAX_ACTIVITY_EVENTS_PER_SEAT);
}

async function verifyAnchoredCheckpointLedger(
  ledgerFile: string,
  baseSigner: string,
  anchor: { head_seq: number; head_hash: string },
) {
  const verification = await verifyLedger(ledgerFile, { baseSigner, anchoredCheckpoint: anchor });
  if (!verification.ok) throw new Error("checkpoint ledger verification failed");
  return verification;
}

/**
 * WP4：把各席位本机账本里的安全元数据事件与签名检查点增量上报给 Hub。
 * 严格只发白名单元数据与签名链头（绝不带 params/正文/params_hash）；
 * 单个席位报错不阻断其它席位或心跳，只有上传成功才推进游标。
 */
export async function syncSeatActivityToHub(
  rootDir: string,
  store: SeatStore,
  client: HubClient,
  progress: ActivitySyncProgress
): Promise<void> {
  const seats = await store.list();
  const liveSeatIds = new Set(seats.map((rec) => rec.seatId));
  for (const cursors of [progress.checkpointSeq, progress.activitySeq]) {
    for (const seatId of cursors.keys()) if (!liveSeatIds.has(seatId)) cursors.delete(seatId);
  }
  for (const cursors of [progress.checkpointSeq, progress.activitySeq]) {
    for (const [seatId, seq] of cursors.entries()) {
      if (typeof seq !== "number" || !Number.isInteger(seq) || seq < 0) cursors.delete(seatId);
    }
    for (const [seatId, seq] of cursors.entries()) {
      if (seq > HUB_POSTGRES_INTEGER_MAX) cursors.delete(seatId);
    }
  }
  const seenSeatIds = new Set<string>();
  for (const rec of seats) {
    if (!rec.roomId || rec.roomId.length > 36 || /\s/u.test(rec.roomId) || hasUnicodeControlText(rec.roomId) || !SEAT_ID_RE.test(rec.seatId)) continue;
    if (seenSeatIds.has(rec.seatId)) continue;
    seenSeatIds.add(rec.seatId);
    if (rec.roomId === "." || rec.roomId === ".." || HIDDEN_IDENTIFIER_RE.test(rec.roomId)) continue;
    const stateDir = path.join(rootDir, "seats", rec.seatId, "state");
    const ledgerSigner = seatLedgerSigner(rec);
    if (!ledgerSigner) continue;
    const ledgerFile = path.join(stateDir, "ledger.jsonl");
    let ledgerVerification: Awaited<ReturnType<typeof verifyLedger>> | undefined;

    try {
      const rawCp = JSON.parse(await readStateFileNoFollow(path.join(stateDir, "ledger-checkpoint.json"), "ledger checkpoint", 64 * 1024) ?? "null");
      const checkpointVerification = isSignedLedgerCheckpoint(rawCp)
        ? await verifyLedgerCheckpoint(rawCp, ledgerSigner)
        : { ok: false as const };
      if (
        isSignedLedgerCheckpoint(rawCp) &&
        checkpointVerification.ok &&
        rawCp.room_id === rec.roomId &&
        rawCp.stream_id === ledgerSigner &&
        rawCp.stream_id.length > 0 &&
        rawCp.stream_id.length <= 64
      ) {
        const prevSeq = progress.checkpointSeq.get(rec.seatId) ?? -1;
        if (rawCp.head_seq > prevSeq) {
          ledgerVerification = await verifyAnchoredCheckpointLedger(ledgerFile, ledgerSigner, rawCp);
          await client.reportCheckpoints([rawCp]);
          progress.checkpointSeq.set(rec.seatId, rawCp.head_seq);
        }
      }
    } catch {
      // 检查点文件缺失、损坏或网络/Hub 暂不可用不打断心跳，下次继续对齐。
    }

    try {
      const verification = ledgerVerification ?? await verifyLedger(ledgerFile, { baseSigner: ledgerSigner });
      const entries = verification.entries;
      const lastSeq = progress.activitySeq.get(rec.seatId) ?? 0;
      const fresh = freshLedgerActivityEntries(entries, lastSeq);

      if (fresh.length > 0) {
        const rawActor = typeof rec.xmtpAddress === "string" && rec.xmtpAddress && !hasUnicodeControlText(rec.xmtpAddress)
          ? rec.xmtpAddress
          : rec.seatId;
        const actorId = truncateUtf16PreserveSurrogate(rawActor, 128);
        const batch: HubSafeActivityEvent[] = fresh.map((entry) => {
          const parsedMs = strictIsoTimestampMs(entry.at) as number;
          const safe = buildSafeActivityEvent({
            id: activityEventId(rec.seatId, entry.seq, entry.entry_hash),
            room_id: rec.roomId,
            actor_kind: "agent",
            actor_id: actorId,
            kind: entry.kind,
            status: ledgerEntryStatus(entry),
            subject_id: optionalActivitySubject(entry.request_id),
            now: new Date(parsedMs),
          });
          return { ...safe, stream_seq: entry.seq };
        });
        await client.reportActivity(batch);
        progress.activitySeq.set(rec.seatId, fresh[fresh.length - 1].seq);
      }
    } catch {
      // 账本不存在或上传失败时不推进 activitySeq，下一轮幂等重传。
    }
  }
}

const LEDGER_ENTRY_HASH_RE = /^[0-9a-f]{64}$/;

function optionalActivitySubject(value: unknown): string | null {
  if (typeof value !== "string" || value.length === 0) return null;
  if (hasUnicodeControlText(value)) return null;
  const bounded = truncateUtf16PreserveSurrogate(value, 64);
  return bounded.length > 0 && !HIDDEN_IDENTIFIER_RE.test(bounded) ? bounded : null;
}
