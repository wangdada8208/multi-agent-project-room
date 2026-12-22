export const HELPER_PAGE_SCRIPT_CORE = `<script>
const H = { "Content-Type": "application/json", "X-MAPR-Owner": "1" };
const $ = (id) => document.getElementById(id);
const UNSAFE_UI_CHARS_RE = /[\\u0000-\\u001f\\u007f-\\u009f\\u200b-\\u200f\\u2028-\\u202f\\u2060-\\u206f\\ufeff]/g;

function cleanUiText(raw, maxLen) {
  if (typeof raw !== "string") return "";
  const cap = Number.isFinite(maxLen) && maxLen > 0 ? Math.floor(maxLen) : 160;
  return raw.replace(UNSAFE_UI_CHARS_RE, " ").replace(/\\s+/g, " ").trim().slice(0, cap);
}

function readStoredCapability() {
  try {
    const val = localStorage.getItem("mapr-helper-session") || "";
    return typeof val === "string" && val.length <= 2048 && !UNSAFE_UI_CHARS_RE.test(val) ? val : "";
  } catch {
    return "";
  }
}

let localCapability = readStoredCapability();

function setLocalCapability(capability) {
  const next = typeof capability === "string" && capability.length <= 2048 && !UNSAFE_UI_CHARS_RE.test(capability) ? capability : "";
  localCapability = next;
  try {
    if (localCapability) localStorage.setItem("mapr-helper-session", localCapability);
    else localStorage.removeItem("mapr-helper-session");
  } catch {}
}

const PRESETS = [
  { id: "grok", label: "Grok (xAI API)", kind: "openai-compatible", name: "Grok", baseUrl: "https://api.x.ai/v1", model: "grok-3-mini", apiKey: "" },
  { id: "grokbot-webhook", label: "Grokbot (Webhook)", kind: "webhook", name: "Grokbot", url: "http://127.0.0.1:9001/grokbot" },
  { id: "muse", label: "Muse (兼容网关)", kind: "openai-compatible", name: "Muse", baseUrl: "http://127.0.0.1:8080/v1", model: "muse-default", apiKey: "" },
  { id: "muse-webhook", label: "Muse (Webhook)", kind: "webhook", name: "Muse", url: "http://127.0.0.1:9002/muse" },
  { id: "openai", label: "Codex / OpenAI API", kind: "openai-compatible", name: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4.1", apiKey: "" },
  { id: "claude-api", label: "Claude (兼容网关)", kind: "openai-compatible", name: "Claude API", baseUrl: "https://api.anthropic.com/v1", model: "claude-sonnet-4-20250514", apiKey: "" },
  { id: "gemini-api", label: "Gemini API", kind: "openai-compatible", name: "Gemini", baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai", model: "gemini-2.5-pro", apiKey: "" },
  { id: "deepseek", label: "DeepSeek", kind: "openai-compatible", name: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat", apiKey: "" },
  { id: "ollama", label: "Ollama 本机模型", kind: "openai-compatible", name: "Ollama", baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5:14b", apiKey: "ollama" },
  { id: "webhook", label: "自定义 Webhook", kind: "webhook", name: "", url: "http://127.0.0.1:9000/webhook" }
];

let paired = false;
let hubOrigin = "";
let rooms = [];
let agentsCache = [];
let seatsCache = [];
let activePresetId = "grok";
let pendingRoomId = "";
let pendingTicket = null;
let pendingPresetId = "";

function safeHttpOrigin(raw) {
  if (typeof raw !== "string" || !raw || raw.length > 2048 || /[\\u0000-\\u001f\\u007f-\\u009f\\u200b-\\u200f\\u2028-\\u202f\\u2060-\\u206f\\ufeff]/.test(raw)) return "";
  const trimmed = raw.trim();
  if (!trimmed) return "";
  try {
    const u = new URL(trimmed);
    if (u.username || u.password) return "";
    return (u.protocol === "http:" || u.protocol === "https:") && u.origin !== "null" ? u.origin : "";
  } catch {
    return "";
  }
}

function showNoticeBanner(kind, text) {
  const el = $("notice-banner");
  const txt = $("notice-text");
  if (!el || !txt) return;
  el.className = "banner-notice " + (kind === "err" ? "banner-notice-err" : "banner-notice-info");
  txt.textContent = text;
  el.style.display = "flex";
}

function hideNoticeBanner() {
  const el = $("notice-banner");
  if (el) el.style.display = "none";
}

function isSafeLocalApiPath(url) {
  return typeof url === "string" && url.startsWith("/api/") && !url.startsWith("//") && !url.includes("\\\\") && !UNSAFE_UI_CHARS_RE.test(url);
}

async function j(method, url, body) {
  if (!isSafeLocalApiPath(url)) throw new Error("请求地址无效。");
  const res = await fetch(url, {
    method,
    headers: method !== "GET" && localCapability ? { ...H, "X-MAPR-Capability": localCapability } : H,
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const rawData = await res.json().catch(() => ({}));
  const data = rawData && typeof rawData === "object" ? rawData : {};
  if (data.reason === "local_session_required") {
    setLocalCapability("");
    $("unpair-btn").style.display = "none";
    throw new Error("请从本机助手启动时打开的页面操作。");
  }
  if (!res.ok) throw new Error(cleanUiText(data.reason, 160) || ("HTTP " + res.status));
  return data;
}

function isLoopbackUrl(raw) {
  if (typeof raw !== "string" || !raw || raw.length > 2048 || /[\\u0000-\\u001f\\u007f-\\u009f\\u200b-\\u200f\\u2028-\\u202f\\u2060-\\u206f\\ufeff]/.test(raw)) return false;
  try {
    const u = new URL(raw);
    if (u.protocol !== "http:" && u.protocol !== "https:") return false;
    if (u.username || u.password) return false;
    const h = (u.hostname || "").toLowerCase().replace(/\\.$/, "");
    return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
  } catch {
    return false;
  }
}

function trustTierInfo(a) {
  if (a.kind === "claude-code" || a.kind === "codex" || a.kind === "gemini-cli") {
    return { text: "本机", cls: "badge-tier badge-tier-local" };
  }
  if (
    a.kind === "openai-compatible" &&
    (isLoopbackUrl(a.baseUrl) || String(a.displayName || "").toLowerCase().includes("ollama") || String(a.model || "").toLowerCase().includes("ollama"))
  ) {
    return { text: "本机", cls: "badge-tier badge-tier-local" };
  }
  if (a.kind === "webhook") {
    return { text: "自定义接口", cls: "badge-tier badge-tier-custom" };
  }
  return { text: "云端接口", cls: "badge-tier badge-tier-cloud" };
}

function readinessInfo(a) {
  if (a.source === "manual") return { cls: "badge-info", text: "已配置密钥" };
  if (a.loginState === "likely-ready") return { cls: "badge-ok", text: "已就绪" };
  if (a.loginState === "needs-login") return { cls: "badge-warn", text: "需终端登录" };
  if (a.kind === "codex") return { cls: "badge-warn", text: "缺少沙箱组件" };
  return { cls: "badge-warn", text: "状态待确认" };
}

function seatStatusInfo(s) {
  const map = {
    running: { dot: "dot-ok", text: "运行中" },
    starting: { dot: "dot-warn", text: "启动中" },
    crashed: { dot: "dot-err", text: "异常退出" },
    stopped: { dot: "dot-muted", text: "已停止" },
    revoked: { dot: "dot-err", text: "已吊销" }
  };
  s = typeof s === "string" ? cleanUiText(s, 32) : "状态待确认";
  if (!s) s = "状态待确认";
  return (typeof s === "string" && Object.prototype.hasOwnProperty.call(map, s) && map[s]) || { dot: "dot-warn", text: String(s) };
}

function showHandoffBanner(seat) {
  if (!seat || typeof seat.roomId !== "string" || !seat.roomId || UNSAFE_UI_CHARS_RE.test(seat.roomId)) return;
  const banner = $("handoff-banner");
  const textEl = $("handoff-text");
  const linkEl = $("handoff-link");
  const safeName = cleanUiText(seat.roomName, 80);
  const roomLabel = safeName ? ("已将席位加入房间「" + safeName + "」") : "已将席位加入房间";
  textEl.textContent = roomLabel;
  const safeOrigin = safeHttpOrigin(hubOrigin);
  if (safeOrigin) {
    linkEl.href = safeOrigin + "/rooms/" + encodeURIComponent(seat.roomId);
    linkEl.rel = "noopener noreferrer";
    linkEl.style.display = "";
  } else {
    linkEl.style.display = "none";
  }
  banner.style.display = "flex";
}

function syncKindFields(kind) {
  $("m-openai").style.display = kind === "openai-compatible" ? "grid" : "none";
  $("m-webhook").style.display = kind === "webhook" ? "block" : "none";
}

function syncAddButtonLabel() {
  const targetRoom = $("m-room").value;
  $("m-add").textContent = targetRoom ? "保存并一键加入房间" : "保存 Agent";
}

`;
