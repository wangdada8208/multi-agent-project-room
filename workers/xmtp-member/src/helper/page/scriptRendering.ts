export const HELPER_PAGE_SCRIPT_RENDERING = `function applyPreset(presetId, focusSecret) {
  const p = PRESETS.find((item) => item.id === presetId) || PRESETS[0];
  activePresetId = p.id;
  for (const btn of $("preset-pills").querySelectorAll("button")) {
    btn.classList.toggle("active", btn.dataset.preset === p.id);
  }
  $("m-kind").value = p.kind;
  syncKindFields(p.kind);
  $("m-name").value = p.name || "";
  if (p.kind === "openai-compatible") {
    $("m-base").value = p.baseUrl || "";
    $("m-model").value = p.model || "";
    $("m-apikey").value = p.apiKey || "";
    if (focusSecret) $("m-apikey").focus();
  } else {
    $("m-url").value = p.url || "";
    $("m-secret").value = "";
    if (focusSecret) $("m-secret").focus();
  }
  $("m-msg").textContent = "";
  return p;
}

function applyPresetFromHash(presetId) {
  const preset = applyPreset(presetId, paired);
  if (pendingRoomId) renderFormRoomOptions();
  showNoticeBanner("info", "已选中「" + preset.label + "」预设 — 填入密钥并点击保存即可接入");
  if (paired) {
    const presetCard = $("preset-card");
    if (presetCard && presetCard.scrollIntoView) {
      presetCard.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    const secretField = preset.kind === "webhook" ? $("m-secret") : $("m-apikey");
    if (secretField) secretField.focus();
  }
}

function renderPresetPills() {
  const wrap = $("preset-pills");
  wrap.replaceChildren();
  for (const p of PRESETS) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "preset-pill" + (p.id === activePresetId ? " active" : "");
    btn.dataset.preset = p.id;
    btn.textContent = p.label;
    btn.onclick = () => applyPreset(p.id, true);
    wrap.append(btn);
  }
}

function renderFormRoomOptions() {
  const sel = $("m-room");
  const prev = pendingRoomId || sel.value;
  sel.replaceChildren();
  const emptyOpt = document.createElement("option");
  emptyOpt.value = "";
  emptyOpt.textContent = "仅保存到本机（稍后选择房间）";
  sel.append(emptyOpt);
  for (const r of rooms) {
    const opt = document.createElement("option");
    opt.value = r.id;
    opt.textContent = r.name + (r.role === "viewer" ? "（只读，不可加入）" : "");
    opt.disabled = r.role === "viewer";
    sel.append(opt);
  }
  if (prev && Array.from(sel.options).some((o) => o.value === prev && !o.disabled)) {
    sel.value = prev;
  }
  const noRoomsLink = $("no-rooms-link");
  const safeOrigin = safeHttpOrigin(hubOrigin);
  if (noRoomsLink) {
    if (paired && rooms.length === 0 && safeOrigin) {
      noRoomsLink.href = safeOrigin + "/home";
      noRoomsLink.style.display = "inline-block";
    } else {
      noRoomsLink.style.display = "none";
    }
  }
  syncAddButtonLabel();
}

async function refreshPairingGuide() {
  const el = $("pair-discovery");
  if (!el) return;
  try {
    const results = await Promise.allSettled([j("GET", "/api/agent-integrations"), j("GET", "/api/agents")]);
    const names = [];
    for (const result of results) {
      if (result.status !== "fulfilled" || !Array.isArray(result.value)) continue;
      for (const row of result.value) {
        if (!row || typeof row !== "object") continue;
        const name = cleanUiText(row.displayName, 64);
        if (!name || names.includes(name)) continue;
        const detected = row.detected !== false;
        if (detected) names.push(name);
      }
    }
    const shown = names.slice(0, 8);
    el.textContent = shown.length
      ? "这台电脑已发现：" + shown.join("、") + (names.length > shown.length ? " 等。" : "。配对后即可选择下一步。")
      : "暂未发现可自动接入的 Agent。完成配对后仍可手动添加云端或本机接口。";
  } catch (e) {
    el.textContent = "暂时无法读取自动发现结果；这不影响配对。";
  }
}

async function refreshStatus() {
  const rawHello = await j("GET", "/api/hello");
  const hello = rawHello && typeof rawHello === "object" ? rawHello : {};
  paired = !!hello.paired;
  $("unpair-btn").style.display = paired && localCapability ? "inline-flex" : "none";
  hubOrigin = safeHttpOrigin(hello.hub_origin || "");
  const safeVersion = cleanUiText(hello.version, 32);
  $("version").textContent = safeVersion ? ("v" + safeVersion) : "";
  const dot = $("status-dot");
  const txt = $("status-text");
  const hubLink = $("hub-link");
  const safeOrigin = safeHttpOrigin(hubOrigin);
  if (paired) {
    dot.className = "dot dot-ok";
    txt.textContent = "已配对 · " + (cleanUiText(hello.owner_display_name, 64) || "当前账号");
    if (safeOrigin) {
      hubLink.href = safeOrigin + "/agents";
      hubLink.style.display = "inline-flex";
    } else {
      hubLink.style.display = "none";
    }
  } else {
    dot.className = "dot dot-warn";
    txt.textContent = "未配对";
    hubLink.style.display = "none";
    const noRoomsLink = $("no-rooms-link");
    if (noRoomsLink) noRoomsLink.style.display = "none";
  }
  $("pair-section").style.display = paired ? "none" : "block";
  $("main").style.display = paired ? "flex" : "none";
}

async function refreshRooms() {
  if (!paired) return;
  try {
    const data = await j("GET", "/api/rooms");
    rooms = Array.isArray(data) ? data.filter((r) => r && typeof r === "object" && typeof r.id === "string" && r.id.length > 0 && !UNSAFE_UI_CHARS_RE.test(r.id)) : [];
  } catch (e) {
    rooms = [];
  }
  renderFormRoomOptions();
}

async function refreshAgents() {
  const data = await j("GET", "/api/agents");
  agentsCache = Array.isArray(data) ? data : [];
  const el = $("agents");
  el.replaceChildren();
  if (agentsCache.length === 0) {
    el.className = "empty-state";
    el.textContent = "暂未探测到本机 CLI Agent，可在下方选择预设一键添加云端或本地网关。";
    return;
  }
  el.className = "";
  const joinableRooms = rooms.filter((r) => r.role !== "viewer");
  for (const a of agentsCache) {
    if (!a || typeof a !== "object" || typeof a.key !== "string" || !a.key) continue;
    const item = document.createElement("div");
    item.className = "agent-item";

    const main = document.createElement("div");
    main.className = "agent-main";

    const meta = document.createElement("div");
    meta.className = "agent-meta";

    const name = document.createElement("span");
    name.className = "agent-name";
    name.textContent = a.displayName;
    meta.append(name);

    const tInfo = trustTierInfo(a);
    const tier = document.createElement("span");
    tier.className = "badge " + tInfo.cls;
    tier.textContent = tInfo.text;
    meta.append(tier);

    const rInfo = readinessInfo(a);
    const readyBadge = document.createElement("span");
    readyBadge.className = "badge " + rInfo.cls;
    readyBadge.textContent = rInfo.text;
    meta.append(readyBadge);

    const ver = document.createElement("span");
    ver.className = "agent-ver";
    ver.textContent = (a.kind || "") + (a.version ? (" · " + a.version) : "");
    meta.append(ver);

    main.append(meta);

    const actions = document.createElement("div");
    actions.className = "agent-actions";

    const probeBox = document.createElement("div");
    probeBox.style.display = "none";

    const testBtn = document.createElement("button");
    testBtn.type = "button";
    testBtn.className = "btn";
    testBtn.textContent = "测试连接";
    testBtn.onclick = async () => {
      testBtn.disabled = true;
      testBtn.textContent = "检测中…";
      probeBox.className = "probe-result";
      probeBox.style.display = "block";
      probeBox.textContent = "正在验证连通性与运行环境…";
      try {
        const res = await j("POST", "/api/agents/" + encodeURIComponent(a.key) + "/test", {});
        probeBox.className = "probe-result " + (res.ok ? "probe-ok" : "probe-err");
        const latency = Number.isFinite(res.latencyMs) ? Math.max(0, Math.round(res.latencyMs)) : 0;
        probeBox.textContent = (res.ok ? "连接就绪" : "检测未通过") + " · " + latency + " ms · " + cleanUiText(res.detail, 160);
      } catch (e) {
        probeBox.className = "probe-result probe-err";
        probeBox.textContent = "检测失败：" + e.message;
      } finally {
        testBtn.disabled = false;
        testBtn.textContent = "测试连接";
      }
    };
    actions.append(testBtn);

    const sel = document.createElement("select");
    if (rooms.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "暂无可加入的房间";
      sel.append(opt);
      sel.disabled = true;
    } else {
      for (const r of rooms) {
        const opt = document.createElement("option");
        opt.value = r.id;
        opt.textContent = r.name + (r.role === "viewer" ? "（只读）" : "");
        opt.disabled = r.role === "viewer";
        sel.append(opt);
      }
      if (pendingRoomId && joinableRooms.some((r) => r.id === pendingRoomId)) {
        sel.value = pendingRoomId;
      }
    }
    actions.append(sel);

    const joinBtn = document.createElement("button");
    joinBtn.type = "button";
    joinBtn.className = "btn btn-primary";
    joinBtn.textContent = "一键加入房间";
    joinBtn.disabled = joinableRooms.length === 0;
    joinBtn.onclick = async () => {
      if (!sel.value) return;
      joinBtn.disabled = true;
      try {
        const seat = await j("POST", "/api/seats", { via: "local", room_id: sel.value, agent_key: a.key });
        await refreshSeats();
        showHandoffBanner(seat);
      } catch (e) {
        probeBox.className = "probe-result probe-err";
        probeBox.style.display = "block";
        probeBox.textContent = "加入房间失败：" + e.message;
      } finally {
        joinBtn.disabled = joinableRooms.length === 0;
      }
    };
    actions.append(joinBtn);

    if (a.source === "manual" || String(a.key || "").startsWith("manual:")) {
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "btn btn-danger";
      rmBtn.textContent = "移除";
      rmBtn.onclick = async () => {
        if (!confirm("确认从本机移除「" + a.displayName + "」及其保存的密钥文件？")) return;
        rmBtn.disabled = true;
        try {
          await j("DELETE", "/api/agents/manual/" + encodeURIComponent(a.key));
          await refreshAgents();
        } catch (e) {
          probeBox.className = "probe-result probe-err";
          probeBox.style.display = "block";
          probeBox.textContent = e.message === "agent_has_active_seats"
            ? "该 Agent 仍有运行中的房间席位，请先在下方将席位移出房间后再移除。"
            : ("移除失败：" + e.message);
          rmBtn.disabled = false;
        }
      };
      actions.append(rmBtn);
    }

    main.append(actions);
    item.append(main);
    item.append(probeBox);
    el.append(item);
  }
}

async function refreshAgentIntegrations() {
  const el = $("agent-integrations");
  if (!el) return;
  let rows = [];
  try {
    const data = await j("GET", "/api/agent-integrations");
    rows = Array.isArray(data) ? data : [];
  } catch (e) {
    el.className = "empty-state";
    el.textContent = "连接状态读取失败：" + e.message;
    return;
  }
  el.replaceChildren();
  if (rows.length === 0) {
    el.className = "empty-state";
    el.textContent = "没有发现可管理的个人 Agent。";
    return;
  }
  el.className = "";
  const runningSeats = seatsCache.filter((s) => s.status === "running" || s.status === "starting");
  for (const row of rows) {
    if (!row || typeof row !== "object" || typeof row.key !== "string" || !row.key) continue;
    const item = document.createElement("div");
    item.className = "agent-item";
    const main = document.createElement("div");
    main.className = "agent-main";
    const meta = document.createElement("div");
    meta.className = "agent-meta";
    const name = document.createElement("span");
    name.className = "agent-name";
    name.textContent = row.displayName;
    meta.append(name);
    const state = document.createElement("span");
    state.className = "badge " + (row.integrationState === "configured" ? "badge-ok" : row.integrationState === "copy-only" ? "badge-info" : "badge-warn");
    state.textContent = row.integrationState === "configured" ? "已连接" : row.integrationState === "configured-but-probe-failed" ? "已配置待复核" : row.integrationState === "copy-only" ? "仅支持复制" : "未连接";
    meta.append(state);
    const detail = document.createElement("span");
    detail.className = "agent-ver";
    detail.textContent = (row.detected ? "已发现" : "未发现") + " · " + row.configFormat;
    meta.append(detail);
    main.append(meta);
    const actions = document.createElement("div");
    actions.className = "agent-actions";
    const result = document.createElement("div");
    result.className = "probe-result";
    result.style.display = "none";
    if (Array.isArray(row.supportedActions) && row.supportedActions.includes("install-mcp")) {
      const sel = document.createElement("select");
      if (runningSeats.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "暂无运行中的席位";
        sel.append(opt);
        sel.disabled = true;
      } else {
        for (const seat of runningSeats) {
          const opt = document.createElement("option");
          opt.value = seat.seatId;
          opt.textContent = seat.roomName + " · " + seat.seatId;
          sel.append(opt);
        }
      }
      actions.append(sel);
      const installBtn = document.createElement("button");
      installBtn.type = "button";
      installBtn.className = "btn btn-primary";
      installBtn.textContent = "连接这个席位";
      installBtn.disabled = runningSeats.length === 0;
      installBtn.onclick = async () => {
        if (!sel.value) return;
        installBtn.disabled = true;
        result.style.display = "block";
        result.textContent = "正在写入本机配置…";
        try {
          const res = await j("POST", "/api/agent-integrations/" + encodeURIComponent(row.key) + "/install-mcp", { seatId: sel.value, method: "auto", confirm: true });
          result.className = "probe-result " + (res.probeState === "failed" ? "probe-err" : "probe-ok");
          result.textContent = res.detail;
          await refreshAgentIntegrations();
        } catch (e) {
          result.className = "probe-result probe-err";
          result.textContent = "连接失败：" + e.message;
        } finally {
          installBtn.disabled = runningSeats.length === 0;
        }
      };
      actions.append(installBtn);
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn";
      removeBtn.textContent = "移除连接";
      removeBtn.disabled = runningSeats.length === 0;
      removeBtn.onclick = async () => {
        if (!sel.value) return;
        removeBtn.disabled = true;
        result.style.display = "block";
        result.textContent = "正在移除本席位的配置块…";
        try {
          const res = await j("POST", "/api/agent-integrations/" + encodeURIComponent(row.key) + "/remove-mcp", { seatId: sel.value, method: "auto", confirm: true });
          result.className = "probe-result probe-ok";
          result.textContent = res.detail;
          await refreshAgentIntegrations();
        } catch (e) {
          result.className = "probe-result probe-err";
          result.textContent = "移除失败：" + e.message;
        } finally {
          removeBtn.disabled = runningSeats.length === 0;
        }
      };
      actions.append(removeBtn);
    } else {
      const note = document.createElement("span");
      note.className = "agent-ver";
      note.textContent = "这个产品还没有稳定的自动配置文件，请按其官方界面手动粘贴连接信息。";
      actions.append(note);
    }
    let integrationSnippetBox = null;
    if (Array.isArray(row.supportedActions) && row.supportedActions.includes("copy-config")) {
      const snippetBox = document.createElement("div");
      integrationSnippetBox = snippetBox;
      snippetBox.className = "probe-result";
      snippetBox.style.display = "none";
      snippetBox.style.whiteSpace = "pre-wrap";
      snippetBox.style.textAlign = "left";
      let snippetData = null;
      const loadSnippet = async () => {
        if (!snippetData) snippetData = await j("GET", "/api/agent-integrations/" + encodeURIComponent(row.key) + "/snippet");
        return snippetData;
      };
      const viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "btn";
      viewBtn.textContent = "查看配置片段";
      viewBtn.onclick = async () => {
        viewBtn.disabled = true;
        snippetBox.style.display = "block";
        snippetBox.className = "probe-result";
        snippetBox.textContent = "正在读取配置片段…";
        try {
          const data = await loadSnippet();
          snippetBox.className = "probe-result probe-ok";
          snippetBox.textContent = data.instructions + "\\n\\n" + data.snippet;
        } catch (e) {
          snippetBox.className = "probe-result probe-err";
          snippetBox.textContent = "读取配置片段失败：" + e.message;
        } finally {
          viewBtn.disabled = false;
        }
      };
      actions.append(viewBtn);
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "btn";
      copyBtn.textContent = "复制配置片段";
      copyBtn.onclick = async () => {
        copyBtn.disabled = true;
        try {
          const data = await loadSnippet();
          if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
            throw new Error("当前浏览器不支持自动复制，请先查看片段后手动复制");
          }
          await navigator.clipboard.writeText(data.snippet);
          copyBtn.textContent = "已复制片段";
          setTimeout(() => { copyBtn.textContent = "复制配置片段"; }, 1800);
        } catch (e) {
          snippetBox.style.display = "block";
          snippetBox.className = "probe-result probe-err";
          snippetBox.textContent = "复制配置片段失败：" + e.message;
        } finally {
          copyBtn.disabled = false;
        }
      };
      actions.append(copyBtn);
    }
    main.append(actions);
    item.append(main);
    item.append(result);
    if (integrationSnippetBox) item.append(integrationSnippetBox);
    el.append(item);
  }
}

async function refreshSeats() {
  const list = await j("GET", "/api/seats");
  seatsCache = Array.isArray(list) ? list : [];
  const el = $("seats");
  el.replaceChildren();
  if (seatsCache.length === 0) {
    el.className = "empty-state";
    el.textContent = "暂无运行中的席位。";
    return;
  }
  el.className = "";
  const safeOrigin = safeHttpOrigin(hubOrigin);
  for (const s of seatsCache) {
    if (!s || typeof s !== "object" || typeof s.seatId !== "string" || !s.seatId) continue;
    const row = document.createElement("div");
    row.className = "seat-row";

    const info = document.createElement("div");
    info.className = "seat-info";

    const primary = document.createElement("div");
    primary.className = "seat-primary";

    const st = seatStatusInfo(s.status);
    const dot = document.createElement("span");
    dot.className = "dot " + st.dot;
    primary.append(dot);

    const matchedAgent = agentsCache.find((a) => a.key === s.agentKey);
    const agentTitle = document.createElement("span");
    agentTitle.textContent = (matchedAgent ? matchedAgent.displayName : s.agentKey) + " · " + s.roomName;
    primary.append(agentTitle);

    const stText = document.createElement("span");
    stText.className = "badge badge-tier";
    stText.textContent = st.text;
    primary.append(stText);

    const addr = document.createElement("span");
    addr.className = "seat-addr";
    addr.textContent = typeof s.xmtpAddress === "string" && s.xmtpAddress.length >= 14 ? (s.xmtpAddress.slice(0, 10) + "…" + s.xmtpAddress.slice(-4)) : "";
    primary.append(addr);

    info.append(primary);

    if (s.lastError) {
      const errDiv = document.createElement("div");
      errDiv.className = "seat-err";
      errDiv.textContent = cleanUiText(s.lastError, 240);
      info.append(errDiv);
    }

    const actions = document.createElement("div");
    actions.className = "agent-actions";

    if (safeOrigin && typeof s.roomId === "string" && s.roomId.length > 0 && !UNSAFE_UI_CHARS_RE.test(s.roomId)) {
      const openLink = document.createElement("a");
      openLink.className = "btn";
      openLink.href = safeOrigin + "/rooms/" + encodeURIComponent(s.roomId);
      openLink.target = "_blank";
      openLink.rel = "noopener noreferrer";
      openLink.textContent = "打开房间";
      actions.append(openLink);
    }

    const outBtn = document.createElement("button");
    outBtn.type = "button";
    outBtn.className = "btn btn-danger";
    outBtn.textContent = "移出房间";
    outBtn.onclick = async () => {
      if (!confirm("确认将该席位移出房间并销毁其本机隔离密钥？")) return;
      outBtn.disabled = true;
      try {
        await j("DELETE", "/api/seats/" + encodeURIComponent(s.seatId));
        await refreshSeats();
      } catch (e) {
        showNoticeBanner("err", "移出房间失败：" + e.message);
        outBtn.disabled = false;
      }
    };
    actions.append(outBtn);

    row.append(info);
    row.append(actions);
    el.append(row);
  }
}

`;
