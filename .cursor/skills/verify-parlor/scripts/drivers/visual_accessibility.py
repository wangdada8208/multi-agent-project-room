import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
room_id = json.loads((proof / "02-room.json").read_text())["room_id"]


def wait(check, description, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.25)
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,650)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "07", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def surface_metrics(selectors):
    return js("""(()=>{
const selectors=%s;
return selectors.map(selector=>{
 const el=document.querySelector(selector);
 if(!el) return {selector,missing:true};
 const style=getComputedStyle(el);
 const rect=el.getBoundingClientRect();
 return {selector,background:style.backgroundColor,color:style.color,display:style.display,visibility:style.visibility,width:rect.width,height:rect.height};
})})()""" % json.dumps(selectors))


def require_dark(expected, label):
    rows = surface_metrics(list(expected))
    problems = []
    for row in rows:
        selector = row["selector"]
        if row.get("missing"):
            problems.append({"selector": selector, "problem": "missing"})
        elif row.get("background") != expected[selector]:
            problems.append({"selector": selector, "problem": "background", "actual": row.get("background"), "expected": expected[selector]})
        if row.get("background") == "rgb(255, 255, 255)":
            problems.append({"selector": selector, "problem": "white-island"})
    if problems:
        raise RuntimeError(label + " dark-surface check failed: " + json.dumps({"problems": problems, "rows": rows}, ensure_ascii=False))
    return rows


def tablet_viewport(enabled):
    if enabled:
        cdp("Emulation.setDeviceMetricsOverride", width=768, height=1024, deviceScaleFactor=1, mobile=True)
    else:
        cdp("Emulation.clearDeviceMetricsOverride")


dark_canvas = "rgb(15, 15, 14)"
dark_rail = "rgb(19, 19, 18)"
dark_surface = "rgb(23, 23, 22)"

tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.app-rail'))"), "desktop shell", 20)

    tablet_viewport(True)
    try:
        wait(lambda: js("innerWidth===768 && Boolean(document.querySelector('.app-rail'))"), "768px tablet shell", 15)
        tablet = js("""(()=>{
const rail=document.querySelector('.app-rail');
const railRect=rail.getBoundingClientRect();
const links=[...document.querySelectorAll('.app-rail__nav a')].map(link=>{
 const rect=link.getBoundingClientRect();
 const style=getComputedStyle(link);
 const label=link.querySelector('span')?.textContent.trim()||link.textContent.trim();
 return {label,height:rect.height,width:rect.width,visible:style.display!=='none'&&style.visibility!=='hidden'&&rect.width>0&&rect.height>0,fontSize:style.fontSize};
});
return {innerWidth,railWidth:railRect.width,railVisible:railRect.width>0&&getComputedStyle(rail).display!=='none',links};
})()""")
        labels = {row["label"] for row in tablet["links"]}
        missing = {"房间", "待审批", "接入助手"} - labels
        short = [row for row in tablet["links"] if row["height"] < 44]
        invisible = [row for row in tablet["links"] if not row["visible"]]
        if abs(tablet["railWidth"] - 184) > 1 or not tablet["railVisible"] or missing or short or invisible:
            raise RuntimeError("768px tablet navigation failed: " + json.dumps({"missing": sorted(missing), "short": short, "invisible": invisible, "metrics": tablet}, ensure_ascii=False))
        shot("07-tablet-home.png")
        emit("tablet-navigation", "768x1024 tablet viewport kept a 184px rail, visible Chinese labels, and navigation rows at least 44px high", metrics=tablet)
    finally:
        tablet_viewport(False)

    js("localStorage.setItem('mapr-theme','dark')")
    cdp("Page.reload", ignoreCache=True)
    wait_for_load()
    wait(lambda: js("document.documentElement.dataset.theme==='dark' && Boolean(document.querySelector('.wb-room-card'))"), "dark themed room list", 20)
    home_rows = require_dark({
        ".app-shell": dark_canvas,
        ".app-rail": dark_rail,
        ".app-shell__main": dark_canvas,
        ".wb-room-card": dark_surface,
    }, "home")
    shot("07-dark-home.png")
    emit("dark-home", "dark theme used Wave 13B semantic dark surfaces on the shell, rail, main canvas, and room cards", surfaces=home_rows)

    goto_url(web + "/rooms/" + room_id)
    wait_for_load()
    wait(lambda: js("document.documentElement.dataset.theme==='dark' && Boolean(document.querySelector('.wb-room'))"), "dark themed room", 25)
    room_expected = {
        ".app-shell": dark_canvas,
        ".app-rail": dark_rail,
        ".wb-room": dark_surface,
        ".wb-room-head": dark_surface,
        ".wb-chat": dark_surface,
    }
    if js("Boolean(document.querySelector('.wb-inspector'))"):
        room_expected[".wb-inspector"] = dark_canvas
    room_rows = require_dark(room_expected, "room")
    shot("07-dark-room.png")
    emit("dark-room", "dark theme used Wave 13B semantic dark surfaces in the room canvas, header, chat, rail, and inspector", surfaces=room_rows)
finally:
    try:
        tablet_viewport(False)
    except Exception:
        pass
    try:
        js("localStorage.removeItem('mapr-theme')")
    except Exception:
        pass
    try:
        close_tab(tab)
    except Exception:
        pass
