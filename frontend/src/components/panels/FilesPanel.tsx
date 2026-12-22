import { useCallback, useEffect, useRef, useState } from "react";
import { Download, FileText, FolderOpen, Upload } from "lucide-react";
import { apiFetch } from "../../lib/api";
import {
  ARTIFACT_PREVIEW_MAX_CHARS,
  artifactKindLabel,
  artifactSourceLabel,
  isMarkdownArtifact,
  isPreviewableTextFile,
} from "../../lib/domain/artifacts";
import {
  computePanelEmptyState,
  filterAndSortPanelFiles,
  formatFileByteSize,
} from "../../lib/domain/panelShellAndCloudConnect";
import { summarizeRoomFiles } from "../../lib/domain/roomCreationRoutines";
import { MarkdownLite } from "../room/MarkdownLite";

interface RoomFile {
  id: string;
  room_id: string;
  filename: string;
  size: number;
  uploaded_by: string;
  uploaded_at: string;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

type PreviewState =
  | { status: "loading" }
  | { status: "ready"; text: string; truncated: boolean }
  | { status: "error" };

export function FilesPanel({ roomId }: { roomId: string }) {
  const [files, setFiles] = useState<RoomFile[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [previews, setPreviews] = useState<ReadonlyMap<string, PreviewState>>(() => new Map());
  const [openPreviewId, setOpenPreviewId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const mountedRef = useRef(true);
  const uploadInFlightRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const loadFiles = useCallback(async () => {
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/files`);
      if (res.ok && mountedRef.current) {
        const data = await res.json();
        if (mountedRef.current) setFiles(filterAndSortPanelFiles(data.files ?? [], { sort: "newest" }));
      }
    } catch { /* 静默，下轮重试 */ }
  }, [roomId]);

  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  async function handleUpload(fileList: FileList | null) {
    if (!fileList?.length) return;
    if (uploadInFlightRef.current) return;
    uploadInFlightRef.current = true;
    setUploading(true);
    setError("");
    try {
      for (const file of Array.from(fileList)) {
        const form = new FormData();
        form.append("file", file);
        const res = await apiFetch(`/api/v1/rooms/${roomId}/files/upload`, {
          method: "POST",
          body: form,
        });
        if (!res.ok) {
          if (mountedRef.current) setError(`上传失败: ${file.name}`);
          break;
        }
      }
      await loadFiles();
    } catch {
      if (mountedRef.current) setError("网络错误");
    } finally {
      uploadInFlightRef.current = false;
      if (mountedRef.current) setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function handleDownload(file: RoomFile) {
    setError("");
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/files/${file.id}/download`);
      if (!res.ok) {
        setError(`下载失败: ${file.filename}`);
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = file.filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      setError("网络错误");
    }
  }

  async function togglePreview(file: RoomFile) {
    if (openPreviewId === file.id) {
      setOpenPreviewId(null);
      return;
    }
    setOpenPreviewId(file.id);
    if (previews.has(file.id)) return;
    setPreviews((current) => new Map(current).set(file.id, { status: "loading" }));
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/files/${file.id}/download`);
      if (!res.ok) throw new Error("preview failed");
      const full = await res.text();
      if (!mountedRef.current) return;
      const truncated = full.length > ARTIFACT_PREVIEW_MAX_CHARS;
      setPreviews((current) => new Map(current).set(file.id, {
        status: "ready",
        text: truncated ? full.slice(0, ARTIFACT_PREVIEW_MAX_CHARS) : full,
        truncated,
      }));
    } catch {
      if (mountedRef.current) setPreviews((current) => new Map(current).set(file.id, { status: "error" }));
    }
  }

  const summary = summarizeRoomFiles(files);
  const emptyState = computePanelEmptyState("files");

  return (
    <section className="panel-section wb-files" aria-labelledby="room-files-title">
      <div className="wb-files__header">
        <div className="wb-files__heading">
          <h3 id="room-files-title">
            <FolderOpen size={16} strokeWidth={1.9} aria-hidden="true" />
            <span>房间文件</span>
          </h3>
          <span className="wb-files__summary">{summary.summaryText}</span>
        </div>
        <button
          type="button"
          className="btn btn-primary wb-files__upload"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
        >
          <Upload size={15} strokeWidth={1.9} aria-hidden="true" />
          <span>{uploading ? "上传中..." : "上传文件"}</span>
        </button>
      </div>
      <p className="wb-files__intro">将需要一起查看的文件放在这里，房间成员可以下载。</p>
      <input
        ref={inputRef}
        type="file"
        aria-label="选择要上传的房间文件"
        multiple
        hidden
        onChange={(e) => void handleUpload(e.target.files)}
      />
      {error && <p className="panel-error" role="alert">{error}</p>}

      {files.length === 0 ? (
        <div className="wb-files__empty" role="status" aria-label={emptyState.title}>
          <strong>还没有共享文件。</strong>
          <span>{emptyState.body}</span>
        </div>
      ) : (
        <div className="wb-files__entries">
          {files.map((f) => {
            const previewable = isPreviewableTextFile(f.filename, f.size);
            const preview = previews.get(f.id);
            const previewOpen = openPreviewId === f.id;
            return (
              <div key={f.id} className="file-entry">
                <div className="file-row pd-row">
                  <span className="file-row__icon-box" aria-hidden="true">
                    <FileText size={16} strokeWidth={1.9} className="file-row__icon" />
                  </span>
                  <div className="file-row__info">
                    <span className="file-row__name">{f.filename}</span>
                    <small>{artifactKindLabel(f.filename)} · {Number.isFinite(f.size) && f.size >= 0 ? formatSize(f.size) : formatFileByteSize(f.size)} · {artifactSourceLabel({ actorName: f.uploaded_by, uploadedAt: f.uploaded_at })}</small>
                  </div>
                  {previewable && (
                    <button
                      type="button"
                      className="file-row__preview"
                      aria-expanded={previewOpen}
                      aria-controls={`file-preview-${f.id}`}
                      onClick={() => void togglePreview(f)}
                    >
                      {previewOpen ? "收起" : "预览"}
                    </button>
                  )}
                  <button
                    type="button"
                    className="file-row__download"
                    aria-label={`下载 ${f.filename}`}
                    title="下载"
                    onClick={() => void handleDownload(f)}
                  >
                    <Download size={16} strokeWidth={1.85} aria-hidden="true" />
                  </button>
                </div>
                {previewable && previewOpen && (
                  <div className="file-preview" id={`file-preview-${f.id}`} role="region" aria-label={`${f.filename} 预览`}>
                    {preview?.status === "loading" || !preview ? (
                      <p role="status">正在打开预览…</p>
                    ) : preview.status === "error" ? (
                      <p role="status">预览没打开，下载后看完整内容。</p>
                    ) : isMarkdownArtifact(f.filename) ? (
                      <>
                        <MarkdownLite text={preview.text} />
                        {preview.truncated && <p className="file-preview__note">只预览前一部分，完整内容请下载。</p>}
                      </>
                    ) : (
                      <>
                        <pre className="file-preview__text" tabIndex={0}>{preview.text}</pre>
                        {preview.truncated && <p className="file-preview__note">只预览前一部分，完整内容请下载。</p>}
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
