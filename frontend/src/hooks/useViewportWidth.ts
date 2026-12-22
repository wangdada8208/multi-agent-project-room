import { useSyncExternalStore } from "react";
import { clampViewportWidth, DEFAULT_VIEWPORT_WIDTH_PX } from "../domain/onboardingOverlaysAndHooksGuards";

function subscribe(onChange: () => void) {
  window.addEventListener("resize", onChange);
  return () => window.removeEventListener("resize", onChange);
}

const viewportWidth = () => clampViewportWidth(window.innerWidth, DEFAULT_VIEWPORT_WIDTH_PX);

export function useViewportWidth() {
  return useSyncExternalStore(subscribe, viewportWidth, () => DEFAULT_VIEWPORT_WIDTH_PX);
}
