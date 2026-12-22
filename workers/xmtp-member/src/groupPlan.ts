import type { SeatPeer as HubSeatPeer } from "./hubContracts.generated.js";
import { isXmtpPeerAddress } from "./groupMembers.ts";
import { HUB_REQUEST_TIMEOUT_MS, HubResponseBadJsonError, HubResponseTooLargeError, closeResponseBody, hubRequestInit, isHttpOrigin, readJsonResponseBounded } from "./hubHttp.ts";
import { isPrintableAsciiText } from "./textBoundary.ts";

export type GroupPlan =
  | { action: "use"; groupId: string; source: "env" | "hub" }
  | { action: "create" }
  | { action: "none" };

const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;

export function isXmtpGroupId(value: string): boolean {
  if (typeof value !== "string") return false;
  return XMTP_GROUP_ID_RE.test(value);
}

export function resolveGroupPlan(input: {
  envGroupId?: string;
  hubGroupId?: string | null;
  peerAddresses: string[];
}): GroupPlan {
  if (!Array.isArray(input.peerAddresses)) throw new Error("invalid_xmtp_peer_address");
  assertDensePeerAddresses(input.peerAddresses);
  for (const peer of input.peerAddresses) {
    if (!isXmtpPeerAddress(peer)) throw new Error("invalid_xmtp_peer_address");
  }
  if (input.envGroupId !== undefined && typeof input.envGroupId !== "string") throw new Error("invalid_xmtp_group_id");
  if (input.hubGroupId !== undefined && input.hubGroupId !== null && typeof input.hubGroupId !== "string") throw new Error("invalid_xmtp_group_id");
  const envId = (input.envGroupId || "").trim();
  if (envId && !isXmtpGroupId(envId)) throw new Error("invalid_xmtp_group_id");
  if (envId) return { action: "use", groupId: envId, source: "env" };
  const hubId = (input.hubGroupId || "").trim();
  if (hubId && !isXmtpGroupId(hubId)) throw new Error("invalid_xmtp_group_id");
  if (hubId) return { action: "use", groupId: hubId, source: "hub" };
  if (input.peerAddresses.length > 0) return { action: "create" };
  return { action: "none" };
}

export type SeatPeer = Pick<HubSeatPeer, "agent_display_name" | "xmtp_address">
  & Partial<Pick<HubSeatPeer, "kind" | "trust_tier">>;

const HUB_ROOM_ID_MAX_CHARS = 128;
const HUB_ROOM_ID_CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;
const HUB_ROOM_ID_INVISIBLE_CHARS = /[\p{Cf}\p{Zl}\p{Zp}]/u;
function hubRoomIdPathSegment(hubRoomId: string): string {
  if (typeof hubRoomId !== "string" || hubRoomId.length === 0 || /^\.{1,2}$/.test(hubRoomId) ||
      HUB_ROOM_ID_INVISIBLE_CHARS.test(hubRoomId) ||
      hubRoomId.length > HUB_ROOM_ID_MAX_CHARS || HUB_ROOM_ID_CONTROL_CHARS.test(hubRoomId)) {
    throw new Error("invalid_hub_room_id");
  }
  return encodeURIComponent(hubRoomId);
}

const MAX_HUB_SEAT_PEERS = 256;
const SEAT_PEER_NAME_MAX_CHARS = 128;
const SEAT_PEER_NAME_CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;
const SEAT_PEER_NAME_INVISIBLE_CHARS = /[\p{Cf}\p{Zl}\p{Zp}]/u;

function validHubSeatPeerName(value: string): boolean {
  return value.trim().length > 0 &&
    [...value].length <= SEAT_PEER_NAME_MAX_CHARS &&
    !SEAT_PEER_NAME_CONTROL_CHARS.test(value) &&
    !SEAT_PEER_NAME_INVISIBLE_CHARS.test(value);
}

function validSeatPeerOwnFields(data: unknown[]): boolean {
  for (let i = 0; i < data.length; i += 1) {
    if (!Object.hasOwn(data, i)) return false;
    const item = data[i];
    if (!item || typeof item !== "object" || Array.isArray(item)) return false;
    if (!Object.hasOwn(item, "xmtp_address") || !Object.hasOwn(item, "agent_display_name")) return false;
  }
  return true;
}

/** 拉取本房席位名单（连环护栏用于区分人/Agent 发言者）。Hub 无此接口或失败时返回 null，调用方保持旧名单。 */
export async function fetchHubSeatPeers(input: {
  hubBaseUrl: string;
  hubRoomId: string;
  hubToken: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}): Promise<SeatPeer[] | null> {
  const fetchFn = input.fetchImpl ?? fetch;
  const roomPath = hubRoomIdPathSegment(input.hubRoomId);
  if (typeof input.hubBaseUrl !== "string" || !isHttpOrigin(input.hubBaseUrl)) return null;
  if (!isPrintableAsciiText(input.hubToken)) return null;
  if (typeof input.hubToken !== "string" || /[\r\n\0]/.test(input.hubToken)) return null;
  const url = `${input.hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${roomPath}/seat-peers`;
  try {
    const resp = await fetchFn(url, hubRequestInit({
      headers: { Authorization: `Bearer ${input.hubToken}` },
    }, input.timeoutMs ?? HUB_REQUEST_TIMEOUT_MS));
    if (!resp.ok) {
      void closeResponseBody(resp);
      return null;
    }
    const data = await readJsonResponseBounded(resp);
    if (!Array.isArray(data)) return null;
    if (data.length > MAX_HUB_SEAT_PEERS) return null;
    if (!validSeatPeerOwnFields(data)) return null;
    if (!data.every(
      (p): p is SeatPeer =>
        p && typeof p.xmtp_address === "string" && typeof p.agent_display_name === "string"
          && isXmtpPeerAddress(p.xmtp_address) && validHubSeatPeerName(p.agent_display_name)
    )) return null;
    if (!validOptionalSeatPeerFields(data)) return null;
    const peers = new Map<string, SeatPeer>();
    for (const peer of data) {
      const previous = peers.get(peer.xmtp_address);
      if (previous && previous.agent_display_name !== peer.agent_display_name) return null;
      if (previous && (previous.kind !== peer.kind || previous.trust_tier !== peer.trust_tier)) return null;
      if (!previous) peers.set(peer.xmtp_address, peer);
    }
    return [...peers.values()];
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
  const roomPath = hubRoomIdPathSegment(input.hubRoomId);
  if (typeof input.hubBaseUrl !== "string" || !isHttpOrigin(input.hubBaseUrl)) throw new Error("invalid_hub_origin");
  if (!isPrintableAsciiText(input.hubToken)) throw new Error("invalid_hub_token");
  if (typeof input.hubToken !== "string" || /[\r\n\0]/.test(input.hubToken)) throw new Error("invalid_hub_token");
  const url = `${input.hubBaseUrl.replace(/\/$/, "")}/api/v1/rooms/${roomPath}`;
  let resp: Response;
  try {
    resp = await fetchFn(url, hubRequestInit({ headers: { Authorization: `Bearer ${input.hubToken}` } }, input.timeoutMs ?? HUB_REQUEST_TIMEOUT_MS));
  } catch { throw new Error("hub_room_request_failed"); }
  if (!resp.ok) {
    void closeResponseBody(resp);
    throw new Error(`Failed to read hub room: HTTP status ${resp.status}`);
  }
  const data: any = await readJsonResponseBounded(resp).catch((e: unknown) => {
    if (e instanceof HubResponseTooLargeError || e instanceof HubResponseBadJsonError) throw e;
    throw new Error("hub_response_read_failed");
  });
  const id = data?.room?.xmtp_group_id;
  const room = ownHubRoom(data, data?.room) ? data?.room : null;
  if (!room || typeof room !== "object" || Array.isArray(room)) throw new Error("invalid_hub_room_response");
  if (id === null) return null;
  if (typeof id !== "string" || !isXmtpGroupId(id)) throw new Error("invalid_xmtp_group_id");
  return typeof id === "string" && id.length > 0 ? id : null;
}

function ownHubRoom(d: unknown, r: unknown): boolean {
  return Boolean(d && typeof d === "object" && Object.hasOwn(d, "room") && r && typeof r === "object" && Object.hasOwn(r, "xmtp_group_id"));
}

function assertDensePeerAddresses(peers: string[]): void {
  for (let i = 0; i < peers.length; i += 1) {
    if (!Object.hasOwn(peers, i)) throw new Error("invalid_xmtp_peer_address");
  }
}

function validOptionalSeatPeerFields(data: SeatPeer[]): boolean {
  return data.every(
    (p) => (p.kind === undefined || typeof p.kind === "string")
      && (p.trust_tier === undefined || typeof p.trust_tier === "string")
  );
}
