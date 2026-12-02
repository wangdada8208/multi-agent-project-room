import { gcm } from "@noble/ciphers/aes";
import { hkdf } from "@noble/hashes/hkdf";
import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, hexToBytes } from "viem";

const DRAFT_KEY_PREFIX = "mapr-draft-v1";
const encoder = new TextEncoder();
const decoder = new TextDecoder();

export interface DraftScope {
  roomId: string;
  identityAddress: string;
}

type DraftStorage = Pick<Storage, "getItem" | "setItem" | "removeItem" | "key" | "length">;

export function draftStorageKey(scope: DraftScope): string {
  return `${DRAFT_KEY_PREFIX}:${scope.roomId}:${scope.identityAddress.toLowerCase()}`;
}

function draftStorage(): Storage | undefined {
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

function isHex(value: unknown): value is `0x${string}` {
  return typeof value === "string" && /^0x(?:[0-9a-f]{2})+$/i.test(value);
}

function decryptDraft(raw: string, key: Uint8Array): string {
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || !("v" in parsed) || (parsed.v !== 1 && parsed.v !== 2)
    || !("iv" in parsed) || !isHex(parsed.iv) || !("ct" in parsed) || !isHex(parsed.ct)) {
    throw new Error("Invalid draft record");
  }
  return decoder.decode(gcm(key, hexToBytes(parsed.iv)).decrypt(hexToBytes(parsed.ct)));
}

export function openEncryptedDraft(scope: DraftScope, material: string | null, storage: DraftStorage | undefined = draftStorage()) {
  if (!material || !storage) return null;
  const key = hkdf(sha256, encoder.encode(material),
    encoder.encode(`mapr-draft:${scope.identityAddress.toLowerCase()}`), encoder.encode(`room:${scope.roomId}`), 32);
  const baseKey = draftStorageKey(scope);
  const revisionPrefix = `${baseKey}:revision:`;
  const candidates = [baseKey];
  for (let index = 0; index < storage.length; index += 1) {
    const candidate = storage.key(index);
    if (candidate?.startsWith(revisionPrefix)) candidates.push(candidate);
  }

  let observed = new Map<string, string>();
  const recovered = new Set<string>();
  for (const candidate of candidates.sort()) {
    const raw = storage.getItem(candidate);
    if (raw === null) continue;
    try {
      recovered.add(decryptDraft(raw, key));
      observed.set(candidate, raw);
    } catch {
      if (storage.getItem(candidate) === raw) storage.removeItem(candidate);
    }
  }

  const text = [...recovered].join("\n\n");
  let lastText = text;
  return {
    text,
    conflicted: recovered.size > 1,
    save(nextText: string) {
      if (nextText === lastText) return;
      const next = new Map<string, string>();
      if (nextText) {
        // Each revision owns its storage key. Concurrent editors can only retire
        // revisions they have actually loaded or written.
        const revision = `${Date.now()}-${crypto.randomUUID()}`;
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const ct = gcm(key, iv).encrypt(encoder.encode(nextText));
        const raw = JSON.stringify({ v: 2, iv: bytesToHex(iv), ct: bytesToHex(ct) });
        const revisionKey = revisionPrefix + revision;
        storage.setItem(revisionKey, raw);
        next.set(revisionKey, raw);
      }
      for (const [revisionKey, raw] of observed) {
        if (storage.getItem(revisionKey) === raw) storage.removeItem(revisionKey);
      }
      observed = next;
      lastText = nextText;
    },
    close() {
      key.fill(0);
    },
  };
}
