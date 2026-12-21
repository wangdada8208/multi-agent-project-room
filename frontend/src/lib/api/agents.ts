import {
  dedupeByIdStable,
  formatPlainErrorMessage,
  isPlainObject,
  safeArray,
  toSafeRecord,
} from "../../domain/roomHooksAndApiResilience";
import { apiFetch } from "./io";

export interface AgentSummary {
  id: string;
  name: string;
  status: "online" | "offline" | "busy" | string;
  capabilities: string[];
  last_seen_at?: string | null;
}

function isAgentSummaryLike(value: unknown): value is AgentSummary {
  return isPlainObject(value) && typeof value.id === "string" && value.id.length > 0;
}

export async function fetchAgents(): Promise<AgentSummary[]> {
  const response = await apiFetch("/api/v1/agents");
  if (!response.ok) throw new Error("Failed to load agents");
  const raw = toSafeRecord(await response.json().catch(() => null));
  const payload = {
    agents: Array.isArray(raw.agents)
      ? dedupeByIdStable(safeArray(raw.agents, isAgentSummaryLike), (agent) => agent.id, { prefer: "last" })
      : undefined,
    data: Array.isArray(raw.data)
      ? dedupeByIdStable(safeArray(raw.data, isAgentSummaryLike), (agent) => agent.id, { prefer: "last" })
      : undefined,
  };
  return payload.agents ?? payload.data ?? [];
}

export function formatAgentsLoadError(error: unknown): string {
  return formatPlainErrorMessage(error, "助手列表暂时没能加载出来，请稍后重试。");
}
