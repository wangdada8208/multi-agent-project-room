import base64
import json
import os
from pathlib import Path
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
token = os.environ.get("PARLOR_SOLO_TOKEN") or str(int(time.time()))
room_name = f"Wave6B Solo {token}"
password = "wave6b-test-passphrase"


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,700)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "02", "step": step, "path": js("location.pathname + location.search"), "result": result, **extra}, ensure_ascii=False), flush=True)


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        print(json.dumps({"feature": "02", "screenshot": name, "result": "unavailable", "reason": str(error)[:160]}, ensure_ascii=False), flush=True)


def click_button(text):
    exists = f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})))"
    wait(lambda: js(exists), f"button {text}")
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.includes({json.dumps(text)})).click()")


def click_exact_button(text, timeout=25):
    wait(lambda: js(f"Boolean([...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled))"), "exact button " + text, timeout)
    js(f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(text)} && !b.disabled).click()")


def click_selector(selector):
    exists = f"Boolean(document.querySelector({json.dumps(selector)}))"
    wait(lambda: js(exists), selector)
    js(f"document.querySelector({json.dumps(selector)}).click()")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value=== %s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), f"fill {selector}")


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def visible_button_finder(text):
    return "[...document.querySelectorAll('button')].find(button=>button.checkVisibility()&&!button.disabled&&button.getAttribute('aria-disabled')!=='true'&&button.textContent.includes(%s))" % json.dumps(text)


def button_has_visible_text(text):
    return js("Boolean(" + visible_button_finder(text) + ")")


def click_visible_button(text, timeout=25):
    wait(lambda: js("Boolean(" + visible_button_finder(text) + ")"), "visible button " + text, timeout)
    js("(()=>{const button=" + visible_button_finder(text) + "; if(button) button.click(); return Boolean(button)})()")




def relock_recovery_state():
    return js("""(()=>{const input=document.querySelector('#xmtp-unlock-password'); const mark=performance.getEntriesByName('mapr-unlock-stage:connecting').pop(); return Boolean(input && !input.disabled && mark && performance.now()-mark.startTime>1000)})()""")

def encryption_ready():
    return js("""(()=>{const label=document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')||''; const composer=Boolean(document.querySelector('textarea[aria-label=输入消息]')); return label.startsWith('已端到端加密') && composer || document.body.innerText.includes('端到端加密对话已就绪')})()""")


def stage_aware_recovery_label():
    # Wave 64C stage-specific retry labels must be probed before the generic
    # 重新尝试 prefix, because includes-matching makes the generic one match all three.
    if button_has_visible_text("重试开启"):
        return "重试开启"
    if button_has_visible_text("重试连接"):
        return "重试连接"
    if button_has_visible_text("重新尝试连接"):
        return "重新尝试连接"
    if button_has_visible_text("重新尝试同步"):
        return "重新尝试同步"
    return "重新尝试"


def complete_unlock_after_submit():
    first_outcome = wait(lambda: (
        "ready" if encryption_ready() else
        "recoverable" if button_has_visible_text("重试开启") or button_has_visible_text("重试连接") or body_has("这次连接没有及时完成") or body_has("这次连接没有完成") or body_has("这台浏览器处理口令超时") or body_has("这台浏览器没有打开房间锁") else
        "relock" if relock_recovery_state() else
        False
    ), "encryption first outcome", 75)
    used_recovery = False
    if first_outcome == "recoverable":
        recovery_label = stage_aware_recovery_label()
        click_visible_button(recovery_label)
        used_recovery = True
        emit("encryption-recovery", "the XMTP handoff exposed the designed timeout recovery; the driver clicked the visible recovery action exactly once", action=recovery_label)
    elif first_outcome == "relock":
        set_input("#xmtp-unlock-password", password)
        if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
            set_input("#xmtp-unlock-confirm", password)
        click_exact_button("保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁")
        used_recovery = True
        emit("encryption-relock-recovery", "the bounded interactive unlock returned to the password card; the driver re-entered the correct passphrase exactly once")
    elif first_outcome != "ready":
        raise RuntimeError("encryption did not become ready: " + js("document.body.innerText.slice(0,900)"))
    wait(lambda: encryption_ready() or body_has("端到端加密开启失败") or body_has("加密连接中断"), "encryption terminal state", 75)
    if not encryption_ready():
        raise RuntimeError("encryption did not become ready: " + js("document.body.innerText.slice(0,900)"))
    wait(lambda: js("Boolean(document.querySelector('textarea[aria-label=输入消息]'))"), "ready composer")
    return used_recovery


def evalp(expression):
    response = cdp("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in response:
        raise RuntimeError(str(response["exceptionDetails"])[:500])
    return response.get("result", {}).get("value")


def owner_api(path):
    expression = "fetch(%s,{headers:{Authorization:'Bearer '+localStorage.getItem('mapr-auth-token')}}).then(async r=>({status:r.status,body:await r.json().catch(()=>null)}))" % json.dumps(path)
    return evalp(expression)


def phone_viewport(enabled):
    if enabled:
        cdp("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    else:
        cdp("Emulation.clearDeviceMetricsOverride")


def measure_empty_home_mobile():
    return js(r"""(()=>{
const rgba=(color)=>{
 const parts=(color.match(/[0-9.]+/g)||[]).map(Number);
 if(color.startsWith('color(srgb')) return [(parts[0]||0)*255,(parts[1]||0)*255,(parts[2]||0)*255,parts.length>3?parts[3]:1];
 return [parts[0]??0,parts[1]??0,parts[2]??0,parts.length>3?parts[3]:1];
};
const channel=(value)=>{const scaled=value/255; return scaled<=0.04045?scaled/12.92:Math.pow((scaled+0.055)/1.055,2.4)};
const luminance=(color)=>0.2126*channel(color[0])+0.7152*channel(color[1])+0.0722*channel(color[2]);
const composite=(foreground,background)=>{
 const alpha=foreground[3]??1;
 if(alpha>=1) return foreground;
 return [foreground[0]*alpha+background[0]*(1-alpha),foreground[1]*alpha+background[1]*(1-alpha),foreground[2]*alpha+background[2]*(1-alpha),1];
};
const contrast=(foreground,background)=>{const first=luminance(foreground),second=luminance(background); return (Math.max(first,second)+0.05)/(Math.min(first,second)+0.05)};
const effectiveBackground=(element)=>{
 let background=rgba(getComputedStyle(document.body).backgroundColor);
 const chain=[];
 for(let node=element;node&&node!==document.documentElement;node=node.parentElement) chain.unshift(node);
 for(const item of chain){
  const color=rgba(getComputedStyle(item).backgroundColor);
  if((color[3]??1)>0) background=composite(color,background);
 }
 return background;
};
const controlRows=[...document.querySelectorAll('button,input,select,summary,a[href]')]
 .filter(el=>el.checkVisibility() && getComputedStyle(el).opacity !== '0')
 .map(el=>{
  const rect=el.getBoundingClientRect();
  const cls=String(el.className||'').replace(/\s+/g,'.');
  return {key:el.tagName.toLowerCase()+(cls?'.'+cls:''),text:(el.textContent||el.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim().slice(0,48),width:rect.width,height:rect.height,left:rect.left,right:rect.right,disabled:Boolean(el.disabled)};
 })
 .filter(row=>row.width>0&&row.height>0);
const steps=[...document.querySelectorAll('.wb-home-start__steps li,.wb-onb-progress__step')].map(step=>{
 const index=step.querySelector('.wb-home-start__index,.wb-onb-progress__index');
 if(!index) return {missing:true,label:(step.textContent||'').replace(/\s+/g,' ').trim()};
 const style=getComputedStyle(index);
 const background=effectiveBackground(index);
 const foreground=composite(rgba(style.color),background);
 return {
  missing:false,
  label:(step.textContent||'').replace(/\s+/g,' ').trim(),
  state:step.classList.contains('is-current')||step.classList.contains('wb-onb-progress__step--active')?'active':step.classList.contains('is-done')||step.classList.contains('wb-onb-progress__step--done')?'done':'inactive',
  color:style.color,
  background:`rgb(${background.slice(0,3).map(Math.round).join(' ')}`,
  ratio:contrast(foreground,background),
  visible:index.checkVisibility(),
 };
});
return {
 innerWidth,
 clientWidth:document.documentElement.clientWidth,
 documentScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth||document.body.scrollWidth>document.documentElement.clientWidth,
 controls:controlRows,
 smallControls:controlRows.filter(row=>row.height<43.5||row.width<43.5),
 steps,
};
})()""")


def measure_create_drawer_mobile():
    return js(r"""(()=>{
const drawer=document.querySelector('dialog.wb-create-drawer .lg-sheet-panel') || document.querySelector('dialog.wb-create-drawer');
if(!drawer) return {missing:true};
const measure=(el)=>{const rect=el?.getBoundingClientRect(); return rect?{x:rect.x,y:rect.y,width:rect.width,height:rect.height,bottom:rect.bottom,top:rect.top,visible:Boolean(el.checkVisibility())}:null};
const controls=[...drawer.querySelectorAll('button,input,select,summary')]
 .filter(el=>el.checkVisibility() && getComputedStyle(el).opacity !== '0')
 .map(el=>{
  const rect=el.getBoundingClientRect();
  const cls=String(el.className||'').replace(/\s+/g,'.');
  return {key:el.tagName.toLowerCase()+(cls?'.'+cls:''),text:(el.textContent||el.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim().slice(0,48),width:rect.width,height:rect.height,left:rect.left,right:rect.right,disabled:Boolean(el.disabled)};
 })
 .filter(row=>row.width>0&&row.height>0);
const footer=drawer.querySelector('.wb-create-drawer__foot');
const scroll=drawer.querySelector('.wb-create-drawer__scroll');
const submit=[...drawer.querySelectorAll('button')].find(el=>(el.textContent||'').includes('创建并进入'));
return {
 missing:false,
 innerWidth,
 clientWidth:document.documentElement.clientWidth,
 documentScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth||document.body.scrollWidth>document.documentElement.clientWidth,
 controls,
 smallControls:controls.filter(row=>row.height<43.5||row.width<43.5),
 drawerRect:measure(drawer),
 footer:{...measure(footer),position:footer?getComputedStyle(footer).position:''},
 scrollArea:{...measure(scroll),scrollHeight:scroll?.scrollHeight||0,clientHeight:scroll?.clientHeight||0},
 submit:{...measure(submit),text:submit?.textContent.trim()||''},
};
})()""")


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: body_has("房间"), "rooms page")
    # The first-run account normally shows the focused onboarding card. Existing accounts use the ordinary action.
    # Wait for the asynchronous rooms query before choosing; the header word 房间 renders first.
    wait(lambda: body_has("用模板开第一个房间") or body_has("新建加密房间") or body_has("新建房间"), "room creation entry", 20)
    if js("Boolean(document.querySelector('.wb-home-status'))"):
        raise RuntimeError("zero-room first-run home must not render the cross-room status strip")
    emit("home-zero-status", "zero-room first-run home did not render the cross-room status strip")
    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390"), "390px empty home viewport", 15)
        js("document.documentElement.dataset.theme='light'")
        time.sleep(0.15)
        home_light = measure_empty_home_mobile()
        js("document.documentElement.dataset.theme='dark'")
        time.sleep(0.15)
        home_dark = measure_empty_home_mobile()
        js("document.documentElement.dataset.theme='light'")
        time.sleep(0.15)
        step_rows = home_light["steps"] + home_dark["steps"]
        low_steps = [row for row in step_rows if row.get("missing") or not row.get("visible") or row.get("ratio", 0) < 4.5]
        inactive = [row for row in step_rows if row.get("state") == "inactive"]
        if home_light["horizontalOverflow"] or home_light["smallControls"] or len(home_light["steps"]) != 2 or not inactive or low_steps:
            raise RuntimeError("390px empty-home touch/contrast invariant failed: " + json.dumps({"light": home_light, "darkSteps": home_dark["steps"], "lowSteps": low_steps}, ensure_ascii=False)[:1800])
        shot("02-mobile-empty-home.png")
        (proof / "02-mobile-empty-home.json").write_text(json.dumps({"light": home_light, "darkSteps": home_dark["steps"]}, ensure_ascii=False, indent=2) + "\n")
        emit("wave29b-empty-home-touch-contrast", "390px empty home kept every visible interactive control at least 44px square and all onboarding step numbers at least 4.5:1 in light and dark", controlCount=len(home_light["controls"]), minStepContrast=min(row["ratio"] for row in step_rows), inactiveStepContrast=min(row["ratio"] for row in inactive))

        if body_has("新建加密房间"):
            click_button("新建加密房间")
        elif body_has("用模板开第一个房间"):
            click_button("用模板开第一个房间")
            emit("onboarding", "zero-room home focuses on one primary template action")
        else:
            click_button("新建房间")
        wait(lambda: js("Boolean(document.querySelector('#wb-create-room-name'))"), "create-room drawer")
        wait(lambda: js("Boolean([...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')))"), "blank-room template")
        wait(lambda: js("""(()=>{const d=document.querySelector('dialog.wb-create-drawer .lg-sheet-panel')||document.querySelector('dialog.wb-create-drawer'),f=document.querySelector('.wb-create-drawer__foot');if(!d||!f)return false;return Math.abs(f.getBoundingClientRect().bottom-d.getBoundingClientRect().bottom)<1.5})()"""), "create-room drawer sheet settle", 15)
        drawer_metrics = measure_create_drawer_mobile()
        footer = drawer_metrics["footer"]
        drawer_rect = drawer_metrics["drawerRect"]
        scroll_area = drawer_metrics["scrollArea"]
        submit = drawer_metrics["submit"]
        drawer_geometry_bad = (
            drawer_metrics.get("missing") or drawer_metrics["horizontalOverflow"] or drawer_metrics["smallControls"]
            or footer.get("position") != "sticky" or abs(footer.get("bottom", -999) - drawer_rect.get("bottom", 999)) > 1.5
            or abs(scroll_area.get("bottom", -999) - footer.get("top", 999)) > 1.5
            or not submit.get("visible") or submit.get("height", 0) < 43.5
        )
        (proof / "02-mobile-create-drawer-metrics.json").write_text(json.dumps(drawer_metrics, ensure_ascii=False, indent=2) + "\n")
        if drawer_geometry_bad:
            raise RuntimeError("390px create-room drawer touch/sticky-footer invariant failed: " + json.dumps(drawer_metrics, ensure_ascii=False)[:1800])
        shot("02-mobile-create-drawer.png")
        (proof / "02-mobile-create-drawer.json").write_text(json.dumps(drawer_metrics, ensure_ascii=False, indent=2) + "\n")
        emit("wave29b-create-drawer-mobile", "390px create-room drawer kept controls at least 44px square and the submit footer sticky at the drawer bottom with no horizontal overflow", controlCount=len(drawer_metrics["controls"]), submitHeight=submit["height"], footerPosition=footer["position"])

        js("[...document.querySelectorAll('.wb-tpl-opt')].find(b=>b.textContent.includes('空白房间')).click()")
        set_input("#wb-create-room-name", room_name)
        click_button("创建并进入")
        wait(lambda: js("location.pathname.startsWith('/rooms/')"), "room route")
    finally:
        phone_viewport(False)
    room_id = js("location.pathname.split('/').filter(Boolean)[1]")
    (proof / "02-room.json").write_text(json.dumps({"room_id": room_id, "room_name": room_name, "token": token}, ensure_ascii=False, indent=2) + "\n")
    emit("create", "blank room created from the browser and opened directly", room_id=room_id)

    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "in-room encryption unlock card", 20)
    if not body_has("刷新页面后需要重新输入口令。"):
        raise RuntimeError("memory-only unlock copy missing")
    if body_has("刷新页面时保持解锁") or body_has("本标签页内保持打开") or body_has("本次浏览器会话保持打开"):
        raise RuntimeError("stale persistent-unlock copy is still visible")
    if js("sessionStorage.getItem('mapr-xmtp-session-unlock') !== null || localStorage.getItem('mapr-xmtp-session-unlock') !== null"):
        raise RuntimeError("plaintext session key material is present in Web Storage before unlock")
    emit("unlock-copy", "the lock card honestly says refresh requires the passphrase again, with no persistent-unlock option or Web Storage key copy")
    creating_vault = js("Boolean(document.querySelector('#xmtp-unlock-confirm'))")
    effective_password = password if creating_vault else "wave6b-test-passphrase"
    set_input("#xmtp-unlock-password", effective_password)
    if creating_vault:
        set_input("#xmtp-unlock-confirm", effective_password)
    click_exact_button("保存并进入" if creating_vault else "解锁")
    used_recovery = complete_unlock_after_submit()
    emit("encryption", "first unlock kept the key in memory only; owner automatic group binding completed", usedRecovery=used_recovery)
    first_step = "1. 接入电脑端或云端助手，或直接发消息交代任务"
    second_step = "2. 需要协作时随时点右上角「邀请」拉同事入房"
    if not body_has(first_step) or not body_has(second_step):
        raise RuntimeError("unlocked empty room did not show the two plain-Chinese numbered next steps: " + js("document.body.innerText.slice(0,900)"))
    emit("empty-room-next-steps", "unlocked empty room displayed both plain-Chinese numbered next steps before any message was sent", steps=[first_step, second_step])
    shot("02-encryption-ready.png")

    wait(lambda: js("(()=>{const b=document.querySelector('button[aria-label=发送]'); return Boolean(b && b.disabled && b.dataset.state === 'empty')})()"), "empty send state before paste", 10)
    paste_token = "paste-" + token
    long_paste = ("这是一段用于验证粘贴竞态的长文本 " + paste_token + "\n") * 180
    try:
        cdp("Browser.grantPermissions", origin=web, permissions=["clipboardReadWrite", "clipboardSanitizedWrite"])
    except Exception:
        pass
    evalp("navigator.clipboard.writeText(" + json.dumps(long_paste) + ").then(()=>true)")
    js("document.querySelector('textarea[aria-label=输入消息]').focus()")
    press_key("v", modifiers=2)
    activation = evalp("""new Promise((resolve)=>{
const started=performance.now();
function check(){
 const input=document.querySelector('textarea[aria-label=输入消息]');
 const button=document.querySelector('button[aria-label=发送]');
 if(input && button && input.value.length>1000 && !button.disabled && button.dataset.state==='ready') {
   resolve({ms:performance.now()-started,length:input.value.length,state:button.dataset.state,disabled:button.disabled,height:input.getBoundingClientRect().height,overflowY:getComputedStyle(input).overflowY});
 } else if(performance.now()-started>1200) {
   resolve({ms:-1,length:input?.value.length||0,state:button?.dataset.state||'',disabled:button?.disabled});
 } else requestAnimationFrame(check);
}
check();
})""")
    if activation.get("ms", -1) < 0 or activation["ms"] > 500 or activation["length"] <= 1000:
        raise RuntimeError("real paste did not activate the send control promptly: " + json.dumps(activation, ensure_ascii=False))
    shot("02-paste-send-ready.png")
    emit("paste-send-ready", "real Ctrl+V paste of long text activated the send control within 500ms", activation=activation)
    set_input('textarea[aria-label=输入消息]', "")
    wait(lambda: js("(()=>{const b=document.querySelector('button[aria-label=发送]'); return Boolean(b && b.disabled && b.dataset.state === 'empty')})()"), "composer cleared after paste proof", 10)

    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390 && document.querySelectorAll('.wb-status__first-actions > *').length===2"), "390px empty-room primary actions", 20)
        action_metrics = js("""(()=>[...document.querySelectorAll('.wb-status__first-actions > *')].map((el)=>{const r=el.getBoundingClientRect(); return {text:el.textContent.trim(), width:r.width, height:r.height, left:r.left, right:r.right}}))()""")
        if len(action_metrics) != 2 or any(row["height"] < 44 or row["right"] > 390.5 or row["left"] < -0.5 for row in action_metrics):
            raise RuntimeError("390px empty-room primary action geometry failed: " + json.dumps(action_metrics))
        shot("02-mobile-empty-room.png")
        emit("mobile-empty", "390px empty room kept the two first actions visible with at least 44px touch height", actions=action_metrics)
    finally:
        phone_viewport(False)

    plain = f"parlor-solo-check-{token}"
    set_input('textarea[aria-label="输入消息"]', plain)
    click_selector('button[aria-label="发送"]')
    wait(lambda: body_has(plain), "plain XMTP echo", 30)
    emit("send", "plain synthetic message appeared in the room log after XMTP echo")

    continuation = plain + "-continued"
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared for continuation", 15)
    set_input('textarea[aria-label="输入消息"]', continuation)
    click_selector('button[aria-label="发送"]')
    wait(lambda: body_has(continuation), "continuation XMTP echo", 30)
    grouping = js("""(()=>{const rows=[...document.querySelectorAll('article.wb-message')]; const mine=rows.filter(x=>x.textContent.includes('parlor-solo-check-')).slice(-2); return {count:mine.length,continued:mine[1]?.classList.contains('wb-message--continued')===true,firstHead:Boolean(mine[0]?.querySelector('.wb-message__content > header')),secondHead:Boolean(mine[1]?.querySelector('.wb-message__content > header')),secondCompactTime:Boolean(mine[1]?.querySelector('.wb-message__cont-time'))}})()""")
    if grouping["count"] != 2 or not grouping["continued"] or grouping["secondHead"] or not grouping["secondCompactTime"]:
        raise RuntimeError("consecutive-message grouping failed: " + json.dumps(grouping))
    emit("grouping", "two same-sender messages within five minutes rendered as one continued group", dom=grouping)

    code_text = "```bash\necho safe-code-" + token + "\n```"
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared for code", 15)
    set_input('textarea[aria-label="输入消息"]', code_text)
    click_selector('button[aria-label="发送"]')
    wait(lambda: js("(document.body?.innerText||'').includes('echo safe-code-')"), "code block echo", 30)
    code_state = js("""(()=>({blocks:document.querySelectorAll('.wb-code').length,copyButtons:[...document.querySelectorAll('.wb-code-copy')].length,rawScripts:document.querySelectorAll('.wb-code script').length}))()""")
    if code_state["blocks"] < 1 or code_state["copyButtons"] < 1 or code_state["rawScripts"]:
        raise RuntimeError("safe code block render failed: " + json.dumps(code_state))
    js("(()=>{const el=[...document.querySelectorAll('.wb-code-copy')].at(-1); el.scrollIntoView({block:'center',behavior:'instant'}); return true})()")

    def copy_target_rect():
        return js("(()=>{const el=[...document.querySelectorAll('.wb-code-copy')].at(-1); if(!el) return null; const r=el.getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height/2,top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width,height:r.height}})()")

    copy_rect = copy_target_rect()
    stable_frames = 0
    for _attempt in range(40):
        time.sleep(0.1)
        next_rect = copy_target_rect()
        if copy_rect and next_rect and max(abs(next_rect["x"] - copy_rect["x"]), abs(next_rect["y"] - copy_rect["y"])) <= 0.5:
            stable_frames += 1
        else:
            stable_frames = 0
        copy_rect = next_rect
        if copy_rect and stable_frames >= 2:
            break
    if not copy_rect or stable_frames < 2 or copy_rect["width"] < 1 or copy_rect["height"] < 1:
        raise RuntimeError("code copy target never became spatially stable: " + json.dumps(copy_rect))
    hit_target = js("(()=>{const el=document.elementFromPoint(%f,%f); return {tag:el?.tagName||'',cls:String(el?.className||''),insideCopy:Boolean(el?.closest?.('.wb-code-copy'))}})()" % (copy_rect["x"], copy_rect["y"]))
    if not hit_target["insideCopy"]:
        raise RuntimeError("code copy target is obscured at the measured pointer position: " + json.dumps({"rect": copy_rect, "hit": hit_target}, ensure_ascii=False))
    js("(()=>{const el=[...document.querySelectorAll('.wb-code-copy')].at(-1); el.focus(); return document.activeElement===el})()")
    wait(lambda: js("document.activeElement===[...document.querySelectorAll('.wb-code-copy')].at(-1)"), "code copy focus", 5)
    press_key("Enter")
    wait(lambda: js("Boolean([...document.querySelectorAll('.wb-code-copy')].at(-1)?.classList.contains('wb-code-copy--copied'))"), "code copy feedback", 10)
    emit("codeblock", "fenced code rendered inside a safe code block and its copy control showed copied feedback", dom=code_state)
    shot("02-codeblock.png")

    markdown = f"**bold-{token}** [safe](https://example.com) [bad](javascript:alert(1)) <img src=x onerror=alert(1)>"
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared after first send", 15)
    set_input('textarea[aria-label="输入消息"]', markdown)
    wait(lambda: js("!document.querySelector('button[aria-label=\"发送\"]')?.disabled"), "markdown send enabled", 10)
    click_selector('button[aria-label="发送"]')
    wait(lambda: js(f"document.body.innerText.includes('bold-{token}')"), "markdown echo", 30)
    markdown_state = js("""(()=>({
 bold:Boolean([...document.querySelectorAll('strong')].find(x=>x.textContent.includes('bold-'))),
 safeLinks:[...document.querySelectorAll('a')].filter(a=>a.href==='https://example.com/').length,
 javascriptLinks:[...document.querySelectorAll('a')].filter(a=>a.href.startsWith('javascript:')).length,
 images:document.querySelectorAll('img[src="x"]').length,
 scripts:document.querySelectorAll('script[onerror]').length
}))()""")
    if not markdown_state["bold"] or markdown_state["safeLinks"] < 1 or markdown_state["javascriptLinks"] or markdown_state["images"]:
        raise RuntimeError("safe markdown invariant failed: " + json.dumps(markdown_state))
    emit("markdown", "safe Markdown rendered; javascript link and raw HTML remained inert", dom=markdown_state)
    shot("02-markdown.png")

    rich_heading = "发布核对-" + token
    rich = "\n".join([
        "# " + rich_heading,
        "> 引用：上线前先确认房主批准。",
        "> 第二行引用保持成块。",
        "",
        "| 检查项目 | 详细说明 | 负责人 |",
        "| --- | :---: | ---: |",
        "| 表格渲染 | 这是一段足够长的中文说明，用来证明窄屏不会把页面撑破。 | 房主 |",
        "| 链接样式 | 第二段足够长的中文说明继续制造真实表格宽度。 | 助手 |",
        "",
        "安全链接：[完整文档](https://example.com/docs)；危险链接：[脚本](javascript:alert(1))。",
    ])
    wait(lambda: js("document.querySelector('textarea[aria-label=\"输入消息\"]')?.value === ''"), "composer cleared for rich markdown", 15)
    set_input('textarea[aria-label="输入消息"]', rich)
    time.sleep(0.5)
    set_input('textarea[aria-label="输入消息"]', rich)
    wait(lambda: js("!document.querySelector('button[aria-label=\"发送\"]')?.disabled"), "rich markdown send enabled", 10)
    click_selector('button[aria-label="发送"]')
    wait(lambda: body_has(rich_heading), "rich markdown echo", 30)
    rich_selector = json.dumps(rich_heading)
    rich_state = js("""(()=>{
const marker=%s;
const md=[...document.querySelectorAll('.wb-markdown')].find(x=>x.textContent.includes(marker));
if(!md) return {missing:true};
const links=[...md.querySelectorAll('a')];
return {
 missing:false,
 heading:Boolean(md.querySelector('h2.wb-markdown__heading--1')),
 quote:Boolean(md.querySelector('blockquote')),
 table:Boolean(md.querySelector('.wb-table-scroll table')),
 safeLink:links.filter(a=>a.href==='https://example.com/docs').length,
 externalAttrs:links.filter(a=>a.href==='https://example.com/docs').every(a=>a.target==='_blank'&&a.rel.includes('noopener')),
 javascriptLinks:links.filter(a=>a.href.startsWith('javascript:')).length,
 rawMarkers:md.textContent.includes('| 检查项目 |')||md.textContent.includes('> 引用')
}})()""" % rich_selector)
    if rich_state.get("missing") or not rich_state["heading"] or not rich_state["quote"] or not rich_state["table"] or rich_state["safeLink"] < 1 or not rich_state["externalAttrs"] or rich_state["javascriptLinks"] or rich_state["rawMarkers"]:
        raise RuntimeError("rich markdown render failed: " + json.dumps(rich_state))
    emit("rich-markdown", "real XMTP Markdown rendered as heading, blockquote, table, and safe external link without raw table or quote markers", dom=rich_state)
    shot("02-rich-markdown.png")

    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390"), "390px rich markdown viewport", 15)
        table_state = js("""(()=>{
const marker=%s;
const md=[...document.querySelectorAll('.wb-markdown')].find(x=>x.textContent.includes(marker));
const wrapper=md?.querySelector('.wb-table-scroll');
const table=wrapper?.querySelector('table');
if(!md||!wrapper||!table) return {missing:true};
const width=wrapper.scrollWidth-wrapper.clientWidth;
wrapper.scrollLeft=Math.min(96,width);
return {
 missing:false,
 innerWidth,
 docScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 wrapperClientWidth:wrapper.clientWidth,
 wrapperScrollWidth:wrapper.scrollWidth,
 tableWidth:table.getBoundingClientRect().width,
 scrollLeft:wrapper.scrollLeft,
 pageScroller:document.scrollingElement?.scrollWidth
}})()""" % rich_selector)
        if table_state.get("missing") or table_state["docScrollWidth"] > 390 or table_state["bodyScrollWidth"] > 390 or table_state["wrapperScrollWidth"] <= table_state["wrapperClientWidth"] + 8 or table_state["scrollLeft"] <= 0:
            raise RuntimeError("390px rich-table containment failed: " + json.dumps(table_state))
        shot("02-mobile-rich-markdown.png")
        emit("mobile-rich-markdown", "390px table scrolled inside its own container while the page itself had no horizontal overflow", dom=table_state)

        dock_metrics = js(r"""(()=>{
const rect=(el)=>{if(!el) return null; const r=el.getBoundingClientRect(); return {top:r.top,right:r.right,bottom:r.bottom,left:r.left,width:r.width,height:r.height,visible:Boolean(el.checkVisibility())}};
const overlap=(a,b)=>a&&b?Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top))*Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left)):0;
const dock=rect(document.querySelector('.wb-room-dock'));
const composer=rect(document.querySelector('.wb-composer-wrap'));
const input=rect(document.querySelector('.wb-composer__input'));
const send=rect(document.querySelector('.wb-send'));
const deck=rect(document.querySelector('.wb-mobile-command-deck'));
const tabs=rect(document.querySelector('.app-mobile-tabs'));
return {
 innerWidth,
 innerHeight,
 documentScrollWidth:document.documentElement.scrollWidth,
 bodyScrollWidth:document.body.scrollWidth,
 horizontalOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth||document.body.scrollWidth>document.documentElement.clientWidth,
 dock,composer,input,send,deck,tabs,
 bottomTabsVisible:Boolean(tabs?.visible),
 deckComposerOverlap:overlap(deck,composer),
 composerTabsOverlap:overlap(composer,tabs),
 dockTabsOverlap:overlap(dock,tabs),
 composerOffscreen:!composer||composer.left<-0.5||composer.right>innerWidth+0.5||composer.bottom>innerHeight+0.5,
 inputTooSmall:!input||input.height<40.5,
 sendTooSmall:!send||send.width<43.5||send.height<43.5,
};
})()""")
        if (dock_metrics["horizontalOverflow"] or dock_metrics["deckComposerOverlap"] or dock_metrics["composerTabsOverlap"]
                or dock_metrics["dockTabsOverlap"] or dock_metrics["composerOffscreen"] or dock_metrics["inputTooSmall"] or dock_metrics["sendTooSmall"]):
            raise RuntimeError("390px room composer/navigation overlap invariant failed: " + json.dumps(dock_metrics, ensure_ascii=False)[:1800])
        (proof / "02-mobile-room-composer-390.json").write_text(json.dumps(dock_metrics, ensure_ascii=False, indent=2) + "\n")
        emit("wave75c-mobile-composer-zero-overlap", "390px room kept the composer fully on screen with zero overlap against the mobile command deck or any visible bottom navigation", bottomTabsVisible=dock_metrics["bottomTabsVisible"], composerBottom=dock_metrics["composer"]["bottom"], deckComposerOverlap=dock_metrics["deckComposerOverlap"])

        click_selector('button[aria-label="更多房间操作"]')
        wait(lambda: js("Boolean(document.querySelector('dialog[open].wb-inspector-dialog'))"), "390px room peek sheet", 15)
        js("[...document.querySelectorAll('dialog[open].wb-inspector-dialog .wb-peek-manage button')].find(b=>b.textContent.trim()==='成员')?.click()")
        wait(lambda: js("document.querySelector('dialog[open].wb-inspector-dialog .ui-drawer__header h2')?.textContent.trim()==='房间信息'"), "390px room-info sheet", 15)
        sheet_state = js("""(()=>{
const dialog=document.querySelector('dialog[open].wb-inspector-dialog');
return {
 title:dialog?.querySelector('.ui-drawer__header h2')?.textContent.trim()||'',
 visibleInspectorTerm:document.body.innerText.includes('房间检查器'),
 ariaInspectorTerm:[...document.querySelectorAll('[aria-label]')].some(el=>(el.getAttribute('aria-label')||'').includes('房间检查器'))
}})()""")
        if sheet_state["title"] != "房间信息" or sheet_state["visibleInspectorTerm"] or sheet_state["ariaInspectorTerm"]:
            raise RuntimeError("390px room sheet terminology failed: " + json.dumps(sheet_state, ensure_ascii=False))
        shot("02-mobile-room-info.png")
        emit("mobile-room-info", "390px room sheet title is 房间信息 and no visible or accessibility label says 房间检查器", dom=sheet_state)
        click_selector('dialog[open].wb-inspector-dialog button[aria-label="关闭"]')
        wait(lambda: not js("Boolean(document.querySelector('dialog[open].wb-inspector-dialog'))"), "room-info sheet closed", 10)
    finally:
        phone_viewport(False)

    history = owner_api(f"/api/v1/rooms/{room_id}/messages")
    search = owner_api(f"/api/v1/rooms/{room_id}/messages/search?q=xmtp-boundary-probe")
    history_body = history.get("body") or {}
    search_body = search.get("body") or {}
    if history.get("status") != 200 or history_body.get("messages") != []:
        raise RuntimeError("Hub history did not stay empty for the XMTP room: " + json.dumps(history)[:500])
    if search.get("status") != 200 or search_body.get("reason") != "body_not_on_hub" or search_body.get("total") != 0 or search_body.get("results") != []:
        raise RuntimeError("Hub search did not fail closed for the XMTP room: " + json.dumps(search)[:500])
    emit("hub-api-boundary", "authenticated Hub history returned zero messages and Hub search returned body_not_on_hub for encrypted content", history_status=history.get("status"), search_status=search.get("status"))

    goto_url(web + "/home")
    wait_for_load()
    goto_url(web + "/rooms/" + room_id)
    wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))"), "memory-only lock card after reload", 45)
    if encryption_ready() or body_has(plain):
        raise RuntimeError("unlocked key or plaintext survived a full page reload")
    if js("sessionStorage.getItem('mapr-xmtp-session-unlock') !== null || localStorage.getItem('mapr-xmtp-session-unlock') !== null"):
        raise RuntimeError("plaintext session key material is present in Web Storage after reload")
    set_input("#xmtp-unlock-password", password)
    click_exact_button("解锁")
    used_recovery = complete_unlock_after_submit()
    wait(lambda: body_has(plain), "restored XMTP history after passphrase re-entry", 45)
    emit("memory-lock-reload", "full reload required the passphrase again, kept key material out of Web Storage, and still restored authorized XMTP history", usedRecovery=used_recovery)

    phone_viewport(True)
    try:
        wait(lambda: js("innerWidth===390"), "390px room viewport", 20)
        click_selector('button[aria-label="本机搜索加密消息"]')
        wait(lambda: js("getComputedStyle(document.querySelector('.search-bar')).flexDirection==='column'"), "390px two-row search layout", 15)
        search_layout = js("""(()=>{const rows=[...document.querySelectorAll('.search-bar__primary,.search-bar__controls')].map((el)=>{const r=el.getBoundingClientRect();return {width:r.width,left:r.left,right:r.right}}); return {rows,primaryFirst:document.querySelector('.search-bar').firstElementChild?.className||''}})()""")
        if len(search_layout["rows"]) != 2 or any(row["right"] > 390.5 or row["left"] < -0.5 for row in search_layout["rows"]):
            raise RuntimeError("390px search rows overflowed: " + json.dumps(search_layout))
        set_input('input[aria-label="搜索消息"]', plain)
        click_button("搜索")
        wait(lambda: body_has("找到 1 条结果") or body_has("找到"), "encrypted search result", 15)
        coverage_copy = js("document.querySelector('.search-coverage')?.textContent.trim()||''")
        if "搜索这间房间已加载的" not in coverage_copy or "条消息" not in coverage_copy:
            raise RuntimeError("local encrypted-search coverage copy missing: " + coverage_copy)
        click_selector(".search-result")
        wait(lambda: js("Boolean(document.querySelector('.wb-search-hit'))"), "search jump highlight", 10)
        emit("search", "390px two-row local encrypted search found the message, disclosed local-only scope, and jumped with a visible highlight", layout=search_layout)
        shot("02-mobile-search.png")
    finally:
        phone_viewport(False)
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
