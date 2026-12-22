import "./e2eeScanOverlay.css";

export interface E2eeScanHandle {
  cancel: () => void;
}

const NOOP_HANDLE: E2eeScanHandle = { cancel: () => {} };

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

interface MeasuredBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

function measureChildBoxes(root: HTMLElement): MeasuredBox[] {
  const rootRect = root.getBoundingClientRect();
  if (rootRect.width <= 0 || rootRect.height <= 0) return [];
  const boxes: MeasuredBox[] = [];
  const children = root.querySelectorAll<HTMLElement>(":scope > *:not(.t-e2ee-scan)");
  for (const child of children) {
    const rect = child.getBoundingClientRect();
    if (rect.width < 8 || rect.height < 4) continue;
    boxes.push({
      x: rect.left - rootRect.left,
      y: rect.top - rootRect.top,
      w: rect.width,
      h: rect.height,
    });
    if (boxes.length >= 12) break;
  }
  return boxes;
}

/**
 * Lazy-loaded transitions-ui-generation monochrome scan overlay.
 * Sweeps a leaning dot band and measured corner brackets across an active E2EE panel
 * until cancel() is called on stage completion or unmount.
 */
export function startE2eeScan(element: HTMLElement): E2eeScanHandle {
  if (typeof document === "undefined" || prefersReducedMotion()) {
    return NOOP_HANDLE;
  }

  let cancelled = false;
  let rafId: number | null = null;
  let resizeObserver: ResizeObserver | null = null;

  element.dataset.e2eeScanning = "true";

  const overlay = document.createElement("div");
  overlay.className = "t-e2ee-scan";
  overlay.setAttribute("aria-hidden", "true");
  overlay.setAttribute("data-t-generate-skip", "true");

  const sheen = document.createElement("span");
  sheen.className = "t-e2ee-scan__band";
  overlay.appendChild(sheen);

  const canvas = document.createElement("canvas");
  canvas.className = "t-e2ee-scan__canvas";
  overlay.appendChild(canvas);

  element.appendChild(overlay);

  const ctx = (() => {
    try {
      return canvas.getContext("2d");
    } catch {
      return null;
    }
  })();

  if (ctx) {
    let width = 0;
    let height = 0;
    let boxes: MeasuredBox[] = [];
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const syncSize = () => {
      const rect = element.getBoundingClientRect();
      width = Math.max(0, Math.round(rect.width));
      height = Math.max(0, Math.round(rect.height));
      if (width === 0 || height === 0) return;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      boxes = measureChildBoxes(element);
    };

    syncSize();

    if (typeof ResizeObserver !== "undefined") {
      resizeObserver = new ResizeObserver(syncSize);
      resizeObserver.observe(element);
    }

    const cycleMs = 2400;
    const startTime = performance.now();

    const drawFrame = (now: number) => {
      if (cancelled) return;
      if (width > 0 && height > 0) {
        ctx.clearRect(0, 0, width, height);
        const style = getComputedStyle(overlay);
        const dotColor = style.getPropertyValue("--e2ee-scan-dot").trim() || "rgba(13, 13, 13, 0.22)";
        const strongColor = style.getPropertyValue("--e2ee-scan-strong").trim() || "rgba(13, 13, 13, 0.42)";

        const phase = ((now - startTime) % cycleMs) / cycleMs;
        const bandCenter = -width * 0.25 + phase * (width * 1.5);
        const bandHalf = Math.max(28, width * 0.16);
        const lean = 0.22;
        const step = 7;

        for (let y = 4; y < height; y += step) {
          const leaningCenter = bandCenter - y * lean;
          for (let x = 4; x < width; x += step) {
            const dist = Math.abs(x - leaningCenter);
            if (dist > bandHalf) continue;
            const intensity = 1 - dist / bandHalf;
            ctx.globalAlpha = intensity * intensity * 0.65;
            ctx.fillStyle = intensity > 0.6 ? strongColor : dotColor;
            ctx.beginPath();
            ctx.arc(x, y, 0.85 + intensity * 0.65, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        // Subtle monochrome corner brackets on measured inner boxes as the scan band crosses them
        ctx.strokeStyle = strongColor;
        ctx.lineWidth = 1;
        for (const box of boxes) {
          const boxCenter = box.x + box.w * 0.5;
          const dist = Math.abs(boxCenter - (bandCenter - box.y * lean));
          if (dist > bandHalf * 1.15) continue;
          const alpha = (1 - dist / (bandHalf * 1.15)) * 0.5;
          ctx.globalAlpha = alpha;
          const arm = Math.min(6, box.w * 0.2, box.h * 0.3);
          ctx.beginPath();
          // top-left
          ctx.moveTo(box.x, box.y + arm);
          ctx.lineTo(box.x, box.y);
          ctx.lineTo(box.x + arm, box.y);
          // bottom-right
          ctx.moveTo(box.x + box.w - arm, box.y + box.h);
          ctx.lineTo(box.x + box.w, box.y + box.h);
          ctx.lineTo(box.x + box.w, box.y + box.h - arm);
          ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }
      rafId = window.requestAnimationFrame(drawFrame);
    };

    rafId = window.requestAnimationFrame(drawFrame);
  }

  return {
    cancel() {
      if (cancelled) return;
      cancelled = true;
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      resizeObserver?.disconnect();
      resizeObserver = null;
      overlay.remove();
      delete element.dataset.e2eeScanning;
    },
  };
}
