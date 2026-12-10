import "glisse/styles.css";
import "./glisse-compat.css";
import "../../styles/fonts.css";
import "./surfaces.css";

if (typeof window !== "undefined" && typeof window.ResizeObserver === "undefined") {
  class ResizeObserverFallback {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  window.ResizeObserver = ResizeObserverFallback as unknown as typeof ResizeObserver;
}


if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  window.matchMedia = ((query: string) => ({
    matches: query.includes("prefers-reduced-motion"),
    media: query,
    onchange: null,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() { return false; },
  })) as typeof window.matchMedia;
}


if (import.meta.env.MODE === "test" && typeof HTMLCanvasElement !== "undefined") {
  HTMLCanvasElement.prototype.getContext = function getContext() {
    return null;
  } as typeof HTMLCanvasElement.prototype.getContext;
}

if (typeof HTMLDialogElement !== "undefined") {
  if (typeof HTMLDialogElement.prototype.showModal !== "function") {
    HTMLDialogElement.prototype.showModal = function showModal() {
      this.setAttribute("open", "");
    };
  }
  if (typeof HTMLDialogElement.prototype.close !== "function") {
    HTMLDialogElement.prototype.close = function close() {
      if (!this.open) return;
      this.removeAttribute("open");
      window.setTimeout(() => this.dispatchEvent(new Event("close")), 0);
    };
  }
}

export {};
