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
 const glass=el.matches('.lg-glass')?el:(el.querySelector(':scope > .lg-glass')||el.querySelector(':scope > .wb-glass-bg')||el.querySelector(':scope > .app-rail__glass'));
 const glassStyle=glass?getComputedStyle(glass):null;
 return {selector,background:style.backgroundColor,glassBackground:glassStyle?.backgroundColor||'',bodyBackground:getComputedStyle(document.body).backgroundColor,color:style.color,display:style.display,visibility:style.visibility,width:rect.width,height:rect.height};
})})()""" % json.dumps(selectors))


def color_parts(value):
    parts = [float(part) for part in __import__("re").findall(r"[0-9.]+", value or "")]
    if len(parts) < 3:
        return None
    return parts[0], parts[1], parts[2], parts[3] if len(parts) > 3 else 1.0


def visibly_dark(value):
    color = color_parts(value)
    return bool(color and color[3] > 0 and max(color[:3]) < 96)


def transparent(value):
    color = color_parts(value)
    return bool(color and color[3] == 0)


def require_dark(expected, label):
    rows = surface_metrics(list(expected))
    problems = []
    for row in rows:
        selector = row["selector"]
        if row.get("missing"):
            problems.append({"selector": selector, "problem": "missing"})
        else:
            background = row.get("background", "")
            exact = background == expected[selector]
            glisse_surface = visibly_dark(background) or (transparent(background) and (
                visibly_dark(row.get("glassBackground", ""))
                or visibly_dark(row.get("bodyBackground", ""))
            ))
            if not exact and not glisse_surface:
                problems.append({"selector": selector, "problem": "background", "actual": background, "expected": expected[selector], "glass": row.get("glassBackground")})
        if row.get("background") == "rgb(255, 255, 255)" or row.get("glassBackground") == "rgb(255, 255, 255)":
            problems.append({"selector": selector, "problem": "white-island"})
    if problems:
        raise RuntimeError(label + " dark-surface check failed: " + json.dumps({"problems": problems, "rows": rows}, ensure_ascii=False))
    return rows


def low_visible(rows):
    return [row for row in rows if row.get("visible") and row.get("ratio", 0) < 4.5]


def weak_contrast_summary(result):
    rows = result.get("footerWeak", []) + result.get("templateWeak", [])
    visible = [row for row in rows if row.get("visible")]
    return rows, visible, low_visible(rows)


def tablet_viewport(enabled):
    if enabled:
        cdp("Emulation.setDeviceMetricsOverride", width=768, height=1024, deviceScaleFactor=1, mobile=True)
    else:
        cdp("Emulation.clearDeviceMetricsOverride")


def landing_viewport(width, height, mobile=False, scale=1):
    cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=mobile)


LANDING_MEASURE_JS = r"""(() => {
const rgba = (color) => {
  const parts = (color.match(/[0-9.]+/g) || []).map(Number);
  if (color.startsWith('color(srgb')) return [(parts[0] || 0) * 255, (parts[1] || 0) * 255, (parts[2] || 0) * 255, parts.length > 3 ? parts[3] : 1];
  return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0, parts.length > 3 ? parts[3] : 1];
};
const channel = (value) => {
  const scaled = value / 255;
  return scaled <= 0.04045 ? scaled / 12.92 : Math.pow((scaled + 0.055) / 1.055, 2.4);
};
const luminance = (color) => 0.2126 * channel(color[0]) + 0.7152 * channel(color[1]) + 0.0722 * channel(color[2]);
const composite = (foreground, background) => {
  const alpha = foreground[3] ?? 1;
  if (alpha >= 1) return foreground;
  return [
    foreground[0] * alpha + background[0] * (1 - alpha),
    foreground[1] * alpha + background[1] * (1 - alpha),
    foreground[2] * alpha + background[2] * (1 - alpha),
    1,
  ];
};
const contrast = (foreground, background) => {
  const first = luminance(foreground);
  const second = luminance(background);
  return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
};
const landing = document.querySelector('.lp');
if (!landing) return {missing:true};
const pageBg = rgba(getComputedStyle(landing).backgroundColor);
const buttons = [...document.querySelectorAll('.lp-nav__primary, .lp-cta .ui-button--primary, .lp-final .ui-button--primary')]
  .filter((element) => element.checkVisibility())
  .map((element) => {
    const style = getComputedStyle(element);
    const background = composite(rgba(style.backgroundColor), pageBg);
    const foreground = composite(rgba(style.color), background);
    return {
      kind: element.matches('.lp-cta .ui-button--primary') ? 'hero' : element.matches('.lp-nav__primary') ? 'nav' : 'final',
      text: element.textContent.replace(/\s+/g, ' ').trim(),
      ratio: contrast(foreground, background),
      color: style.color,
      background: style.backgroundColor,
    };
  });
const effectiveBackground = (element) => {
  let background = pageBg;
  const chain = [];
  for (let node = element; node && node !== document.documentElement; node = node.parentElement) chain.unshift(node);
  for (const item of chain) {
    const color = rgba(getComputedStyle(item).backgroundColor);
    if ((color[3] ?? 1) > 0) background = composite(color, background);
  }
  return background;
};
const mentions = [...document.querySelectorAll('.lp-mention')]
  .map((element) => {
    const style = getComputedStyle(element);
    const background = effectiveBackground(element);
    const foreground = composite(rgba(style.color), background);
    return {
      text: element.textContent.replace(/\s+/g, ' ').trim(),
      ratio: contrast(foreground, background),
      color: style.color,
      background: `rgb(${background.slice(0, 3).map(Math.round).join(' ')}`,
      fontWeight: style.fontWeight,
      visible: element.checkVisibility(),
    };
  });
const roomCaptions = [...document.querySelectorAll('.lp-product-rooms .lp-room-row span')]
  .map((element) => {
    const style = getComputedStyle(element);
    const background = effectiveBackground(element);
    const foreground = composite(rgba(style.color), background);
    return {
      text: element.textContent.replace(/\s+/g, ' ').trim(),
      ratio: contrast(foreground, background),
      color: style.color,
      background: `rgb(${background.slice(0, 3).map(Math.round).join(' ')}`,
      visible: element.checkVisibility(),
    };
  });
const weakRows = (selector, kind) => [...document.querySelectorAll(selector)]
  .map((element) => {
    const style = getComputedStyle(element);
    const background = effectiveBackground(element);
    const foreground = composite(rgba(style.color), background);
    return {
      kind,
      text: element.textContent.replace(/\s+/g, ' ').trim().slice(0, 70),
      ratio: contrast(foreground, background),
      color: style.color,
      background: `rgb(${background.slice(0, 3).map(Math.round).join(' ')}`,
      visible: element.checkVisibility(),
    };
  });
const footerWeak = weakRows('.lp-foot span, .lp-foot a', 'footer');
const templateWeak = weakRows('.lp-templates__head p, .lp-template-row__copy small, .lp-template-row__meta, .lp-template-detail p, .lp-template-detail ol', 'template');
const visibleText=document.body?.innerText||'';
const engineeringPattern=/XMTP|MCP|Webhook|Hub API|scope|0x[0-9a-fA-F]{8,}|vault|API Key|\bdiff\b|\bpayload\b|\btoken\b|WASM|智能体|智能助手/iu;
const roleCards=[...document.querySelectorAll('.lp-role-card')].map((element)=>({
  title:element.querySelector('h3')?.textContent.replace(/\s+/g,' ').trim()||'',
  text:element.innerText.replace(/\s+/g,' ').trim(),
  visible:element.checkVisibility(),
}));
return {
  missing:false,
  theme:document.documentElement.dataset.theme||'',
  background:getComputedStyle(landing).backgroundColor,
  pageLuminance:luminance(pageBg),
  scrollWidth:document.documentElement.scrollWidth,
  bodyScrollWidth:document.body.scrollWidth,
  clientWidth:document.documentElement.clientWidth,
  innerWidth,
  buttons,
  mentions,
  roomCaptions,
  footerWeak,
  templateWeak,
  rolesKicker:document.querySelector('.lp-roles .lp-section-head h2')?.textContent.replace(/\s+/g,' ').trim()||'',
  roleCards,
  visibleEngineering:(visibleText.match(engineeringPattern)||[]).slice(0,20),
  diffCount:((document.body?.textContent||'').match(/\bdiff\b/gi)||[]).length,
};
})()"""


# Wave 140A constitution v2 tokens (frontend/src/styles/tokens.css):
# dark --bg-canvas #09090B, --bg-window (rail) #000000, --bg-surface #111113.
dark_canvas = "rgb(9, 9, 11)"
dark_rail = "rgb(0, 0, 0)"
dark_surface = "rgb(17, 17, 19)"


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


tab = new_tab(web + "/")
try:
    activate_tab(tab)
    wait_for_load()
    js("localStorage.removeItem('mapr-theme')")
    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
    landing_viewport(1440, 900, False, 1)
    goto_url(web + "/")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.lp-hero-stage'))"), "light landing at 1440px", 20)
    light_landing = js(LANDING_MEASURE_JS)
    light_captions = light_landing.get("roomCaptions", [])
    low_captions = [row for row in light_captions if row["ratio"] < 4.5 or not row["visible"]]
    weak_rows, visible_weak, low_weak = weak_contrast_summary(light_landing)
    light_roles = light_landing.get("roleCards", [])
    visible_light_roles = [row for row in light_roles if row.get("visible")]
    engineering_hits = light_landing.get("visibleEngineering", [])
    if light_landing.get("missing") or light_landing["background"] != "rgb(251, 251, 250)" or light_landing.get("diffCount") != 0 or not light_captions or low_captions or not visible_weak or low_weak or light_landing.get("rolesKicker") != "先给助手一张岗位名片。" or len(visible_light_roles) != 4 or engineering_hits:
        raise RuntimeError("light landing plain-language/sidebar/weak-text contrast failed: " + json.dumps({"result": light_landing, "lowCaptions": low_captions, "lowWeak": low_weak, "engineeringHits": engineering_hits}, ensure_ascii=False)[:1800])
    shot("07-light-landing.png")
    (proof / "07-light-landing.json").write_text(json.dumps({"background": light_landing["background"], "diffCount": light_landing["diffCount"], "roomCaptions": light_captions, "weakText": weak_rows, "rolesKicker": light_landing["rolesKicker"], "roleCards": light_roles, "visibleEngineering": engineering_hits}, ensure_ascii=False, indent=2) + "\n")
    emit("light-landing-wave26c", "light landing contained zero engineering word diff and every visible room-sidebar caption measured at least 4.5:1 contrast", diffCount=light_landing["diffCount"], captionCount=len(light_captions), minCaptionContrast=min(row["ratio"] for row in light_captions))
    emit("landing-role-cards-wave37b", "landing showed the 先分工，再进房 section with four visible job cards and zero visible engineering jargon", roleCount=len(visible_light_roles), titles=[row["title"] for row in visible_light_roles], engineeringHits=len(engineering_hits))
    emit("landing-weak-text-contrast", "landing footer and template weak text measured at least 4.5:1 contrast", theme="light", viewport=1440, weakCount=len(visible_weak), minWeakContrast=min(row["ratio"] for row in visible_weak), footerCount=len([row for row in visible_weak if row["kind"] == "footer"]), templateCount=len([row for row in visible_weak if row["kind"] == "template"]))

    cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
    landing_results = []
    for width, height, mobile, scale, shot_name in (
        (1440, 900, False, 1, "07-dark-landing-1440.png"),
        (390, 844, True, 2, "07-dark-landing-390.png"),
    ):
        landing_viewport(width, height, mobile, scale)
        goto_url(web + "/")
        wait_for_load()
        wait(lambda: js("Boolean(document.querySelector('.lp-hero-stage'))"), f"dark landing at {width}px", 20)
        result = js(LANDING_MEASURE_JS)
        hero = next((row for row in result.get("buttons", []) if row["kind"] == "hero"), None)
        low_contrast = [row for row in result.get("buttons", []) if row["ratio"] < 4.5]
        mentions = result.get("mentions", [])
        claude_mention = next((row for row in mentions if row["text"] == "@Claude Code"), None)
        low_mentions = [row for row in mentions if row["ratio"] < 4.5 or not row["visible"]]
        weak_rows, visible_weak, low_weak = weak_contrast_summary(result)
        if result.get("missing") or result["theme"] != "dark" or result["background"] != "rgb(9, 9, 11)" or result["pageLuminance"] >= 0.25 or not hero or low_contrast or not claude_mention or low_mentions or not visible_weak or low_weak or result["scrollWidth"] > result["clientWidth"] or result["innerWidth"] != width:
            raise RuntimeError(f"{width}px dark landing failed: " + json.dumps({"result": result, "hero": hero, "lowContrast": low_contrast, "claudeMention": claude_mention, "lowMentions": low_mentions, "lowWeak": low_weak}, ensure_ascii=False)[:1800])
        shot(shot_name)
        landing_results.append({"width": width, "background": result["background"], "heroContrast": round(hero["ratio"], 2), "primaryCount": len(result["buttons"]), "mentionContrast": round(claude_mention["ratio"], 2), "mentionCount": len(mentions), "minWeakContrast": round(min(row["ratio"] for row in visible_weak), 2), "scrollWidth": result["scrollWidth"], "clientWidth": result["clientWidth"]})
        emit("dark-landing", "real Chromium dark landing had a dark canvas, WCAG AA primary CTA and mention-chip contrast, and no horizontal overflow", viewport=width, background=result["background"], heroContrast=hero["ratio"], primaryCount=len(result["buttons"]), mentionContrast=claude_mention["ratio"], mentionCount=len(mentions), scrollWidth=result["scrollWidth"])
        emit("landing-weak-text-contrast", "landing footer and template weak text measured at least 4.5:1 contrast", theme="dark", viewport=width, weakCount=len(visible_weak), minWeakContrast=min(row["ratio"] for row in visible_weak), footerCount=len([row for row in visible_weak if row["kind"] == "footer"]), templateCount=len([row for row in visible_weak if row["kind"] == "template"]))
    cdp("Emulation.clearDeviceMetricsOverride")
    (proof / "07-dark-landing.json").write_text(json.dumps(landing_results, ensure_ascii=False, indent=2) + "\n")

    landing_viewport(1280, 900, False, 1)
    goto_url(web + "/home")
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.app-rail'))"), "desktop shell", 20)
    rail_create_hit = js("""(()=>{
const el=document.querySelector('.app-rail__rooms h2 a[aria-label="新建房间"]');
if(!el) return {missing:true};
const rect=el.getBoundingClientRect();
return {missing:false,width:rect.width,height:rect.height,visible:el.checkVisibility(),innerWidth};
})()""")
    if rail_create_hit.get("missing") or not rail_create_hit["visible"] or rail_create_hit["width"] < 39.5 or rail_create_hit["height"] < 39.5 or rail_create_hit["innerWidth"] < 768:
        raise RuntimeError("desktop rail create-room hit floor failed: " + json.dumps(rail_create_hit, ensure_ascii=False))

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
        missing = {"首页", "等你处理", "助手"} - labels
        short = [row for row in tablet["links"] if row["height"] < 44]
        invisible = [row for row in tablet["links"] if not row["visible"]]
        if abs(tablet["railWidth"] - 184) > 1 or not tablet["railVisible"] or missing or short or invisible:
            raise RuntimeError("768px tablet navigation failed: " + json.dumps({"missing": sorted(missing), "short": short, "invisible": invisible, "metrics": tablet}, ensure_ascii=False))
        shot("07-tablet-home.png")
        emit("tablet-navigation", "768x1024 tablet viewport kept a 184px rail, visible Chinese labels, and navigation rows at least 44px high", metrics=tablet)
    finally:
        tablet_viewport(False)

    landing_viewport(1280, 900, False, 1)
    js("localStorage.setItem('mapr-theme','dark')")
    reload_and_wait()
    wait(lambda: js("document.documentElement.dataset.theme==='dark' && Boolean(document.querySelector('.wb-room-card'))"), "dark themed room list", 20)
    home_rows = require_dark({
        ".app-shell": dark_canvas,
        ".app-rail": dark_rail,
        ".app-shell__main": dark_canvas,
        ".wb-room-card": dark_surface,
    }, "home")
    shot("07-dark-home.png")
    emit("dark-home", "dark theme kept visibly dark surfaces on the shell, rail, main canvas, and room cards", surfaces=home_rows)

    goto_url(web + "/rooms/" + room_id + "?panel=members")
    wait_for_load()
    wait(lambda: js("document.documentElement.dataset.theme==='dark' && Boolean(document.querySelector('.wb-room'))"), "dark themed room", 25)
    room_expected = {
        ".app-shell": dark_canvas,
        ".app-rail": dark_rail,
        ".wb-room": dark_surface,
        ".wb-room-head": dark_surface,
        ".wb-chat": dark_surface,
    }
    wait(lambda: js("Boolean(document.querySelector('.wb-inspector'))"), "intentionally opened focus inspector for dark-surface measurement", 20)
    room_topbar_hits = js("""(()=>{
const rows=[...document.querySelectorAll('.wb-room-head__actions .ui-icon-button, .wb-room-head__actions .wb-head-members')]
 .filter(el=>el.checkVisibility())
 .map(el=>{const rect=el.getBoundingClientRect(); return {label:el.getAttribute('aria-label')||el.textContent.trim(),width:rect.width,height:rect.height}});
return {innerWidth,rows,small:rows.filter(row=>row.width<39.5||row.height<39.5)};
})()""")
    if room_topbar_hits["innerWidth"] < 768 or len(room_topbar_hits["rows"]) < 3 or room_topbar_hits["small"]:
        raise RuntimeError("desktop room topbar hit floor failed: " + json.dumps(room_topbar_hits, ensure_ascii=False))
    (proof / "07-desktop-hit-floor.json").write_text(json.dumps({"railCreate": rail_create_hit, "roomTopbar": room_topbar_hits}, ensure_ascii=False, indent=2) + "\n")
    emit("desktop-hit-floor-wave36c", "desktop rail create-room button and visible room topbar icons measured at least 40px square", railCreate={"width": rail_create_hit["width"], "height": rail_create_hit["height"]}, roomControlCount=len(room_topbar_hits["rows"]), roomMinWidth=min(row["width"] for row in room_topbar_hits["rows"]), roomMinHeight=min(row["height"] for row in room_topbar_hits["rows"]))
    room_expected[".wb-inspector"] = dark_canvas
    room_rows = require_dark(room_expected, "room")
    shot("07-dark-room.png")
    emit("dark-room", "dark theme kept visibly dark surfaces in the room canvas, header, chat, rail, and inspector", surfaces=room_rows)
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
