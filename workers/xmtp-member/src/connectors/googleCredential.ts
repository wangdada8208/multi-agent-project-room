import { readCredentialFileNoFollow } from "../accounts.ts";

export async function readGoogleCredentials(credentialPath: string): Promise<Record<string, unknown>> {
  let text: string;
  try {
    text = await readCredentialFileNoFollow(credentialPath);
  } catch (error) {
    if (error instanceof Error && error.message === "cred_insecure_mode") {
      throw new Error("Insecure permissions on credential file: expected 0600");
    }
    throw error;
  }
  const raw = JSON.parse(text);
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("Malformed credential file");
  return raw as Record<string, unknown>;
}

export function usableToken(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= 4096 && !/[\s\p{Cc}\p{Cs}]/u.test(value);
}

export async function loadGoogleAccessToken(credentialPath: string): Promise<string> {
  const raw = await readGoogleCredentials(credentialPath);
  if (!usableToken(raw.access_token)) throw new Error("Missing access_token in credential file");
  return raw.access_token;
}
