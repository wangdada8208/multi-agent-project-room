export {
  apiUrl,
  websocketUrl,
  API_REQUEST_ID_HEADER,
  newRequestId,
  apiFetch,
  fetchRooms,
  createRoom,
  bindXmtpGroup,
} from "./api/io";
export type { AgentSummary } from "./api/agents";
export { fetchAgents } from "./api/agents";
export type { AuthProviders } from "./api/auth";
export {
  fetchAuthProviders,
  register,
  sendEmailCode,
  registerWithEmail,
  login,
  loginWithEmailCode,
  loginWithGoogle,
  changePassword,
} from "./api/auth";
export { fetchTasks } from "./api/rooms";
export type {
  HomeSummaryRoom,
  HomeWorkStateSummary,
  HomeSeatWorkState,
  HomeSeatWorkStateView,
  HomePendingRedemption,
  HomeActivitySummary,
  HomeRoomSummary,
  HomeSummaryResponse,
} from "./api/home";
export { roomsFromHomeSummary, getHomeSummary } from "./api/home";
export type { GlobalApprovalRoom, GlobalApprovalRedemption, GlobalApprovalsResponse } from "./api/approvals";
export { roomsFromGlobalApprovals, getGlobalApprovals } from "./api/approvals";
export type {
  RoomBootstrapRoom,
  RoomBootstrapWorkState,
  RoomBootstrapPendingRedemption,
  RoomBootstrapTask,
  RoomBootstrapResponse,
} from "./api/roomBootstrap";
export { RoomBootstrapError, fetchRoomBootstrap } from "./api/roomBootstrap";
export { fetchMessages, searchMessages } from "./api/messages";
export {
  FORBIDDEN_SCOPE_PREFIXES,
  FORBIDDEN_SCOPES,
  SCOPE_PATTERN,
  scopeIsForbidden,
  sanitizeScopes,
  updateRoomSettings,
} from "./api/permissions";
export type { HouseRuleDecision, HouseRules, RoomSettings, RoomSettingsUpdateResult } from "./api/permissions";
export type { RoomTemplateInfo } from "./api/templates";
export { fetchTemplates, createRoomFromTemplate } from "./api/templates";
export { sharedMessagesPath, SharedLinkError, fetchSharedRoomMessages } from "./api/shared";
export type { SharedRoomView } from "./api/shared";
export {
  isDangerousPrototypeKey,
  safeRecordLookup,
  isSafeNavigationUrl,
  encodeSafePathSegment,
} from "../domain/coreDomainAndClientGuards";
