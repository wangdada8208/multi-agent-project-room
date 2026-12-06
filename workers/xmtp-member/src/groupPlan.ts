import type { SeatPeer as HubSeatPeer } from "./hubContracts.generated.js";
import { HUB_REQUEST_TIMEOUT_MS, closeResponseBody, hubRequestInit, readJsonResponseBounded } from "./hubHttp.ts";

export type GroupPlan =
  | { action: "use"; groupId: string; source: "env" | "hub" }
  | { action: "create" }
  | { action: "none" };

export function resolveGroupPlan(input: {
  envGroupId?: string;
  hubGroupId?: string | null;
  peerAddresses: string[];
}): GroupPlan {
  const envId = (input.envGroupId || "").trim();
  if (envId) return { action: "use", groupId: envId, source: "env" };
  const hubId = (input.hubGroupId || "").trim();
  if (hubId) return { action: "use", groupId: hubId, source: "hub" };
  if (input.peerAddresses.length > 0) return { action: "create" };
  return { action: "none" };
}

export type SeatPeer = Pick<HubSeatPeer, "agent_display_name" | "xmtp_address">
  & Partial<Pick<HubSeatPeer, "kind" | "trust_tier">>;

/** 拉取本房席位名单（连环护栏用于区分人/Agent 发言者）。Hub 无此接口或失败时返回 null，调用方保持旧名单。 */
export async function fetchHubSeatPeers(input: {
  hubBaseUrl: string;
  hubRoomId: string;
  hubToken: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}): Promise<SeatPeer[] | null> {
  const fetchFn = input.fetchImpl ?? fetch;
  const url = `${input.hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${input.hubRoomId}/seat-peers`;
  try {
    const resp = await fetchFn(url, hubRequestInit({
      headers: { Authorization: `Bearer ${input.hubToken}` },
    }, input.timeoutMs ?? HUB_REQUEST_TIMEOUT_MS));
    if (!resp.ok) {
      void closeResponseBody(resp);
      return null;
    }
    const data: any = await readJsonResponseBounded(resp);
    if (!Array.isArray(data)) return null;
    return data.filter(
      (p): p is SeatPeer =>
        p && typeof p.xmtp_address === "string" && typeof p.agent_display_name === "string"
    );
  } catch {
    return null;
  }
}

export async function fetchHubGroupId(input: {
  hubBaseUrl: string;
  hubRoomId: string;
  hubToken: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}): Promise<string | null> {
  const fetchFn = input.fetchImpl ?? fetch;
  const url = `${input.hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${input.hubRoomId}`;
  const resp = await fetchFn(url, hubRequestInit({
    headers: { Authorization: `Bearer ${input.hubToken}` },
  }, input.timeoutMs ?? HUB_REQUEST_TIMEOUT_MS));
  if (!resp.ok) {
    void closeResponseBody(resp);
    throw new Error(`Failed to read hub room: HTTP status ${resp.status}`);
  }
  const data: any = await readJsonResponseBounded(resp);
  const id = data?.room?.xmtp_group_id;
  return typeof id === "string" && id.length > 0 ? id : null;
}
