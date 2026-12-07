import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { searchMessages } from "../../lib/api";
import type { DisplayMessage, RawXmtpMessage } from "../../lib/domain/displayMessages";
import { toLocalChatMessage } from "../../lib/xmtpSend";
import { searchXmtpHistory, XMTP_SEARCH_PAGE_SIZE } from "../../lib/xmtpSearch";
import type { ChatMessage } from "../../types/chat";

export function useMessageSearch({ roomId, transport, groupId, rawMessages, displayById }: {
  roomId: string; transport?: string; groupId?: string | null;
  rawMessages: RawXmtpMessage[]; displayById: ReadonlyMap<string, DisplayMessage>;
}) {
  const [searchQuery, setQuery] = useState("");
  const [showSearch, setShowSearch] = useState(false);
  const [hubResults, setHubResults] = useState<ChatMessage[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [searchSender, setSender] = useState("");
  const [searchError, setSearchError] = useState("");
  const [limit, setLimit] = useState(XMTP_SEARCH_PAGE_SIZE);
  const sequence = useRef(0);
  const xmtpSearch = useMemo(
    () => transport === "xmtp" && showSearch ? searchXmtpHistory(rawMessages, searchQuery, searchSender) : null,
    [transport, showSearch, rawMessages, searchQuery, searchSender],
  );

  const resetResults = useCallback(() => {
    sequence.current += 1;
    setHubResults([]);
    setSearchError("");
    setIsSearching(false);
    setLimit(XMTP_SEARCH_PAGE_SIZE);
  }, []);

  const setSearchQuery = useCallback((query: string) => {
    setQuery(query);
    resetResults();
  }, [resetResults]);

  function setSearchSender(sender: string) {
    setSender(sender);
    setLimit(XMTP_SEARCH_PAGE_SIZE);
  }

  async function handleSearch() {
    const query = searchQuery.trim();
    if (!query || !transport || transport === "xmtp") return;
    const request = ++sequence.current;
    setSearchError("");
    setIsSearching(true);
    try {
      const results = await searchMessages(roomId, query);
      if (request === sequence.current) setHubResults(results);
    } catch {
      if (request === sequence.current) {
        setHubResults([]);
        setSearchError("搜索失败，请重试。");
      }
    } finally {
      if (request === sequence.current) setIsSearching(false);
    }
  }

  useEffect(() => {
    setQuery("");
    setShowSearch(false);
    setSender("");
    resetResults();
    return () => { sequence.current += 1; };
  }, [roomId, groupId, transport, resetResults]);

  const closeSearch = useCallback(() => {
    setShowSearch(false);
    setQuery("");
    setSender("");
    resetResults();
  }, [resetResults]);

  const searchResults = xmtpSearch ? xmtpSearch.matches.slice(0, limit).map((entry) => {
    const display = displayById.get(entry.id);
    return toLocalChatMessage({
      id: entry.id, roomId, content: entry.content, senderId: entry.senderInboxId,
      senderName: display?.sender_name ?? entry.senderInboxId.slice(0, 8),
      senderType: display?.sender_type ?? "human", createdAt: entry.createdAt,
    });
  }) : hubResults;
  const totalMatches = xmtpSearch?.matches.length ?? searchResults.length;

  const xmtpSenderOptions = useMemo(() => {
    const options = new Map<string, string>();
    for (const message of displayById.values()) {
      if (message.xmtpSenderInboxId && !options.has(message.xmtpSenderInboxId)) {
        options.set(message.xmtpSenderInboxId, message.sender_name ?? message.sender_id.slice(0, 8));
      }
    }
    return [...options.entries()];
  }, [displayById]);

  return { searchQuery, setSearchQuery, showSearch, setShowSearch, searchResults, isSearching, searchSender,
    setSearchSender, xmtpSenderOptions, handleSearch, closeSearch, searchError, totalMatches,
    range: xmtpSearch?.range ?? null,
    loadMore: () => setLimit((current) => current + XMTP_SEARCH_PAGE_SIZE),
  };
}
