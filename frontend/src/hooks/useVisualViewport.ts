import { useEffect } from "react";

const clamp = (v: number) => (Number.isFinite(v) && v > 0 ? Math.min(v, 16384) : 0);

export function useVisualViewport() {
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const root = document.documentElement;
    const previous = root.style.getPropertyValue("--kb");
    const update = () => {
      const overlap = viewport.scale === 1
        ? Math.min(4096, Math.max(0, Math.round(clamp(window.innerHeight) - (Number.isFinite(viewport.height) && viewport.height >= 0 ? Math.min(viewport.height, 16384) : clamp(window.innerHeight)) - clamp(viewport.offsetTop))))
        : 0;
      root.style.setProperty("--kb", `${overlap}px`);
    };
    update();
    viewport.addEventListener("resize", update);
    viewport.addEventListener("scroll", update);
    return () => {
      viewport.removeEventListener("resize", update);
      viewport.removeEventListener("scroll", update);
      if (previous) root.style.setProperty("--kb", previous);
      else root.style.removeProperty("--kb");
    };
  }, []);
}
