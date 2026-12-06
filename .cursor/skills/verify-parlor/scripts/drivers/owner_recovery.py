import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
token = os.environ.get("PARLOR_RECOVERY_TOKEN") or str(int(time.time()))
old_password = "wave6b-test-passphrase"
new_password = "wave13a-reset-passphrase"
room_name = "Wave13A Recovery " + token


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,800)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "02", "step": step, "path": js("location.pathname + location.search"), "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})))"), "button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def click_exact_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}))"), "exact button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}).click()")


def click_link(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('a')].find(a=>a.textContent.trim()==={json.dumps(text)}))"), "link " + text)
    js(f"[...document.querySelectorAll('a')].find(a=>a.textContent.trim()==={json.dumps(text)}).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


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
        cdp("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)


def badge_state():
    return js("""(()=>{const desktop=document.querySelector('.wb-encryption__label-full'); const mobile=document.querySelector('.wb-encryption__label-short'); const badge=document.querySelector('.wb-encryption__badge'); const rect=badge?.getBoundingClientRect(); return {
desktopText:desktop?.textContent||'',
mobileText:mobile?.textContent||'',
desktopDisplay:desktop?getComputedStyle(desktop).display:'none',
mobileDisplay:mobile?getComputedStyle(mobile).display:'none',
aria:badge?.getAttribute('aria-label')||'',
dataState:badge?.dataset.state||'',
badgeWidth:rect?.width||0,
badgeHeight:rect?.height||0,
innerWidth,
media640:matchMedia('(max-width: 640px)').matches,
media767:matchMedia('(max-width: 767px)').matches
}})()""")


def require_badge(expected, mobile=False):
    state = badge_state()
    if mobile:
        expected_state = "ready" if expected == "已端到端加密" else "locked"
        if expected == "加密未解锁":
            ok = (
                state["aria"] == expected + "，点按查看说明"
                and state["dataState"] == expected_state
                and state["badgeWidth"] == 0
                and js("Boolean(document.querySelector('#xmtp-unlock-password')?.checkVisibility())")
            )
        else:
            ok = (
                state["aria"] == expected + "，点按查看说明"
                and state["dataState"] == expected_state
                and state["badgeWidth"] >= 44
                and state["badgeHeight"] >= 44
                and state["desktopDisplay"] == "none"
                and state["mobileDisplay"] != "none"
                and state["mobileText"] == "已加密"
            )
    else:
        expected_state = "ready" if expected == "已端到端加密" else "locked"
        ready_mismatch = expected != "已端到端加密" and state["aria"].startswith("已端到端加密")
        ok = (
            state["aria"] == expected + "，点按查看说明"
            and state["dataState"] == expected_state
            and state["desktopDisplay"] != "none"
            and expected in (state["desktopText"] if expected != "已端到端加密" else state["aria"])
            and not ready_mismatch
            and state["mobileDisplay"] == "none"
        )
    if not ok:
        raise RuntimeError(f"encryption badge is not honest for {expected}: " + json.dumps(state, ensure_ascii=False))
    return state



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
    activate_tab(tab)
    phone_viewport(False)
    wait(lambda: js("innerWidth>=1000"), "desktop owner-recovery viewport", 10)
    wait_for_load()
    wait(lambda: body_has("新建房间"), "room creation entry", 25)
    click_button("新建房间")
    wait(lambda: js("Boolean(document.querySelector('#wb-create-room-name'))"), "create-room drawer")
    wait(lambda: js("Boolean([...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')))"), "blank-room template")
    js("[...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')).click()")
    set_input("#wb-create-room-name", room_name)
    click_button("创建并进入")
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "single-owner recovery room")
    phone_viewport(False)
    wait(lambda: js("innerWidth>=1000"), "desktop owner room viewport", 10)
    room_id = js("location.pathname.split('/').filter(Boolean)[1]")
    (proof / "02-recovery-room.json").write_text(json.dumps({"room_id": room_id, "room_name": room_name}, ensure_ascii=False, indent=2) + "\n")
    emit("recovery-room", "created a separate sole-owner encrypted room for the destructive lock-reset proof", room_id=room_id)

    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "existing-vault unlock card", 25)
    if not body_has("刷新页面后需要重新输入口令。"):
        raise RuntimeError("memory-only unlock copy missing")
    if body_has("刷新页面时保持解锁") or body_has("本标签页内保持打开") or body_has("本次浏览器会话保持打开"):
        raise RuntimeError("stale persistent-unlock copy is still visible")
    if js("sessionStorage.getItem('mapr-xmtp-session-unlock') !== null || localStorage.getItem('mapr-xmtp-session-unlock') !== null"):
        raise RuntimeError("plaintext session key material is present in Web Storage")
    emit("session-copy", "unlock card uses the honest memory-only session copy and keeps key material out of Web Storage")
    wait(lambda: "加密未解锁" in badge_state()["desktopText"], "locked desktop encryption badge", 20)
    require_badge("加密未解锁", mobile=False)
    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390"), "390px locked badge viewport", 10)
        require_badge("加密未解锁", mobile=True)
        shot("02-owner-locked-badge-mobile.png")
    finally:
        phone_viewport(False)
    wait(lambda: js("innerWidth>=1000"), "desktop viewport restored after locked mobile badge", 10)
    emit("badge-locked", "desktop and mobile badges both say encryption is locked instead of implying readiness")

    set_input("#xmtp-unlock-password", old_password)
    if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
        set_input("#xmtp-unlock-confirm", old_password)
    click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "single-owner encrypted room ready", 80)
    wait(lambda: badge_state()["aria"].startswith("已端到端加密") and badge_state()["dataState"]=="ready", "ready semantic encryption badge", 20)
    require_badge("已端到端加密", mobile=False)
    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390"), "390px ready badge viewport", 10)
        require_badge("已端到端加密", mobile=True)
    finally:
        phone_viewport(False)
    wait(lambda: js("innerWidth>=1000"), "desktop viewport restored after ready mobile badge", 10)
    emit("badge-ready", "desktop and mobile badges say end-to-end encrypted only after the encrypted connection is ready")

    reload_and_wait()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked card after reload without tab session", 30)
    click_button("忘记口令？重设这把房间锁")
    for expected in ("高危操作：重设这把房间锁？", "重设后，这台设备上旧的加密聊天记录无法找回。", "输入「重设」确认你已明白"):
        if not body_has(expected):
            raise RuntimeError("reset high-risk copy missing: " + expected)
    confirm_disabled = "Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes('确认重设'))?.disabled)"
    wait(lambda: js(confirm_disabled), "reset confirm initially disabled", 10)
    set_input("#xmtp-reset-confirmation", "我明白了")
    wait(lambda: js(confirm_disabled), "reset confirm disabled for wrong phrase", 10)
    set_input("#xmtp-reset-confirmation", "重设")
    wait(lambda: not js(confirm_disabled), "reset confirm enabled by exact phrase", 10)
    shot("02-reset-confirmation.png")
    emit("reset-gate", "destructive room-lock reset stayed disabled until the exact word 重设 was entered")
    click_button("确认重设")
    wait(lambda: body_has("给你的私密房间上把锁") and js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"), "reset returns to vault creation", 15)

    set_input("#xmtp-unlock-password", new_password)
    set_input("#xmtp-unlock-confirm", new_password)
    click_button("保存并进入")
    wait(lambda: body_has("这台设备的钥匙已更换，暂时无法解密原来的对话"), "owner not-in-group recovery card", 90)
    if body_has("请向房主索取邀请链接"):
        raise RuntimeError("owner recovery still shows the circular ask-the-owner copy")
    for expected in ("这个房间目前只有你一名成员。", "原有加密对话无法恢复", "新建一个房间", "重新检查入群"):
        if not body_has(expected):
            raise RuntimeError("owner recovery exit copy missing: " + expected)
    link = js("(()=>{const a=[...document.querySelectorAll('a')].find(x=>x.textContent.trim()==='新建一个房间'); return a?{href:a.getAttribute('href'),text:a.textContent.trim()}:null})()")
    if not link or link["href"] != "/home":
        raise RuntimeError("new-room recovery exit does not point at /home: " + json.dumps(link))
    shot("02-owner-recovery.png")
    emit("owner-recovery", "sole-owner key reset produced an honest unrecoverable state, no circular ask-the-owner loop, and a new-room exit")
    click_link("新建一个房间")
    wait(lambda: js("location.pathname==='/home'"), "new-room recovery exit route", 15)
    emit("owner-recovery-exit", "the new-room escape leaves the dead encrypted room and returns to /home")
finally:
    try:
        phone_viewport(False)
    except Exception:
        pass
    try:
        close_tab(tab)
    except Exception:
        pass
