import { AssistantBrand } from "../CloudAgentCard";
import { RemoteMcpConfigCopy, type RemoteMcpCopyMode } from "./RemoteMcpConfigCopy";

export interface RemoteMcpAgentTemplate {
  id: "instinct" | "poke" | "manus" | "lindy" | "claude-web";
  title: string;
  subtitle: string;
  promptFile: string;
  copyMode: RemoteMcpCopyMode;
  notes: string[];
}

export const REMOTE_MCP_AGENT_TEMPLATES: readonly RemoteMcpAgentTemplate[] = [
  {
    id: "instinct",
    title: "Instinct",
    subtitle: "按三步完成 Remote MCP 接入",
    promptFile: "instinct.md",
    copyMode: "fields",
    notes: [],
  },
  {
    id: "poke",
    title: "Poke",
    subtitle: "远程网址和访问密钥分字段填写",
    promptFile: "poke.md",
    copyMode: "fields",
    notes: ["在 Poke 的 Remote MCP 设置里分别填写网址和 Bearer token。"],
  },
  {
    id: "manus",
    title: "Manus",
    subtitle: "复制带 Authorization header 的 JSON 配置",
    promptFile: "manus.md",
    copyMode: "manus-json",
    notes: ["JSON 只在点击按钮时进入剪贴板，不会在页面中长期显示密钥。"],
  },
  {
    id: "lindy",
    title: "Lindy",
    subtitle: "审批动作保留人工护栏",
    promptFile: "lindy.md",
    copyMode: "fields",
    notes: ["审批工具会映射到 Parlor 的批准或拒绝。涉及付款、外发和删除时，Lindy 应先请你人工确认。"],
  },
  {
    id: "claude-web",
    title: "Claude Web",
    subtitle: "当前使用 Bearer token 模式",
    promptFile: "remote-mcp.md",
    copyMode: "fields",
    notes: ["当前支持 Bearer token；只接受 OAuth 的客户端暂不支持。"],
  },
];

export const REMOTE_MCP_TEMPLATE_CARDS = REMOTE_MCP_AGENT_TEMPLATES.filter((item) => item.id !== "instinct");

export function RemoteMcpAgentCard({ template, mcpUrl, secret, disabled }: {
  template: RemoteMcpAgentTemplate;
  mcpUrl: string;
  secret?: string | null;
  disabled?: boolean;
}) {
  return <article className="remote-mcp-agent-card">
    <header>
      <AssistantBrand name={template.title} />
      <div><h3>{template.title}</h3><p>{template.subtitle}</p></div>
      <a href={`/prompts/${template.promptFile}`} target="_blank" rel="noreferrer">查看接入说明</a>
    </header>
    <ul>
      {template.notes.map((note) => <li key={note}>{note}</li>)}
    </ul>
    <RemoteMcpConfigCopy mode={template.copyMode} mcpUrl={mcpUrl} secret={secret} disabled={disabled} />
  </article>;
}
