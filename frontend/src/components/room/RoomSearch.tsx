import { Fragment, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Search, X } from "lucide-react";
import type { useMessageSearch } from "../../hooks/room/useMessageSearch";
import {
  LOCAL_SEARCH_PRIVACY_NOTE,
  roomSearchEmptyHint,
  safeSearchExcerpt,
  safeSearchHighlightSegments,
} from "../../lib/domain/roomHeaderTrust";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";
import { COMMAND_PALETTE_PRIVACY_NOTE } from "../../lib/domain/commandPaletteSearch";

function HighlightedText({ text, query }: { text: string; query: string }) {
  return <>{safeSearchHighlightSegments(text, query).map((part, index) => part.match
    ? <mark key={index} className="wb-search-mark">{part.text}</mark>
    : <Fragment key={index}>{part.text}</Fragment>)}</>;
}

export function RoomSearch({ search, encrypted, onSelectMessage, onClose }: {
  search: ReturnType<typeof useMessageSearch>;
  encrypted: boolean;
  onSelectMessage: (messageId: string, query?: string) => void;
  onClose?: () => void;
}) {
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [activeResultId, setActiveResultId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!search.showSearch) {
      setSubmittedQuery("");
      setActiveResultId(null);
    }
  }, [search.showSearch]);

  useEffect(() => {
    if (activeResultId && !search.searchResults.some((message) => message.id === activeResultId)) {
      setActiveResultId(null);
    }
  }, [activeResultId, search.searchResults]);

  if (!search.showSearch) return null;

  const closeSearch = onClose ?? search.closeSearch;
  const currentQuery = search.searchQuery.trim();
  const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);
  const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;
  const activeResultIndex = search.searchResults.findIndex((message) => message.id === activeResultId);

  const range = search.range;
  const oldest = range ? new Date(range.oldest).toLocaleDateString("zh-CN") : "";
  const newest = range ? new Date(range.newest).toLocaleDateString("zh-CN") : "";
  const dates = oldest === newest ? oldest : `${oldest} 至 ${newest}`;

  function resultButtons(): HTMLButtonElement[] {
    return [...document.querySelectorAll<HTMLButtonElement>(".wb-search .search-result")];
  }

  function focusResult(index: number) {
    const buttons = resultButtons();
    if (buttons.length === 0) return;
    buttons[(index + buttons.length) % buttons.length]?.focus();
  }

  function selectResult(index: number) {
    const message = search.searchResults[index];
    if (!message) return;
    setActiveResultId(message.id);
    onSelectMessage(message.id, currentQuery);
  }

  function stepResult(delta: -1 | 1) {
    const count = search.searchResults.length;
    if (count === 0) return;
    const base = activeResultIndex >= 0 ? activeResultIndex : delta > 0 ? -1 : 0;
    selectResult((base + delta + count) % count);
  }

  function onInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
      return;
    }
    if (event.key === "Enter" && search.searchResults.length > 0) {
      event.preventDefault();
      stepResult(event.shiftKey ? -1 : 1);
      return;
    }
    if (event.key === "ArrowDown" && search.searchResults.length > 0) {
      event.preventDefault();
      focusResult(0);
    } else if (event.key === "ArrowUp" && search.searchResults.length > 0) {
      event.preventDefault();
      focusResult(search.searchResults.length - 1);
    }
  }

  function onResultKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (event.shiftKey) selectResult((index - 1 + search.searchResults.length) % search.searchResults.length);
      else selectResult(index);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (index + 1 < search.searchResults.length) focusResult(index + 1);
      else inputRef.current?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (index > 0) focusResult(index - 1);
      else inputRef.current?.focus();
    } else if (event.key === "Home") {
      event.preventDefault();
      focusResult(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusResult(search.searchResults.length - 1);
    }
  }

  const emptyText = roomSearchEmptyHint(currentQuery, encrypted, Boolean(search.searchSender));

  return <section className="wb-search" aria-label="消息搜索" aria-busy={search.isSearching || undefined} data-search-scope={encrypted ? "local-only" : "room"}>
    <form className="search-bar" onSubmit={(event) => {
      event.preventDefault();
      setSubmittedQuery(currentQuery);
      setActiveResultId(null);
      void search.handleSearch();
    }}>
      <div className="search-bar__primary">
        <Search className="search-bar__icon" size={15} strokeWidth={1.9} aria-hidden="true" />
        <input ref={inputRef} className="input" value={search.searchQuery} aria-label="搜索消息"
          placeholder={encrypted ? "本机搜索加密消息…" : "搜索消息…"} autoFocus
          data-shortcut-room-search aria-keyshortcuts="Meta+F Control+F Enter Shift+Enter Escape"
          onKeyDown={onInputKeyDown}
          onChange={(event) => { setSubmittedQuery(""); setActiveResultId(null); search.setSearchQuery(event.target.value); }} />
        <IconButton label="关闭搜索" onClick={closeSearch}><X size={16} /></IconButton>
      </div>
      <div className="search-bar__controls">
        {encrypted && search.xmtpSenderOptions.length > 0 && <select className="input" aria-label="按发送者过滤"
          value={search.searchSender} onChange={(event) => { setActiveResultId(null); search.setSearchSender(event.target.value); }}>
          <option value="">全部发送者</option>
          {search.xmtpSenderOptions.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>}
        <Button type="submit" variant="secondary" size="sm" loading={search.isSearching} disabled={!currentQuery}>搜索</Button>
      </div>
    </form>
    {encrypted && <p className="search-coverage">
      {range ? `搜索这间房间已加载的 ${range.count} 条消息（${dates}）。${COMMAND_PALETTE_PRIVACY_NOTE}` : `这间房间暂时没有已加载的消息。${COMMAND_PALETTE_PRIVACY_NOTE}`}
    </p>}
    {encrypted && <span className="sr-only">{LOCAL_SEARCH_PRIVACY_NOTE}</span>}
    {search.searchError && <p className="wb-error" role="alert">{search.searchError}</p>}
    {showEmpty && <p className="search-empty" role="status">{emptyText}</p>}
    {search.searchResults.length > 0 && <div className="search-results">
      <p aria-live="polite">
        <span>
          找到 {search.totalMatches} 条结果
          {search.totalMatches > search.searchResults.length && `，已显示最近 ${search.searchResults.length} 条`}
          {activeResultIndex >= 0 && <strong className="search-results__position"> · 第 {activeResultIndex + 1} 条</strong>}
        </span>
        <span className="search-results__hint">Enter 下一条 · Shift+Enter 上一条 · Esc 关闭</span>
      </p>
      {search.searchResults.map((message, index) => {
        const sender = message.sender_name || message.sender_id;
        const active = index === activeResultIndex;
        const excerpt = safeSearchExcerpt(message.content, currentQuery);
        return <button key={message.id} type="button" className={`search-result${active ? " search-result--active" : ""}`}
          aria-label={`定位到第 ${index + 1} 条结果，${sender} 的消息`} aria-current={active ? "location" : undefined}
          onKeyDown={(event) => onResultKeyDown(event, index)}
          onClick={() => selectResult(index)}>
          <strong>{sender}</strong><span><HighlightedText text={excerpt} query={currentQuery} /></span>
          <small>{new Date(message.created_at).toLocaleString("zh-CN")}</small>
        </button>;
      })}
      {search.totalMatches > search.searchResults.length &&
        <Button variant="secondary" size="sm" onClick={search.loadMore}>加载更早的结果</Button>}
    </div>}
  </section>;
}
