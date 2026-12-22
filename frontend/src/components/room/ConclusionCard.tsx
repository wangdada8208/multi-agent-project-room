import { useEffect, useId, useRef, useState } from "react";
import { CheckCircle2, ListChecks } from "lucide-react";
import { distillConclusionCard, type ConclusionStatus } from "../../lib/domain/messageReadingFlow";
import type { MentionCandidate } from "../../lib/domain/mentions";
import { awaitFontsReady } from "../../lib/ui-generation/helpers";
import { generate, type UIGenerationHandle } from "../../lib/ui-generation/ui-generation";
import { Button } from "../ui/Button";
import { Tag } from "../ui/Tag";
import { FollowUpBar } from "./FollowUpBar";
import { MarkdownLite } from "./MarkdownLite";
import "./MessageStream.css";

export function ConclusionCard({ content, author, status, candidates, onPrefill, liveArrival = false }: {
  content: string;
  author: string;
  status?: ConclusionStatus;
  candidates?: readonly MentionCandidate[];
  onPrefill?: (text: string) => void;
  liveArrival?: boolean;
}) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const previewId = useId();
  const cardRef = useRef<HTMLElement | null>(null);
  const hasAnimatedRef = useRef(false);
  const distilled = distillConclusionCard(content, status);
  const statusTagLabel = distilled.status === "needs_review" ? distilled.shortConfirmLabel : distilled.statusLabel;

  useEffect(() => {
    if (!liveArrival || hasAnimatedRef.current) return undefined;
    const el = cardRef.current;
    if (!el) return undefined;
    hasAnimatedRef.current = true;
    let cancelled = false;
    let run: UIGenerationHandle | null = null;
    void awaitFontsReady().then(() => {
      if (cancelled) return;
      run = generate(el, { variant: "generation", mode: "skeleton" });
    });
    return () => {
      cancelled = true;
      run?.cancel();
    };
  }, [liveArrival]);

  return (
    <section
      ref={cardRef}
      className={`wb-conclusion wb-conclusion--${distilled.status}`}
      data-conclusion-status={distilled.status}
      data-preview-open={previewOpen ? "true" : "false"}
      aria-label={`任务结论：${distilled.statusLabel}`}
    >
      <header className="wb-conclusion__head">
        <span className="wb-conclusion__icon" aria-hidden="true">
          {distilled.status === "completed" ? <CheckCircle2 size={17} strokeWidth={1.9} /> : <ListChecks size={17} strokeWidth={1.9} />}
        </span>
        <div className="wb-conclusion__title">
          <small>任务结论 · {distilled.statusLabel}</small>
          {distilled.heading && <strong>{distilled.heading}</strong>}
        </div>
        <div className="wb-conclusion__badges">
          <Tag>{distilled.artifactLabel}</Tag>
          <Tag tone={distilled.statusTone}>{statusTagLabel}</Tag>
        </div>
      </header>
      <div className="wb-conclusion__body">
        <MarkdownLite text={distilled.body} candidates={candidates} checklist />
      </div>
      <div
        id={previewId}
        className={`wb-conclusion__preview-wrap${previewOpen ? " wb-conclusion__preview-wrap--open" : ""}`}
        data-open={previewOpen ? "true" : "false"}
        aria-hidden={!previewOpen}
        inert={!previewOpen}
      >
        <div className="wb-conclusion__preview-inner">
          <div className="wb-conclusion__preview" role="region" aria-label="成果物预览">
            <MarkdownLite text={distilled.rawText} candidates={candidates} checklist />
          </div>
        </div>
      </div>
      {onPrefill && <FollowUpBar kind="consensus" author={author} onPrefill={onPrefill} />}
      <footer className="wb-conclusion__foot">
        <small>{author} 提出 · 这次任务的结论</small>
        <div className="wb-conclusion__actions">
          <Button variant="ghost" size="sm" aria-expanded={previewOpen} aria-controls={previewId} onClick={() => setPreviewOpen((open) => !open)}>
            {previewOpen ? "收起预览" : "在房内预览"}
          </Button>
          {onPrefill && <>
            <Button variant="ghost" size="sm" onClick={() => onPrefill(`@${author} 请继续讨论这条结论。`)}>继续讨论</Button>
            <Button size="sm" onClick={() => onPrefill(`@${author} 我采纳这条结论。`)}>采纳结论</Button>
          </>}
        </div>
      </footer>
    </section>
  );
}
