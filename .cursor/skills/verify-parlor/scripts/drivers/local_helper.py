import base64
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.request
import urllib.error

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
runtime = Path(os.environ["PARLOR_RUN"]) / "runtime"
repo = Path.cwd()
password = "wave6b-test-passphrase"
token_run = os.environ.get("PARLOR_HELPER_TOKEN") or str(int(time.time()))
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
        time.sleep(0.35)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,2400)')}")


def wait_for_reload_ready(timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if js("document.readyState") == "complete":
                return
        except RuntimeError as error:
            if "Inspected target navigated or closed" not in str(error):
                raise
        time.sleep(0.25)
    raise RuntimeError("page did not finish reloading")


def emit(step, result, **extra):
    print(json.dumps({"feature": "03", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def click_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled))"), "button " + text, 40)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)}) && !b.disabled).click()")


def click_exact_button(text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}))"), "exact button " + text)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)}).click()")


def click_any(tag, text):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})))"), tag + " " + text, 40)
    js(f"[...document.querySelectorAll('{tag}')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


def http_json(url, method="GET", body=None, token=None, owner=False, origin=None):
    req = urllib.request.Request(url, method=method)
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    else:
        data = None
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if owner:
        req.add_header("X-MAPR-Owner", "1")
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, data=data, timeout=8) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read() or b"null")
        except Exception:
            payload = None
        return error.code, payload


def helper_api(path, owner=True, origin=None):
    return http_json("http://127.0.0.1:8790" + path, owner=owner, origin=origin)


def wait_file(path, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.4)
    raise RuntimeError("missing file " + str(path))


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def run_mcp_probe(connection_file, output_file, approval="", room="", text=""):
    script = r'''
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const sdkRoot = process.argv[2];
const { Client } = await import(pathToFileURL(`${sdkRoot}/dist/esm/client/index.js`).href);
const { StreamableHTTPClientTransport } = await import(pathToFileURL(`${sdkRoot}/dist/esm/client/streamableHttp.js`).href);
const [conn, out, approval, room, text] = process.argv.slice(3);
const { url, token } = JSON.parse(readFileSync(conn, "utf8"));
const client = new Client({ name: "wave6b-verify", version: "0.1.0" });
await client.connect(new StreamableHTTPClientTransport(new URL(url), { requestInit: { headers: { Authorization: `Bearer ${token}` } } }));
const tools = (await client.listTools()).tools.map((tool) => tool.name).sort();
const status = await client.callTool({ name: "parlor_status" });
const rooms = await client.callTool({ name: "parlor_rooms" });
const peek = await client.callTool({ name: "parlor_inbox", arguments: { peek: true, limit: 20 } });
const summary = await client.callTool({ name: "parlor_inbox", arguments: { summary: true, peek: true } });
const unapproved = approval ? await client.callTool({ name: "parlor_reply", arguments: { roomId: room, text, approval: "00000000-0000-4000-8000-000000000000" } }) : null;
const sent = approval ? await client.callTool({ name: "parlor_reply", arguments: { roomId: room, text, approval } }) : null;
const reuse = approval ? await client.callTool({ name: "parlor_reply", arguments: { roomId: room, text, approval } }) : null;
writeFileSync(out, JSON.stringify({ tools, status, rooms, peek, summary, unapproved, sent, reuse }, null, 2));
await client.close();
'''
    probe = proof / "mcp-probe.mjs"
    probe.write_text(script)
    result = subprocess.run(["node", str(probe), str(repo / "workers/xmtp-member/node_modules/@modelcontextprotocol/sdk"), str(connection_file), str(output_file), approval, room, text],
                            cwd=repo / "workers/xmtp-member", text=True, capture_output=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError("mcp probe failed: " + (result.stderr or result.stdout)[-1000:])


owner_tab = new_tab(web + f"/agents?room={room_id}")
helper_log = proof / "03-helper.log"
try:
    activate_tab(owner_tab)
    wait_for_load()
    wait(lambda: js("document.querySelectorAll('.wb-setup-steps > li').length===4"), "four-step assistant setup path", 25)
    step_titles = js("[...document.querySelectorAll('.wb-setup-steps > li > .wb-setup-step__content > h3')].map(x=>x.textContent.trim())")
    if step_titles != ["电脑在线", "已绑定此账号", "助手已入房", "收到首条真实回复"]:
        raise RuntimeError("assistant setup steps changed unexpectedly: " + json.dumps(step_titles, ensure_ascii=False))
    if not body_has("下载电脑助手") or not body_has("管理已配对电脑"):
        raise RuntimeError("assistant setup download or paired-device management entry missing")
    wait(lambda: js("Boolean(document.querySelector('#install-pair-section'))"), "advanced install details before pairing", 20)
    if js("document.querySelector('#install-pair-section')?.open === true"):
        raise RuntimeError("advanced install and pairing details should start closed")
    if body_has("在电脑的终端粘贴配对命令"):
        raise RuntimeError("advanced pairing command content is visible before its disclosure is opened")
    shot("03-agents-collapsed.png")
    emit("agents-setup-path", "first /agents visit showed the four-step verification path while keeping install commands inside closed advanced details")

    def open_pairing_demo():
        wait(lambda: js("Boolean(document.querySelector('#install-pair-section summary'))"), "advanced install details summary", 20)
        if not js("document.querySelector('#install-pair-section')?.open === true"):
            js("document.querySelector('#install-pair-section summary').click()")
        wait(lambda: js("document.querySelector('#install-pair-section')?.open === true"), "advanced install details open for demo", 10)
        wait(lambda: js("Boolean(document.querySelector('.wb-pairing__demo'))"), "pairing demo details", 20)
        if not js("document.querySelector('.wb-pairing__demo')?.open === true"):
            js("document.querySelector('.wb-pairing__demo summary').click()")
        wait(lambda: js("Boolean(document.querySelector('.helper-intro'))"), "helper intro demo", 15)

    def helper_intro_state():
        return js(r"""(()=>{
const root=document.querySelector('.helper-intro');
if(!root) return {missing:true};
const spread=(color)=>{
 const parts=(color.match(/[0-9.]+/g)||[]).map(Number);
 if(parts.length<3||(parts[3]??1)<=0.02) return null;
 return {value:color,spread:Math.max(parts[0],parts[1],parts[2])-Math.min(parts[0],parts[1],parts[2])};
};
const colors=[];
const warmPaperNeutral=(color)=>{
 const parts=(color.match(/[0-9.]+/g)||[]).map(Number);
 if(parts.length<3) return false;
 const [red,green,blue]=parts;
 return red>=green&&green>=blue&&red-blue<=32;
};
for(const el of [root,...root.querySelectorAll('*')]){
 if(!el.checkVisibility()) continue;
 const style=getComputedStyle(el);
 for(const prop of ['color','backgroundColor','borderTopColor','borderRightColor','borderBottomColor','borderLeftColor']){
  const row=spread(style[prop]);
  if(row) colors.push({...row,paperNeutral:warmPaperNeutral(row.value),prop,tag:el.tagName+'.'+String(el.className).slice(0,60)});
 }
}
return {
 missing:false,
 text:root.innerText||'',
 stepButtons:[...root.querySelectorAll('.helper-intro__step')].map(b=>({text:(b.innerText||'').replace(/\s+/g,' ').trim(),current:b.getAttribute('aria-current')==='step'})),
 stepTargets:[...root.querySelectorAll('.helper-intro__step,.helper-intro__play')].map(b=>{const r=b.getBoundingClientRect(); return {text:(b.innerText||'').replace(/\s+/g,' ').trim(),width:r.width,height:r.height,visible:b.checkVisibility()}}),
 playText:[...root.querySelectorAll('.helper-intro__play')].map(b=>(b.innerText||'').trim()).join(' '),
 note:root.querySelector('.helper-intro__motion-note')?.textContent||'',
 sceneStep:root.querySelector('.helper-intro__scene')?.getAttribute('data-step')||'',
 jargon:(root.innerText||'').match(/XMTP|MCP|Webhook|(?<![A-Za-z])Hub(?![A-Za-z])|0x|vault|\bdiff\b/giu)||[],
 vendoredStageshow:[...root.querySelectorAll('[class]')].some(el=>String(el.getAttribute('class')).split(/\s+/).some(cls=>cls.startsWith('ss-'))),
 maxColorSpread:colors.length?Math.max(...colors.map(row=>row.spread)):0,
 badColors:colors.filter(row=>row.spread>12&&!row.paperNeutral).slice(0,8),
};
})()""")

    def click_demo_step(label):
        expr = "(()=>{const b=[...document.querySelectorAll('.helper-intro__step')].find(x=>(x.innerText||'').includes(%s)); if(!b) return false; b.click(); return true})()" % json.dumps(label)
        wait(lambda: js(expr), "helper intro step " + label, 10)

    open_pairing_demo()
    demo = helper_intro_state()
    expected_steps = ["1 发现", "2 配对", "3 协作"]
    actual_steps = [row["text"] for row in demo.get("stepButtons", [])]
    if demo.get("missing") or actual_steps != expected_steps or sum(1 for row in demo["stepButtons"] if row["current"]) != 1:
        raise RuntimeError("HelperIntroDemo step controls failed: " + json.dumps(demo, ensure_ascii=False))
    if demo["jargon"] or demo["vendoredStageshow"] or demo["badColors"]:
        raise RuntimeError("HelperIntroDemo plain-language/paper-neutral invariant failed: " + json.dumps({"jargon": demo["jargon"], "vendored": demo["vendoredStageshow"], "badColors": demo["badColors"]}, ensure_ascii=False))
    small_targets = [row for row in demo.get("stepTargets", []) if row["visible"] and (row["height"] < 40 or row["width"] < 40)]
    if small_targets:
        raise RuntimeError("HelperIntroDemo desktop touch-target floor failed: " + json.dumps(small_targets, ensure_ascii=False))
    click_demo_step("发现")
    wait(lambda: body_has("找到电脑上的助手"), "helper intro discover copy", 10)
    click_demo_step("协作")
    wait(lambda: body_has("在房间里一起协作"), "helper intro collaborate copy", 10)
    click_demo_step("发现")
    wait(lambda: body_has("找到电脑上的助手"), "helper intro discover copy", 10)
    shot("03-helper-intro-demo.png")
    emit("helper-intro-demo", "HelperIntroDemo rendered the rebuilt paper-neutral three-step card with 1 发现 / 2 配对 / 3 协作, plain-language copy, no vendored stageshow DOM, no engineering jargon, and desktop controls at least 40px square", steps=actual_steps, maxColorSpread=demo["maxColorSpread"], minTargetHeight=min(row["height"] for row in demo["stepTargets"]), minTargetWidth=min(row["width"] for row in demo["stepTargets"]))
    scan_cases = js(r"""(()=>{
const scan=(text)=>(String(text).match(/XMTP|MCP|Webhook|(?<![A-Za-z])Hub(?![A-Za-z])|0x|vault|diff/giu)||[]);
return {
 github:scan('GitHub'),
 hub:scan('Hub'),
 hubApi:scan('Hub API'),
 lowerHub:scan('使用 hub 服务'),
 mixed:scan('GitHub 与 Hub API'),
};
})()""")
    scan_ok = scan_cases["github"] == [] and scan_cases["hub"] == ["Hub"] and scan_cases["hubApi"] == ["Hub"] and scan_cases["lowerHub"] == ["hub"] and scan_cases["mixed"] == ["Hub"]
    if not scan_ok:
        raise RuntimeError("ASCII word-boundary Hub scanner self-test failed: " + json.dumps(scan_cases, ensure_ascii=False))
    emit("helper-intro-hub-scan-boundary", "the plain-language scanner allows the GitHub brand while still catching standalone Hub, Hub API, and lowercase hub", cases={key: len(value) for key, value in scan_cases.items()})

    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    cdp("Page.reload", ignoreCache=True)
    wait_for_reload_ready()
    open_pairing_demo()
    reduced_demo = helper_intro_state()
    if reduced_demo.get("sceneStep") != "collaborate" or "协作" not in reduced_demo.get("text", "") or "已按系统设置直接显示最终结果" not in reduced_demo.get("text", "") or reduced_demo.get("playText"):
        raise RuntimeError("reduced-motion HelperIntroDemo did not jump directly to the final state: " + json.dumps(reduced_demo, ensure_ascii=False)[:900])
    shot("03-helper-intro-reduced-motion.png")
    emit("helper-intro-reduced-motion", "prefers-reduced-motion rendered the final 协作 state directly with an explanatory note and no playback button")
    cdp("Emulation.setEmulatedMedia", features=[])

    wait(lambda: body_has("在电脑的终端粘贴配对命令"), "pairing guide", 35)
    wait(lambda: body_has("有效期剩余"), "pairing countdown", 35)
    if not body_has("已等待") or not body_has("立即重新检查"):
        raise RuntimeError("pairing probe elapsed/manual-recheck controls missing: " + js("document.body.innerText.slice(0,900)"))
    emit("pairing-ui", "pairing guide shows countdown, elapsed probe state, and manual recheck before helper exists")
    command_text = js("(()=>[...document.querySelectorAll('.wb-pairing__command code')].map(x=>x.textContent).join('\\n'))()")
    match = re.search(r"mpc_[A-Za-z0-9_.-]+", command_text or "")
    if not match:
        raise RuntimeError("pairing code not visible in generated command")
    pair_code = match.group(0)

    helper_dir = runtime / ("helper-" + token_run)
    helper_dir.mkdir(parents=True, exist_ok=True)
    fh = helper_log.open("w")
    cmd = ["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "up",
           "--hub", web, "--pair", pair_code, "--dir", str(helper_dir), "--no-browser",
           "--cap", "mcp,watch,send", "--mode", "watch"]
    helper_env = {**os.environ, "MAPR_XMTP_ENV": "dev"}
    proc = subprocess.Popen(cmd, cwd=repo, env=helper_env, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    processes.append((proc, fh))
    (proof / "03-helper-runtime.json").write_text(json.dumps({"helper_dir": str(helper_dir), "pid": proc.pid}, indent=2) + "\n")
    wait(lambda: helper_log.exists() and "listening" in helper_log.read_text(errors="replace"), "helper listener", 30)
    status, hello = http_json("http://127.0.0.1:8790/api/hello")
    if status != 200 or not hello or hello.get("paired") is not True:
        raise RuntimeError(f"helper hello failed: {status} {hello}")
    emit("pair", "CLI paired the disposable helper on fixed loopback port 8790", hello={k: hello.get(k) for k in ("app", "version", "paired", "hub_origin")})

    detected_status, detected = helper_api("/api/detected-assistants")
    rows = (detected or {}).get("detected_assistants") if isinstance(detected, dict) else None
    shape_problem = None
    expected_ids = ["claude-code", "codex", "gemini-cli", "cursor-agent", "devin", "opencode", "goose"]
    if detected_status != 200 or not isinstance(rows, list) or [row.get("id") for row in rows if isinstance(row, dict)] != expected_ids or not isinstance((detected or {}).get("detected_count"), int):
        shape_problem = "top-level shape"
    else:
        required = {"id", "label", "detected", "commandName", "engine", "summary"}
        for row in rows:
            if not isinstance(row, dict) or set(row) != required or not isinstance(row["id"], str) or not isinstance(row["label"], str) or not isinstance(row["detected"], bool) or not isinstance(row["summary"], str) or row["engine"] not in ("claude-code", "codex", "gemini-cli", "cli-agent") or (row["commandName"] is not None and not isinstance(row["commandName"], str)):
                shape_problem = "row shape"
                break
            for value in row.values():
                if isinstance(value, str) and (value.startswith("/") or ":\\" in value or "/home/" in value or "/Users/" in value):
                    shape_problem = "absolute path leak"
                    break
            if shape_problem:
                break
    if shape_problem:
        raise RuntimeError("detected-assistants shape failed: " + shape_problem + " " + json.dumps(detected, ensure_ascii=False)[:700])
    cross_status, cross_body = helper_api("/api/detected-assistants", origin="https://evil.example")
    if cross_status != 403 or (cross_body or {}).get("reason") != "forbidden":
        raise RuntimeError(f"cross-site detected-assistants was not rejected: {cross_status} {cross_body}")
    emit("detected-assistants", "loopback detected-assistants endpoint returned the fixed seven-product shape, rejected a cross-site Origin with 403, and exposed no absolute paths", detectedCount=detected.get("detected_count"), ids=[row["id"] for row in rows], crossOriginStatus=cross_status)
    wait(lambda: body_has("电脑助手已连接") or body_has("助手已启动") or body_has("已检测到"), "browser helper detection", 35)
    emit("browser-probe", "browser detected the paired helper without needing a page reload")

    # Choose the first enabled local CLI agent card. The click itself is the website's ticket-join path.
    # A retried verification iteration may find that the seat already exists; that is a valid continuation.
    wait(lambda: js(f"document.querySelector('select[aria-label=\\\"目标房间\\\"]')?.value === {json.dumps(room_id)}"), "target room selected", 25)
    join_available = "Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes('加入房间') && !b.disabled))"
    wait(lambda: js(join_available) or body_has("席位已建立") or body_has("已加入「"), "local join state", 35)
    if js(join_available):
        click_button("加入房间")
        wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or body_has("席位已建立") or body_has("已加入「"), "join unlock prompt or direct seat creation", 20)
    if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
        set_input("#xmtp-unlock-password", password)
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", password)
        click_exact_button("解锁" if not js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "保存并进入")
    def local_room_seat_rows():
        seat_status, rows = helper_api("/api/seats")
        if seat_status != 200 or not isinstance(rows, list):
            return []
        return [row for row in rows if row.get("roomId") == room_id]

    wait(lambda: local_room_seat_rows(), "helper local seat creation", 60)
    wait(lambda: body_has("席位已建立") or body_has("等待完成加密加入") or body_has("打开房间并完成加密加入") or body_has("已加入「"), "seat join acknowledgement", 30)
    emit("seat-join", "browser submitted a join ticket and the helper started a local seat")
    seats = local_room_seat_rows()
    if not seats:
        raise RuntimeError("helper seats unavailable after local-seat wait")
    seat = sorted(seats, key=lambda row: row.get("createdAt", ""))[-1]
    seat_id = seat["seatId"]
    (proof / "03-seat.json").write_text(json.dumps({k: seat.get(k) for k in ("seatId", "agentKey", "roomId", "roomName", "xmtpAddress", "status")}, ensure_ascii=False, indent=2) + "\n")

    click_any("a", "打开房间")
    wait(lambda: js("location.pathname.startsWith('/rooms/')"), "owner room for seat sync")
    activate_tab(owner_tab)
    wait(lambda: js("Boolean(document.querySelector('button[aria-label=\\\"打开成员\\\"]'))"), "desktop members button", 20)
    if not js("Boolean(document.querySelector('.wb-inspector'))"):
        js("document.querySelector('button[aria-label=\\\"打开成员\\\"]').click()")
        wait(lambda: js("Boolean(document.querySelector('.wb-inspector'))"), "focus members inspector for seat sync", 20)
    emit("inspector-focus-entry", "opened the full members inspector intentionally; the desktop room itself stays collapsed by default")
    auth_token = js("localStorage.getItem('mapr-auth-token')") or ""
    deadline = time.monotonic() + 120
    added = False
    while time.monotonic() < deadline:
        seat_status, hub_seats = http_json(web + "/api/v1/rooms/" + room_id + "/seats", token=auth_token)
        current = next((row for row in (hub_seats or []) if row.get("seat_id") == seat_id), None)
        if seat_status == 200 and current and current.get("group_status") == "added" and (body_has("安静旁听") or body_has("积极发言")):
            added = True
            break
        time.sleep(1)
    if not added:
        raise RuntimeError("current seat did not reach a plain-language joined mode in member UI")
    emit("group", "visible unlocked owner browser added the helper seat to the encrypted group")
    shot("03-helper-seat.png")

    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\"输入消息\"]'))"), "composer for mention picker", 30)
    set_input('textarea[aria-label="输入消息"]', "@")
    wait(lambda: js("Boolean(document.querySelector('.wb-mentions[role=listbox]'))"), "mention picker", 15)
    picker = js("""(()=>{
const box=document.querySelector('.wb-mentions[role="listbox"]');
const groups=[...document.querySelectorAll('.wb-mentions [role="group"]')].map(group=>({label:group.getAttribute('aria-label'),options:[...group.querySelectorAll('button[role="option"]')].map((button)=>{const rect=button.getBoundingClientRect();return {text:button.textContent.trim(),height:rect.height,disabled:button.disabled,selected:button.getAttribute('aria-selected')==='true'}})}));
return {visible:Boolean(box),groups,activeDescendant:document.querySelector('textarea[aria-label=\"输入消息\"]')?.getAttribute('aria-activedescendant')||''};
})()""")
    assistant_options = [option for group in picker["groups"] if group["label"] == "助手" for option in group["options"]]
    all_options = [option for group in picker["groups"] for option in group["options"]]
    if not picker["visible"] or not assistant_options or any(row["height"] < 44 for row in all_options):
        raise RuntimeError("mention picker geometry or assistant group failed: " + json.dumps(picker, ensure_ascii=False))
    shot("03-mention-picker.png")
    initial_descendant = picker["activeDescendant"]
    # Real keyboard selection must reach the textarea: focus it first, because
    # set_input only writes the value and the composer dismisses the picker on blur.
    js("document.querySelector('textarea[aria-label=\"输入消息\"]').focus()")
    wait(lambda: js("document.activeElement === document.querySelector('textarea[aria-label=\"输入消息\"]')"), "composer focused for keyboard selection", 10)
    press_key("ArrowDown")
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.getAttribute('aria-activedescendant')") != initial_descendant, "keyboard mention selection moved", 10)
    press_key("Enter")
    wait(lambda: not js("Boolean(document.querySelector('.wb-mentions[role=listbox]'))"), "mention picker closed after Enter", 10)
    pill_state = js("""(()=>({
pill:[...document.querySelectorAll('.composer-pill__label')].map(x=>x.textContent.trim()),
textarea:document.querySelector('textarea[aria-label="输入消息"]')?.value||'',
removeCount:document.querySelectorAll('.composer-pill__remove').length
}))()""")
    if not pill_state["pill"] or not pill_state["pill"][0].startswith("给 ") or "全体" in pill_state["pill"][0] or pill_state["textarea"].startswith("@"):
        raise RuntimeError("keyboard mention selection did not become an assistant recipient pill: " + json.dumps(pill_state, ensure_ascii=False))
    wait(lambda: js("document.activeElement===document.querySelector('textarea[aria-label=\"输入消息\"]')"), "composer focused after recipient selection", 10)
    press_key("Backspace")
    wait(lambda: not js("Boolean(document.querySelector('.composer-pill'))"), "recipient pill removed with Backspace", 10)
    emit("mention-recipient-pill", "@ assistant picker exposed 44px minimum rows; ArrowDown plus Enter created a removable 给 assistant recipient pill instead of leaving raw mention text", optionCount=len(all_options), assistantCount=len(assistant_options), heights=[round(row["height"], 1) for row in all_options], pill=pill_state["pill"][0])
    set_input('textarea[aria-label="输入消息"]', "")

    set_input('textarea[aria-label="输入消息"]', "/")
    wait(lambda: js("Boolean(document.querySelector('.composer-command-menu[role=listbox]'))"), "slash action menu", 10)
    command_menu = js("""(()=>{
const menu=document.querySelector('.composer-command-menu[role=listbox]');
const rows=[...document.querySelectorAll('.composer-command-menu [role=option]')].map(row=>{const r=row.getBoundingClientRect();return {label:row.querySelector('strong')?.textContent.trim()||'',hint:row.querySelector('small')?.textContent.trim()||'',height:r.height,selected:row.getAttribute('aria-selected')==='true'}});
return {labels:rows.map(row=>row.label),rows,footer:menu?.querySelector('footer')?.textContent.trim()||''};
})()""")
    expected_actions = ["叫所有助手报进度", "打开核对清单", "传加密文件", "切到交办模式", "记为待办", "搜索聊天", "邀请成员或助手", "立即锁定"]
    if command_menu["labels"] != expected_actions or any(row["height"] < 43.5 for row in command_menu["rows"]):
        raise RuntimeError("plain-Chinese slash action menu failed: " + json.dumps(command_menu, ensure_ascii=False))
    shot("03-composer-slash-menu.png")
    emit("composer-slash-menu", "typing / opened the eight refined plain-Chinese everyday actions with keyboard help and 44px minimum rows", labels=command_menu["labels"], heights=[round(row["height"], 1) for row in command_menu["rows"]])
    set_input('textarea[aria-label="输入消息"]', "")
    wait(lambda: not js("Boolean(document.querySelector('.composer-command-menu'))"), "slash action menu closed after clearing", 10)

    js("document.querySelector('textarea[aria-label=\"输入消息\"]').focus()")
    wait(lambda: js("document.activeElement===document.querySelector('textarea[aria-label=\"输入消息\"]')"), "composer focused for Alt+M", 10)
    press_key("m", modifiers=1)
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.placeholder==='说清要助手做成什么样…'"), "Alt+M handoff mode", 10)
    handoff_state = js("""(()=>({
pressed:[...document.querySelectorAll('.composer-intent button')].map(b=>({text:b.textContent.trim(),pressed:b.getAttribute('aria-pressed')})),
sendLabel:document.querySelector('button.wb-send')?.getAttribute('aria-label')||'',
live:document.querySelector('.composer-sr-only')?.textContent||''
}))()""")
    if handoff_state["sendLabel"] != "交办" or "当前是交办方式" not in handoff_state["live"] or not any(row["text"] == "交办" and row["pressed"] == "true" for row in handoff_state["pressed"]):
        raise RuntimeError("Alt+M did not enter handoff mode: " + json.dumps(handoff_state, ensure_ascii=False))
    press_key("m", modifiers=1)
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.placeholder.includes('发消息')"), "Alt+M returned to chat mode", 10)
    emit("composer-alt-m-handoff", "Alt+M toggled the composer between 聊天 and 交办 and exposed the pressed state, live text, placeholder, and handoff send label")
    shot("03-composer2-pills-actions.png")

    conn = helper_dir / "seats" / seat_id / "state" / "mcp.json"
    wait(lambda: conn.exists(), "current seat mcp.json", 90)
    mode = oct(conn.stat().st_mode & 0o777)
    if mode != "0o600":
        raise RuntimeError("mcp.json permission is " + mode)
    connection = json.loads(conn.read_text())
    status_noauth, _ = http_json(connection["url"], "POST", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    if status_noauth != 401:
        raise RuntimeError("MCP without bearer did not return 401")
    emit("mcp-boundary", "per-seat MCP wrote 0600 loopback mcp.json and rejects missing bearer auth", file_mode=mode)

    browser_text = "parlor-helper-inbound-" + token_run
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=\\\"输入消息\\\"]'))"), "owner composer", 30)
    set_input('textarea[aria-label="输入消息"]', browser_text)
    time.sleep(1)
    # Encrypted drafts hydrate asynchronously; write once more immediately before sending.
    set_input('textarea[aria-label="输入消息"]', browser_text)
    wait(lambda: js("(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送'); return Boolean(b && !b.disabled)})()"), "enabled send button", 20)
    js("(()=>{[...document.querySelectorAll('button')].find(x=>x.getAttribute('aria-label')==='发送').click()})()")
    wait(lambda: body_has(browser_text), "browser XMTP echo", 60)
    time.sleep(4)

    mcp_out = proof / "03-mcp-probe.json"
    probe = None
    packed = ""
    last_probe_error = ""
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        mcp_out.unlink(missing_ok=True)
        try:
            run_mcp_probe(conn, mcp_out)
            probe = json.loads(mcp_out.read_text())
        except (subprocess.TimeoutExpired, RuntimeError, FileNotFoundError, json.JSONDecodeError) as error:
            last_probe_error = str(error)[-300:]
            time.sleep(5)
            continue
        packed = json.dumps(probe, ensure_ascii=False)
        if "parlor_wait" in probe["tools"] and "parlor_inbox" in probe["tools"] and browser_text in packed:
            break
        time.sleep(5)
    else:
        detail = "; last probe error: " + last_probe_error if last_probe_error else ""
        raise RuntimeError("MCP read/watch probe missing tools or browser message" + detail)
    emit("mcp-read-watch", "MCP listed capability-scoped tools and read the trust-framed browser message in watch mode", tools=probe["tools"])

    # Approve one exact send through the owner CLI, then prove the one-use approval boundary.
    send_text = "parlor-helper-outbound-" + token_run
    approve = subprocess.run(["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "mcp-approve-send",
                              "--dir", str(helper_dir), "--seat", seat_id, "--room", room_id, "--text", send_text, "--json"],
                             cwd=repo, text=True, capture_output=True, timeout=15)
    if approve.returncode != 0:
        raise RuntimeError("mcp-approve-send failed: " + (approve.stderr + approve.stdout)[-700:])
    approval = json.loads(approve.stdout.strip().splitlines()[-1])["approval"]
    mcp_send_out = proof / "03-mcp-send.json"
    run_mcp_probe(conn, mcp_send_out, approval, room_id, send_text)
    send_probe = json.loads(mcp_send_out.read_text())
    if not send_probe.get("unapproved", {}).get("isError") or send_probe.get("sent", {}).get("isError") or not send_probe.get("reuse", {}).get("isError"):
        raise RuntimeError("MCP send approval boundary failed")
    wait(lambda: body_has(send_text), "MCP-approved outbound browser echo", 40)
    emit("mcp-send", "unapproved/changed sends failed; exact one-use owner approval sent once and reuse failed")

    def local_mode(expected):
        status, rows = helper_api("/api/seats")
        return status == 200 and any(row.get("seatId") == seat_id and row.get("responseMode") == expected for row in (rows or []))

    click_button("积极发言")
    wait(lambda: local_mode("active"), "local active mode readback", 35)
    wait(lambda: js("Boolean([...document.querySelectorAll('.wb-seat-mode button')].find(b=>b.textContent.includes('积极发言') && b.getAttribute('aria-pressed')==='true'))"), "active mode pressed", 35)
    emit("mode-active", "member inspector switched the local assistant to 积极发言 and the helper readback matched")
    click_button("安静旁听")
    wait(lambda: local_mode("watch"), "local watch mode readback", 35)
    wait(lambda: js("Boolean([...document.querySelectorAll('.wb-seat-mode button')].find(b=>b.textContent.includes('安静旁听') && b.getAttribute('aria-pressed')==='true'))"), "watch mode pressed", 35)
    emit("mode-watch", "member inspector returned the local assistant to 安静旁听 and the helper readback matched")
    shot("03-helper-mode.png")
finally:
    if not os.environ.get("PARLOR_KEEP_HELPER"):
        for proc, fh in processes:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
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
