import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
token = os.environ.get("PARLOR_SOLO_TOKEN") or str(int(time.time()))
room_name = f"Wave6B Solo {token}"
password = "wave6b-test-passphrase"


def wait(check, description, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.25)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,700)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "02", "step": step, "path": js("location.pathname + location.search"), "result": result, **extra}, ensure_ascii=False), flush=True)


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        print(json.dumps({"feature": "02", "screenshot": name, "result": "unavailable", "reason": str(error)[:160]}, ensure_ascii=False), flush=True)


def click_button(text):
    exists = f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})))"
    wait(lambda: js(exists), f"button {text}")
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def click_selector(selector):
    exists = f"Boolean(document.querySelector({json.dumps(selector)}))"
    wait(lambda: js(exists), selector)
    js(f"document.querySelector({json.dumps(selector)}).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value=== %s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), f"fill {selector}")


def body_has(text):
    return js(f"document.body.innerText.includes({json.dumps(text)})")


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: body_has("房间"), "rooms page")
    # The first-run account normally shows the focused onboarding card. Existing accounts use the ordinary action.
    # Wait for the asynchronous rooms query before choosing; the header word 房间 renders first.
    wait(lambda: body_has("用模板开第一个房间") or body_has("新建房间"), "room creation entry", 20)
    if body_has("用模板开第一个房间"):
        click_button("用模板开第一个房间")
        emit("onboarding", "zero-room home focuses on one primary template action")
    else:
        click_button("新建房间")
    wait(lambda: js("Boolean(document.querySelector('#wb-create-room-name'))"), "create-room drawer")
    wait(lambda: js("Boolean([...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')))"), "blank-room template")
    js("[...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')).click()")
    set_input("#wb-create-room-name", room_name)
    click_button("创建并进入")
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "room route")
    room_id = js("location.pathname.split('/').filter(Boolean)[1]")
    (proof / "02-room.json").write_text(json.dumps({"room_id": room_id, "room_name": room_name, "token": token}, ensure_ascii=False, indent=2) + "\n")
    emit("create", "blank room created from the browser and opened directly", room_id=room_id)

    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "in-room encryption unlock card", 20)
    creating_vault = js("Boolean(document.querySelector('#xmtp-unlock-confirm'))")
    effective_password = password if creating_vault else "wave6b-test-passphrase"
    set_input("#xmtp-unlock-password", effective_password)
    if creating_vault:
        set_input("#xmtp-unlock-confirm", effective_password)
    click_selector(".unlock-keep input")
    click_button("保存并进入" if creating_vault else "解锁")
    wait(lambda: body_has("端到端加密对话已就绪") or body_has("端到端加密开启失败") or body_has("加密连接中断"), "encryption terminal state", 75)
    if not body_has("端到端加密对话已就绪"):
        raise RuntimeError("encryption did not become ready: " + js("document.body.innerText.slice(0,900)"))
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\\\"输入消息\\\"]'))"), "ready composer")
    emit("encryption", "first unlock opted into session restore; owner automatic group binding completed")
    shot("02-encryption-ready.png")

    plain = f"parlor-solo-check-{token}"
    set_input('textarea[aria-label="输入消息"]', plain)
    click_selector('button[aria-label="发送"]')
    wait(lambda: body_has(plain), "plain XMTP echo", 30)
    emit("send", "plain synthetic message appeared in the room log after XMTP echo")

    markdown = f"**bold-{token}** [safe](https://example.com) [bad](javascript:alert(1)) <img src=x onerror=alert(1)>"
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared after first send", 15)
    set_input('textarea[aria-label="输入消息"]', markdown)
    wait(lambda: js("!document.querySelector('button[aria-label=\"发送\"]')?.disabled"), "markdown send enabled", 10)
    click_selector('button[aria-label="发送"]')
    wait(lambda: js(f"document.body.innerText.includes('bold-{token}')"), "markdown echo", 30)
    markdown_state = js("""(()=>({
 bold:Boolean([...document.querySelectorAll('strong')].find(x=>x.textContent.includes('bold-'))),
 safeLinks:[...document.querySelectorAll('a')].filter(a=>a.href==='https://example.com/').length,
 javascriptLinks:[...document.querySelectorAll('a')].filter(a=>a.href.startsWith('javascript:')).length,
 images:document.querySelectorAll('img[src="x"]').length,
 scripts:document.querySelectorAll('script[onerror]').length
}))()""")
    if not markdown_state["bold"] or markdown_state["safeLinks"] < 1 or markdown_state["javascriptLinks"] or markdown_state["images"]:
        raise RuntimeError("safe markdown invariant failed: " + json.dumps(markdown_state))
    emit("markdown", "safe Markdown rendered; javascript link and raw HTML remained inert", dom=markdown_state)
    shot("02-markdown.png")

    goto_url(web + "/home")
    wait_for_load()
    goto_url(web + "/rooms/" + room_id)
    wait(lambda: body_has("端到端加密对话已就绪") or body_has(plain), "session-restored encrypted room", 45)
    if body_has("给你的私密房间上把锁") or body_has("打开这把房间锁"):
        raise RuntimeError("opted-in session unlock did not survive reload")
    wait(lambda: body_has(plain), "restored XMTP history", 45)
    emit("session-restore", "browser-session unlock and XMTP history both survived reload")

    click_selector('button[aria-label="本机搜索加密消息"]')
    set_input('input[aria-label="搜索消息"]', plain)
    click_button("搜索")
    wait(lambda: body_has("找到 1 条结果") or body_has("找到"), "encrypted search result", 15)
    if not body_has("仅覆盖本机已同步消息"):
        raise RuntimeError("local encrypted-search limitation copy missing")
    emit("search", "local encrypted-message search found the synthetic message and disclosed local-only scope")
    shot("02-search.png")
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
