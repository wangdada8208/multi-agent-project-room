#!/usr/bin/env bash
set -euo pipefail

run=${1:?Usage: drive-auth.sh RUN}
scripts=.cursor/skills/verify-parlor/scripts
export PARLOR_RUN="$run"
"$scripts/stack.py" doctor "$run" > "$run/evidence/doctor-before-01.json"
"$scripts/stack.py" browser "$run" <<'PY' | tee "$run/evidence/01-auth-trace.jsonl"
import base64
import json
import os
from pathlib import Path
import secrets
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
username = "parlor_verify_" + secrets.token_hex(4)
display_name = "Parlor Verify"
password = secrets.token_urlsafe(20)
(proof / "01-auth-user.json").write_text(json.dumps({"username": username}, ensure_ascii=False) + "\n")


def wait(check, description):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    raise RuntimeError(f"Missing {description} at {js('location.pathname')}")


def ax():
    return cdp("Accessibility.getFullAXTree")["nodes"]


def node(role, name):
    return next((item for item in ax() if item.get("backendDOMNodeId")
                 and item["role"]["value"] == role and item.get("name", {}).get("value") == name), None)


def node_prefix(role, prefix):
    return next((item for item in ax() if item.get("backendDOMNodeId")
                 and item["role"]["value"] == role
                 and item.get("name", {}).get("value", "").startswith(prefix)), None)


def click(role, name):
    element = wait(lambda: node(role, name), f"{role} {name}")
    dom_id = element["backendDOMNodeId"]
    cdp("DOM.scrollIntoViewIfNeeded", backendNodeId=dom_id)
    quad = cdp("DOM.getBoxModel", backendNodeId=dom_id)["model"]["content"]
    click_at_xy(sum(quad[::2]) / 4, sum(quad[1::2]) / 4)


def fill(element_id, value):
    selector = json.dumps(f"#{element_id}")
    wait(lambda: js(f"Boolean(document.querySelector({selector}))"), element_id)
    js(f"document.querySelector({selector}).focus()")
    press_key("a", modifiers=2)
    cdp("Input.insertText", text=value)


def click_submit():
    wait(lambda: js("Boolean(document.querySelector('form button[type=submit]'))"), "auth submit button")
    js("document.querySelector('form button[type=submit]').click()")


def at(path):
    wait(lambda: js("location.pathname + location.search") == path, path)


def response(path, status):
    entry = wait(lambda: js(f"""performance.getEntriesByName({json.dumps(web + path)})
        .filter(e => e.responseStatus === {status}).length"""), f"{path} HTTP {status}")
    assert entry


def wasm_metrics():
    entries = js("""performance.getEntriesByType('resource')
        .filter(e => e.name.includes('.wasm'))
        .map(e => ({name: e.name, transferSize: e.transferSize || 0, encodedBodySize: e.encodedBodySize || 0}))""") or []
    return {"requests": len(entries),
            "transferBytes": sum(entry["transferSize"] for entry in entries),
            "encodedBodyBytes": sum(entry["encodedBodySize"] for entry in entries),
            "entries": entries}


def require_no_first_screen_wasm(step):
    metrics = wasm_metrics()
    (proof / f"01-{step}-wasm.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")
    if metrics["requests"] != 0 or metrics["transferBytes"] != 0:
        raise RuntimeError(f"{step} transferred first-screen WASM bytes: " + json.dumps(metrics, ensure_ascii=False))
    print(json.dumps({"feature": "01", "step": f"{step}-zero-wasm",
                      "result": "0 WASM requests and 0 transferred WASM bytes before entering a room",
                      "metrics": metrics}, ensure_ascii=False), flush=True)


def capture(step, action, result, http=None):
    roles = {"heading", "link", "button", "DisclosureTriangle", "alert", "textbox"}
    names = [{"role": item["role"]["value"], "name": item.get("name", {}).get("value", "")}
             for item in ax() if item["role"]["value"] in roles and not item["ignored"]]
    (proof / f"01-{step}.aria.json").write_text(json.dumps(names, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"feature": "01", "step": step, "action": action,
                      "path": js("location.pathname + location.search"),
                      "result": result, **({"http": http} if http else {})},
                     ensure_ascii=False), flush=True)


tab = new_tab(web)
try:
    activate_tab(tab)
    wait_for_load()
    # A repaired verification iteration may reuse the same Chromium profile after
    # a partial earlier attempt. The auth journey itself owns a signed-out start.
    js("localStorage.clear(); sessionStorage.clear()")
    goto_url(web)
    wait_for_load()
    for area in ("nav[aria-label='主导航']", "header", ".lp-final"):
        wait_for_load()
        selector = json.dumps(f"{area} a[href='/login?mode=register'], {area} a[href='/login?next=%2Fhome'], {area} button.lp-nav__primary, {area} .lp-cta .ui-button--primary, {area} > .lp-wrap .ui-button--primary")
        wait(lambda: js(f"Boolean(document.querySelector({selector}))"), f"{area} 进入房间")
        if area.startswith("nav"):
            capture("landing", "Open /", "Parlor landing and entry links rendered")
        # Scope duplicate accessible names to the navigation, hero or closing CTA.
        js(f"document.querySelector({selector}).focus()")
        press_key("Enter")
        at("/login?mode=register")
        wait(lambda: node("heading", "创建账户"), "registration heading")
        print(json.dumps({"feature": "01", "action": f"Activate 开始使用 in {area}",
                          "result": "/login?mode=register"}, ensure_ascii=False), flush=True)
        goto_url(web)
    require_no_first_screen_wasm("landing")
    click("link", "登录")
    at("/login")
    require_no_first_screen_wasm("login")
    print(json.dumps({"feature": "01", "action": "Activate 登录 in main navigation",
                      "result": "/login"}, ensure_ascii=False), flush=True)
    goto_url(f"{web}/login?mode=register")
    wait(lambda: node("heading", "创建账户"), "direct registration heading")
    print(json.dumps({"feature": "01", "action": "Open /login?mode=register",
                      "result": "Registration form rendered"}, ensure_ascii=False), flush=True)
    goto_url(f"{web}/home")
    at("/login?next=%2Fhome")
    wait(lambda: node("heading", "登录 Parlor"), "login heading")
    capture("gate", "Open /home while signed out", "Login preserves the requested return path")

    cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    try:
        wait(lambda: js("innerWidth===390 && Boolean(document.querySelector('#auth-identifier'))"), "390px username login viewport")
        mobile_login = js(r"""(()=>{
const measure=(selector)=>{const el=document.querySelector(selector); if(!el) return {missing:true}; const r=el.getBoundingClientRect(); return {missing:false,width:r.width,height:r.height,left:r.left,right:r.right};};
return {
 identifier:measure('#auth-identifier'),
 password:measure('#auth-password'),
 toggle:measure('.wb-auth-password__toggle'),
 submit:measure('form button[type=submit]'),
 innerWidth,
 documentScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth||document.body.scrollWidth>document.documentElement.clientWidth,
};
})()""")
        short = [name for name in ("identifier", "password", "submit") if mobile_login[name].get("missing") or mobile_login[name]["height"] < 43.5 or mobile_login[name]["right"] > 390.5 or mobile_login[name]["left"] < -0.5]
        toggle = mobile_login["toggle"]
        if short or mobile_login["horizontalOverflow"] or toggle.get("missing") or toggle["width"] < 44 or toggle["height"] < 43.5:
            raise RuntimeError("390px login touch geometry failed: " + json.dumps({"metrics": mobile_login, "short": short}, ensure_ascii=False))
        (proof / "01-mobile-login-390.json").write_text(json.dumps(mobile_login, ensure_ascii=False, indent=2) + "\n")
        try:
            shot = cdp("Page.captureScreenshot", format="png", _response_timeout=5)
            (proof / "01-mobile-login-390.png").write_bytes(base64.b64decode(shot["data"]))
        except (RuntimeError, TimeoutError) as error:
            print(json.dumps({"feature": "01", "screenshot": "01-mobile-login-390.png", "result": "unavailable", "reason": str(error)[:120]}, ensure_ascii=False), flush=True)
        print(json.dumps({"feature": "01", "step": "mobile-login-touch-390", "result": "390px login inputs, submit, and password toggle measured at least 44px without horizontal overflow", "metrics": mobile_login}, ensure_ascii=False), flush=True)
    finally:
        cdp("Emulation.clearDeviceMetricsOverride")

    click("button", "注册账号")
    fill("auth-username", username)
    fill("auth-user-display-name", display_name)
    fill("auth-user-password", password)
    click("button", "创建账户并继续")
    at("/home")
    wait(lambda: node_prefix("heading", "房间"), "rooms heading after registration")
    response("/api/v1/auth/register", 200)
    response("/api/v1/home-summary", 200)
    capture("registered", "Submit username registration", "Signed in and viewing rooms",
            {"POST /api/v1/auth/register": 200, "GET /api/v1/home-summary": 200})

    wait(lambda: js("Boolean(document.querySelector('.app-account.lg-menu > button'))"), "Glisse account menu")
    js("document.querySelector('.app-account.lg-menu > button').click()")
    wait(lambda: js("Boolean(document.querySelector('.lg-menu-card[data-phase=\"open\"]'))"), "Glisse account menu open")
    wait(lambda: js("Boolean([...document.querySelectorAll('.lg-menu-card .lg-menu-item')].find(b=>b.textContent.includes('退出登录')))"), "logout menu item")
    js("[...document.querySelectorAll('.lg-menu-card .lg-menu-item')].find(b=>b.textContent.includes('退出登录')).click()")
    at("/login?next=%2Fhome")
    wait(lambda: node("heading", "登录 Parlor"), "login heading after logout")
    capture("logout", "Select account menu > 退出登录", "Protected page returned to login")

    fill("auth-identifier", username)
    fill("auth-password", "Incorrect-" + password)
    click_submit()
    wait(lambda: js(
         "[...document.querySelectorAll('[role=alert]')].some(el=>el.textContent.includes('账号或密码错误，请检查后重试'))"),
         "wrong password alert")
    response("/api/v1/auth/login", 401)
    capture("rejected", "Submit an incorrect password", "Login page shows authentication error",
            {"POST /api/v1/auth/login": 401})

    fill("auth-password", password)
    click_submit()
    at("/home")
    wait(lambda: node_prefix("heading", "房间"), "rooms heading after login")
    response("/api/v1/auth/login", 200)
    capture("login", "Submit the registered password", "Returned to rooms",
            {"POST /api/v1/auth/login": 200})
    goto_url(f"{web}/home")
    wait_for_load()
    at("/home")
    wait(lambda: node_prefix("heading", "房间"), "rooms heading after reload")
    response("/api/v1/home-summary", 200)
    capture("reload", "Reload the rooms page", "Session survives reload and rooms still load",
            {"GET /api/v1/home-summary": 200})
    try:
        shot = cdp("Page.captureScreenshot", format="png", _response_timeout=5)
        (proof / "01-rooms.png").write_bytes(base64.b64decode(shot["data"]))
    except (RuntimeError, TimeoutError) as error:
        print(json.dumps({"feature": "01", "screenshot": "unavailable", "reason": str(error)}), flush=True)
finally:
    close_tab(tab)
PY

pg_bin=${PARLOR_PG_BIN:-$(pg_config --bindir)}
username=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["username"])' "$run/evidence/01-auth-user.json")
"$pg_bin/psql" -X -At -v ON_ERROR_STOP=1 -h "$run/runtime" -p 5432 -U parlor -d postgres \
  -c "SELECT username, user_type, (last_seen_at IS NOT NULL) FROM users WHERE username = '$username';" \
  | tee "$run/evidence/01-auth-db.txt"
test "$(cat "$run/evidence/01-auth-db.txt")" = "$username|human|t"
