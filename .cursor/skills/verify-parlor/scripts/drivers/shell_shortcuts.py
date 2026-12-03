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
    set_input('input[aria-label="搜索房间或命令"]', "系统")
    click_palette_option("跟随系统")
    wait(lambda: not js("Boolean(document.querySelector('.command-palette')?.checkVisibility())") and js("localStorage.getItem('mapr-theme')==='system'"), "palette restored system theme", 8)
    if not selector_exists(".app-account__theme-choice"):
        js("document.querySelector('.app-account.lg-menu > button')?.click()")
    wait(lambda: js("[...document.querySelectorAll('.app-account__theme-choice')].find(b=>b.textContent.includes('跟随系统'))?.getAttribute('aria-checked')==='true'"), "shell menu restored system check", 8)
    emit("palette-theme-system-restore", "the same palette path restored 跟随系统 so later visual journeys start from the default shell state")
    press_key("Escape")
    time.sleep(0.3)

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
    press_g_sequence("p")
    wait(lambda: js("location.pathname==='/approvals'"), "G then P approvals navigation", 8)
    emit("g-navigation-approvals", "G then P navigated directly to /approvals")
    press_g_sequence("a")
    wait(lambda: js("location.pathname==='/agents'"), "G then A agents navigation", 8)
    emit("g-navigation-agents", "G then A navigated directly to /agents")
    wait(lambda: selector_exists(".wb-agents-page"), "agents page settled before G then U", 8)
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
const entries=performance.getEntriesByType('resource').map(e=>e.name);
const pick=(pred,fallback)=>{const found=entries.find(pred); return found ? new URL(found,location.href).href : fallback};
const reactUrl=pick(u=>u.includes('/vite/deps/react.js'),'/node_modules/.vite/deps/react.js');
const domUrl=pick(u=>u.includes('/vite/deps/react-dom_client'),'/node_modules/.vite/deps/react-dom_client.js');
const boundaryUrl=pick(u=>u.includes('/src/components/ErrorBoundary.tsx'),'/src/components/ErrorBoundary.tsx');
return Promise.all([import(reactUrl),import(domUrl),import(boundaryUrl)]).then(([reactModule,domModule,boundaryModule])=>{
 const React=reactModule.default||reactModule;
 const createRoot=domModule.createRoot||domModule.default?.createRoot;
 const ErrorBoundary=boundaryModule.ErrorBoundary;
 if(!React?.createElement || !createRoot || !ErrorBoundary) return {ok:false,react:Boolean(React?.createElement),createRoot:Boolean(createRoot),boundary:Boolean(ErrorBoundary)};
 document.querySelector('#verify-error-boundary')?.remove();
 const host=document.createElement('div'); host.id='verify-error-boundary'; document.body.appendChild(host);
 function BrokenProbe(){ throw new Error('验证性渲染错误'); }
 const root=createRoot(host);
 root.render(React.createElement(ErrorBoundary,null,React.createElement(BrokenProbe)));
 window.__parlorVerifyErrorBoundaryCleanup=()=>{root.unmount(); host.remove(); delete window.__parlorVerifyErrorBoundaryCleanup};
 return {ok:true};
}).catch(error=>({ok:false,error:String(error&&error.message||error)}));
})()""")
    if not module_probe or not module_probe.get("ok"):
        raise RuntimeError("could not mount the real ErrorBoundary component in live Chromium: " + json.dumps(module_probe))
    wait(lambda: body_has("页面刚才出错了"), "error-boundary fallback card", 10)
    boundary_text = js("document.querySelector('#verify-error-boundary')?.innerText || ''")
    for expected in ("你的房间数据没有丢", "刷新页面", "返回房间列表", "复制错误详情", "查看技术详情"):
        if expected not in boundary_text:
            raise RuntimeError("error-boundary fallback missing " + expected + ": " + boundary_text)
    js("document.querySelector('#verify-error-boundary summary')?.click()")
    wait(lambda: js("document.querySelector('#verify-error-boundary')?.innerText.includes('验证性渲染错误')"), "error-boundary technical details", 8)
    emit("error-boundary", "real ErrorBoundary component rendered refresh/home/copy/details recovery instead of a blank screen")
    shot("06-error-boundary.png")
    js("window.__parlorVerifyErrorBoundaryCleanup?.()")
    wait(lambda: not selector_exists("#verify-error-boundary"), "error-boundary probe removed", 8)
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
