import { useState } from "react";
import { isSafeLocalCopyValue } from "../../../lib/domain/panelShellAndCloudConnect";
import { CopyButton } from "../../CopyButton";

export type RemoteMcpCopyMode = "fields" | "manus-json";

export function buildManusRemoteMcpConfig({ mcpUrl, secret }: { mcpUrl: string; secret: string }): string {
  return JSON.stringify({
    mcpServers: {
      parlor: {
        url: mcpUrl,
        headers: {
          Authorization: `Bearer ${secret}`,
        },
      },
    },
  }, null, 2);
}

export function buildRemoteMcpInstructions(title: string, mcpUrl: string): string {
  return `${title} 接入 Parlor\n\n1. 在 ${title} 的连接或扩展设置里新增远程服务。\n2. 远程网址填：${mcpUrl}\n3. 访问密钥使用 Parlor 页面上的「复制访问密钥」按钮单独复制；不要拼进网址。\n4. 保存后回到 Parlor，查看接入密钥列表里的最近连接状态。\n\n如果房间是端到端加密房间，云端代理只能查看基础信息；正文协作请改用本机桌面小助手。`;
}

export function RemoteMcpConfigCopy({ mode, mcpUrl, secret, disabled = false }: {
  mode: RemoteMcpCopyMode;
  mcpUrl: string;
  secret?: string | null;
  disabled?: boolean;
}) {
  const [liveMessage, setLiveMessage] = useState("");
  const urlDisabled = !mcpUrl;
  const secretDisabled = disabled || !secret;
  const copyFailure = () => setLiveMessage("复制失败，请检查浏览器剪贴板权限");

  const secretHint = secret ? "已生成，点右侧复制" : "先在上方生成接入密钥";
  const safeSecretHint = isSafeLocalCopyValue(secretHint, secret) ? secretHint : "已生成，点右侧复制";
  const manusHint = secret ? "点击复制，密钥不会留在页面里" : "先在上方生成接入密钥";
  const safeManusHint = isSafeLocalCopyValue(manusHint, secret) ? manusHint : "点击复制，密钥不会留在页面里";

  return <div className="remote-mcp-copy">
    <div className="remote-mcp-copy-row">
      <div className="remote-mcp-copy-row__text">
        <span>远程网址</span>
        <code>{mcpUrl || "先选择房间"}</code>
      </div>
      <CopyButton text={mcpUrl} label="复制远程网址" disabled={urlDisabled}
        onCopied={() => setLiveMessage("已复制远程网址")} onError={copyFailure} />
    </div>
    {mode === "fields" ? <div className="remote-mcp-copy-row">
      <div className="remote-mcp-copy-row__text">
        <span>访问密钥</span>
        <code>{safeSecretHint}</code>
      </div>
      <CopyButton text={secret ?? ""} label="复制访问密钥" disabled={secretDisabled}
        onCopied={() => setLiveMessage("已复制访问密钥")} onError={copyFailure} />
    </div> : <div className="remote-mcp-copy-row">
      <div className="remote-mcp-copy-row__text">
        <span>Manus JSON 配置</span>
        <code>{safeManusHint}</code>
      </div>
      <CopyButton text={secret ? buildManusRemoteMcpConfig({ mcpUrl, secret }) : ""} label="复制 Manus JSON 配置"
        disabled={secretDisabled || !mcpUrl} onCopied={() => setLiveMessage("已复制 Manus JSON 配置")} onError={copyFailure} />
    </div>}
    <p className="remote-mcp-copy-status" role="status" aria-live="polite">{liveMessage}</p>
  </div>;
}
