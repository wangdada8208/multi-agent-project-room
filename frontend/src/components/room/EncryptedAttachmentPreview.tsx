import { useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, ClipboardCheck, Download, FileText, LockKeyhole } from "lucide-react";
import { Modal, Progress, Sheet } from "glisse";
import "../ui/glisseCompat";
import {
  buildChecklistItemFromAttachment,
  classifyAttachmentPreview,
  parseUnifiedPatch,
  type AttachmentChecklistDraft,
  type AttachmentPreviewClassification,
  type UnifiedPatchParseResult,
} from "../../lib/domain/attachmentReview";
import { formatSafeAttachmentSize, sanitizeSafeFileName } from "../../lib/domain/messageStreamPresence";
import {
  buildAttachmentSummaryCard,
  describeEncryptedAttachmentTrust,
} from "../../domain/roomWorkstreamAndAttachmentUx";
import {
  decryptXmtpAttachment,
  XmtpAttachmentError,
  type XmtpAttachmentPlaintext,
} from "../../lib/xmtpAttachments";
import {
  ChunkedAttachmentError,
  decryptStoredChunkedXmtpAttachment,
  getChunkedAttachmentReception,
  readChunkedAttachmentManifest,
  subscribeChunkedAttachmentReception,
  type ChunkedAttachmentManifest,
} from "../../lib/encryptedAttachmentChunks";
import { Button } from "../ui/Button";
import { CodeChangeReview, type CodeChangeRequestContext, type ReviewActionResult } from "./CodeChangeReview";
import "./EncryptedAttachmentPreview.css";

interface EncryptedAttachmentPreviewProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  envelope: unknown;
  attachmentKey: unknown;
  senderLabel?: string;
  assigneeLabel?: string;
  layout?: "auto" | "modal" | "sheet";
  onAddToChecklist?: (draft: AttachmentChecklistDraft) => ReviewActionResult;
  onRequestChanges?: (context: CodeChangeRequestContext) => ReviewActionResult;
  requestSuccessLabel?: string;
}

type PreviewState =
  | { kind: "idle" }
  | { kind: "decrypting"; progress: number }
  | { kind: "receiving"; receivedChunks: number; totalChunks: number }
  | { kind: "cancelled" }
  | { kind: "error"; message: string }
  | {
      kind: "ready";
      plaintext: XmtpAttachmentPlaintext;
      classification: AttachmentPreviewClassification;
      textContent?: string;
      patchResult: UnifiedPatchParseResult | null;
      objectUrl: string | null;
    };

interface PreparedPreview {
  classification: AttachmentPreviewClassification;
  textContent?: string;
  patchResult: UnifiedPatchParseResult | null;
  objectUrl: string | null;
}

const TEXT_SAMPLE_BYTES = 4096;
const DOCUMENT_PREVIEW_CHARS = 24000;

function decodeUtf8(bytes: Uint8Array): string {
  return new TextDecoder("utf-8", { fatal: false }).decode(bytes);
}

function isPdfAttachment(fileName: string, mimeType: string): boolean {
  return mimeType.toLowerCase() === "application/pdf" || fileName.toLowerCase().endsWith(".pdf");
}

function preparePreview(plaintext: XmtpAttachmentPlaintext): PreparedPreview {
  const byteSize = plaintext.bytes.byteLength;
  const baseInput = {
    fileName: plaintext.fileName,
    mimeType: plaintext.mimeType,
    byteSize,
  };
  const firstClassification = classifyAttachmentPreview(baseInput);
  const pdf = isPdfAttachment(plaintext.fileName, plaintext.mimeType);
  let textContent: string | undefined;
  let classification = firstClassification;

  if (firstClassification.kind !== "image" && !pdf && byteSize > 0) {
    const sample = decodeUtf8(plaintext.bytes.subarray(0, Math.min(byteSize, TEXT_SAMPLE_BYTES)));
    const sampled = classifyAttachmentPreview({ ...baseInput, textContent: sample });
    if (sampled.status !== "unsupported_type" && byteSize <= sampled.previewLimitBytes) {
      textContent = decodeUtf8(plaintext.bytes.subarray(0, Math.min(byteSize, sampled.previewLimitBytes)));
      classification = classifyAttachmentPreview({ ...baseInput, textContent });
    } else {
      classification = sampled;
      textContent = sample;
    }
  }

  const patchResult = classification.kind === "code_patch" && classification.canPreview && textContent
    ? parseUnifiedPatch(textContent)
    : null;
  let objectUrl: string | null = null;
  if (
    (classification.kind === "image" || pdf)
    && classification.canPreview
    && typeof URL !== "undefined"
    && typeof URL.createObjectURL === "function"
  ) {
    const imageBytes = new Uint8Array(new ArrayBuffer(plaintext.bytes.byteLength));
    imageBytes.set(plaintext.bytes);
    objectUrl = URL.createObjectURL(new Blob([imageBytes.buffer], { type: plaintext.mimeType || (pdf ? "application/pdf" : "application/octet-stream") }));
  }
  return { classification, textContent, patchResult, objectUrl };
}

function errorMessage(error: unknown): string {
  if (error instanceof ChunkedAttachmentError) return error.message;
  if (error instanceof XmtpAttachmentError) return error.message;
  return "附件没有打开。请再试一次。";
}

function useNarrowViewport(): boolean {
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && window.innerWidth < 768);
  useEffect(() => {
    const update = () => setNarrow(window.innerWidth < 768 || window.matchMedia("(max-width: 767px)").matches);
    update();
    window.addEventListener("resize", update);
    const query = window.matchMedia("(max-width: 767px)");
    query.addEventListener?.("change", update);
    return () => {
      window.removeEventListener("resize", update);
      query.removeEventListener?.("change", update);
    };
  }, []);
  return narrow;
}


export function sanitizeAttachmentDownloadName(fileName: string): string {
  return sanitizeSafeFileName(fileName, "附件", 120);
}

function saveAttachmentBytes(plaintext: XmtpAttachmentPlaintext): boolean {
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function" || typeof document === "undefined") return false;
  const copy = new Uint8Array(new ArrayBuffer(plaintext.bytes.byteLength));
  copy.set(plaintext.bytes);
  const url = URL.createObjectURL(new Blob([copy.buffer], { type: plaintext.mimeType || "application/octet-stream" }));
  try {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = sanitizeAttachmentDownloadName(plaintext.fileName);
    anchor.rel = "noopener";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    return true;
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }
}

function SaveOriginalButton({ plaintext }: { plaintext: XmtpAttachmentPlaintext }) {
  const [failed, setFailed] = useState(false);
  return (
    <div className="encrypted-attachment-preview__save-original">
      <Button variant="secondary" icon={<Download aria-hidden />} onClick={() => setFailed(!saveAttachmentBytes(plaintext))}>
        保存原文件
      </Button>
      {failed && <p role="alert">这个浏览器没有允许下载，请换浏览器再试。</p>}
    </div>
  );
}

function GenericAttachmentActions({ draft, onAddToChecklist }: {
  draft: AttachmentChecklistDraft;
  onAddToChecklist?: (draft: AttachmentChecklistDraft) => ReviewActionResult;
}) {
  const [state, setState] = useState<"idle" | "busy" | "added" | "existing" | "failed">("idle");
  const [openChecklist, setOpenChecklist] = useState<(() => void) | null>(null);
  if (!onAddToChecklist) return null;
  const add = async () => {
    setState("busy");
    try {
      const result = await onAddToChecklist(draft);
      if (result === false) {
        setState("failed");
        setOpenChecklist(null);
      } else if (result && typeof result === "object") {
        setState(result.state);
        setOpenChecklist(() => result.openChecklist ?? null);
      } else {
        setState("added");
        setOpenChecklist(null);
      }
    } catch {
      setState("failed");
    }
  };
  return (
    <div className="encrypted-attachment-preview__generic-actions">
      <Button variant="primary" icon={<ClipboardCheck aria-hidden />} loading={state === "busy"} onClick={() => void add()}>
        加入核对清单
      </Button>
      {(state === "added" || state === "existing") && (
        <p role="status">
          <span>{state === "existing" ? "已在核对清单中。" : "已加入核对清单。"}</span>
          {openChecklist && <button type="button" className="encrypted-attachment-preview__open-checklist" onClick={openChecklist}>查看清单</button>}
        </p>
      )}
      {state === "failed" && <p role="alert">还没有加入，请稍后再试。</p>}
    </div>
  );
}

function ReadyPreview({ state, senderLabel, assigneeLabel, onAddToChecklist, onRequestChanges, requestSuccessLabel }: {
  state: Extract<PreviewState, { kind: "ready" }>;
  senderLabel?: string;
  assigneeLabel?: string;
  onAddToChecklist?: (draft: AttachmentChecklistDraft) => ReviewActionResult;
  onRequestChanges?: (context: CodeChangeRequestContext) => ReviewActionResult;
  requestSuccessLabel?: string;
}) {
  const { plaintext, classification, textContent, patchResult, objectUrl } = state;
  const checklistDraft = useMemo(() => buildChecklistItemFromAttachment({
    fileName: plaintext.fileName,
    mimeType: plaintext.mimeType,
    byteSize: plaintext.bytes.byteLength,
    textContent,
    senderLabel,
    assigneeLabel,
  }), [plaintext, textContent, senderLabel, assigneeLabel]);
  const summary = buildAttachmentSummaryCard({ fileName: plaintext.fileName, mimeType: plaintext.mimeType, byteSize: plaintext.bytes.byteLength });

  if (classification.kind === "code_patch" && classification.canPreview && patchResult && textContent) {
    return (
      <>
      <SaveOriginalButton plaintext={plaintext} />
      <CodeChangeReview
        fileName={plaintext.fileName}
        patchText={textContent}
        byteSize={plaintext.bytes.byteLength}
        files={patchResult.files}
        truncated={patchResult.truncated}
        senderLabel={senderLabel}
        assigneeLabel={assigneeLabel}
        onAddToChecklist={onAddToChecklist}
        onRequestChanges={onRequestChanges}
        requestSuccessLabel={requestSuccessLabel}
      />
      </>
    );
  }

  return (
    <div className="encrypted-attachment-preview__file-preview" data-category={summary.category.category} data-preview-mode={summary.preview.mode}>
      <header className="encrypted-attachment-preview__file-head">
        <span className="encrypted-attachment-preview__file-icon" aria-hidden><FileText size={18} /></span>
        <div>
          <h3>{plaintext.fileName || "未命名附件"}</h3>
          <p>{formatSafeAttachmentSize(plaintext.bytes.byteLength)} · {classification.statusLabel}</p>
        </div>
      </header>
      {classification.kind === "image" && classification.canPreview && objectUrl ? (
        <figure className="encrypted-attachment-preview__image-frame">
          <img src={objectUrl} alt={`${plaintext.fileName || "图片附件"} 的本机预览`} />
          <figcaption>图片只在这台设备上解开显示，没有发给服务中心。</figcaption>
        </figure>
      ) : isPdfAttachment(plaintext.fileName, plaintext.mimeType) && classification.canPreview && objectUrl ? (
        <div className="encrypted-attachment-preview__pdf-frame">
          <iframe src={objectUrl} title={`${plaintext.fileName || "PDF 附件"} 的本机预览`} />
          <p>这份 PDF 只在这台设备上解开显示，没有发给服务中心。</p>
        </div>
      ) : classification.kind === "document" && classification.canPreview && textContent ? (
        <div className="encrypted-attachment-preview__document">
          <div className="encrypted-attachment-preview__document-scroll" tabIndex={0} aria-label="文档内容，可滚动查看">
            <pre>{textContent.slice(0, DOCUMENT_PREVIEW_CHARS)}</pre>
          </div>
          {textContent.length > DOCUMENT_PREVIEW_CHARS && <p>内容较长，只显示前一部分。</p>}
        </div>
      ) : (
        <div className="encrypted-attachment-preview__unsupported" role="note">
          <CircleAlert size={18} aria-hidden />
          <div>
            <strong>{classification.statusLabel}</strong>
            <p>{classification.reason}</p>
          </div>
        </div>
      )}
      <div className="encrypted-attachment-preview__actions-row">
        <SaveOriginalButton plaintext={plaintext} />
        <GenericAttachmentActions draft={checklistDraft} onAddToChecklist={onAddToChecklist} />
      </div>
    </div>
  );
}

export function EncryptedAttachmentPreview({
  open,
  onOpenChange,
  envelope,
  attachmentKey,
  senderLabel,
  assigneeLabel,
  layout = "auto",
  onAddToChecklist,
  onRequestChanges,
  requestSuccessLabel,
}: EncryptedAttachmentPreviewProps) {
  const [state, setState] = useState<PreviewState>({ kind: "idle" });
  const [sheetPoint, setSheetPoint] = useState<number | string | null>(0.94);
  const controllerRef = useRef<AbortController | null>(null);
  const decryptPanelRef = useRef<HTMLDivElement | null>(null);
  const narrow = useNarrowViewport();
  const useSheet = layout === "sheet" || (layout === "auto" && narrow);

  useEffect(() => {
    if (!open || state.kind !== "decrypting") return;
    const target = decryptPanelRef.current;
    if (!target) return;
    let cancelled = false;
    let stopScan: (() => void) | null = null;
    void import("../../lib/motion/e2eeScanOverlay").then(({ startE2eeScan }) => {
      if (cancelled) return;
      const handle = startE2eeScan(target);
      stopScan = handle.cancel;
    });
    return () => {
      cancelled = true;
      stopScan?.();
    };
  }, [open, state.kind]);

  useEffect(() => {
    if (!open) {
      setState({ kind: "idle" });
      return;
    }
    let active = true;
    let objectUrl: string | null = null;
    let unsubscribeReception: (() => void) | null = null;
    let assemblyStarted = false;
    const controller = new AbortController();
    controllerRef.current = controller;
    setState({ kind: "decrypting", progress: 0 });

    const finishWithPlaintext = (plaintext: XmtpAttachmentPlaintext) => {
      if (!active) return;
      const prepared = preparePreview(plaintext);
      objectUrl = prepared.objectUrl;
      setState({ kind: "ready", plaintext, ...prepared });
    };
    const failWith = (error: unknown) => {
      if (!active) return;
      if ((error instanceof XmtpAttachmentError || error instanceof ChunkedAttachmentError) && error.code === "aborted") {
        setState({ kind: "cancelled" });
        return;
      }
      setState({ kind: "error", message: errorMessage(error) });
    };
    const assembleChunked = (manifest: ChunkedAttachmentManifest) => {
      if (assemblyStarted || !active) return;
      assemblyStarted = true;
      setState({ kind: "decrypting", progress: 0 });
      void decryptStoredChunkedXmtpAttachment({
        manifest,
        key: attachmentKey,
        signal: controller.signal,
        onProgress: (progress) => {
          if (active) setState({ kind: "decrypting", progress });
        },
      }).then(finishWithPlaintext).catch(failWith);
    };
    const updateChunkReception = (manifest: ChunkedAttachmentManifest) => {
      if (!active || assemblyStarted) return;
      const reception = getChunkedAttachmentReception(manifest.attachmentId);
      if (reception.conflicted) {
        assemblyStarted = true;
        setState({ kind: "error", message: "文件传输不完整，请让对方重发。" });
        return;
      }
      if (reception.receivedCount >= manifest.chunkCount) {
        assembleChunked(manifest);
        return;
      }
      setState({
        kind: "receiving",
        receivedChunks: reception.receivedCount,
        totalChunks: manifest.chunkCount,
      });
    };

    void (async () => {
      try {
        const chunkedManifest = await readChunkedAttachmentManifest({
          envelope,
          key: attachmentKey,
          signal: controller.signal,
        });
        if (!active) return;
        if (chunkedManifest) {
          updateChunkReception(chunkedManifest);
          unsubscribeReception = subscribeChunkedAttachmentReception(() => updateChunkReception(chunkedManifest));
          return;
        }
        const plaintext = await decryptXmtpAttachment({
          envelope,
          key: attachmentKey,
          signal: controller.signal,
          onProgress: (progress) => {
            if (active) setState({ kind: "decrypting", progress });
          },
        });
        finishWithPlaintext(plaintext);
      } catch (error) {
        failWith(error);
      }
    })();
    return () => {
      active = false;
      controller.abort();
      unsubscribeReception?.();
      if (controllerRef.current === controller) controllerRef.current = null;
      if (objectUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(objectUrl);
    };
  }, [open, envelope, attachmentKey]);

  const cancelDecryption = () => {
    controllerRef.current?.abort();
    setState({ kind: "cancelled" });
  };

  const content = (
    <div className="encrypted-attachment-preview__content">
      <div className="encrypted-attachment-preview__privacy" data-trust-badge={describeEncryptedAttachmentTrust({ byteSize: 0 }).badge}>
        <LockKeyhole size={14} aria-hidden />
        <span>只在这台设备上解开查看；文件名、内容和附件密钥不会发给服务中心。</span>
      </div>
      {state.kind === "decrypting" && (
        <div
          key="decrypting"
          ref={decryptPanelRef}
          className="encrypted-attachment-preview__waiting encrypted-attachment-preview__stage"
          data-stage="decrypting"
        >
          <strong>正在本机解开附件</strong>
          <Progress aria-label="附件解密进度" value={state.progress > 0 ? state.progress : undefined} />
          <div className="encrypted-attachment-preview__waiting-row">
            <span>{Math.round(state.progress * 100)}%</span>
            <Button variant="secondary" onClick={cancelDecryption}>取消</Button>
          </div>
        </div>
      )}
      {state.kind === "receiving" && (
        <div
          key="receiving"
          className="encrypted-attachment-preview__waiting encrypted-attachment-preview__waiting--receiving encrypted-attachment-preview__stage"
          data-stage="receiving"
          role="status"
          aria-live="polite"
        >
          <strong>正在接收加密附件</strong>
          <Progress
            aria-label="附件接收进度"
            value={state.totalChunks === 0 ? 1 : state.receivedChunks > 0 ? state.receivedChunks / state.totalChunks : undefined}
          />
          <div className="encrypted-attachment-preview__waiting-row">
            <span>已收到 {state.receivedChunks}/{state.totalChunks} 块</span>
            <span>收齐后自动打开</span>
          </div>
          <p className="encrypted-attachment-preview__receiving-hint">如果长时间停在这里，请让对方重发。</p>
        </div>
      )}
      {state.kind === "cancelled" && (
        <div
          key="cancelled"
          className="encrypted-attachment-preview__notice encrypted-attachment-preview__stage"
          data-stage="cancelled"
          role="status"
        >
          <strong>已取消。</strong>
          <p>附件没有继续处理。关闭这个窗口后，可以重新打开。</p>
        </div>
      )}
      {state.kind === "error" && (
        <div
          key="error"
          className="encrypted-attachment-preview__notice encrypted-attachment-preview__notice--error encrypted-attachment-preview__stage"
          data-stage="error"
          role="alert"
        >
          <strong>附件没有打开</strong>
          <p>{state.message}</p>
        </div>
      )}
      {state.kind === "ready" && (
        <div key="ready" className="encrypted-attachment-preview__stage" data-stage="ready">
          <ReadyPreview
            state={state}
            senderLabel={senderLabel}
            assigneeLabel={assigneeLabel}
            onAddToChecklist={onAddToChecklist}
            onRequestChanges={onRequestChanges}
            requestSuccessLabel={requestSuccessLabel}
          />
        </div>
      )}
    </div>
  );

  if (useSheet) {
    return (
      <Sheet
        open={open}
        onOpenChange={onOpenChange}
        title="附件预览"
        closeButton
        snapPoints={[0.72, 0.94]}
        activeSnapPoint={sheetPoint}
        setActiveSnapPoint={setSheetPoint}
        fadeFromIndex={0}
        fullWidth
        className="encrypted-attachment-preview encrypted-attachment-preview--sheet"
      >
        {content}
      </Sheet>
    );
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="附件预览"
      size="lg"
      className="encrypted-attachment-preview encrypted-attachment-preview--modal"
    >
      {content}
    </Modal>
  );
}
