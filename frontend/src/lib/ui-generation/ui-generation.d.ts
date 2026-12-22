export type UIGenerationVariant =
  | "ui"
  | "generation"
  | "text"
  | "small-text"
  | "image"
  | "auto"
  | "transform"
  | "scan"
  | "shimmer"
  | "analyze"
  | "regenerate"
  | "scan-area";

export type UIGenerationMode = "skeleton" | "skeleton-texts" | "trace" | "trace-texts";

export interface UIGenerationOptions {
  variant?: UIGenerationVariant;
  mode?: UIGenerationMode;
  duration?: number;
  delay?: number;
  steps?: string[];
  done?: string;
  code?: string[];
  title?: string;
  maxParts?: number;
  keys?: number;
  to?: Element | string;
  onDone?: ((element: Element) => void) | null;
  [key: string]: unknown;
}

export interface UIGenerationHandle {
  finished: Promise<Element>;
  cancel: () => void;
  element: Element;
}

export function generate(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function scan(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function analyze(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function transform(fromEl: Element | string, toEl: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function shimmer(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function regenerate(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function scanArea(el: Element | string, options?: UIGenerationOptions): UIGenerationHandle;
export function auto(root?: Document | Element): void;
export function timeline(el: Element | string, options?: UIGenerationOptions): unknown;
