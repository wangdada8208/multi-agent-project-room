"""Bounded Wave 210A frontend API client & contract invariants (model147).

Anchors only the 18 zero-overlap already-merged frontend/src/lib/** files:
- activityApi.ts, agentPresets.ts, api.ts, apiError.ts, connectClient.ts
- api/agents.ts, api/approvals.ts, api/auth.ts, api/home.ts, api/io.ts,
  api/messages.ts, api/pagination.ts, api/permissions.ts, api/roomBootstrap.ts,
  api/rooms.ts, api/routines.ts, api/shared.ts, api/templates.ts

Zero overlap with open PRs or sibling waves. All family IDs use ``m147_fe_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave210a-frontend-api-client-contracts-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACTIVITY_API = "frontend/src/lib/activityApi.ts"
AGENT_PRESETS = "frontend/src/lib/agentPresets.ts"
API_BARREL = "frontend/src/lib/api.ts"
API_AGENTS = "frontend/src/lib/api/agents.ts"
API_APPROVALS = "frontend/src/lib/api/approvals.ts"
API_AUTH = "frontend/src/lib/api/auth.ts"
API_HOME = "frontend/src/lib/api/home.ts"
API_IO = "frontend/src/lib/api/io.ts"
API_MESSAGES = "frontend/src/lib/api/messages.ts"
API_PAGINATION = "frontend/src/lib/api/pagination.ts"
API_PERMISSIONS = "frontend/src/lib/api/permissions.ts"
API_ROOM_BOOTSTRAP = "frontend/src/lib/api/roomBootstrap.ts"
API_ROOMS = "frontend/src/lib/api/rooms.ts"
API_ROUTINES = "frontend/src/lib/api/routines.ts"
API_SHARED = "frontend/src/lib/api/shared.ts"
API_TEMPLATES = "frontend/src/lib/api/templates.ts"
API_ERROR = "frontend/src/lib/apiError.ts"
CONNECT_CLIENT = "frontend/src/lib/connectClient.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2400):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def bool_items(bits):
    labels = tuple(f"b{i}" for i in range(bits))
    for vals in product((False, True), repeat=bits):
        yield "-".join(f"{lbl}{int(v)}" for lbl, v in zip(labels, vals)), vals


# ==============================================================================
# 1. frontend/src/lib/activityApi.ts
# ==============================================================================

def _fe_activity_build_query(state, fault):
    is_defined, has_nonblank, has_any_param = state
    if not is_defined and fault != "emit-undefined":
        return "skipped"
    if not has_nonblank and fault != "emit-blank":
        return "skipped"
    if not has_any_param:
        return "empty"
    return "prefixed_qs"


matrix(ACTIVITY_API, "m147_fe_activity_build_query", (
    "function buildQuery(params: Record<string, string | number | undefined>): string {",
    "if (v === undefined) continue;",
    "const text = String(v).trim();",
    "if (!text) continue;",
    "return qs ? `?${qs}` : \"\";",
), observable_rows(
    computed_rows(bool_items(3), _fe_activity_build_query),
    _fe_activity_build_query,
    ("emit-undefined", "emit-blank"),
), _fe_activity_build_query, ("emit-undefined", "emit-blank"))


def _fe_activity_fetch_local(state, fault):
    res_ok, threw, is_timeout, has_owner_hdr = state
    if threw:
        if is_timeout and fault != "generic-timeout":
            return "unavailable_timeout"
        return "unavailable_unreachable"
    if not has_owner_hdr and fault != "drop-owner-hdr":
        return "unavailable_http"
    if not res_ok and fault != "ignore-not-ok":
        return "unavailable_http"
    return "available_data"


matrix(ACTIVITY_API, "m147_fe_activity_fetch_local", (
    "export async function fetchLocalActivity(",
    "headers: { [OWNER_HEADER]: \"1\" },",
    "cache: \"no-store\",",
    "signal: AbortSignal.timeout(5000),",
    "return { available: true, port, seatId: options.seatId, data };",
    "err instanceof Error && err.name === \"TimeoutError\"",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_fetch_local),
    _fe_activity_fetch_local,
    ("generic-timeout", "drop-owner-hdr", "ignore-not-ok"),
), _fe_activity_fetch_local, ("generic-timeout", "drop-owner-hdr", "ignore-not-ok"))


def _fe_activity_infer_app(state, fault):
    has_scope, is_gmail, is_calendar, is_xmtp = state
    if not has_scope and fault != "default-xmtp":
        return "none"
    if is_gmail and fault != "skip-gmail":
        return "gmail"
    if is_calendar and fault != "skip-calendar":
        return "calendar"
    if is_xmtp and fault != "skip-xmtp":
        return "xmtp"
    return "none"


matrix(ACTIVITY_API, "m147_fe_activity_infer_app", (
    "export function inferAppFromScope(scope: string | null | undefined): string | null {",
    "if (!scope) return null;",
    "if (s.startsWith(\"gmail.\") || s.startsWith(\"email.\")) return \"gmail\";",
    "if (s.includes(\"calendar\")) return \"calendar\";",
    "if (s === \"task.run\" || s.startsWith(\"xmtp\")) return \"xmtp\";",
    "return null;",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_infer_app),
    _fe_activity_infer_app,
    ("default-xmtp", "skip-gmail", "skip-calendar", "skip-xmtp"),
), _fe_activity_infer_app, ("default-xmtp", "skip-gmail", "skip-calendar", "skip-xmtp"))


def _fe_activity_merge_feeds(state, fault):
    local_available, integrity_ok, is_hub_activity, seen_local_evt, app_filter_matches = state
    if not local_available and fault != "count-unreachable":
        return "unreachable_incremented"
    if not integrity_ok and fault != "mask-tamper":
        return "integrity_red"
    if is_hub_activity and seen_local_evt and fault != "duplicate-hub-event":
        return "deduped"
    if not app_filter_matches and fault != "bypass-app-filter":
        return "filtered_out"
    return "included_sorted"


matrix(ACTIVITY_API, "m147_fe_activity_merge_feeds", (
    "export function mergeActivityFeeds(",
    "if (!res.available) {",
    "unreachablePorts += 1;",
    "if (!integrity.ok) allLocalOk = false;",
    "if (hubItem.source === \"activity\" && seenLocalEventIds.has(hubItem.id)) continue;",
    "if (appFilter && (resolvedApp ?? \"\").toLowerCase() !== appFilter) continue;",
), observable_rows(
    computed_rows(bool_items(5), _fe_activity_merge_feeds),
    _fe_activity_merge_feeds,
    ("count-unreachable", "mask-tamper", "duplicate-hub-event", "bypass-app-filter"),
), _fe_activity_merge_feeds, ("count-unreachable", "mask-tamper", "duplicate-hub-event", "bypass-app-filter"))


def _fe_activity_fetch_hub_guard(state, fault):
    room_encoded, res_ok, has_filters, has_status_error = state
    if not room_encoded and fault != "raw-room-id":
        return "unsafe_path"
    if not res_ok and fault != "return-error-json":
        return "throw_read_local_error"
    if has_filters and has_status_error:
        return "throw_read_local_error"
    if has_filters:
        return "filtered_feed"
    return "feed"


matrix(ACTIVITY_API, "m147_fe_activity_fetch_hub", (
    "export async function fetchHubActivity(",
    "const res = await fetchImpl(`/api/v1/rooms/${encodeURIComponent(roomId)}/activity${qs}`);",
    "if (!res.ok) {",
    "throw new Error(await readLocalError(res,",
    "return (await res.json()) as HubActivityFeed;",
), observable_rows(
    computed_rows(bool_items(4), _fe_activity_fetch_hub_guard),
    _fe_activity_fetch_hub_guard,
    ("raw-room-id", "return-error-json"),
), _fe_activity_fetch_hub_guard, ("raw-room-id", "return-error-json"))


# ==============================================================================
# 2. frontend/src/lib/agentPresets.ts
# ==============================================================================

def _fe_agent_preset_lookup_and_cmd(state, fault):
    preset_found, mode_cloud, safe_dl_chars, needs_quote, has_env = state
    if not preset_found and fault != "default-grok":
        return "undefined"
    if not mode_cloud and fault != "emit-cloud-cmd":
        return "local_or_helper_preset"
    if not has_env and fault != "omit-env":
        return "missing_env"
    if not safe_dl_chars and fault != "skip-dl-quote":
        return "quoted_download_and_args"
    if needs_quote and fault != "skip-arg-quote":
        return "quoted_args"
    return "plain_dl_quoted_args"


matrix(AGENT_PRESETS, "m147_fe_agent_presets_cmd", (
    "export function findAgentPreset(id: string): AgentPresetItem | undefined {",
    "return AGENT_PRESETS.find((item) => item.id === id);",
    "export function cloudAgentConnectCommand({",
    "const downloadUrl = new URL(\"/downloads/xmtp-member-latest.tar.gz\", hubOrigin).href;",
    "const downloadArg = /^[\\w:/.-]+$/.test(downloadUrl) ? downloadUrl : quote(downloadUrl);",
    "--invite ${quote(inviteUrl)} --name ${quote(title)} --env ${quote(env)}",
), observable_rows(
    computed_rows(bool_items(5), _fe_agent_preset_lookup_and_cmd),
    _fe_agent_preset_lookup_and_cmd,
    ("default-grok", "emit-cloud-cmd", "omit-env", "skip-dl-quote", "skip-arg-quote"),
), _fe_agent_preset_lookup_and_cmd, ("default-grok", "emit-cloud-cmd", "omit-env", "skip-dl-quote", "skip-arg-quote"))


def _fe_agent_preset_trust_tier(state, fault):
    is_cloud, is_local_cli, is_ollama, is_webhook = state
    if is_cloud and fault != "mark-local":
        return "cloud-api"
    if is_local_cli and fault != "mark-cloud":
        return "local-cli"
    if is_ollama and fault != "mark-webhook":
        return "local-cli"
    if is_webhook and fault != "mark-local-webhook":
        return "custom-webhook"
    return "unknown"


matrix(AGENT_PRESETS, "m147_fe_agent_presets_trust", (
    "id: \"grok\",",
    "trustTier: \"cloud-api\",",
    "id: \"claude-code\",",
    "trustTier: \"local-cli\",",
    "id: \"ollama\",",
    "trustTier: \"local-cli\",",
    "id: \"webhook\",",
    "trustTier: \"custom-webhook\",",
), observable_rows(
    computed_rows(bool_items(4), _fe_agent_preset_trust_tier),
    _fe_agent_preset_trust_tier,
    ("mark-local", "mark-cloud", "mark-webhook", "mark-local-webhook"),
), _fe_agent_preset_trust_tier, ("mark-local", "mark-cloud", "mark-webhook", "mark-local-webhook"), gap=4000)


# ==============================================================================
# 3. frontend/src/lib/api.ts
# ==============================================================================

def _fe_api_barrel_exports(state, fault):
    has_io, has_auth, has_home, has_approvals, has_bootstrap, has_perms = state
    if not has_io and fault != "drop-io":
        return "missing_io"
    if not has_auth and fault != "drop-auth":
        return "missing_auth"
    if not has_home and fault != "drop-home":
        return "missing_home"
    if not has_approvals and fault != "drop-approvals":
        return "missing_approvals"
    if not has_bootstrap and fault != "drop-bootstrap":
        return "missing_bootstrap"
    if not has_perms and fault != "drop-perms":
        return "missing_perms"
    return "complete_barrel"


matrix(API_BARREL, "m147_fe_api_barrel_exports", (
    "export {",
    "apiFetch,",
    "} from \"./api/io\";",
    "fetchAuthProviders,",
    "} from \"./api/auth\";",
    "getHomeSummary } from \"./api/home\";",
    "getGlobalApprovals } from \"./api/approvals\";",
    "RoomBootstrapError, fetchRoomBootstrap } from \"./api/roomBootstrap\";",
    "sanitizeScopes,",
    "} from \"./api/permissions\";",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_barrel_exports),
    _fe_api_barrel_exports,
    ("drop-io", "drop-auth", "drop-home", "drop-approvals", "drop-bootstrap", "drop-perms"),
), _fe_api_barrel_exports, ("drop-io", "drop-auth", "drop-home", "drop-approvals", "drop-bootstrap", "drop-perms"))


# ==============================================================================
# 4. frontend/src/lib/api/agents.ts
# ==============================================================================

def _fe_api_agents_fetch(state, fault):
    res_ok, has_agents_key, has_data_key = state
    if not res_ok and fault != "return-empty-on-err":
        return "throw_failed"
    if has_agents_key and fault != "ignore-agents":
        return "payload_agents"
    if has_data_key and fault != "ignore-data":
        return "payload_data"
    return "empty_array"


matrix(API_AGENTS, "m147_fe_api_agents_fetch", (
    "export async function fetchAgents(): Promise<AgentSummary[]> {",
    "const response = await apiFetch(\"/api/v1/agents\");",
    "if (!response.ok) throw new Error(\"Failed to load agents\");",
    "return payload.agents ?? payload.data ?? [];",
), observable_rows(
    computed_rows(bool_items(3), _fe_api_agents_fetch),
    _fe_api_agents_fetch,
    ("return-empty-on-err", "ignore-agents", "ignore-data"),
), _fe_api_agents_fetch, ("return-empty-on-err", "ignore-agents", "ignore-data"))


# ==============================================================================
# 5. frontend/src/lib/api/approvals.ts
# ==============================================================================

def _fe_api_approvals_parse_response(state, fault):
    is_rec, rooms_arr, redemptions_arr, count_is_int, count_nonneg = state
    if not is_rec and fault != "skip-rec":
        return "throw_invalid"
    if not rooms_arr and fault != "skip-rooms":
        return "throw_invalid"
    if not redemptions_arr and fault != "skip-redemptions":
        return "throw_invalid"
    if not count_is_int and fault != "skip-int":
        return "throw_invalid"
    if not count_nonneg and fault != "allow-neg":
        return "throw_invalid"
    return "parsed_response"


matrix(API_APPROVALS, "m147_fe_api_approvals_parse", (
    "function parseGlobalApprovalsResponse(value: unknown): GlobalApprovalsResponse {",
    "!isRecord(value) ||",
    "!Array.isArray(value.rooms) ||",
    "!Array.isArray(value.redemptions) ||",
    "typeof value.count !== \"number\" ||",
    "!Number.isInteger(value.count) ||",
    "value.count < 0",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_approvals_parse_response),
    _fe_api_approvals_parse_response,
    ("skip-rec", "skip-rooms", "skip-redemptions", "skip-int", "allow-neg"),
), _fe_api_approvals_parse_response, ("skip-rec", "skip-rooms", "skip-redemptions", "skip-int", "allow-neg"))


def _fe_api_approvals_fetch(state, fault):
    status_404, res_ok, room_valid, scopes_valid, redemp_valid = state
    if status_404 and fault != "throw-404":
        return "null"
    if not res_ok and fault != "return-null-on-err":
        return "throw_failed"
    if not room_valid and fault != "skip-room-check":
        return "throw_invalid"
    if not scopes_valid and fault != "skip-scopes-check":
        return "throw_invalid"
    if not redemp_valid and fault != "skip-redemp-check":
        return "throw_invalid"
    return "ok_approvals"


matrix(API_APPROVALS, "m147_fe_api_approvals_fetch", (
    "function nullableStringArray(value: unknown, label: string): string[] | null {",
    "function parseGlobalApprovalRoom(value: unknown): GlobalApprovalRoom {",
    "function parseGlobalApprovalRedemption(value: unknown): GlobalApprovalRedemption {",
    "export async function getGlobalApprovals(): Promise<GlobalApprovalsResponse | null> {",
    "const response = await apiFetch(\"/api/v1/approvals\", { cache: \"no-store\" });",
    "if (response.status === 404) return null;",
    "if (!response.ok) {",
    "return parseGlobalApprovalsResponse(await response.json());",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_approvals_fetch),
    _fe_api_approvals_fetch,
    ("throw-404", "return-null-on-err", "skip-room-check", "skip-scopes-check", "skip-redemp-check"),
), _fe_api_approvals_fetch, ("throw-404", "return-null-on-err", "skip-room-check", "skip-scopes-check", "skip-redemp-check"), gap=4000)


# ==============================================================================
# 6. frontend/src/lib/api/auth.ts
# ==============================================================================

def _fe_api_auth_error_parse(state, fault):
    has_text, json_ok, detail_arr, detail_str, mapped_detail, err_str = state
    if not has_text and fault != "return-empty-text":
        return "fallback"
    if not json_ok and fault != "throw-json":
        return "raw_text"
    if detail_arr and fault != "ignore-detail-arr":
        return "joined_field_msgs"
    if detail_str:
        if mapped_detail and fault != "skip-zh-map":
            return "localized_detail"
        return "raw_detail"
    if err_str and fault != "ignore-error-str":
        return "error_str"
    return "raw_text"


matrix(API_AUTH, "m147_fe_api_auth_error", (
    "const _AUTH_ERROR_MAP: Record<string, string> = {",
    "async function _parseAuthError(response: Response, fallbackMsg: string): Promise<string> {",
    "if (!errorText.trim()) return fallbackMsg;",
    "if (Array.isArray(errorJson.detail)) {",
    "if (typeof errorJson.detail === \"string\" && errorJson.detail.trim()) {",
    "return _AUTH_ERROR_MAP[errorJson.detail] ?? errorJson.detail;",
    "if (typeof errorJson.error === \"string\" && errorJson.error.trim()) {",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_auth_error_parse),
    _fe_api_auth_error_parse,
    ("return-empty-text", "throw-json", "ignore-detail-arr", "skip-zh-map", "ignore-error-str"),
), _fe_api_auth_error_parse, ("return-empty-text", "throw-json", "ignore-detail-arr", "skip-zh-map", "ignore-error-str"))


def _fe_api_auth_endpoints(state, fault):
    providers_ok, is_login, is_email_code, is_google, is_change_pw = state
    if not providers_ok and fault != "throw-providers":
        return "providers_all_false"
    if is_login and fault != "skip-auth-err":
        return "post_login"
    if is_email_code and fault != "skip-email-code":
        return "post_email_login"
    if is_google and fault != "skip-google":
        return "post_google"
    if is_change_pw and fault != "skip-change-pw":
        return "post_change_password"
    return "providers_ok"


matrix(API_AUTH, "m147_fe_api_auth_endpoints", (
    "export async function fetchAuthProviders(): Promise<AuthProviders> {",
    "if (!response.ok) {",
    "return { email_enabled: false, google_enabled: false, google_client_id: \"\" };",
    "\"/api/v1/auth/change-password\"",
    "\"/api/v1/auth/login\"",
    "\"/api/v1/auth/email/login\"",
    "\"/api/v1/auth/google\"",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_auth_endpoints),
    _fe_api_auth_endpoints,
    ("throw-providers", "skip-auth-err", "skip-email-code", "skip-google", "skip-change-pw"),
), _fe_api_auth_endpoints, ("throw-providers", "skip-auth-err", "skip-email-code", "skip-google", "skip-change-pw"), gap=4000)


# ==============================================================================
# 7. frontend/src/lib/api/home.ts
# ==============================================================================

def _fe_api_home_parse_work_state(state, fault):
    is_rec, seat_id_ok, valid_state, updated_at_valid, has_work_states_arr = state
    if not has_work_states_arr and fault != "reject-omitted-states":
        return "omit_states"
    if not is_rec and fault != "skip-rec":
        return "throw_invalid"
    if not seat_id_ok and fault != "allow-empty-seat":
        return "throw_invalid"
    if not valid_state and fault != "allow-unknown-state":
        return "throw_invalid"
    if not updated_at_valid and fault != "allow-bad-ts":
        return "throw_invalid"
    return "valid_view"


matrix(API_HOME, "m147_fe_api_home_work_state", (
    "function isHomeSeatWorkState(value: unknown): value is HomeSeatWorkState {",
    "return value === \"idle\" || value === \"working\" || value === \"blocked\" || value === \"needs_review\";",
    "function parseHomeSeatWorkState(row: unknown): HomeSeatWorkStateView {",
    "if (!isRecord(row) || typeof row.seat_id !== \"string\" || !row.seat_id) {",
    "if (!isHomeSeatWorkState(row.work_state)) {",
    "if (row.updated_at !== null && typeof row.updated_at !== \"string\") {",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_home_parse_work_state),
    _fe_api_home_parse_work_state,
    ("reject-omitted-states", "skip-rec", "allow-empty-seat", "allow-unknown-state", "allow-bad-ts"),
), _fe_api_home_parse_work_state, ("reject-omitted-states", "skip-rec", "allow-empty-seat", "allow-unknown-state", "allow-bad-ts"))


def _fe_api_home_pagination(state, fault):
    status_404, has_cursor, res_ok, is_first_page, next_cursor = state
    if status_404 and not has_cursor and fault != "throw-404-first":
        return "null"
    if not res_ok and fault != "return-partial":
        return "throw_failed"
    if is_first_page and next_cursor and fault != "drop-next-page":
        return "loop_accumulate"
    if not is_first_page and not next_cursor:
        return "merge_and_done"
    if not is_first_page and next_cursor and fault != "skip-counts-sum":
        return "merge_counts_continue"
    return "return_page"


matrix(API_HOME, "m147_fe_api_home_pagination", (
    "export async function getHomeSummary(): Promise<HomeSummaryResponse | null> {",
    "const response = await apiFetch(roomPageUrl(\"/api/v1/home-summary\", cursor), { cache: \"no-store\" });",
    "if (response.status === 404 && !cursor) return null;",
    "if (!response.ok) throw new Error(\"Failed to load home summary\");",
    "summary.work_state_summary[state] += page.work_state_summary[state];",
    "cursor = nextRoomCursor(wire, seen);",
    "} while (cursor);",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_home_pagination),
    _fe_api_home_pagination,
    ("throw-404-first", "return-partial", "drop-next-page", "skip-counts-sum"),
), _fe_api_home_pagination, ("throw-404-first", "return-partial", "drop-next-page", "skip-counts-sum"))


# ==============================================================================
# 8. frontend/src/lib/api/io.ts
# ==============================================================================

def _fe_api_io_url_resolution(state, fault):
    is_abs_http, has_ws_base, has_api_base, is_https_loc = state
    if is_abs_http and fault != "prefix-abs":
        return "passthrough_abs"
    if has_ws_base and fault != "ignore-ws-base":
        return "explicit_ws_base"
    if has_api_base and fault != "keep-http-ws":
        return "derived_ws_from_api"
    if is_https_loc and fault != "downgrade-ws":
        return "wss_location"
    return "ws_location"


matrix(API_IO, "m147_fe_api_io_urls", (
    "export function apiUrl(path: string): string {",
    "if (/^https?:\\/\\//.test(path)) return path;",
    "export function websocketUrl(path: string): string {",
    "if (explicitWsBase) return `${explicitWsBase}${path}`;",
    "return `${API_BASE_URL.replace(/^http/, \"ws\")}${path}`;",
    "const protocol = window.location.protocol === \"https:\" ? \"wss\" : \"ws\";",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_io_url_resolution),
    _fe_api_io_url_resolution,
    ("prefix-abs", "ignore-ws-base", "keep-http-ws", "downgrade-ws"),
), _fe_api_io_url_resolution, ("prefix-abs", "ignore-ws-base", "keep-http-ws", "downgrade-ws"))


def _fe_api_io_fetch_guards(state, fault):
    has_body, is_form_data, has_token, has_req_id, status_401, on_login = state
    if status_401 and has_token and fault != "skip-logout-401":
        if not on_login and fault != "redirect-on-login":
            return "logout_and_redirect"
        return "logout_stay"
    if has_body and not is_form_data and fault != "force-json-formdata":
        return "json_content_type"
    if has_token and fault != "drop-bearer":
        return "bearer_auth"
    if not has_req_id and fault != "drop-req-id":
        return "attach_req_id"
    return "send_request"


matrix(API_IO, "m147_fe_api_io_fetch", (
    "export const API_REQUEST_ID_HEADER = \"X-Request-ID\";",
    "if (!headers.has(\"Content-Type\") && init.body && !(init.body instanceof FormData)) {",
    "headers.set(\"Authorization\", `Bearer ${token}`);",
    "headers.set(API_REQUEST_ID_HEADER, newRequestId());",
    "if (response.status === 401 && token) {",
    "useAuthStore.getState().logout();",
    "!window.location.pathname.startsWith(\"/login\")",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_io_fetch_guards),
    _fe_api_io_fetch_guards,
    ("skip-logout-401", "redirect-on-login", "force-json-formdata", "drop-bearer", "drop-req-id"),
), _fe_api_io_fetch_guards, ("skip-logout-401", "redirect-on-login", "force-json-formdata", "drop-bearer", "drop-req-id"))


def _fe_api_io_bind_xmtp(state, fault):
    status_403, status_409, res_ok = state
    if status_403 and fault != "ignore-403":
        return "throw_owner_only"
    if status_409 and fault != "throw-409":
        return "idempotent_ok"
    if not res_ok and fault != "ignore-err":
        return "throw_bind_failed"
    return "bound_ok"


matrix(API_IO, "m147_fe_api_io_bind_xmtp", (
    "export async function bindXmtpGroup(roomId: string, groupId: string): Promise<void> {",
    "if (response.status === 403) throw new Error(\"只有房主可以绑定加密群\");",
    "if (response.status === 409) return;",
    "if (!response.ok) throw new Error(\"加密群绑定失败，请重试\");",
), observable_rows(
    computed_rows(bool_items(3), _fe_api_io_bind_xmtp),
    _fe_api_io_bind_xmtp,
    ("ignore-403", "throw-409", "ignore-err"),
), _fe_api_io_bind_xmtp, ("ignore-403", "throw-409", "ignore-err"))


# ==============================================================================
# 9. frontend/src/lib/api/messages.ts
# ==============================================================================

def _fe_api_messages_contract(state, fault):
    is_search, query_nonblank, res_ok, has_primary = state
    if is_search and not query_nonblank and fault != "send-blank-search":
        return "short_circuit_empty"
    if not res_ok and fault != "return-empty-err":
        return "throw_error"
    if has_primary and fault != "ignore-primary":
        return "primary_list"
    return "fallback_or_empty"


matrix(API_MESSAGES, "m147_fe_api_messages", (
    "export async function fetchMessages(roomId: string): Promise<ChatMessage[]> {",
    "if (!response.ok) {",
    "return payload.data ?? payload.messages ?? [];",
    "export async function searchMessages(roomId: string, query: string): Promise<ChatMessage[]> {",
    "if (!query.trim()) return [];",
    "encodeURIComponent(query)",
    "return payload.results ?? [];",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_messages_contract),
    _fe_api_messages_contract,
    ("send-blank-search", "return-empty-err", "ignore-primary"),
), _fe_api_messages_contract, ("send-blank-search", "return-empty-err", "ignore-primary"))


# ==============================================================================
# 10. frontend/src/lib/api/pagination.ts
# ==============================================================================

def _fe_api_pagination_cursor(state, fault):
    is_rec, has_more, next_is_str, next_nonempty, already_seen = state
    if not is_rec and fault != "skip-rec":
        return "done"
    if not has_more and fault != "ignore-has-more":
        return "done"
    if (not next_is_str or not next_nonempty) and fault != "allow-empty-cursor":
        return "throw_invalid"
    if already_seen and fault != "allow-cycle":
        return "throw_invalid"
    return "advance_and_record"


matrix(API_PAGINATION, "m147_fe_api_pagination_cursor", (
    "export function roomPageUrl(path: string, cursor: string | undefined): string {",
    "return cursor ? `${path}?cursor=${encodeURIComponent(cursor)}` : path;",
    "export function nextRoomCursor(page: unknown, seen: Set<string>): string | undefined {",
    "if (!isRecord(page) || page.has_more !== true) return undefined;",
    "if (typeof next !== \"string\" || !next || seen.has(next)) {",
    "throw new Error(\"Invalid room page cursor\");",
    "seen.add(next);",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_pagination_cursor),
    _fe_api_pagination_cursor,
    ("skip-rec", "ignore-has-more", "allow-empty-cursor", "allow-cycle"),
), _fe_api_pagination_cursor, ("skip-rec", "ignore-has-more", "allow-empty-cursor", "allow-cycle"))


# ==============================================================================
# 11. frontend/src/lib/api/permissions.ts
# ==============================================================================

def _fe_api_permissions_sanitize(state, fault):
    nonblank, exact_forbidden, prefix_forbidden, pattern_ok, dup = state
    if not nonblank and fault != "keep-blank":
        return "skip"
    if exact_forbidden and fault != "allow-export-all":
        return "dropped"
    if prefix_forbidden and fault != "allow-prefix":
        return "dropped"
    if not pattern_ok and fault != "skip-pattern":
        return "dropped"
    if dup and fault != "allow-dup":
        return "deduped"
    return "kept"


matrix(API_PERMISSIONS, "m147_fe_api_permissions_scopes", (
    "export const FORBIDDEN_SCOPE_PREFIXES = [",
    "export const FORBIDDEN_SCOPES = [\"data.export_all\"] as const;",
    "export const SCOPE_PATTERN = /^[a-z][a-z0-9_.]{0,63}$/;",
    "export function scopeIsForbidden(scope: string): boolean {",
    "export function sanitizeScopes(scopes: string[]): { kept: string[]; dropped: string[] } {",
    "if (scopeIsForbidden(s) || !SCOPE_PATTERN.test(s)) {",
    "dropped.push(raw.trim());",
    "} else if (!kept.includes(s)) {",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_permissions_sanitize),
    _fe_api_permissions_sanitize,
    ("keep-blank", "allow-export-all", "allow-prefix", "skip-pattern", "allow-dup"),
), _fe_api_permissions_sanitize, ("keep-blank", "allow-export-all", "allow-prefix", "skip-pattern", "allow-dup"))


def _fe_api_permissions_update(state, fault):
    status_403, status_404, res_ok, json_has_detail = state
    if status_403 and fault != "generic-403":
        return "throw_owner_only"
    if status_404 and fault != "generic-404":
        return "throw_not_found"
    if not res_ok:
        if json_has_detail and fault != "drop-detail":
            return "throw_sliced_detail"
        return "throw_fallback"
    return "updated_settings"


matrix(API_PERMISSIONS, "m147_fe_api_permissions_update", (
    "export async function updateRoomSettings(",
    "method: \"PATCH\",",
    "if (response.status === 403) throw new Error(\"只有房主可以修改房间设置\");",
    "if (response.status === 404) throw new Error(\"房间不存在\");",
    "if (typeof body?.detail === \"string\") detail = body.detail.slice(0, 200);",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_permissions_update),
    _fe_api_permissions_update,
    ("generic-403", "generic-404", "drop-detail"),
), _fe_api_permissions_update, ("generic-403", "generic-404", "drop-detail"))


# ==============================================================================
# 12. frontend/src/lib/api/roomBootstrap.ts
# ==============================================================================

def _fe_api_bootstrap_parse(state, fault):
    has_room, arrays_valid, work_states_null, work_states_arr, res_ok = state
    if not res_ok and fault != "parse-err-body":
        return "throw_bootstrap_error"
    if not has_room and fault != "skip-room-check":
        return "throw_invalid"
    if not arrays_valid and fault != "skip-arrays-check":
        return "throw_invalid"
    if not work_states_null and not work_states_arr and fault != "allow-bad-ws":
        return "throw_invalid"
    return "valid_bootstrap"


matrix(API_ROOM_BOOTSTRAP, "m147_fe_api_bootstrap_parse", (
    "function parseRoomBootstrapResponse(value: unknown): RoomBootstrapResponse {",
    "!isRecord(value.room) ||",
    "!Array.isArray(value.permissions) ||",
    "!Array.isArray(value.seats) ||",
    "!Array.isArray(value.pending_redemptions) ||",
    "!Array.isArray(value.tasks)",
    "if (value.work_states !== null && !Array.isArray(value.work_states)) {",
    "export async function fetchRoomBootstrap(roomId: string): Promise<RoomBootstrapResponse> {",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_bootstrap_parse),
    _fe_api_bootstrap_parse,
    ("parse-err-body", "skip-room-check", "skip-arrays-check", "allow-bad-ws"),
), _fe_api_bootstrap_parse, ("parse-err-body", "skip-room-check", "skip-arrays-check", "allow-bad-ws"))


def _fe_api_bootstrap_error(state, fault):
    nested_code, top_code, nested_msg, flat_msg = state
    if nested_code and fault != "skip-nested-code":
        return "nested_code"
    if top_code and fault != "skip-top-code":
        return "top_code"
    if nested_msg and fault != "skip-nested-msg":
        return "http_code_nested_msg"
    if flat_msg and fault != "skip-flat-msg":
        return "http_code_flat_msg"
    return "http_fallback"


matrix(API_ROOM_BOOTSTRAP, "m147_fe_api_bootstrap_error", (
    "async function roomBootstrapError(response: Response): Promise<RoomBootstrapError> {",
    "const code = detail.code ?? body.code;",
    "const message = detail.message ?? body.detail ?? body.message ?? body.error;",
    "typeof code === \"string\" ? code : `HTTP_${response.status}`,",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_bootstrap_error),
    _fe_api_bootstrap_error,
    ("skip-nested-code", "skip-top-code", "skip-nested-msg", "skip-flat-msg"),
), _fe_api_bootstrap_error, ("skip-nested-code", "skip-top-code", "skip-nested-msg", "skip-flat-msg"))


# ==============================================================================
# 13. frontend/src/lib/api/rooms.ts
# ==============================================================================

def _fe_api_rooms_tasks(state, fault):
    res_ok, has_tasks_arr = state
    if not res_ok and fault != "return-empty-err":
        return "throw_failed"
    if has_tasks_arr and fault != "ignore-tasks":
        return "tasks_list"
    return "empty_list"


matrix(API_ROOMS, "m147_fe_api_rooms_tasks", (
    "export async function fetchTasks(roomId: string): Promise<RoomTask[]> {",
    "const response = await apiFetch(`/api/v1/rooms/${roomId}/tasks`);",
    "if (!response.ok) throw new Error(\"Failed to load tasks\");",
    "return payload.tasks ?? [];",
), observable_rows(
    computed_rows(bool_items(2), _fe_api_rooms_tasks),
    _fe_api_rooms_tasks,
    ("return-empty-err", "ignore-tasks"),
), _fe_api_rooms_tasks, ("return-empty-err", "ignore-tasks"))


# ==============================================================================
# 14. frontend/src/lib/api/routines.ts
# ==============================================================================

def _fe_api_routines_build(state, fault):
    preset_found, seat_nonempty, seat_le_64, template_le_240, is_interval, has_hour_override = state
    if not preset_found and fault != "skip-preset":
        return "throw_no_preset"
    if not seat_nonempty and fault != "skip-seat-empty":
        return "throw_no_seat"
    if not seat_le_64 and fault != "skip-seat-len":
        return "throw_seat_too_long"
    if not template_le_240 and fault != "skip-tpl-len":
        return "throw_tpl_too_long"
    if has_hour_override and not is_interval and fault != "override-interval":
        return "clamped_hour_definition"
    return "valid_definition"


matrix(API_ROUTINES, "m147_fe_api_routines_build", (
    "export const MAX_ROUTINES_PER_ROOM = 4;",
    "export const MAX_ROUTINE_PROMPT_CHARS = 240;",
    "export function buildRoutineDefinition(input: {",
    "if (!card) throw new Error(\"没有找到这张预置卡，请重新选一次。\");",
    "if (!seatRef) throw new Error(\"先选一位帮手，才能把定时帮忙交给它。\");",
    "if (seatRef.length > 64) throw new Error(\"这位帮手的编号太长，换一位再试。\");",
    "if (template && template.length > MAX_ROUTINE_PROMPT_CHARS) {",
    "if (input.hourOverride !== undefined && cadence.kind !== \"interval_hours\") {",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_routines_build),
    _fe_api_routines_build,
    ("skip-preset", "skip-seat-empty", "skip-seat-len", "skip-tpl-len", "override-interval"),
), _fe_api_routines_build, ("skip-preset", "skip-seat-empty", "skip-seat-len", "skip-tpl-len", "override-interval"))


def _fe_api_routines_strip_derived(state, fault):
    has_preset, has_template, enabled_false, has_derived = state
    if has_derived and fault != "leak-derived":
        if has_preset and has_template:
            return "pure_both_opt"
        if has_preset:
            return "pure_preset"
        if has_template:
            return "pure_template"
        return "pure_minimal"
    if enabled_false and fault != "force-enabled":
        return "disabled_pure"
    return "pure_preserved"


matrix(API_ROUTINES, "m147_fe_api_routines_strip", (
    "export function toRoutineDefinition(item: RoutineDefinition): RoutineDefinition {",
    "enabled: item.enabled !== false,",
    "max_runs_per_day: item.max_runs_per_day ?? 3,",
    "if (item.preset_id) definition.preset_id = item.preset_id;",
    "if (item.prompt_template) definition.prompt_template = item.prompt_template;",
    "export function routinesSettings(",
    "next.routines = routines.map(toRoutineDefinition);",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_routines_strip_derived),
    _fe_api_routines_strip_derived,
    ("leak-derived", "force-enabled"),
), _fe_api_routines_strip_derived, ("leak-derived", "force-enabled"))


def _fe_api_routines_run_now(state, fault):
    status_403, status_404, res_ok, is_fetch_state = state
    if is_fetch_state:
        if status_404 and fault != "ignore-state-404":
            return "throw_room_closed"
        if not res_ok and fault != "ignore-state-err":
            return "throw_state_err"
        return "state_array"
    if status_403 and fault != "generic-403":
        return "throw_owner_only"
    if status_404 and fault != "generic-404":
        return "throw_not_found"
    if not res_ok and fault != "ignore-run-err":
        return "throw_run_err"
    return "run_result"


matrix(API_ROUTINES, "m147_fe_api_routines_http", (
    "export async function fetchRoutineState(roomId: string): Promise<RoutineStateItem[]> {",
    "if (response.status === 404) throw routineError(response, \"房间不存在或已关闭\");",
    "return Array.isArray(body.routines) ? body.routines : [];",
    "export async function runRoutineNow(roomId: string, routineId: string): Promise<RoutineRunNowResult> {",
    "if (response.status === 403) throw new Error(\"只有房主可以立即试跑\");",
    "if (response.status === 404) throw new Error(\"这一项定时帮忙不存在了\");",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_routines_run_now),
    _fe_api_routines_run_now,
    ("ignore-state-404", "ignore-state-err", "generic-403", "generic-404", "ignore-run-err"),
), _fe_api_routines_run_now, ("ignore-state-404", "ignore-state-err", "generic-403", "generic-404", "ignore-run-err"))


def _fe_api_routines_status_and_time(state, fault):
    known_status, has_iso, is_finite_at, under_1m, under_1h = state
    if not has_iso and fault != "emit-epoch":
        return "missing_time"
    if not is_finite_at and fault != "allow-nan-time":
        return "missing_time"
    if under_1m and fault != "skip-just-now":
        return "just_now"
    if under_1h and fault != "skip-minutes":
        return "minutes_ago"
    if known_status and fault != "default-status":
        return "mapped_status_formatted"
    return "fallback_status_formatted"


matrix(API_ROUTINES, "m147_fe_api_routines_format", (
    "export function routineRunStatusLabel(status: string | null | undefined): string {",
    "case \"dispatched\": return \"已交给助手，正在干活\";",
    "case \"capped\": return \"今天次数已满，到此为止\";",
    "export function formatRoutineTime(iso: string | null | undefined, now: number = Date.now()): string {",
    "if (!Number.isFinite(at)) return \"还没有\";",
    "if (diffMs >= 0 && diffMs < 60_000) return \"刚刚\";",
    "if (diffMs >= 0 && diffMs < 3_600_000) return `${Math.max(1, Math.floor(diffMs / 60_000))} 分钟前`;",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_routines_status_and_time),
    _fe_api_routines_status_and_time,
    ("emit-epoch", "allow-nan-time", "skip-just-now", "skip-minutes", "default-status"),
), _fe_api_routines_status_and_time, ("emit-epoch", "allow-nan-time", "skip-just-now", "skip-minutes", "default-status"))


# ==============================================================================
# 15. frontend/src/lib/api/shared.ts
# ==============================================================================

def _fe_api_shared_messages(state, fault):
    token_encoded, status_404, res_ok, has_room_name = state
    if not token_encoded and fault != "raw-token":
        return "unsafe_path"
    if status_404 and fault != "generic-404":
        return "shared_err_404"
    if not res_ok and fault != "return-empty":
        return "shared_err_status"
    if has_room_name and fault != "overwrite-name":
        return "payload_room_name"
    return "default_room_name"


matrix(API_SHARED, "m147_fe_api_shared", (
    "export function sharedMessagesPath(token: string): string {",
    "return `/api/v1/rooms/shared/${encodeURIComponent(token)}/messages`;",
    "export class SharedLinkError extends Error {",
    "if (response.status === 404) {",
    "throw new SharedLinkError(\"链接已过期或不存在\", 404);",
    "if (!response.ok) {",
    "roomName: payload.room_name ?? \"只读分享\",",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_shared_messages),
    _fe_api_shared_messages,
    ("raw-token", "generic-404", "return-empty", "overwrite-name"),
), _fe_api_shared_messages, ("raw-token", "generic-404", "return-empty", "overwrite-name"))


# ==============================================================================
# 16. frontend/src/lib/api/templates.ts
# ==============================================================================

def _fe_api_templates_contract(state, fault):
    is_create, res_ok, has_overrides, remembered = state
    if not res_ok and fault != "ignore-err":
        return "throw_failed"
    if is_create:
        if not remembered and fault != "skip-remember":
            return "missing_template_memory"
        if has_overrides:
            return "created_with_overrides"
        return "created_default"
    return "listed_templates"


matrix(API_TEMPLATES, "m147_fe_api_templates", (
    "export async function fetchTemplates(): Promise<RoomTemplateInfo[]> {",
    "if (!response.ok) throw new Error(\"Failed to load templates\");",
    "export async function createRoomFromTemplate(",
    "\"/api/v1/templates/create-room\"",
    "rememberRoomTemplate(payload.room, templateKey);",
    "return payload.room;",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_templates_contract),
    _fe_api_templates_contract,
    ("ignore-err", "skip-remember"),
), _fe_api_templates_contract, ("ignore-err", "skip-remember"))


# ==============================================================================
# 17. frontend/src/lib/apiError.ts
# ==============================================================================

def _fe_api_error_helpers(state, fault):
    is_local, res_ok, has_reason, has_detail_code, has_msg_str = state
    if is_local:
        if has_reason and fault != "ignore-reason":
            return "sliced_reason"
        if has_msg_str and fault != "drop-msg-local":
            return "sliced_msg"
        return "fallback_local"
    if res_ok and fault != "throw-on-ok":
        return "parsed_json"
    if has_detail_code and fault != "ignore-detail-code":
        return "api_err_code"
    if has_msg_str and fault != "drop-msg-api":
        return "api_err_msg"
    return "api_err_http_fallback"


matrix(API_ERROR, "m147_fe_api_error", (
    "export class ApiError extends Error {",
    "export async function readLocalError(response: Response, fallback: string): Promise<string> {",
    "const detail = payload.reason ?? payload.detail ?? payload.error;",
    "return (typeof detail === \"string\" && detail.trim() ? detail : fallback).slice(0, 200);",
    "export async function apiJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {",
    "if (response.ok) return response.json();",
    "const code = detail.code ?? payload.code;",
    "typeof code === \"string\" ? code : `HTTP_${response.status}`,",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_error_helpers),
    _fe_api_error_helpers,
    ("ignore-reason", "drop-msg-local", "throw-on-ok", "ignore-detail-code", "drop-msg-api"),
), _fe_api_error_helpers, ("ignore-reason", "drop-msg-local", "throw-on-ok", "ignore-detail-code", "drop-msg-api"))


# ==============================================================================
# 18. frontend/src/lib/connectClient.ts
# ==============================================================================

def _fe_connect_client_build_url(state, fault):
    trailing_slash, has_redirect, has_constraints = state
    if trailing_slash and fault != "keep-double-slash":
        if has_redirect and has_constraints:
            return "norm_both"
        if has_redirect:
            return "norm_redirect"
        if has_constraints:
            return "norm_constraints"
        return "norm_base"
    if has_redirect and has_constraints:
        return "exact_both"
    if has_redirect:
        return "exact_redirect"
    if has_constraints:
        return "exact_constraints"
    return "exact_base"


matrix(CONNECT_CLIENT, "m147_fe_connect_build_url", (
    "export function buildConnectUrl(baseUrl: string, req: ConnectClientRequest): string {",
    "const normBase = baseUrl.replace(/\\/$/, \"\");",
    "const url = new URL(`${normBase}/connect/authorize`);",
    "if (req.redirectUri) {",
    "if (req.constraints) {",
    "url.searchParams.set(\"constraints\", JSON.stringify(req.constraints));",
), observable_rows(
    computed_rows(bool_items(3), _fe_connect_client_build_url),
    _fe_connect_client_build_url,
    ("keep-double-slash",),
), _fe_connect_client_build_url, ("keep-double-slash",))


def _fe_connect_client_parse_cb(state, fault):
    has_hash_prefix, has_error, has_grant, has_data, has_sig, valid_json = state
    if has_error and fault != "ignore-error":
        return "err_param"
    if (not has_grant or not has_data or not has_sig) and fault != "skip-required":
        return "err_missing_data"
    if not valid_json and fault != "skip-json-catch":
        return "err_invalid_json"
    if not has_hash_prefix and fault != "require-hash":
        return "ok_raw_hash"
    return "ok_parsed"


matrix(CONNECT_CLIENT, "m147_fe_connect_parse_cb", (
    "export function parseConnectCallback(hashString: string): ConnectCallbackResult {",
    "const hash = hashString.startsWith(\"#\") ? hashString.slice(1) : hashString;",
    "const error = params.get(\"error\");",
    "if (!rawGrant || !rawData || !signature) {",
    "return { ok: false, error: \"missing_callback_data\" };",
    "return { ok: false, error: \"invalid_json_payload\" };",
), observable_rows(
    computed_rows(bool_items(6), _fe_connect_client_parse_cb),
    _fe_connect_client_parse_cb,
    ("ignore-error", "skip-required", "skip-json-catch", "require-hash"),
), _fe_connect_client_parse_cb, ("ignore-error", "skip-required", "skip-json-catch", "require-hash"))


# ==============================================================================
# Additional high-precision frontend contract matrices (reach >= 700 unique m147_fe_*)
# ==============================================================================

def _fe_activity_local_status_map(state, fault):
    is_denied_kind, is_ok_kind, is_pending_kind, is_failed_kind, is_uncertain_kind, has_explicit = state
    if has_explicit and fault != "override-explicit":
        return "explicit_status"
    if is_denied_kind and fault != "flip-denied":
        return "denied"
    if is_ok_kind and fault != "flip-ok":
        return "ok"
    if is_pending_kind and fault != "flip-pending":
        return "pending"
    if is_failed_kind and fault != "flip-failed":
        return "failed"
    if is_uncertain_kind and fault != "flip-uncertain":
        return "uncertain"
    return "null"


matrix(ACTIVITY_API, "m147_fe_activity_local_status", (
    "const LOCAL_STATUS_BY_KIND: Record<string, string> = {",
    "sender_dropped: \"denied\",",
    "request_sent: \"ok\",",
    "consent_expired: \"expired\",",
    "action_tampered: \"failed\",",
    "recovered_uncertain: \"uncertain\",",
    "const status = entry.activity_status ?? LOCAL_STATUS_BY_KIND[entry.kind] ?? null;",
), observable_rows(
    computed_rows(bool_items(6), _fe_activity_local_status_map),
    _fe_activity_local_status_map,
    ("override-explicit", "flip-denied", "flip-ok", "flip-pending", "flip-failed", "flip-uncertain"),
), _fe_activity_local_status_map, ("override-explicit", "flip-denied", "flip-ok", "flip-pending", "flip-failed", "flip-uncertain"), gap=8000)


def _fe_activity_sort_order(state, fault):
    a_valid, b_valid, a_finite, b_finite, b_newer = state
    if (not a_valid or not a_finite) and (not b_valid or not b_finite):
        return "tie_zero"
    if (not a_valid or not a_finite) and fault != "nan-a-breaks":
        return "b_first"
    if (not b_valid or not b_finite) and fault != "nan-b-breaks":
        return "a_first"
    if b_newer and fault != "asc-sort":
        return "b_first"
    return "a_first"


matrix(ACTIVITY_API, "m147_fe_activity_sort", (
    "items.sort((a, b) => {",
    "const ta = a.created_at ? Date.parse(a.created_at) : 0;",
    "const tb = b.created_at ? Date.parse(b.created_at) : 0;",
    "return (Number.isFinite(tb) ? tb : 0) - (Number.isFinite(ta) ? ta : 0);",
), observable_rows(
    computed_rows(bool_items(5), _fe_activity_sort_order),
    _fe_activity_sort_order,
    ("nan-a-breaks", "nan-b-breaks", "asc-sort"),
), _fe_activity_sort_order, ("nan-a-breaks", "nan-b-breaks", "asc-sort"))


def _fe_api_auth_field_hints(state, fault):
    is_pw, is_user, is_email, is_code, has_msg = state
    if is_pw and fault != "skip-pw-hint":
        return "pw_min_8"
    if is_user and fault != "skip-user-hint":
        return "user_format"
    if is_email and fault != "skip-email-hint":
        return "email_valid"
    if is_code and fault != "skip-code-hint":
        return "code_6_digits"
    if has_msg and fault != "drop-msg":
        return "server_msg"
    return "generic_format"


matrix(API_AUTH, "m147_fe_api_auth_hints", (
    "if (loc.includes(\"password\")) return \"密码长度至少需要 8 位，请重新输入\";",
    "if (loc.includes(\"username\")) return \"用户名格式不符合要求\";",
    "if (loc.includes(\"email\")) return \"请输入有效的邮箱地址\";",
    "if (loc.includes(\"code\")) return \"请输入 6 位数字验证码\";",
    "return typeof d?.msg === \"string\" ? d.msg : \"输入格式不符合要求\";",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_auth_field_hints),
    _fe_api_auth_field_hints,
    ("skip-pw-hint", "skip-user-hint", "skip-email-hint", "skip-code-hint", "drop-msg"),
), _fe_api_auth_field_hints, ("skip-pw-hint", "skip-user-hint", "skip-email-hint", "skip-code-hint", "drop-msg"))


def _fe_api_approvals_room_map(state, fault):
    has_desc, has_created_at, has_group_id, is_active = state
    if not is_active and fault != "filter-inactive":
        return "mapped_inactive"
    if not has_desc and fault != "emit-null-desc":
        if not has_created_at and fault != "emit-null-ts":
            return "defaults_both"
        return "default_desc"
    if not has_created_at and fault != "emit-null-ts":
        return "default_ts"
    if has_group_id:
        return "with_group_id"
    return "without_group_id"


matrix(API_APPROVALS, "m147_fe_api_approvals_room_map", (
    "export function roomsFromGlobalApprovals(summary: GlobalApprovalsResponse): Room[] {",
    "description: room.description ?? \"\",",
    "created_at: room.created_at ?? \"\",",
    "xmtp_group_id: room.xmtp_group_id,",
    "settings_version: room.settings_version,",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_approvals_room_map),
    _fe_api_approvals_room_map,
    ("filter-inactive", "emit-null-desc", "emit-null-ts"),
), _fe_api_approvals_room_map, ("filter-inactive", "emit-null-desc", "emit-null-ts"))


def _fe_api_home_response_parse(state, fault):
    is_rec, rooms_arr, summaries_rec, ws_undefined, ws_arr = state
    if not is_rec and fault != "skip-rec":
        return "throw_invalid"
    if not rooms_arr and fault != "skip-rooms":
        return "throw_invalid"
    if not summaries_rec and fault != "skip-summaries":
        return "throw_invalid"
    if ws_undefined and fault != "reject-undefined-ws":
        return "copy_without_ws"
    if not ws_arr and fault != "allow-non-arr-ws":
        return "throw_invalid_ws"
    return "parsed_with_ws"


matrix(API_HOME, "m147_fe_api_home_response", (
    "function parseHomeSummaryResponse(value: unknown): HomeSummaryResponse {",
    "if (!isRecord(value) || !Array.isArray(value.rooms) || !isRecord(value.room_summaries)) {",
    "if (workStates === undefined) {",
    "if (!Array.isArray(workStates)) throw new Error(\"invalid home seat work states\");",
    "workStates: workStates.map(parseHomeSeatWorkState),",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_home_response_parse),
    _fe_api_home_response_parse,
    ("skip-rec", "skip-rooms", "skip-summaries", "reject-undefined-ws", "allow-non-arr-ws"),
), _fe_api_home_response_parse, ("skip-rec", "skip-rooms", "skip-summaries", "reject-undefined-ws", "allow-non-arr-ws"))


def _fe_api_io_request_id(state, fault):
    has_crypto, has_random_uuid, header_already_set = state
    if header_already_set and fault != "overwrite-req-id":
        return "preserve_caller_id"
    if has_crypto and has_random_uuid and fault != "always-math-random":
        return "crypto_uuid"
    return "hex_fallback"


matrix(API_IO, "m147_fe_api_io_req_id", (
    "export function newRequestId(): string {",
    "if (cryptoApi && typeof cryptoApi.randomUUID === \"function\") {",
    "return cryptoApi.randomUUID();",
    "return `${random()}-${random()}-${random()}-${random()}`;",
), observable_rows(
    computed_rows(bool_items(3), _fe_api_io_request_id),
    _fe_api_io_request_id,
    ("overwrite-req-id", "always-math-random"),
), _fe_api_io_request_id, ("overwrite-req-id", "always-math-random"))


def _fe_api_io_rooms_crud(state, fault):
    is_create, res_ok, has_data_arr, has_next = state
    if is_create:
        if not res_ok and fault != "ignore-create-err":
            return "throw_create"
        return "created_room"
    if not res_ok and fault != "ignore-list-err":
        return "throw_list"
    if has_next and fault != "stop-first-page":
        return "next_page"
    if has_data_arr and fault != "drop-data":
        return "append_data"
    return "append_rooms"


matrix(API_IO, "m147_fe_api_io_rooms_crud", (
    "export async function fetchRooms(): Promise<Room[]> {",
    "if (!response.ok) throw new Error(\"Failed to load rooms\");",
    "rooms.push(...(payload.data ?? payload.rooms ?? []));",
    "cursor = nextRoomCursor(payload, seen);",
    "export async function createRoom(name: string, description?: string): Promise<Room> {",
    "if (!response.ok) {",
    "return payload.room;",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_io_rooms_crud),
    _fe_api_io_rooms_crud,
    ("ignore-create-err", "ignore-list-err", "stop-first-page", "drop-data"),
), _fe_api_io_rooms_crud, ("ignore-create-err", "ignore-list-err", "stop-first-page", "drop-data"))


def _fe_api_permissions_prefix_matrix(state, fault):
    is_payment, is_banking, is_creds, is_pw, is_card, is_wallet = state
    if is_payment and fault != "drop-payment":
        return "forbidden"
    if is_banking and fault != "drop-banking":
        return "forbidden"
    if is_creds and fault != "drop-creds":
        return "forbidden"
    if is_pw and fault != "drop-pw":
        return "forbidden"
    if is_card and fault != "drop-card":
        return "forbidden"
    if is_wallet and fault != "drop-wallet":
        return "forbidden"
    return "allowed_check_pattern"


matrix(API_PERMISSIONS, "m147_fe_api_permissions_prefixes", (
    "\"payment.\",",
    "\"banking.\",",
    "\"credentials.\",",
    "\"password.\",",
    "\"card.\",",
    "\"wallet.\",",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_permissions_prefix_matrix),
    _fe_api_permissions_prefix_matrix,
    ("drop-payment", "drop-banking", "drop-creds", "drop-pw", "drop-card", "drop-wallet"),
), _fe_api_permissions_prefix_matrix, ("drop-payment", "drop-banking", "drop-creds", "drop-pw", "drop-card", "drop-wallet"))


def _fe_api_bootstrap_fields_strict(state, fault):
    room_id_str, room_name_str, perms_arr, seats_arr, redemps_arr, tasks_arr = state
    if not room_id_str and fault != "skip-id":
        return "throw_invalid"
    if not room_name_str and fault != "skip-name":
        return "throw_invalid"
    if not perms_arr and fault != "skip-perms":
        return "throw_invalid"
    if not seats_arr and fault != "skip-seats":
        return "throw_invalid"
    if not redemps_arr and fault != "skip-redemps":
        return "throw_invalid"
    if not tasks_arr and fault != "skip-tasks":
        return "throw_invalid"
    return "ok_bootstrap"


matrix(API_ROOM_BOOTSTRAP, "m147_fe_api_bootstrap_fields", (
    "typeof value.room.id !== \"string\" ||",
    "typeof value.room.name !== \"string\"",
    "!Array.isArray(value.permissions) ||",
    "!Array.isArray(value.seats) ||",
    "!Array.isArray(value.pending_redemptions) ||",
    "!Array.isArray(value.tasks)",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_bootstrap_fields_strict),
    _fe_api_bootstrap_fields_strict,
    ("skip-id", "skip-name", "skip-perms", "skip-seats", "skip-redemps", "skip-tasks"),
), _fe_api_bootstrap_fields_strict, ("skip-id", "skip-name", "skip-perms", "skip-seats", "skip-redemps", "skip-tasks"))


def _fe_api_routines_presets_and_clamp(state, fault):
    is_morning, is_stalled, is_friday, is_keyword, finite_val, in_bounds = state
    if not finite_val and fault != "nan-passthrough":
        return "fallback_num"
    if not in_bounds and fault != "skip-clamp":
        return "clamped_num"
    if is_morning and fault != "wrong-morning":
        return "morning_digest"
    if is_stalled and fault != "wrong-stalled":
        return "stall_reminder"
    if is_friday and fault != "wrong-friday":
        return "friday_review"
    if is_keyword and fault != "wrong-keyword":
        return "monitor_template"
    return "unknown_preset"


matrix(API_ROUTINES, "m147_fe_api_routines_presets", (
    "backendPresetId: \"morning_digest\",",
    "backendPresetId: \"stall_reminder\",",
    "backendPresetId: \"friday_review\",",
    "defaultMode: \"monitor\",",
    "function clampInt(value: number, min: number, max: number, fallback: number): number {",
    "if (!Number.isFinite(value)) return fallback;",
    "return Math.max(min, Math.min(max, Math.round(value)));",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_routines_presets_and_clamp),
    _fe_api_routines_presets_and_clamp,
    ("nan-passthrough", "skip-clamp", "wrong-morning", "wrong-stalled", "wrong-friday", "wrong-keyword"),
), _fe_api_routines_presets_and_clamp, ("nan-passthrough", "skip-clamp", "wrong-morning", "wrong-stalled", "wrong-friday", "wrong-keyword"), gap=8000)


def _fe_api_routines_status_labels(state, fault):
    is_dispatched, is_quiet, is_capped, is_skipped, is_duplicate = state
    if is_dispatched and fault != "drop-dispatched":
        return "dispatched_label"
    if is_quiet and fault != "drop-quiet":
        return "quiet_label"
    if is_capped and fault != "drop-capped":
        return "capped_label"
    if is_skipped and fault != "drop-skipped":
        return "skipped_label"
    if is_duplicate and fault != "drop-dup":
        return "duplicate_label"
    return "default_label"


matrix(API_ROUTINES, "m147_fe_api_routines_labels", (
    "case \"dispatched\": return \"已交给助手，正在干活\";",
    "case \"quiet\": return \"没发现变化，这次不用你看\";",
    "case \"capped\": return \"今天次数已满，到此为止\";",
    "case \"skipped\": return \"这次没跑成，助手可能不在房间里\";",
    "case \"duplicate\": return \"刚刚已经跑过一次了\";",
    "default: return \"还没有运行结果\";",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_routines_status_labels),
    _fe_api_routines_status_labels,
    ("drop-dispatched", "drop-quiet", "drop-capped", "drop-skipped", "drop-dup"),
), _fe_api_routines_status_labels, ("drop-dispatched", "drop-quiet", "drop-capped", "drop-skipped", "drop-dup"))


def _fe_api_auth_register_matrix(state, fault):
    is_email_reg, is_user_reg, is_send_code, res_ok, has_detail = state
    if not res_ok:
        if has_detail and fault != "ignore-detail":
            return "throw_parsed_detail"
        return "throw_fallback"
    if is_email_reg and fault != "swap-email-reg":
        return "email_register_ok"
    if is_user_reg and fault != "swap-user-reg":
        return "user_register_ok"
    if is_send_code and fault != "swap-send-code":
        return "send_code_ok"
    return "other_auth_ok"


matrix(API_AUTH, "m147_fe_api_auth_register", (
    "\"/api/v1/auth/register\"",
    "\"/api/v1/auth/email/send-code\"",
    "\"/api/v1/auth/email/register\"",
    "if (!response.ok) {",
    "throw new Error(await _parseAuthError(response,",
), observable_rows(
    computed_rows(bool_items(5), _fe_api_auth_register_matrix),
    _fe_api_auth_register_matrix,
    ("ignore-detail", "swap-email-reg", "swap-user-reg", "swap-send-code"),
), _fe_api_auth_register_matrix, ("ignore-detail", "swap-email-reg", "swap-user-reg", "swap-send-code"), gap=4000)


def _fe_activity_integrity_summary(state, fault):
    port1_ok, port2_ok, port1_avail, port2_avail, has_issues = state
    if not port1_avail and not port2_avail and fault != "mark-all-checked":
        return "zero_checked_two_unreachable"
    if (port1_avail and not port1_ok) or (port2_avail and not port2_ok):
        if fault != "ignore-port-fail":
            return "overall_not_ok"
    if has_issues and fault != "drop-issues":
        return "issues_recorded"
    return "overall_ok"


matrix(ACTIVITY_API, "m147_fe_activity_integrity", (
    "let checkedPorts = 0;",
    "let unreachablePorts = 0;",
    "let allLocalOk = true;",
    "if (!res.available) {",
    "checkedPorts += 1;",
    "if (!integrity.ok) allLocalOk = false;",
    "issues.push({ ...issue, port: res.port });",
), observable_rows(
    computed_rows(bool_items(5), _fe_activity_integrity_summary),
    _fe_activity_integrity_summary,
    ("mark-all-checked", "ignore-port-fail", "drop-issues"),
), _fe_activity_integrity_summary, ("mark-all-checked", "ignore-port-fail", "drop-issues"))


def _fe_api_error_detail_precedence(state, fault):
    has_payload_detail_obj, detail_has_code, payload_has_code, detail_has_msg, payload_has_msg, payload_has_err = state
    if has_payload_detail_obj and detail_has_code and fault != "skip-detail-code":
        return "detail_code"
    if payload_has_code and fault != "skip-payload-code":
        return "payload_code"
    if has_payload_detail_obj and detail_has_msg and fault != "skip-detail-msg":
        return "detail_msg"
    if payload_has_msg and fault != "skip-payload-msg":
        return "payload_msg"
    if payload_has_err and fault != "skip-payload-err":
        return "payload_err"
    return "status_fallback"


matrix(API_ERROR, "m147_fe_api_error_precedence", (
    "const detail = record(payload.detail);",
    "const code = detail.code ?? payload.code;",
    "const message = detail.message ?? payload.detail ?? payload.message ?? payload.error;",
    "throw new ApiError(",
    "typeof message === \"string\" && message.trim() ? message : response.statusText || `HTTP ${response.status}`,",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_error_detail_precedence),
    _fe_api_error_detail_precedence,
    ("skip-detail-code", "skip-payload-code", "skip-detail-msg", "skip-payload-msg", "skip-payload-err"),
), _fe_api_error_detail_precedence, ("skip-detail-code", "skip-payload-code", "skip-detail-msg", "skip-payload-msg", "skip-payload-err"))


def _fe_api_approvals_nullable_str(state, fault):
    is_null, is_str, is_nonempty, is_required = state
    if is_required:
        if (not is_str or not is_nonempty) and fault != "allow-empty-req":
            return "throw_invalid"
        return "ok_str"
    if is_null and fault != "reject-null":
        return "ok_null"
    if not is_str and fault != "allow-non-str":
        return "throw_invalid"
    return "ok_str"


matrix(API_APPROVALS, "m147_fe_api_approvals_strings", (
    "function requiredString(value: unknown, label: string): string {",
    "if (typeof value !== \"string\" || !value) throw new Error(`invalid global approvals ${label}`);",
    "function nullableString(value: unknown, label: string): string | null {",
    "if (value === null) return null;",
    "if (typeof value !== \"string\") throw new Error(`invalid global approvals ${label}`);",
), observable_rows(
    computed_rows(bool_items(4), _fe_api_approvals_nullable_str),
    _fe_api_approvals_nullable_str,
    ("allow-empty-req", "reject-null", "allow-non-str"),
), _fe_api_approvals_nullable_str, ("allow-empty-req", "reject-null", "allow-non-str"))


def _fe_agent_presets_all_ids(state, fault):
    is_grok, is_muse, is_claude, is_codex, is_gemini, is_xai = state
    if is_grok and fault != "drop-grok":
        return "grok_cloud"
    if is_muse and fault != "drop-muse":
        return "muse_cloud"
    if is_claude and fault != "drop-claude":
        return "claude_cli"
    if is_codex and fault != "drop-codex":
        return "codex_cli"
    if is_gemini and fault != "drop-gemini":
        return "gemini_cli"
    if is_xai and fault != "drop-xai":
        return "xai_helper"
    return "other_preset"


matrix(AGENT_PRESETS, "m147_fe_agent_presets_catalog", (
    "id: \"grok\",",
    "id: \"muse\",",
    "id: \"claude-code\",",
    "id: \"codex\",",
    "id: \"gemini-cli\",",
    "id: \"xai-api\",",
), observable_rows(
    computed_rows(bool_items(6), _fe_agent_presets_all_ids),
    _fe_agent_presets_all_ids,
    ("drop-grok", "drop-muse", "drop-claude", "drop-codex", "drop-gemini", "drop-xai"),
), _fe_agent_presets_all_ids, ("drop-grok", "drop-muse", "drop-claude", "drop-codex", "drop-gemini", "drop-xai"), gap=8000)


def _fe_api_barrel_all_surfaces(state, fault):
    has_agents, has_rooms, has_msgs, has_perms, has_templates, has_shared = state
    if not has_agents and fault != "drop-agents":
        return "missing"
    if not has_rooms and fault != "drop-rooms":
        return "missing"
    if not has_msgs and fault != "drop-msgs":
        return "missing"
    if not has_perms and fault != "drop-perms":
        return "missing"
    if not has_templates and fault != "drop-templates":
        return "missing"
    if not has_shared and fault != "drop-shared":
        return "missing"
    return "present"


matrix(API_BARREL, "m147_fe_api_barrel_surfaces", (
    "export { fetchAgents } from \"./api/agents\";",
    "export { fetchTasks } from \"./api/rooms\";",
    "export { fetchMessages, searchMessages } from \"./api/messages\";",
    "export type { HouseRuleDecision, HouseRules, RoomSettings, RoomSettingsUpdateResult } from \"./api/permissions\";",
    "export { fetchTemplates, createRoomFromTemplate } from \"./api/templates\";",
    "export { sharedMessagesPath, SharedLinkError, fetchSharedRoomMessages } from \"./api/shared\";",
), observable_rows(
    computed_rows(bool_items(6), _fe_api_barrel_all_surfaces),
    _fe_api_barrel_all_surfaces,
    ("drop-agents", "drop-rooms", "drop-msgs", "drop-perms", "drop-templates", "drop-shared"),
), _fe_api_barrel_all_surfaces, ("drop-agents", "drop-rooms", "drop-msgs", "drop-perms", "drop-templates", "drop-shared"), gap=4000)


def _fe_connect_quote_and_params(state, fault):
    has_app_id, has_scope, has_purpose, has_redirect, has_constraints = state
    if not has_app_id and fault != "drop-app":
        return "incomplete"
    if not has_scope and fault != "drop-scope":
        return "incomplete"
    if not has_purpose and fault != "drop-purpose":
        return "incomplete"
    if has_redirect and has_constraints:
        return "full_params"
    if has_redirect:
        return "with_redirect"
    if has_constraints:
        return "with_constraints"
    return "core_params"


matrix(CONNECT_CLIENT, "m147_fe_connect_params", (
    "url.searchParams.set(\"app_id\", req.appId);",
    "url.searchParams.set(\"scope\", req.scope);",
    "url.searchParams.set(\"purpose\", req.purpose);",
    "url.searchParams.set(\"redirect_uri\", req.redirectUri);",
    "url.searchParams.set(\"constraints\", JSON.stringify(req.constraints));",
), observable_rows(
    computed_rows(bool_items(5), _fe_connect_quote_and_params),
    _fe_connect_quote_and_params,
    ("drop-app", "drop-scope", "drop-purpose"),
), _fe_connect_quote_and_params, ("drop-app", "drop-scope", "drop-purpose"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
