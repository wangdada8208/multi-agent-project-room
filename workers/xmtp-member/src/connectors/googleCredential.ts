import { readFile, stat } from "node:fs/promises";

export async function loadGoogleAccessToken(credentialPath: string): Promise<string> {
  const fileStat = await stat(credentialPath);
  const mode = fileStat.mode & 0o777;
  if (mode !== 0o600) {
    throw new Error(`Insecure permissions on credential file: expected 0600, got 0${mode.toString(8)}`);
  }
  const raw = JSON.parse(await readFile(credentialPath, "utf8"));
  if (!raw?.access_token) throw new Error("Missing access_token in credential file");
  return raw.access_token;
}
