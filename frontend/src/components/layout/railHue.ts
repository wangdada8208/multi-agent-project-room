import { computeRailHueBucket, extractRailInitial } from "../../lib/domain/roomKeyboardAccessibility";

export function railHue(roomId: string): number {
  return computeRailHueBucket(roomId);
}

export function railInitial(name: string): string {
  return extractRailInitial(name);
}
