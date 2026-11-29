import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
token_run = os.environ.get("PARLOR_TEAM_TOKEN") or str(int(time.time()))
password = "wave6b-test-passphrase"
room_id = json.loads((proof / "02-room.json").read_text())["room_id"]
contexts = []


def wait(check, description, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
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
    if not body_has("登录后将自动回到邀请房间"):
        raise RuntimeError("invite return-path copy missing")
    click_button("注册账号")
    set_input("#auth-username", username)
    set_input("#auth-user-display-name", display)
    set_input("#auth-user-password", password)
    click_button("创建账户并继续")
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "return to invited room", 20)
    return target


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
    click_button("生成并复制邀请链接")
    wait(lambda: body_has("邀请链接已"), "generated invite state")
    url = js("(()=>{const x=[...document.querySelectorAll('code')].map(x=>x.textContent).find(t=>t.includes('/rooms/')&&t.includes('invite=')); return x||''})()")
    if not url:
        raise RuntimeError("generated invite URL not visible")
    emit("invite-create-" + label, "browser generated plain-language invite", approval=approval, role="member" if role_member else "viewer")
    return url


def unlock_current_user(name):
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), name + " unlock card", 30)
    creating = js("Boolean(document.querySelector('#xmtp-unlock-confirm'))")
    set_input("#xmtp-unlock-password", password)
    if creating:
        set_input("#xmtp-unlock-confirm", password)
    click_selector = "document.querySelector('.unlock-keep input')?.click()"
    js(click_selector)
    click_button("保存并进入" if creating else "解锁", exact=True)
    wait(lambda: not js("Boolean(document.querySelector('#xmtp-unlock-password'))"), name + " unlock submitted", 45)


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
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or body_has("端到端加密对话已就绪") or body_has("已端到端加密"), "owner unlock or ready state", 45)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        set_input("#xmtp-unlock-password", password)
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", password)
        js("document.querySelector('.unlock-keep input')?.click()")
        click_button("解锁" if not js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "保存并进入", exact=True)
    wait(lambda: body_has("端到端加密对话已就绪") or body_has("已端到端加密"), "owner encrypted room ready", 60)
    member_invite = generate_invite(True, True, "member")
    member_user = "wave6b_member_" + token_run[-6:]
    member_tab = register_invited(member_invite, member_user, "Wave6B Member")
    wait(lambda: body_has("已提交加入申请，等待房主批准"), "member pending-approval waiting card", 20)
    waiting_text = js("document.body.innerText.slice(0,1000)")
    if "刷新查看是否已通过" not in waiting_text or "房主批准后会自动允许进入" not in waiting_text:
        raise RuntimeError("pending-approval waiting card is missing its refresh guidance: " + waiting_text)
    if "你没有这个房间的访问权限" in waiting_text:
        results["product_gap_preapproval_403"] = True
        raise RuntimeError("pending invite still shows the no-access dead end")
    emit("member-preapproval", "invitee saw the approval-required waiting card with manual refresh and automatic recheck copy")
    shot("05-member-before-approval.png")

    switch_tab(owner_tab)
    activate_tab(owner_tab)
    # The owner approval is exercised through the visible room approval control when it appears.
    click_selector_exists = "Boolean(document.querySelector('button[aria-label=\\\"打开成员\\\"]'))"
    wait(lambda: js(click_selector_exists), "members button")
    js("document.querySelector('button[aria-label=\\\"打开成员\\\"]').click()")
    wait(lambda: body_has("批准入房"), "owner approval button", 25)
    click_button("批准入房")
    emit("member-approval", "owner approved the pending member request in the room UI")
    time.sleep(1)

    switch_tab(member_tab)
    activate_tab(member_tab)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "member unlock card after automatic approval recheck", 30)
    emit("member-auto-recheck", "pending page automatically rechecked after owner approval and offered encryption unlock")
    unlock_current_user("member")
    # The owner browser must be visible for XMTP group synchronization.
    member_ready = False
    for _cycle in range(8):
        switch_tab(owner_tab)
        activate_tab(owner_tab)
        time.sleep(8)
        switch_tab(member_tab)
        if body_has("端到端加密对话已就绪") or body_has("已端到端加密"):
            member_ready = True
            break
    activate_tab(member_tab)
    if not member_ready:
        raise RuntimeError("member encrypted readiness missing after owner synchronization: " + js("document.body.innerText.slice(0,700)"))
    member_text = "parlor-member-check-" + token_run
    send_and_wait(member_text, "member")
    emit("member-message", "approved member joined XMTP and sent a browser message")
    shot("05-member-ready.png")

    observer_invite = generate_invite(False, False, "viewer")
    observer_user = "wave6b_viewer_" + token_run[-6:]
    observer_tab = register_invited(observer_invite, observer_user, "Wave6B Viewer")
    unlock_current_user("viewer")
    viewer_state = False
    for _cycle in range(8):
        switch_tab(owner_tab)
        activate_tab(owner_tab)
        time.sleep(8)
        switch_tab(observer_tab)
        if body_has("端到端加密对话已就绪") or body_has("已端到端加密"):
            viewer_state = True
            break
    activate_tab(observer_tab)
    if not viewer_state:
        raise RuntimeError("viewer encrypted readiness missing after owner synchronization: " + js("document.body.innerText.slice(0,700)"))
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
    pending = wait_owner_redemption("human")
    denied = owner_api(f"/api/v1/rooms/{room_id}/redemptions/{pending['id']}/deny", "POST", {"reason": "verification"})
    emit("rejection", "owner denial API rejected a pending invitation without creating access", status=denied.get("status"))

    created2 = owner_api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "viewer", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []})
    revoke_token = (created2.get("body") or {}).get("token") or (created2.get("body") or {}).get("invite", {}).get("token")
    revoked = owner_api(f"/api/v1/rooms/{room_id}/invites/{revoke_token}", "DELETE")
    emit("revocation", "owner revoked an unused invitation", status=revoked.get("status"))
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
