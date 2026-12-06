import { KeyRound } from "lucide-react";
import { Button } from "../../ui/Button";
import { CopyButton } from "../../CopyButton";
import type { CreatedRemoteMcpToken, RemoteMcpTokenView } from "../../../lib/remoteMcp";
import type { RemoteMcpTokenIssueInput } from "../../../hooks/agents/useRemoteMcpTokens";
import { RemoteMcpChecklist } from "./RemoteMcpChecklist";
import { RemoteMcpTokenIssuer } from "./RemoteMcpTokenIssuer";
import { buildRemoteMcpInstructions, RemoteMcpConfigCopy } from "./RemoteMcpConfigCopy";

export interface RemoteMcpTokenControl {
  issuedToken: CreatedRemoteMcpToken | null;
  issuing: boolean;
  issueError: unknown;
  unavailable: boolean;
  issueToken: (input: RemoteMcpTokenIssueInput) => Promise<CreatedRemoteMcpToken>;
  clearIssuedToken: () => void;
}

function latestConnection(tokens: readonly RemoteMcpTokenView[]): string {
  const used = tokens.filter((token) => token.last_used_at)
    .sort((left, right) => (right.last_used_at ?? "").localeCompare(left.last_used_at ?? ""))[0];
  if (!used?.last_used_at) return "尚未连接";
  const when = new Date(used.last_used_at).toLocaleString("zh-CN", { hour12: false });
  return `最近连接：${when}${used.last_client_name ? ` · ${used.last_client_name}` : ""}`;
}

export function InstinctConnectCard({ roomSelected, roomName, encrypted, mcpUrl, control, tokens }: {
  roomSelected: boolean;
  roomName?: string;
  encrypted: boolean;
  mcpUrl: string;
  control: RemoteMcpTokenControl;
  tokens: readonly RemoteMcpTokenView[];
}) {
  const issued = control.issuedToken;
  const secret = issued?.token ?? null;
  const instructions = buildRemoteMcpInstructions("Instinct", mcpUrl);
  const step2 = {
    title: "打开 Instinct 的 Connected Apps / Vault",
    description: "新增一个 Remote MCP，把 Parlor 当成远程服务。",
    state: issued ? "current" as const : "upcoming" as const,
    content: <div className="remote-mcp-inline-actions">
      <CopyButton text={instructions} label="复制 Instinct 接入说明" disabled={!mcpUrl} />
    </div>,
  };

  return <article className="remote-mcp-card remote-mcp-card--instinct" aria-labelledby="instinct-connect-title">
    <header className="remote-mcp-card__head">
      <span className="remote-mcp-card__icon" aria-hidden="true"><KeyRound size={18} /></span>
      <div><h3 id="instinct-connect-title">Instinct 专属接入</h3><p>三步完成。网址和访问密钥永远分开复制。</p></div>
    </header>
    <RemoteMcpChecklist items={[
      {
        title: "选择房间并生成接入密钥",
        description: roomName ? `当前接入到「${roomName}」。密钥只绑定这个房间。` : "先在页面顶部选择一个房间。",
        state: issued ? "done" : "current",
        content: <RemoteMcpTokenIssuer roomSelected={roomSelected} unavailable={control.unavailable}
          issuing={control.issuing} error={control.issueError} onIssue={control.issueToken} />,
      },
      step2,
      {
        title: "粘贴两项内容，再回来看连接状态",
        description: "远程网址和 Bearer token 分字段粘贴，不拼 query string。",
        state: issued ? "current" : "upcoming",
        content: <>
          {issued ? <div className="remote-mcp-issued" data-testid="remote-mcp-issued-secret">
            <strong>接入密钥只显示这一次</strong>
            <code>{issued.token}</code>
            <p>关闭、刷新或切换房间后，Parlor 不会再显示它。</p>
            <Button variant="secondary" size="sm" onClick={control.clearIssuedToken}>我已保存，隐藏</Button>
          </div> : null}
          <RemoteMcpConfigCopy mode="fields" mcpUrl={mcpUrl} secret={secret} disabled={control.unavailable} />
          <p className="remote-mcp-connection" role="status">{latestConnection(tokens)}</p>
        </>,
      },
    ]} />
    {encrypted ? <p className="remote-mcp-local-note">这是加密房间。正文协作请改用下方本机桌面小助手。</p> : null}
  </article>;
}
