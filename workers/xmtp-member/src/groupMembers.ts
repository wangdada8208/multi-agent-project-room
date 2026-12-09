export function missingMembers(present: string[], wanted: string[]): string[] {
  const have = new Set(present.map((a) => a.toLowerCase()));
  const out: string[] = [];
  const emitted = new Set<string>();
  for (const raw of wanted) {
    const address = raw.toLowerCase();
    if (!have.has(address) && !emitted.has(address)) {
      emitted.add(address);
      out.push(address);
    }
  }
  return out;
}
