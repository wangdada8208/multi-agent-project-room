import { lazy, Suspense, type ComponentProps } from "react";
import { shouldUseStreamRenderer } from "../../domain/streamingMarkdownAndComposerUx";
import { MarkdownLite } from "./MarkdownLite";

const Impl = lazy(() => import("./StreamMarkdownImpl").then(
  ({ StreamMarkdownImpl }) => ({ default: StreamMarkdownImpl }),
  () => ({ default: MarkdownLite }),
));

export function shouldUseStreamMarkdown(text: string): boolean {
  return shouldUseStreamRenderer(text);
}

export function StreamMarkdown(props: ComponentProps<typeof MarkdownLite>) {
  const fallback = <MarkdownLite {...props} />;
  if (!shouldUseStreamMarkdown(props.text) || props.checklist || props.highlightQuery?.trim()) return fallback;
  return <Suspense fallback={fallback}><Impl {...props} /></Suspense>;
}
