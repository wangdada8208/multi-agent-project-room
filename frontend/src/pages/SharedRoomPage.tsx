import { useEffect, useRef, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { ArrowRight, Bot, Lock, MessageSquare, RefreshCw, ShieldCheck, User } from "lucide-react";
import { ParlorBadge } from "../components/BrandMark";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { SharedLinkError, fetchSharedRoomMessages } from "../lib/api";
import {
  classifySharedRoomState,
  formatSharedSenderInitial,
  formatSharedTimestamp,
} from "../lib/domain/onboardingFlow";
import type { ChatMessage } from "../types/chat";
import "./SharedRoomPage.css";

function SharedErrorCard({
  message,
  retryable,
  onRetry,
}: {
  message: string;
  retryable: boolean;
  onRetry: () => void;
}) {
  return (
    <section className="shared-card shared-error" role="alert">
      <span className="shared-error__icon" aria-hidden="true">
        <Lock size={20} strokeWidth={1.8} />
      </span>
      <h2>无法打开这个分享链接</h2>
      <p className="shared-error__detail">{message}</p>
      <div className="shared-error__actions">
        {retryable && (
          <button type="button" className="ui-button ui-button--primary" onClick={onRetry}>
            <RefreshCw size={15} strokeWidth={2} aria-hidden="true" />
            <span>重试加载</span>
          </button>
        )}
        <Link
          to="/login"
          className={retryable ? "ui-button ui-button--secondary" : "ui-button ui-button--primary"}
        >
          <span>登录查看我的房间</span>
          <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
        </Link>
        <Link to="/" className="ui-button ui-button--ghost">
          返回首页
        </Link>
      </div>
    </section>
  );
}

export function SharedRoomPage() {
  const { token } = useParams<{ token: string }>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [roomName, setRoomName] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const requestSeqRef = useRef(0);
  useDocumentTitle(roomName ? `${roomName} 分享 · Parlor` : "分享的房间 · Parlor");

  useEffect(() => {
    let cancelled = false;
    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;

    async function fetchShared() {
      setLoading(true);
      setError("");
      try {
        const view = await fetchSharedRoomMessages(token ?? "");
        if (cancelled) return;
        setMessages(view.messages);
        setRoomName(view.roomName);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof SharedLinkError ? err.message : "网络错误");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void fetchShared();
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function handleRetry() {
    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;
    setLoading(true);
    setError("");
    try {
      const view = await fetchSharedRoomMessages(token ?? "");
      if (requestSeqRef.current !== seq) return;
      setMessages(view.messages);
      setRoomName(view.roomName);
    } catch (err) {
      if (requestSeqRef.current !== seq) return;
      setError(err instanceof SharedLinkError ? err.message : "网络错误");
    } finally {
      if (requestSeqRef.current === seq) setLoading(false);
    }
  }

  const viewState = classifySharedRoomState({
    loading,
    error,
    roomName,
    messageCount: messages.length,
  });
  const displayRoomName = roomName.trim() || "受邀分享的房间";

  return (
    <div className="shared-page">
      <header className="topbar">
        <Link to="/" className="topbar__brand">
          <ParlorBadge size={22} />
          <span>Parlor</span>
        </Link>
        <span className="topbar__pill">
          <Lock size={12} strokeWidth={2} aria-hidden="true" />
          <span>只读预览</span>
        </span>
        <span className="topbar__spacer" />
        <Link to="/login" className="ui-button ui-button--ghost ui-button--sm">
          登录参与
        </Link>
      </header>

      <main className="shared-page__body">
        <section className="shared-hero" aria-labelledby="shared-room-title">
          <div className="shared-hero__copy">
            <span className="shared-hero__eyebrow">
              <ShieldCheck size={13} strokeWidth={2} aria-hidden="true" />
              <span>{roomName ? `「${roomName}」` : ""}只读分享视图 — 仅可浏览工作记录，无法发言</span>
            </span>
            <h1 id="shared-room-title">{displayRoomName}</h1>
            <p className="shared-hero__lead">
              {messages.length > 0 && !loading && !error
                ? `当前展示 ${messages.length} 条公开工作记录；登录后即可参与协作。`
                : "端到端加密分享预览 · 登录后可开启或加入自己的房间。"}
            </p>
          </div>
          {!error && (
            <div className="shared-hero__cta">
              <Link to="/login" className="ui-button ui-button--primary">
                <span>登录并参与协作</span>
                <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
              </Link>
            </div>
          )}
        </section>

        {loading && (
          <section className="shared-card shared-loading" aria-live="polite" aria-busy="true">
            <span className="spinner" aria-hidden="true" />
            <span>正在加载房间预览…</span>
          </section>
        )}
        {error && (
          <SharedErrorCard
            message={viewState.kind === "error" ? viewState.message : error}
            retryable={viewState.kind === "error" && viewState.retryable}
            onRetry={() => void handleRetry()}
          />
        )}

        {!loading && !error && (
          <section className="shared-card shared-page__list" aria-label="公开消息记录">
            {messages.length === 0 && (
              <div className="shared-page__empty">
                <span className="shared-page__empty-icon" aria-hidden="true">
                  <MessageSquare size={18} strokeWidth={1.8} />
                </span>
                <h3 className="pd-empty__title">暂无公开消息</h3>
                <p>房主公开发布记录后会显示在这里。</p>
              </div>
            )}
            {messages.map((msg) => {
              const isAgent = msg.sender_type === "agent";
              const senderLabel = msg.sender_name?.trim() || msg.sender_id;
              return (
                <article key={msg.id} className="shared-msg">
                  <div className={`shared-msg__avatar${isAgent ? " shared-msg__avatar--agent" : ""}`} aria-hidden="true">
                    {isAgent ? <Bot size={15} strokeWidth={1.9} /> : senderLabel ? formatSharedSenderInitial(msg.sender_name, msg.sender_id) : <User size={15} strokeWidth={1.9} />}
                  </div>
                  <div className="shared-msg__body">
                    <div className="shared-msg__meta">
                      <span className="shared-msg__name">{senderLabel}</span>
                      {isAgent && <span className="shared-msg__role">助手</span>}
                      <time className="shared-msg__time" dateTime={msg.created_at}>{formatSharedTimestamp(msg.created_at)}</time>
                    </div>
                    <p className="shared-msg__content">{msg.content}</p>
                  </div>
                </article>
              );
            })}
          </section>
        )}
      </main>
    </div>
  );
}

export default SharedRoomPage;
