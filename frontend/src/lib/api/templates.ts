import type { Room } from "../../types/chat";
import { rememberRoomTemplate } from "../roomTemplate";
import { apiFetch } from "./io";
import type { HouseRules } from "./permissions";

export interface RoomTemplateInfo {
  id: string;
  key: string;
  name: string;
  description: string | null;
  icon: string;
  team_config_markdown: string | null;
  house_rules?: HouseRules | null;
  default_max_rounds?: number | null;
}

export async function fetchTemplates(): Promise<RoomTemplateInfo[]> {
  const response = await apiFetch("/api/v1/templates");
  if (!response.ok) throw new Error("Failed to load templates");
  const payload = (await response.json()) as { templates?: RoomTemplateInfo[] };
  return payload.templates ?? [];
}

export async function createRoomFromTemplate(
  templateKey: string,
  name: string,
  overrides?: {
    house_rules?: HouseRules;
    team_config_markdown?: string;
    default_max_rounds?: number;
  },
): Promise<Room> {
  const response = await apiFetch("/api/v1/templates/create-room", {
    method: "POST",
    body: JSON.stringify({ template_key: templateKey, name, ...(overrides ?? {}) }),
  });
  if (!response.ok) throw new Error("Failed to create room from template");
  const payload = (await response.json()) as { room: Room };
  rememberRoomTemplate(payload.room, templateKey);
  return payload.room;
}
