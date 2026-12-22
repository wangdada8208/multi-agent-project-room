import type { Room } from "../../types/chat";
import { rememberRoomTemplate } from "../roomTemplate";
import { apiFetch } from "./io";
import type { HouseRules } from "./permissions";
import {
  isPlainRecord,
  stripControlAndZeroWidthChars,
  stripPrototypeKeys,
} from "../../domain/coreDomainAndClientGuards";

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
  if (!isPlainRecord(payload) || !Array.isArray(payload.templates)) return [];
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
  const safeTemplateKey = stripControlAndZeroWidthChars(templateKey).trim();
  const safeName = stripControlAndZeroWidthChars(name).trim();
  const safeOverrides = overrides ? stripPrototypeKeys(overrides as Record<string, unknown>) : {};
  const response = await apiFetch("/api/v1/templates/create-room", {
    method: "POST",
    body: JSON.stringify({ template_key: safeTemplateKey, name: safeName, ...safeOverrides }),
  });
  if (!response.ok) throw new Error("Failed to create room from template");
  const payload = (await response.json()) as { room: Room };
  if (!isPlainRecord(payload) || !isPlainRecord(payload.room)) {
    throw new Error("Invalid room response from template");
  }
  rememberRoomTemplate(payload.room, templateKey);
  return payload.room;
}
