import { buildPlainRemoteAgentCardCopy } from "../../../lib/domain/panelShellAndCloudConnect";
import { AssistantBrand } from "../CloudAgentCard";
import { RemoteMcpConfigCopy, type RemoteMcpCopyMode } from "./RemoteMcpConfigCopy";

export interface RemoteMcpAgentTemplate {
  id: "instinct" | "poke" | "manus" | "lindy" | "claude-web";
  title: string;
  subtitle: string;
  promptFile: string;
  copyMode: RemoteMcpCopyMode;
  notes: string[];
  techNote: string;
}

function makeTemplate(
  id: RemoteMcpAgentTemplate["id"],
  title: string,
  promptFile: string,
  copyMode: RemoteMcpCopyMode,
): RemoteMcpAgentTemplate {
  const copy = buildPlainRemoteAgentCardCopy(id);
  return { id, title, subtitle: copy.subtitle, promptFile, copyMode, notes: [...copy.notes], techNote: copy.techNote };
}

export const REMOTE_MCP_AGENT_TEMPLATES: readonly RemoteMcpAgentTemplate[] = [
  makeTemplate("instinct", "Instinct", "instinct.md", "fields"),
  makeTemplate("poke", "Poke", "poke.md", "fields"),
  makeTemplate("manus", "Manus", "manus.md", "manus-json"),
  makeTemplate("lindy", "Lindy", "lindy.md", "fields"),
  makeTemplate("claude-web", "Claude Web", "remote-mcp.md", "fields"),
];

export const REMOTE_MCP_TEMPLATE_CARDS = REMOTE_MCP_AGENT_TEMPLATES.filter((item) => item.id !== "instinct");

export function RemoteMcpAgentCard({ template, mcpUrl, secret, disabled }: {
  template: RemoteMcpAgentTemplate;
  mcpUrl: string;
  secret?: string | null;
  disabled?: boolean;
}) {
  return <article className="remote-mcp-agent-card" aria-label={`${template.title} 接入方式`}>
    <header>
      <AssistantBrand name={template.title} />
      <div><h3>{template.title}</h3><p>{template.subtitle}</p></div>
      <a href={`/prompts/${template.promptFile}`} target="_blank" rel="noreferrer">查看接入说明</a>
    </header>
    {template.notes.length > 0 && (
      <ul>
        {template.notes.map((note) => <li key={note}>{note}</li>)}
      </ul>
    )}
    <RemoteMcpConfigCopy mode={template.copyMode} mcpUrl={mcpUrl} secret={secret} disabled={disabled} />
    <details className="wb-connect-more">
      <summary>高级说明（给技术人员看）</summary>
      <p>{template.techNote}</p>
    </details>
  </article>;
}
