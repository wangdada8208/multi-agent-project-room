import base64
import json
import os
from pathlib import Path
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
room_info = json.loads((proof / "02-room.json").read_text())
room_id = room_info["room_id"]
room_name = room_info.get("room_name") or "原房间"
run_tag = str(int(time.time()))
password = "wave6b-test-passphrase"
summary = {"suite": "wave45-48-r12-ratchet", "fixtures": {}, "checks": {}}
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body?.innerText?.slice(0,800)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "12", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:600])
    return response.get("result", {}).get("value")


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=6)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:140])


def http_json(path, method="GET", body=None, token=None):
    data = None
    req = urllib.request.Request(web + path, method=method)
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with HTTP.open(req, data=data, timeout=12) as response:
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


def click_exact_button(text, timeout=20):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled))"), "exact button " + text, timeout)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector, 20)


def unlock_room_if_needed():
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "room lock state or composer", 45)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        set_input("#xmtp-unlock-password", password)
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", password)
        click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁", 20)
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "unlocked room composer", 90)


def configure(width, height, mobile, scale, theme):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=mobile)
    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
    js("localStorage.setItem('mapr-theme',%s)" % json.dumps(theme))


def open_path(path, selector, description, settle=0.8):
    drain_events()
    goto_url(web + path)
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector(%s))" % json.dumps(selector)), description, 35)
    time.sleep(settle)


def install_instrumentation():
    cdp("Page.addScriptToEvaluateOnNewDocument", source=r"""
window.__wave49ConsoleErrors=[];
window.__wave49ApiRequests=[];
window.__wave49AheadEvents=[];
new MutationObserver((mutations)=>{
 for(const mutation of mutations){
  const el=mutation.target;
  if(!(el instanceof HTMLElement)||!el.matches(':is(.lg-sheet,.lg-dialog)')) continue;
  const style=getComputedStyle(el);
  window.__wave49AheadEvents.push({
   at:performance.now(),
   present:el.hasAttribute('data-ahead'),
   open:el.open,
   className:String(el.className||''),
   display:style.display,
   visibility:style.visibility,
   opacity:style.opacity,
   visible:Boolean(el.checkVisibility&&el.checkVisibility()),
  });
 }
}).observe(document,{subtree:true,attributes:true,attributeFilter:['data-ahead']});
(()=>{
 const pushError=(kind,value)=>{try{window.__wave49ConsoleErrors.push({kind,value:String(value).slice(0,500)})}catch{}};
 const originalError=console.error.bind(console);
 console.error=(...args)=>{pushError('console.error',args.map(String).join(' ')); originalError(...args)};
 window.addEventListener('error',event=>pushError('error',event.message||event.error||'unknown'));
 window.addEventListener('unhandledrejection',event=>pushError('unhandledrejection',event.reason&&event.reason.message||event.reason||'unknown'));
 const remember=(url,method)=>{
  try{
   const parsed=new URL(String(url),location.href);
   if(parsed.origin===location.origin&&parsed.pathname.startsWith('/api/')){
    window.__wave49ApiRequests.push({method:String(method||'GET').toUpperCase(),path:parsed.pathname,search:parsed.search});
   }
  }catch{}
 };
 const originalFetch=window.fetch?.bind(window);
 if(originalFetch){
  window.fetch=function(input,init){
   try{
    remember(typeof input==='string'?input:input&&input.url,init&&init.method||(typeof input==='object'&&input&&input.method));
   }catch{}
   return originalFetch(input,init);
  };
 }
 const open=XMLHttpRequest.prototype.open;
 const send=XMLHttpRequest.prototype.send;
 XMLHttpRequest.prototype.open=function(method,url){this.__wave49Url=url;this.__wave49Method=method;return open.apply(this,arguments)};
 XMLHttpRequest.prototype.send=function(){remember(this.__wave49Url,this.__wave49Method);return send.apply(this,arguments)};
})();
""")


def api_request_rows():
    rows = js("window.__wave49ApiRequests || null")
    if rows is None:
        raise RuntimeError("Wave49 API request recorder missing; navigation did not inherit the document-start probe")
    return rows


def create_r12_fixture():
    suffix = run_tag[-7:]
    status, room_body, raw = owner_http("/api/v1/rooms", "POST", {
        "name": f"Wave49B 侧栏 {suffix}",
        "description": "R12 全房侧栏可见性验收",
    })
    if status not in (200, 201):
        raise RuntimeError(f"R12 sidebar room fixture create failed: {status} {raw[:300]}")
    side_room = (room_body.get("room") or room_body)
    status, invite_body, raw = owner_http(f"/api/v1/rooms/{side_room['id']}/invites", "POST", {
        "proposed_scopes": [], "expires_hours": 24, "max_uses": 1,
        "requires_approval": True, "role": "member",
    })
    if status not in (200, 201):
        raise RuntimeError(f"R12 approval invite create failed: {status} {raw[:300]}")
    invite_token = (invite_body.get("invite") or invite_body).get("token")
    team_log = proof / "05-team.jsonl"
    username = ""
    for line in team_log.read_text().splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get("step") == "approval-identity":
            username = row.get("username", "")
    if not username:
        raise RuntimeError("R12 requires the feature-05 approved member username; run the ordered suite")
    status, login_body, raw = http_json("/api/v1/auth/login", "POST", {"username": username, "password": password})
    if status != 200 or not login_body.get("access_token"):
        raise RuntimeError(f"R12 reused applicant login failed: {status} {raw[:300]}")
    applicant_token = login_body["access_token"]
    display = "Wave6B Member"
    status, accept_body, raw = http_json(f"/api/v1/invites/{urllib.parse.quote(invite_token, safe='')}/accept", "POST", {}, applicant_token)
    if status != 200 or accept_body.get("status") != "pending":
        raise RuntimeError(f"R12 applicant did not become pending: {status} {raw[:300]}")
    status, approvals, raw = owner_http("/api/v1/approvals")
    if status != 200:
        raise RuntimeError(f"R12 global approvals readback failed: {status} {raw[:300]}")
    rows = approvals.get("redemptions") or []
    if username not in {row.get("redeemer_username") for row in rows}:
        raise RuntimeError("R12 pending applicant missing from global approvals readback")
    visible_ids = sorted(room.get("id") for room in approvals.get("rooms", []) if room.get("is_active"))
    if room_id not in visible_ids or side_room["id"] not in visible_ids:
        raise RuntimeError("R12 global approvals did not return the owner's active visible rooms")
    return {
        "applicantDisplayName": display,
        "redemptionId": accept_body.get("redemption_id"),
        "sidebarRoomId": side_room["id"],
        "sidebarRoomName": side_room["name"],
        "visibleRoomIds": visible_ids,
    }


def create_wave48b_workstream_fixture():
    preferred_seat_id = None
    seat_evidence = proof / "03-seat.json"
    if seat_evidence.exists():
        try:
            preferred_seat_id = json.loads(seat_evidence.read_text()).get("seatId")
        except Exception:
            preferred_seat_id = None
    status, seats, raw = owner_http(f"/api/v1/rooms/{room_id}/seats")
    if status != 200:
        raise RuntimeError(f"R12 seat readback failed: {status} {raw[:300]}")
    live = [row for row in (seats or []) if row.get("group_status") != "removed" and not row.get("paused_at")]
    seat = next((row for row in live if row.get("seat_id") == preferred_seat_id), None) or (live[0] if live else None)
    if not seat:
        raise RuntimeError("Wave48B browser proof requires the live assistant seat created by feature 03")
    seat_id = seat["seat_id"]
    payload = {
        "seat_id": seat_id,
        "work_state": "blocked",
        "phase_code": "blocked_input",
        "current_action": "正在核对房间验收",
        "next_step": "等主人补一句验收范围",
        "blocker_hint": "等你补一句验收范围",
        "epoch": int(time.time() * 1000),
        "seq": 1,
    }
    status, _body, raw = owner_http(f"/api/v1/rooms/{room_id}/workstreams/heartbeat", "POST", payload)
    if status != 204:
        raise RuntimeError(f"R12 workstream heartbeat fixture failed: {status} {raw[:400]}")
    status, feed, raw = owner_http(f"/api/v1/rooms/{room_id}/workstreams")
    if status != 200:
        raise RuntimeError(f"R12 workstream readback failed: {status} {raw[:300]}")
    lane = next((row for row in feed.get("workstreams", []) if row.get("seat_id") == seat_id), None)
    if not lane or lane.get("work_state") != "blocked":
        raise RuntimeError("R12 blocked workstream lane missing from readback: " + json.dumps(feed, ensure_ascii=False)[:500])
    return {"seatId": seat_id, "seatName": lane["seat_name"], "blockerHint": payload["blocker_hint"]}


def measure_ahead_state():
    return js(r"""(()=>{
const rows=[...document.querySelectorAll(':is(.lg-sheet,.lg-dialog)[data-ahead]:not([open])')].map((el,index)=>{
 const style=getComputedStyle(el); const rect=el.getBoundingClientRect();
 return {index,tag:el.tagName,className:String(el.className||''),display:style.display,visibility:style.visibility,opacity:style.opacity,width:rect.width,height:rect.height,visible:Boolean(el.checkVisibility&&el.checkVisibility())};
});
return {
 path:location.pathname+location.search,
 theme:document.documentElement.dataset.theme||'',
 innerWidth,
 aheadCount:rows.length,
 badDisplayCount:rows.filter(row=>row.display!=='none').length,
 visibleAheadCount:rows.filter(row=>row.visible||(row.display!=='none'&&row.visibility!=='hidden'&&Number(row.opacity)>0&&(row.width>0||row.height>0))).length,
 rows,
};
})()""")


def assert_ahead_hidden(measurement):
    if measurement["badDisplayCount"] != 0 or measurement["visibleAheadCount"] != 0:
        raise RuntimeError("unopened data-ahead Glisse overlay is not display:none: " + json.dumps(measurement, ensure_ascii=False)[:1200])


def install_ahead_observer():
    if js("Array.isArray(window.__wave49AheadEvents)") is not True:
        raise RuntimeError("document-start Glisse warm-up observer missing")


def await_ahead_events(timeout=30):
    deadline = time.monotonic() + timeout
    events = []
    while time.monotonic() < deadline:
        events = js("window.__wave49AheadEvents || []") or []
        if any(row.get("present") and not row.get("open") for row in events):
            return events
        time.sleep(0.15)
    raise RuntimeError("no transient unopened Glisse data-ahead warm-up appeared within %.1fs; the display:none proof would be vacuous" % timeout)


def validate_ahead_events(events, measurement):
    present = [row for row in events if row.get("present") and not row.get("open")]
    bad = [row for row in present if row.get("display") != "none" or row.get("visible")]
    if not present:
        raise RuntimeError("ahead observer returned no unopened warm-up events")
    if bad:
        raise RuntimeError("transient unopened data-ahead overlay was not display:none at mutation time: " + json.dumps(bad, ensure_ascii=False)[:1200])
    if measurement["badDisplayCount"] != 0 or measurement["visibleAheadCount"] != 0:
        raise RuntimeError("currently unopened data-ahead overlay is not display:none: " + json.dumps(measurement, ensure_ascii=False)[:1200])
    return present


def modal_surface_state(selector):
    return js("""(()=>{
const selector=%s;
const openDialogs=[...document.querySelectorAll(':is(.lg-dialog,.lg-sheet)[open]')];
const cards=openDialogs.flatMap(dialog=>[...dialog.querySelectorAll('.lg-dialog-card,.lg-sheet-panel')]);
const visible=(el)=>Boolean(el&&el.checkVisibility&&el.checkVisibility());
const visibleCards=cards.filter(visible);
const dialog=openDialogs.find(el=>el.matches(selector)) || document.querySelector(selector);
const card=dialog?dialog.querySelector('.lg-dialog-card,.lg-sheet-panel'):null;
const style=card?getComputedStyle(card):null;
const rect=card?card.getBoundingClientRect():null;
return {
 selector,
 dialogPresent:Boolean(dialog),
 open:Boolean(dialog&&dialog.open),
 openDialogCount:openDialogs.length,
 visibleCardCount:visibleCards.length,
 scrimCount:dialog?dialog.querySelectorAll('.lg-dialog-scrim,.lg-sheet-scrim').length:0,
 cardGlass:Boolean(card&&card.classList.contains('lg-glass')),
 backdropFilter:style?(style.backdropFilter||style.webkitBackdropFilter||''):'',
 drawn:card?card.getAttribute('data-drawn')||'':'',
 canvasCount:card?card.querySelectorAll('.lg-drawn canvas').length:0,
 width:rect?rect.width:0,
 height:rect?rect.height:0,
 visible:visible(card),
};
})()""" % json.dumps(selector))


def assert_single_liquid_layer(state, label):
    liquid = state["cardGlass"] and ("blur" in state["backdropFilter"] or state["drawn"] or state["canvasCount"] > 0)
    if not (state["dialogPresent"] and state["openDialogCount"] == 1 and state["visibleCardCount"] == 1
            and state["visible"] and liquid and state["width"] > 100 and state["height"] > 80 and state["scrimCount"] == 1):
        raise RuntimeError(label + " did not render as one visible liquid-glass dialog layer: " + json.dumps(state, ensure_ascii=False))


def open_shortcut_help():
    js("document.activeElement?.blur()")
    press_key("?")
    wait(lambda: js("Boolean(document.querySelector('.shortcut-help[open]'))"), "shortcut help dialog", 10)
    time.sleep(0.65)


def close_top_layer(description):
    press_key("Escape")
    wait(lambda: js("document.querySelectorAll(':is(.lg-dialog,.lg-sheet)[open]').length===0"), description + " closed", 10)
    time.sleep(0.25)


def open_command_palette():
    js("document.activeElement?.blur()")
    press_key("k", modifiers=2)
    wait(lambda: js("Boolean(document.querySelector('.command-palette')?.checkVisibility())"), "command palette dialog", 10)
    wait(lambda: js("document.activeElement?.getAttribute('aria-label')==='搜索房间或命令'"), "command palette input focus", 10)
    time.sleep(0.65)


def shortcut_layout():
    return js(r"""(()=>{
const dialog=document.querySelector('.shortcut-help[open]');
if(!dialog) return null;
const card=dialog.querySelector('.lg-dialog-card');
const grid=card?.querySelector('.shortcut-help__groups');
const close=card?.querySelector('.shortcut-help__close');
if(!card||!grid||!close) return {missing:true,card:Boolean(card),grid:Boolean(grid),close:Boolean(close)};
const sections=[...grid.querySelectorAll(':scope > .shortcut-help__group')];
const rects=sections.map((el,index)=>{const r=el.getBoundingClientRect();return {index,label:el.getAttribute('aria-label'),left:r.left,top:r.top,width:r.width,height:r.height}});
const cluster=(values)=>{const out=[];for(const value of values){const found=out.find(row=>Math.abs(row.value-value)<=3);if(found) found.count+=1;else out.push({value,count:1})}return out.sort((a,b)=>a.value-b.value)};
const columnText=getComputedStyle(grid).gridTemplateColumns;
const columns=columnText.split(/\s+/).filter(Boolean).map(part=>Number.parseFloat(part)).filter(Number.isFinite);
const cardRect=card.getBoundingClientRect();
const closeRect=close.getBoundingClientRect();
return {
 innerWidth,
 scrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),
 columnText,
 columns,
 sectionCount:sections.length,
 labels:rects.map(row=>row.label),
 rowClusters:cluster(rects.map(row=>row.top)),
 columnClusters:cluster(rects.map(row=>row.left)),
 widths:rects.map(row=>row.width),
 close:{left:closeRect.left,right:closeRect.right,top:closeRect.top,width:closeRect.width,height:closeRect.height,visible:Boolean(close.checkVisibility()),centerRatio:(closeRect.left+closeRect.width/2-cardRect.left)/cardRect.width,gapRight:cardRect.right-closeRect.right,hasCross:Boolean(close.querySelector('svg'))},
 card:{left:cardRect.left,right:cardRect.right,width:cardRect.width},
};
})()""")


def assert_shortcut_desktop(layout):
    widths = layout["columns"]
    rows = sorted(layout["rowClusters"], key=lambda row: row["value"])
    cols = sorted(layout["columnClusters"], key=lambda row: row["value"])
    # Wave 140B added the F6 分区导航 group: five groups now flow 2+2+1 across
    # three rows in two balanced columns (left column 3, right column 2).
    ok = (layout["sectionCount"] == 5 and len(widths) == 2 and abs(widths[0] - widths[1]) <= 2
          and len(rows) == 3 and [row["count"] for row in rows] == [2, 2, 1]
          and len(cols) == 2 and [col["count"] for col in cols] == [3, 2]
          and layout["close"]["visible"] and layout["close"]["hasCross"] and layout["close"]["centerRatio"] > 0.78 and layout["close"]["gapRight"] < 42)
    if not ok:
        raise RuntimeError("desktop shortcut help is not a balanced 2x2 grid with the close control at the right: " + json.dumps(layout, ensure_ascii=False)[:1300])


def assert_shortcut_mobile(layout):
    rows = sorted(layout["rowClusters"], key=lambda row: row["value"])
    cols = layout["columnClusters"]
    widths = layout["widths"]
    ok = (layout["sectionCount"] == 5 and len(layout["columns"]) == 1 and len(cols) == 1 and len(rows) == 5
          and max(widths) - min(widths) <= 2 and layout["horizontalOverflow"] == 0
          and layout["scrollWidth"] <= layout["innerWidth"] and layout["bodyScrollWidth"] <= layout["innerWidth"]
          and layout["close"]["visible"] and layout["close"]["hasCross"])
    if not ok:
        raise RuntimeError("mobile shortcut help is not a single non-overflowing column: " + json.dumps(layout, ensure_ascii=False)[:1300])


def helper_port_open():
    with socket.socket() as client:
        client.settimeout(0.35)
        return client.connect_ex(("127.0.0.1", 8790)) == 0


def wait_helper_unreachable():
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not helper_port_open():
            return
        time.sleep(0.4)
    raise RuntimeError("127.0.0.1:8790 is still reachable, so the offline discovery degradation case is not present")


def agents_offline_state():
    return js(r"""(()=>{
const visible=(el)=>Boolean(el&&el.checkVisibility&&el.checkVisibility());
const alerts=[...document.querySelectorAll('.wb-error,[role="alert"]')].filter(visible).map(el=>({className:String(el.className||''),text:(el.innerText||el.textContent||'').replace(/\s+/g,' ').trim().slice(0,160)}));
return {
 path:location.pathname,
 ready:Boolean(document.querySelector('.wb-agents-page')),
 heading:document.querySelector('.wb-agents-head h1')?.textContent||'',
 setupCards:document.querySelectorAll('.wb-setup-steps > li').length,
 discoveryVisible:Boolean(document.querySelector('.wb-local-discovery')&&visible(document.querySelector('.wb-local-discovery'))),
 discoveryText:(document.querySelector('.wb-local-discovery')?.innerText||'').replace(/\s+/g,' ').trim().slice(0,240),
 visibleAlerts:alerts,
 consoleErrors:window.__wave49ConsoleErrors||[{kind:'missing-recorder',value:'missing'}],
 overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth,document.body.scrollWidth-document.documentElement.clientWidth),
};
})()""")


def approval_network_summary():
    rows = api_request_rows()
    for row in rows:
        row["url"] = row.get("path", "") + row.get("search", "")
    return {
        "rows": rows,
        "approvalGetCount": sum(1 for row in rows if row.get("method") == "GET" and row.get("path") == "/api/v1/approvals"),
        "roomRedemptionCount": sum(1 for row in rows if re.match(r"^/api/v1/rooms/[^/]+/redemptions(?:/|$)", row.get("path", ""))),
        "legacyRoomsListCount": sum(1 for row in rows if row.get("method") == "GET" and row.get("path") == "/api/v1/rooms"),
        "apiCount": len(rows),
        "paths": sorted({row["url"] for row in rows}),
    }


def rail_room_ids():
    return js(r"""(()=>[...document.querySelectorAll('.app-rail__rooms a')].map(a=>{
try{return decodeURIComponent(new URL(a.href,location.href).pathname.split('/')[2]||'')}catch{return ''}
}).filter(Boolean).sort())()""") or []


def wasm_network_stats():
    events = drain_events()
    urls = {}
    wasm_ids = set()
    encoded = 0
    for event in events:
        method = event.get("method", "")
        params = event.get("params", {})
        request_id = params.get("requestId")
        if method == "Network.requestWillBeSent" and request_id:
            url = params.get("request", {}).get("url", "")
            urls[request_id] = url
            if ".wasm" in url or "bindings_wasm_bg" in url:
                wasm_ids.add(request_id)
        elif method == "Network.loadingFinished" and request_id in wasm_ids:
            encoded += int(params.get("encodedDataLength") or 0)
    return {
        "eventCount": len(events),
        "wasmRequestCount": len(wasm_ids),
        "wasmEncodedBytes": encoded,
        "wasmUrls": sorted({urls.get(request_id, "") for request_id in wasm_ids})[:10],
    }


def landing_measurement():
    return js(r"""(()=>{
const text=(el)=>(el?.innerText||'').replace(/\s+/g,' ').trim();
const resources=performance.getEntriesByType('resource');
const wasm=resources.filter(row=>row.name.includes('.wasm')||row.name.includes('bindings_wasm_bg'));
return {
 path:location.pathname,
 innerWidth,
 scrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 hero:text(document.querySelector('.lp-hero h1')),
 roleCount:document.querySelectorAll('.lp-role-card').length,
 roleTitles:[...document.querySelectorAll('.lp-role-card h3')].map(text),
 wasmRequestCount:wasm.length,
 wasmTransferBytes:wasm.reduce((sum,row)=>sum+(row.transferSize||0),0),
 wasmEncodedBytes:wasm.reduce((sum,row)=>sum+(row.encodedBodySize||0),0),
 wasmDecodedBytes:wasm.reduce((sum,row)=>sum+(row.decodedBodySize||0),0),
 resourceCount:resources.length,
};
})()""")


def assert_landing(measurement, network, label):
    expected_roles = ["前端 / 后端开发", "代码复查", "测试验收", "资料整理"]
    hero_ok = "5 个窗口来回切" in measurement["hero"] and "不如一个房间看清" in measurement["hero"]
    wasm_ok = (measurement["wasmRequestCount"] == 0 and measurement["wasmTransferBytes"] == 0
               and measurement["wasmEncodedBytes"] == 0 and measurement["wasmDecodedBytes"] == 0
               and network["wasmRequestCount"] == 0 and network["wasmEncodedBytes"] == 0)
    if not (hero_ok and measurement["roleCount"] == 4 and measurement["roleTitles"] == expected_roles
            and measurement["scrollWidth"] <= measurement["innerWidth"] and measurement["bodyScrollWidth"] <= measurement["innerWidth"] and wasm_ok):
        raise RuntimeError(label + " landing invariant failed: " + json.dumps({"page": measurement, "network": network}, ensure_ascii=False)[:1400])


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: body_has("房间"), "authenticated home for R12", 35)
    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner auth token missing in browser storage")
    install_instrumentation()
    fixture = create_r12_fixture()
    summary["fixtures"] = fixture
    emit("fixture", "created one extra active room and one real pending human approval through production APIs", applicant=fixture["applicantDisplayName"], visibleRooms=len(fixture["visibleRoomIds"]))

    routes = [
        ("home", "/home", ".wb-rooms-page"),
        ("agents", "/agents", ".wb-agents-page"),
        ("approvals", "/approvals", ".approvals-page"),
        ("room", "/rooms/" + room_id, ".wb-room"),
    ]
    configs = [
        ("1440-dark", 1440, 900, False, 1, "dark"),
        ("390-light", 390, 844, True, 2, "light"),
    ]
    ahead_measurements = []
    for route_name, path, selector in routes:
        for label, width, height, mobile, scale, theme in configs:
            configure(width, height, mobile, scale, theme)
            open_path(path, selector, route_name + " route " + label, 0)
            install_ahead_observer()
            events = await_ahead_events()
            measurement = measure_ahead_state()
            present = validate_ahead_events(events, measurement)
            measurement["route"] = route_name
            measurement["viewportTheme"] = label
            first = present[0]
            ahead_measurements.append({
                "route": route_name,
                "viewportTheme": label,
                "warmupEventCount": len(present),
                "firstWarmupAtMs": round(first["at"], 1),
                "firstWarmupClass": first["className"],
                "firstWarmupDisplay": first["display"],
                "currentAheadCount": measurement["aheadCount"],
                "badDisplayCount": measurement["badDisplayCount"],
                "visibleAheadCount": measurement["visibleAheadCount"],
                "theme": measurement["theme"],
                "innerWidth": measurement["innerWidth"],
            })
            emit("wave45a-ahead-route-cell", "a real transient warm-up overlay appeared and was display:none at mutation time", route=route_name, viewportTheme=label, warmupEvents=len(present), firstAtMs=round(first["at"], 1), warmupClass=first["className"])
    total_ahead = sum(row["warmupEventCount"] for row in ahead_measurements)
    summary["checks"]["wave45aAheadCells"] = ahead_measurements
    emit("wave45a-fullsite-no-ghost", "home, agents, approvals, and room all produced real transient warm-up overlays, and every unopened data-ahead sheet/dialog was display:none across 1440 dark and 390 light", cells=len(ahead_measurements), warmupsObserved=total_ahead)

    configure(1440, 900, False, 1, "dark")
    open_path("/home", ".wb-rooms-page", "home for desktop modal proof", 0.8)
    open_shortcut_help()
    shortcut_state = modal_surface_state(".shortcut-help")
    assert_single_liquid_layer(shortcut_state, "shortcut help")
    desktop_layout = shortcut_layout()
    if not desktop_layout or desktop_layout.get("missing"):
        raise RuntimeError("desktop shortcut layout probe missing required nodes: " + json.dumps(desktop_layout, ensure_ascii=False))
    assert_shortcut_desktop(desktop_layout)
    summary["checks"]["shortcutDesktop"] = desktop_layout
    shot("12-shortcut-help-1440-dark.png")
    emit("wave46c-shortcut-desktop-grid", "shortcut help opened as one liquid-glass layer with four groups in a balanced 2x2 grid and the close cross pinned right", columns=desktop_layout["columns"], closeGapRight=round(desktop_layout["close"]["gapRight"], 2))
    close_top_layer("desktop shortcut help")

    open_command_palette()
    palette_state = modal_surface_state(".command-palette")
    assert_single_liquid_layer(palette_state, "command palette")
    shot("12-command-palette-1440-dark.png")
    emit("wave45a-command-palette-single-layer", "Ctrl+K opened the command palette as exactly one visible liquid-glass dialog layer", width=round(palette_state["width"], 1), height=round(palette_state["height"], 1))
    close_top_layer("desktop command palette")

    configure(390, 844, True, 2, "light")
    open_path("/home", ".wb-rooms-page", "home for mobile modal proof", 0.8)
    open_shortcut_help()
    mobile_shortcut_state = modal_surface_state(".shortcut-help")
    assert_single_liquid_layer(mobile_shortcut_state, "mobile shortcut help")
    mobile_layout = shortcut_layout()
    if not mobile_layout or mobile_layout.get("missing"):
        raise RuntimeError("mobile shortcut layout probe missing required nodes: " + json.dumps(mobile_layout, ensure_ascii=False))
    assert_shortcut_mobile(mobile_layout)
    summary["checks"]["shortcutMobile"] = mobile_layout
    shot("12-shortcut-help-390-light.png")
    emit("wave46c-shortcut-mobile-single-column", "390px shortcut help stayed one liquid-glass layer, stacked the four groups into one column, and caused zero horizontal overflow", scrollWidth=mobile_layout["scrollWidth"], innerWidth=mobile_layout["innerWidth"])
    close_top_layer("mobile shortcut help")

    open_command_palette()
    mobile_palette_state = modal_surface_state(".command-palette")
    assert_single_liquid_layer(mobile_palette_state, "mobile command palette")
    emit("wave45a-command-palette-mobile-single-layer", "Ctrl+K still opened one liquid-glass command layer after the 390px light viewport/theme switch")
    close_top_layer("mobile command palette")

    wait_helper_unreachable()
    configure(1440, 900, False, 1, "dark")
    open_path("/agents", ".wb-agents-page", "agents offline discovery route", 2.2)
    js("""(()=>{const s=document.querySelector('.wb-target select'); if(!s) return false; if(!s.value){const o=[...s.options].find(x=>x.value); if(o){s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true}))}} return Boolean(s.value)})()""")
    wait(lambda: agents_offline_state()["setupCards"] >= 3, "agents setup cards after offline route", 10)
    agents_state = agents_offline_state()
    discovery_graceful = (not agents_state["discoveryVisible"]) or (
        "还没有连上电脑连接程序" in agents_state.get("discoveryText", "")
        and "重新扫描本电脑" in agents_state.get("discoveryText", "")
    )
    if (not agents_state["ready"] or agents_state["heading"] != "接入助手" or agents_state["setupCards"] < 3
            or agents_state["consoleErrors"] or agents_state["visibleAlerts"] or not discovery_graceful):
        raise RuntimeError("/agents did not degrade quietly when 127.0.0.1:8790 was unreachable: " + json.dumps(agents_state, ensure_ascii=False)[:1400])
    summary["checks"]["agentsOffline"] = {key: agents_state[key] for key in ("setupCards", "discoveryVisible", "discoveryText", "visibleAlerts", "consoleErrors", "overflow")}
    shot("12-agents-offline-quiet.png")
    emit("wave47a-agents-offline-zero-console-error", "with 127.0.0.1:8790 unreachable, /agents stayed usable, kept local discovery graceful or hidden, showed no red error strip, and recorded zero console errors", setupCards=agents_state["setupCards"])

    configure(1440, 900, False, 1, "dark")
    open_path("/approvals", ".approvals-page", "approvals O(1) route", 0.8)
    wait(lambda: body_has(fixture["applicantDisplayName"]), "R12 pending approval row", 25)
    time.sleep(0.8)
    network = approval_network_summary()
    if network["approvalGetCount"] != 1 or network["roomRedemptionCount"] != 0 or network["legacyRoomsListCount"] != 0:
        raise RuntimeError("/approvals did not use the single global O(1) request budget: " + json.dumps(network, ensure_ascii=False)[:1600])
    actual_rail_ids = rail_room_ids()
    if actual_rail_ids != fixture["visibleRoomIds"]:
        raise RuntimeError("/approvals sidebar room set differs from the visible active rooms returned by the global feed: " + json.dumps({"rail": actual_rail_ids, "expected": fixture["visibleRoomIds"]}, ensure_ascii=False))
    if not body_has(fixture["sidebarRoomName"]):
        raise RuntimeError("/approvals sidebar does not expose the newly created active room name")
    summary["checks"]["approvalsNetwork"] = {key: network[key] for key in ("approvalGetCount", "roomRedemptionCount", "legacyRoomsListCount", "apiCount", "paths")}
    summary["checks"]["approvalsRailRoomCount"] = len(actual_rail_ids)
    shot("12-approvals-o1-sidebar.png")
    emit("wave47b-48a-approvals-o1", "entering /approvals made exactly one GET /api/v1/approvals, zero per-room redemptions requests, zero legacy rooms-list fallback, and rendered the complete active-room sidebar", apiCount=network["apiCount"], railRooms=len(actual_rail_ids))

    wave48b_present = Path("frontend/src/components/room/composerMenuActions.ts").exists()
    if not wave48b_present:
        emit("wave48b-conditional", "Wave 48B composer/rhythm refinement is absent from this mainline base, so the conditional assertions are not applicable", applicable=False)
        summary["checks"]["wave48b"] = {"applicable": False, "reason": "composerMenuActions.ts absent"}
    else:
        wave48b_fixture = create_wave48b_workstream_fixture()
        configure(1440, 900, False, 1, "dark")
        open_path("/rooms/" + room_id, ".wb-room", "unlocked room for Wave48B proof", 0.8)
        unlock_room_if_needed()
        lane_name = wave48b_fixture["seatName"]
        lane_exists = "Boolean([...document.querySelectorAll('.wb-assistant-workstream__lane')].find(b=>b.textContent.includes(%s)))" % json.dumps(lane_name)
        wait(lambda: js(lane_exists), "blocked assistant rhythm lane", 35)
        lane_state = js("""(()=>{const lane=[...document.querySelectorAll('.wb-assistant-workstream__lane')].find(b=>b.textContent.includes(%s));
return lane?{text:lane.innerText,aria:lane.getAttribute('aria-label'),state:lane.dataset.state,count:document.querySelectorAll('.wb-assistant-workstream__lane').length}:null})()""" % json.dumps(lane_name))
        if not lane_state or lane_state["state"] != "blocked" or "去问一句" not in lane_state["text"] or wave48b_fixture["blockerHint"] not in lane_state["text"]:
            raise RuntimeError("Wave48B blocked assistant lane did not expose the one-tap ask entry: " + json.dumps(lane_state, ensure_ascii=False))
        set_input('textarea[aria-label="输入消息"]', "")
        wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared before rhythm lane proof", 10)
        js("[...document.querySelectorAll('.wb-assistant-workstream__lane')].find(b=>b.textContent.includes(%s)).click()" % json.dumps(lane_name))
        expected_prefill = "@" + lane_name + " "
        wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === %s" % json.dumps(expected_prefill)), "rhythm lane composer mention prefill", 15)
        shot("12-wave48b-rhythm-ask-prefill.png")
        emit("wave48b-rhythm-lane-ask-prefill", "clicking the blocked assistant rhythm lane filled the composer with an exact @assistant mention prefix", seat=lane_name, prefill=expected_prefill)

        set_input('textarea[aria-label="输入消息"]', "")
        set_input('textarea[aria-label="输入消息"]', "/")
        wait(lambda: js("Boolean(document.querySelector('.composer-command-menu[role=listbox]'))"), "Wave48B slash action menu", 15)
        menu_state = js(r"""(()=>{
const shell=document.querySelector('.composer-command-menu-shell');
const menu=document.querySelector('.composer-command-menu[role=listbox]');
const rows=[...document.querySelectorAll('.composer-command-menu [role=option]')].map(row=>{const rect=row.getBoundingClientRect();return {label:row.querySelector('strong')?.textContent.trim()||'',hint:row.querySelector('small')?.textContent.trim()||'',height:rect.height,selected:row.getAttribute('aria-selected')==='true'}});
return {shellCount:document.querySelectorAll('.composer-command-menu-shell').length,shellGlassCount:document.querySelectorAll('.composer-command-menu-shell__glass').length,labels:rows.map(row=>row.label),rows,footer:menu?.querySelector('footer')?.textContent.trim()||'',active:document.querySelector('textarea[aria-label="输入消息"]')?.getAttribute('aria-activedescendant')||''};
})()""")
        expected_labels = ["叫所有助手报进度", "打开核对清单", "传加密文件", "切到交办模式", "记为待办", "搜索聊天", "邀请成员或助手", "立即锁定"]
        if (menu_state["labels"] != expected_labels or menu_state["shellCount"] != 1 or menu_state["shellGlassCount"] != 1
                or not menu_state["active"] or "↑↓ 选择" not in menu_state["footer"]):
            raise RuntimeError("Wave48B slash action menu did not render the expected one-shell plain-Chinese keyboard menu: " + json.dumps(menu_state, ensure_ascii=False)[:1400])
        js("document.querySelector('textarea[aria-label=\"输入消息\"]').focus()")
        initial_active = menu_state["active"]
        press_key("ArrowDown")
        wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.getAttribute('aria-activedescendant')") != initial_active, "slash menu ArrowDown navigation", 10)
        press_key("ArrowUp")
        wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.getAttribute('aria-activedescendant')") == initial_active, "slash menu ArrowUp navigation", 10)
        shot("12-wave48b-slash-menu.png")
        press_key("Escape")
        wait(lambda: not js("Boolean(document.querySelector('.composer-command-menu'))"), "slash menu Escape close", 10)
        summary["checks"]["wave48b"] = {"applicable": True, "seatName": lane_name, "prefill": expected_prefill, "slashLabels": menu_state["labels"], "keyboard": "ArrowDown/ArrowUp moved aria-activedescendant; Escape closed"}
        emit("wave48b-slash-menu-keyboard", "typing / opened the refined one-shell action menu, exposed all eight plain-Chinese actions, and ArrowDown/ArrowUp/Escape keyboard navigation worked", labels=menu_state["labels"])

    landing_results = []
    for label, width, height, mobile, scale, theme in configs:
        configure(width, height, mobile, scale, theme)
        open_path("/", ".lp-hero", "landing " + label, 1.2)
        measurement = landing_measurement()
        network_wasm = wasm_network_stats()
        assert_landing(measurement, network_wasm, label)
        row = {"viewportTheme": label, "innerWidth": measurement["innerWidth"], "scrollWidth": measurement["scrollWidth"], "roleCount": measurement["roleCount"], "pageWasmRequests": measurement["wasmRequestCount"], "pageWasmBytes": measurement["wasmTransferBytes"], "networkWasmRequests": network_wasm["wasmRequestCount"], "networkWasmEncodedBytes": network_wasm["wasmEncodedBytes"]}
        landing_results.append(row)
        shot("12-landing-" + label + ".png")
        emit("wave47c-landing-cell", "landing pain-first hero, four role cards, zero horizontal overflow, and zero WASM bytes confirmed", **row)
    summary["checks"]["landing"] = landing_results

    (proof / "12-wave45-48-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    emit("wave45-48-complete", "all Wave 45A/46C/47A/47B/47C/48A/48B browser invariants passed in one ordered zero-retry journey")
finally:
    try:
        cdp("Emulation.clearDeviceMetricsOverride")
    except Exception:
        pass
    try:
        close_tab(tab)
    except Exception:
        pass
