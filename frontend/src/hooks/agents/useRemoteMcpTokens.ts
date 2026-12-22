import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { isSafeEntityId, sanitizeEntityId } from "../../domain/onboardingOverlaysAndHooksGuards";
import {
  createRemoteMcpToken,
  isRemoteMcpUnavailable,
  listRemoteMcpTokens,
  remoteMcpTokenMetadata,
  revokeRemoteMcpToken,
  type CreateRemoteMcpTokenInput,
  type CreatedRemoteMcpToken,
  type RemoteMcpTokenView,
} from "../../lib/remoteMcp";

export type RemoteMcpTokenIssueInput = Omit<CreateRemoteMcpTokenInput, "room_id">;
export const remoteMcpTokensKey = (roomId: string) => ["remote-mcp-tokens", roomId] as const;

/**
 * 房间 Remote MCP 密钥状态。列表缓存只放元数据；完整 secret 只放本 hook 的组件内存，
 * 切换房间或组件卸载后自然消失，绝不写持久存储。
 */
export function useRemoteMcpTokens(input: string | { roomId: string }) {
  const roomId = typeof input === "string" ? input : input.roomId;
  const queryClient = useQueryClient();
  const [issuedSecret, setIssuedSecret] = useState<{ roomId: string; token: CreatedRemoteMcpToken } | null>(null);
  const [issuing, setIssuing] = useState(false);
  const [issueError, setIssueError] = useState<unknown>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [revokeError, setRevokeError] = useState<unknown>(null);

  useEffect(() => {
    setIssuedSecret(null);
    setIssueError(null);
    setRevokeError(null);
  }, [roomId]);

  const query = useQuery({
    queryKey: remoteMcpTokensKey(roomId),
    queryFn: () => listRemoteMcpTokens(roomId),
    enabled: isSafeEntityId(roomId),
    retry: false,
    staleTime: 1_000,
    refetchIntervalInBackground: false,
    refetchInterval: (queryState) => isRemoteMcpUnavailable(queryState.state.error) ? false : 10_000,
  });

  const issueToken = useCallback(async (input: RemoteMcpTokenIssueInput) => {
    if (!isSafeEntityId(roomId)) {
      const error = new Error("请先选择有效房间");
      setIssueError(error);
      throw error;
    }
    setIssuing(true);
    setIssueError(null);
    try {
      const created = await createRemoteMcpToken({ ...input, room_id: roomId });
      const metadata = remoteMcpTokenMetadata(created);
      queryClient.setQueryData<RemoteMcpTokenView[]>(remoteMcpTokensKey(roomId), (current) => [
        metadata,
        ...(current ?? []).filter((token) => token.id !== metadata.id),
      ]);
      setIssuedSecret({ roomId, token: created });
      return created;
    } catch (error) {
      setIssueError(error);
      throw error;
    } finally {
      setIssuing(false);
    }
  }, [queryClient, roomId]);

  const revokeToken = useCallback(async (tokenId: string) => {
    const safeTokenId = sanitizeEntityId(tokenId);
    if (!safeTokenId) {
      const error = new Error("密钥编号无效");
      setRevokeError(error);
      throw error;
    }
    setRevokingId(safeTokenId);
    setRevokeError(null);
    try {
      await revokeRemoteMcpToken(safeTokenId);
      queryClient.setQueryData<RemoteMcpTokenView[]>(remoteMcpTokensKey(roomId), (current) =>
        (current ?? []).filter((token) => token.id !== safeTokenId),
      );
    } catch (error) {
      setRevokeError(error);
      throw error;
    } finally {
      setRevokingId(null);
    }
  }, [queryClient, roomId]);

  const clearIssuedToken = useCallback(() => setIssuedSecret(null), []);
  const issuedToken = issuedSecret?.roomId === roomId ? issuedSecret.token : null;

  return {
    tokens: query.data ?? [],
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    error: query.error,
    unavailable: isRemoteMcpUnavailable(query.error),
    refresh: query.refetch,
    issuedToken,
    issuing,
    issueError,
    issueToken,
    clearIssuedToken,
    revokingId,
    revokeError,
    revokeToken,
  };
}
