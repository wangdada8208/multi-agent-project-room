import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, ClipboardCheck, Copy, Undo2 } from "lucide-react";
import {
  buildChecklistItemFromAttachment,
  buildCodeChangeTour,
  summarizeCodePatch,
  summarizeCodePatchInPlainLanguage,
  type AttachmentChecklistDraft,
  type CodePatchHunk,
  type CodePatchFile,
  type CodePatchSummary,
} from "../../lib/domain/attachmentReview";
import { awaitFontsReady, usePrefersReducedMotion } from "../../lib/ui-generation/helpers";
import { scan, type UIGenerationHandle } from "../../lib/ui-generation/ui-generation";
import { Button } from "../ui/Button";
import "./CodeChangeReview.css";

export interface ChecklistWriteResult {
  state: "added" | "existing";
  openChecklist?: () => void;
}

export type ReviewActionSyncResult = void | boolean | ChecklistWriteResult;
export type ReviewActionResult = ReviewActionSyncResult | Promise<ReviewActionSyncResult>;

export interface CodeChangeRequestContext {
  fileName: string;
  summary: CodePatchSummary;
  checklistDraft: AttachmentChecklistDraft;
  draftMessage: string;
}

interface CodeChangeReviewProps {
  fileName: string;
  patchText: string;
  byteSize: number;
  files: readonly CodePatchFile[];
  truncated?: boolean;
  senderLabel?: string;
  assigneeLabel?: string;
  onAddToChecklist?: (draft: AttachmentChecklistDraft) => ReviewActionResult;
  onRequestChanges?: (context: CodeChangeRequestContext) => ReviewActionResult;
  checklistSuccessLabel?: string;
  requestSuccessLabel?: string;
  analyzing?: boolean;
}

type ReviewFeedback =
  | { kind: "idle" }
  | { kind: "busy"; action: "add" | "request" | "copy" }
  | { kind: "success"; action: "add" | "request" | "copy"; message: string; openChecklist?: () => void }
  | { kind: "failure"; action: "add" | "request" | "copy"; message: string };

interface ComparisonRow {
  key: string;
  before: string;
  after: string;
  beforeLine: number | null;
  afterLine: number | null;
  tone: "same" | "added" | "removed" | "changed";
  truncated: boolean;
}

function decodePreviewEntities(text: string): string {
  return text
    .replace(/&lt;/gu, "<")
    .replace(/&gt;/gu, ">")
    .replace(/&quot;/gu, "\"")
    .replace(/&#39;/gu, "'")
    .replace(/&amp;/gu, "&");
}

function fileKindLabel(kind: CodePatchFile["kind"]): string {
  if (kind === "added_file") return "新文件";
  if (kind === "deleted_file") return "已删除";
  return "有修改";
}

function comparisonRowsForHunk(hunk: CodePatchHunk, hunkIndex: number): ComparisonRow[] {
  const rows: ComparisonRow[] = [];
  let index = 0;
  let serial = 0;
  while (index < hunk.lines.length) {
    const line = hunk.lines[index];
    if (line.kind === "context") {
      rows.push({
        key: `${hunkIndex}-${serial}`,
        before: decodePreviewEntities(line.content),
        after: decodePreviewEntities(line.content),
        beforeLine: line.oldLineNumber,
        afterLine: line.newLineNumber,
        tone: "same",
        truncated: line.truncated,
      });
      serial += 1;
      index += 1;
      continue;
    }

    const deleted = [];
    const added = [];
    while (index < hunk.lines.length && hunk.lines[index].kind !== "context") {
      const change = hunk.lines[index];
      if (change.kind === "deleted") deleted.push(change);
      else added.push(change);
      index += 1;
    }
    const rowCount = Math.max(deleted.length, added.length);
    for (let rowIndex = 0; rowIndex < rowCount; rowIndex += 1) {
      const before = deleted[rowIndex];
      const after = added[rowIndex];
      rows.push({
        key: `${hunkIndex}-${serial}`,
        before: before ? decodePreviewEntities(before.content) : "",
        after: after ? decodePreviewEntities(after.content) : "",
        beforeLine: before?.oldLineNumber ?? null,
        afterLine: after?.newLineNumber ?? null,
        tone: before && after ? "changed" : before ? "removed" : "added",
        truncated: Boolean(before?.truncated || after?.truncated),
      });
      serial += 1;
    }
  }
  return rows;
}

function actionFailedMessage(action: "add" | "request"): string {
  return action === "add" ? "还没有加入，请稍后再试。" : "还没有记下，请稍后再试。";
}

export function CodeChangeReview({
  fileName,
  patchText,
  byteSize,
  files,
  truncated = false,
  senderLabel,
  assigneeLabel,
  onAddToChecklist,
  onRequestChanges,
  checklistSuccessLabel = "已加入核对清单。",
  requestSuccessLabel = "已记下打回意见。",
  analyzing = false,
}: CodeChangeReviewProps) {
  const reviewId = useId();
  const [feedback, setFeedback] = useState<ReviewFeedback>({ kind: "idle" });
  const mountedRef = useRef(true);
  const reviewRef = useRef<HTMLElement | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const summary = useMemo(() => summarizeCodePatch(files), [files]);
  const plainSummary = useMemo(() => summarizeCodePatchInPlainLanguage(files), [files]);
  const tour = useMemo(() => buildCodeChangeTour(files), [files]);
  const checklistDraft = useMemo(() => buildChecklistItemFromAttachment({
    fileName,
    mimeType: "text/plain",
    byteSize,
    textContent: patchText,
    senderLabel,
    assigneeLabel,
  }), [fileName, byteSize, patchText, senderLabel, assigneeLabel]);
  const requestContext = useMemo<CodeChangeRequestContext>(() => ({
    fileName,
    summary,
    checklistDraft,
    draftMessage: `请修改这份代码变更：${fileName}。这份变更涉及 ${summary.fileCount} 个文件，新增 ${summary.addedCount} 行，删除 ${summary.deletedCount} 行。`,
  }), [fileName, summary, checklistDraft]);

  const runAction = async (action: "add" | "request") => {
    if (feedback.kind === "busy") return;
    const callback = action === "add" ? onAddToChecklist : onRequestChanges;
    if (!callback) return;
    setFeedback({ kind: "busy", action });
    try {
      const result = await (action === "add"
        ? onAddToChecklist?.(checklistDraft)
        : onRequestChanges?.(requestContext));
      if (!mountedRef.current) return;
      if (result === false) {
        setFeedback({ kind: "failure", action, message: actionFailedMessage(action) });
        return;
      }
      const checklistResult = action === "add" && result && typeof result === "object" ? result : null;
      setFeedback({
        kind: "success",
        action,
        message: checklistResult?.state === "existing"
          ? "已在核对清单中。"
          : action === "add" ? checklistSuccessLabel : requestSuccessLabel,
        ...(checklistResult?.openChecklist ? { openChecklist: checklistResult.openChecklist } : {}),
      });
    } catch {
      if (mountedRef.current) setFeedback({ kind: "failure", action, message: actionFailedMessage(action) });
    }
  };

  const busy = feedback.kind === "busy";
  const scanning = (busy || analyzing) && !reducedMotion;
  const showTruncationNotice = truncated || summary.truncated;
  const canCopy = patchText.trim().length > 0;

  useEffect(() => {
    if (!scanning) return undefined;
    const el = reviewRef.current;
    if (!el) return undefined;
    let cancelled = false;
    let run: UIGenerationHandle | null = null;
    void awaitFontsReady().then(() => {
      if (cancelled) return;
      run = scan(el);
    });
    return () => {
      cancelled = true;
      run?.cancel();
    };
  }, [scanning]);

  return (
    <article
      ref={reviewRef}
      className="code-change-review"
      data-busy={busy ? "true" : undefined}
      aria-label={`代码变更前后对照：${fileName}`}
    >
      <header className="code-change-review__header">
        <div className="code-change-review__intro">
          <h3>{fileName}</h3>
          <p>{plainSummary}</p>
        </div>
        <dl className="code-change-review__stats" aria-label="这份代码变更的统计">
          <div>
            <dt>改动文件</dt>
            <dd>{summary.fileCount}</dd>
          </div>
          <div className="code-change-review__added">
            <dt>新增行</dt>
            <dd>+{summary.addedCount}</dd>
          </div>
          <div className="code-change-review__removed">
            <dt>删除行</dt>
            <dd>−{summary.deletedCount}</dd>
          </div>
        </dl>
      </header>

      {showTruncationNotice && (
        <p className="code-change-review__notice" role="note">内容较多，只显示前一部分。请先核对能看见的改动。</p>
      )}

      {tour.length > 0 && (
        <section className="code-change-review__tour" aria-labelledby={`${reviewId}-tour`}>
          <h4 id={`${reviewId}-tour`}>先按顺序看这几块</h4>
          <ol className="code-change-review__tour-list">
            {tour.map((item, itemIndex) => (
              <li key={`${item.anchorId}-${item.displayPath}`}>
                <details className="code-change-review__tour-item">
                  <summary>
                    <span>{itemIndex + 1}. {item.displayPath}</span>
                    <span className="code-change-review__tour-kind">{item.kindLabel}</span>
                    <ChevronDown size={16} aria-hidden />
                  </summary>
                  <p className="code-change-review__tour-reason">{item.reason}</p>
                  <p className="code-change-review__tour-detail">{item.detail}</p>
                  <a href={`#${reviewId}-${item.anchorId}`} onClick={(event) => {
                    event.preventDefault();
                    const file = document.getElementById(event.currentTarget.hash.slice(1));
                    if (file instanceof HTMLDetailsElement) {
                      file.open = true;
                      file.scrollIntoView?.({ block: "start" });
                      file.querySelector("summary")?.focus({ preventScroll: true });
                    }
                  }}>看这块的前后对照</a>
                </details>
              </li>
            ))}
          </ol>
        </section>
      )}

      <div className="code-change-review__files">
        {files.length === 0 && (
          <p className="code-change-review__empty">没有识别出可以逐行对照的代码变更。</p>
        )}
        {files.map((file, fileIndex) => (
          <details className="code-change-review__file" open={fileIndex === 0} id={`${reviewId}-code-change-file-${fileIndex}`} key={`${file.displayPath}-${fileIndex}`}>
            <summary className="code-change-review__file-header">
              <span className="code-change-review__file-name">
                <span className={`code-change-review__file-kind code-change-review__file-kind--${file.kind}`}>{fileKindLabel(file.kind)}</span>
                <strong>{file.displayPath}</strong>
              </span>
              <span className="code-change-review__file-stats" aria-label={`新增 ${file.addedCount} 行，删除 ${file.deletedCount} 行`}>
                <span className="code-change-review__added">+{file.addedCount}</span>{" "}
                <span className="code-change-review__removed">−{file.deletedCount}</span>
              </span>
              <ChevronDown size={16} aria-hidden />
            </summary>
            {file.isBinary ? (
              <p className="code-change-review__empty">这种文件不能逐行对照，请确认来源后再打开。</p>
            ) : file.hunks.length === 0 ? (
              <p className="code-change-review__empty">没有可逐行对照的内容。</p>
            ) : (
              file.hunks.map((hunk, hunkIndex) => {
                const rows = comparisonRowsForHunk(hunk, hunkIndex);
                return (
                  <section className="code-change-review__hunk" key={`${fileIndex}-${hunkIndex}-${hunk.oldStart}-${hunk.newStart}`}>
                    <div className="code-change-review__hunk-header">
                      <span>改动位置 {hunkIndex + 1}</span>
                      {hunk.section && <span>{decodePreviewEntities(hunk.section)}</span>}
                    </div>
                    <div className="code-change-review__scroll" aria-label={`${file.displayPath} 的前后对照`}>
                      <table>
                        <thead>
                          <tr>
                            <th className="code-change-review__line-number" scope="col">改前</th>
                            <th scope="col">原来的内容</th>
                            <th className="code-change-review__line-number" scope="col">改后</th>
                            <th scope="col">现在的内容</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((row) => (
                            <tr key={row.key} data-tone={row.tone}>
                              <td className="code-change-review__line-number">{row.beforeLine ?? ""}</td>
                              <td className="code-change-review__code" data-empty={!row.before || undefined}><code>{row.before || " "}</code></td>
                              <td className="code-change-review__line-number">{row.afterLine ?? ""}</td>
                              <td className="code-change-review__code" data-empty={!row.after || undefined}><code>{row.after || " "}</code></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {(hunk.truncated || hunk.omittedLineCount > 0) && (
                      <p className="code-change-review__omitted">这一处还有未显示的内容。</p>
                    )}
                  </section>
                );
              })
            )}
          </details>
        ))}
      </div>

      {(onAddToChecklist || onRequestChanges || canCopy) && (
        <footer className="code-change-review__actions">
          {canCopy && <CopyPatchButton patchText={patchText} disabled={busy} onFeedback={setFeedback} />}
          {onRequestChanges && (
            <Button
              variant="secondary"
              icon={<Undo2 aria-hidden />}
              loading={busy && feedback.action === "request"}
              disabled={busy}
              onClick={() => void runAction("request")}
            >
              打回修改
            </Button>
          )}
          {onAddToChecklist && (
            <Button
              variant="primary"
              icon={<ClipboardCheck aria-hidden />}
              loading={busy && feedback.action === "add"}
              disabled={busy}
              onClick={() => void runAction("add")}
            >
              加入核对清单
            </Button>
          )}
          {(feedback.kind === "success" || feedback.kind === "failure") && (
            <p className={`code-change-review__feedback code-change-review__feedback--${feedback.kind}`} role={feedback.kind === "failure" ? "alert" : "status"}>
              <span>{feedback.message}</span>
              {feedback.kind === "success" && feedback.openChecklist && (
                <button type="button" className="code-change-review__open-checklist" onClick={feedback.openChecklist}>查看清单</button>
              )}
            </p>
          )}
        </footer>
      )}
    </article>
  );
}

function CopyPatchButton({ patchText, disabled, onFeedback }: {
  patchText: string;
  disabled: boolean;
  onFeedback: (feedback: ReviewFeedback) => void;
}) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopy = async () => {
    if (disabled || !patchText.trim()) return;
    if (!navigator.clipboard?.writeText) {
      onFeedback({ kind: "failure", action: "copy", message: "当前浏览器无法复制，请手动选择内容。" });
      return;
    }
    try {
      await navigator.clipboard.writeText(patchText);
      if (!mountedRef.current) return;
      setCopied(true);
      onFeedback({ kind: "success", action: "copy", message: "已复制改动内容。" });
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => {
        if (mountedRef.current) setCopied(false);
      }, 2000);
    } catch {
      if (mountedRef.current) {
        onFeedback({ kind: "failure", action: "copy", message: "复制失败，请手动选择内容。" });
      }
    }
  };

  return (
    <Button
      variant="ghost"
      icon={copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      disabled={disabled}
      onClick={() => void handleCopy()}
    >
      {copied ? "已复制" : "复制改动"}
    </Button>
  );
}
