
import base64
import json
import os
from pathlib import Path
import subprocess
import signal
import time

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
runtime = Path(os.environ["PARLOR_RUN"]) / "runtime"
repo = Path.cwd()
password = "wave6b-test-passphrase"
token = str(int(time.time()))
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
    raise RuntimeError(f"Missing {description}: {js('document.body.innerText.slice(0,650)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "03", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def set_input(selector, value):
    expr = """(()=>{const el=document.querySelector(%s); if(!el) return false;
const proto=el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto,'value').set.call(el,%s);
el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
return el.value===%s})()""" % (json.dumps(selector), json.dumps(value), json.dumps(value))
    wait(lambda: js(expr), "fill " + selector)


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def start(cmd, logname, extra_env=None):
    fh = (proof / logname).open("w")
    env = {**os.environ, **(extra_env or {})}
    proc = subprocess.Popen(cmd, cwd=repo, env=env, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    processes.append((proc, fh))
    return proc


def log_text(name):
    try:
        return (proof / name).read_text(errors="replace")
    except FileNotFoundError:
        return ""


def wait_log(name, text, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if text in log_text(name):
            return
        time.sleep(0.5)
    raise RuntimeError(f"missing {text} in {name}: " + log_text(name)[-800:])


def loop_state(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


helper_runtime = json.loads((proof / "03-helper-runtime.json").read_text())
helper_dir = Path(helper_runtime["helper_dir"])
current_room = json.loads((proof / "02-room.json").read_text())["room_id"]
helper_rows = []
for seat_file in sorted(helper_dir.glob("seats/*/seat.json")):
    try:
        row = json.loads(seat_file.read_text())
        if row.get("roomId") == current_room:
            helper_rows.append(row)
    except Exception:
        pass
if not helper_rows:
    raise RuntimeError("loop-guard verification requires a feature 03 helper seat in the current feature 02 room")
helper_seat = helper_rows[-1]
room_id = helper_seat["roomId"]
seat_id = helper_seat["seatId"]
cloud_states = []
for seat_file in runtime.glob("cloud-approve*/seat.json"):
    try:
        data = json.loads(seat_file.read_text())
        if data.get("room_id") == room_id:
            cloud_states.append(seat_file.parent)
    except Exception:
        pass
if not cloud_states:
    raise RuntimeError("loop-guard verification requires a saved cloud seat in the helper room")
cloud_state = cloud_states[0]
loop_file = helper_dir / "seats" / seat_id / "state" / "loop.json"

try:
    helper_pid = int(helper_runtime.get("pid") or 0)
    if helper_pid:
        try:
            cmdline = Path(f"/proc/{helper_pid}/cmdline").read_bytes()
            if str(helper_dir).encode() in cmdline:
                os.kill(helper_pid, signal.SIGTERM)
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        os.kill(helper_pid, 0)
                    except OSError:
                        break
                    time.sleep(0.2)
        except OSError:
            pass
    start(["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "up",
           "--hub", web, "--dir", str(helper_dir), "--no-browser", "--cap", "mcp,watch,send", "--mode", "watch"], "03-guard-helper.log", {"MAPR_XMTP_ENV": "dev"})
    wait_log("03-guard-helper.log", "listening on http://127.0.0.1:8790/", 35)
    start(["node", "--experimental-strip-types", "workers/xmtp-member/src/cli.ts", "bridge",
           "--state-dir", str(cloud_state), "--name", "Grok Bot", "--env", "dev", "--poll-ms", "1000", "--wait", "180"], "03-guard-cloud.log")
    wait_log("03-guard-cloud.log", "已进群", 90)
    emit("resume", "existing helper and cloud seats resumed through their normal CLI paths in the same encrypted room")

    tab = new_tab(web + "/rooms/" + room_id)
    try:
        activate_tab(tab)
        wait_for_load()
        wait(lambda: js("Boolean(document.querySelector('#xmtp-unlock-password'))") or js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner unlock or ready state", 45)
        if js("Boolean(document.querySelector('#xmtp-unlock-password'))"):
            set_input("#xmtp-unlock-password", password)
            if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))"):
                set_input("#xmtp-unlock-confirm", password)
            label = "保存并进入" if js("Boolean(document.querySelector('#xmtp-unlock-confirm'))") else "解锁"
            wait(lambda: js(f"Boolean([...document.querySelectorAll('form button[type=submit]')].find(b=>b.textContent.trim()==={json.dumps(label)}))"), "unlock submit button", 15)
            js(f"[...document.querySelectorAll('form button[type=submit]')].find(b=>b.textContent.trim()==={json.dumps(label)}).click()")
        wait(lambda: js("document.querySelector('.wb-encryption__badge')?.getAttribute('aria-label')?.startsWith('已端到端加密')===true || (document.body?.innerText||'').includes('端到端加密对话已就绪')"), "owner encrypted room ready", 60)

        prefix = "parlor-guard-" + token + "-"
        outbox = cloud_state / "mailbox" / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)

        def send_browser_message(text):
            set_input('textarea[aria-label="输入消息"]', text)
            time.sleep(1)
            set_input('textarea[aria-label="输入消息"]', text)
            js("document.querySelector('button[aria-label=\\\"发送\\\"]').click()")

        turns_before_probe = loop_state(loop_file).get("turnsSeen", 0)
        probe_deadline = time.monotonic() + 60
        probe_index = 0
        while loop_state(loop_file).get("turnsSeen", 0) <= turns_before_probe and time.monotonic() < probe_deadline:
            (outbox / f"guard-probe-{probe_index}.txt").write_text(prefix + "probe-" + str(probe_index), encoding="utf-8")
            probe_index += 1
            time.sleep(2)
        if loop_state(loop_file).get("turnsSeen", 0) <= turns_before_probe:
            raise RuntimeError("restarted helper did not ingest a live cloud probe")

        warmup_reset = prefix + "warmup-reset"
        turns_before_reset = loop_state(loop_file).get("turnsSeen", 0)
        send_browser_message(warmup_reset)
        wait(lambda: body_has(warmup_reset), "warmup human reset message", 40)
        wait(lambda: loop_state(loop_file).get("turnsSeen", 0) > turns_before_reset and loop_state(loop_file).get("agentChain") == 0,
             "warmup human reset observed by helper", 45)

        turns_before_guard = loop_state(loop_file).get("turnsSeen", 0)
        for index in range(6):
            (outbox / f"guard-{index}.txt").write_text(prefix + str(index), encoding="utf-8")
            wait(lambda: body_has(prefix + str(index)), f"cloud message {index + 1} of 6", 90)
            wait(lambda: loop_state(loop_file).get("turnsSeen", 0) > turns_before_guard + index,
                 f"helper ingested cloud message {index + 1} of 6", 45)
        wait(lambda: loop_state(loop_file).get("agentChain") >= 6, "six-turn local loop state", 45)
        state = loop_state(loop_file)
        wait(lambda: body_has("已自动暂停发言") or body_has("已自动暂停发言"), "visible loop guard notice", 35)
        emit("guard-visible", "six consecutive cloud assistant turns paused the local assistant and the room showed the guard notice", state={"agentChain": state.get("agentChain"), "guardLimit": 6})
        shot("03-loop-guard.png")

        human_text = "parlor-guard-human-reset-" + token
        send_browser_message(human_text)
        wait(lambda: body_has(human_text), "human reset message", 40)
        wait(lambda: loop_state(loop_file).get("agentChain") == 0, "loop guard reset state", 45)
        wait(lambda: not body_has("已自动暂停发言"), "loop guard notice cleared", 35)
        emit("guard-reset", "one human browser message reset the six-turn guard and cleared the room notice")
    finally:
        try:
            close_tab(tab)
        except Exception:
            pass
finally:
    for proc, fh in processes:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
        except Exception:
            pass
        try:
            fh.close()
        except Exception:
            pass
