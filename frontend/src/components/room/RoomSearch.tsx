import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { X } from "lucide-react";
import type { useMessageSearch } from "../../hooks/room/useMessageSearch";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";

export function RoomSearch({ search, encrypted, onSelectMessage, onClose }: {
  search: ReturnType<typeof useMessageSearch>;
  encrypted: boolean;
  onSelectMessage: (messageId: string) => void;
  onClose?: () => void;
}) {
  const [submittedQuery, setSubmittedQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!search.showSearch) setSubmittedQuery("");
  }, [search.showSearch]);

  if (!search.showSearch) return null;

  const closeSearch = onClose ?? search.closeSearch;
  const currentQuery = search.searchQuery.trim();
  const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);
  const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;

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

  function onInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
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
    if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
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

  const emptyText = encrypted
    ? `这台设备已解开的消息里没有找到「${currentQuery}」。试试更少的字，或去掉发送者筛选。`
    : `没有找到包含「${currentQuery}」的消息。试试更少的字，或换个说法。`;

  return <section className="wb-search" aria-label="消息搜索">
    <form className="search-bar" onSubmit={(event) => {
      event.preventDefault();
      setSubmittedQuery(currentQuery);
      void search.handleSearch();
    }}>
      <div className="search-bar__primary">
        <input ref={inputRef} className="input" value={search.searchQuery} aria-label="搜索消息"
          placeholder={encrypted ? "本机搜索加密消息…" : "搜索消息…"} autoFocus
          data-shortcut-room-search aria-keyshortcuts="Meta+F Control+F"
          onKeyDown={onInputKeyDown}
          onChange={(event) => { setSubmittedQuery(""); search.setSearchQuery(event.target.value); }} />
        <IconButton label="关闭搜索" onClick={closeSearch}><X size={16} /></IconButton>
      </div>
      <div className="search-bar__controls">
        {encrypted && search.xmtpSenderOptions.length > 0 && <select className="input" aria-label="按发送者过滤"
          value={search.searchSender} onChange={(event) => search.setSearchSender(event.target.value)}>
          <option value="">全部发送者</option>
          {search.xmtpSenderOptions.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>}
        <Button type="submit" variant="secondary" size="sm" loading={search.isSearching} disabled={!currentQuery}>搜索</Button>
      </div>
    </form>
    {encrypted && <p className="search-coverage">
      {range ? `搜索这间房间已加载的 ${range.count} 条消息（${dates}）` : "这间房间暂时没有已加载的消息"}
    </p>}
    {search.searchError && <p className="wb-error" role="alert">{search.searchError}</p>}
    {showEmpty && <p className="search-empty" role="status">{emptyText}</p>}
    {search.searchResults.length > 0 && <div className="search-results">
      <p aria-live="polite">
        找到 {search.totalMatches} 条结果
        {search.totalMatches > search.searchResults.length && `，已显示最近 ${search.searchResults.length} 条`}
        <span className="search-results__hint">用 ↑ ↓ 选择，Enter 定位</span>
      </p>
      {search.searchResults.map((message, index) => {
        const sender = message.sender_name || message.sender_id;
        return <button key={message.id} type="button" className="search-result" aria-label={`定位到 ${sender} 的消息`}
          onKeyDown={(event) => onResultKeyDown(event, index)}
          onClick={() => onSelectMessage(message.id)}>
          <strong>{sender}</strong><span>{message.content}</span>
          <small>{new Date(message.created_at).toLocaleString("zh-CN")}</small>
        </button>;
      })}
      {search.totalMatches > search.searchResults.length &&
        <Button variant="secondary" size="sm" onClick={search.loadMore}>加载更早的结果</Button>}
    </div>}
  </section>;
}
