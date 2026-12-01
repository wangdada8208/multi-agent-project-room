import { Glass } from "glisse";
import "../ui/glisseCompat";

export function AgentGlassBackdrop({ className = "" }: { className?: string }) {
  return <Glass variant="regular" className={`agent-glass-backdrop ${className}`} aria-hidden="true" />;
}
