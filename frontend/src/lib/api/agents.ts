import { apiFetch } from "./io";

export interface AgentSummary {
  id: string;
  name: string;
  status: "online" | "offline" | "busy" | string;
  capabilities: string[];
  last_seen_at?: string | null;
}
export async function fetchAgents(): Promise<AgentSummary[]> {
  const response = await apiFetch("/api/v1/agents");
  if (!response.ok) throw new Error("Failed to load agents");
  const payload = (await response.json()) as { agents?: AgentSummary[]; data?: AgentSummary[] };
  return payload.agents ?? payload.data ?? [];
}
