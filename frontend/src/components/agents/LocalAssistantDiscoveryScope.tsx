import { Laptop, RefreshCw } from "lucide-react";
import { useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import { Button } from "../ui/Button";
import { AgentGlassBackdrop } from "./GlassBackdrop";
import {
  installedAssistantBadgeLabel,
  installedLocalAssistants,
  LOCAL_ASSISTANT_DISCOVERY_IDS,
  type LocalAssistantDiscoveryReport,
} from "./localAssistantDiscovery";

type DiscoveryCssProperties = CSSProperties & { [key: `--${string}`]: string | undefined };

export function LocalAssistantDiscoveryNotice({
  report,
  checking,
  freshScanning,
  checked,
  manualUnavailable,
  onRefresh,
}: {
  report: LocalAssistantDiscoveryReport | null;
  checking: boolean;
  freshScanning: boolean;
  checked: boolean;
  manualUnavailable: boolean;
  onRefresh: () => void;
}) {
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const installed = installedLocalAssistants(report);
  if (!checked && installed.length === 0) return null;
  const names = installed.map((assistant) => assistant.displayName).join("、");

  let title = "还没有连上电脑连接程序";
  let detail = "如果你已经打开它，可以重新扫描一次；也可以先复制下面的提示词。";
  if (freshScanning) {
    title = "正在重新扫描这台电脑…";
    detail = "扫描完成后，下面的已安装标记会马上更新。";
  } else if (installed.length > 0) {
    title = `已在这台电脑发现 ${installed.length} 个装好的助手`;
    detail = "点一张助手卡片，再复制给它的话。";
  } else if (report) {
    title = "这台电脑暂时没发现装好的常见助手";
    detail = "如果你刚装好一个助手，重新扫描一次就能看到。";
  } else if (manualUnavailable) {
    detail = "请先打开电脑上的连接程序，再点重新扫描。";
  }

  return (
    <section className="wb-local-discovery" aria-label="这台电脑上的助手">
      <AgentGlassBackdrop />
      <span className="wb-local-discovery__icon" aria-hidden="true"><Laptop size={17} strokeWidth={1.9} /></span>
      <div className="wb-local-discovery__copy" role="status">
        <strong>{title}</strong>
        <small>{detail}</small>
        {installed.length > 0 && <span className="sr-only">已安装：{names}</span>}
        {!report && (
          <details className="wb-local-discovery__advanced" onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}>
            <summary>查看高级说明</summary>
            {advancedOpen && (
              <p>
                技术排查：首次读取 <code>http://127.0.0.1:8790/api/discover</code>；手动重扫读取
                <code>http://127.0.0.1:8790/api/discover?fresh=1</code>。旧版连接程序会忽略 fresh=1 并按原样回答。
              </p>
            )}
          </details>
        )}
      </div>
      <Button variant="secondary" size="sm" disabled={checking} onClick={onRefresh} icon={<RefreshCw aria-hidden="true" />}>
        {freshScanning ? "正在扫描…" : "重新扫描本电脑"}
      </Button>
    </section>
  );
}

export function LocalAssistantDiscoveryScope({
  report,
  checking,
  freshScanning,
  checked,
  manualUnavailable,
  onRefresh,
  onPresetPick,
  children,
}: {
  report: LocalAssistantDiscoveryReport | null;
  checking: boolean;
  freshScanning: boolean;
  checked: boolean;
  manualUnavailable: boolean;
  onRefresh: () => void;
  onPresetPick: () => void;
  children: ReactNode;
}) {
  const installedById = new Map(installedLocalAssistants(report).map((assistant) => [assistant.id, assistant]));
  const style: DiscoveryCssProperties = {};
  for (const id of LOCAL_ASSISTANT_DISCOVERY_IDS) {
    const assistant = installedById.get(id);
    if (assistant) style[`--wb-discovery-label-${id}`] = JSON.stringify(installedAssistantBadgeLabel(assistant));
  }

  function noticePresetPick(event: MouseEvent<HTMLDivElement>) {
    if (event.target instanceof Element && event.target.closest('[role="radio"]')) onPresetPick();
  }

  return (
    <div
      className="wb-local-assistant-scope"
      style={style}
      data-discovered-claude={installedById.has("claude") ? "true" : undefined}
      data-discovered-codex={installedById.has("codex") ? "true" : undefined}
      data-discovered-gemini={installedById.has("gemini") ? "true" : undefined}
      data-discovered-devin={installedById.has("devin") ? "true" : undefined}
      data-discovered-cursor={installedById.has("cursor") ? "true" : undefined}
      onClickCapture={noticePresetPick}
    >
      <LocalAssistantDiscoveryNotice
        report={report}
        checking={checking}
        freshScanning={freshScanning}
        checked={checked}
        manualUnavailable={manualUnavailable}
        onRefresh={onRefresh}
      />
      {children}
    </div>
  );
}
