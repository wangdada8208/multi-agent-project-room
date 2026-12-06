import { Cloud, ShieldAlert } from "lucide-react";
import { useRemoteMcpTokens } from "../../../hooks/agents/useRemoteMcpTokens";
import { formatRemoteMcpError, remoteMcpUrlFor, type RemoteMcpTokenView } from "../../../lib/remoteMcp";
import type { Room } from "../../../types/chat";
import { Button } from "../../ui/Button";
import { InstinctConnectCard } from "./InstinctConnectCard";
import { REMOTE_MCP_TEMPLATE_CARDS, RemoteMcpAgentCard } from "./RemoteMcpAgentCard";
import "./RemoteMcpSection.css";

const SCOPE_LABELS: Record<string, string> = {
  read: "读取",
  write: "发言",
  tasks: "任务",
  approvals: "审批",
};

function formatInstant(value: string | null): string {
  if (!value) return "—";
  const time = Date.parse(value);
  return Number.isFinite(time) ? new Date(time).toLocaleString("zh-CN", { hour12: false }) : "—";
}

function activeTokens(tokens: readonly RemoteMcpTokenView[]) {
  return tokens.filter((token) => !token.revoked_at);
}

export function RemoteMcpSection({ roomId, room, hubOrigin }: {
  roomId: string;
  room?: Room;
  hubOrigin: string;
}) {
  const remote = useRemoteMcpTokens({ roomId });
  const encrypted = room?.transport === "xmtp" || Boolean(room?.xmtp_group_id);
  const mcpUrl = remote.issuedToken?.mcp_url ?? remoteMcpUrlFor(hubOrigin, roomId);
  const secret = remote.issuedToken?.token ?? null;
  const tokens = activeTokens(remote.tokens);

  return <section className="remote-mcp" aria-labelledby="remote-mcp-title">
    <div className="remote-mcp__head">
      <Cloud size={19} aria-hidden="true" />
      <div>
        <h2 id="remote-mcp-title">云端个人代理</h2>
        <p>把 Instinct、Poke、Manus、Lindy 或 Claude Web 接到所选房间。</p>
      </div>
    </div>

    {encrypted ? <div className="remote-mcp-e2ee" role="note">
      <ShieldAlert size={18} aria-hidden="true" />
      <p><strong>加密房间私钥只留在你的电脑里，云端代理无法读取加密消息，只能查看基础信息；如需加密房协作，请改用下方本机桌面小助手。</strong></p>
    </div> : null}

    {remote.unavailable ? <p className="remote-mcp-status" role="status">云端远程接入通道准备中。你现在可以查看接入方式，服务开放后再生成密钥。</p> : null}
    {remote.error && !remote.unavailable ? <p className="remote-mcp-error" role="alert">{formatRemoteMcpError(remote.error, "读取云端接入状态失败")}</p> : null}
    {!roomId ? <p className="remote-mcp-status" role="status">先在页面顶部选择房间，再生成接入密钥。</p> : null}

    <InstinctConnectCard roomSelected={Boolean(roomId)} roomName={room?.name} encrypted={encrypted}
      mcpUrl={mcpUrl} control={remote} tokens={tokens} />

    <div className="remote-mcp-agent-grid">
      {REMOTE_MCP_TEMPLATE_CARDS.map((template) => <RemoteMcpAgentCard key={template.id}
        template={template} mcpUrl={mcpUrl} secret={secret} disabled={remote.unavailable || !roomId} />)}
    </div>

    <section className="remote-mcp-tokens" aria-labelledby="remote-mcp-token-list-title">
      <div className="remote-mcp-tokens__head">
        <div><h3 id="remote-mcp-token-list-title">接入密钥</h3><p>这里只显示不可逆的密钥预览，永远不会再次显示完整密钥。</p></div>
        <Button variant="secondary" size="sm" loading={remote.isFetching} disabled={!roomId || remote.unavailable}
          onClick={() => void remote.refresh()}>刷新状态</Button>
      </div>
      {remote.isLoading ? <p>正在读取接入密钥…</p> : tokens.length ? <ul>
        {tokens.map((token) => <li key={token.id}>
          <div className="remote-mcp-token__main">
            <strong>{token.name}</strong>
            <code>{token.token_preview}</code>
            <span>{token.scopes.map((scope) => SCOPE_LABELS[scope] ?? scope).join(" · ")}</span>
          </div>
          <div className="remote-mcp-token__meta">
            <span>到期：{formatInstant(token.expires_at)}</span>
            <span>{token.last_used_at ? `最近连接：${formatInstant(token.last_used_at)}` : "尚未连接"}{token.last_client_name ? ` · ${token.last_client_name}` : ""}</span>
          </div>
          <Button variant="secondary" size="sm" loading={remote.revokingId === token.id}
            onClick={() => void remote.revokeToken(token.id).catch(() => {})}>吊销</Button>
        </li>)}
      </ul> : <p>还没有接入密钥。生成后可在这里查看连接状态并一键吊销。</p>}
      {remote.revokeError ? <p className="remote-mcp-error" role="alert">{formatRemoteMcpError(remote.revokeError, "吊销接入密钥失败，请重试")}</p> : null}
    </section>
  </section>;
}
