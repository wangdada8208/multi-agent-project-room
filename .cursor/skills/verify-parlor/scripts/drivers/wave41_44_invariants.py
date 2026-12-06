import base64
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
password = "wave6b-test-passphrase"
room_info = json.loads((proof / "02-room.json").read_text())
room_id = room_info["room_id"]
room_name = room_info.get("room_name") or "原房间"
run_tag = str(int(time.time()))
summary = {"suite": "wave41-44-ratchet", "fixtures": {}, "checks": {}}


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,800)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "11", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def visible_button_finder(text):
    return "[...document.querySelectorAll('button')].find(button=>button.checkVisibility()&&!button.disabled&&button.getAttribute('aria-disabled')!=='true'&&button.textContent.includes(%s))" % json.dumps(text)


def button_has_visible_text(text):
    return js("Boolean(" + visible_button_finder(text) + ")")


def click_visible_button(text, timeout=25):
    wait(lambda: js("Boolean(" + visible_button_finder(text) + ")"), "visible button " + text, timeout)
    js("(()=>{const button=" + visible_button_finder(text) + "; if(button) button.click(); return Boolean(button)})()")


def click_exact_button(text, timeout=25):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled))"), "exact button " + text, timeout)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled).click()")


def open_encryption_details():
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__badge'))"), "encryption badge", 20)
    if not js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-expanded')==='true'"):
        js("document.querySelector('.wb-encryption__badge').click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__popover .wb-privacy__lock-action'))"), "immediate lock inside encryption card", 15)


def click_immediate_lock():
    open_encryption_details()
    js("document.querySelector('.wb-encryption__popover .wb-privacy__lock-action').click()")


def click_send_button(timeout=15):
    selector = 'button[aria-label="发送"]:not([disabled])'
    wait(lambda: js("Boolean(document.querySelector(%s))" % json.dumps(selector)), "enabled send button", timeout)
    js("document.querySelector(%s).click()" % json.dumps(selector))


def click_button_contains(text, timeout=25):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled))"), "button " + text, timeout)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector, 15)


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
        with urllib.request.urlopen(req, data=data, timeout=12) as response:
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


def api_count():
    return js("""(()=>performance.getEntriesByType('resource').filter(e=>{try{return new URL(e.name,location.href).pathname.startsWith('/api/')}catch{return false}}).length)()""")


def horizontal_overflow():
    return js("Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth)")



def relock_recovery_state():
    return js("""(()=>{const input=document.querySelector('#xmtp-unlock-password'); return Boolean(input && !input.disabled)})()""")

def unlock_now():
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card", 20)
    set_input("#xmtp-unlock-password", password)
    creating = js("Boolean(document.querySelector('#xmtp-unlock-confirm'))")
    if creating:
        set_input("#xmtp-unlock-confirm", password)
    click_exact_button("保存并进入" if creating else "解锁")


def wait_room_unlocked(timeout=90):
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]')) && document.querySelector('.wb-encryption__badge')?.dataset.state==='ready'"), "unlocked ready composer", timeout)


def stage_aware_recovery_label():
    # Wave 64C stage-specific retry labels must be probed before the generic
    # 重新尝试 prefix, because includes-matching makes the generic one match all three.
    if button_has_visible_text("重试开启"):
        return "重试开启"
    if button_has_visible_text("重试连接"):
        return "重试连接"
    if button_has_visible_text("重新尝试连接"):
        return "重新尝试连接"
    if button_has_visible_text("重新尝试同步"):
        return "重新尝试同步"
    return "重新尝试"


def ensure_room_unlocked():
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "room lock state", 35)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        unlock_now()
    outcome = wait(lambda: (
        "ready" if js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]')) && document.querySelector('.wb-encryption__badge')?.dataset.state==='ready'") else
        "recoverable" if button_has_visible_text("重试开启") or button_has_visible_text("重试连接") or body_has("这次连接没有及时完成") or body_has("这次连接没有完成") or body_has("这台浏览器处理口令超时") or body_has("这台浏览器没有打开房间锁") else
        "relock" if relock_recovery_state() else
        False
    ), "unlocked composer or bounded recovery", 90)
    if outcome == "recoverable":
        recovery_label = stage_aware_recovery_label()
        click_visible_button(recovery_label)
        emit("xmtp-unlock-recovery", "the room unlock exposed the designed timeout recovery; the driver clicked the visible recovery action exactly once", action=recovery_label)
    elif outcome == "relock":
        unlock_now()
        emit("xmtp-unlock-relock-recovery", "the bounded interactive unlock returned to the password card; the driver re-entered the correct passphrase exactly once")
    wait_room_unlocked()


def lock_now():
    click_immediate_lock()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked state", 20)


def create_user(label):
    username = f"w45{label}{run_tag[-7:]}"
    status, body, raw = http_json("/api/v1/auth/register", "POST", {
        "username": username,
        "password": password,
        "display_name": f"Wave45 {label.title()}",
        "user_type": "human",
    })
    if status not in (200, 201):
        raise RuntimeError(f"register approval fixture user failed: {status} {raw[:300]}")
    return {"username": username, "display_name": f"Wave45 {label.title()}", "token": body["access_token"]}


def create_pending_human_approvals():
    status, invite_body, raw = owner_http(f"/api/v1/rooms/{room_id}/invites", "POST", {
        "proposed_scopes": [],
        "expires_hours": 24,
        "max_uses": 4,
        "requires_approval": True,
        "role": "member",
    })
    if status not in (200, 201):
        raise RuntimeError(f"create approval fixture invite failed: {status} {raw[:300]}")
    token = (invite_body.get("invite") or invite_body).get("token")
    if not token:
        raise RuntimeError("approval fixture invite response had no token: " + json.dumps(invite_body)[:300])
    created = []
    for label in ("alpha", "bravo"):
        user = create_user(label)
        astatus, abody, araw = http_json(f"/api/v1/invites/{urllib.parse.quote(token, safe='')}/accept", "POST", {}, user["token"])
        if astatus != 200 or abody.get("status") != "pending":
            raise RuntimeError(f"approval fixture accept failed for {user['username']}: {astatus} {araw[:300]}")
        created.append({**user, "redemption_id": abody.get("redemption_id")})
    rows_status, rows, rows_raw = owner_http(f"/api/v1/rooms/{room_id}/redemptions?status=pending")
    if rows_status != 200:
        raise RuntimeError(f"pending redemption readback failed: {rows_status} {rows_raw[:300]}")
    names = {row.get("redeemer_display_name") for row in rows.get("redemptions", [])}
    for item in created:
        if item["display_name"] not in names:
            raise RuntimeError("pending approval fixture missing display name in owner readback: " + json.dumps(rows)[:500])
    summary["fixtures"]["pendingApprovals"] = [{"displayName": item["display_name"], "redemptionId": item["redemption_id"]} for item in created]
    return created


def install_hub_request_recorder():
    evalp(r"""(()=>{
if(window.__wave45HubRecorderInstalled) return true;
window.__wave45HubRecorderInstalled=true;
window.__wave45HubRequests=[];
const remember=(url,body,method)=>{
 try{
  const parsed=new URL(String(url),location.href);
  if(parsed.origin!==location.origin||!parsed.pathname.startsWith('/api/v1/')) return;
  window.__wave45HubRequests.push({url:parsed.pathname+parsed.search,body:typeof body==='string'?body:'',method:method||'GET'});
 }catch{}
};
const originalFetch=window.fetch?.bind(window);
if(originalFetch){
 window.fetch=function(input,init){
  try{
   const rawBody=init&&typeof init.body==='string'?init.body:'';
   remember(typeof input==='string'?input:input&&input.url,rawBody,init&&init.method||(typeof input==='object'&&input&&input.method));
  }catch{}
  return originalFetch(input,init);
 };
}
const open=XMLHttpRequest.prototype.open;
const send=XMLHttpRequest.prototype.send;
XMLHttpRequest.prototype.open=function(method,url){ this.__wave45Url=url; this.__wave45Method=method; return open.apply(this,arguments); };
XMLHttpRequest.prototype.send=function(body){ remember(this.__wave45Url,typeof body==='string'?body:'',this.__wave45Method); return send.apply(this,arguments); };
if(navigator.sendBeacon){
 const beacon=navigator.sendBeacon.bind(navigator);
 navigator.sendBeacon=function(url,data){ remember(url,typeof data==='string'?data:'','BEACON'); return beacon(url,data); };
}
return true;
})()""")


def hub_plaintext_scan(needles):
    rows = evalp("window.__wave45HubRequests||[]") or []
    hits = []
    for row in rows:
        haystack = (row.get("url") or "") + "\n" + (row.get("body") or "")
        for needle in needles:
            if needle and needle in haystack:
                hits.append({"url": row.get("url"), "method": row.get("method"), "needle": needle[:18]})
    return {"hits": hits, "requestCount": len(rows), "paths": sorted({row.get("url", "").split("?", 1)[0] for row in rows})[:30]}


def set_file_input(selector, path):
    wait(lambda: js("Boolean(document.querySelector(%s))" % json.dumps(selector)), "file input " + selector, 20)
    last_error = None
    for _ in range(4):
        try:
            doc = cdp("DOM.getDocument")
            node = cdp("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=selector)
            cdp("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(path)])
            return
        except RuntimeError as error:
            last_error = error
            if "Could not find node" not in str(error) and "No node with given id" not in str(error):
                raise
            time.sleep(0.35)
    raise last_error


def open_room(rid):
    goto_url(web + f"/rooms/{rid}")
    wait_for_load()
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "room route", 20)


def spa_open_room(rid, title):
    find_link = "(()=>{const link=[...document.querySelectorAll('.app-rail__rooms a')].find(a=>a.getAttribute('title')===%s); if(link) link.click(); return Boolean(link)})()" % json.dumps(title)
    wait(lambda: evalp(find_link), "rail room link " + title, 20)
    wait(lambda: js("location.pathname.includes(%s)" % json.dumps(rid)), "SPA room route " + title, 15)


def approval_fixture_setup():
    approvals = create_pending_human_approvals()
    # A real non-approval attention row makes the snooze/restore path deterministic.
    seat_info = json.loads((proof / "03-seat.json").read_text())
    seat_id = seat_info["seatId"]
    status, _body, raw = owner_http(f"/api/v1/rooms/{room_id}/seats/{seat_id}/work-state", "POST", {"work_state": "needs_review"})
    if status != 204:
        raise RuntimeError(f"needs_review attention fixture write failed: {status} {raw[:300]}")
    return approvals


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: body_has("房间"), "home loaded", 30)
    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner auth token missing in browser storage")

    # Fixture rows are produced through production APIs, never through database mutation.
    approvals = approval_fixture_setup()
    status, second_room_body, raw = owner_http("/api/v1/rooms", "POST", {
        "name": f"Wave45 切房草稿 {run_tag[-6:]}",
        "description": "解锁中切房草稿保持验收",
    })
    if status not in (200, 201):
        raise RuntimeError(f"second room fixture create failed: {status} {raw[:300]}")
    second_room = (second_room_body.get("room") or second_room_body)
    second_room_id = second_room["id"]
    summary["fixtures"]["secondRoomId"] = second_room_id

    # ---------- Wave 41B: real encrypted attachment flow into the room checklist ----------
    open_room(room_id)
    ensure_room_unlocked()
    set_input('textarea[aria-label="输入消息"]', "")
    install_hub_request_recorder()
    probe_status = evalp("fetch('/api/v1/home-summary',{headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token')}}).then(r=>r.status)")
    if probe_status != 200:
        raise RuntimeError(f"Hub recorder liveness probe failed: {probe_status}")

    unique = f"w45c{run_tag[-7:]}"
    file_name = f"wave45-review-{unique}.patch"
    before_line = f"before_plaintext_{unique}"
    after_line = f"after_plaintext_{unique}"
    patch_text = f"""diff --git a/src/wave45.ts b/src/wave45.ts
index 1111111..2222222 100644
--- a/src/wave45.ts
+++ b/src/wave45.ts
@@ -1,4 +1,5 @@
 export function wave45() {{
-  return '{before_line}';
+  return '{after_line}';
+  // wave45 browser acceptance
 }}
-export const marker = 1;
+export const marker = 2;
"""
    patch_path = proof / file_name
    patch_path.write_text(patch_text)
    set_file_input(".composer-attachment-dock__input", patch_path)
    wait(lambda: js("Boolean(document.querySelector('.composer-attachment-pill'))"), "composer attachment pill", 20)
    click_send_button(15)
    wait(lambda: body_has(file_name), "sent attachment card in message flow", 75)
    wait(lambda: js("Boolean(document.querySelector('.encrypted-attachment-message__card'))"), "encrypted attachment message card", 25)
    card_text = js("document.querySelector('.encrypted-attachment-message__card')?.innerText||''")
    if file_name not in card_text or "代码变更" not in card_text:
        raise RuntimeError("message-flow attachment card did not expose the expected type and file name: " + card_text[:300])
    emit("wave41b-encrypted-attachment-message-card", "real browser encrypted and sent a patch attachment; the message flow rendered the attachment card with type and file name", fileName=file_name)
    wait(lambda: not js("Boolean(document.querySelector('.composer-attachment-pill'))"), "composer attachment pill cleared after sent attachment echo", 25)
    shot("11-wave41b-attachment-card.png")

    wait(lambda: evalp("(()=>{const card=[...document.querySelectorAll('.encrypted-attachment-message__card')].find(el=>el.innerText.includes(%s)); if(card) card.click(); return Boolean(card)})()" % json.dumps(file_name)), "encrypted attachment card for this run", 15)
    wait(lambda: js("Boolean(document.querySelector('.encrypted-attachment-preview'))"), "local attachment preview", 25)
    wait(lambda: js("Boolean(document.querySelector('.code-change-review'))"), "code comparison review after local decrypt", 25)
    wait(lambda: body_has(after_line), "locally decrypted patch content", 15)
    review_text = js("document.querySelector('.code-change-review')?.innerText||''")
    if before_line not in review_text or after_line not in review_text or "原来的内容" not in review_text or "现在的内容" not in review_text:
        raise RuntimeError("local decrypt did not render the before/after comparison content")
    emit("wave41b-local-decrypt-code-comparison", "opening the card decrypted the patch locally and rendered the before/after code comparison", fileName=file_name)

    click_button_contains("加入核对清单", 15)
    wait(lambda: body_has("已加入核对清单") or body_has("已在核对清单中"), "checklist write success", 15)
    click_button_contains("查看清单", 10)
    expected_checklist_title = f"验收代码变更：{file_name}"
    wait(lambda: body_has(expected_checklist_title), "attachment item visible in room checklist", 15)
    checklist_item = js(f"Boolean(document.querySelector('[data-checklist-item-id]')?.innerText.includes({json.dumps(expected_checklist_title)})) || (document.body.innerText||'').includes({json.dumps(expected_checklist_title)})")
    if not checklist_item:
        raise RuntimeError("one-click checklist write did not produce the expected room checklist row")
    emit("wave41b-code-review-one-click-checklist", "the code-comparison action wrote the exact attachment acceptance item into the room checklist and focused it", title=expected_checklist_title)
    shot("11-wave41b-checklist-write.png")

    needles = [file_name, before_line, after_line, unique]
    scan = hub_plaintext_scan(needles)
    if scan["requestCount"] < 1:
        raise RuntimeError("Hub plaintext scan was vacuous because the recorder captured zero /api/v1 requests")
    if scan["hits"]:
        raise RuntimeError("Hub /api/v1 request URL or body carried attachment plaintext: " + json.dumps(scan, ensure_ascii=False))
    storage_scan = evalp("""(()=>{
const needles=%s;
const hits=[];
for(const [label,storage] of [['localStorage',localStorage],['sessionStorage',sessionStorage]]){
 for(let i=0;i<storage.length;i+=1){const key=storage.key(i)||''; const value=storage.getItem(key)||''; for(const needle of needles){if(key.includes(needle)||value.includes(needle)) hits.push(label+'.'+key)}}
}
return {hits,checklistKeys:Object.keys(localStorage).filter(k=>k.startsWith('mapr-room-checklist-v1:')).length};
})()""" % json.dumps(needles))
    if storage_scan["hits"]:
        raise RuntimeError("attachment plaintext persisted in browser web storage outside the in-memory decrypt path: " + json.dumps(storage_scan, ensure_ascii=False))
    summary["checks"]["hubPlaintextScan"] = {"requestCount": scan["requestCount"], "paths": scan["paths"], "hits": 0}
    emit("wave41b-hub-zero-plaintext", "recorded Hub /api/v1 request URLs and bodies contained zero attachment filename, patch plaintext, or unique marker; browser storage also had zero plaintext copies", requestCount=scan["requestCount"], checklistKeys=storage_scan["checklistKeys"])
    press_key("Escape")
    time.sleep(0.5)

    # ---------- Wave 43A: oversize attachment rejection must not jam the send gate ----------
    oversized_path = proof / "wave45-too-large.bin"
    oversized_path.write_bytes(b"x" * (10 * 1024 * 1024 + 1024))
    set_file_input(".composer-attachment-dock__input", oversized_path)
    wait(lambda: body_has("超过 10 MB") or body_has("超过"), "oversized attachment rejection", 15)
    if js("Boolean(document.querySelector('.composer-attachment-pill'))"):
        pill_debug = js("document.querySelector('.composer-attachment-pill')?.innerText || ''")
        raise RuntimeError("oversized attachment incorrectly became a pending composer attachment: " + pill_debug[:300])
    gate_text = f"wave45 超限后发送门闩 {unique}"
    set_input('textarea[aria-label="输入消息"]', gate_text)
    click_send_button(15)
    wait(lambda: body_has(gate_text), "normal encrypted message after oversized attachment rejection", 60)
    emit("wave43a-oversized-attachment-send-gate", "an over-limit attachment was rejected locally and a normal encrypted message still sent afterward, proving the send latch did not jam")
    needles.append(gate_text)
    scan2 = hub_plaintext_scan(needles)
    if scan2["hits"]:
        raise RuntimeError("Hub /api/v1 request carried plaintext after send-gate proof: " + json.dumps(scan2, ensure_ascii=False))

    # ---------- Wave 43A: waiting draft survives room switching during unlock ----------
    lock_now()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card for switch-room draft", 20)
    draft_marker = f"wave45切房等待草稿{unique}"
    js("""(()=>{
window.__wave45DraftFill=false;
const observer=new MutationObserver(()=>{
 const el=document.querySelector('#xmtp-first-draft');
 if(el&&!window.__wave45DraftFill){
  const proto=HTMLTextAreaElement.prototype;
  Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
  el.dispatchEvent(new Event('input',{bubbles:true}));
  window.__wave45DraftFill=true;
 }
});
observer.observe(document.body,{childList:true,subtree:true});
window.__wave45DraftObserver=observer;
})()""" % json.dumps(draft_marker))
    set_input("#xmtp-unlock-password", password)
    click_exact_button("解锁", 15)
    wait(lambda: js("window.__wave45DraftFill===true"), "waiting draft typed while unlock was in flight", 12)
    spa_open_room(second_room_id, second_room["name"])
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "second room settled after SPA switch", 35)
    spa_open_room(room_id, room_name)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "returned to first room through SPA switch", 35)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        wait(lambda: js("Boolean(document.querySelector('#xmtp-first-draft'))"), "waiting draft textarea restored on first room", 15)
        restored_before_submit = js("document.querySelector('#xmtp-first-draft')?.value||''") or ""
        if draft_marker not in restored_before_submit:
            raise RuntimeError("waiting draft was lost after switching rooms: " + json.dumps({"restored": restored_before_submit[:100], "marker": draft_marker}, ensure_ascii=False))
        filled = js("""(()=>{const el=document.querySelector('#xmtp-unlock-password'); if(!el) return false; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,%s); el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); return el.value===%s})()""" % (json.dumps(password), json.dumps(password)))
        if filled:
            click_exact_button("解锁", 15)
    wait_room_unlocked()
    deadline = time.monotonic() + 12
    restored = ""
    while time.monotonic() < deadline:
        restored = js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value||''") or ""
        if draft_marker in restored:
            break
        time.sleep(0.25)
    js("window.__wave45DraftObserver?.disconnect()")
    if draft_marker not in restored:
        raise RuntimeError("waiting draft did not reach the composer after switching rooms and unlocking: " + json.dumps({"restored": restored[:120], "marker": draft_marker}, ensure_ascii=False))
    emit("wave43a-unlock-switch-room-zero-draft-loss", "a draft typed during unlock survived switching to another encrypted room and returning, then landed intact in the composer", draftChars=len(draft_marker))

    # ---------- Wave 42B/44B: home summary, command palette, approval triage, home triage ----------
    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: body_has("Wave45 Alpha") and body_has("Wave45 Bravo"), "approval fixtures visible on home", 35)
    wait(lambda: js("Boolean(document.querySelector('.wb-attention__item'))"), "home attention queue", 20)
    time.sleep(1.0)

    js("performance.clearResourceTimings()")
    press_key("k", modifiers=2)
    wait(lambda: js("Boolean(document.querySelector('.command-palette')?.checkVisibility())"), "global command palette", 10)
    wait(lambda: js("document.activeElement?.getAttribute('aria-label')==='搜索房间或命令'"), "command palette input focus", 10)
    cdp("Input.insertText", text="dwpb")
    wait(lambda: js("Boolean(document.querySelector('.command-palette [role=option][aria-selected=true]')?.textContent.includes('待我拍板'))"), "dwpb selected 待我拍板", 10)
    selected = js("document.querySelector('.command-palette [role=option][aria-selected=true]')?.innerText||''")
    extra_requests = api_count()
    if extra_requests != 0:
        raise RuntimeError(f"command palette dwpb lookup caused {extra_requests} extra API requests")
    emit("wave42b-cmdk-dwpb-zero-network", "global Cmd/Ctrl+K accepted pinyin-intent input dwpb, selected 待我拍板, and made exactly zero extra network requests", selected=selected[:120], apiRequests=extra_requests)
    press_key("Enter")
    wait(lambda: js("location.pathname==='/approvals'"), "command palette opened approvals", 15)
    wait(lambda: js("document.querySelectorAll('[data-approval-item-id]').length>=2"), "approval rows", 25)

    wait(lambda: js("document.querySelector('[data-triage-active=\"true\"]')?.getAttribute('data-approval-item-id')"), "initial approval keyboard selection", 10)
    initial = js("document.querySelector('[data-triage-active=\"true\"]')?.getAttribute('data-approval-item-id')")
    press_key("j")
    time.sleep(0.25)
    after_j = js("document.querySelector('[data-triage-active=\"true\"]')?.getAttribute('data-approval-item-id')")
    if not after_j or after_j == initial:
        raise RuntimeError("J did not move approval keyboard selection")
    press_key("k")
    time.sleep(0.25)
    after_k = js("document.querySelector('[data-triage-active=\"true\"]')?.getAttribute('data-approval-item-id')")
    if after_k != initial:
        raise RuntimeError("K did not move approval keyboard selection back")
    press_key("a")
    wait(lambda: body_has("即将同意"), "keyboard approval undo state", 10)
    click_exact_button("撤销", 10)
    wait(lambda: not body_has("即将同意"), "approval undo restored pending row", 10)
    press_key("r")
    wait(lambda: js("Boolean(document.querySelector('[data-reject-confirm-for]'))"), "keyboard reject confirmation", 10)
    press_key("Escape")
    wait(lambda: not js("Boolean(document.querySelector('[data-reject-confirm-for]'))"), "Escape cancelled reject confirmation", 10)
    emit("wave42b-approvals-keyboard-triage", "J/K moved the approval selection in place, A opened the reversible approval state, R opened reject confirmation, and Escape returned safely", first=initial, second=after_j)

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390"), "390px approvals viewport", 10)
        mobile = js("""(()=>{const el=document.querySelector('.approvals-kbd-hints');return {present:Boolean(el),display:el?getComputedStyle(el).display:'missing',overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),rows:document.querySelectorAll('[data-approval-item-id]').length}})()""")
        if mobile["display"] != "none" or mobile["overflow"] != 0 or mobile["rows"] < 2:
            raise RuntimeError("390px approvals keyboard-hint or overflow invariant failed: " + json.dumps(mobile, ensure_ascii=False))
        emit("wave42b-approvals-390-keyboard-hints-hidden", "390px approvals kept full rows visible, hid the desktop keyboard hint line, and had zero horizontal overflow", metrics=mobile)
        shot("11-approvals-390.png")
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('[data-shortcut-room-search]'))"), "home search input", 25)
    js("document.activeElement?.blur()")
    press_key("/")
    wait(lambda: js("document.activeElement?.getAttribute('aria-label')==='搜索房间'"), "slash focused home search", 10)
    # CDP keyDown+char are discrete events: the page preventDefault()s the keydown
    # (so a real keyboard never types "/"), but the harness char event still lands.
    # Clear that harness artifact before typing the real query.
    set_input('[data-shortcut-room-search]', "")
    cdp("Input.insertText", text="审批")
    wait(lambda: js("document.querySelector('[data-shortcut-room-search]')?.value==='审批'"), "status query entered", 10)
    time.sleep(0.6)
    # Attribute values are compared in JavaScript rather than interpolated into a CSS selector.
    visible_rows = evalp("""(()=>[...document.querySelectorAll('[data-room-card-shell]')].map(el=>({id:el.getAttribute('data-room-card-shell'),text:el.innerText})))()""") or []
    target_visible = any(row.get("id") == room_id for row in visible_rows)
    second_visible = any(row.get("id") == second_room_id for row in visible_rows)
    if not target_visible or second_visible:
        raise RuntimeError("status search did not filter by approval state as expected: " + json.dumps(visible_rows, ensure_ascii=False)[:500])
    emit("wave44b-home-slash-status-search", "pressing / focused the home search and the 审批 query filtered rooms by visible approval state", visibleCount=len(visible_rows))

    hs_status, hs_body, hs_raw = owner_http("/api/v1/home-summary")
    if hs_status != 200:
        raise RuntimeError(f"home summary readback failed: {hs_status} {hs_raw[:300]}")
    seats = ((hs_body.get("room_summaries") or {}).get(room_id) or {}).get("seats") or []
    assistant_name = next((row.get("agent_display_name") for row in seats if row.get("agent_display_name")), "")
    if not assistant_name:
        raise RuntimeError("home summary did not expose the paired assistant display name")
    js("document.querySelector('[data-shortcut-room-search]')?.select()")
    cdp("Input.insertText", text=assistant_name)
    wait(lambda: js("document.querySelector('[data-shortcut-room-search]')?.value===%s" % json.dumps(assistant_name)), "assistant query entered", 10)
    time.sleep(0.6)
    visible_rows = evalp("""(()=>[...document.querySelectorAll('[data-room-card-shell]')].map(el=>({id:el.getAttribute('data-room-card-shell'),text:el.innerText})))()""") or []
    target_visible = any(row.get("id") == room_id for row in visible_rows)
    second_visible = any(row.get("id") == second_room_id for row in visible_rows)
    if not target_visible or second_visible:
        raise RuntimeError("assistant search did not filter by assistant name as expected: " + json.dumps({"assistant": assistant_name, "rows": visible_rows}, ensure_ascii=False)[:500])
    emit("wave44b-home-assistant-search", "the same home search matched a room by its live assistant name", assistant=assistant_name, visibleCount=len(visible_rows))
    press_key("Escape")
    time.sleep(0.2)

    wait(lambda: js("Boolean(document.querySelector('.wb-attention__item'))"), "home attention items before snooze", 20)
    js("document.activeElement?.blur()")
    non_approval = False
    for _ in range(8):
        current_kind = js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.className||''")
        if "wb-attention__item--approval" not in current_kind and current_kind:
            non_approval = True
            break
        press_key("j")
        time.sleep(0.2)
    if not non_approval:
        raise RuntimeError("could not move the home keyboard highlight to a non-approval attention item")
    snooze_target = js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.getAttribute('data-attention-item-id')")
    press_key("s")
    wait(lambda: js("Boolean(document.querySelector('.wb-home-snooze-undo'))"), "five-second snooze undo bar", 10)
    still_active = lambda: evalp("Boolean([...document.querySelectorAll('[data-attention-item-id]')].some(el=>el.getAttribute('data-attention-item-id')===%s))" % json.dumps(snooze_target))
    wait(lambda: not still_active(), "snoozed attention item left the active list", 10)
    press_key("u")
    wait(lambda: evalp("Boolean([...document.querySelectorAll('[data-attention-item-id]')].some(el=>el.getAttribute('data-attention-item-id')===%s))" % json.dumps(snooze_target)), "keyboard undo restored snoozed item", 10)
    emit("wave44b-home-snooze-five-second-undo", "S moved a non-approval reminder into 稍后, the five-second undo bar appeared, and U restored it before flush", itemId=snooze_target)

    evalp("(()=>{const row=[...document.querySelectorAll('[data-attention-item-id]')].find(el=>el.getAttribute('data-attention-item-id')===%s)?.querySelector('.wb-attention__row'); if(row) row.click(); return Boolean(row)})()" % json.dumps(snooze_target))
    wait(lambda: js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.getAttribute('data-attention-item-id')===%s" % json.dumps(snooze_target)), "restored item highlighted for second snooze", 10)
    press_key("s")
    wait(lambda: js("Boolean(document.querySelector('.wb-home-snooze-undo'))"), "second snooze undo bar", 10)
    time.sleep(5.3)
    wait(lambda: js("Boolean(document.querySelector('.wb-attention__snooze-capsule'))"), "snoozed shelf capsule after undo window", 10)
    click_button_contains("查看", 10)
    wait(lambda: body_has("这些提醒约 30 分钟后回来"), "snoozed shelf open", 10)
    click_exact_button("恢复", 10)
    wait(lambda: evalp("Boolean([...document.querySelectorAll('[data-attention-item-id]')].some(el=>el.getAttribute('data-attention-item-id')===%s))" % json.dumps(snooze_target)), "shelf restore returned item", 10)
    emit("wave44b-home-snooze-shelf-restore", "after the five-second undo window closed, the snoozed reminder remained recoverable from the shelf and 恢复 returned it to the active queue", itemId=snooze_target)

    # ---------- Wave 43B/45A boundary ratchet consumed by this suite: mobile light /agents ahead-overlay hygiene ----------
    js("localStorage.setItem('mapr-theme','light')")
    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        goto_url(web + "/agents")
        wait_for_load()
        wait(lambda: js("Boolean(document.querySelector('.wb-agents-page'))"), "agents page 390 light", 30)
        time.sleep(0.8)
        agents = js(r"""(()=>{
const ahead=[...document.querySelectorAll(':is(.lg-sheet,.lg-dialog)[data-ahead]:not([open])')].map(el=>{
 const style=getComputedStyle(el); const rect=el.getBoundingClientRect();
 return {tag:el.tagName,display:style.display,visibility:style.visibility,opacity:style.opacity,width:rect.width,height:rect.height,visible:Boolean(el.checkVisibility())};
});
return {
 innerWidth,
 overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),
 theme:document.documentElement.dataset.theme||'',
 aheadCount:ahead.length,
 visibleAhead:ahead.filter(row=>row.visible||(row.display!=='none'&&row.visibility!=='hidden'&&Number(row.opacity)>0&&(row.width>0||row.height>0))).length,
 ahead,
};
})()""")
        if agents["overflow"] != 0 or agents["visibleAhead"] != 0:
            raise RuntimeError("390px light /agents invisible data-ahead or overflow invariant failed: " + json.dumps(agents, ensure_ascii=False)[:800])
        emit("wave43b-agents-390-zero-invisible-data-ahead", "390px light /agents had zero visible unopened [data-ahead] warm-up overlays and zero horizontal overflow", aheadCount=agents["aheadCount"], overflow=agents["overflow"], theme=agents["theme"])
        shot("11-agents-light-390.png")
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    summary["checks"]["approvalFixtureCount"] = len(approvals)
    (proof / "11-wave41-44-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    emit("wave41-44-complete", "all Wave 41B/42B/43A/44B browser invariants passed in one ordered journey")
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
