import { useRef, useState, type FormEvent } from "react";
import { validateRemoteTokenDraft } from "../../../lib/domain/panelShellAndCloudConnect";
import { Button, type ButtonStatus } from "../../ui/Button";
import { formatRemoteMcpError, REMOTE_MCP_SCOPES, type RemoteMcpScope } from "../../../lib/remoteMcp";
import type { RemoteMcpTokenIssueInput } from "../../../hooks/agents/useRemoteMcpTokens";

const SCOPE_COPY: Record<RemoteMcpScope, { label: string; help: string }> = {
  read: { label: "读取", help: "查看房间基础信息和允许读取的内容" },
  write: { label: "发言", help: "以你的身份在明文房间发言" },
  tasks: { label: "任务", help: "查看和创建任务" },
  approvals: { label: "审批", help: "查看并处理等待批准的请求" },
};

export function RemoteMcpTokenIssuer({ roomSelected, unavailable, disabled, issuing, error, onIssue }: {
  roomSelected: boolean;
  unavailable: boolean;
  disabled?: boolean;
  issuing: boolean;
  error: unknown;
  onIssue: (input: RemoteMcpTokenIssueInput) => Promise<unknown>;
}) {
  const [name, setName] = useState("手机上的 Instinct");
  const [scopes, setScopes] = useState<RemoteMcpScope[]>(["read", "write"]);
  const [expiresInDays, setExpiresInDays] = useState(7);
  const [issuedOk, setIssuedOk] = useState(false);
  const [validationError, setValidationError] = useState("");
  const inFlightRef = useRef(false);
  const blocked = disabled || unavailable || !roomSelected || !scopes.length;

  function toggle(scope: RemoteMcpScope) {
    setIssuedOk(false);
    setValidationError("");
    setScopes((current) => current.includes(scope)
      ? current.filter((item) => item !== scope)
      : [...current, scope]);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (blocked || issuing || inFlightRef.current) return;
    const validated = validateRemoteTokenDraft({ name, scopes, expiresInDays });
    if (!validated.ok) {
      setIssuedOk(false);
      setValidationError(validated.error);
      return;
    }
    setValidationError("");
    setIssuedOk(false);
    inFlightRef.current = true;
    void onIssue(validated.draft)
      .then(() => setIssuedOk(true))
      .catch(() => setIssuedOk(false))
      .finally(() => { inFlightRef.current = false; });
  }

  const buttonStatus: ButtonStatus = issuing ? "loading" : issuedOk ? "success" : error ? "error" : "idle";

  return <form className="remote-mcp-issuer" onSubmit={submit}>
    <div className="remote-mcp-issuer__grid">
      <label className="remote-mcp-field">连接名称
        <input className="input" value={name} maxLength={80} required disabled={disabled || unavailable}
          onChange={(event) => {
            setValidationError("");
            setName(event.target.value);
          }} />
      </label>
      <label className="remote-mcp-field">有效期
        <select className="input" value={expiresInDays} disabled={disabled || unavailable}
          onChange={(event) => setExpiresInDays(Number(event.target.value))}>
          <option value={1}>1 天</option>
          <option value={7}>7 天</option>
          <option value={30}>30 天</option>
        </select>
      </label>
    </div>
    <fieldset className="remote-mcp-scopes" disabled={disabled || unavailable}>
      <legend>允许这个云端代理做什么</legend>
      {REMOTE_MCP_SCOPES.map((scope) => <label key={scope} className="remote-mcp-scope">
        <input type="checkbox" checked={scopes.includes(scope)} onChange={() => toggle(scope)} />
        <span className="remote-mcp-scope__box" aria-hidden="true" />
        <span className="remote-mcp-scope__copy"><strong>{SCOPE_COPY[scope].label}</strong><small>{SCOPE_COPY[scope].help}</small></span>
      </label>)}
    </fieldset>
    <div className="remote-mcp-issuer__actions">
      <Button type="submit" status={buttonStatus} disabled={blocked}>
        {!roomSelected ? "先选择房间" : unavailable ? "通道准备中" : "生成接入密钥"}
      </Button>
      <p>密钥只显示一次。复制后如果丢失，请吊销并重新生成。</p>
    </div>
    {validationError ? <p className="remote-mcp-error t-alert-reveal" role="alert">{validationError}</p> : null}
    {error ? <p className="remote-mcp-error t-alert-reveal" role="alert">{formatRemoteMcpError(error, "生成接入密钥失败，请重试")}</p> : null}
  </form>;
}
