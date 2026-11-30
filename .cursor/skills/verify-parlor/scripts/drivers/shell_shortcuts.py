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
        value = check()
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


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


def overlay_state():
    return js("""(()=>({
 palette:Boolean(document.querySelector('.command-palette')),
 shortcuts:Boolean(document.querySelector('.shortcut-help')),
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
    wait(lambda: selector_exists(".command-palette"), "command palette", 8)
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
    wait(lambda: not selector_exists(".command-palette"), "command palette closed", 8)


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: body_has("房间"), "home page")
    wait(lambda: js("document.title==='房间 · Parlor'"), "home document title")
    emit("title-home", "document title is 房间 · Parlor on the room list")

    open_palette()
    palette_text = js("document.querySelector('.command-palette')?.innerText || ''")
    for expected in ("新建房间", "去接入助手", "去待审批", "查看快捷键", room_name):
        if expected not in palette_text:
            raise RuntimeError("command palette missing " + expected + ": " + palette_text)
    emit("palette-open", "Ctrl+K opened the command palette with room and action entries")
    shot("06-command-palette.png")
    close_palette()

    open_palette()
    arrow_until_selected("去接入助手")
    press_key("Enter")
    wait(lambda: js("location.pathname==='/agents'"), "agents route from command palette")
    wait(lambda: js("document.title==='接入助手 · Parlor'"), "agents document title")
    emit("palette-keyboard-navigation", "ArrowDown and Enter navigated from the command palette to /agents and updated the document title")

    open_palette()
    arrow_until_selected("去待审批")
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
    for expected in ("快捷键", "打开命令面板", "聚焦房间搜索", "新建房间", "输入框聚焦时，单键 /、n、? 不会误触"):
        if expected not in help_text:
            raise RuntimeError("shortcut help missing " + expected + ": " + help_text)
    emit("shortcut-help", "? opened the plain-language keyboard shortcut help")
    shot("06-shortcut-help.png")
    press_key("Escape")
    wait(lambda: not selector_exists(".shortcut-help"), "shortcut help closed", 8)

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
    wait(lambda: selector_exists(".command-palette"), "command palette from editable control", 8)
    emit("palette-in-editable", "Ctrl+K still opened the command palette while a text input was focused")
    close_palette()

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
        hits = js("document.body.innerText.match(/(?:\\bAgent\\b|\\bXMTP\\b|\\bHub\\b|0x[0-9a-fA-F]{8,}|\\bscope\\b)/g) || []")
        if hits:
            jargon_hits[path] = hits[:10]
    if jargon_hits:
        raise RuntimeError("default visible copy contains engineering terms: " + json.dumps(jargon_hits, ensure_ascii=False))
    emit("plain-language", "default visible copy on home, agents, approvals, and room contained no bare Agent/XMTP/Hub/0x/scope terms")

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
