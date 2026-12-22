import {
  containsDangerousPrototypeKeyDeep,
  isSafeAbsoluteHttpUrl,
  isSafeNavigationUrl,
  stripControlAndZeroWidthChars,
  stripPrototypeKeys,
} from "../domain/coreDomainAndClientGuards";

export interface ConnectClientRequest {
  appId: string;
  scope: string;
  purpose: string;
  redirectUri?: string;
  constraints?: Record<string, unknown>;
}

export interface ConnectCallbackSuccess {
  ok: true;
  grant: unknown;
  signature: string;
  payload: unknown;
}

export interface ConnectCallbackError {
  ok: false;
  error: string;
}

export type ConnectCallbackResult = ConnectCallbackSuccess | ConnectCallbackError;

export function buildConnectUrl(baseUrl: string, req: ConnectClientRequest): string {
  const normBase = baseUrl.replace(/\/$/, "");
  if (!isSafeAbsoluteHttpUrl(normBase)) {
    throw new Error("invalid_connect_base_url");
  }
  const url = new URL(`${normBase}/connect/authorize`);
  url.searchParams.set("app_id", req.appId);
  url.searchParams.set("scope", req.scope);
  url.searchParams.set("purpose", req.purpose);
  if (req.redirectUri) {
    if (!isSafeNavigationUrl(req.redirectUri.trim())) {
      throw new Error("invalid_redirect_uri");
    }
    url.searchParams.set("redirect_uri", req.redirectUri);
  }
  if (req.constraints) {
    url.searchParams.set("constraints", JSON.stringify(req.constraints));
    if (containsDangerousPrototypeKeyDeep(req.constraints)) {
      url.searchParams.set("constraints", JSON.stringify(stripPrototypeKeys(req.constraints)));
    }
  }
  url.searchParams.set("app_id", stripControlAndZeroWidthChars(req.appId).trim());
  url.searchParams.set("scope", stripControlAndZeroWidthChars(req.scope).trim());
  url.searchParams.set("purpose", stripControlAndZeroWidthChars(req.purpose).trim());
  return url.toString();
}

export function parseConnectCallback(hashString: string): ConnectCallbackResult {
  const hash = hashString.startsWith("#") ? hashString.slice(1) : hashString;
  const params = new URLSearchParams(hash);

  const error = params.get("error");
  if (error) {
    return { ok: false, error: stripControlAndZeroWidthChars(error) || "unknown_error" };
  }

  const rawGrant = params.get("grant");
  const signature = stripControlAndZeroWidthChars(params.get("signature") || "").trim();
  const rawData = params.get("data");

  if (!rawGrant || !rawData || !signature) {
    return { ok: false, error: "missing_callback_data" };
  }

  try {
    const grant: unknown = JSON.parse(rawGrant);
    const payload: unknown = JSON.parse(rawData);
    if (containsDangerousPrototypeKeyDeep(grant) || containsDangerousPrototypeKeyDeep(payload)) {
      return { ok: false, error: "invalid_json_payload" };
    }
    return {
      ok: true,
      grant,
      signature,
      payload,
    };
  } catch {
    return { ok: false, error: "invalid_json_payload" };
  }
}
