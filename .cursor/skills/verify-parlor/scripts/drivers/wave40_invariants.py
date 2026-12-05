import base64
import json
import os
from pathlib import Path
import statistics
import time
import urllib.error
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
password = "wave6b-test-passphrase"
room_info = json.loads((proof / "02-room.json").read_text())
helper_runtime = json.loads((proof / "03-helper-runtime.json").read_text())
room_id = room_info["room_id"]
helper_config_path = Path(helper_runtime["helper_dir"]) / "helper.json"
helper_token = json.loads(helper_config_path.read_text()).get("helperToken", "")
if not helper_token:
    raise RuntimeError("paired helper config has no helper token")


def wait(check, description, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = check()
        except (RuntimeError, TimeoutError) as error:
            message = str(error)
            if "Runtime.evaluate timed out" not in message and "waiting for the daemon" not in message:
                raise
            value = False
        if value:
            return value
        time.sleep(0.25)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,700)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "10", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_exact_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled))"), "exact button " + text, 35)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled).click()")


def open_encryption_details():
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__badge'))"), "encryption badge", 20)
    if not js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-expanded')==='true'"):
        js("document.querySelector('.wb-encryption__badge').click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__popover .wb-privacy__lock-action'))"), "immediate lock inside encryption card", 15)


def click_immediate_lock():
    open_encryption_details()
    js("document.querySelector('.wb-encryption__popover .wb-privacy__lock-action').click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector, 20)


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def http_json(path, method="GET", body=None, token=None):
    req = urllib.request.Request(web + path, method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, data=data, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw or b"null"), raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            payload = json.loads(raw or b"null")
        except Exception:
            payload = None
        return error.code, payload, raw.decode("utf-8", "replace")


def owner_http(path, method="GET", body=None):
    return http_json(path, method, body, owner_token)


def helper_http(path, method="GET", body=None):
    return http_json(path, method, body, helper_token)


def workstream_requests():
    return js("""(()=>performance.getEntriesByType('resource').filter(e=>{try{const u=new URL(e.name,location.href);return /^\\/api\\/v1\\/rooms\\/[^/]+\\/workstreams$/.test(u.pathname)}catch{return false}}).length)()""")


def unlock_now():
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card", 20)
    set_input("#xmtp-unlock-password", password)
    if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
        set_input("#xmtp-unlock-confirm", password)
    click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")


def lock_now():
    click_immediate_lock()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked state", 20)


summary = {"suite": "wave40-ratchet"}

def reload_and_wait():
    """Reload, tolerating the brief CDP window where the execution context is
    destroyed mid-navigation. This never retries a product assertion: it only
    waits for the page load itself to become observable again."""
    cdp("Page.reload", ignoreCache=True)
    deadline = time.monotonic() + 25
    time.sleep(0.4)
    while time.monotonic() < deadline:
        try:
            if js("document.readyState") == "complete":
                return
        except RuntimeError as error:
            if "navigated or closed" not in str(error):
                raise
        time.sleep(0.3)
    raise RuntimeError("page did not reach complete load after reload")


tab = new_tab(web + "/home")
try:
    wait_for_load()
    wait(lambda: body_has("房间"), "home loaded", 30)
    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner auth token missing in browser storage")

    # ---------- Wave 40A: zero first-screen workstream budget in a locked room ----------
    goto_url(web + f"/rooms/{room_id}")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "locked or ready room", 45)
    if not js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        lock_now()
    time.sleep(2.0)
    first_screen_count = workstream_requests()
    if first_screen_count != 0:
        raise RuntimeError(f"locked first screen spent {first_screen_count} /workstreams requests; budget is exactly 0")
    emit("wave40a-locked-first-screen-zero-workstreams", "locked room first screen issued exactly zero /workstreams requests before any Level-1 expansion", count=first_screen_count)

    # Open Level-1 现在: workstreams load on demand and render gracefully.
    # In a locked room the status pill is suppressed by the lock status card,
    # so the more-actions button is the real user entry point into the 现在 overview.
    wait(lambda: js("Boolean(document.querySelector('button[aria-label=\"更多房间操作\"]'))"), "more-actions button in locked room", 15)
    baseline_count = workstream_requests()
    js("document.querySelector('button[aria-label=\"更多房间操作\"]')?.click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector--peek'))"), "level-1 peek in locked room", 15)
    wait(lambda: workstream_requests() > baseline_count, "on-demand workstream request after Level-1 expansion", 15)
    demand_count = workstream_requests()
    emit("wave40a-level1-on-demand-fetch", "expanding Level-1 现在 in the locked room triggered the on-demand /workstreams fetch", before=baseline_count, after=demand_count)

    # Lanes fall back gracefully without heartbeat metadata; then real heartbeats arrive.
    wait(lambda: js("Boolean(document.querySelector('.wb-assistant-workstream, .wb-assistant-strip'))"), "assistant status surface in locked room", 20)
    surface_text = js("(document.querySelector('.wb-assistant-workstream')||document.querySelector('.wb-assistant-strip'))?.innerText||''")
    for word in ("analyzing", "editing", "testing", "awaiting_review", "blocked_input", "heartbeat", "workstream", "phase"):
        if word.lower() in surface_text.lower():
            raise RuntimeError("machine stage vocabulary leaked into assistant surface: " + surface_text[:400])
    emit("wave40a-graceful-fallback-copy", "without heartbeat metadata the surface used plain-language fallback copy with zero machine stage words", text=surface_text[:200])

    # Write two real heartbeats through the helper-owned API.
    status, feed, raw = owner_http(f"/api/v1/rooms/{room_id}/workstreams")
    if status != 200:
        raise RuntimeError(f"owner workstream feed read failed: {status} {raw[:300]}")
    lanes = feed.get("workstreams") or []
    if len(lanes) < 2:
        raise RuntimeError("need at least two seats in the room for multi-assistant heartbeat fixtures: " + json.dumps(feed)[:400])
    # Heartbeat writes are helper-owned only: probe each lane with the helper
    # credential and keep seats this helper actually owns (cloud/invite seats 404).
    owned_lanes = []
    for lane in lanes:
        probe_status, _probe_body, _probe_raw = helper_http(f"/api/v1/helpers/me/seats/{lane['seat_id']}", "GET")
        if probe_status == 200:
            owned_lanes.append(lane)
    if len(owned_lanes) < 2:
        raise RuntimeError("need at least two helper-owned seats for heartbeat fixtures; owned=" + json.dumps(owned_lanes)[:300])
    heartbeat_fixtures = [
        (owned_lanes[0], {"work_state": "blocked", "phase_code": "blocked_input", "current_action": "正在整理验收清单", "next_step": "补一句关键信息，它就能继续", "blocker_hint": "等你补一句验收范围"}),
        (owned_lanes[1], {"work_state": "review", "phase_code": "awaiting_review", "current_action": "首页样式已经改完", "next_step": "点这里去验收"}),
    ]
    for lane, payload in heartbeat_fixtures:
        body = {"seat_id": lane["seat_id"], **payload}
        hstatus, _hbody, hraw = helper_http(f"/api/v1/rooms/{room_id}/workstreams/heartbeat", "POST", body)
        if hstatus != 204:
            raise RuntimeError(f"heartbeat write failed for {lane['seat_id']}: {hstatus} {hraw[:300]}")
    # React Query pauses interval refetches in a hidden headless tab, so prove the
    # heartbeat lanes through a real reload + Level-1 reopen instead of the poll timer.
    reload_and_wait()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked room after heartbeat reload", 30)
    wait(lambda: js("Boolean(document.querySelector('button[aria-label=\"更多房间操作\"]'))"), "more-actions button after reload", 15)
    js("document.querySelector('button[aria-label=\"更多房间操作\"]')?.click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector--peek'))"), "level-1 peek after reload", 15)
    wait(lambda: body_has("等你补一句验收范围"), "blocked heartbeat copy in rhythm bar", 20)
    rhythm_text = js("document.querySelector('.wb-assistant-workstream')?.innerText||''")
    if not rhythm_text or "等你补一句验收范围" not in rhythm_text or "首页样式已经改完" not in rhythm_text:
        raise RuntimeError("rhythm bar did not render both heartbeat lanes: " + rhythm_text[:400])
    for word in ("analyzing", "editing", "testing", "awaiting_review", "blocked_input", "heartbeat", "workstream"):
        if word.lower() in rhythm_text.lower():
            raise RuntimeError("machine vocabulary leaked into rhythm bar: " + rhythm_text[:400])
    emit("wave40a-multi-assistant-heartbeats", "two real helper heartbeats rendered in the rhythm bar with plain-language blocked/review copy after one poll cycle", text=rhythm_text[:240])

    # ---------- Wave 40B: attachment entry, composer slot, code review panel at 390px ----------
    goto_url(web + f"/rooms/{room_id}")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "room lock state", 30)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        unlock_now()
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "unlocked composer", 90)

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390"), "390px viewport", 10)
        wait(lambda: js("Boolean(document.querySelector('.wb-mobile-command-deck__button'))"), "mobile command deck", 15)
        # Wave 64A ranks pending review/blocked work ahead of the reply entry in the command
        # deck; cycle the queue with the visible next control exactly as a user would.
        for _ in range(6):
            if js("document.querySelector('.wb-mobile-command-deck')?.dataset.action==='reply'"):
                break
            js("document.querySelector('.wb-mobile-command-deck__next')?.click()")
            time.sleep(0.4)
        wait(lambda: js("document.querySelector('.wb-mobile-command-deck')?.dataset.action==='reply'"), "mobile reply command after cycling the deck queue", 8)
        js("document.querySelector('.wb-mobile-command-deck__button')?.click()")
        wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]')?.checkVisibility())"), "mobile composer opened through reply command", 15)
        dock = js("""(()=>{const el=document.querySelector('.composer-attachment-dock__trigger'); if(!el) return {missing:true}; const r=el.getBoundingClientRect(); return {missing:false,width:r.width,height:r.height,left:r.left,right:r.right,overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth)}})()""")
        if dock.get("missing") or dock["height"] < 39.5 or dock["width"] < 39.5 or dock["right"] > 390.5:
            raise RuntimeError("390px attachment entry geometry failed: " + json.dumps(dock))
        emit("wave40b-attachment-entry-reachable", "unlocked composer exposed the encrypted attachment entry at 390px with at least 40px touch size and no overflow", geometry=dock)

        patch_text = "diff --git a/src/login.ts b/src/login.ts\nindex 1234567..89abcde 100644\n--- a/src/login.ts\n+++ b/src/login.ts\n@@ -1,5 +1,6 @@\n export function login() {\n-  submit();\n+  if (!pending) submit();\n+  remember();\n }\n-export const a = 1;\n+export const a = 2;\n"
        patch_path = proof / "wave40-sample.patch"
        patch_path.write_text(patch_text)
        doc = cdp("DOM.getDocument")
        node = cdp("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=".composer-attachment-dock__input")
        cdp("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(patch_path)])
        wait(lambda: js("Boolean(document.querySelector('.composer-attachment-pill'))"), "composer attachment pill after local encryption", 20)
        pill_geometry = js("""(()=>{const el=document.querySelector('.composer-attachment-pill'); const r=el.getBoundingClientRect(); return {width:r.width,right:r.right,overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth)}})()""")
        if pill_geometry["overflow"] != 0 or pill_geometry["right"] > 390.5:
            raise RuntimeError("composer attachment slot overflowed 390px: " + json.dumps(pill_geometry))
        emit("wave40b-composer-attachment-slot", "encrypted attachment slot rendered inside the composer at 390px with zero horizontal overflow", geometry=pill_geometry)

        js("document.querySelector('.composer-attachment-pill__open')?.click()")
        wait(lambda: js("Boolean(document.querySelector('.encrypted-attachment-preview'))"), "attachment preview panel", 20)
        wait(lambda: js("Boolean(document.querySelector('.code-change-review'))") or body_has("现在的内容"), "code change review content", 20)
        time.sleep(0.8)
        review_state = js("""(()=>{
const chrome=[...document.querySelectorAll('.encrypted-attachment-preview button, .encrypted-attachment-preview h1, .encrypted-attachment-preview h2, .encrypted-attachment-preview h3, .encrypted-attachment-preview h4, .encrypted-attachment-preview th, .encrypted-attachment-preview caption')].map(el=>el.textContent.trim()).join(' ');
return {
 overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth),
 chrome,
 panel:Boolean(document.querySelector('.code-change-review')),
}})()""")
        if review_state["overflow"] != 0:
            raise RuntimeError("code review panel overflowed 390px: " + json.dumps(review_state))
        for word in ("diff", "payload", "token", "wasm", "xmtp", "envelope", "ciphertext"):
            if word in review_state["chrome"].lower():
                raise RuntimeError("code review panel chrome leaked engineering vocabulary: " + review_state["chrome"][:300])
        if not review_state["panel"]:
            raise RuntimeError("unified change did not render as the code review comparison panel")
        shot("10-wave40b-code-review-390.png")
        emit("wave40b-code-review-panel-390", "patch attachment opened the before/after code review panel at 390px with zero horizontal overflow and zero engineering words in panel chrome", chrome=review_state["chrome"][:200])
        press_key("Escape")
        time.sleep(0.6)
        js("(()=>{const close=document.querySelector('.encrypted-attachment-preview')?.closest('dialog')?.querySelector('button[aria-label*=\u5173\u95ed]'); close?.click()})()")
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    # ---------- Wave 40C: repeat-unlock ratchet + waiting-period draft recovery ----------
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__badge'))"), "tactile encryption badge before ratchet", 15)

    def measure_reunlock(label):
        wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card for " + label, 20)
        set_input("#xmtp-unlock-password", password)
        js("""(()=>{
window.__wave40ComposerAt=0;
window.__wave40ProgressEvents=[];
window.__wave40ComposerObserver?.disconnect();
const recordProgress=()=>{
 const el=document.querySelector('.first-unlock-progress');
 if(!el) return;
 const meter=el.querySelector('[role=progressbar]');
 const item={
  at:performance.now(),
  aria:meter?(meter.getAttribute('aria-valuetext')||''):'',
  step:el.querySelector('.unlock-progress-count')?.textContent||'',
  text:(el.textContent||'').replace(/\\s+/g,' ').trim(),
 };
 const events=window.__wave40ProgressEvents;
 const last=events[events.length-1];
 if(!last||last.aria!==item.aria) events.push(item);
};
window.__wave40ComposerObserver=new MutationObserver(()=>{
 recordProgress();
 const composer=document.querySelector('textarea[aria-label="输入消息"]');
 if(composer&&!window.__wave40ComposerAt){
  window.__wave40ComposerAt=performance.now();
  window.__wave40ComposerObserver.disconnect();
 }
});
window.__wave40ComposerObserver.observe(document.body,{childList:true,subtree:true});
})()""")
        wait(lambda: js("Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='解锁' && !b.disabled))"), "exact button 解锁", 35)
        started = time.monotonic()
        js("""(()=>{window.__wave40ClickAt=performance.now(); [...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='解锁'&&!b.disabled).click()})()""")
        wait(lambda: js("window.__wave40ComposerAt>0"), label + " composer visible", 15)
        elapsed = time.monotonic() - started
        payload = js("""(()=>{
const measure=n=>performance.getEntriesByName('mapr-unlock-duration:'+n)[0]?.duration||0;
const mark=n=>performance.getEntriesByName('mapr-unlock-stage:'+n)[0]?.startTime||0;
const ready=mark('ready');
return {
 metrics:{
  passwordOpenMs:measure('connecting'),
  xmtpConnectSyncMs:Math.max(0,ready-mark('connecting')),
  readyToComposerMs:Math.max(0,window.__wave40ComposerAt-ready),
  inPageEndToEndMs:Math.max(0,window.__wave40ComposerAt-window.__wave40ClickAt)
 },
 stageMarks:{connecting:mark('connecting')>0,syncing:mark('syncing')>0,ready:ready>0},
 progressEvents:window.__wave40ProgressEvents||[],
}})()""")
        return elapsed, payload["metrics"], {"stageMarks": payload["stageMarks"], "events": payload["progressEvents"]}

    unlock_samples = []
    local_samples = []
    segment_samples = []
    progress_samples = []
    for cycle in range(3):
        lock_now()
        elapsed, timing, progress = measure_reunlock(f"repeat-unlock-cycle-{cycle + 1}")
        unlock_samples.append(elapsed)
        # Wave 59C (report-wave59c-repeat-unlock-speed.md) proved api.dev.xmtp.network's three serial RPCs dominate end-to-end time;
        # the local ratchet therefore covers only Parlor-controlled password-open plus ready→composer handoff.
        # Production was ~160ms in Wave 59C; Vite+StrictMode measured ~450–660ms, so 800ms still catches a local doubling regression.
        local_ms = timing["passwordOpenMs"] + timing["readyToComposerMs"]
        local_samples.append(local_ms / 1000)
        segment_samples.append({key: round(value, 1) for key, value in timing.items()})
        progress_samples.append(progress)
    median_unlock = statistics.median(unlock_samples)
    median_local = statistics.median(local_samples)
    samples_ms = [round(v * 1000, 1) for v in unlock_samples]
    median_ms = round(median_unlock * 1000, 1)
    local_samples_ms = [round(v * 1000, 1) for v in local_samples]
    local_median_ms = round(median_local * 1000, 1)
    summary["repeatUnlockMs"] = samples_ms
    summary["repeatUnlockMedianMs"] = median_ms
    summary["repeatUnlockLocalMs"] = local_samples_ms
    summary["repeatUnlockLocalMedianMs"] = local_median_ms
    summary["repeatUnlockSegments"] = segment_samples
    emit("wave40c-repeat-unlock-ratchet", "three consecutive lock→unlock cycles split Parlor-controlled local work from public XMTP RPC time; local median must stay within 800ms in the Vite development stack and end-to-end median within 6000ms", samplesMs=samples_ms, medianMs=median_ms, endToEndBudgetMs=6000, localSamplesMs=local_samples_ms, localMedianMs=local_median_ms, localBudgetMs=800, segments=segment_samples)
    if median_local > 0.8:
        raise RuntimeError(f"repeat-unlock Parlor-local median {local_median_ms}ms exceeds the 800ms development-stack ratchet budget; samples={local_samples_ms}; segments={segment_samples}")
    if median_unlock > 6:
        raise RuntimeError(f"repeat-unlock end-to-end median {median_ms}ms exceeds the 6000ms public-XMTP ratchet budget; samples={samples_ms}; segments={segment_samples}")

    # ---------- Wave 64C: the same real unlocks must surface the four-stage progress ----------
    stage_labels = ("打开本地锁", "连接私密房间", "同步历史消息", "准备就绪，可以发消息")
    captured_events = [event for sample in progress_samples for event in sample["events"]]
    progress_ui_ok = any(
        all(label in event.get("text", "") for label in stage_labels) and "共 4 步" in event.get("aria", "")
        for event in captured_events
    )
    stage_marks_ok = all(
        sample["stageMarks"].get("connecting") and sample["stageMarks"].get("syncing") and sample["stageMarks"].get("ready")
        for sample in progress_samples
    )
    captured_steps = sorted({event.get("step", "") for event in captured_events if event.get("step")})
    summary["wave64cProgressSnapshots"] = len(captured_events)
    summary["wave64cProgressSteps"] = captured_steps
    emit("wave64c-four-stage-progress", "real repeat unlocks rendered the four-stage plain-Chinese progress (打开本地锁/连接私密房间/同步历史消息/准备就绪，可以发消息) with a 共 4 步 progressbar, and every cycle left connecting/syncing/ready stage marks", snapshots=len(captured_events), steps=captured_steps, uiCaptured=progress_ui_ok, stageMarks=stage_marks_ok)
    if not progress_ui_ok:
        raise RuntimeError("no repeat-unlock cycle captured the Wave 64C four-stage progress UI with all four plain-Chinese labels and a 共 4 步 progressbar: " + json.dumps(captured_events[:6], ensure_ascii=False))
    if not stage_marks_ok:
        raise RuntimeError("a repeat-unlock cycle missed connecting/syncing/ready stage marks: " + json.dumps([sample["stageMarks"] for sample in progress_samples], ensure_ascii=False))

    # Waiting-period draft recovery: type while unlocking, lose nothing.
    lock_now()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card for draft recovery", 20)
    draft_marker = "wave40等待期草稿" + str(int(time.time()))
    js("""(()=>{
window.__wave40DraftFill=false;
const observer=new MutationObserver(()=>{
 const el=document.querySelector('#xmtp-first-draft');
 if(el&&!window.__wave40DraftFill){
  const proto=HTMLTextAreaElement.prototype;
  Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
  el.dispatchEvent(new Event('input',{bubbles:true}));
  window.__wave40DraftFill=true;
 }
});
observer.observe(document.body,{childList:true,subtree:true});
window.__wave40DraftObserver=observer;
})()""" % json.dumps(draft_marker))
    set_input("#xmtp-unlock-password", password)
    click_exact_button("解锁")
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "composer after draft-cycle unlock", 20)
    wait(lambda: js("window.__wave40DraftFill===true"), "waiting-period draft was actually typed during unlock", 10)
    deadline = time.monotonic() + 10
    restored = ""
    while time.monotonic() < deadline:
        restored = js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value||''") or ""
        if draft_marker in restored:
            break
        time.sleep(0.25)
    js("window.__wave40DraftObserver?.disconnect()")
    if draft_marker not in restored:
        raise RuntimeError("waiting-period draft was lost across unlock handoff: " + json.dumps({"restored": restored[:100], "marker": draft_marker}, ensure_ascii=False))
    leaks = evalp("""(()=>{
const needle=%s;
const hits=[];
for(const [label,storage] of [['localStorage',localStorage],['sessionStorage',sessionStorage]]){
 for(let i=0;i<storage.length;i+=1){
  const key=storage.key(i)||'';
  if((storage.getItem(key)||'').includes(needle)) hits.push(label+'.'+key);
 }
}
return {hits,draftRecords:Object.keys(localStorage).filter(k=>k.startsWith('mapr-draft-v1:')).length};
})()""" % json.dumps(draft_marker))
    if leaks["hits"]:
        raise RuntimeError("waiting-period draft plaintext leaked into web storage: " + json.dumps(leaks, ensure_ascii=False))
    emit("wave40c-waiting-draft-recovered", "draft typed during the unlock waiting period reappeared in the composer with zero loss and zero plaintext web-storage copies", draftRecords=leaks["draftRecords"])
    shot("10-wave40c-draft-recovered.png")

    (proof / "10-wave40-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
