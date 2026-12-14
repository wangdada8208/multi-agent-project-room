// atmospherePhases.ts — 8 个相位编号与种子散列（方案 C：只记录相位，不再绘制任何色块）
export const ATMO_PHASES = [0, 1, 2, 3, 4, 5, 6, 7] as const;
export function atmoSeed(seed: string): number {
  let hash = 0x811c9dc5;
  for (let index = 0; index < seed.length; index += 1) { hash ^= seed.charCodeAt(index); hash = Math.imul(hash, 0x01000193); }
  return hash >>> 0;
}
