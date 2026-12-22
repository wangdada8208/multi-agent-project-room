import { readCredentialFileNoFollow } from "../accounts.ts";
import { hasUnicodeControlText, isPrintableAsciiText } from "../textBoundary.ts";

export async function readGoogleCredentials(credentialPath: string): Promise<Record<string, unknown>> {
  if (typeof credentialPath !== "string" || credentialPath.trim().length === 0 || /[\x00-\x1f\x7f]/.test(credentialPath) || hasUnicodeControlText(credentialPath)) {
    throw new Error("Invalid credential path");
  }
  let text: string;
  try {
    text = await readCredentialFileNoFollow(credentialPath);
  } catch (error) {
    if (error instanceof Error && error.message === "cred_insecure_mode") {
      throw new Error("Insecure permissions on credential file: expected 0600");
    }
    throw error;
  }
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error("Malformed credential file");
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("Malformed credential file");
  const proto = Object.getPrototypeOf(raw);
  if (proto !== Object.prototype && proto !== null) throw new Error("Malformed credential file");
  return raw as Record<string, unknown>;
}

export function usableToken(value: unknown): value is string {
  return isPrintableAsciiText(value, 4096);
}

export async function loadGoogleAccessToken(credentialPath: string): Promise<string> {
  const raw = await readGoogleCredentials(credentialPath);
  if (!Object.hasOwn(raw, "access_token")) throw new Error("Missing access_token in credential file");
  if (!usableToken(raw.access_token)) throw new Error("Missing access_token in credential file");
  return raw.access_token;
}
