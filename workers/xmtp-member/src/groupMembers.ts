const XMTP_PEER_ADDRESS_RE = /^0x[0-9a-f]{40}$/;

export function isXmtpPeerAddress(value: unknown): value is string {
  return typeof value === "string" && XMTP_PEER_ADDRESS_RE.test(value);
}

function normalizePeerAddress(value: unknown): string {
  const address = typeof value === "string" ? value.toLowerCase() : "";
  if (!isXmtpPeerAddress(address)) throw new Error("invalid_xmtp_peer_address");
  return address;
}

export function missingMembers(present: string[], wanted: string[]): string[] {
  if (!Array.isArray(present) || !Array.isArray(wanted)) throw new Error("invalid_xmtp_peer_address");
  for (const peer of [...present, ...wanted]) normalizePeerAddress(peer);
  const have = new Set(present.map((a) => a.toLowerCase()));
  const out: string[] = [];
  const emitted = new Set<string>();
  for (const raw of wanted) {
    const address = raw.toLowerCase();
    if (!have.has(address) && !emitted.has(address)) {
      emitted.add(address);
      out.push(address);
    }
  }
  return out;
}
