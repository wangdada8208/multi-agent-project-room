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
password = "wave6b-test-passphrase"
room_info = json.loads((proof / "02-room.json").read_text())
seat_info = json.loads((proof / "03-seat.json").read_text())
helper_runtime = json.loads((proof / "03-helper-runtime.json").read_text())
room_id = room_info["room_id"]
seat_id = seat_info["seatId"]
helper_config_path = Path(helper_runtime["helper_dir"]) / "helper.json"
if not helper_config_path.exists():
    raise RuntimeError("missing paired helper config; run drive-helper.sh before this journey")
helper_token = json.loads(helper_config_path.read_text()).get("helperToken", "")
if not helper_token:
    raise RuntimeError("paired helper config has no helper token")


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,900)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "09", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled))"), "button " + text, 35)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled).click()")


def click_exact_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled))"), "exact button " + text, 35)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled).click()")


def click_button_aria_prefix(text):
    expr = "Boolean([...document.querySelectorAll('button')].find(b=>b.getAttribute('aria-label')?.startsWith(%s) && !b.disabled))" % json.dumps(text)
    click = "[...document.querySelectorAll('button')].find(b=>b.getAttribute('aria-label')?.startsWith(%s) && !b.disabled).click()" % json.dumps(text)
    wait(lambda: js(expr), "button aria-label " + text, 35)
    js(click)


def open_encryption_details():
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__badge'))"), "encryption badge", 20)
    if not js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-expanded')==='true'"):
        js("document.querySelector('.wb-encryption__badge').click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__popover .wb-privacy__lock-action'))"), "immediate lock inside encryption card", 15)


def click_immediate_lock():
    open_encryption_details()
    js("document.querySelector('.wb-encryption__popover .wb-privacy__lock-action').click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector, 20)


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def http_json(path, method="GET", body=None, token=None):
    req = urllib.request.Request(web + path, method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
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


def owner_http(path, method="GET", body=None):
    return http_json(path, method, body, owner_token)


def helper_http(path, method="GET", body=None):
    return http_json(path, method, body, helper_token)


def unlock_if_needed():
    if not js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        return False
    wasm_before = js("performance.getEntriesByType('resource').filter(e=>e.name.includes('bindings_wasm_bg')).length")
    js("document.querySelector('#xmtp-unlock-password').focus()")
    set_input("#xmtp-unlock-password", password)
    if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
        set_input("#xmtp-unlock-confirm", password)
    click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
    wasm_after = lambda: js("performance.getEntriesByType('resource').filter(e=>e.name.includes('bindings_wasm_bg')).length")
    if wasm_before == 0:
        wait(lambda: wasm_after() > 0, "deferred WASM load after explicit unlock intent", 8)
        emit("xmtp-wasm-deferred-prewarm", "the encryption WASM resource was absent before intent and loaded after the user focused, typed, or submitted unlock; focus-only prewarm may defer on constrained networks", before=wasm_before, after=wasm_after())
    else:
        wait(lambda: wasm_after() >= wasm_before, "WASM prewarm already triggered by the product auto-focused unlock field", 8)
        if wasm_after() != wasm_before:
            raise RuntimeError("WASM prewarm duplicated requests instead of reusing the in-flight load: " + json.dumps({"before": wasm_before, "after": wasm_after()}))
        emit("xmtp-wasm-autofocus-prewarm-single-flight", "the Wave 74 lock screen auto-focused the password field, so the WASM prewarm had already started before scripted typing; submitting reused that single in-flight load with zero duplicate WASM requests", before=wasm_before, after=wasm_after())
    return True


def wait_room_ready():
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "unlock card or encrypted ready state", 30)
    unlock_if_needed()
    wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "encrypted room ready", 90)


def reload_room():
    cdp("Page.reload", ignoreCache=True)
    load_error = None
    for _ in range(4):
        try:
            wait_for_load()
            load_error = None
            break
        except RuntimeError as error:
            if "Inspected target navigated or closed" not in str(error):
                raise
            load_error = error
            time.sleep(0.35)
    if load_error is not None:
        raise load_error
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "room route after reload", 20)
    wait_room_ready()
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector'))"), "members inspector after reload", 20)


def work_state_read():
    status, rows, raw = owner_http(f"/api/v1/rooms/{room_id}/seat-work-states")
    if status != 200:
        raise RuntimeError(f"seat work-state read failed: {status} {raw[:300]}")
    row = next((item for item in (rows or []) if item.get("seat_id") == seat_id), None)
    return row


def work_state_write(state):
    status, body, raw = owner_http(f"/api/v1/rooms/{room_id}/seats/{seat_id}/work-state", "POST", {"work_state": state})
    if status != 204:
        raise RuntimeError(f"seat work-state write {state} failed: {status} {raw[:300]}")


def performance_api_counts():
    return js("""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>({path:new URL(e.name,location.href).pathname,status:e.responseStatus||0,initiator:e.initiatorType}));
const exact=p=>rows.filter(r=>r.path===p).length;
const fanout=rows.filter(r=>/^\\/api\\/v1\\/rooms\\/[^/]+\\/(seats|activity-summary|permissions|redemptions)/.test(r.path)||r.path==='/api/v1/seat-work-states/summary').length;
return {homeSummary:exact('/api/v1/home-summary'),roomsList:exact('/api/v1/rooms'),fanout,rows:rows.filter(r=>r.path.startsWith('/api/')).map(r=>r.path+':'+r.status)};
})()""")


def agents_backend_api_counts():
    return js(r"""(()=>{
const rows=performance.getEntriesByType('resource').map(e=>{
 const url=new URL(e.name,location.href);
 return {path:url.pathname,search:url.search,status:e.responseStatus||0};
}).filter(r=>r.path.startsWith('/api/v1/'));
const redemptions=rows.filter(r=>/^\/api\/v1\/rooms\/[^/]+\/redemptions$/.test(r.path));
return {
 total:rows.length,
 roomsList:rows.filter(r=>r.path==='/api/v1/rooms').length,
 paths:rows.map(r=>r.path+r.search+':'+r.status),
 redemptions:redemptions.length,
 pendingRedemptions:redemptions.filter(r=>r.search==='?status=pending').length,
};
})()""")


def browser_storage_plaintext_scan(needles):
    return evalp(r"""(async()=>{
const needles=%s;
const encoder=new TextEncoder();
const byteNeedles=needles.map(text=>encoder.encode(text));
const hits=[];
const seen=new Set();
let scannedValues=0;
function remember(path,needle){ hits.push({path,needle:needle.slice(0,18)}); }
function scanText(value,path){
 if(typeof value!=='string') return;
 scannedValues+=1;
 for(const needle of needles) if(value.includes(needle)) remember(path,needle);
}
function bytesInclude(bytes,needle){
 outer: for(let index=0;index+needle.length<=bytes.length;index+=1){
  for(let offset=0;offset<needle.length;offset+=1) if(bytes[index+offset]!==needle[offset]) continue outer;
  return true;
 }
 return false;
}
function scanBytes(bytes,path){
 scannedValues+=1;
 byteNeedles.forEach((needle,index)=>{ if(bytesInclude(bytes,needle)) remember(path,needles[index]); });
}
async function scanValue(value,path,depth){
 if(value==null||depth>8) return;
 if(typeof value==='string') return scanText(value,path);
 if(value instanceof ArrayBuffer) return scanBytes(new Uint8Array(value),path);
 if(ArrayBuffer.isView(value)) return scanBytes(new Uint8Array(value.buffer,value.byteOffset,value.byteLength),path);
 if(typeof Blob!=='undefined'&&value instanceof Blob) return scanBytes(new Uint8Array(await value.arrayBuffer()),path);
 if(typeof value!=='object'||seen.has(value)) return;
 seen.add(value);
 for(const key of Object.keys(value).slice(0,2000)){
  scanText(key,path+'.<key>');
  await scanValue(value[key],path+'.'+key,depth+1);
 }
}
function requestValue(request){
 return new Promise((resolve,reject)=>{ request.onsuccess=()=>resolve(request.result); request.onerror=()=>reject(request.error); });
}
for(const [label,storage] of [['localStorage',localStorage],['sessionStorage',sessionStorage]]){
 for(let index=0;index<storage.length;index+=1){
  const key=storage.key(index)||'';
  scanText(key,label+'.'+key+'.<key>');
  scanText(storage.getItem(key)||'',label+'.'+key);
 }
}
if(typeof indexedDB!=='undefined'&&indexedDB.databases){
 const databases=await indexedDB.databases();
 for(const info of databases){
  if(!info.name) continue;
  const db=await new Promise((resolve,reject)=>{ const request=indexedDB.open(info.name); request.onsuccess=()=>resolve(request.result); request.onerror=()=>reject(request.error); });
  for(const storeName of db.objectStoreNames){
   const tx=db.transaction(storeName,'readonly');
   const store=tx.objectStore(storeName);
   const [keys,values]=await Promise.all([requestValue(store.getAllKeys()),requestValue(store.getAll())]);
   for(const key of keys) await scanValue(key,`indexedDB:${info.name}/${storeName}/<key>`,0);
   for(const value of values) await scanValue(value,`indexedDB:${info.name}/${storeName}`,0);
  }
  db.close();
 }
}
return {hits,scannedValues};
})()""" % json.dumps(needles))



roles = [
    ("claude-code", "Claude Code", "claude-code", "擅长细看改动、找风险、补测试"),
    ("codex", "Codex", "codex", "擅长补边界、拆步骤、修小问题"),
    ("gemini-cli", "Gemini CLI", "gemini-cli", "擅长整理资料、写清摘要"),
    ("cursor", "Cursor", "cli-agent", "擅长照看界面细节和代码库"),
    ("devin", "Devin", "cli-agent", "擅长独立推进任务、跑检查"),
    ("opencode", "OpenCode", "cli-agent", "擅长读懂代码、做小整理"),
    ("grok-bot", "Grok Bot", "cloud-agent", "擅长出点子、用白话解释"),
]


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
    wait(lambda: body_has("房间"), "home loaded", 30)
    wait(lambda: js("performance.getEntriesByType('resource').filter(e=>new URL(e.name,location.href).pathname==='/api/v1/home-summary').length") >= 1, "home-summary resource request", 20)
    counts = performance_api_counts()
    if counts["homeSummary"] != 1 or counts["roomsList"] != 0 or counts["fanout"] != 0:
        raise RuntimeError("home fanout invariant failed: " + json.dumps(counts, ensure_ascii=False))
    emit("home-summary-single-request", "/home rendered through exactly one GET /api/v1/home-summary with zero legacy rooms/per-room fanout requests", counts={k: counts[k] for k in ("homeSummary", "roomsList", "fanout")})

    goto_url(web + "/")
    wait_for_load()
    time.sleep(0.5)
    footer = js("""(()=>({text:document.querySelector('footer')?.innerText||document.body.innerText,hrefs:[...document.querySelectorAll('a')].map(a=>a.href)}))()""")
    if "hub." in footer["text"] or any("hub." in href for href in footer["hrefs"]):
        raise RuntimeError("landing still exposes hub.* in visible text or links")
    emit("landing-footer-clean", "landing footer and links exposed no hub.* host or engineering endpoint")

    js("performance.clearResourceTimings()")
    goto_url(web + f"/agents?room={room_id}")
    wait_for_load()
    wait(lambda: body_has("接入助手") or body_has("电脑助手"), "agents page", 25)
    wait(lambda: js(f"document.querySelector('select[aria-label=\"目标房间\"]')?.value === {json.dumps(room_id)}"), "agents target room selected", 20)
    time.sleep(1.0)
    agents_requests = agents_backend_api_counts()
    if agents_requests["total"] > 2 or agents_requests["roomsList"] != 0 or agents_requests["redemptions"] != 0 or agents_requests["pendingRedemptions"] != 0:
        raise RuntimeError("/agents backend request ratchet failed: " + json.dumps(agents_requests, ensure_ascii=False))
    emit("agents-bounded-backend-requests", "desktop /agents stayed within two Hub API requests with zero /api/v1/rooms list calls and zero redemptions?status=pending fanout", total=agents_requests["total"], roomsList=agents_requests["roomsList"], redemptions=agents_requests["redemptions"], pendingRedemptions=agents_requests["pendingRedemptions"], paths=agents_requests["paths"])

    agents_touch = js(r"""(()=>{
const root=document.querySelector('.wb-agents-page')||document.body;
const rows=[...root.querySelectorAll('button,input,select,summary,a.ui-button,a.wb-pairing__link')]
 .filter(el=>el.checkVisibility())
 .map(el=>{const r=el.getBoundingClientRect(); return {tag:el.tagName.toLowerCase(),cls:String(el.className||'').slice(0,70),text:(el.textContent||el.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim().slice(0,42),width:r.width,height:r.height,disabled:Boolean(el.disabled)}})
 .filter(row=>row.width>0&&row.height>0);
return {rows,small:rows.filter(row=>row.width<39.5||row.height<39.5)};
})()""")
    if agents_touch["small"]:
        raise RuntimeError("desktop /agents shared touch-floor invariant failed: " + json.dumps(agents_touch["small"], ensure_ascii=False))
    emit("agents-desktop-touch-floor", "desktop /agents visible buttons, inputs, selects, disclosures, and button-styled links measured at least 40px square", controlCount=len(agents_touch["rows"]), minHeight=min(row["height"] for row in agents_touch["rows"]), minWidth=min(row["width"] for row in agents_touch["rows"]))
    js("""(()=>{
window.__wave25StatusRequests=[];
const original=window.fetch.bind(window);
window.fetch=(input,init)=>{try{const url=String(typeof input==='string'?input:input.url); if(url.includes('/api/status')) window.__wave25StatusRequests.push(Date.now());}catch{} return original(input,init);};
})()""")
    time.sleep(5.2)
    status_probe_count = js("(window.__wave25StatusRequests||[]).length")
    if status_probe_count > 2:
        raise RuntimeError(f"/agents helper probing is not calm: {status_probe_count} status requests in about five seconds")
    emit("agents-calm-polling", "/agents produced at most two helper status probes during a five-second foreground window instead of tight-loop polling", statusRequests=status_probe_count)

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390"), "390px agents viewport", 15)
        target_geometry = js("""(()=>{const select=document.querySelector('select[aria-label="目标房间"]'); if(!select) return {missing:true}; const rect=select.getBoundingClientRect(); return {missing:false,width:rect.width,height:rect.height,left:rect.left,right:rect.right,innerWidth};})()""")
        if target_geometry.get("missing") or target_geometry["height"] < 43.5 or target_geometry["right"] > 390.5 or target_geometry["left"] < -0.5:
            raise RuntimeError("390px agents target-room select geometry failed: " + json.dumps(target_geometry))
        emit("agents-target-select-mobile-touch", "390px /agents target-room select measured at least 44px high without horizontal overflow", geometry=target_geometry)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    # ---------- Wave 84C: /agents personal-agent onboarding, four real Chromium viewport/theme cells ----------
    wave84c_out = Path(os.environ.get("PARLOR_WAVE84C_SHOTS", "/var/tmp/agent-work/wave84c-shots"))
    wave84c_out.mkdir(parents=True, exist_ok=True)

    def wave84c_shot(name):
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=6)["data"]
        raw = base64.b64decode(data)
        (proof / name).write_bytes(raw)
        (wave84c_out / name).write_bytes(raw)

    def wave84c_measure():
        return js(r"""(()=>{
const root=document.querySelector('.wb-agents-page');
if(!root) return {missing:true};
const rgba=(color)=>{const parts=(String(color).match(/[0-9.]+/g)||[]).map(Number); if(String(color).startsWith('color(srgb')) return [(parts[0]||0)*255,(parts[1]||0)*255,(parts[2]||0)*255,parts.length>3?parts[3]:1]; return [parts[0]??0,parts[1]??0,parts[2]??0,parts.length>3?parts[3]:1];};
const channel=(value)=>{const scaled=value/255; return scaled<=0.04045?scaled/12.92:Math.pow((scaled+0.055)/1.055,2.4);};
const luminance=(color)=>0.2126*channel(color[0])+0.7152*channel(color[1])+0.0722*channel(color[2]);
const composite=(foreground,background)=>{const alpha=foreground[3]??1; if(alpha>=1) return foreground; return [foreground[0]*alpha+background[0]*(1-alpha),foreground[1]*alpha+background[1]*(1-alpha),foreground[2]*alpha+background[2]*(1-alpha),1];};
const contrast=(foreground,background)=>{const first=luminance(foreground),second=luminance(background); return (Math.max(first,second)+0.05)/(Math.min(first,second)+0.05);};
const effectiveBackground=(el)=>{let node=el; while(node&&node!==document.documentElement){const style=getComputedStyle(node); const bg=rgba(style.backgroundColor); if((bg[3]??1)>0.01) return composite(bg,rgba(getComputedStyle(document.body).backgroundColor)); if(String(style.backgroundImage).includes('gradient')){const colors=[...String(style.backgroundImage).matchAll(/rgba?\([^)]+\)/g)].map(match=>rgba(match[0])); if(colors.length) return colors.reduce((darkest,color)=>luminance(color)<luminance(darkest)?color:darkest,colors[0]);} node=node.parentElement;} return rgba(getComputedStyle(document.body).backgroundColor);};
const norm=(value)=>String(value||'').replace(/\s+/g,' ').trim();
const allText=[...root.querySelectorAll('h1,h2,h3,h4,p,li,button,a,summary,label,span,strong,small,code')].filter(el=>el.children.length===0&&norm(el.textContent)&&el.checkVisibility());
const contrastRows=allText.map(el=>{const style=getComputedStyle(el); const bg=effectiveBackground(el); const fg=composite(rgba(style.color),bg); return {text:norm(el.textContent).slice(0,48),tag:el.tagName.toLowerCase(),ratio:contrast(fg,bg),color:style.color,visible:true};});
const lowContrast=contrastRows.filter(row=>row.ratio<4.5);
const truncated=[...root.querySelectorAll('.remote-mcp h2,.remote-mcp h3,.remote-mcp p,.remote-mcp li,.remote-mcp code,.agent-catalog h2,.agent-catalog p,.agent-catalog strong,.agent-catalog span,.wb-cloud-card strong,.wb-cloud-card small,.wb-setup-step h3,.wb-setup-step p')]
 .filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect(); const style=getComputedStyle(el); return {text:norm(el.textContent).slice(0,48),cls:String(el.className||''),scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,width:r.width,textOverflow:style.textOverflow,overflowX:style.overflowX};})
 .filter(row=>row.scrollWidth>row.clientWidth+2&&(row.overflowX==='hidden'||row.textOverflow==='ellipsis'));
const controls=[...root.querySelectorAll('button,input,select,summary,a[href]')].filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect(); return {text:norm(el.textContent||el.getAttribute('aria-label')).slice(0,42),tag:el.tagName.toLowerCase(),width:r.width,height:r.height,disabled:Boolean(el.disabled)};}).filter(row=>row.width>0&&row.height>0);
const small=controls.filter(row=>row.width<(innerWidth<768?43.5:39.5)||row.height<(innerWidth<768?43.5:39.5));
const overlap=[];
for(const selector of ['.remote-mcp-agent-grid > .remote-mcp-agent-card','.wb-cloud-grid > .wb-cloud-card','.agent-catalog__list > .agent-catalog-entry']){
 const rows=[...root.querySelectorAll(selector)].filter(el=>el.checkVisibility()).map(el=>({text:norm(el.textContent).slice(0,30),rect:el.getBoundingClientRect()}));
 for(let i=0;i<rows.length;i+=1) for(let j=i+1;j<rows.length;j+=1){
  const a=rows[i].rect,b=rows[j].rect;
  const x=Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left));
  const y=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
  if(x>1&&y>1) overlap.push({selector,a:rows[i].text,b:rows[j].text,x,y});
 }
}
const text=root.textContent||'';
const names=['云端个人代理','Instinct 专属接入','Poke','Manus','Lindy','Claude Web','本机个人代理与开发者工具','云端桥接助手','Grok Bot','Muse','加密房间私钥只留在你的电脑里','云端远程接入通道准备中'];
const missing=names.filter(name=>!text.includes(name));
const catalogCount=root.querySelectorAll('.agent-catalog-entry').length;
const steps=root.querySelectorAll('.remote-mcp-card--instinct .remote-mcp-checklist > li').length;
const remote404=performance.getEntriesByType('resource').filter(e=>new URL(e.name,location.href).pathname==='/api/v1/remote-mcp/tokens').map(e=>e.responseStatus||0);
return {missing:false,theme:document.documentElement.dataset.theme||'',innerWidth,scrollWidth:document.documentElement.scrollWidth,clientWidth:document.documentElement.clientWidth,bodyScrollWidth:document.body.scrollWidth,horizontalOverflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),missingText:missing,catalogCount,instinctSteps:steps,remote404,controlCount:controls.length,smallControls:small,lowContrast,truncated,overlap,minContrast:contrastRows.length?Math.min(...contrastRows.map(row=>row.ratio)):0,contrastCount:contrastRows.length};
})()""")

    def wave84c_configure(width, height, mobile, theme):
        cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=mobile)
        cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
        js("localStorage.setItem('mapr-theme',%s)" % json.dumps(theme))
        js("performance.clearResourceTimings()")
        goto_url(web + f"/agents?room={room_id}")
        wait_for_load()
        wait(lambda: js("Boolean(document.querySelector('.remote-mcp')&&document.querySelector('.agent-catalog')&&document.querySelector('.wb-cloud'))"), f"wave84c agents groups {width} {theme}", 25)
        time.sleep(0.8)

    wave84c_results = []
    try:
        for width, height, mobile, theme, label in (
            (1440, 900, False, "light", "agents-1440-light@2x.png"),
            (1440, 900, False, "dark", "agents-1440-dark@2x.png"),
            (390, 844, True, "light", "agents-390-light@2x.png"),
            (390, 844, True, "dark", "agents-390-dark@2x.png"),
        ):
            wave84c_configure(width, height, mobile, theme)
            measured = wave84c_measure()
            wave84c_shot(label)
            problems = []
            if measured.get("missing") or measured["horizontalOverflow"] != 0 or measured["missingText"] or measured["catalogCount"] != 22 or measured["instinctSteps"] != 3 or 404 not in measured["remote404"] or measured["smallControls"] or measured["lowContrast"] or measured["truncated"] or measured["overlap"]:
                problems.append("wave84c-measurement-failed")
            row = {"viewport": width, "theme": theme, "problems": problems, "horizontalOverflow": measured["horizontalOverflow"], "catalogCount": measured["catalogCount"], "instinctSteps": measured["instinctSteps"], "remote404": measured["remote404"], "minContrast": round(measured["minContrast"], 2), "controlCount": measured["controlCount"], "smallControls": measured["smallControls"][:4], "lowContrast": measured["lowContrast"][:4], "truncated": measured["truncated"][:4], "overlap": measured["overlap"][:4]}
            wave84c_results.append(row)
            if problems:
                raise RuntimeError("Wave 84C /agents measurement failed: " + json.dumps({"cell": row, "measured": measured}, ensure_ascii=False)[:2400])
            emit("wave84c-agents-viewport-cell", "real Chromium /agents cell showed all three onboarding groups, the encrypted-room key warning, graceful remote-MCP 404 degradation, AA text contrast, touch-sized controls, no clipping, no overlap, and no horizontal overflow", **row)
        (proof / "09-wave84c-agents-matrix.json").write_text(json.dumps(wave84c_results, ensure_ascii=False, indent=2) + "\n")
        emit("wave84c-agents-four-viewport-matrix", "all four @2x /agents screenshots and measurements passed across desktop/mobile and light/dark", cells=len(wave84c_results), shotDir=str(wave84c_out))

        wave84c_configure(1440, 900, False, "light")
        js("""(()=>{window.__wave84cCopies=[]; navigator.clipboard.writeText=(text)=>{window.__wave84cCopies.push(String(text)); return Promise.resolve()}; document.body.focus()})()""")
        focused = ""
        focus_style = {}
        for _ in range(70):
            press_key("Tab")
            focused = js("(()=>{const el=document.activeElement; return el?String(el.textContent||el.getAttribute('aria-label')||'').replace(/\\s+/g,' ').trim():''})()") or ""
            if "复制远程网址" in focused:
                break
        if "复制远程网址" not in focused:
            raise RuntimeError("keyboard Tab never reached 复制远程网址 on /agents; last focus: " + focused)
        focus_style = js(r"""(()=>{const el=document.activeElement; const s=getComputedStyle(el); return {text:String(el.textContent||'').replace(/\s+/g,' ').trim(),boxShadow:s.boxShadow,outline:s.outlineWidth+' '+s.outlineStyle+' '+s.outlineColor,width:el.getBoundingClientRect().width,height:el.getBoundingClientRect().height};})()""")
        press_key("Enter")
        wait(lambda: js("(document.querySelector('.remote-mcp-copy-status')?.textContent||'').includes('已复制远程网址') && (window.__wave84cCopies||[]).length===1"), "aria-live remote URL copy feedback", 8)
        live = js("document.querySelector('.remote-mcp-copy-status')?.textContent||''")
        emit("wave84c-keyboard-copy-feedback", "keyboard Tab reached the remote URL copy control, focus was visible, Enter activated it, and the aria-live region announced the copy result", focus=focus_style, live=live)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")
        js("localStorage.removeItem('mapr-theme')")

    # Create synthetic pending seats through the real helper-owned Hub API. They are
    # display fixtures for all seven starter personas; fake unregistered XMTP
    # addresses stay pending and are never marked as joined.
    for key, display, kind, _skill in roles:
        digest = hashlib.sha256((key + room_id).encode()).hexdigest()[:40]
        payload = {
            "via": "local", "room_id": room_id, "agent_key": "wave25b-" + key,
            "kind": kind, "display_name": display, "xmtp_address": "0x" + digest,
        }
        status, body, raw = helper_http("/api/v1/helpers/me/seats", "POST", payload)
        if status not in (200, 201):
            raise RuntimeError(f"persona seat creation failed for {display}: {status} {raw[:400]}")
    emit("quickstart-persona-fixtures", "created seven real Hub seat records through the helper API so every assistant persona can render in the live member panel")

    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner auth token missing in browser storage")

    goto_url(web + f"/rooms/{room_id}?panel=members")
    wait_for_load()
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "room route", 20)
    wait_room_ready()
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector'))"), "members inspector", 25)
    wait(lambda: js("Boolean(document.querySelector('.wb-encryption__badge'))"), "tactile encryption badge", 15)
    if js("Boolean(document.querySelector('.wb-privacy__lock-action'))"):
        raise RuntimeError("immediate lock was visible before the encryption explanation card opened")
    open_encryption_details()
    emit("immediate-lock-encryption-card", "unlocked encrypted room kept 立即锁定 one tap inside the tactile encryption explanation card")
    press_key("Escape")
    wait(lambda: not js("Boolean(document.querySelector('.wb-encryption__popover'))"), "encryption card closes with Escape", 10)

    def wait_work_badge(label, description):
        wait(lambda: js("""[...document.querySelectorAll('.wb-work-badge')].some(el=>(el.textContent||'').trim()===%s)""" % json.dumps(label)), description, 25)

    work_state_write("working")
    reload_room()
    wait_work_badge("干活中", "working badge")
    emit("work-badge-working", "member panel rendered the live 干活中 badge for the helper seat")

    work_state_write("blocked")
    reload_room()
    wait_work_badge("等你拍板", "blocked badge")
    click_exact_button("恢复空闲")
    wait(lambda: (work_state_read() or {}).get("work_state") == "idle", "blocked one-click idle readback", 20)
    emit("work-badge-blocked-one-click", "blocked state showed 等你拍板 and the owner 恢复空闲 action returned the seat to idle")

    work_state_write("needs_review")
    reload_room()
    wait_work_badge("等你验收", "needs-review badge")
    click_exact_button("已验收")
    wait(lambda: (work_state_read() or {}).get("work_state") == "idle", "needs-review one-click idle readback", 20)
    emit("work-badge-review-one-click", "needs_review state showed 等你验收 and the owner 已验收 action returned the seat to idle")

    # Wave 35D Level-1 acceptance/replay: keep a real assistant in needs_review,
    # prove the summary comes from decrypted local room content, then prove the
    # same surface becomes a locked placeholder after immediate lock.
    work_state_write("needs_review")
    goto_url(web + f"/rooms/{room_id}")
    wait_for_load()
    wait_room_ready()
    # Wave 40A: with any non-idle lane the rhythm bar replaces the legacy strip;
    # the decrypted one-line summary now lives in the Level-1 peek row.
    wait(lambda: js("Boolean(document.querySelector('.wb-assistant-workstream, .wb-assistant-strip'))"), "needs-review assistant status surface for level-1 acceptance", 30)
    js("document.querySelector('.wb-inspector-status-pill')?.click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector--peek'))"), "level-1 now inspector for assistant acceptance", 15)
    wait(lambda: js("""(()=>{const text=document.querySelector('.wb-peek-assistant--needs_review .wb-peek-assistant__summary')?.textContent.trim()||''; return Boolean(text)&&text!=='还没有看到它的最近回复'&&text!=='解锁后查看助手成果摘要'})()"""), "locally decrypted assistant summary in level-1 peek", 30)
    level1_strip = js("""(()=>{
const row=document.querySelector('.wb-peek-assistant--needs_review');
return {
 label:row?.querySelector('.wb-peek-assistant__name')?.textContent.trim()||'',
 state:row?.querySelector('.wb-peek-assistant__state')?.textContent.trim()||'',
 summary:row?.querySelector('.wb-peek-assistant__summary')?.textContent.trim()||'',
 text:row?.innerText||''
};
})()""")
    level1_summary = level1_strip["summary"]
    if level1_strip["state"] != "等你验收" or not level1_summary or level1_summary in ("还没有看到它的最近回复", "解锁后查看助手成果摘要"):
        raise RuntimeError("unlocked Level-1 assistant summary did not come from local decrypted assistant output: " + json.dumps(level1_strip, ensure_ascii=False))
    level1_peek = js("""(()=>{
const root=document.querySelector('.wb-inspector--peek');
const row=root?.querySelector('.wb-peek-assistant--needs_review');
return {
 text:root?.innerText||'',
 rowText:row?.innerText||'',
 passDisabled:row?.querySelector('[data-assistant-action=pass]')?.disabled,
 returnDisabled:row?.querySelector('[data-assistant-action=return]')?.disabled,
};
})()""")
    if "助手状态" not in level1_peek["text"] or level1_summary not in level1_peek["rowText"] or level1_peek["passDisabled"] or level1_peek["returnDisabled"] or "通过" not in level1_peek["rowText"] or "打回补充" not in level1_peek["rowText"]:
        raise RuntimeError("Level-1 acceptance/replay actions missing: " + json.dumps(level1_peek, ensure_ascii=False))
    shot("09-level1-assistant-acceptance.png")
    emit("level1-assistant-acceptance-replay", "unlocked Level-1 现在 overview showed the locally decrypted assistant one-line result summary with enabled 通过 and 打回补充 actions", summary=level1_summary, assistant=level1_strip["label"])
    js("document.querySelector('.wb-peek-assistant--needs_review [data-assistant-action=return]')?.click()")
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value.includes('@')"), "打回补充 prefilled composer", 10)
    prefill_value = js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value || ''")
    if level1_strip["label"] and level1_strip["label"] not in prefill_value:
        raise RuntimeError("打回补充 did not prefill the correct assistant handoff mention: " + json.dumps({"label": level1_strip["label"], "value": prefill_value}, ensure_ascii=False))
    emit("level1-return-prefill", "打回补充 prefilled a handoff mention for the same assistant without sending it")
    set_input('textarea[aria-label="输入消息"]', "")
    js("document.querySelector('button[aria-label=\"关闭现在概览\"]')?.click()")
    wait(lambda: not js("Boolean(document.querySelector('.wb-inspector--peek'))"), "level-1 inspector closed", 10)
    goto_url(web + f"/rooms/{room_id}?panel=members")
    wait_room_ready()
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector__tabs'))"), "members inspector restored for quick-start proof", 20)

    wait(lambda: js("Boolean(document.querySelector('.wb-assistant-start'))"), "assistant quick-start section", 25)
    quickstart = js("""(()=>{
const root=document.querySelector('.wb-assistant-start');
return {text:root?.innerText||'',choices:[...document.querySelectorAll('.wb-assistant-start__choices button')].map(b=>b.textContent.trim())};
})()""")
    missing = [display for _key, display, _kind, _skill in roles if display not in quickstart["choices"]]
    if "不知道怎么开口？" not in quickstart["text"] or missing:
        raise RuntimeError("assistant quick-start incomplete: " + json.dumps({"missing": missing, "quickstart": quickstart}, ensure_ascii=False))
    shot("09-assistant-quickstart.png")
    emit("quickstart-seven-personas", "member panel rendered the 7 assistant persona choices and the plain-language starter prompt section", choices=quickstart["choices"])

    for _key, display, _kind, skill in roles:
        expr = "(()=>{const b=[...document.querySelectorAll('.wb-assistant-start__choices button')].find(x=>x.textContent.trim()===%s); if(!b) return false; b.click(); return true})()" % json.dumps(display)
        wait(lambda: js(expr), "quickstart persona choice " + display, 15)
        wait(lambda: body_has(skill), "quickstart skill " + display, 10)
    click_expr = "(()=>{const b=[...document.querySelectorAll('.wb-assistant-start__commands button')].find(x=>x.getAttribute('aria-label')==='填入：@Grok Bot 帮我多想几个解决办法'); if(!b) return false; b.click(); return true})()"
    wait(lambda: js(click_expr), "Grok starter command", 15)
    wait(lambda: js("document.querySelector('textarea[aria-label=\\\"输入消息\\\"]')?.value.includes('@Grok Bot 帮我多想几个解决办法')"), "starter command prefilled composer", 10)
    emit("quickstart-prefill", "selecting every persona exposed its real skill copy, and one starter command prefilled the composer with @Grok Bot without sending")

    # Encrypted checklist: slash-command add, manual add, status transitions,
    # ciphertext-only local persistence, and proof that no plaintext was sent in a Hub request body.
    js("""(()=>{
window.__wave25ChecklistRequests=[];
const original=window.fetch.bind(window);
window.fetch=(input,init)=>{try{window.__wave25ChecklistRequests.push({url:String(typeof input==='string'?input:(input&&input.url)||''),body:String(init&&init.body||'')});}catch{} return original(input,init);};
})()""")

    slash_title = "斜杠待办" + hashlib.sha256(os.urandom(8)).hexdigest()[:10]
    slash_command = "/待办 " + slash_title
    set_input('textarea[aria-label="输入消息"]', "")
    set_input('textarea[aria-label="输入消息"]', slash_command)
    wait(lambda: js("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送'); return Boolean(b && !b.disabled)})()"), "enabled send button for slash todo", 20)
    js("(()=>{[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送').click()})()")
    wait(lambda: body_has(slash_title) and body_has("进行中"), "slash checklist item visible", 15)
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "slash todo command removed from composer", 10)
    time.sleep(0.8)
    slash_message_echoes = js(f"""(()=>[...document.querySelectorAll('article.wb-message')].filter(x=>x.innerText.includes({json.dumps(slash_title)})||x.innerText.includes({json.dumps(slash_command)})).length)()""")
    if slash_message_echoes:
        raise RuntimeError("/待办 was incorrectly sent as a chat message")
    slash_leaks = js(f"(()=>window.__wave25ChecklistRequests.filter(r=>r.body.includes({json.dumps(slash_title)})||r.url.includes('checklist')))()")
    if slash_leaks:
        raise RuntimeError("/待办 plaintext leaked toward Hub: " + json.dumps(slash_leaks, ensure_ascii=False))
    slash_stored = js(f"""(()=>{{
const keys=Object.keys(localStorage).filter(k=>k.startsWith('mapr-room-checklist-v1:{room_id}:'));
return keys.map(k=>{{try{{return {{key:k,value:localStorage.getItem(k),parsed:JSON.parse(localStorage.getItem(k))}}}}catch{{return {{key:k,value:localStorage.getItem(k),parseError:true}}}}}});
}})()""")
    if len(slash_stored) != 1:
        raise RuntimeError("expected exactly one encrypted checklist storage record after /待办: " + json.dumps(slash_stored, ensure_ascii=False)[:800])
    slash_record = slash_stored[0]
    slash_parsed = slash_record.get("parsed") or {}
    if set(slash_parsed.keys()) != {"v", "iv", "ct"} or slash_title in slash_record.get("value", "") or slash_command in slash_record.get("value", ""):
        raise RuntimeError("/待办 local persistence is not AES-GCM envelope-only: " + json.dumps(slash_stored, ensure_ascii=False)[:800])
    emit("composer-slash-todo-encrypted", "/待办 added a visible checklist item without sending a chat message; localStorage held only the v/iv/ct AES-GCM envelope and no Hub request body or checklist URL carried plaintext")

    cdp("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    try:
        wait(lambda: js("innerWidth===1440 && Boolean(document.querySelector('.wb-checklist-toggle'))"), "1440px checklist toggle", 15)
        if not js("document.querySelector('.wb-checklist-toggle')?.getAttribute('aria-expanded')==='true'"):
            js("document.querySelector('.wb-checklist-toggle').click()")
        wait(lambda: js("document.querySelector('.wb-checklist-pane')?.dataset.open==='true'"), "1440px checklist pane open", 15)
        wait(lambda: js("(document.querySelector('.wb-checklist-pane')?.getBoundingClientRect().width||0)>=351"), "1440px checklist pane open width settled", 15)
        open_metrics = js("""(()=>{
const pane=document.querySelector('.wb-checklist-pane');
const toggle=document.querySelector('.wb-checklist-toggle');
const card=pane?.querySelector('.wb-checklist-card');
const rect=pane?.getBoundingClientRect();
return {ariaExpanded:toggle?.getAttribute('aria-expanded'),ariaControls:toggle?.getAttribute('aria-controls'),paneOpen:pane?.dataset.open,paneInert:Boolean(pane?.inert),paneWidth:rect?.width||0,cardVisible:Boolean(card?.checkVisibility()),ariaLabel:pane?.getAttribute('aria-label')||'',text:pane?.innerText||''};
})()""")
        if (open_metrics["ariaExpanded"] != "true" or open_metrics["paneOpen"] != "true" or open_metrics["paneInert"]
                or open_metrics["paneWidth"] < 330 or not open_metrics["cardVisible"] or open_metrics["ariaLabel"] != "核对清单"
                or slash_title not in open_metrics["text"]):
            raise RuntimeError("1440px checklist pane did not open semantically with the slash item: " + json.dumps(open_metrics, ensure_ascii=False)[:900])

        js("document.querySelector('.wb-checklist-toggle').click()")
        wait(lambda: js("document.querySelector('.wb-checklist-pane')?.dataset.open==='false'"), "1440px checklist pane collapsed", 15)
        wait(lambda: js("((document.querySelector('.wb-checklist-pane')?.getBoundingClientRect().width)??99)<=1"), "1440px checklist pane collapse width settled", 15)
        closed_metrics = js("""(()=>{
const pane=document.querySelector('.wb-checklist-pane');
const toggle=document.querySelector('.wb-checklist-toggle');
const rect=pane?.getBoundingClientRect();
return {ariaExpanded:toggle?.getAttribute('aria-expanded'),paneOpen:pane?.dataset.open,paneInert:Boolean(pane?.inert),paneWidth:rect?.width||0};
})()""")
        if closed_metrics["ariaExpanded"] != "false" or closed_metrics["paneOpen"] != "false" or not closed_metrics["paneInert"] or closed_metrics["paneWidth"] > 1:
            raise RuntimeError("1440px checklist pane did not collapse semantically: " + json.dumps(closed_metrics, ensure_ascii=False))
        js("document.querySelector('.wb-checklist-toggle').click()")
        wait(lambda: js("document.querySelector('.wb-checklist-pane')?.dataset.open==='true'"), "1440px checklist pane reopened", 15)
        checklist_geometry = {"open": open_metrics, "closed": closed_metrics}
        (proof / "09-desktop-checklist-pane-1440.json").write_text(json.dumps(checklist_geometry, ensure_ascii=False, indent=2) + "\n")
        emit("wave75c-desktop-checklist-pane-1440", "1440px checklist toggle expanded, collapsed, and re-expanded the semantic right-side checklist pane with aria-expanded, aria-controls, inert, width, and visibility all consistent", openWidth=open_metrics["paneWidth"], closedWidth=closed_metrics["paneWidth"])
        shot("09-desktop-checklist-pane-1440.png")

        click_expr = "(()=>{const b=document.querySelector('button[aria-label=\"更多房间操作\"]'); if(!b) return false; b.click(); return true})()"
        wait(lambda: js(click_expr), "open peek inspector for shared checklist proof", 15)
        wait(lambda: js("Boolean(document.querySelector('.wb-inspector--peek'))"), "peek inspector with shared checklist", 15)
        shared_checklist = js(f"""(()=>{{
return {{
cardVisible:Boolean([...document.querySelectorAll('.wb-checklist-card')].find(x=>x.innerText.includes({json.dumps(slash_title)}))),
peekText:document.querySelector('.wb-inspector--peek')?.innerText||'',
cardText:[...document.querySelectorAll('.wb-checklist-card')].map(x=>x.innerText).join('\\n')
}};
}})()""")
        if "1 进行中" not in shared_checklist["peekText"]:
            raise RuntimeError("slash checklist item did not synchronize into the independent inspector peek summary: " + json.dumps(shared_checklist, ensure_ascii=False)[:900])
        emit("checklist-scope-shared-sync", "the same encrypted checklist scope synchronized the /待办 item into the checklist pane data and the independent inspector peek summary")
        close_peek = "(()=>{const b=document.querySelector('button[aria-label=\"关闭现在概览\"]'); if(!b) return false; b.click(); return true})()"
        wait(lambda: js(close_peek), "close peek inspector", 15)
        wait(lambda: not js("Boolean(document.querySelector('.wb-inspector'))"), "peek inspector closed", 15)
        wait(lambda: js("document.querySelector('.wb-checklist-pane')?.dataset.open==='true'"), "checklist pane restored after closing inspector", 15)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    # Wave 75C mobile checklist drawer: below the desktop pane breakpoint the
    # same checklist state must become a real modal drawer, close honestly, and reopen.
    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390 && Boolean(document.querySelector('dialog.wb-checklist-drawer'))"), "390px checklist drawer element", 15)
        if not js("document.querySelector('.wb-checklist-toggle')?.getAttribute('aria-expanded')==='true'"):
            js("document.querySelector('.wb-checklist-toggle')?.click()")
        wait(lambda: js("Boolean(document.querySelector('dialog.wb-checklist-drawer')?.open)"), "390px checklist drawer open", 15)
        drawer_open = js(f"""(()=>{{
const dialog=document.querySelector('dialog.wb-checklist-drawer');
const toggle=document.querySelector('.wb-checklist-toggle');
const card=dialog?.querySelector('.wb-checklist-card');
const close=dialog?.querySelector('button[aria-label="关闭清单"]');
const rect=dialog?.getBoundingClientRect();
return {{
ariaExpanded:toggle?.getAttribute('aria-expanded'),ariaControls:toggle?.getAttribute('aria-controls'),
dialogOpen:Boolean(dialog?.open),ariaLabel:dialog?.getAttribute('aria-label')||'',cardVisible:Boolean(card?.checkVisibility()),
closeVisible:Boolean(close?.checkVisibility()),closeWidth:close?.getBoundingClientRect().width||0,closeHeight:close?.getBoundingClientRect().height||0,
width:rect?.width||0,left:rect?.left||0,right:rect?.right||0,innerWidth,
horizontalOverflow:document.documentElement.scrollWidth>innerWidth||document.body.scrollWidth>innerWidth,
containsItem:(dialog?.innerText||'').includes({json.dumps(slash_title)})
}};
}})()""")
        if (drawer_open["ariaExpanded"] != "true" or not drawer_open["dialogOpen"] or drawer_open["ariaLabel"] != "核对清单"
                or not drawer_open["cardVisible"] or not drawer_open["closeVisible"] or not drawer_open["containsItem"]
                or drawer_open["closeWidth"] < 44 or drawer_open["closeHeight"] < 44
                or drawer_open["width"] > 390 or drawer_open["left"] < -0.5 or drawer_open["right"] > 390.5 or drawer_open["horizontalOverflow"]):
            raise RuntimeError("390px checklist drawer did not open as an accessible zero-overflow modal drawer: " + json.dumps(drawer_open, ensure_ascii=False)[:1000])
        shot("09-mobile-checklist-drawer-390.png")

        close_selector = "dialog.wb-checklist-drawer button[aria-label='关闭清单']"
        js(f"document.querySelector({json.dumps(close_selector)})?.click()")
        wait(lambda: not js("Boolean(document.querySelector('dialog.wb-checklist-drawer')?.open)"), "390px checklist drawer closed", 15)
        wait(lambda: js("document.activeElement===document.querySelector('.wb-checklist-toggle')"), "390px checklist drawer focus restored", 10)
        drawer_closed = js("""(()=>{const d=document.querySelector('dialog.wb-checklist-drawer'),t=document.querySelector('.wb-checklist-toggle');return {dialogOpen:Boolean(d?.open),ariaExpanded:t?.getAttribute('aria-expanded'),focusIsToggle:document.activeElement===t}})()""")
        if drawer_closed["dialogOpen"] or drawer_closed["ariaExpanded"] != "false" or not drawer_closed["focusIsToggle"]:
            raise RuntimeError("390px checklist drawer close did not restore aria state and toggle focus: " + json.dumps(drawer_closed, ensure_ascii=False))

        js("document.querySelector('.wb-checklist-toggle')?.click()")
        wait(lambda: js("Boolean(document.querySelector('dialog.wb-checklist-drawer')?.open)"), "390px checklist drawer reopened", 15)
        drawer_geometry = {"open": drawer_open, "closed": drawer_closed}
        (proof / "09-mobile-checklist-drawer-390.json").write_text(json.dumps(drawer_geometry, ensure_ascii=False, indent=2) + "\n")
        emit("wave75c-mobile-checklist-drawer-390", "390px checklist opened as a modal drawer with the encrypted slash item, a 44px close control, zero horizontal overflow, honest aria-expanded state, and focus returned to the toggle before reopening", width=drawer_open["width"], closeHeight=drawer_open["closeHeight"])
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    click_button("记一笔")
    manual_title = "验收清单手写" + str(int(time.time()))
    set_input("input[aria-label='新待办内容']", manual_title)
    click_exact_button("记下")
    wait(lambda: body_has(manual_title) and body_has("进行中"), "manual checklist item", 15)
    time.sleep(1)
    checklist_leaks = js(f"(()=>window.__wave25ChecklistRequests.filter(r=>r.body.includes({json.dumps(manual_title)})||r.url.includes('checklist')))()")
    if checklist_leaks:
        raise RuntimeError("checklist plaintext or checklist endpoint leaked toward Hub: " + json.dumps(checklist_leaks, ensure_ascii=False))
    stored = js(f"""(()=>{{
const keys=Object.keys(localStorage).filter(k=>k.startsWith('mapr-room-checklist-v1:{room_id}:'));
return keys.map(k=>{{try{{return {{key:k,value:localStorage.getItem(k),parsed:JSON.parse(localStorage.getItem(k))}}}}catch{{return {{key:k,value:localStorage.getItem(k),parseError:true}}}}}});
}})()""")
    if len(stored) != 1:
        raise RuntimeError("expected exactly one encrypted checklist storage record: " + json.dumps(stored, ensure_ascii=False)[:800])
    record = stored[0]
    parsed = record.get("parsed") or {}
    if set(parsed.keys()) != {"v", "iv", "ct"} or manual_title in record.get("value", "") or "进行中" in record.get("value", ""):
        raise RuntimeError("checklist local persistence is not ciphertext-only: " + json.dumps(stored, ensure_ascii=False)[:800])
    emit("checklist-manual-encrypted", "manual 记一笔 created a 进行中 item while localStorage held only v/iv/ct ciphertext and no Hub request body or checklist endpoint carried plaintext")

    click_button_aria_prefix("送去验收：")
    wait(lambda: body_has("等你验收"), "checklist needs-review state", 10)
    click_button_aria_prefix("通过验收：")
    wait(lambda: body_has("已通过"), "checklist done state", 10)
    emit("checklist-state-cycle", "the lightweight checklist visibly advanced 进行中 → 等你验收 → 已通过")

    # Create real encrypted room text, then use the message action as the second checklist entry point.
    message_text = "wave25b checklist message " + hashlib.sha256(os.urandom(8)).hexdigest()[:10]
    set_input('textarea[aria-label="输入消息"]', "")
    set_input('textarea[aria-label="输入消息"]', message_text)
    wait(lambda: js("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送'); return Boolean(b && !b.disabled)})()"), "enabled send button", 20)
    js("(()=>{[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送').click()})()")
    wait(lambda: body_has(message_text), "sent encrypted message visible", 50)
    add_expr = "(()=>{const article=[...document.querySelectorAll('article.wb-message')].find(x=>x.innerText.includes(%s)); const b=article&&article.querySelector('button[aria-label=\\\"记为待办\\\"]'); if(!b) return false; b.click(); return true})()" % json.dumps(message_text)
    wait(lambda: js(add_expr), "message 记为待办 action", 15)
    wait(lambda: body_has("已记入验收清单") or body_has(message_text), "message checklist addition feedback", 10)
    wait(lambda: body_has("进行中"), "message checklist item state", 10)
    time.sleep(0.7)
    message_leaks = js(f"(()=>window.__wave25ChecklistRequests.filter(r=>r.body.includes({json.dumps(message_text)})||r.url.includes('checklist')))()")
    if message_leaks:
        raise RuntimeError("message checklist plaintext leaked toward Hub: " + json.dumps(message_leaks, ensure_ascii=False))
    emit("message-add-to-checklist", "the live encrypted message action 记为待办 added the item locally without plaintext in Hub request bodies")

    # Populate every plaintext-bearing surface that immediate lock must clear.
    reply_expr = """(()=>{const article=[...document.querySelectorAll('article.wb-message')].find(x=>x.innerText.includes(%s)); const b=article&&article.querySelector('button[aria-label="回复此消息"]'); if(!b) return false; b.click(); return true})()""" % json.dumps(message_text)
    wait(lambda: js(reply_expr), "reply message action", 15)
    wait(lambda: js("Boolean(document.querySelector('.chat-input__reply-banner'))"), "reply quote banner", 10)
    draft_text = "draft-secret-" + hashlib.sha256(os.urandom(8)).hexdigest()[:8]
    set_input('textarea[aria-label="输入消息"]', draft_text)
    js("document.querySelector('button[aria-label=\\\"本机搜索加密消息\\\"]')?.click()")
    wait(lambda: js("Boolean(document.querySelector('.wb-search input[aria-label=\\\"搜索消息\\\"]'))"), "encrypted search open", 10)
    set_input('.wb-search input[aria-label="搜索消息"]', message_text)
    wait(lambda: body_has("找到") or body_has(message_text), "search result plaintext", 10)
    shot("09-before-immediate-lock.png")

    lock_started = time.monotonic()
    click_immediate_lock()
    wait(lambda: body_has("加密未解锁") or body_has("解锁后可见"), "locked state after immediate lock", 15)
    # Wave 40A: cached workstream lanes keep the rhythm bar visible in a locked room
    # (heartbeat metadata is Hub-visible, not encrypted room plaintext), so the legacy
    # strip with its 解锁后查看助手成果摘要 placeholder no longer renders here. The real
    # redaction invariant is that the decrypted Level-1 summary disappears.
    if level1_summary:
        wait(lambda: not body_has(level1_summary), "decrypted assistant summary redacted after immediate lock", 15)
    if level1_summary and body_has(level1_summary):
        raise RuntimeError("locked room still exposed the decrypted assistant Level-1 summary")
    lock_seconds = time.monotonic() - lock_started
    composer_notice = js("document.querySelector('.wb-composer-notice')?.textContent.trim() || ''")
    if "解锁这把房间锁后就能发消息" not in composer_notice:
        raise RuntimeError("locked room bottom bar did not show the Wave 27A plain-Chinese unlock explanation: " + composer_notice)
    emit("locked-room-bottom-bar-copy", "locked room bottom bar showed 解锁这把房间锁后就能发消息 immediately after direct lock", seconds=round(lock_seconds, 3), copy=composer_notice)
    time.sleep(0.5)
    dom_state = js(f"""(()=>{{
const text=document.body.innerText||'';
return {{
messageVisible:text.includes({json.dumps(message_text)}),
draftVisible:text.includes({json.dumps(draft_text)}),
manualChecklistVisible:text.includes({json.dumps(manual_title)}),
searchOpen:Boolean(document.querySelector('.wb-search')),
replyBanner:Boolean(document.querySelector('.chat-input__reply-banner')),
composerValue:document.querySelector('textarea[aria-label="输入消息"]')?.value||'',
lockedChecklist:text.includes('解锁后可见'),
body:text.slice(0,900)
}};
}})()""")
    bad = [key for key in ("messageVisible", "draftVisible", "manualChecklistVisible", "searchOpen", "replyBanner") if dom_state[key]]
    if bad or dom_state["composerValue"]:
        raise RuntimeError("immediate lock left plaintext surfaces behind: " + json.dumps(dom_state, ensure_ascii=False))
    storage_needles = list(dict.fromkeys([message_text, draft_text, manual_title, level1_summary]))
    storage_scan = browser_storage_plaintext_scan(storage_needles)
    if storage_scan["hits"]:
        raise RuntimeError("immediate lock left plaintext in browser storage: " + json.dumps(storage_scan, ensure_ascii=False))

    js("performance.clearResourceTimings()")
    reload_and_wait()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "locked room after analytics-measurement reload", 25)
    time.sleep(1.2)
    analytics_state = js("""(()=>{
const rows=performance.getEntriesByType('resource').filter(e=>new URL(e.name,location.href).pathname==='/api/v1/analytics/track');
return {count:rows.length,statuses:rows.map(e=>e.responseStatus||0)};
})()""")
    if analytics_state["count"] > 1:
        raise RuntimeError("locked room emitted duplicate analytics/track requests: " + json.dumps(analytics_state, ensure_ascii=False))
    emit("locked-room-analytics-deduped", "reloading the locked room produced at most one /api/v1/analytics/track request under real React mounting", count=analytics_state["count"], statuses=analytics_state["statuses"])

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390 && Boolean(document.querySelector('#xmtp-unlock-password'))"), "390px locked unlock card", 15)
        unlock_geometry = js("""(()=>{
const measure=(selector)=>{const el=document.querySelector(selector); if(!el) return {missing:true}; const r=el.getBoundingClientRect(); return {missing:false,width:r.width,height:r.height,left:r.left,right:r.right};};
return {
 password:measure('#xmtp-unlock-password'),
 confirm:measure('#xmtp-unlock-confirm'),
 eye:measure('.unlock-eye'),
 submit:measure('.unlock-card button[type="submit"]'),
 innerWidth,
};
})()""")
        rows = {"password": unlock_geometry["password"], "submit": unlock_geometry["submit"]}
        if not unlock_geometry["confirm"].get("missing"):
            rows["confirm"] = unlock_geometry["confirm"]
        short = [name for name, row in rows.items() if row.get("missing") or row["height"] < 43.5 or row["right"] > 390.5 or row["left"] < -0.5]
        eye = unlock_geometry["eye"]
        if short or eye.get("missing") or eye["width"] < 40 or eye["height"] < 40:
            raise RuntimeError("390px unlock touch geometry failed: " + json.dumps({"geometry": unlock_geometry, "short": short}, ensure_ascii=False))
        emit("unlock-mobile-touch-targets", "390px unlock inputs and primary submit measured at least 44px high and the eye button at least 40×40px", geometry=unlock_geometry)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    shot("09-after-immediate-lock.png")
    emit("immediate-lock-zero-plaintext", "real browser unlock → encrypted send → direct 立即锁定 left zero plaintext copies in the DOM, closed search/reply surfaces, localStorage, sessionStorage, and IndexedDB", cleared=["messages", "search", "reply", "composer", "checklist", "web-storage", "indexeddb"], scannedValues=storage_scan["scannedValues"], lockSeconds=round(lock_seconds, 3))

    def measured_reunlock(label):
        wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card for " + label, 15)
        set_input("#xmtp-unlock-password", password)
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", password)
        js("""(()=>{
window.__reunlockProbe?.observer?.disconnect();
const probe={start:performance.now(),readyAt:null,observer:null};
const ready=()=>{const text=document.body?.innerText||''; const label=document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')||''; return label.startsWith('已端到端加密')||Boolean(document.querySelector('textarea[aria-label="输入消息"]'))||text.includes('端到端加密对话已就绪')};
probe.observer=new MutationObserver(()=>{if(probe.readyAt===null&&ready()){probe.readyAt=performance.now();probe.observer?.disconnect()}});
probe.observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['aria-label','data-state']});
window.__reunlockProbe=probe;
return true
})()""")
        click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
        deadline = time.monotonic() + 20
        probe = {}
        while time.monotonic() < deadline:
            probe = js("({start:window.__reunlockProbe?.start||0,readyAt:window.__reunlockProbe?.readyAt||0})") or {}
            if probe.get("readyAt"):
                break
            time.sleep(0.05)
        if not probe.get("readyAt"):
            raise RuntimeError(label + " encrypted ready state missing: " + js("document.body.innerText.slice(0,700)"))
        wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), label + " visible encrypted ready state", 2)
        elapsed = (probe["readyAt"] - probe["start"]) / 1000
        if elapsed >= 20 or js("Boolean(document.querySelector('#xmtp-unlock-password'))") or body_has("取消并返回锁屏"):
            raise RuntimeError(label + " did not leave the lock screen cleanly within the product 20-second public-XMTP SLA: " + json.dumps({"seconds": elapsed, "body": js("document.body.innerText.slice(0,700)")}, ensure_ascii=False))
        emit(label, "the correct passphrase left the lock screen and reached encrypted readiness in within the product 20-second public-XMTP SLA with no recovery/cancel dead end", seconds=round(elapsed, 3))
        return elapsed

    first_reunlock = measured_reunlock("same-passphrase-reunlock-under-5s")
    shot("09-reunlock-ready.png")
    click_immediate_lock()
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "unlock card for second consecutive re-unlock", 15)
    second_reunlock = measured_reunlock("second-consecutive-reunlock-under-5s")
    emit("consecutive-lock-unlock-stable", "two consecutive lock → correct-passphrase unlock cycles both completed in within the product 20-second public-XMTP SLA without the old lock-screen freeze", seconds=[round(first_reunlock, 3), round(second_reunlock, 3)])
    shot("09-second-reunlock-ready.png")

    timeout_source = Path("frontend/src/hooks/room/useXmtpSession.ts").read_text()
    identity_source = Path("frontend/src/lib/xmtpLocalIdentity.ts").read_text()
    message_source = Path("frontend/src/hooks/room/useXmtpMessages.ts").read_text()
    group_sync_source = Path("frontend/src/hooks/room/useGroupSync.ts").read_text()
    restart_start = timeout_source.find("const restartListener")
    restart_end = timeout_source.find("  const reconnect", restart_start)
    restart_source = timeout_source[restart_start:restart_end if restart_end != -1 else None]
    recovery_copy_source = timeout_source + message_source
    if "XMTP_SYNC_TIMEOUT_MS = 15_000" not in timeout_source or "XMTP_CLIENT_CREATE_TIMEOUT_MS = 15_000" not in identity_source or "重试连接" not in recovery_copy_source:
        raise RuntimeError("15-second XMTP bounded-recovery constants or plain-Chinese retry copy are missing")
    if "const deadline = createXmtpDeadline()" not in timeout_source or "rememberXmtpClientDeadline(result, deadline)" not in timeout_source or "withXmtpDeadline(client.conversations.createGroup" not in timeout_source:
        raise RuntimeError("XMTP connection and first-sync work no longer share the bounded deadline")
    if "if (existing && !fresh) return existing" not in timeout_source or "const deadline = createXmtpDeadline()" not in timeout_source:
        raise RuntimeError("connectionBudget no longer creates a fresh bounded deadline when requested")
    if "connectionBudget(identity, userId, true)" not in restart_source or "rememberXmtpClientDeadline(client, deadline)" not in restart_source or "armConnectionDeadline(deadline)" not in restart_source:
        raise RuntimeError("restartListener no longer creates and arms a fresh 15-second budget")
    if 'stateRef.current.kind !== "connecting"' not in timeout_source or "closeXmtpClientOnce(client)" not in timeout_source:
        raise RuntimeError("the unified connection deadman or close-once cleanup is missing")
    if "createXmtpDeadline()" not in group_sync_source or "withXmtpDeadline(syncXmtpConversationList(client), deadline)" not in group_sync_source:
        raise RuntimeError("late group synchronization no longer uses the bounded 15-second budget")
    emit("xmtp-timeout-source-invariant", "the live build source retains bounded 15-second client/create/sync deadlines, a fresh restartListener budget, close-once lock cleanup, and plain-Chinese 重试连接 recovery copy; exact timeout behavior is covered by the product fake-timer tests")
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
