import { Check } from "lucide-react";
import type { ReactNode } from "react";

export interface RemoteMcpChecklistItem {
  title: string;
  description: string;
  state: "done" | "current" | "upcoming";
  content?: ReactNode;
}

export function RemoteMcpChecklist({ items }: { items: readonly RemoteMcpChecklistItem[] }) {
  return <ol className="remote-mcp-checklist">
    {items.map((item, index) => <li key={item.title} data-state={item.state} aria-current={item.state === "current" ? "step" : undefined}>
      <span className="remote-mcp-checklist__number" aria-hidden="true">
        {item.state === "done" ? <Check size={14} strokeWidth={2.2} /> : index + 1}
      </span>
      <div className="remote-mcp-checklist__body">
        <h3>{item.title}</h3>
        <p>{item.description}</p>
        {item.content}
      </div>
    </li>)}
  </ol>;
}
