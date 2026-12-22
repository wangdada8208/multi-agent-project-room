export const HELPER_PAGE_HEAD = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Multi-Agent 本机助手</title>
<style>
:root {
  --bg-canvas: #f5f5f7;
  --bg-card: #ffffff;
  --bg-subtle: #fbfbfd;
  --text-primary: #1d1d1f;
  --text-secondary: #6e6e73;
  --text-muted: #86868b;
  --accent: #0071e3;
  --accent-hover: #0077ed;
  --accent-soft: rgba(0, 113, 227, 0.09);
  --border: rgba(0, 0, 0, 0.08);
  --border-strong: rgba(0, 0, 0, 0.14);
  --shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
  --ok-bg: #eaf8ee;
  --ok-text: #166534;
  --ok-border: rgba(22, 101, 52, 0.18);
  --warn-bg: #fff8e6;
  --warn-text: #854d0e;
  --err-bg: #fef2f2;
  --err-text: #b91c1c;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "PingFang SC", "Noto Sans SC", system-ui, sans-serif;
  font-size: 14px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(255, 255, 255, 0.84);
  backdrop-filter: saturate(180%) blur(20px);
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  max-width: 980px;
  margin: 0 auto;
  padding: 14px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
.brand-icon {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: var(--accent);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.brand-title {
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--text-primary);
}
.brand-ver {
  font-size: 12px;
  color: var(--text-muted);
  margin-left: 4px;
}
.status-cluster {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.pill-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 500;
  border: 1px solid var(--border);
  background: #ffffff;
  color: var(--text-primary);
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;
}
.dot-ok { background: #1d9a4c; }
.dot-warn { background: #d97706; }
.dot-err { background: #dc2626; }
.dot-muted { background: #9ca3af; }
.container {
  max-width: 980px;
  margin: 24px auto 48px;
  padding: 0 20px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: var(--shadow);
  padding: 22px 24px;
}
.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.card-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
}
.card-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.banner-ok {
  background: var(--ok-bg);
  border: 1px solid var(--ok-border);
  border-radius: 14px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.banner-ok-text {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ok-text);
  font-weight: 500;
}
.banner-notice {
  border-radius: 14px;
  padding: 13px 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13.5px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.banner-notice-info {
  background: #eef5ff;
  border: 1px solid rgba(0, 102, 204, 0.2);
  color: #0066cc;
}
.banner-notice-err {
  background: var(--err-bg);
  border: 1px solid rgba(185, 28, 28, 0.24);
  color: var(--err-text);
}
.subtle-link {
  font-size: 12.5px;
  color: var(--accent);
  text-decoration: none;
  margin-top: 4px;
  display: inline-block;
}
.subtle-link:hover {
  text-decoration: underline;
}
.btn {
  appearance: none;
  border: 1px solid var(--border-strong);
  background: #ffffff;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  padding: 7px 14px;
  border-radius: 980px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  text-decoration: none;
  transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
  white-space: nowrap;
}
.btn:hover:not(:disabled) {
  background: var(--bg-subtle);
  border-color: rgba(0, 0, 0, 0.24);
}
.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.btn:focus-visible, .preset-pill:focus-visible, summary:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.btn-primary {
  background: var(--accent);
  border-color: var(--accent);
  color: #ffffff;
}
.btn-primary:hover:not(:disabled) {
  background: var(--accent-hover);
  border-color: var(--accent-hover);
}
.btn-danger {
  color: var(--err-text);
  border-color: rgba(185, 28, 28, 0.22);
}
.btn-danger:hover:not(:disabled) {
  background: var(--err-bg);
  border-color: rgba(185, 28, 28, 0.36);
}
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.badge-tier {
  background: #f2f2f7;
  color: var(--text-secondary);
}
.badge-tier-local {
  background: #eaf7ee;
  color: #1d7a3c;
}
.badge-tier-cloud {
  background: #eef5ff;
  color: #0066cc;
}
.badge-tier-custom {
  background: #fff6e5;
  color: #a35c00;
}
.badge-ok {
  background: var(--ok-bg);
  color: var(--ok-text);
}
.badge-warn {
  background: var(--warn-bg);
  color: var(--warn-text);
}
.badge-err {
  background: var(--err-bg);
  color: var(--err-text);
}
.badge-info {
  background: var(--accent-soft);
  color: var(--accent);
}
input, select {
  font-family: inherit;
  font-size: 13px;
  color: var(--text-primary);
  background: #ffffff;
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  padding: 8px 11px;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
input:focus, select:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(0, 113, 227, 0.15);
}
.agent-item {
  border-top: 1px solid var(--border);
  padding: 14px 0;
}
.agent-item:first-child {
  border-top: none;
  padding-top: 4px;
}
.agent-item:last-child {
  padding-bottom: 2px;
}
.agent-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.agent-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.agent-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}
.agent-ver {
  font-size: 12px;
  color: var(--text-secondary);
}
.agent-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.probe-result {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  font-size: 12.5px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
.probe-ok {
  background: var(--ok-bg);
  border-color: var(--ok-border);
  color: var(--ok-text);
}
.probe-err {
  background: var(--err-bg);
  border-color: rgba(185, 28, 28, 0.2);
  color: var(--err-text);
}
.preset-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 18px;
}
.preset-pill {
  appearance: none;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  padding: 6px 13px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.15s ease;
}
.preset-pill:hover {
  border-color: var(--border-strong);
  background: #ffffff;
}
.preset-pill.active {
  background: var(--accent);
  border-color: var(--accent);
  color: #ffffff;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.field label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}
.form-footer {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}
.snippet-box {
  margin: 12px 0;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-subtle);
  padding: 10px 14px;
}
.snippet-box summary {
  cursor: pointer;
  font-size: 13px;
  font-weight: 500;
  color: var(--accent);
  user-select: none;
}
.snippet-pre {
  margin: 10px 0 4px;
  padding: 12px;
  border-radius: 8px;
  background: #f5f5f7;
  border: 1px solid var(--border);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.45;
  overflow-x: auto;
  color: var(--text-primary);
}
.seat-row {
  border-top: 1px solid var(--border);
  padding: 13px 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.seat-row:first-child {
  border-top: none;
  padding-top: 4px;
}
.seat-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.seat-primary {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-weight: 500;
}
.seat-addr {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  color: var(--text-muted);
}
.seat-err {
  font-size: 12px;
  color: var(--err-text);
  margin-top: 3px;
  overflow-wrap: anywhere;
}
.empty-state {
  padding: 18px 0 6px;
  color: var(--text-secondary);
  font-size: 13.5px;
}
.inline-msg {
  font-size: 13px;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
</style>
</head>
`;
