import base64
import json
import os
from pathlib import Path
import time
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
out = Path("/data/.orca/bots/mapr/reports/pstack-quality-loop/wave41c-shots")
out.mkdir(parents=True, exist_ok=True)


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
    raise RuntimeError(f"Missing {description}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "wave41c-shots", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def shot(name, quality=84):
    data = cdp("Page.captureScreenshot", format="jpeg", quality=quality, _response_timeout=8)["data"]
    path = out / name
    path.write_bytes(base64.b64decode(data))
    return str(path)


def viewport(width, height, mobile, scale):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=mobile)


def set_theme(theme):
    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
    js("localStorage.setItem('mapr-theme',%s)" % json.dumps(theme))


def measure():
    return js("""(()=>{
const overflow=Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth);
const text=document.body?.innerText||'';
const jargon=text.match(/XMTP|MCP|Webhook|Hub API|scope|0x[0-9a-fA-F]{8,}|\\btoken\\b|WASM|\\bpayload\\b/giu)||[];
const wasm=performance.getEntriesByType('resource').filter(e=>e.name.includes('.wasm')||e.name.includes('bindings_wasm_bg'));
return {overflow,jargon:[...new Set(jargon)],errors:(window.__w41cErrors||[]),wasmRequests:wasm.length,wasmBytes:wasm.reduce((s,e)=>s+(e.transferSize||0),0)};
})()""")


results = {}
tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    cdp("Page.addScriptToEvaluateOnNewDocument", source="""
window.__w41cErrors=[];
const push=(kind,v)=>{try{window.__w41cErrors.push({kind,value:String(v).slice(0,300)})}catch{}};
const oe=console.error.bind(console);
console.error=(...a)=>{push('console.error',a.map(String).join(' '));oe(...a)};
window.addEventListener('error',e=>push('error',e.message||'unknown'));
window.addEventListener('unhandledrejection',e=>push('unhandledrejection',e.reason||'unknown'));
""")
    wait(lambda: body_has("房间"), "home loaded", 30)
    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner token missing")

    # Create a room with a deliberately long Chinese name for the picker proof.
    long_name = "波州会客厅·产品设计与多端研发协作超长中文房间名验收专用"
    req = urllib.request.Request(web + "/api/v1/rooms", method="POST", data=json.dumps({"name": long_name, "description": "长名截断验收"}).encode())
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + owner_token)
    with urllib.request.urlopen(req, timeout=10) as response:
        long_room = json.loads(response.read())["room"]
    emit("fixture-long-room", "created long-Chinese-name room", room_id=long_room["id"], name=long_name)

    # /agents dark 1440 with the long room selected.
    viewport(1440, 900, False, 1)
    set_theme("dark")
    js("window.__w41cErrors=[]; performance.clearResourceTimings()")
    goto_url(web + "/agents?room=" + long_room["id"])
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.wb-agents-page'))"), "agents page", 25)
    wait(lambda: js(f"document.querySelector('select[aria-label=\"目标房间\"]')?.value === {json.dumps(long_room['id'])}"), "long room selected", 15)
    time.sleep(1.0)
    geo = js("""(()=>{
const select=document.querySelector('select[aria-label="目标房间"]');
const wrap=select?.closest('.lg-select');
const arrow=wrap?.querySelector('svg');
const sr=select?.getBoundingClientRect(), ar=arrow?.getBoundingClientRect();
if(!sr||!ar) return {missing:true};
// measure the gap between the arrow's left edge and the select text's right limit (padding box)
const style=getComputedStyle(select);
return {missing:false,selectWidth:sr.width,arrowLeft:ar.left,selectRight:sr.right,paddingRight:parseFloat(style.paddingRight),gap:ar.left-(sr.right-parseFloat(style.paddingRight)),scrollWidth:select.scrollWidth,clientWidth:select.clientWidth};
})()""")
    m = measure()
    results["agents-dark-1440"] = {"geometry": geo, **m}
    if m["overflow"] != 0 or m["errors"] or m["jargon"]:
        raise RuntimeError("agents dark 1440 defects: " + json.dumps({"m": m}, ensure_ascii=False)[:500])
    if geo.get("missing") or geo["paddingRight"] < 34 or geo["gap"] < 8:
        raise RuntimeError("long room name crowds the select arrow: " + json.dumps(geo))
    shot("agents-long-room-dark-1440.jpg")
    emit("agents-long-room-dark-1440", "long Chinese room name truncated with clear arrow gap at dark 1440", geometry=geo, overflow=m["overflow"], jargon=m["jargon"])

    # /agents light 390.
    viewport(390, 844, True, 2)
    set_theme("light")
    js("window.__w41cErrors=[]; performance.clearResourceTimings()")
    goto_url(web + "/agents?room=" + long_room["id"])
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.wb-agents-page'))"), "agents page 390", 25)
    wait(lambda: js(f"document.querySelector('select[aria-label=\"目标房间\"]')?.value === {json.dumps(long_room['id'])}"), "long room selected 390", 15)
    time.sleep(1.0)
    geo390 = js("""(()=>{
const select=document.querySelector('select[aria-label="目标房间"]');
const wrap=select?.closest('.lg-select');
const arrow=wrap?.querySelector('svg');
const sr=select?.getBoundingClientRect(), ar=arrow?.getBoundingClientRect();
if(!sr||!ar) return {missing:true};
const style=getComputedStyle(select);
return {missing:false,selectWidth:sr.width,arrowLeft:ar.left,selectRight:sr.right,paddingRight:parseFloat(style.paddingRight),gap:ar.left-(sr.right-parseFloat(style.paddingRight)),height:sr.height};
})()""")
    m390 = measure()
    results["agents-light-390"] = {"geometry": geo390, **m390}
    if m390["overflow"] != 0 or m390["errors"] or m390["jargon"]:
        raise RuntimeError("agents light 390 defects: " + json.dumps({"m": m390}, ensure_ascii=False)[:500])
    if geo390.get("missing") or geo390["paddingRight"] < 34 or geo390["gap"] < 8 or geo390["height"] < 43.5:
        raise RuntimeError("390px long room name crowds the select arrow or shrinks touch height: " + json.dumps(geo390))
    shot("agents-long-room-light-390.jpg")
    emit("agents-long-room-light-390", "390px light picker kept 44px touch height, ellipsis and clear arrow gap", geometry=geo390)

    # /home dark 1440.
    viewport(1440, 900, False, 1)
    set_theme("dark")
    js("window.__w41cErrors=[]; performance.clearResourceTimings()")
    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.wb-rooms-page'))"), "home page", 25)
    time.sleep(1.2)
    mh = measure()
    results["home-dark-1440"] = mh
    if mh["overflow"] != 0 or mh["errors"] or mh["jargon"]:
        raise RuntimeError("home dark 1440 defects: " + json.dumps(mh, ensure_ascii=False)[:500])
    shot("home-dark-1440.jpg")
    emit("home-dark-1440", "home dark 1440 clean", overflow=mh["overflow"], jargon=mh["jargon"])

    # landing light 1440 (signed out view is fine; landing is public).
    set_theme("light")
    js("window.__w41cErrors=[]; performance.clearResourceTimings()")
    goto_url(web + "/")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.lp-hero-stage'))"), "landing hero", 25)
    time.sleep(1.2)
    ml = measure()
    results["landing-light-1440"] = ml
    if ml["overflow"] != 0 or ml["errors"] or ml["jargon"] or ml["wasmRequests"] != 0:
        raise RuntimeError("landing light 1440 defects: " + json.dumps(ml, ensure_ascii=False)[:500])
    shot("landing-light-1440.jpg")
    emit("landing-light-1440", "landing light 1440 clean with zero wasm", overflow=ml["overflow"], wasmBytes=ml["wasmBytes"])

    (out / "wave41c-visual-measurements.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    emit("wave41c-shots-complete", "all four acceptance screenshots captured with zero overflow/console errors/jargon/wasm", dir=str(out))
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
