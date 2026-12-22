import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, BookOpen, Copy, FileText, Plus } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { isRecord } from "../../lib/api/io";
import { apiJson } from "../../lib/apiError";
import { formatKnowledgeCardMeta } from "../../lib/domain/panelShellAndCloudConnect";
import { summarizeRoomKnowledge } from "../../lib/domain/roomPermissionsMembers";
import { roomPersonLabel } from "./roomPanelText";
import "./RoomPanel.css";

interface DocumentSummary {
  id: string;
  title: string;
  updated_at: string;
}

interface RoomDocument extends DocumentSummary {
  content: string;
  author_id: string | null;
}

interface DocumentPage {
  docs: DocumentSummary[];
  has_more: boolean;
}

const pageSize = 10;

function documentsPath(roomId: string) {
  return `/api/v1/rooms/${encodeURIComponent(roomId)}/docs`;
}

function documentSummary(value: unknown): DocumentSummary {
  if (!isRecord(value) || typeof value.id !== "string" || typeof value.title !== "string" || typeof value.updated_at !== "string") {
    throw new Error("Invalid room document");
  }
  return { id: value.id, title: value.title, updated_at: value.updated_at };
}

function documentPage(value: unknown): DocumentPage {
  if (!isRecord(value) || !Array.isArray(value.docs) || typeof value.has_more !== "boolean") {
    throw new Error("Invalid room document page");
  }
  return { docs: value.docs.map(documentSummary), has_more: value.has_more };
}

function documentDetail(value: unknown): RoomDocument {
  if (!isRecord(value) || !isRecord(value.doc) || typeof value.doc.content !== "string"
    || (value.doc.author_id !== null && typeof value.doc.author_id !== "string")) {
    throw new Error("Invalid room document detail");
  }
  return { ...documentSummary(value.doc), content: value.doc.content, author_id: value.doc.author_id };
}

export function useRoomKnowledge(roomId: string, userId: string | undefined, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: ["room-documents", roomId, userId],
    enabled: Boolean(enabled && roomId && userId),
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }) => documentPage(await apiJson<unknown>(
      `${documentsPath(roomId)}?limit=${pageSize}&offset=${pageParam}`, { signal },
    )),
    getNextPageParam: (lastPage, pages) => lastPage.has_more ? pages.length * pageSize : undefined,
  });
}

const dateFormat = new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium" });

export function knowledgeDate(value: string): string | null {
  const time = new Date(value);
  return Number.isFinite(time.getTime()) ? dateFormat.format(time) : null;
}

export function knowledgeDraft(title: string, content: string) {
  const draft = { title: title.trim(), content: content.trim() };
  return draft.title && draft.title.length <= 256 && draft.content && draft.content.length <= 65536 ? draft : null;
}

function KnowledgeCard({ summary, roomId, userId, names, onQuote, onFeedback }: {
  summary: DocumentSummary;
  roomId: string;
  userId?: string;
  names: ReadonlyMap<string, string>;
  onQuote?: (text: string) => void;
  onFeedback: (text: string) => void;
}) {
  const client = useQueryClient();
  const contentId = useId();
  const [expanded, setExpanded] = useState(false);
  const [doc, setDoc] = useState<RoomDocument>();
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const date = knowledgeDate(summary.updated_at);
  const title = roomPersonLabel(summary.title) || "未命名资料";
  const author = doc?.author_id ? roomPersonLabel(names.get(doc.author_id)) : "";
  const metaLabel = formatKnowledgeCardMeta(doc ? (author || "房间成员") : undefined, date);

  async function perform(action: "open" | "copy" | "quote") {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    onFeedback("");
    try {
      const detail = await client.fetchQuery({
        queryKey: ["room-document", roomId, userId, summary.id, summary.updated_at],
        queryFn: async ({ signal }) => documentDetail(await apiJson<unknown>(
          `${documentsPath(roomId)}/${encodeURIComponent(summary.id)}`, { signal },
        )),
        staleTime: 30_000,
      });
      if (!mounted.current) return;
      setDoc(detail);
      if (action === "open") setExpanded(true);
      if (action === "quote") onQuote?.(`引用《${title}》\n${detail.content}`);
      if (action === "copy") {
        await navigator.clipboard.writeText(detail.content);
        onFeedback("已复制资料");
      }
    } catch {
      if (mounted.current) onFeedback(action === "copy" ? "未能复制资料，请重试。" : "暂时无法打开资料，请重试。");
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  return <li className="room-panel__card room-panel__card--doc">
    <h4><button type="button" className="room-panel__doc-title" aria-expanded={expanded} aria-controls={contentId}
      aria-disabled={busy} onClick={() => expanded ? setExpanded(false) : void perform("open")}>
      <FileText size={17} aria-hidden="true" />{title}
    </button></h4>
    <div className="room-panel__meta">
      {date ? (
        <>
          {doc && <span>{author || "房间成员"}</span>}
          <time dateTime={summary.updated_at}>{date} 更新</time>
        </>
      ) : metaLabel ? <span>{metaLabel}</span> : null}
    </div>
    <p className="room-panel__body" id={contentId} hidden={!expanded}>{expanded && doc?.content}</p>
    <div className="room-panel__actions">
      <button type="button" aria-disabled={busy} onClick={() => void perform("copy")}><Copy size={15} aria-hidden="true" />复制</button>
      {onQuote && <button type="button" aria-disabled={busy} onClick={() => void perform("quote")}>
        <ArrowUpRight size={15} aria-hidden="true" />引用到输入框</button>}
    </div>
  </li>;
}

export function KnowledgePanel({ roomId, userId, knowledge, encrypted, canCreate, names, onQuote }: {
  roomId: string;
  userId?: string;
  knowledge: ReturnType<typeof useRoomKnowledge>;
  encrypted: boolean;
  canCreate: boolean;
  names: ReadonlyMap<string, string>;
  onQuote?: (text: string) => void;
}) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [inputError, setInputError] = useState("");
  const createTrigger = useRef<HTMLButtonElement>(null);
  const restoreCreateFocus = useRef(false);
  useLayoutEffect(() => {
    if (editing || !restoreCreateFocus.current) return;
    restoreCreateFocus.current = false;
    createTrigger.current?.focus();
  }, [editing]);
  const formId = useId();
  const submitting = useRef(false);
  const documents = [...new Map(knowledge.data?.pages.flatMap((page) => page.docs).map((doc) => [doc.id, doc])).values()];
  const summary = summarizeRoomKnowledge(documents.length, encrypted, Boolean(knowledge.hasNextPage));
  const create = useMutation({
    mutationFn: (draft: NonNullable<ReturnType<typeof knowledgeDraft>>) =>
      apiJson<{ doc: RoomDocument }>(documentsPath(roomId), { method: "POST", body: JSON.stringify(draft) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["room-documents", roomId, userId], exact: true });
      closeForm();
      setFeedback("资料已保存");
    },
    onSettled: () => { submitting.current = false; },
  });

  function closeForm() {
    restoreCreateFocus.current = true;
    setEditing(false);
    setInputError("");
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canCreate || submitting.current) return;
    const fields = new FormData(event.currentTarget);
    const draft = knowledgeDraft(String(fields.get("title") ?? ""), String(fields.get("content") ?? ""));
    if (!draft) {
      setInputError("请填写标题和正文。");
      return;
    }
    setInputError("");
    submitting.current = true;
    create.mutate(draft);
  }

  if (encrypted) return <div className="room-panel">
    <section className="room-panel__empty">
      <BookOpen size={22} aria-hidden="true" />
      <h3>{summary.emptyTitle}</h3>
      <p>{summary.emptyBody}</p>
    </section>
  </div>;

  const intro = summary.emptyBody;
  return <div className="room-panel">
    {documents.length > 0 && <div className="room-panel__summary-bar">
      <span>房间资料</span>
      <span>{summary.headline}</span>
    </div>}
    {documents.length > 0 && <p className="room-panel__intro">{intro}</p>}
    {!knowledge.isPending && !knowledge.isError && documents.length === 0 && <section className="room-panel__empty">
      <BookOpen size={22} aria-hidden="true" />
      <h3>{summary.emptyTitle}</h3>
      <p>{summary.emptyBody}</p>
    </section>}
    {knowledge.isPending && <p role="status" className="room-panel__intro">正在查看资料…</p>}
    {knowledge.isError && <div className="room-panel__actions">
      <p role="alert" className="room-panel__error">暂时无法查看资料。</p>
      <button type="button" onClick={() => void knowledge.refetch()}>重试</button>
    </div>}
    {canCreate && !editing && <button type="button" ref={createTrigger} className="room-panel__primary"
      onClick={() => { create.reset(); setFeedback(""); setEditing(true); }}>
      <Plus size={16} aria-hidden="true" />新建资料
    </button>}
    {canCreate && editing && <form className="room-panel__card room-panel__form" onSubmit={submit}>
      <label htmlFor={`${formId}-title`}>标题</label>
      <input id={`${formId}-title`} name="title" required maxLength={256} autoFocus />
      <label htmlFor={`${formId}-content`}>正文</label>
      <textarea id={`${formId}-content`} name="content" required maxLength={65536} rows={4} />
      <div className="room-panel__actions">
        <button type="submit" disabled={create.isPending}>{create.isPending ? "正在保存" : "保存资料"}</button>
        <button type="button" onClick={closeForm} disabled={create.isPending}>取消</button>
      </div>
      {(inputError || create.isError) && <p className="room-panel__error" role="alert">
        {inputError || "未能保存资料，请重试。"}
      </p>}
    </form>}
    {documents.length > 0 && <ul className="room-panel__list">
      {documents.map((doc) => <KnowledgeCard key={`${doc.id}:${doc.updated_at}`} summary={doc} roomId={roomId} userId={userId}
        names={names} onQuote={onQuote} onFeedback={setFeedback} />)}
    </ul>}
    {knowledge.hasNextPage && <div className="room-panel__actions">
      <button type="button" disabled={knowledge.isFetchingNextPage} onClick={() => void knowledge.fetchNextPage()}>
        {knowledge.isFetchingNextPage ? "正在加载" : "查看更多资料"}
      </button>
    </div>}
    {feedback && <p role="status" className="room-panel__feedback">{feedback}</p>}
  </div>;
}
