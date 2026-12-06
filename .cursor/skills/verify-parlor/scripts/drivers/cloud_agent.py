import base64
import json
import os
from pathlib import Path
import subprocess
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
runtime = Path(os.environ["PARLOR_RUN"]) / "runtime"
repo = Path.cwd()
token_run = os.environ.get("PARLOR_CLOUD_TOKEN") or str(int(time.time()))
room_id = json.loads((proof / "02-room.json").read_text())["room_id"]
processes = []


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
        time.sleep(0.3)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,650)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "04", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})))"), "button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def click_exact_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}))"), "exact button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}).click()")


def click_any(tag, text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})))"), tag + " " + text)
    js(f"[...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")


def encryption_ready():
    return js("(()=>{const label=document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')||''; return label.startsWith('已端到端加密') || (document.body?.innerText||'').includes('端到端加密对话已就绪')})()")


def owner_api(path, method="GET", body=None):
    suffix = (",body:" + json.dumps(json.dumps(body))) if body is not None else ""
    return evalp("fetch(%s,{method:%s,headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token'),'Content-Type':'application/json'}%s}).then(async r=>({status:r.status,body:await r.json().catch(()=>null)}))" % (json.dumps(path), json.dumps(method), suffix))


def latest_invite_token():
    result = owner_api(f"/api/v1/rooms/{room_id}/invites")
    rows = (result.get("body") or {}).get("invites", [])
    rows = [row for row in rows if not row.get("revoked_at")]
    if not rows:
        raise RuntimeError("owner invite API returned no active invite")
    return sorted(rows, key=lambda row: row.get("created_at", ""))[-1]["token"]


def start_bridge(invite_url, name):
    state = runtime / (name + "-" + token_run)
    log = proof / f"04-{name}.log"
    state.mkdir(parents=True, exist_ok=True)
    fh = log.open("w")
    cmd = ["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "bridge",
           "--invite", invite_url, "--name", "Grok Bot", "--state-dir", str(state),
           "--env", "dev", "--poll-ms", "1000", "--wait", "180"]
    proc = subprocess.Popen(cmd, cwd=repo, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    processes.append((proc, fh, log, state))
    return proc, log, state


def log_contains(log, text):
    try:
        return text in log.read_text(errors="replace")
    except FileNotFoundError:
        return False


def wait_log(log, text, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if log_contains(log, text):
            return True
        time.sleep(0.5)
    raise RuntimeError(f"missing {text} in {log}: " + log.read_text(errors="replace")[-1000:])


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def phone_viewport(enabled):
    if enabled:
        cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    else:
        cdp("Emulation.clearDeviceMetricsOverride")


owner_tab = new_tab(web + f"/agents?room={room_id}&agent=grok")
try:
    activate_tab(owner_tab)
    wait_for_load()
    wait(lambda: body_has("接入 Grok Bot"), "cloud connect panel", 25)
    wait(lambda: js("Boolean(document.querySelector('.wb-invite-summary button'))"), "cloud invite edit toggle", 20)
    js("document.querySelector('.wb-invite-summary button').click()")
    wait(lambda: body_has("只能进入所选房间"), "cloud invite facts", 25)
    if not body_has("入房需要我批准") or not body_has("72 小时内有效") or not body_has("仅可使用 1 次"):
        raise RuntimeError("plain-language cloud invite constraints missing: " + js("document.body.innerText.slice(0,1200)"))
    js("document.querySelector('.wb-invite-summary button').click()")
    wait(lambda: js("document.querySelector('.wb-invite-options')?.dataset.open==='false'"), "cloud invite facts closed", 15)
    click_button("生成接入指令")
    wait(lambda: body_has("邀请已生成"), "cloud invite generated", 20)
    emit("invite", "browser generated approval-required cloud command with plain-language constraints")
    token = latest_invite_token()
    invite_url = f"{web}/rooms/{room_id}?invite={token}"
    proc, log, state = start_bridge(invite_url, "cloud-approve")
    wait_log(log, "等待房主审批", 60)
    emit("bridge-pending", "disposable bridge redeemed the invite and stopped at owner approval")
    goto_url(web + "/approvals")
    wait(lambda: body_has("待审批"), "approvals center title", 25)
    wait(lambda: body_has("Grok Bot"), "cloud request in approvals center", 25)
    wait(lambda: js("Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='同意'))"), "desktop approval button", 25)
    approval_facts = js("""(()=>{
const row=[...document.querySelectorAll('.approval-item')].find(row=>row.innerText.includes('Grok Bot'));
return {text:row?.innerText||'',facts:row?.querySelector('.approval-facts')?.innerText||'',detail:row?.querySelector('.approval-item__details')?.innerText||''};
})()""")
    for expected in ("谁要来", "同意后", "拒绝后", "Grok Bot · 云端助手 · 通过邀请链接", "同意后，Grok Bot可以进入这个房间", "拒绝后，这位云端助手不会进入房间"):
        if expected not in approval_facts["facts"]:
            raise RuntimeError("approvals decision desk missing consequence answer " + expected + ": " + json.dumps(approval_facts, ensure_ascii=False))
    if "做决定前看一眼" not in approval_facts["detail"]:
        raise RuntimeError("approvals decision desk missing pre-decision detail disclosure: " + json.dumps(approval_facts, ensure_ascii=False))
    emit("approvals-three-questions", "desktop approvals decision desk showed who is coming, what approval allows, what rejection prevents, and a pre-decision detail disclosure")
    shot("04-approvals-desktop.png")
    emit("approvals-desktop", "desktop approvals center grouped the pending cloud assistant with an approve control")

    phone_viewport(True)
    try:
        goto_url(web + "/home")
        wait(lambda: js("innerWidth===390 && document.querySelectorAll('.app-mobile-tabs > a, .app-mobile-tabs > .app-account').length===4"), "390px four-item bottom navigation", 25)
        labels = js("[...document.querySelectorAll('.app-mobile-tabs > a, .app-mobile-tabs > .app-account')].map(x=>x.textContent.replace(/\\d+/g,'').trim()).join('|')")
        for label in ("首页", "等你处理", "助手", "我的"):
            if label not in labels:
                raise RuntimeError("390px bottom navigation missing " + label + ": " + labels)
        click_any("a", "等你处理")
        wait(lambda: js("location.pathname==='/approvals'"), "mobile approvals route", 20)
        wait(lambda: body_has("Grok Bot"), "mobile pending cloud request", 25)
        shot("04-approvals-mobile.png")
        emit("approvals-mobile", "390px bottom navigation exposed four primary items and opened the same approvals center")
        click_exact_button("同意")
        wait(lambda: body_has("即将同意") and body_has("5 秒内可撤销"), "five-second approval undo bar", 10)
        undo_state = js("""(()=>({
text:document.body.innerText,
undoButtons:[...document.querySelectorAll('button')].filter(b=>['撤销','立即执行'].includes(b.textContent.trim())).map(b=>b.textContent.trim())
}))()""")
        if "撤销" not in undo_state["undoButtons"] or "立即执行" not in undo_state["undoButtons"]:
            raise RuntimeError("approval undo bar missing 撤销 or 立即执行: " + json.dumps(undo_state, ensure_ascii=False)[:700])
        emit("approval-undo-window", "clicking 同意 opened the five-second undo state with 撤销 and 立即执行 instead of submitting immediately")
        click_exact_button("立即执行")
    finally:
        phone_viewport(False)
    wait(lambda: body_has("已同意") or body_has("目前没有需要你处理的审批"), "approval completion", 25)
    emit("approval", "owner flushed the approval immediately and the cloud agent decision completed from the cross-room approvals center")
    goto_url(web + "/home")
    wait(lambda: js("document.querySelector('.wb-rooms-head__copy p')?.textContent?.includes('目前没有等你处理的事')===true"), "home zero-attention copy after approval flush", 25)
    if js("Boolean(document.querySelector('.wb-attention'))"):
        raise RuntimeError("home attention queue still rendered after the flushed cloud approval")
    emit("approval-home-refresh", "returning home after 立即执行 showed the zero-attention home copy with no leftover approval queue")
    goto_url(web + "/rooms/" + room_id)
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "owner room after approval")
    activate_tab(owner_tab)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or encryption_ready(), "owner room unlock or ready state", 45)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        set_input("#xmtp-unlock-password", "wave6b-test-passphrase")
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", "wave6b-test-passphrase")
        click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
    wait(lambda: encryption_ready(), "owner unlocked encrypted room", 120)
    wait_log(log, "已进群", 120)
    emit("group", "visible unlocked owner browser added the approved cloud seat to XMTP; bridge reached 已进群")

    inbound_text = "parlor-cloud-inbound-" + token_run
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\\\"输入消息\\\"]'))"), "owner composer", 40)
    set_input('textarea[aria-label="输入消息"]', inbound_text)
    time.sleep(1)
    # Encrypted drafts hydrate asynchronously; write once more immediately before sending.
    set_input('textarea[aria-label="输入消息"]', inbound_text)
    js("document.querySelector('button[aria-label=\\\"发送\\\"]').click()")
    wait(lambda: body_has(inbound_text), "owner XMTP echo", 30)
    inbound_file = state / "mailbox" / "inbound.jsonl"
    wait(lambda: inbound_file.exists() and inbound_text in inbound_file.read_text(errors="replace"), "bridge inbound mailbox", 30)
    emit("receive", "cloud bridge received the owner room message into its local mailbox")

    outbound_text = "parlor-cloud-outbound-" + token_run
    outbox = state / "mailbox" / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)
    (outbox / "wave6b.txt").write_text(outbound_text, encoding="utf-8")
    wait(lambda: body_has(outbound_text), "cloud outbound XMTP message", 40)
    emit("send", "cloud bridge sent an approved local outbox message visible in the browser room")
    shot("04-cloud-agent.png")

    # Rejection boundary: a fresh invite and fresh bridge state must stop without a seat after owner denial.
    created = owner_api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "member", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []})
    reject_token = (created.get("body") or {}).get("invite", {}).get("token")
    if not reject_token:
        raise RuntimeError("reject fixture invite creation failed: " + json.dumps(created)[:300])
    reject_url = f"{web}/rooms/{room_id}?invite={reject_token}"
    proc2, log2, state2 = start_bridge(reject_url, "cloud-reject")
    wait_log(log2, "等待房主审批", 60)
    wait(lambda: js("Boolean(document.querySelector('.wb-stream__inner .wb-decision-card'))"), "inline cloud rejection card", 30)
    rejection_card = js("""(()=>({
text:document.querySelector('.wb-stream__inner .wb-decision-card')?.innerText||'',
path:location.pathname+location.search,
banner:Boolean(document.querySelector('.wb-pending'))
}))()""")
    if "想使用助手席位" not in rejection_card["text"] or "等你拍板" not in rejection_card["text"] or "云端助手" not in rejection_card["text"] or "同意后" not in rejection_card["text"] or rejection_card["banner"]:
        raise RuntimeError("cloud rejection did not render as a clean inline decision card: " + json.dumps(rejection_card, ensure_ascii=False))
    before_reject_path = rejection_card["path"]
    click_expr = """(()=>{const card=document.querySelector('.wb-stream__inner .wb-decision-card'); const b=card&&[...card.querySelectorAll('button')].find(x=>x.textContent.trim()==='拒绝'); if(!b) return false; b.click(); return true})()"""
    wait(lambda: js(click_expr), "inline cloud rejection control", 15)
    time.sleep(1)
    after_reject_path = js("location.pathname + location.search")
    if after_reject_path != before_reject_path:
        raise RuntimeError("inline rejection navigated away from the room: " + before_reject_path + " -> " + after_reject_path)
    wait_log(log2, "HTTP 409", 60)
    emit("rejection-inline", "owner rejected the second cloud request through the inline card without a page jump; the bridge failed closed with HTTP 409 and no approved seat", path=after_reject_path)
finally:
    for proc, fh, log, state in processes:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
        except Exception:
            pass
        try:
            fh.close()
        except Exception:
            pass
    try:
        close_tab(owner_tab)
    except Exception:
        pass
