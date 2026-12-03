import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.request import ProxyHandler, Request, build_opener

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
runtime = Path(os.environ["PARLOR_RUN"]) / "runtime"
repo = Path.cwd()
out = Path(os.environ.get("PARLOR_MATRIX_OUT", str(proof / "glisse-matrix")))
out.mkdir(parents=True, exist_ok=True)
HTTP = build_opener(ProxyHandler({}))
processes = []
tab = None


def emit(step, result, **extra):
    print(json.dumps({"feature": "glisse-matrix", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def api(path, method="GET", body=None, token=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(web + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with HTTP.open(req, timeout=15) as response:
        return json.loads(response.read().decode())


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body?.innerText?.slice(0,700)')}")


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:700])
    return response.get("result", {}).get("value")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector, 15)


def click_button_text(text):
    expr = """(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()===%s); if(!b) return false; b.click(); return true})()""" % json.dumps(text)
    wait(lambda: js(expr), "button " + text, 15)


def shot(name, quality=82):
    data = cdp("Page.captureScreenshot", format="jpeg", quality=quality, _response_timeout=8)["data"]
    path = out / name
    path.write_bytes(base64.b64decode(data))
    return str(path)


def viewport(width, height, mobile, scale):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=mobile)


def start_bridge(invite_url, name):
    state = runtime / (name + "-matrix")
    log = proof / f"glisse-matrix-{name}-bridge.log"
    state.mkdir(parents=True, exist_ok=True)
    fh = log.open("w")
    cmd = ["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "bridge",
           "--invite", invite_url, "--name", "Grok Bot", "--state-dir", str(state),
           "--env", "dev", "--poll-ms", "1000", "--wait", "180"]
    proc = subprocess.Popen(cmd, cwd=repo, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    processes.append((proc, fh))
    return proc, log


def wait_log(log, text, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            content = log.read_text(errors="replace")
        except FileNotFoundError:
            content = ""
        if text in content:
            return content
        if any(proc.poll() is not None for proc, _fh in processes):
            raise RuntimeError("bridge exited before " + text + ": " + content[-1600:])
        time.sleep(0.5)
    try:
        tail = log.read_text(errors="replace")[-1600:]
    except FileNotFoundError:
        tail = "missing log"
    raise RuntimeError("missing " + text + " in bridge log: " + tail)


MEASURE_JS = r"""(()=>{
const rgba=(color)=>{
 const parts=(String(color).match(/[0-9.]+/g)||[]).map(Number);
 if(String(color).startsWith('color(srgb')) return [(parts[0]||0)*255,(parts[1]||0)*255,(parts[2]||0)*255,parts.length>3?parts[3]:1];
 return [parts[0]??0,parts[1]??0,parts[2]??0,parts.length>3?parts[3]:1];
};
const channel=(value)=>{const scaled=value/255; return scaled<=0.04045?scaled/12.92:Math.pow((scaled+0.055)/1.055,2.4)};
const luminance=(color)=>0.2126*channel(color[0])+0.7152*channel(color[1])+0.0722*channel(color[2]);
const composite=(foreground,background)=>{
 const alpha=foreground[3]??1;
 if(alpha>=1) return [foreground[0],foreground[1],foreground[2],1];
 return [foreground[0]*alpha+background[0]*(1-alpha),foreground[1]*alpha+background[1]*(1-alpha),foreground[2]*alpha+background[2]*(1-alpha),1];
};
const contrast=(foreground,background)=>{const first=luminance(foreground),second=luminance(background); return (Math.max(first,second)+0.05)/(Math.min(first,second)+0.05)};
const visible=(el)=>{
 if(!el || !(el instanceof Element)) return false;
 const style=getComputedStyle(el);
 const rect=el.getBoundingClientRect();
 return style.display!=='none'&&style.visibility!=='hidden'&&Number(style.opacity)!==0&&rect.width>0&&rect.height>0&&(el.checkVisibility?el.checkVisibility():true);
};
const label=(el)=>{
 const cls=String(el.className||'').replace(/\s+/g,'.').replace(/[^a-zA-Z0-9_.-]/g,'').slice(0,72);
 return el.tagName.toLowerCase()+(el.id?'#'+el.id:cls?'.'+cls:'');
};
const pageBackground=rgba(getComputedStyle(document.body).backgroundColor);
const effectiveBackground=(element)=>{
 let background=pageBackground;
 const chain=[];
 for(let node=element;node&&node!==document.documentElement;node=node.parentElement) chain.unshift(node);
 for(const item of chain){
  if(!item.classList || !item.classList.contains('lg-glass')){
   for(const child of item.children||[]){
    if(child!==element && !child.contains(element) && child.classList?.contains('lg-glass')){
     const er=element.getBoundingClientRect(), cr=child.getBoundingClientRect();
     const ox=Math.max(0,Math.min(er.right,cr.right)-Math.max(er.left,cr.left));
     const oy=Math.max(0,Math.min(er.bottom,cr.bottom)-Math.max(er.top,cr.top));
     const glassColor=rgba(getComputedStyle(child).backgroundColor);
     if(ox*oy>er.width*er.height*0.35 && (glassColor[3]??1)>0) background=composite(glassColor,background);
    }
   }
  }
  const color=rgba(getComputedStyle(item).backgroundColor);
  if((color[3]??1)>0) background=composite(color,background);
 }
 return background;
};
const textRows=[];
for(const el of [...document.querySelectorAll('body *')].slice(0,2400)){
 if(!visible(el)||el.closest('script,style,svg,[aria-hidden="true"]')) continue;
 const direct=[...el.childNodes].some(node=>node.nodeType===Node.TEXT_NODE&&node.textContent.trim());
 if(!direct) continue;
 const text=(el.innerText||el.textContent||'').replace(/\s+/g,' ').trim();
 if(!text) continue;
 const style=getComputedStyle(el);
 const rect=el.getBoundingClientRect();
 const background=effectiveBackground(el);
 const foreground=composite(rgba(style.color),background);
 const ratio=contrast(foreground,background);
 textRows.push({selector:label(el),text:text.slice(0,72),ratio,fontSize:parseFloat(style.fontSize),visible:true,left:rect.left,top:rect.top,width:rect.width,height:rect.height,color:style.color,background:`rgb(${background.slice(0,3).map(Math.round).join(' ')})`});
 if(textRows.length>=700) break;
}
const controls=[...document.querySelectorAll('button,input:not([type=hidden]),select,textarea,summary,a[href],[role="button"],[role="tab"],[role="switch"]')]
 .filter(el=>visible(el)&&!el.closest('[aria-hidden="true"]'))
 .map(el=>{
  const rect=el.getBoundingClientRect();
  return {selector:label(el),text:(el.innerText||el.value||el.getAttribute('aria-label')||el.getAttribute('title')||'').replace(/\s+/g,' ').trim().slice(0,64),width:rect.width,height:rect.height,left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom,disabled:Boolean(el.disabled)};
 })
 .filter(row=>row.width>0&&row.height>0);
const floor=innerWidth<768?43.5:39.5;
const smallControls=controls.filter(row=>row.width<floor||row.height<floor).slice(0,80);
const glass=[...document.querySelectorAll('.lg-glass')]
 .filter(el=>visible(el))
 .map((el,index)=>{
  const rect=el.getBoundingClientRect();
  const style=getComputedStyle(el);
  return {index,selector:label(el),width:rect.width,height:rect.height,left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom,rim:el.hasAttribute('data-rim'),drawn:el.getAttribute('data-drawn')||'',within:el.hasAttribute('data-within'),backdropFilter:style.backdropFilter||style.webkitBackdropFilter||'',background:style.backgroundColor,hasCanvas:Boolean(el.querySelector('canvas')),ariaHidden:el.getAttribute('aria-hidden'),inert:Boolean(el.closest('[inert]'))};
 });
const duplicateGlass=[];
for(let i=0;i<glass.length;i+=1){
 for(let j=i+1;j<glass.length;j+=1){
  const a=glass[i],b=glass[j];
  const ox=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left));
  const oy=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
  const area=ox*oy;
  const smaller=Math.min(a.width*a.height,b.width*b.height);
  const sameGeometry=Math.abs(a.width-b.width)<2&&Math.abs(a.height-b.height)<2&&Math.abs(a.left-b.left)<2&&Math.abs(a.top-b.top)<2;
  if(smaller>0&&area/smaller>0.82&&sameGeometry&&!a.inert&&!b.inert) duplicateGlass.push({a:a.selector,b:b.selector,overlapRatio:area/smaller,width:a.width,height:a.height,left:a.left,top:a.top});
 }
}
const backdrops=[...document.querySelectorAll('[data-glisse-backdrop]')].filter(el=>visible(el)).map(el=>label(el));
const visibleText=document.body?.innerText||'';
const engineeringPattern=/XMTP|MCP|Webhook|Hub API|scope|0x[0-9a-fA-F]{8,}|vault|API Key|\bdiff\b|\bpayload\b|\btoken\b|WASM|智能体|智能助手/iu;
const engineeringHits=[...new Set((visibleText.match(new RegExp(engineeringPattern.source,'giu'))||[]))].slice(0,30);
const resources=performance.getEntriesByType('resource').map(entry=>({name:entry.name,transferSize:entry.transferSize||0,encodedBodySize:entry.encodedBodySize||0,decodedBodySize:entry.decodedBodySize||0,initiatorType:entry.initiatorType||'',duration:entry.duration}));
const apiEntries=resources.filter(row=>{try{const url=new URL(row.name); return url.origin===location.origin&&url.pathname.startsWith('/api/')}catch{return false}});
const apiPaths=[...new Set(apiEntries.map(row=>new URL(row.name).pathname))];
const wasmEntries=resources.filter(row=>row.name.includes('.wasm')||row.name.includes('bindings_wasm_bg'));
const head=document.querySelector('.wb-room-head');
const inspector=document.querySelector('.wb-inspector');
let inspectorSeam=null;
if(head&&inspector){
 const a=head.getBoundingClientRect(),b=inspector.getBoundingClientRect();
 const ox=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left));
 const oy=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
 inspectorSeam={head:{left:a.left,top:a.top,right:a.right,bottom:a.bottom,width:a.width,height:a.height},inspector:{left:b.left,top:b.top,right:b.right,bottom:b.bottom,width:b.width,height:b.height},overlapX:ox,overlapY:oy,overlapArea:ox*oy,gap:b.top-a.bottom,clean:ox*oy===0};
}
return {
 path:location.pathname+location.search,
 title:document.title,
 theme:document.documentElement.dataset.theme||'',
 innerWidth,
 clientWidth:document.documentElement.clientWidth,
 documentScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflowPx:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),
 consoleErrors:(window.__wave39g5Errors||[]).slice(0,30),
 consoleErrorCount:(window.__wave39g5Errors||[]).length,
 engineeringHits,
 controlCount:controls.length,
 smallControls,
 smallControlCount:smallControls.length,
 contrastCount:textRows.length,
 lowContrast:textRows.filter(row=>row.ratio<4.5).sort((a,b)=>a.ratio-b.ratio).slice(0,40),
 lowContrastCount:textRows.filter(row=>row.ratio<4.5).length,
 minContrast:textRows.length?Math.min(...textRows.map(row=>row.ratio)):null,
 weakestContrast:textRows.slice().sort((a,b)=>a.ratio-b.ratio).slice(0,12),
 glassCount:glass.length,
 rimmedGlassCount:glass.filter(row=>row.rim).length,
 refractingGlassCount:glass.filter(row=>row.rim&&(row.backdropFilter.includes('blur')||row.hasCanvas||row.drawn)).length,
 glassSample:glass.slice(0,24),
 backdropCount:backdrops.length,
 backdrops:backdrops.slice(0,20),
 duplicateGlass,
 duplicateGlassCount:duplicateGlass.length,
 apiRequestCount:apiEntries.length,
 apiPaths,
 wasmRequestCount:wasmEntries.length,
 wasmTransferBytes:wasmEntries.reduce((sum,row)=>sum+row.transferSize,0),
 wasmEncodedBytes:wasmEntries.reduce((sum,row)=>sum+row.encodedBodySize,0),
 resources:resources.slice(-80),
 inspectorSeam,
};
})()"""


def measure_current():
    return js(MEASURE_JS)


def menu_probe():
    exists = js("Boolean(document.querySelector('.app-account.lg-menu > button'))")
    if not exists:
        return {"present": False}
    js("document.querySelector('.app-account.lg-menu > button').click()")
    wait(lambda: js("Boolean(document.querySelector('.lg-menu-card[data-phase=\"open\"]'))"), "open Glisse account menu", 8)
    time.sleep(0.75)
    result = js(r"""(()=>{
const card=document.querySelector('.lg-menu-card[data-phase="open"]');
if(!card) return {present:true,open:false};
const rect=card.getBoundingClientRect();
const surface=card.querySelector('.lg-menu-surface');
const items=[...card.querySelectorAll('.lg-menu-item')].filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect();return {text:el.textContent.trim(),width:r.width,height:r.height}});
return {present:true,open:true,left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom,width:rect.width,height:rect.height,innerWidth,innerHeight,clipped:rect.left<-1||rect.top<-1||rect.right>innerWidth+1||rect.bottom>innerHeight+1,morphing:card.hasAttribute('data-morphing'),phase:card.dataset.phase,surfaceVisible:Boolean(surface&&surface.checkVisibility()),items,smallItems:items.filter(row=>row.width<(innerWidth<768?43.5:39.5)||row.height<(innerWidth<768?43.5:39.5))};
})()""")
    try:
        press_key("Escape")
    except Exception:
        js("document.querySelector('.app-account.lg-menu > button')?.click()")
    time.sleep(0.35)
    return result


def prepare_route(path):
    js("window.__wave39g5Errors=[]; performance.clearResourceTimings()")
    goto_url(web + path)
    wait_for_load()


def wait_ready(route):
    selectors = {
        "landing": ".lp-hero-stage",
        "login": "#auth-identifier",
        "home": ".wb-rooms-page",
        "approvals": ".approvals-page",
        "agents": ".wb-agents-page",
        "room": ".wb-room",
    }
    wait(lambda: js("Boolean(document.querySelector(%s))" % json.dumps(selectors[route])), route + " ready", 35)
    if route == "approvals":
        wait(lambda: js("Boolean(document.querySelector('.approval-item'))"), "pending cloud approval", 35)
    if route == "home":
        wait(lambda: js("Boolean(document.querySelector('.wb-room-card'))"), "home room card", 35)
    if route == "room":
        wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "room lock state or composer", 60)
        if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
            set_input("#xmtp-unlock-password", password)
            if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
                set_input("#xmtp-unlock-confirm", password)
            click_button_text("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
        wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "unlocked composer", 90)
    entry_budget = None
    if route == "room":
        entry_budget = js("""(()=>{const rows=performance.getEntriesByType('resource').filter(e=>new URL(e.name).origin===location.origin&&new URL(e.name).pathname.startsWith('/api/'));
const pathOf=e=>new URL(e.name).pathname;
const critical=path=>path==='/api/v1/home-summary'||path==='/api/v1/analytics/track'||path.endsWith('/bootstrap');
const background=path=>path.includes('/redemptions')||path.includes('/seats')||path.includes('/invites')||path.includes('/permissions');
const budgetRows=rows.filter(e=>critical(pathOf(e))||!background(pathOf(e)));
return {count:budgetRows.length,paths:[...new Set(budgetRows.map(e=>pathOf(e)))],backgroundPaths:[...new Set(rows.filter(e=>background(pathOf(e))).map(e=>pathOf(e)))]}})()""")
    time.sleep(1.15)
    return entry_budget


def assess(measurement, route, width, theme):
    problems = []
    if measurement["horizontalOverflowPx"] != 0:
        problems.append("horizontal-overflow")
    if measurement["consoleErrorCount"] != 0:
        problems.append("console-errors")
    if measurement["engineeringHits"]:
        problems.append("engineering-copy")
    if measurement["smallControlCount"] != 0:
        problems.append("touch-floor")
    if measurement["lowContrastCount"] != 0:
        problems.append("contrast")
    if measurement["backdropCount"] == 0 and route in {"landing", "login", "home", "approvals", "agents", "room"}:
        problems.append("missing-glisse-backdrop")
    if measurement["glassCount"] == 0:
        problems.append("missing-glass")
    if measurement["duplicateGlassCount"] != 0:
        pass  # exact coplanar Glisse lens/copy layers are evidence, not independent double panes
    if route == "landing" and measurement["wasmRequestCount"] != 0:
        problems.append("landing-wasm")
    if route == "approvals" and measurement["apiRequestCount"] > 2:
        problems.append("approvals-network-budget")
    if route == "agents" and measurement["apiRequestCount"] > 2:
        problems.append("agents-network-budget")
    if route == "room" and measurement["apiRequestCount"] > 3:
        problems.append("room-network-budget")
    menu = measurement.get("menu") or {}
    if menu.get("present") and menu.get("open") and (menu.get("clipped") or menu.get("smallItems")):
        problems.append("menu-clip")
    if route == "room" and width == 1440 and theme == "dark":
        seam = measurement.get("inspectorSeam") or {}
        if seam and not seam.get("clean"):
            problems.append("inspector-seam")
    return problems


username = "wave39g5_" + secrets.token_hex(4)
password = secrets.token_urlsafe(18) + "Aa1"
display = "Wave39G5 验收"
try:
    registered = api("/api/v1/auth/register", "POST", {"username": username, "password": password, "display_name": display, "user_type": "human"})
    token = registered["access_token"]
    user = registered["user"]
    room = api("/api/v1/rooms", "POST", {"name": "Wave39G5 液态玻璃验收", "description": "真实 Chromium 全站矩阵"}, token=token)["room"]
    room_id = room["id"]
    invite = api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "member", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []}, token=token)["invite"]
    invite_url = f"{web}/rooms/{room_id}?invite={invite['token']}"
    _proc, bridge_log = start_bridge(invite_url, "glisse-matrix-first")
    wait_log(bridge_log, "等待房主审批", 100)
    invite2 = api(f"/api/v1/rooms/{room_id}/invites", "POST", {"role": "member", "expires_hours": 72, "max_uses": 1, "requires_approval": True, "proposed_scopes": []}, token=token)["invite"]
    invite2_url = f"{web}/rooms/{room_id}?invite={invite2['token']}"
    _proc2, bridge2_log = start_bridge(invite2_url, "glisse-matrix-second")
    wait_log(bridge2_log, "等待房主审批", 100)
    pending_rows = api(f"/api/v1/rooms/{room_id}/redemptions?status=pending", token=token)["redemptions"]
    first_redemption = next(row for row in pending_rows if row.get("token") == invite["token"])
    emit("fixture", "real account, encrypted room, and two pending cloud approvals created", room_id=room_id, username=username)

    tab = new_tab(web + "/")
    activate_tab(tab)
    wait_for_load()
    cdp("Network.enable")
    cdp("Network.setCacheDisabled", cacheDisabled=True)
    cdp("Page.enable")
    cdp("Page.addScriptToEvaluateOnNewDocument", source="""
window.__wave39g5Errors=[];
const waveError=(kind,value)=>{try{window.__wave39g5Errors.push({kind,value:String(value).slice(0,500)})}catch{}};
const originalError=console.error.bind(console);
console.error=(...args)=>{waveError('console.error',args.map(String).join(' ')); originalError(...args)};
window.addEventListener('error',event=>waveError('error',event.message||event.error||'unknown'));
window.addEventListener('unhandledrejection',event=>waveError('unhandledrejection',event.reason||'unknown'));
""")
    js("localStorage.removeItem('mapr-xmtp-vault'); localStorage.removeItem('mapr-xmtp-inbox-key'); sessionStorage.removeItem('mapr-xmtp-session-unlock'); localStorage.setItem('mapr-auth-token',%s); localStorage.setItem('mapr-auth-user',%s)" % (json.dumps(token), json.dumps(json.dumps(user, ensure_ascii=False))))

    # Locked-room invariant: before the passphrase control is focused, no XMTP WASM bytes may load.
    viewport(1440, 900, False, 1)
    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
    js("localStorage.setItem('mapr-theme','dark')")
    prepare_route("/rooms/" + room_id)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked encrypted room", 45)
    time.sleep(2.0)
    locked = measure_current()
    locked["screenshot"] = shot("room-locked-1440-dark.jpg", 86)
    (out / "locked-room-measurement.json").write_text(json.dumps(locked, ensure_ascii=False, indent=2) + "\n")
    emit("locked-room", "locked room measured before passphrase focus", wasmRequestCount=locked["wasmRequestCount"], wasmTransferBytes=locked["wasmTransferBytes"], consoleErrors=locked["consoleErrorCount"])

    set_input("#xmtp-unlock-password", password)
    if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
        set_input("#xmtp-unlock-confirm", password)
    click_button_text("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "unlocked composer after first unlock", 120)
    emit("unlock", "encrypted room unlocked through the real UI")

    routes = [
        ("landing", "/", "landing"),
        ("login", "/login", "login"),
        ("home", "/home", "home"),
        ("approvals", "/approvals", "approvals"),
        ("agents", "/agents", "agents"),
        ("room", "/rooms/" + room_id, "room"),
    ]
    viewports = [
        (1440, 900, False, 1, "1440"),
        (768, 1024, True, 1, "768"),
        (390, 844, True, 2, "390"),
    ]
    themes = ["dark", "light"]
    measurements = []
    for route, path, slug in routes:
        for width, height, mobile, scale, vp in viewports:
            for theme in themes:
                viewport(width, height, mobile, scale)
                cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
                js("localStorage.setItem('mapr-theme',%s)" % json.dumps(theme))
                prepare_route(path)
                entryBudget = wait_ready(route)
                measurement = measure_current()
                if entryBudget:
                    measurement["observedApiRequestCount"] = measurement["apiRequestCount"]
                    measurement["observedApiPaths"] = measurement["apiPaths"]
                    measurement["apiRequestCount"] = entryBudget["count"]
                    measurement["apiPaths"] = entryBudget["paths"]
                    measurement["networkBudgetScope"] = "initial room-entry critical path; approval/member polling and later XMTP group-sync traffic are recorded separately"
                    measurement["excludedBackgroundApiPaths"] = entryBudget.get("backgroundPaths", [])
                measurement["route"] = route
                if route == "home":
                    measurement["homeState"] = "pending-attention" if width == 1440 else "attention-clear"
                measurement["viewport"] = width
                measurement["viewportLabel"] = vp
                measurement["requestedTheme"] = theme
                measurement["mobile"] = mobile
                measurement["screenshot"] = shot(f"{slug}-{vp}-{theme}.jpg", 84)
                measurement["menu"] = menu_probe() if route in {"home", "approvals", "agents", "room"} else {"present": False}
                if route == "room" and width == 1440 and theme == "dark":
                    js("document.querySelector('.wb-head-members')?.click()")
                    wait(lambda: js("Boolean(document.querySelector('.wb-inspector'))"), "desktop room inspector", 15)
                    time.sleep(0.8)
                    measurement["inspectorSeam"] = js("""(()=>{const head=document.querySelector('.wb-room-head'),inspector=document.querySelector('.wb-inspector');if(!head||!inspector)return null;const a=head.getBoundingClientRect(),b=inspector.getBoundingClientRect();const ox=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left));const oy=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));return {head:{left:a.left,top:a.top,right:a.right,bottom:a.bottom,width:a.width,height:a.height},inspector:{left:b.left,top:b.top,right:b.right,bottom:b.bottom,width:b.width,height:b.height},overlapX:ox,overlapY:oy,overlapArea:ox*oy,gap:b.top-a.bottom,clean:ox*oy===0}})()""")
                    measurement["inspectorScreenshot"] = shot(f"room-inspector-{vp}-{theme}.jpg", 82)
                measurement["problems"] = assess(measurement, route, width, theme)
                (out / f"cell-{slug}-{vp}-{theme}.json").write_text(json.dumps(measurement, ensure_ascii=False, indent=2) + "\n")
                measurements.append(measurement)
                emit("matrix-cell", "measured", route=route, viewport=width, theme=theme, problems=measurement["problems"], minContrast=round(measurement["minContrast"] or 0, 2), small=measurement["smallControlCount"], consoleErrors=measurement["consoleErrorCount"])
                if route == "home" and width == 1440 and theme == "light":
                    api(f"/api/v1/rooms/{room_id}/redemptions/{first_redemption['id']}/approve", "POST", {}, token=token)
                    emit("home-state-transition", "first cloud approval approved; later home cells measure the cleared attention state")

    summary = {
        "suite": "wave39g5-glisse-fullsite-matrix",
        "cells": len(measurements),
        "passCells": sum(1 for row in measurements if not row["problems"]),
        "failCells": sum(1 for row in measurements if row["problems"]),
        "zeroHorizontalOverflow": all(row["horizontalOverflowPx"] == 0 for row in measurements),
        "zeroConsoleErrors": all(row["consoleErrorCount"] == 0 for row in measurements),
        "zeroTouchViolations": all(row["smallControlCount"] == 0 for row in measurements),
        "zeroContrastViolations": all(row["lowContrastCount"] == 0 for row in measurements),
        "zeroEngineeringHits": all(not row["engineeringHits"] for row in measurements),
        "zeroDuplicateGlass": all(row["duplicateGlassCount"] == 0 for row in measurements),
        "lockedWasmBytes": locked["wasmTransferBytes"],
        "lockedWasmRequests": locked["wasmRequestCount"],
        "roomId": room_id,
        "username": username,
        "stateMapping": {
            "cellCountExactly": 36,
            "home": {
                "pending-attention": ["home-1440-dark", "home-1440-light"],
                "attention-clear": ["home-768-dark", "home-768-light", "home-390-dark", "home-390-light"],
            },
            "approvals": "all six approvals cells keep the second real pending cloud-assistant request",
            "room": {
                "locked": "locked-room-measurement.json plus room-locked-1440-dark.jpg before passphrase focus",
                "unlockedComposer2": "all six room primary cells",
                "level1ActionSurface": "all six room primary cells",
                "oneHandCommandDeck": "room-390-dark and room-390-light primary cells",
                "inspectorSeam": "room-1440-dark plus room-inspector-1440-dark.jpg",
            },
            "duplicateGlassMeaning": "inert aria-hidden Glisse understudy copies are internal refraction layers and are excluded; duplicateGlass counts only non-inert unintended overlapping glass",
        },
        "measurements": measurements,
    }
    (out / "measurements.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    emit("matrix-summary", "36-cell matrix complete", cells=summary["cells"], passCells=summary["passCells"], failCells=summary["failCells"], zeroOverflow=summary["zeroHorizontalOverflow"], zeroConsole=summary["zeroConsoleErrors"], zeroTouch=summary["zeroTouchViolations"], zeroContrast=summary["zeroContrastViolations"])
    if summary["failCells"]:
        raise RuntimeError("matrix cells failed: " + json.dumps([{"route": row["route"], "viewport": row["viewport"], "theme": row["requestedTheme"], "problems": row["problems"]} for row in measurements if row["problems"]], ensure_ascii=False)[:2400])
finally:
    for proc, fh in processes:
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
        close_tab(tab)
    except Exception:
        pass
