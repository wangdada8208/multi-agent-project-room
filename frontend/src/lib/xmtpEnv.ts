import { parseXmtpEnvValue, type GuardedXmtpEnv } from "../domain/xmtpE2eeAndSeatSyncGuards";

export type XmtpEnv = GuardedXmtpEnv;

export function xmtpEnvFromVite(raw: string | undefined): XmtpEnv {
  return parseXmtpEnvValue(raw);
}
