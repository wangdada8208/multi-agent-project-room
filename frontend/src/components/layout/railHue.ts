const roomNameSegments = new Intl.Segmenter(undefined, { granularity: "grapheme" });

export function railHue(roomId: string): number {
  let hash = 2166136261;
  for (const byte of new TextEncoder().encode(roomId)) {
    hash = Math.imul(hash ^ byte, 16777619);
  }
  return (hash >>> 0) % 7;
}

export function railInitial(name: string): string {
  return roomNameSegments.segment(name.trim())[Symbol.iterator]().next().value?.segment.toUpperCase() ?? "";
}
