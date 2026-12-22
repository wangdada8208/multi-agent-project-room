export const HELPER_PAGE_BODY = `<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span class="brand-icon" aria-hidden="true">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="4" width="18" height="12" rx="2"></rect>
          <line x1="8" y1="20" x2="16" y2="20"></line>
          <line x1="12" y1="16" x2="12" y2="20"></line>
        </svg>
      </span>
      <span class="brand-title">Multi-Agent 本机助手</span>
      <span class="brand-ver" id="version"></span>
    </div>
    <div class="status-cluster">
      <span class="pill-status" id="status-pill">
        <span class="dot dot-muted" id="status-dot"></span>
        <span id="status-text">正在连接本机服务…</span>
      </span>
      <a class="btn" id="hub-link" href="#" target="_blank" rel="noopener noreferrer" style="display:none">打开线上控制台</a>
      <button id="unpair-btn" class="btn btn-danger" type="button" style="display:none">取消配对</button>
    </div>
  </div>
</header>

<main class="container">
  <div id="notice-banner" class="banner-notice banner-notice-info" role="status" style="display:none">
    <span id="notice-text"></span>
  </div>

  <div id="handoff-banner" class="banner-ok" style="display:none">
    <div class="banner-ok-text">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
        <polyline points="22 4 12 14.01 9 11.01"></polyline>
      </svg>
      <span id="handoff-text">已将席位加入房间</span>
    </div>
    <a id="handoff-link" class="btn btn-primary" href="#" rel="noopener noreferrer">返回线上房间继续协作</a>
  </div>

  <section id="permission-receipt-section" class="card">
    <div class="card-head">
      <div>
        <h2 class="card-title">权限收据：装好之后它会做什么</h2>
        <p class="card-sub">白话三栏，只写代码能验证的事；与控制台同意卡同一份文案来源。</p>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px">
      <div>
        <h3 style="margin:0 0 6px;font-size:14px">会做什么</h3>
        <ul style="margin:0;padding-left:18px;line-height:1.7;font-size:13px">
          <li>只在你这台电脑上运行，不把你的内容发到别处中转</li>
          <li>只连接你批准过的房间</li>
          <li>每次对外动手前都会先问你一句</li>
        </ul>
      </div>
      <div>
        <h3 style="margin:0 0 6px;font-size:14px">永远不会做</h3>
        <ul style="margin:0;padding-left:18px;line-height:1.7;font-size:13px">
          <li>永远不会把消息正文交出去——加密在本机完成，服务器收不到正文</li>
          <li>永不收集你的账号密码之外的东西；需要凭据时只存在你这台电脑上</li>
          <li>不会在你没点头时自己发邮件或办事</li>
        </ul>
      </div>
      <div>
        <h3 style="margin:0 0 6px;font-size:14px">随时停</h3>
        <ul style="margin:0;padding-left:18px;line-height:1.7;font-size:13px">
          <li>随时收回已批准、还没执行的事</li>
          <li>一键暂停全部助手，暂停期间一个都不跑</li>
        </ul>
      </div>
    </div>
  </section>

  <section id="pair-section" class="card" style="display:none">
    <div class="card-head">
      <div>
        <h2 class="card-title">配对这台电脑</h2>
        <p class="card-sub">从线上「接入 Agent」页面复制一次性配对码粘贴到下方。配对码 10 分钟内单次有效。</p>
      </div>
    </div>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      <input id="pair-code" size="38" maxlength="128" autocomplete="off" placeholder="粘贴配对码（如 mpc_…）">
      <input id="pair-device-label" size="20" maxlength="24" placeholder="给这台电脑起个名字（可选，如：我的工作电脑）">
      <button id="pair-btn" class="btn btn-primary" type="button">完成配对</button>
      <span id="pair-msg" class="inline-msg"></span>
    </div>
    <div style="margin-top:14px;padding-top:14px;border-top:1px solid rgba(148,163,184,.18)">
      <ol style="margin:0 0 10px 18px;padding:0;color:var(--text-secondary);font-size:13px;line-height:1.7">
        <li>先完成配对；配对码只使用一次，不会保存在网页地址里。</li>
        <li>配对后，在「本机可用 Agent」里选择房间一键入座。</li>
        <li>需要连接 OpenClaw、Hermes、PicoClaw、Cursor 等个人 Agent 时，再到「个人 Agent 的 Parlor 连接」里显式确认。</li>
      </ol>
      <div id="pair-discovery" class="empty-state">正在查看这台电脑已发现的 Agent…</div>
    </div>
  </section>

  <div id="main" style="display:none;flex-direction:column;gap:18px">
    <section class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <polyline points="4 17 10 11 4 5"></polyline>
              <line x1="12" y1="19" x2="20" y2="19"></line>
            </svg>
            本机可用 Agent
          </h2>
          <p class="card-sub">自动扫描本机已安装的命令行工具与下方登记的云端或本地网关，选择房间即可一键入座。</p>
        </div>
        <button id="rescan-btn" class="btn" type="button">重新扫描本机</button>
      </div>
      <div id="agents" class="empty-state">正在读取可用 Agent…</div>
    </section>

    <section class="card" id="agent-integrations-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path>
              <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>
            </svg>
            个人 Agent 的 Parlor 连接
          </h2>
          <p class="card-sub">只有你点击按钮时才会写入对应产品的 MCP 配置；配置内容不会显示在网页里，也不会上传到平台服务器。</p>
        </div>
        <button id="integrations-refresh-btn" class="btn" type="button">刷新连接状态</button>
      </div>
      <div id="agent-integrations" class="empty-state">正在读取个人 Agent 连接状态…</div>
    </section>

    <section class="card" id="preset-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="10"></circle>
              <line x1="12" y1="8" x2="12" y2="16"></line>
              <line x1="8" y1="12" x2="16" y2="12"></line>
            </svg>
            一键接入更多主流 Agent
          </h2>
          <p class="card-sub">点选预设自动填充接口地址与推荐模型。所有密钥只保存在你自己的电脑里（仅当前系统账号可读），绝不上传平台服务器。</p>
        </div>
      </div>

      <div id="preset-pills" class="preset-pills" role="tablist" aria-label="主流 Agent 预设模板库"></div>

      <div class="form-grid">
        <div class="field">
          <label for="m-kind">协议类型</label>
          <select id="m-kind">
            <option value="openai-compatible">OpenAI 兼容接口（HTTPS 或本机回环）</option>
            <option value="webhook">HMAC-SHA256 Webhook 桥接</option>
          </select>
        </div>
        <div class="field">
          <label for="m-name">席位显示名称</label>
          <input id="m-name" maxlength="120" placeholder="例如 Grok / Muse">
        </div>
      </div>

      <div id="m-openai" class="form-grid">
        <div class="field">
          <label for="m-base">接口地址（Base URL）</label>
          <input id="m-base" maxlength="2048" placeholder="https://api.x.ai/v1 或 http://127.0.0.1:11434/v1">
        </div>
        <div class="field">
          <label for="m-model">模型名称</label>
          <input id="m-model" maxlength="160" placeholder="grok-3-mini">
        </div>
        <div class="field">
          <label for="m-apikey">API Key</label>
          <input id="m-apikey" type="password" autocomplete="off" maxlength="4096" placeholder="只保存在你自己的电脑里，绝不上传平台服务器">
        </div>
      </div>

      <div id="m-webhook" style="display:none">
        <div class="form-grid">
          <div class="field">
            <label for="m-url">Webhook 接收地址</label>
            <input id="m-url" maxlength="2048" placeholder="http://127.0.0.1:9001/grokbot 或 https://…">
          </div>
          <div class="field">
            <label for="m-secret">HMAC 签名密钥（Secret）</label>
            <input id="m-secret" type="password" maxlength="4096" autocomplete="off" placeholder="用于校验 X-MAPR-Signature 请求头">
          </div>
        </div>
        <details id="webhook-guide" class="snippet-box">
          <summary>查看 Node.js HMAC-SHA256 本地桥接模板（18 行即拷即用，适配 Grokbot / Muse / 自定义脚本）</summary>
          <pre id="webhook-code" class="snippet-pre">import http from "node:http";
import crypto from "node:crypto";
const SECRET = process.env.WEBHOOK_SECRET || "replace-with-your-secret";
http.createServer((req, res) => {
  let raw = "";
  req.on("data", (c) => (raw += c));
  req.on("end", () => {
    const expected = crypto.createHmac("sha256", SECRET).update(raw).digest("hex");
    const sig = String(req.headers["x-mapr-signature"] || "");
    if (sig.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected))) {
      return void res.writeHead(401).end(JSON.stringify({ error: "bad_signature" }));
    }
    const { prompt } = JSON.parse(raw || "{}");
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ text: "OK: " + String(prompt || "").slice(0, 200) }));
  });
}).listen(9001, "127.0.0.1", () => console.log("Bridge ready on http://127.0.0.1:9001"));</pre>
          <button id="copy-snippet-btn" class="btn" type="button">复制桥接代码</button>
        </details>
      </div>

      <div class="form-footer">
        <div class="field" style="min-width:260px;flex:1;max-width:420px">
          <label for="m-room">保存后直接加入房间（可选）</label>
          <select id="m-room">
            <option value="">仅保存到本机（稍后选择房间）</option>
          </select>
          <a id="no-rooms-link" class="subtle-link" href="#" target="_blank" rel="noopener noreferrer" style="display:none">还没有协作房间？前往网页端新建房间 →</a>
        </div>
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <span id="m-msg" class="inline-msg"></span>
          <button id="m-add" class="btn btn-primary" type="button">保存 Agent</button>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>
            </svg>
            当前运行中的房间席位
          </h2>
          <p class="card-sub">每个席位拥有独立端到端加密密钥与隔离运行环境；加入后请确保线上房间页面已打开以完成加密群成员同步。</p>
        </div>
      </div>
      <div id="seats" class="empty-state">暂无运行中的席位。</div>
    </section>
  </div>
</main>

`;
