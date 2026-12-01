import { Laptop, RefreshCw } from "lucide-react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";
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
  onRefresh,
}: {
  report: LocalAssistantDiscoveryReport | null;
  checking: boolean;
  onRefresh: () => void;
}) {
  const installed = installedLocalAssistants(report);
  if (installed.length === 0) return null;
  const names = installed.map((assistant) => assistant.displayName).join("、");

  return (
    <section className="wb-local-discovery" aria-label="这台电脑上的助手">
      <AgentGlassBackdrop />
      <span className="wb-local-discovery__icon" aria-hidden="true"><Laptop size={17} strokeWidth={1.9} /></span>
      <div className="wb-local-discovery__copy" role="status">
        <strong>已在这台电脑发现 {installed.length} 个装好的助手</strong>
        <small>点一张助手卡片，再复制给它的话。</small>
        <span className="sr-only">已安装：{names}</span>
      </div>
      <Button variant="secondary" size="sm" disabled={checking} onClick={onRefresh} icon={<RefreshCw aria-hidden="true" />}>
        {checking ? "检查中…" : "重新检查"}
      </Button>
    </section>
  );
}

export function LocalAssistantDiscoveryScope({
  report,
  checking,
  onRefresh,
  onPresetPick,
  children,
}: {
  report: LocalAssistantDiscoveryReport | null;
  checking: boolean;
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
      <LocalAssistantDiscoveryNotice report={report} checking={checking} onRefresh={onRefresh} />
      {children}
    </div>
  );
}
