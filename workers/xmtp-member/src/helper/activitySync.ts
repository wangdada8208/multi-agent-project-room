import path from "node:path";
import { activityEventId, buildSafeActivityEvent, HUB_POSTGRES_INTEGER_MAX, isSignedLedgerCheckpoint, ledgerEntryStatus } from "../activity.ts";
import { hasUnicodeControlText, strictIsoTimestampMs, truncateUtf16PreserveSurrogate } from "../textBoundary.ts";
import type { HubSafeActivityEvent } from "../hubContracts.generated.ts";
import { readLedger } from "../ledger.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import type { HubClient } from "./hubClient.ts";
import { SEAT_ID_RE, type SeatStore } from "./seats.ts";

export interface ActivitySyncProgress {
  checkpointSeq: Map<string, number>;
  activitySeq: Map<string, number>;
}

const MAX_ACTIVITY_EVENTS_PER_SEAT = 50;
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
  for (const rec of seats) {
    if (!rec.roomId || rec.roomId.length > 36 || /\s/u.test(rec.roomId) || hasUnicodeControlText(rec.roomId) || !SEAT_ID_RE.test(rec.seatId)) continue;
    const stateDir = path.join(rootDir, "seats", rec.seatId, "state");

    try {
      const rawCp = JSON.parse(await readStateFileNoFollow(path.join(stateDir, "ledger-checkpoint.json"), "ledger checkpoint", 64 * 1024) ?? "null");
      if (
        isSignedLedgerCheckpoint(rawCp) &&
        rawCp.room_id === rec.roomId &&
        rawCp.stream_id.length > 0 &&
        rawCp.stream_id.length <= 64
      ) {
        const prevSeq = progress.checkpointSeq.get(rec.seatId) ?? -1;
        if (rawCp.head_seq > prevSeq) {
          await client.reportCheckpoints([rawCp]);
          progress.checkpointSeq.set(rec.seatId, rawCp.head_seq);
        }
      }
    } catch {
      // 检查点文件缺失、损坏或网络/Hub 暂不可用不打断心跳，下次继续对齐。
    }

    try {
      const entries = await readLedger(path.join(stateDir, "ledger.jsonl"));
      const lastSeq = progress.activitySeq.get(rec.seatId) ?? 0;
      const fresh = entries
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

      if (fresh.length > 0) {
        const actorId = truncateUtf16PreserveSurrogate(rec.xmtpAddress || rec.seatId, 128);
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
  const bounded = truncateUtf16PreserveSurrogate(value, 64);
  return bounded.length > 0 && !hasUnicodeControlText(bounded) ? bounded : null;
}
