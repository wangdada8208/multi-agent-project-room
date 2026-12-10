export const HELPER_PAGE_SCRIPT_ACTIONS = `async function doPair(code) {
  if (!code) return;
  $("pair-msg").textContent = "正在配对…";
  try {
    const labelEl = document.getElementById("pair-device-label");
    const deviceLabel = labelEl && labelEl.value.trim() ? labelEl.value.trim() : undefined;
    const result = await j("POST", "/api/pair", deviceLabel ? { code, device_label: deviceLabel } : { code });
    setLocalCapability(result.capability);
    $("pair-msg").textContent = "";
    hideNoticeBanner();
    await refreshStatus();
    await refreshRooms();
    await refreshAgents();
    await refreshSeats();
    await refreshAgentIntegrations();
    if (pendingTicket) {
      const ticketToJoin = pendingTicket;
      pendingTicket = null;
      await joinTicket(ticketToJoin.ticket, ticketToJoin.agent);
    }
    if (pendingPresetId) {
      const presetToApply = pendingPresetId;
      pendingPresetId = "";
      applyPresetFromHash(presetToApply);
    }
  } catch (e) {
    $("pair-msg").textContent = "配对失败：" + e.message;
  }
}

async function joinTicket(ticket, agentKey) {
  try {
    const seat = await j("POST", "/api/seats", { via: "ticket", ticket, agent_key: agentKey });
    await refreshSeats();
    showHandoffBanner(seat);
  } catch (e) {
    showNoticeBanner("err", "加入房间失败：" + e.message);
  }
}

function readAndScrubHash() {
  const h = location.hash || "";
  if (h.length <= 1) return null;
  const params = new URLSearchParams(h.slice(1));
  history.replaceState({}, "", location.pathname + location.search);
  return {
    pairCode: params.get("pair") || "",
    bootstrap: params.get("local") || "",
    ticket: params.get("ticket") || "",
    agent: params.get("agent") || "",
    preset: params.get("preset") || "",
    room: params.get("room") || ""
  };
}

renderPresetPills();
applyPreset("grok", false);

$("pair-btn").onclick = () => doPair($("pair-code").value.trim());
$("unpair-btn").onclick = async () => {
  if (!confirm("取消这台电脑的配对，并停止和移除它的全部房间席位？")) return;
  $("unpair-btn").disabled = true;
  try {
    await j("POST", "/api/unpair");
    setLocalCapability("");
    await refreshStatus();
  } catch (e) {
    showNoticeBanner("err", "取消配对失败：" + e.message);
  } finally {
    $("unpair-btn").disabled = false;
  }
};
$("rescan-btn").onclick = async () => {
  $("rescan-btn").disabled = true;
  try {
    await j("POST", "/api/agents/rescan");
    await refreshAgents();
  } finally {
    $("rescan-btn").disabled = false;
  }
};
$("integrations-refresh-btn").onclick = async () => {
  $("integrations-refresh-btn").disabled = true;
  try { await refreshAgentIntegrations(); } finally { $("integrations-refresh-btn").disabled = false; }
};
$("m-kind").onchange = (ev) => syncKindFields(ev.target.value);
$("m-room").onchange = () => {
  pendingRoomId = $("m-room").value;
  syncAddButtonLabel();
};
$("copy-snippet-btn").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("webhook-code").textContent || "");
    $("copy-snippet-btn").textContent = "已复制代码";
    setTimeout(() => { $("copy-snippet-btn").textContent = "复制桥接代码"; }, 1800);
  } catch (e) {}
};
$("m-add").onclick = async () => {
  const kind = $("m-kind").value;
  const targetRoomId = $("m-room").value;
  const body = { kind, displayName: $("m-name").value.trim() };
  if (kind === "openai-compatible") {
    body.baseUrl = $("m-base").value.trim();
    body.model = $("m-model").value.trim();
    body.apiKey = $("m-apikey").value.trim();
  } else {
    body.url = $("m-url").value.trim();
    body.secret = $("m-secret").value.trim();
  }
  $("m-add").disabled = true;
  $("m-msg").textContent = "正在保存…";
  try {
    const created = await j("POST", "/api/agents/manual", body);
    await refreshAgents();
    if (targetRoomId) {
      $("m-msg").textContent = "已保存，正在加入房间…";
      const seat = await j("POST", "/api/seats", { via: "local", room_id: targetRoomId, agent_key: created.key });
      await refreshSeats();
      showHandoffBanner(seat);
      $("m-msg").textContent = "已保存并加入房间";
    } else {
      $("m-msg").textContent = "已保存到本机可用列表";
    }
    if (kind === "openai-compatible" && body.apiKey !== "ollama") $("m-apikey").value = "";
    if (kind === "webhook") $("m-secret").value = "";
  } catch (e) {
    $("m-msg").textContent = "操作失败：" + e.message;
  } finally {
    $("m-add").disabled = false;
  }
};

(async () => {
  const hashIntent = readAndScrubHash();
  if (hashIntent && hashIntent.room) {
    pendingRoomId = hashIntent.room;
  }
  if (hashIntent && hashIntent.preset) {
    pendingPresetId = hashIntent.preset;
  }
  if (hashIntent && hashIntent.ticket && hashIntent.agent) {
    pendingTicket = { ticket: hashIntent.ticket, agent: hashIntent.agent };
  }
  try {
    if (hashIntent && hashIntent.bootstrap) {
      const result = await j("POST", "/api/local-session", { bootstrap: hashIntent.bootstrap });
      setLocalCapability(result.capability);
    }
    await refreshStatus();
    if (!paired) void refreshPairingGuide();
    if (!paired && hashIntent && hashIntent.pairCode) {
      await doPair(hashIntent.pairCode);
    } else if (paired) {
      await refreshRooms();
      await refreshAgents();
      await refreshSeats();
      await refreshAgentIntegrations();
    }
    if (paired) {
      if (pendingTicket) {
        const ticketToJoin = pendingTicket;
        pendingTicket = null;
        await joinTicket(ticketToJoin.ticket, ticketToJoin.agent);
      }
      if (pendingPresetId) {
        const presetToApply = pendingPresetId;
        pendingPresetId = "";
        applyPresetFromHash(presetToApply);
      }
    } else {
      if (pendingPresetId) {
        applyPreset(pendingPresetId, false);
      }
      if (pendingTicket) {
        showNoticeBanner("info", "请先完成配对，配对后将自动把所选智能体带入房间");
      } else if (pendingPresetId) {
        const matched = PRESETS.find((item) => item.id === pendingPresetId) || PRESETS[0];
        showNoticeBanner("info", "已选中「" + matched.label + "」预设 — 填入密钥并点击保存即可接入");
      }
    }
  } catch (e) {
    $("status-dot").className = "dot dot-err";
    $("status-text").textContent = "本机助手异常：" + e.message;
  }
  setInterval(async () => {
    try {
      if (paired) { await refreshSeats(); await refreshAgentIntegrations(); }
    } catch (e) {}
  }, 5000);
})();
</script>
</body>
</html>
`;
