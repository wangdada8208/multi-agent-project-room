const CONNECTOR_DEFAULT_TIMEOUT_MS = 15_000;
const CONNECTOR_MAX_TIMEOUT_MS = 60_000;

export function normalizeConnectorTimeoutMs(value: number | undefined): number {
  const timeout = value ?? CONNECTOR_DEFAULT_TIMEOUT_MS;
  if (!Number.isInteger(timeout) || timeout < 1 || timeout > CONNECTOR_MAX_TIMEOUT_MS) {
    throw new Error("invalid_connector_timeout");
  }
  return timeout;
}

export function connectorFetchInit(init: RequestInit, timeoutMs: number): RequestInit {
  if (!init || typeof init !== "object" || Array.isArray(init)) {
    throw new Error("invalid_connector_fetch_init");
  }
  if (init.signal !== undefined && init.signal !== null && !(init.signal instanceof AbortSignal)) {
    throw new Error("invalid_connector_signal");
  }
  timeoutMs = normalizeConnectorTimeoutMs(timeoutMs);
  const timeout = AbortSignal.timeout(timeoutMs);
  const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout;
  return { ...init, signal, redirect: "error" };
}
