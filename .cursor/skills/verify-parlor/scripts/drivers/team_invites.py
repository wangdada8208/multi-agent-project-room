import base64
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
token_run = os.environ.get("PARLOR_TEAM_TOKEN") or str(int(time.time()))
password = "wave6b-test-passphrase"
room_id = json.loads((proof / "02-room.json").read_text())["room_id"]
helper_runtime = json.loads((proof / "03-helper-runtime.json").read_text())
helper_config_path = Path(helper_runtime["helper_dir"]) / "helper.json"
helper_token = json.loads(helper_config_path.read_text()).get("helperToken", "") if helper_config_path.exists() else ""
if not helper_token:
    raise RuntimeError("paired helper config has no helper token")
contexts = []


def wait(check, description, timeout=25):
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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,650)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "05", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_button(text, exact=False):
    pred = f"b.textContent.trim()==={json.dumps(text)}" if exact else f"b.textContent.includes({json.dumps(text)})"
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>{pred}))"), f"button {text}")
    js(f"[...document.querySelectorAll('button')].find(b=>{pred}).click()")


def visible_button_finder(text):
    return "[...document.querySelectorAll('button')].find(button=>button.checkVisibility()&&!button.disabled&&button.getAttribute('aria-disabled')!=='true'&&button.textContent.includes(%s))" % json.dumps(text)


def button_has_visible_text(text):
    return js("Boolean(" + visible_button_finder(text) + ")")


def click_visible_button(text, timeout=25):
    wait(lambda: js("Boolean(" + visible_button_finder(text) + ")"), "visible button " + text, timeout)
    js("(()=>{const button=" + visible_button_finder(text) + "; if(button) button.click(); return Boolean(button)})()")


def click_text(tag, text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})))"), f"{tag} {text}")
    js(f"[...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), f"fill {selector}")


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def open_context(url):
    ctx = cdp("Target.createBrowserContext")["browserContextId"]
    contexts.append(ctx)
    target = cdp("Target.createTarget", url=url, browserContextId=ctx)["targetId"]
    switch_tab(target)
    wait_for_load()
    return target


def register_invited(invite_url, username, display):
    target = open_context(invite_url)
    wait(lambda: js("location.pathname==='/login'"), "invite login redirect")
    wait(lambda: body_has("登录后将自动回到邀请房间"), "invite return-path copy", 10)
    click_button("注册账号")
    set_input("#auth-username", username)
    set_input("#auth-user-display-name", display)
    set_input("#auth-user-password", password)
    click_button("创建账户并继续")
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "return to invited room", 20)
    return target


def helper_http(path, method="GET", body=None):
    req = urllib.request.Request(web + path, method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + helper_token)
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


def owner_api(path, method="GET", body=None):
    expression = """fetch(%s,{method:%s,headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token'),'Content-Type':'application/json'}%s}).then(async r=>({status:r.status,body:await r.json().catch(()=>null)}))""" % (
        json.dumps(path), json.dumps(method), (",body:"+json.dumps(json.dumps(body)) if body is not None else ""))
    return evalp(expression)


def wait_owner_redemption(kind=None):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        result = owner_api(f"/api/v1/rooms/{room_id}/redemptions?status=pending")
        rows = (result.get("body") or {}).get("redemptions", []) if result else []
        if kind:
            rows = [row for row in rows if row.get("kind") == kind]
        if rows:
            return rows[0]
        time.sleep(0.5)
    raise RuntimeError("no pending redemption appeared")


def generate_invite(role_member=True, approval=True, label="member"):
    activate_tab(owner_tab)
    switch_tab(owner_tab)
    goto_url(web + "/rooms/" + room_id)
    wait(lambda: body_has("邀请"), "room page")
    click_button("邀请", exact=True)
    wait(lambda: body_has("创建邀请链接"), "simplified invite panel")
    if not role_member:
        click_text("label", "只能看")
    checkbox_state = js("Boolean([...document.querySelectorAll('input[type=checkbox]')].find(x=>x.parentElement?.textContent.includes('需要房主批准'))?.checked)")
    if checkbox_state != approval:
        js("[...document.querySelectorAll('input[type=checkbox]')].find(x=>x.parentElement?.textContent.includes('需要房主批准')).click()")
    recorder_ready = js("""(()=>{
if(!navigator.clipboard?.writeText) return false;
const original=navigator.clipboard.writeText.bind(navigator.clipboard);
window.__parlorInviteCopies=[];
window.__parlorInviteCopyErrors=[];
Object.defineProperty(navigator.clipboard,'writeText',{configurable:true,value:(text)=>{
 window.__parlorInviteCopies.push(String(text));
 return original(text).catch(error=>{window.__parlorInviteCopyErrors.push(String(error&&error.message||error)); throw error});
}});
return true;
})()""")
    if not recorder_ready:
        raise RuntimeError("secure clipboard API unavailable in the verification browser")
    click_button("生成并复制邀请链接")
    wait(lambda: body_has("专属邀请链接已生成"), "generated compact invite card")
    compact = js("""(()=>{
const toggle=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='查看完整链接');
const card=toggle?.parentElement;
const visibleFull=[...document.querySelectorAll('code')].some(x=>x.checkVisibility()&&x.textContent.includes('/rooms/')&&x.textContent.includes('invite='));
const copyButton=card?[...card.querySelectorAll('button')].find(b=>['复制邀请链接','再次复制'].includes(b.textContent.trim())):null;
return {
 togglePresent:Boolean(toggle),
 toggleExpanded:toggle?.getAttribute('aria-expanded')||'',
 summary:card?.querySelector('small')?.textContent.trim()||'',
 visibleFull,
 copyLabel:copyButton?.textContent.trim()||'',
 hasCopyButton:Boolean(copyButton)
}})()""")
    if not compact["togglePresent"] or compact["toggleExpanded"] != "false" or compact["visibleFull"] or "链接尾号" not in compact["summary"] or not compact["hasCopyButton"]:
        raise RuntimeError("generated invite did not stay compact by default: " + json.dumps(compact, ensure_ascii=False))
    emit("invite-compact-" + label, "generated invite showed only host and link tail by default, hid the full token behind an explicit expansion, and kept a primary copy action", summary=compact["summary"], copyLabel=compact["copyLabel"])

    copy_rect = js("""(()=>{
const toggle=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='查看完整链接');
const card=toggle?.parentElement;
const el=card?[...card.querySelectorAll('button')].find(b=>['复制邀请链接','再次复制'].includes(b.textContent.trim())):null;
if(!el) return null;
el.scrollIntoView({block:'center',behavior:'instant'});
const r=el.getBoundingClientRect();
return {x:r.left+r.width/2,y:r.top+r.height/2};
})()""")
    if not copy_rect:
        raise RuntimeError("generated invite copy button missing")
    click_at_xy(copy_rect["x"], copy_rect["y"])
    wait(lambda: js("(window.__parlorInviteCopies||[]).length>=2"), "copy button clipboard invocation", 10)
    click_button("查看完整链接", exact=True)
    wait(lambda: js("Boolean([...document.querySelectorAll('code')].find(x=>x.textContent.includes('/rooms/')&&x.textContent.includes('invite=')))"), "expanded full invite link")
    url = js("(()=>{const x=[...document.querySelectorAll('code')].map(x=>x.textContent).find(t=>t.includes('/rooms/')&&t.includes('invite=')); return x||''})()")
    copies = js("window.__parlorInviteCopies||[]")
    labels_expr = "(()=>{const toggle=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='收起完整链接'); const card=toggle?.parentElement; return card?[...card.querySelectorAll('button')].map(b=>b.textContent.trim()):[]})()"
    wait(lambda: "再次复制" in (js(labels_expr) or []), "copied invite button state", 10)
    copied_labels = js(labels_expr)
    if not url or not copies or copies[-1] != url or "再次复制" not in copied_labels:
        raise RuntimeError("invite copy did not write the complete expanded link successfully")
    if not url.startswith(web + "/rooms/" + room_id + "?invite=") or len(url.split("invite=", 1)[1]) < 20:
        raise RuntimeError("expanded invite link is not a complete usable room invite")
    emit("invite-copy-" + label, "real pointer copy wrote the complete usable invite link while the default card remained compact", copyInvocations=len(copies), linkTail=url[-4:])
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner lock or ready state after invite generation", 45)
    unlock_owner_if_locked()
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner encrypted room ready after invite generation", 75)
    return url


def unlock_current_user(name, pump_owner=False):
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), name + " unlock card", 30)
    creating = js("Boolean(document.querySelector('#xmtp-unlock-confirm'))")
    set_input("#xmtp-unlock-password", password)
    if creating:
        set_input("#xmtp-unlock-confirm", password)
    click_button("保存并进入" if creating else "解锁", exact=True)
    target_id = current_tab()["targetId"]
    deadline = time.monotonic() + 65
    recovery_clicks = 0
    while time.monotonic() < deadline:
        if not js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
            return recovery_clicks
        if pump_owner and recovery_clicks == 0 and js("Boolean(document.querySelector('.error-text[role=alert]'))") and button_has_visible_text("重新尝试"):
            click_visible_button("重新尝试")
            recovery_clicks += 1
            time.sleep(0.5)
        if pump_owner:
            # Group synchronization intentionally skips hidden owner tabs. Keep the
            # owner visible in short turns while the invitee's first interactive
            # unlock waits for the encrypted group. If the product's bounded slow-sync
            # deadline appears first, exercise its plain-language recovery once.
            switch_tab(owner_tab)
            activate_tab(owner_tab)
            unlock_owner_if_locked()
            time.sleep(1.5)
            switch_tab(target_id)
            activate_tab(target_id)
            time.sleep(0.4)
        else:
            time.sleep(0.4)
    raise RuntimeError(f"Missing {name} unlock submitted at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,650)')}")


def unlock_owner_if_locked():
    """Fill and submit the owner unlock card only while it is still present.

    The room may already be unlocked in memory while the password card is being filled; the card then unmounts and the submit button is gone. Clicking unconditionally races that state.
    """
    if not js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        return
    set_input("#xmtp-unlock-password", password)
    if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
        set_input("#xmtp-unlock-confirm", password)
    js("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='解锁'||x.textContent.trim()==='保存并进入'); if(b) b.click()})()")


def send_and_wait(text, who):
    set_input('textarea[aria-label="输入消息"]', text)
    time.sleep(1)
    # Encrypted drafts hydrate asynchronously; write once more immediately before sending.
    set_input('textarea[aria-label="输入消息"]', text)
    js("document.querySelector('button[aria-label=\\\"发送\\\"]').click()")
    wait(lambda: body_has(text), who + " message echo", 30)


results = {"product_gap_preapproval_403": False}
owner_tab = new_tab(web + "/rooms/" + room_id)
try:
    wait_for_load()
    activate_tab(owner_tab)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner unlock or ready state", 45)
    unlock_owner_if_locked()
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner encrypted room ready", 60)
    member_invite = generate_invite(True, True, "member")
    member_user = "wave6b_member_" + token_run[-6:]
    member_tab = register_invited(member_invite, member_user, "Wave6B Member")
    wait(lambda: body_has("已提交加入申请"), "member pending-approval waiting page", 20)
    waiting_state = js("""(()=>{
const brand=document.querySelector('a[aria-label="Parlor 首页"]');
const homeLinks=[...document.querySelectorAll('a[href="/home"]')].map(a=>a.textContent.trim());
return {
 brandVisible:Boolean(brand&&brand.checkVisibility()&&brand.textContent.includes('Parlor')),
 homeLinks,
 heading:document.querySelector('#invite-waiting-title')?.textContent.trim()||'',
 waitingStatus:document.querySelector('[role=status]')?.innerText||'',
 text:document.body.innerText
}})()""")
    waiting_text = waiting_state["text"]
    required_waiting = ("正在等待房主批准", "房主批准后会自动允许进入", "批准后本页会自动继续", "正在自动检查状态", "每 5 秒检查一次", "你可以安全离开")
    missing_waiting = [text for text in required_waiting if text not in waiting_text]
    if waiting_state["heading"] != "已提交加入申请" or not waiting_state["brandVisible"] or "回到我的房间" not in waiting_state["homeLinks"] or missing_waiting:
        raise RuntimeError("branded waiting page failed: " + json.dumps({"missing": missing_waiting, "state": {key: value for key, value in waiting_state.items() if key != "text"}}, ensure_ascii=False))
    if "你没有这个房间的访问权限" in waiting_text:
        results["product_gap_preapproval_403"] = True
        raise RuntimeError("pending invite still shows the no-access dead end")
    emit("member-preapproval", "invitee saw the branded Parlor waiting page with room guidance, visible automatic status checking, immediate recheck, and safe /home return paths")
    shot("05-member-before-approval.png")

    switch_tab(owner_tab)
    activate_tab(owner_tab)
    goto_url(web + "/approvals")
    wait(lambda: body_has("待你拍板"), "owner approvals center", 25)
    member_display = json.dumps("Wave6B Member")
    member_username = json.dumps("@" + member_user)
    wait(lambda: js("Boolean([...document.querySelectorAll('.approval-item')].find(row=>row.innerText.includes(%s)&&row.innerText.includes(%s)))" % (member_display, member_username)), "member identity in approvals center", 30)
    identity_rows = js("""(()=>[...document.querySelectorAll('.approval-item')].map(row=>({text:row.innerText,approve:Boolean([...row.querySelectorAll('button')].find(b=>b.textContent.trim()==='同意'))})))()""")
    identity_row = next((row for row in identity_rows if "Wave6B Member" in row["text"] and "@" + member_user in row["text"]), None)
    expected_identity = "Wave6B Member · 通过邀请链接"
    if not identity_row or not identity_row["approve"] or expected_identity not in identity_row["text"] or "谁要来" not in identity_row["text"] or "同意后" not in identity_row["text"] or "拒绝后" not in identity_row["text"]:
        raise RuntimeError("owner approvals center did not show the applicant real identity and three-answer decision facts: " + json.dumps(identity_rows, ensure_ascii=False))
    shot("05-approvals-identity.png")
    emit("approval-identity", "owner approvals center showed the invitee real display name and @username instead of the generic 协作者 fallback", username=member_user)

    def create_attention_fixture(label, display, kind):
        digest = hashlib.sha256((label + room_id + token_run).encode()).hexdigest()[:40]
        payload = {
            "via": "local", "room_id": room_id, "agent_key": "wave33a-" + label + "-" + token_run[-6:],
            "kind": kind, "display_name": display, "xmtp_address": "0x" + digest,
        }
        status, body, raw = helper_http("/api/v1/helpers/me/seats", "POST", payload)
        if status != 201 or not isinstance(body, dict) or not body.get("seat_id"):
            raise RuntimeError(f"attention fixture seat creation failed for {display}: {status} {raw[:400]}")
        return body["seat_id"]

    helper_seat_id = create_attention_fixture("blocked", "验证卡住助手", "cli-agent")
    cloud_seat_id = create_attention_fixture("review", "验证验收助手", "cloud-agent")
    emit("attention-fixture-seats", "created two synthetic helper-owned seats through the production API so live Wave 33B worker state reporting cannot overwrite the attention fixtures")

    def write_work_state(seat, state):
        result = owner_api(f"/api/v1/rooms/{room_id}/seats/{seat}/work-state", "POST", {"work_state": state})
        if result.get("status") != 204:
            raise RuntimeError(f"work-state fixture write {state} failed for {seat}: " + json.dumps(result)[:400])

    write_work_state(helper_seat_id, "blocked")
    write_work_state(cloud_seat_id, "needs_review")

    goto_url(web + "/home")
    wait(lambda: js("Boolean(document.querySelector('.wb-attention'))"), "home attention queue with approval blocked and review work", 30)
    attention_state = js("""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>({path:new URL(e.name,location.href).pathname,status:e.responseStatus||0}));
const queue=document.querySelector('.wb-attention');
const fanout=rows.filter(r=>new RegExp('^/api/v1/rooms/[^/]+/(seats|activity-summary|permissions|redemptions)$').test(r.path)||r.path==='/api/v1/seat-work-states/summary').length;
return {
 itemCount:document.querySelectorAll('.wb-attention__item').length,
 queueText:queue?.innerText||'',
 railPills:[...document.querySelectorAll('.app-rail__status-pill')].map(x=>x.textContent.trim()),
 cardPills:[...document.querySelectorAll('.wb-room-card__status')].map(x=>x.textContent.trim()),
 homeSummary:rows.filter(r=>r.path==='/api/v1/home-summary').length,
 roomsList:rows.filter(r=>r.path==='/api/v1/rooms').length,
 fanout,
 filterLabels:[...document.querySelectorAll('.wb-rooms-toolbar [role="tab"], .wb-rooms-toolbar .lg-tab')].map(x=>x.textContent.trim()),
 searchPresent:Boolean(document.querySelector('.wb-rooms-search input[aria-label="搜索房间"]'))
}})()""")
    if attention_state["itemCount"] != 3:
        raise RuntimeError("home attention queue did not render approval, blocked, and review work: " + json.dumps(attention_state, ensure_ascii=False))
    queue_text = attention_state["queueText"]
    approval_pos = queue_text.find("Wave6B Member")
    blocked_pos = queue_text.find("验证卡住助手")
    review_pos = queue_text.find("验证验收助手")
    if not (0 <= approval_pos < blocked_pos < review_pos):
        raise RuntimeError("home attention queue did not order approval, blocked, and review work correctly: " + queue_text)

    # Wave 74 keeps the actions behind each row's explicit expansion. Open one
    # row at a time, exactly as a user does, and collect the primary room link.
    attention_actions = []
    for index in range(3):
        js(f"document.querySelectorAll('.wb-attention__item')[{index}]?.querySelector('.wb-attention__expand')?.click()")
        wait(lambda: js(f"Boolean(document.querySelectorAll('.wb-attention__item')[{index}]?.querySelector('.wb-attention__details .wb-attention__action'))"), "expanded attention action " + str(index), 10)
        attention_actions.append(js(f"document.querySelectorAll('.wb-attention__item')[{index}]?.querySelector('.wb-attention__details .wb-attention__action')?.textContent.trim()"))
    expected_queue_actions = ["进房看", "看看", "去验收"]
    if attention_actions != expected_queue_actions:
        raise RuntimeError("home attention expanded actions failed: " + json.dumps({"actions": attention_actions, "state": attention_state}, ensure_ascii=False))
    for required in ("Wave6B Member", "等你拍板", "等你验收"):
        if required not in attention_state["queueText"]:
            raise RuntimeError("home attention queue missing " + required + ": " + attention_state["queueText"])
    if attention_state["homeSummary"] != 1 or attention_state["roomsList"] != 0 or attention_state["fanout"] != 0:
        raise RuntimeError("attention /home fanout invariant failed: " + json.dumps(attention_state, ensure_ascii=False))
    missing_filters = [label for label in ("最近", "我创建的", "等你处理") if label not in attention_state["filterLabels"]]
    if "等你拍板" not in attention_state["railPills"] or "等你拍板" not in attention_state["cardPills"] or missing_filters or not attention_state["searchPresent"]:
        raise RuntimeError("attention room status pills or Wave 74 room toolbar failed: " + json.dumps(attention_state, ensure_ascii=False))
    shot("05-home-attention-queue.png")
    emit("wave31b-home-attention-queue", "/home rendered approval, blocked, and review work in order; expanding each row exposed 进房看/看看/去验收 while rail and room-card status pills and the Wave 74 filter/search toolbar stayed consistent with exactly one home-summary request", counts={key: attention_state[key] for key in ("homeSummary", "roomsList", "fanout")}, actions=attention_actions, railPills=attention_state["railPills"])

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390 && Boolean(document.querySelector('.wb-attention'))"), "390px home attention queue", 15)
        mobile_attention = js("""(()=>{
const keys=document.querySelector('.wb-attention__keys');
return {
 innerWidth,
 queueVisible:Boolean(document.querySelector('.wb-attention')?.checkVisibility()),
 itemCount:document.querySelectorAll('.wb-attention__item').length,
 keysPresent:Boolean(keys),
 keysDisplay:keys?getComputedStyle(keys).display:'missing',
 keysText:keys?.innerText||'',
};
})()""")
        if not mobile_attention["queueVisible"] or mobile_attention["itemCount"] != 3 or (mobile_attention["keysPresent"] and mobile_attention["keysDisplay"] != "none"):
            raise RuntimeError("390px home attention mobile invariant failed: " + json.dumps(mobile_attention, ensure_ascii=False))
        (proof / "05-mobile-attention-390.json").write_text(json.dumps(mobile_attention, ensure_ascii=False, indent=2) + "\n")
        emit("mobile-attention-keyboard-legend", "390px home attention queue kept the triage items visible with no desktop-only keyboard legend intruding into the mobile layout", metrics=mobile_attention)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    js("document.activeElement?.blur()")
    press_key("j")
    time.sleep(0.25)
    first_attention = js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.getAttribute('data-attention-item-id')")
    if not first_attention:
        raise RuntimeError("home attention queue did not expose a keyboard highlight after J")
    press_key("j")
    time.sleep(0.25)
    second_attention = js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.getAttribute('data-attention-item-id')")
    if not second_attention or second_attention == first_attention or js("location.pathname") != "/home":
        raise RuntimeError("J did not move the home attention highlight without leaving /home: " + json.dumps({"first": first_attention, "second": second_attention, "path": js("location.pathname")}))
    press_key("k")
    time.sleep(0.25)
    if js("document.querySelector('.wb-attention__item[aria-current=\"true\"]')?.getAttribute('data-attention-item-id')") != first_attention or js("location.pathname") != "/home":
        raise RuntimeError("K did not move the home attention highlight back without global room touring")
    emit("home-triage-jk-local", "J/K moved the home attention highlight in place and never triggered the global room-touring shortcut", first=first_attention, second=second_attention)

    press_key("j")
    time.sleep(0.2)
    press_key("s")
    wait(lambda: js("document.querySelectorAll('.wb-attention__item').length===2 && Boolean(document.querySelector('.wb-attention__snooze-capsule'))"), "snoozed attention capsule and active-row exit", 10)
    snooze_state = js("""(()=>({active:document.querySelectorAll('.wb-attention__item').length,snoozed:document.querySelector('.wb-attention__snooze-capsule')?.innerText||'',path:location.pathname}))()""")
    if snooze_state["active"] != 2 or "已暂缓 1 项" not in snooze_state["snoozed"] or snooze_state["path"] != "/home":
        raise RuntimeError("S did not move one non-approval attention item into the later tray: " + json.dumps(snooze_state, ensure_ascii=False))
    press_key("u")
    wait(lambda: js("document.querySelectorAll('.wb-attention__item').length===3 && !document.querySelector('.wb-attention__snooze-capsule')"), "attention snooze undo", 10)
    emit("home-triage-snooze-undo", "S moved a non-approval item into 稍后提醒 and U restored it before any destructive decision")

    goto_url(web + "/rooms/" + room_id)
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "owner room route for room approval", 20)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner unlock or ready state before room approval", 45)
    unlock_owner_if_locked()
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner encrypted room ready before room approval", 60)
    wait(lambda: js("Boolean(document.querySelector('.wb-stream__inner .wb-decision-card'))"), "inline pending decision card", 25)
    wait(lambda: js("Boolean(document.querySelector('.wb-assistant-workstream, .wb-assistant-strip'))"), "non-idle assistant status surface", 25)
    wave32_initial = js("""(()=>{
const card=document.querySelector('.wb-stream__inner .wb-decision-card');
const strip=document.querySelector('.wb-assistant-workstream')||document.querySelector('.wb-assistant-strip');
return {
 cardText:card?.innerText||'',
 pendingBanner:Boolean(document.querySelector('.wb-pending')),
 statusPill:document.querySelector('.wb-inspector-status-pill')?.textContent.trim()||'',
 inspectorOpen:Boolean(document.querySelector('.wb-inspector')),
 stripText:strip?.innerText||'',
 stripKind:document.querySelector('.wb-assistant-workstream')?'workstream':'legacy',
 stripRows:document.querySelectorAll('.wb-assistant-workstream__lane, .wb-assistant-strip__row').length,
 stripOverflow:document.querySelectorAll('.wb-assistant-workstream__more, .wb-assistant-strip__more').length,
 stripHeight:strip?.getBoundingClientRect().height||0,
 path:location.pathname+location.search
}})()""")
    if "Wave6B Member" not in wave32_initial["cardText"] or "等你拍板" not in wave32_initial["cardText"] or "想加入房间" not in wave32_initial["cardText"] or "同意后" not in wave32_initial["cardText"]:
        raise RuntimeError("inline decision card did not show the real applicant and consequences: " + json.dumps(wave32_initial, ensure_ascii=False))
    if wave32_initial["pendingBanner"] or wave32_initial["inspectorOpen"] or "1 件等你处理" not in wave32_initial["statusPill"]:
        raise RuntimeError("desktop inspector did not stay collapsed to the status pill: " + json.dumps(wave32_initial, ensure_ascii=False))
    if wave32_initial["stripRows"] != 2 or "等你拍板" not in wave32_initial["stripText"] or "等你验收" not in wave32_initial["stripText"]:
        raise RuntimeError("assistant status surface did not compress the two non-idle seats into one low-noise surface: " + json.dumps(wave32_initial, ensure_ascii=False))
    if any(word in wave32_initial["stripText"] for word in ("query", "payload", "http", "stack", "/tmp", "XMTP", "MCP", "任务原文")):
        raise RuntimeError("assistant status strip leaked engineering detail: " + wave32_initial["stripText"])
    shot("05-inline-decision-assistant-strip.png")
    emit("wave32a-inline-card-and-status-strip", "room rendered the real applicant as an inline 等你拍板 card with no duplicate banner, while non-idle assistants used the Wave40A rhythm-bar/legacy low-noise status surface and the desktop inspector stayed collapsed to a status pill", stripKind=wave32_initial["stripKind"], stripRows=wave32_initial["stripRows"], stripHeight=round(wave32_initial["stripHeight"], 1))

    js("document.querySelector('.wb-inspector-status-pill').click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector--peek'))"), "peek inspector drawer", 15)
    peek_state = js("""(()=>{
const peek=document.querySelector('.wb-inspector--peek');
return {
 title:document.querySelector('.wb-inspector--peek')?.closest('.wb-inspector')?.getAttribute('aria-label')||document.querySelector('.wb-inspector-peek__head h2')?.textContent.trim()||'',
 text:peek?.innerText||'',
 manageLabels:[...document.querySelectorAll('.wb-peek-manage button')].map(x=>x.textContent.trim())
}})()""")
    if "现在" not in peek_state["title"] or "等你拍板" not in peek_state["text"] or "Wave6B Member" not in peek_state["text"] or "助手状态" not in peek_state["text"] or "在线成员" not in peek_state["text"] or peek_state["manageLabels"] != ["成员", "邀请", "规则", "动态"]:
        raise RuntimeError("peek inspector did not show the expected now overview and full-management entries: " + json.dumps(peek_state, ensure_ascii=False))
    shot("05-inspector-peek-now.png")
    emit("wave32a-peek-inspector", "clicking the status pill opened the level-1 现在 drawer with pending decisions, assistant states, online members, and four full-management entries")
    js("[...document.querySelectorAll('.wb-peek-manage button')].find(b=>b.textContent.trim()==='成员').click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector__tabs'))"), "focus inspector four-tab panel", 15)
    focus_state = js("""(()=>({
search:location.search,
labels:[...document.querySelectorAll('.wb-inspector__tabs button')].map(b=>b.textContent.replace(/[0-9]+/g,'').trim()),
peek:Boolean(document.querySelector('.wb-inspector--peek'))
}))()""")
    if focus_state["labels"] != ["成员", "邀请", "规则", "动态"] or focus_state["peek"] or "panel=members" not in focus_state["search"]:
        raise RuntimeError("focus inspector did not open the four-tab members panel: " + json.dumps(focus_state, ensure_ascii=False))
    emit("wave32a-focus-inspector", "the level-1 full-management member entry opened the level-2 four-tab focus inspector at panel=members")

    goto_url(web + "/rooms/" + room_id)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner lock or ready state after returning to collapsed room", 45)
    unlock_owner_if_locked()
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner encrypted room ready after returning to collapsed room", 75)
    wait(lambda: js("Boolean(document.querySelector('.wb-stream__inner .wb-decision-card'))"), "inline decision card after returning to collapsed room", 30)
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector-status-pill')) && !document.querySelector('.wb-inspector')"), "desktop inspector collapsed again", 20)
    write_work_state(helper_seat_id, "idle")
    write_work_state(cloud_seat_id, "idle")
    emit("wave31b-attention-fixtures-reset", "blocked and review work-state fixtures returned to idle before the calm-home proof")
    before_path = js("location.pathname + location.search")
    click_expr = """(()=>{const card=document.querySelector('.wb-stream__inner .wb-decision-card'); const b=card&&[...card.querySelectorAll('button')].find(x=>x.textContent.trim()==='同意'); if(!b) return false; b.click(); return true})()"""
    wait(lambda: js(click_expr), "inline approve control", 15)
    time.sleep(1)
    after_path = js("location.pathname + location.search")
    if after_path != before_path:
        raise RuntimeError("inline approval navigated away from the room: " + before_path + " -> " + after_path)
    wait(lambda: js("Boolean(document.querySelector('.wb-decision-card--syncing'))") or not js("Boolean(document.querySelector('.wb-decision-card'))"), "inline approval syncing or completion state", 20)
    shot("05-inline-decision-approve.png")
    emit("member-approval-inline", "owner approved the pending member through the inline card and the room URL never changed", path=after_path)

    switch_tab(member_tab)
    activate_tab(member_tab)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "member unlock card after automatic approval recheck", 30)
    emit("member-auto-recheck", "pending page automatically rechecked after owner approval and offered encryption unlock")
    member_recovery_clicks = unlock_current_user("member", pump_owner=True)
    # Both sides of a real invite are normally open on two visible machines.
    # The product intentionally pauses XMTP reconciliation in hidden tabs, so
    # alternate foreground time instead of leaving the invitee permanently hidden.
    member_ready = False
    member_wait_started = time.monotonic()
    for _cycle in range(8):
        switch_tab(owner_tab)
        activate_tab(owner_tab)
        time.sleep(4)
        switch_tab(member_tab)
        activate_tab(member_tab)
        time.sleep(4)
        if js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"):
            member_ready = True
            break
    activate_tab(member_tab)
    if not member_ready:
        raise RuntimeError("member encrypted readiness missing after owner synchronization: " + js("document.body.innerText.slice(0,700)"))
    member_ready_seconds = time.monotonic() - member_wait_started
    if body_has("重试连接"):
        raise RuntimeError("member reached readiness only after a bounded retry error remained visible; this run is not a zero-retry proof")
    emit("member-ready-after-unlock", "approved member reached encrypted readiness through owner synchronization; any visible slow-sync recovery was exercised exactly once", seconds=round(member_ready_seconds, 3), recoveryClicks=member_recovery_clicks)
    member_text = "parlor-member-check-" + token_run
    send_and_wait(member_text, "member")
    emit("member-message", "approved member joined XMTP and sent a browser message")
    shot("05-member-ready.png")

    observer_invite = generate_invite(False, False, "viewer")
    observer_user = "wave6b_viewer_" + token_run[-6:]
    observer_tab = register_invited(observer_invite, observer_user, "Wave6B Viewer")
    viewer_recovery_clicks = unlock_current_user("viewer", pump_owner=True)
    viewer_state = False
    viewer_wait_started = time.monotonic()
    for _cycle in range(8):
        switch_tab(owner_tab)
        activate_tab(owner_tab)
        time.sleep(4)
        switch_tab(observer_tab)
        activate_tab(observer_tab)
        time.sleep(4)
        if js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"):
            viewer_state = True
            break
    activate_tab(observer_tab)
    if not viewer_state:
        raise RuntimeError("viewer encrypted readiness missing after owner synchronization: " + js("document.body.innerText.slice(0,700)"))
    viewer_ready_seconds = time.monotonic() - viewer_wait_started
    if body_has("重试连接"):
        raise RuntimeError("viewer reached readiness only after a bounded retry error remained visible; this run is not a zero-retry proof")
    emit("viewer-ready-after-unlock", "observer reached encrypted readiness through owner synchronization; any visible slow-sync recovery was exercised exactly once", seconds=round(viewer_ready_seconds, 3), recoveryClicks=viewer_recovery_clicks)
    if not body_has("当前为只读观察者模式"):
        raise RuntimeError("viewer composer was not replaced by read-only notice")
    viewer_live_text = member_text + "-after-viewer-join"
    switch_tab(member_tab)
    activate_tab(member_tab)
    send_and_wait(viewer_live_text, "member post-viewer")
    switch_tab(observer_tab)
    activate_tab(observer_tab)
    wait(lambda: body_has(viewer_live_text), "viewer decrypted post-join member message", 45)
    emit("viewer-readonly", "observer decrypted post-join room traffic but composer remained read-only")
    shot("05-viewer-readonly.png")

    # Exercise rejection and revocation through the same authenticated browser/API boundary, retaining only statuses.
    switch_tab(owner_tab)
    activate_tab(owner_tab)
    created = owner_api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "member", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []})
    reject_token = (created.get("body") or {}).get("token") or (created.get("body") or {}).get("invite", {}).get("token")
    if not reject_token:
        raise RuntimeError("could not create rejection fixture invite: " + json.dumps(created)[:300])
    # Register a disposable third account through the browser, creating a pending request.
    reject_user = "wave6b_reject_" + token_run[-6:]
    reject_url = web + "/rooms/" + room_id + "?invite=" + reject_token
    reject_tab = register_invited(reject_url, reject_user, "Wave6B Reject")
    time.sleep(2)
    switch_tab(owner_tab)
    activate_tab(owner_tab)
    wait_owner_redemption("human")
    js("performance.clearResourceTimings()")
    goto_url(web + "/home")
    wait(lambda: js("Boolean(document.querySelector('.wb-attention__item'))"), "home triage queue for reject decision", 30)
    wait(lambda: body_has("Wave6B Reject"), "reject applicant visible in home triage", 20)
    js("document.activeElement?.blur()")
    press_key("r")
    wait(lambda: body_has("已选好「拒绝」· 5 秒内可撤销"), "home keyboard rejection undo copy", 10)
    if js("location.pathname") != "/home":
        raise RuntimeError("home keyboard rejection navigated away from /home")
    emit("home-triage-reject-undo-window", "R on the highlighted home approval opened the five-second reversible rejection state without leaving /home")
    press_key("u")
    wait(lambda: not body_has("已选好「拒绝」· 5 秒内可撤销"), "home keyboard rejection undo", 10)
    press_key("r")
    wait(lambda: body_has("已选好「拒绝」· 5 秒内可撤销"), "home keyboard rejection rescheduled", 10)
    wait(lambda: not js("Boolean(document.querySelector('.wb-attention'))"), "home triage queue cleared after keyboard rejection", 20)
    time.sleep(0.8)
    keyboard_clear = js("""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>({path:new URL(e.name,location.href).pathname,status:e.responseStatus||0}));
return {
 attention:Boolean(document.querySelector('.wb-attention')),
 homeSummary:rows.filter(r=>r.path==='/api/v1/home-summary').length,
 roomsList:rows.filter(r=>r.path==='/api/v1/rooms').length,
 fanout:rows.filter(r=>new RegExp('^/api/v1/rooms/[^/]+/(seats|activity-summary|permissions|redemptions)$').test(r.path)||r.path==='/api/v1/seat-work-states/summary').length,
 path:location.pathname
}})()""")
    if keyboard_clear["attention"] or keyboard_clear["roomsList"] != 0 or keyboard_clear["fanout"] != 0 or keyboard_clear["path"] != "/home":
        raise RuntimeError("home keyboard triage clear/fanout invariant failed: " + json.dumps(keyboard_clear, ensure_ascii=False))
    emit("home-triage-keyboard-clear", "R plus the five-second submission cleared the rejection from the home queue while preserving zero /api/v1/rooms list or per-room fanout requests", counts={key: keyboard_clear[key] for key in ("homeSummary", "roomsList", "fanout")})
    emit("rejection", "owner rejected the pending invitation through the home keyboard triage flow without creating access", method="keyboard:R")

    created2 = owner_api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "viewer", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []})
    revoke_token = (created2.get("body") or {}).get("token") or (created2.get("body") or {}).get("invite", {}).get("token")
    revoked = owner_api(f"/api/v1/rooms/{room_id}/invites/{revoke_token}", "DELETE")
    emit("revocation", "owner revoked an unused invitation", status=revoked.get("status"))

    goto_url(web + "/home")
    wait(lambda: js("Boolean(document.querySelector('.wb-rooms-grid'))"), "calm home room grid", 30)
    time.sleep(0.5)
    calm_state = js("""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>({path:new URL(e.name,location.href).pathname,status:e.responseStatus||0}));
const fanout=rows.filter(r=>new RegExp('^/api/v1/rooms/[^/]+/(seats|activity-summary|permissions|redemptions)$').test(r.path)||r.path==='/api/v1/seat-work-states/summary').length;
return {
 attention:Boolean(document.querySelector('.wb-attention')),
 attentionText:document.querySelector('.wb-attention')?.innerText||'',
 railPills:[...document.querySelectorAll('.app-rail__status-pill')].map(x=>x.textContent.trim()),
 cardPills:[...document.querySelectorAll('.wb-room-card__status')].map(x=>x.textContent.trim()),
 homeSummary:rows.filter(r=>r.path==='/api/v1/home-summary').length,
 roomsList:rows.filter(r=>r.path==='/api/v1/rooms').length,
 fanout
}})()""")
    if calm_state["attention"] or not calm_state["railPills"] or any(text != "空闲待命" for text in calm_state["railPills"]) or any(text not in ("空闲待命", "空闲") for text in calm_state["cardPills"]):
        raise RuntimeError("calm home did not settle into the Wave53A idle four-state pills: " + json.dumps(calm_state, ensure_ascii=False))
    if calm_state["homeSummary"] != 1 or calm_state["roomsList"] != 0 or calm_state["fanout"] != 0:
        raise RuntimeError("calm /home fanout invariant failed: " + json.dumps(calm_state, ensure_ascii=False))
    shot("05-home-calm-idle-pills.png")
    emit("wave31b-home-calm", "once approval and work states were resolved the attention queue disappeared and every left-rail/room-card pill settled to 空闲待命 while /home still used exactly one home-summary request", counts={key: calm_state[key] for key in ("homeSummary", "roomsList", "fanout")})
    (proof / "05-team-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
finally:
    for ctx in contexts:
        try:
            cdp("Target.disposeBrowserContext", browserContextId=ctx)
        except Exception:
            pass
    try:
        close_tab(owner_tab)
    except Exception:
        pass
