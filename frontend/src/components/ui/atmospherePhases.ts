// atmospherePhases.ts — 8 相位 × 4 椭圆中心（viewBox 1000×1000），纯数字
export const ATMO_BLOBS = [{ rx: 420, ry: 360 }, { rx: 380, ry: 420 }, { rx: 460, ry: 340 }, { rx: 360, ry: 380 }] as const;
export const ATMO_PHASES: ReadonlyArray<ReadonlyArray<readonly [number, number]>> = [
  [[180, 160], [820, 240], [700, 860], [160, 820]],
  [[260, 120], [860, 360], [600, 900], [120, 700]],
  [[340, 180], [800, 480], [480, 860], [140, 560]],
  [[420, 240], [700, 560], [340, 820], [220, 420]],
  [[360, 320], [580, 640], [240, 760], [320, 300]],
  [[260, 420], [460, 700], [180, 640], [440, 220]],
  [[160, 360], [360, 760], [220, 500], [600, 180]],
  [[120, 240], [560, 820], [380, 420], [760, 160]],
];
export function atmoSeed(seed: string): number {
  let hash = 0x811c9dc5;
  for (let index = 0; index < seed.length; index += 1) { hash ^= seed.charCodeAt(index); hash = Math.imul(hash, 0x01000193); }
  return hash >>> 0;
}
export const ATMO_SLOT_ORDERS = [[1, 2, 3, 4], [2, 4, 1, 3], [3, 1, 4, 2], [4, 3, 2, 1]] as const;
