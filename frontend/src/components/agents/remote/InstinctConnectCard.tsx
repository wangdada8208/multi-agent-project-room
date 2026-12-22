import { KeyRound } from "lucide-react";
import { deriveRemoteConnectChecklist } from "../../../lib/domain/panelShellAndCloudConnect";
import { deriveInstinctConnectSteps, formatLatestConnectionLabel } from "../../../lib/domain/quickCommandConnect";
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
  return formatLatestConnectionLabel(used?.last_used_at, used?.last_client_name);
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
  const steps = deriveInstinctConnectSteps({
    roomSelected,
    hasIssuedToken: Boolean(issued),
    hasLastUsed: tokens.some((token) => Boolean(token.last_used_at)),
    encrypted,
  });
  const checklistSummary = deriveRemoteConnectChecklist({
    roomSelected,
    hasIssuedToken: Boolean(issued),
    hasLastUsed: tokens.some((token) => Boolean(token.last_used_at)),
    encrypted,
  });
  const step2 = {
    title: steps[1].title,
    description: steps[1].description,
    state: steps[1].state === "error" ? "upcoming" as const : steps[1].state,
    content: <div className="remote-mcp-inline-actions">
      <CopyButton text={instructions} label="复制 Instinct 接入说明" disabled={!mcpUrl} />
    </div>,
  };

  return <article className="remote-mcp-card remote-mcp-card--instinct" aria-labelledby="instinct-connect-title">
    <header className="remote-mcp-card__head">
      <span className="remote-mcp-card__icon" aria-hidden="true"><KeyRound size={18} /></span>
      <div><h3 id="instinct-connect-title">Instinct 专属接入</h3><p>{checklistSummary.headline}</p></div>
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
        description: "远程网址和访问密钥分开填写，不要拼进网址参数里。",
        state: steps[2].state === "error" ? "upcoming" as const : steps[2].state,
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
