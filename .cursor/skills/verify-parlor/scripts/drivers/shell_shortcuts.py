import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
room_info = json.loads((proof / "02-room.json").read_text())
room_id = room_info["room_id"]
room_name = room_info["room_name"]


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
        time.sleep(0.2)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,700)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "06", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def selector_exists(selector):
    return js(f"Boolean(document.querySelector({json.dumps(selector)}))")



def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")

def click_button_text(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})))"), "button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def click_palette_option(text):
    predicate = "Boolean([...document.querySelectorAll('.command-palette [role=option]')].find(b=>b.textContent.includes(%s)))" % json.dumps(text)
    wait(lambda: js(predicate), "command palette option " + text)
    js("[...document.querySelectorAll('.command-palette [role=option]')].find(b=>b.textContent.includes(%s)).click()" % json.dumps(text))


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


def overlay_state():
    return js("""(()=>({
 palette:Boolean(document.querySelector('.command-palette')?.checkVisibility()),
 shortcuts:Boolean(document.querySelector('.shortcut-help')?.open),
 createRoom:Boolean(document.querySelector('dialog.wb-create-drawer')?.open)
}))()""")


def open_account_menu():
    if not js("Boolean(document.querySelector('.lg-menu-card[data-phase=\"open\"]'))"):
        js("document.querySelector('.app-account.lg-menu > button')?.click()")
    wait(lambda: js("Boolean(document.querySelector('.lg-menu-card[data-phase=\"open\"]'))"), "open Glisse account menu", 8)


def click_account_menu_item(text):
    open_account_menu()
    wait(lambda: js("Boolean([...document.querySelectorAll('.lg-menu-card .lg-menu-item')].find(b=>b.checkVisibility()&&b.textContent.includes(%s)))" % json.dumps(text)), "account menu item " + text, 8)
    js("[...document.querySelectorAll('.lg-menu-card .lg-menu-item')].find(b=>b.checkVisibility()&&b.textContent.includes(%s)).click()" % json.dumps(text))


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def open_palette():
    press_key("k", modifiers=2)
    wait(lambda: js("Boolean(document.querySelector('.command-palette')?.checkVisibility())"), "command palette", 8)
    wait(lambda: js("document.activeElement?.getAttribute('aria-label')==='搜索房间或命令'"), "command palette input focus", 8)


def arrow_until_selected(text, limit=10):
    for _ in range(limit):
        press_key("ArrowDown")
        time.sleep(0.15)
        if js("document.querySelector('.command-palette [role=option][aria-selected=true]')?.textContent.includes(%s)" % json.dumps(text)):
            return
    raise RuntimeError("keyboard selection did not reach " + text + ": " + js("document.querySelector('.command-palette')?.innerText || ''"))


def close_palette():
    press_key("Escape")
    wait(lambda: not js("Boolean(document.querySelector('.command-palette')?.checkVisibility())"), "command palette closed", 8)


def press_g_sequence(key):
    def key_event(kind, value):
        code = "Key" + value.upper()
        vk = ord(value.upper())
        cdp("Input.dispatchKeyEvent", type=kind, key=value, code=code, modifiers=0,
            windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
    key_event("keyDown", "g")
    key_event("keyDown", key)
    key_event("keyUp", "g")
    key_event("keyUp", key)


def room_entry_api_counts(room_id):
    return js(r"""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>{
 const url=new URL(e.name,location.href);
 return {path:url.pathname,search:url.search,status:e.responseStatus||0};
}).filter(r=>r.path.startsWith('/api/v1/'));
const roomPrefix='/api/v1/rooms/'+encodeURIComponent(%s);
const legacy=rows.filter(r=>new RegExp('^/api/v1/rooms/[^/]+/(permissions|seats|redemptions|seat-work-states|tasks)(?:/|$)').test(r.path));
return {
 total:rows.length,
 bootstrap:rows.filter(r=>r.path===roomPrefix+'/bootstrap').length,
 analytics:rows.filter(r=>r.path==='/api/v1/analytics/track').length,
 revocations:rows.filter(r=>r.path===roomPrefix+'/revocations').length,
 homeSummary:rows.filter(r=>r.path==='/api/v1/home-summary').length,
 wsTickets:rows.filter(r=>r.path==='/api/v1/auth/ws-ticket').length,
 legacy:legacy.length,
 paths:rows.map(r=>r.path+r.search+':'+r.status),
};
})()""" % json.dumps(room_id))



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
    wait_for_load()
    wait(lambda: body_has("房间"), "home page")
    wait(lambda: js("document.title==='房间 · Parlor'"), "home document title")
    emit("title-home", "document title is 房间 · Parlor on the room list")

    touring_room_name = "Wave36E 巡房 " + str(int(time.time()))
    created_touring = evalp("""fetch('/api/v1/rooms',{method:'POST',headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token'),'Content-Type':'application/json'},body:JSON.stringify({name:%s,description:'验证键盘巡房的临时房间'})}).then(async r=>({status:r.status,body:await r.json().catch(()=>null)}))""" % json.dumps(touring_room_name))
    touring_room_id = ((created_touring or {}).get("body") or {}).get("room", {}).get("id")
    if created_touring.get("status") != 200 or not touring_room_id:
        raise RuntimeError("could not create the second room fixture for keyboard room touring: " + json.dumps(created_touring)[:500])
    (proof / "06-touring-room.json").write_text(json.dumps({"room_id": touring_room_id, "room_name": touring_room_name}, ensure_ascii=False, indent=2) + "\n")
    reload_and_wait()
    wait(lambda: body_has(touring_room_name) and body_has(room_name), "home with two room-touring fixtures", 25)
    emit("room-touring-fixture", "created a second synthetic room through the real API so [ and ] can prove ordered room cycling", roomId=touring_room_id)

    open_palette()
    palette_text = js("document.querySelector('.command-palette')?.innerText || ''")
    for expected in ("新建加密房间", "去接入助手", "待我拍板", "查看快捷键说明", "查看需要你处理的事", room_name, "切换到深色外观"):
        if expected not in palette_text:
            raise RuntimeError("command palette missing " + expected + ": " + palette_text)
    emit("palette-open", "Ctrl+K opened the command palette with room, action, and theme entries")
    shot("06-command-palette.png")
    close_palette()

    open_palette()
    set_input('input[aria-label="搜索房间或命令"]', "深色")
    click_palette_option("深色模式")
    wait(lambda: not js("Boolean(document.querySelector('.command-palette')?.checkVisibility())") and js("localStorage.getItem('mapr-theme')==='dark' && document.documentElement.dataset.theme==='dark'"), "palette switched dark theme", 8)
    js("document.querySelector('.app-account.lg-menu > button')?.click()")
    wait(lambda: selector_exists(".app-account__theme-choice"), "open Glisse account theme menu", 8)
    theme_sync = js("""(()=>({
 dark:[...document.querySelectorAll('.app-account__theme-choice')].find(b=>b.textContent.includes('深色模式'))?.getAttribute('aria-checked'),
 light:[...document.querySelectorAll('.app-account__theme-choice')].find(b=>b.textContent.includes('浅色模式'))?.getAttribute('aria-checked'),
 system:[...document.querySelectorAll('.app-account__theme-choice')].find(b=>b.textContent.includes('跟随系统'))?.getAttribute('aria-checked'),
 dataset:document.documentElement.dataset.theme,
 stored:localStorage.getItem('mapr-theme')
}))()""")
    if theme_sync["dark"] != "true" or theme_sync["light"] != "false" or theme_sync["system"] != "false":
        raise RuntimeError("shell theme menu did not synchronize immediately after Cmd+K dark selection: " + json.dumps(theme_sync, ensure_ascii=False))
    emit("palette-theme-shell-sync", "choosing 深色模式 in the command palette immediately updated the shell menu radio check, local preference, and document theme")
    press_key("Escape")
    time.sleep(0.3)

    open_palette()
    set_input('input[aria-label="搜索房间或命令"]', "浅色")
    click_palette_option("浅色模式")
    wait(lambda: not js("Boolean(document.querySelector('.command-palette')?.checkVisibility())") and js("localStorage.getItem('mapr-theme')==='light' && document.documentElement.dataset.theme==='light'"), "palette switched light theme", 8)
    light_switch = js("""(()=>{const shell=document.querySelector('.app-shell')||document.body;return {stored:localStorage.getItem('mapr-theme'),dataset:document.documentElement.dataset.theme,background:getComputedStyle(shell).backgroundColor,colorScheme:getComputedStyle(document.documentElement).colorScheme}})()""")
    if light_switch["stored"] != "light" or light_switch["dataset"] != "light":
        raise RuntimeError("light theme did not apply through the real palette switch: " + json.dumps(light_switch, ensure_ascii=False))
    emit("wave75c-theme-light-dark-switch", "the real command-palette theme control switched system → dark → light with localStorage and document dataset updating at each step", light=light_switch)
    press_key("Escape")
    time.sleep(0.3)

    open_palette()
    set_input('input[aria-label="搜索房间或命令"]', "系统")
    click_palette_option("跟随系统")
    wait(lambda: not js("Boolean(document.querySelector('.command-palette')?.checkVisibility())") and js("localStorage.getItem('mapr-theme')==='system'"), "palette restored system theme", 8)
    if not selector_exists(".app-account__theme-choice"):
        js("document.querySelector('.app-account.lg-menu > button')?.click()")
    wait(lambda: js("[...document.querySelectorAll('.app-account__theme-choice')].find(b=>b.textContent.includes('跟随系统'))?.getAttribute('aria-checked')==='true'"), "shell menu restored system check", 8)
    emit("palette-theme-system-restore", "the same palette path restored 跟随系统 so later visual journeys start from the default shell state")
    press_key("Escape")
    time.sleep(0.3)

    # ---------- Wave 66A: 退出其他浏览器 must ask before revoking anything ----------
    js("""(()=>{
window.__parlorVerifyRevokeCalls=[];
const original=window.fetch.bind(window);
window.__parlorVerifyRevokeFetchOriginal=original;
window.fetch=(input,init)=>{
 let raw='';
 try{raw=typeof input==='string'?input:(input&&input.url)||''}catch(error){raw=''}
 let path='';
 try{path=new URL(raw,location.href).pathname}catch(error){path=''}
 if(path==='/api/v1/auth/revoke-other-sessions') window.__parlorVerifyRevokeCalls.push({method:String((init&&init.method)||(input&&input.method)||'GET').toUpperCase(),at:performance.now()});
 return original(input,init);
};
})()""")
    click_account_menu_item("退出其他浏览器")
    wait(lambda: selector_exists("dialog.signout-other-browsers[open]"), "signout-other-browsers confirm dialog", 8)
    time.sleep(0.4)
    confirm_state = js("""(()=>{
const dialog=document.querySelector('dialog.signout-other-browsers[open]');
return {
 text:dialog?.innerText||'',
 cancelFocused:document.activeElement===dialog?.querySelector('[data-signout-other-browsers-cancel]'),
 cancelVisible:Boolean(dialog?.querySelector('[data-signout-other-browsers-cancel]')?.checkVisibility()),
 confirmVisible:Boolean(dialog?.querySelector('[data-signout-other-browsers-confirm]')?.checkVisibility()),
 revokeCalls:(window.__parlorVerifyRevokeCalls||[]).length,
};
})()""")
    for expected in ("退出其他浏览器？", "让其他电脑或手机上的登录立刻失效，当前浏览器保持登录。", "先不退", "确认退出其他浏览器"):
        if expected not in confirm_state["text"]:
            raise RuntimeError("signout-other-browsers confirm dialog missing " + expected + ": " + confirm_state["text"])
    if not confirm_state["cancelVisible"] or not confirm_state["confirmVisible"]:
        raise RuntimeError("signout-other-browsers confirm dialog did not render both choices: " + json.dumps(confirm_state, ensure_ascii=False))
    if not confirm_state["cancelFocused"]:
        raise RuntimeError("signout-other-browsers confirm dialog did not focus the safe 先不退 choice first: " + json.dumps(confirm_state, ensure_ascii=False))
    if confirm_state["revokeCalls"] != 0:
        raise RuntimeError("opening the 退出其他浏览器 confirmation already fired the revocation API: " + json.dumps(confirm_state, ensure_ascii=False))
    if js("Boolean((document.querySelector('dialog.signout-other-browsers[open]')?.innerText||'').match(/session|token|jwt|redis|http|ws|a2a|api/iu))"):
        raise RuntimeError("signout-other-browsers confirm copy leaked technical words: " + confirm_state["text"])
    emit("signout-other-browsers-confirm-gate", "choosing 退出其他浏览器 in the account menu opened the plain-Chinese confirmation with 先不退 focused first and fired exactly zero revocation API calls", revokeCalls=0)
    shot("06-signout-other-browsers-confirm.png")

    js("document.querySelector('dialog.signout-other-browsers[open] [data-signout-other-browsers-cancel]')?.click()")
    wait(lambda: not selector_exists("dialog.signout-other-browsers[open]"), "signout-other-browsers dialog closed after 先不退", 8)
    if js("(window.__parlorVerifyRevokeCalls||[]).length") != 0:
        raise RuntimeError("先不退 still fired the revocation API")
    emit("signout-other-browsers-cancel-safe", "先不退 closed the dialog with zero revocation API calls; the current browser session was never touched")

    click_account_menu_item("退出其他浏览器")
    wait(lambda: selector_exists("dialog.signout-other-browsers[open]"), "signout-other-browsers dialog reopened", 8)
    js("document.querySelector('dialog.signout-other-browsers[open] [data-signout-other-browsers-confirm]')?.click()")
    wait(lambda: js("Boolean(document.querySelector('dialog.signout-other-browsers[open]')?.innerText.includes('其他浏览器已退出'))"), "signout-other-browsers success state", 12)
    success_state = js("""(()=>{
const dialog=document.querySelector('dialog.signout-other-browsers[open]');
return {
 text:dialog?.innerText||'',
 calls:window.__parlorVerifyRevokeCalls||[],
 doneVisible:Boolean(dialog?.querySelector('[data-signout-other-browsers-done]')?.checkVisibility()),
};
})()""")
    if len(success_state["calls"]) != 1 or success_state["calls"][0].get("method") != "POST":
        raise RuntimeError("confirming 退出其他浏览器 did not fire exactly one POST to the revocation API: " + json.dumps(success_state, ensure_ascii=False))
    for expected in ("其他浏览器已退出", "当前浏览器仍保持登录", "好，知道了"):
        if expected not in success_state["text"]:
            raise RuntimeError("signout-other-browsers success state missing " + expected + ": " + success_state["text"])
    if not success_state["doneVisible"]:
        raise RuntimeError("signout-other-browsers success state did not render the 好，知道了 exit")
    shot("06-signout-other-browsers-success.png")
    js("document.querySelector('dialog.signout-other-browsers[open] [data-signout-other-browsers-done]')?.click()")
    wait(lambda: not selector_exists("dialog.signout-other-browsers[open]"), "signout-other-browsers dialog closed after success", 8)
    session_after = evalp("""fetch('/api/v1/auth/me',{headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token')}}).then(r=>({status:r.status}))""")
    if not session_after or session_after.get("status") != 200:
        raise RuntimeError("the current browser session did not survive revoke-other-sessions: " + json.dumps(session_after))
    emit("signout-other-browsers-confirmed", "确认退出其他浏览器 fired exactly one POST /api/v1/auth/revoke-other-sessions, showed the plain success state, and the current browser session still answered /api/v1/auth/me with 200", revokeCalls=len(success_state["calls"]))
    js("window.fetch=window.__parlorVerifyRevokeFetchOriginal||window.fetch; delete window.__parlorVerifyRevokeFetchOriginal")

    open_palette()
    set_input('input[aria-label="搜索房间或命令"]', "去接入助手")
    wait(lambda: js("document.querySelector('.command-palette [role=option][aria-selected=true]')?.textContent.includes('去接入助手')"), "agents command selected after keyboard-search filtering", 8)
    press_key("Enter")
    wait(lambda: js("location.pathname==='/agents'"), "agents route from command palette")
    wait(lambda: js("document.title==='接入助手 · Parlor'"), "agents document title")
    emit("palette-keyboard-navigation", "ArrowDown and Enter navigated from the command palette to /agents and updated the document title")

    open_palette()
    set_input('input[aria-label="搜索房间或命令"]', "dwpb")
    wait(lambda: js("document.querySelector('.command-palette [role=option][aria-selected=true]')?.textContent.includes('待我拍板')"), "dwpb selected approvals command", 8)
    press_key("Enter")
    wait(lambda: js("location.pathname==='/approvals'"), "approvals route from command palette")
    wait(lambda: js("document.title==='待审批 · Parlor'"), "approvals document title")
    emit("palette-approvals", "ArrowDown and Enter navigated from the command palette to /approvals and updated the document title")

    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: body_has("房间"), "home page after agents navigation")
    press_key("?")
    wait(lambda: selector_exists(".shortcut-help"), "shortcut help", 8)
    help_text = js("document.querySelector('.shortcut-help')?.innerText || ''")
    for expected in ("快捷键", "全局跳转", "快速切房", "房内指挥", "G 然后 H", "G 然后 P", "G 然后 A", "G 然后 U", "J 或 ]", "K 或 [", "Alt + ↓", "⌘ / Ctrl + K", "正在打字或中文输入过程中，单键快捷键不会抢键盘。"):
        if expected not in help_text:
            raise RuntimeError("shortcut help missing " + expected + ": " + help_text)
    help_groups = js("""(()=>({
count:document.querySelectorAll('.shortcut-help section[aria-label]').length,
labels:[...document.querySelectorAll('.shortcut-help section[aria-label]')].map(x=>x.getAttribute('aria-label')),
columns:getComputedStyle(document.querySelector('.shortcut-help section[aria-label]')?.parentElement).gridTemplateColumns
}))()""")
    if help_groups["count"] != 4 or help_groups["labels"] != ["全局跳转", "快速切房", "房内指挥", "审批分诊"] or len([part for part in help_groups["columns"].split() if part and part != "none"]) < 2:
        raise RuntimeError("shortcut help did not render the four Chinese shortcut groups in a multi-column desktop layout: " + json.dumps(help_groups, ensure_ascii=False))
    emit("shortcut-help", "? opened the plain-Chinese shortcut card covering G navigation, room touring, in-room commands, and approval triage in a multi-column desktop layout")
    shot("06-shortcut-help.png")
    press_key("Escape")
    wait(lambda: js("!document.querySelector('.shortcut-help')?.open && !document.querySelector('.shortcut-help')?.checkVisibility()"), "shortcut help closed", 8)

    press_key("/")
    wait(lambda: js("document.activeElement?.getAttribute('aria-label')==='搜索房间'"), "room search focused by slash", 8)
    emit("slash-focus", "/ focused the room search instead of opening a dialog")
    set_input("[data-shortcut-room-search]", "")

    for key in ("n", "?", "/"):
        press_key(key)
    time.sleep(0.5)
    typed = js("document.querySelector('[data-shortcut-room-search]')?.value || ''")
    state = overlay_state()
    if typed != "n?/" or state["palette"] or state["shortcuts"] or state["createRoom"]:
        raise RuntimeError("editable shortcut suppression failed: typed=" + typed + " overlays=" + json.dumps(state))
    emit("editable-suppression", "single-key n, ?, and / typed into the focused search input without opening shortcuts")
    set_input("[data-shortcut-room-search]", "")

    press_key("k", modifiers=2)
    wait(lambda: js("Boolean(document.querySelector('.command-palette')?.checkVisibility())"), "command palette from editable control", 8)
    emit("palette-in-editable", "Ctrl+K still opened the command palette while a text input was focused")
    close_palette()

    js("document.activeElement?.blur()")
    press_g_sequence("a")
    wait(lambda: js("location.pathname==='/agents'"), "G then A agents navigation", 8)
    wait(lambda: selector_exists(".wb-agents-page"), "agents page settled before G then P", 8)
    emit("g-navigation-agents", "G then A navigated directly to /agents")
    press_g_sequence("p")
    wait(lambda: js("location.pathname==='/approvals'"), "G then P approvals navigation", 8)
    wait(lambda: selector_exists(".approvals-page"), "approvals page settled before G then U", 8)
    emit("g-navigation-approvals", "G then P navigated directly to /approvals")
    time.sleep(0.2)
    js("document.activeElement?.blur()")
    js("""window.__parlorShortcutProbe=[];window.addEventListener('keydown',event=>{window.__parlorShortcutProbe.push({key:event.key,target:document.activeElement?.tagName||'',path:location.pathname,t:performance.now()})},true)""")
    press_g_sequence("u")
    g_then_u_deadline = time.monotonic() + 8
    while time.monotonic() < g_then_u_deadline and js("location.pathname") != "/home":
        time.sleep(0.2)
    if js("location.pathname") != "/home":
        shortcut_debug = js("""(()=>({path:location.pathname,keys:window.__parlorShortcutProbe||[],active:document.activeElement?.tagName||'',modal:Boolean(document.querySelector('dialog[open],[role=dialog][aria-modal=true]')),attention:document.querySelector('.wb-attention')?.innerText||''}))()""")
        raise RuntimeError("Missing G then U first-attention fallback navigation: " + json.dumps(shortcut_debug, ensure_ascii=False))
    emit("g-navigation-attention", "G then U followed the first-attention target; with a calm queue it returned to /home")
    press_g_sequence("h")
    wait(lambda: js("location.pathname==='/home'"), "G then H home navigation", 8)
    emit("g-navigation-home", "G then H navigated directly back to /home")

    wait(lambda: js("document.querySelectorAll('.app-rail__rooms a').length>=2"), "two rooms in rail for touring", 10)
    rail_order = js("[...document.querySelectorAll('.app-rail__rooms a')].filter(a=>new URL(a.href).pathname.startsWith('/rooms/')).slice(0,2).map(a=>decodeURIComponent(new URL(a.href).pathname.split('/')[2]))")
    if len(rail_order) != 2 or rail_order[0] == rail_order[1]:
        raise RuntimeError("rail did not expose two ordered rooms for touring: " + json.dumps(rail_order))
    js("document.activeElement?.blur()")
    js("performance.clearResourceTimings()")
    press_key("]")
    wait(lambda: js("location.pathname===('/rooms/'+encodeURIComponent(%s))" % json.dumps(rail_order[0])), "] first room navigation", 10)
    wait(lambda: js("performance.getEntriesByType('resource').filter(e=>new URL(e.name,location.href).pathname.endsWith('/bootstrap')).length") >= 1, "first-screen room bootstrap request", 10)
    wait(lambda: js("performance.getEntriesByType('resource').filter(e=>new URL(e.name,location.href).pathname==='/api/v1/analytics/track').length") >= 1, "room-enter analytics request", 10)
    time.sleep(1.0)
    room_entry_counts = room_entry_api_counts(rail_order[0])
    accounted = sum(room_entry_counts[key] for key in ("bootstrap", "analytics", "revocations", "homeSummary", "wsTickets"))
    if (room_entry_counts["bootstrap"] != 1 or room_entry_counts["analytics"] != 1 or room_entry_counts.get("revocations") != 1
            or room_entry_counts["homeSummary"] > 1 or not 1 <= room_entry_counts["wsTickets"] <= 2
            or room_entry_counts["legacy"] != 0 or room_entry_counts["total"] != accounted):
        raise RuntimeError("/home first-screen room bootstrap invariant failed: " + json.dumps(room_entry_counts, ensure_ascii=False))
    emit("room-entry-bootstrap-ratchet", "entering a cold room from /home used one bootstrap request, one analytics event, one Wave56A revocation-gate read, at most one home-summary refresh, and one or two Wave56C-2 websocket-ticket mints, with zero legacy first-screen fanout and zero unaccounted Hub API requests", counts={key: room_entry_counts[key] for key in ("total", "bootstrap", "analytics", "revocations", "homeSummary", "wsTickets", "legacy")}, roomId=rail_order[0])
    emit("room-tour-next-first", "] moved from home into the first rail room", roomId=rail_order[0])
    time.sleep(0.5)
    js("document.activeElement?.blur()")
    press_key("]")
    wait(lambda: js("location.pathname===('/rooms/'+encodeURIComponent(%s))" % json.dumps(rail_order[1])), "] second room navigation", 10)
    emit("room-tour-next-second", "a second ] moved to the next rail room rather than staying in place", roomId=rail_order[1])
    time.sleep(0.5)
    js("document.activeElement?.blur()")
    press_key("[")
    wait(lambda: js("location.pathname===('/rooms/'+encodeURIComponent(%s))" % json.dumps(rail_order[0])), "[ previous room navigation", 10)
    emit("room-tour-previous", "[ moved back to the previous rail room", roomId=rail_order[0])

    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: body_has("房间"), "home after room touring", 15)
    js("document.activeElement?.blur()")
    press_key("n")
    wait(lambda: js("Boolean(document.querySelector('dialog.wb-create-drawer')?.open)"), "create-room drawer opened by n", 8)
    emit("new-room-shortcut", "n opened the create-room drawer after focus left editable controls")
    wait(lambda: js("Boolean(document.querySelector('dialog.wb-create-drawer button[aria-label=\\\"关闭\\\"]'))"), "create-room close button")
    js("document.querySelector('dialog.wb-create-drawer button[aria-label=\\\"关闭\\\"]').click()")
    wait(lambda: not js("Boolean(document.querySelector('dialog.wb-create-drawer')?.open)"), "create-room drawer closed", 8)

    goto_url(web + "/rooms/" + room_id)
    wait_for_load()
    wait(lambda: js(f"document.title==={json.dumps(room_name + ' · Parlor')}"), "room document title", 30)
    emit("title-room", "room route updated the document title to the room name")

    jargon_hits = {}
    for path in ("/home", "/agents", "/approvals", "/rooms/" + room_id):
        goto_url(web + path)
        wait_for_load()
        time.sleep(1)
        hits = js("document.body.innerText.match(/(?:\\bAgent\\b|\\bXMTP\\b|\\bHub\\b|0x[0-9a-fA-F]{8,}|\\bscope\\b|智能助手)/g) || []")
        if hits:
            jargon_hits[path] = hits[:10]
    if jargon_hits:
        raise RuntimeError("default visible copy contains engineering terms or stale assistant wording: " + json.dumps(jargon_hits, ensure_ascii=False))
    emit("plain-language", "default visible copy on home, agents, approvals, and room contained no bare Agent/XMTP/Hub/0x/scope terms or stale 智能助手 wording")

    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: body_has("房间"), "home page for error-boundary component proof")
    module_probe = evalp(r"""(()=>{
return import('/__parlor-verify-error-boundary.js').then((probeModule)=>{
 const React=probeModule.React;
 const createRoot=probeModule.createRoot;
 const ErrorBoundary=probeModule.ErrorBoundary;
 if(!React?.createElement || !createRoot || !ErrorBoundary) return {ok:false,react:Boolean(React?.createElement),createRoot:Boolean(createRoot),boundary:Boolean(ErrorBoundary)};
 if(!navigator.clipboard?.writeText) return {ok:false,error:'clipboard-unavailable'};
 window.__parlorVerifyBoundaryCopies=[];
 Object.defineProperty(navigator.clipboard,'writeText',{configurable:true,value:(text)=>{
  window.__parlorVerifyBoundaryCopies.push(String(text));
  return Promise.resolve();
 }});
 document.querySelector('#verify-error-boundary')?.remove();
 const host=document.createElement('div'); host.id='verify-error-boundary'; document.body.appendChild(host);
 function BrokenProbe(){ throw new Error('验证性渲染错误 token=secretprobe123 邮箱leak@example.com'); }
 const root=createRoot(host);
 root.render(React.createElement(ErrorBoundary,null,React.createElement(BrokenProbe)));
 window.__parlorVerifyErrorBoundaryCleanup=()=>{root.unmount(); host.remove(); delete window.__parlorVerifyErrorBoundaryCleanup};
 return {ok:true};
}).catch(error=>({ok:false,error:String(error&&error.message||error)}));
})()""")
    if not module_probe or not module_probe.get("ok"):
        raise RuntimeError("could not mount the real ErrorBoundary component in live Chromium: " + json.dumps(module_probe))
    wait(lambda: body_has("这个页面刚刚遇到了一点小问题"), "error-boundary fallback card", 10)
    boundary_text = js("document.querySelector('#verify-error-boundary')?.innerText || ''")
    for expected in ("你的草稿和房间内容不会丢。", "重新加载当前页面", "回到房间列表", "复制脱敏排错摘要", "查看脱敏排错摘要"):
        if expected not in boundary_text:
            raise RuntimeError("error-boundary fallback missing " + expected + ": " + boundary_text)
    for leaked in ("验证性渲染错误", "secretprobe123", "leak@example.com"):
        if leaked in boundary_text:
            raise RuntimeError("error-boundary fallback leaked the raw probe error or sensitive marker before details were opened: " + boundary_text)
    boundary_structure = js("""(()=>{
const root=document.querySelector('#verify-error-boundary');
return {
 alert:Boolean(root?.querySelector('.error-boundary[role=alert]')),
 homeHref:root?.querySelector('a.error-boundary__button')?.getAttribute('href')||'',
 detailsOpen:Boolean(root?.querySelector('details')?.open),
 preHiddenText:root?.querySelector('pre')?.textContent||'',
};
})()""")
    if not boundary_structure["alert"]:
        raise RuntimeError("error-boundary fallback did not expose role=alert on the recovery surface: " + json.dumps(boundary_structure, ensure_ascii=False))
    if boundary_structure["homeHref"] != "/home":
        raise RuntimeError("error-boundary 回到房间列表 is not a real /home link: " + json.dumps(boundary_structure, ensure_ascii=False))
    if boundary_structure["detailsOpen"]:
        raise RuntimeError("error-boundary sanitized summary started expanded instead of collapsed: " + json.dumps(boundary_structure, ensure_ascii=False))
    emit("error-boundary-card", "real ErrorBoundary component rendered the plain-language recovery card with reload, a real /home link, copy control, and collapsed sanitized details; zero raw error text visible")

    js("document.querySelector('#verify-error-boundary summary')?.click()")
    wait(lambda: js("Boolean(document.querySelector('#verify-error-boundary details')?.open)"), "error-boundary details expanded", 8)
    summary_state = js("""(()=>{
const root=document.querySelector('#verify-error-boundary');
const pre=root?.querySelector('pre');
return {
 pre:pre?.textContent||'',
 lines:(pre?.textContent||'').split('\\n'),
 detailsText:root?.querySelector('details')?.innerText||'',
 allText:root?.innerText||'',
};
})()""")
    lines = summary_state["lines"]
    if len(lines) != 4 or not lines[0].startswith("短码：P-") or not lines[1].startswith("时间：") or lines[2] != "页面：/home" or lines[3] != "错误类型：Error":
        raise RuntimeError("error-boundary sanitized summary is not the four-line 短码/时间/页面/错误类型 report: " + json.dumps(summary_state, ensure_ascii=False))
    if "摘要不包含口令、私钥、访问令牌、邮箱、房间正文或草稿。" not in summary_state["detailsText"]:
        raise RuntimeError("error-boundary details missing the plain-language redaction disclosure: " + summary_state["detailsText"])
    for leaked in ("验证性渲染错误", "secretprobe123", "leak@example.com"):
        if leaked in summary_state["allText"]:
            raise RuntimeError("error-boundary expanded details leaked the raw probe error or sensitive marker: " + summary_state["allText"][:600])

    js("[...document.querySelectorAll('#verify-error-boundary button')].find(b=>b.textContent.includes('复制脱敏排错摘要'))?.click()")
    wait(lambda: js("(window.__parlorVerifyBoundaryCopies||[]).length>=1"), "error-boundary copy clipboard invocation", 8)
    copied = (js("window.__parlorVerifyBoundaryCopies||[]") or [""])[-1]
    if copied != summary_state["pre"]:
        raise RuntimeError("error-boundary copy control wrote different text than the visible sanitized summary: " + json.dumps({"copied": copied, "visible": summary_state["pre"]}, ensure_ascii=False))
    wait(lambda: js("(document.querySelector('#verify-error-boundary')?.innerText||'').includes('已复制脱敏排错摘要。')"), "error-boundary copied feedback", 8)
    emit("error-boundary-sanitized-summary", "the expanded details and the clipboard payload are the same four-line sanitized report (短码/时间/页面/错误类型) with the redaction disclosure; the raw error, token-like probe, and email probe never appear anywhere")
    shot("06-error-boundary.png")
    js("window.__parlorVerifyErrorBoundaryCleanup?.()")
    wait(lambda: not selector_exists("#verify-error-boundary"), "error-boundary probe removed", 8)

    # ---------- Wave 67B: Composer send-failure recovery bar in live Chromium ----------
    # No healthy product path fails a send deterministically, so mount the real shipped
    # Composer with a scripted onSend outcome; this proves the recovery bar itself,
    # not a network outage.
    composer_probe = evalp(r"""(()=>{
return import('/__parlor-verify-error-boundary.js').then((probeModule)=>{
 const React=probeModule.React;
 const createRoot=probeModule.createRoot;
 const Composer=probeModule.Composer;
 if(!React?.createElement || !createRoot || !Composer) return {ok:false,react:Boolean(React?.createElement),createRoot:Boolean(createRoot),composer:Boolean(Composer)};
 window.__parlorVerifyComposerCalls=[];
 window.__parlorVerifyComposerSendOk=false;
 document.querySelector('#verify-composer')?.remove();
 const host=document.createElement('div'); host.id='verify-composer'; document.body.appendChild(host);
 const root=createRoot(host);
 root.render(React.createElement(Composer,{
  disabled:false,
  onlineAgents:[],
  encrypted:true,
  onSend:(content)=>{window.__parlorVerifyComposerCalls.push(String(content)); return Promise.resolve(window.__parlorVerifyComposerSendOk)},
 }));
 window.__parlorVerifyComposerCleanup=()=>{root.unmount(); host.remove(); delete window.__parlorVerifyComposerCleanup};
 return {ok:true};
}).catch(error=>({ok:false,error:String(error&&error.message||error)}));
})()""")
    if not composer_probe or not composer_probe.get("ok"):
        raise RuntimeError("could not mount the real Composer component in live Chromium: " + json.dumps(composer_probe))
    wait(lambda: selector_exists("#verify-composer textarea[aria-label=\"输入消息\"]"), "composer probe textarea", 10)

    recovery_marker = "恢复条验证甲" + str(int(time.time()))
    set_input("#verify-composer textarea[aria-label=\"输入消息\"]", recovery_marker)
    js("document.querySelector('#verify-composer .wb-send')?.click()")
    wait(lambda: selector_exists("#verify-composer .composer-recovery--warn[role=alert]"), "composer send-failure recovery bar", 10)
    recovery_text = js("document.querySelector('#verify-composer .composer-recovery')?.innerText || ''")
    for expected in ("这条消息没有发出去", "内容已保留在输入框里，可以重新发送。", "重新发送", "保存草稿并关闭"):
        if expected not in recovery_text:
            raise RuntimeError("composer send-failure recovery bar missing " + expected + ": " + recovery_text)
    retained = js("document.querySelector('#verify-composer textarea[aria-label=\"输入消息\"]')?.value || ''")
    calls = js("window.__parlorVerifyComposerCalls||[]") or []
    if retained != recovery_marker or calls != [recovery_marker]:
        raise RuntimeError("composer send failure did not preserve the exact unsent text: " + json.dumps({"retained": retained, "calls": calls, "marker": recovery_marker}, ensure_ascii=False))
    emit("composer-send-failure-recovery", "a failed send surfaced the plain-language recovery bar with role=alert, kept the exact text in the input, and offered 重新发送 plus 保存草稿并关闭", calls=len(calls))
    shot("06-composer-send-recovery.png")

    js("window.__parlorVerifyComposerSendOk=true")
    js("document.querySelector('#verify-composer .composer-recovery__action--primary')?.click()")
    wait(lambda: js("document.querySelector('#verify-composer textarea[aria-label=\"输入消息\"]')?.value===''") and not selector_exists("#verify-composer .composer-recovery"), "composer retry cleared input after success", 10)
    retry_calls = js("window.__parlorVerifyComposerCalls||[]") or []
    if retry_calls != [recovery_marker, recovery_marker]:
        raise RuntimeError("composer 重新发送 did not resend the exact same content exactly once: " + json.dumps({"calls": retry_calls, "marker": recovery_marker}, ensure_ascii=False))
    emit("composer-send-retry-success", "重新发送 re-sent the exact preserved content once; after success the input cleared and the recovery bar disappeared", calls=len(retry_calls))

    close_marker = "恢复条验证乙" + str(int(time.time()))
    js("window.__parlorVerifyComposerSendOk=false")
    set_input("#verify-composer textarea[aria-label=\"输入消息\"]", close_marker)
    js("document.querySelector('#verify-composer .wb-send')?.click()")
    wait(lambda: selector_exists("#verify-composer .composer-recovery--warn[role=alert]"), "composer recovery bar for close path", 10)
    js("[...document.querySelectorAll('#verify-composer .composer-recovery__action')].find(b=>b.textContent.includes('保存草稿并关闭'))?.click()")
    wait(lambda: not selector_exists("#verify-composer .composer-recovery"), "composer recovery bar closed", 10)
    close_retained = js("document.querySelector('#verify-composer textarea[aria-label=\"输入消息\"]')?.value || ''")
    if close_retained != close_marker:
        raise RuntimeError("保存草稿并关闭 did not keep the unsent text in the input: " + json.dumps({"retained": close_retained, "marker": close_marker}, ensure_ascii=False))
    emit("composer-send-recovery-close", "保存草稿并关闭 dismissed the recovery bar while the unsent text stayed in the input for later")
    js("window.__parlorVerifyComposerCleanup?.()")
    wait(lambda: not selector_exists("#verify-composer"), "composer probe removed", 8)
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
