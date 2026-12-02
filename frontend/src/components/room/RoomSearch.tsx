import { useEffect, useState } from "react";
import { X } from "lucide-react";
import type { useMessageSearch } from "../../hooks/room/useMessageSearch";
import { Button } from "../ui/Button";
import { IconButton } from "../ui/IconButton";

export function RoomSearch({ search, encrypted, onSelectMessage }: {
  search: ReturnType<typeof useMessageSearch>;
  encrypted: boolean;
  onSelectMessage: (messageId: string) => void;
}) {
  const [submittedQuery, setSubmittedQuery] = useState("");

  useEffect(() => {
    if (!search.showSearch) setSubmittedQuery("");
  }, [search.showSearch]);

  if (!search.showSearch) return null;

  const currentQuery = search.searchQuery.trim();
  const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);
  const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;

  const range = search.range;
  const oldest = range ? new Date(range.oldest).toLocaleDateString("zh-CN") : "";
  const newest = range ? new Date(range.newest).toLocaleDateString("zh-CN") : "";
  const dates = oldest === newest ? oldest : `${oldest} 至 ${newest}`;

  return <section className="wb-search" aria-label="消息搜索">
    <form className="search-bar" onSubmit={(event) => {
      event.preventDefault();
      setSubmittedQuery(currentQuery);
      void search.handleSearch();
    }}>
      <div className="search-bar__primary">
        <input className="input" value={search.searchQuery} aria-label="搜索消息"
          placeholder={encrypted ? "本机搜索加密消息…" : "搜索消息…"} autoFocus
          onChange={(event) => { setSubmittedQuery(""); search.setSearchQuery(event.target.value); }} />
        <IconButton label="关闭搜索" onClick={search.closeSearch}><X size={16} /></IconButton>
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
    {showEmpty && <p className="search-empty" role="status">没有找到相关消息，试试换个关键词</p>}
    {search.searchResults.length > 0 && <div className="search-results">
      <p>
        找到 {search.totalMatches} 条结果
        {search.totalMatches > search.searchResults.length && `，已显示最近 ${search.searchResults.length} 条`}
      </p>
      {search.searchResults.map((message) => {
        const sender = message.sender_name || message.sender_id;
        return <button key={message.id} type="button" className="search-result" aria-label={`定位到 ${sender} 的消息`}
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
