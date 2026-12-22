import {
  resolveAssistantBrandPresentation,
  type AssistantBrandPresentation,
} from "../../domain/shellPanelsAndPermissionsUx";
import type { BrandId } from "../ui/brand/brandIcons";

export { resolveAssistantBrandPresentation, type AssistantBrandPresentation };

export function brandIdForAssistantName(name: string): BrandId | null {
  return resolveAssistantBrandPresentation(name).brandId;
}
