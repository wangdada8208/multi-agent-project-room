import { lazy, Suspense, type ComponentProps } from "react";
import { MarkdownLite } from "./MarkdownLite";

const Impl = lazy(() => import("./StreamMarkdownImpl").then(
  ({ StreamMarkdownImpl }) => ({ default: StreamMarkdownImpl }),
  () => ({ default: MarkdownLite }),
));

export function shouldUseStreamMarkdown(text: string): boolean {
  return text.length > 1200 || text.includes("```");
}

export function StreamMarkdown(props: ComponentProps<typeof MarkdownLite>) {
  const fallback = <MarkdownLite {...props} />;
  if (!shouldUseStreamMarkdown(props.text) || props.checklist || props.highlightQuery?.trim()) return fallback;
  return <Suspense fallback={fallback}><Impl {...props} /></Suspense>;
}
