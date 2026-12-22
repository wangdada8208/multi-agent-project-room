export { summarizeConflictMarkers } from "../lib/domain/commandPaletteAndPermissions";

/**
 * 仅匹配显式冲突标记行（[CONFLICT] 或 【冲突】），绝不误判日常连词（但是/不过/然而/问题在于）。
 */
export function detectConflicts(content: string): string[] {
  const conflicts: string[] = [];
  for (const rawLine of content.split(/\r?\n/)) {
    const match = rawLine.match(/^\s*(?:\[CONFLICT\]|【冲突】)\s*[:：]?\s*(.+)$/i);
    if (match && match[1].trim()) {
      conflicts.push(match[1].trim());
    }
  }
  return conflicts.slice(0, 3);
}
