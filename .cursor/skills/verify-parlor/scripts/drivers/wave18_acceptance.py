import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import urllib.error
import urllib.request

web = os.environ["PARLOR_WEB_URL"]
proof = Path(os.environ["PARLOR_RUN"]) / "evidence"
runtime = Path(os.environ["PARLOR_RUN"]) / "runtime"
room_id = json.loads((proof / "02-room.json").read_text())["room_id"]
seat_id = json.loads((proof / "03-seat.json").read_text())["seatId"]
helper_dir = Path(json.loads((proof / "03-helper-runtime.json").read_text())["helper_dir"])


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
    raise RuntimeError(f"Missing {description} at {js('location.pathname + location.search')}: {js('document.body.innerText.slice(0,700)')}")


def emit(step, result, **extra):
    print(json.dumps({"feature": "08", "step": step, "result": result, **extra}, ensure_ascii=False), flush=True)


def shot(name):
    try:
        data = cdp("Page.captureScreenshot", format="png", _response_timeout=5)["data"]
        (proof / name).write_bytes(base64.b64decode(data))
    except Exception as error:
        emit("screenshot", "unavailable", file=name, reason=str(error)[:120])


def body_has(text):
    return js(f"(document.body?.innerText||'').includes({json.dumps(text)})")


def http_json(url, method="GET", body=None, token=None):
    req = urllib.request.Request(url, method=method)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, data=data, timeout=10) as response:
            raw = response.read()
            return response.status, json.loads(raw or b"null"), raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raw = error.read()
        text = raw.decode("utf-8", "replace")
        try:
            payload = json.loads(raw or b"null")
        except Exception:
            payload = None
        return error.code, payload, text


tab = new_tab(web + "/home")
try:
    activate_tab(tab)
    wait_for_load()
    wait(lambda: js("Boolean(document.querySelector('.wb-room-card'))"), "cross-room home room cards", 30)
    home_overview = js(f"""(()=>({{
headerCopy:document.querySelector('.wb-rooms-head__copy p')?.textContent.trim()||'',
cards:[...document.querySelectorAll('.wb-room-card')].map(card=>({{
text:card.innerText,
href:card.querySelector('a.wb-room-card__row')?.getAttribute('href')||'',
status:card.querySelector('.wb-room-card__status')?.textContent.trim()||'',
avatars:card.querySelectorAll('.ui-avatar').length,
encrypted:Boolean(card.querySelector('[aria-label="已端到端加密"]')),
isTarget:Boolean(card.querySelector('a.wb-room-card__row')?.getAttribute('href')?.includes({json.dumps(room_id)}))
}})),
legacyStrip:Boolean(document.querySelector('.wb-home-status'))
}}))()""")
    target_card = next((card for card in home_overview["cards"] if card["isTarget"]), None)
    # Home card pills come from HOME_STATUS_LABELS (plainStatus.ts): decide 等你拍板,
    # review 刚刚完成, working 正在干活, idle 空闲待命 (sr-only). Keep the legacy
    # 空闲/干活中/等你验收 tokens accepted so a card rendered off either label set
    # still counts as a plain status instead of a leak.
    valid_statuses = {"等你拍板", "等你验收", "刚刚完成", "正在干活", "干活中", "空闲待命", "空闲", ""}
    if (not home_overview["cards"] or not target_card or not target_card["href"].startswith("/rooms/")
            or not target_card["encrypted"] or target_card["avatars"] < 2
            or any(card["status"] not in valid_statuses for card in home_overview["cards"])
            or (("等你处理" not in home_overview["headerCopy"]) and ("目前没有等你处理的事" not in home_overview["headerCopy"])) or home_overview["legacyStrip"]):
        raise RuntimeError("Wave 74 home cross-room overview failed: " + json.dumps(home_overview, ensure_ascii=False)[:1400])
    shot("08-home-cross-room-overview.png")
    emit("home-cross-room-overview", "Wave 74 home showed the cross-room overview as room cards with plain status, encryption affordance, participant/assistant avatars, room links, and no legacy status strip", overview={"cardCount": len(home_overview["cards"]), "headerCopy": home_overview["headerCopy"], "targetStatus": target_card["status"], "targetAvatars": target_card["avatars"]})

    owner_token = js("localStorage.getItem('mapr-auth-token')") or ""
    if not owner_token:
        raise RuntimeError("owner auth token unavailable in verification browser")

    def owner_api(path, method="GET", body=None, token=owner_token):
        return http_json(web + path, method, body, token)

    invite_status, invite_body, invite_raw = owner_api("/api/v1/invites/not-a-real-invite", token=None)
    if invite_status != 404 or not invite_body or invite_body.get("detail") != "邀请链接不存在或已失效" or "Invite not found" in invite_raw:
        raise RuntimeError(f"invalid invite error was not plain Chinese: {invite_status} {invite_raw[:400]}")
    emit("invite-error-copy", "invalid invite lookup returned HTTP 404 with the plain Chinese error and no bare English fallback", status=invite_status)

    invisible_name = " \u200b\u200c\u00a0\t"
    room_bad_status, _, room_bad_raw = owner_api("/api/v1/rooms", "POST", {"name": invisible_name, "description": ""})
    if room_bad_status != 422 or "房间名称不能为空白或不可见字符" not in room_bad_raw:
        raise RuntimeError(f"invisible room name was not rejected plainly: {room_bad_status} {room_bad_raw[:400]}")

    helper_config = json.loads((helper_dir / "helper.json").read_text())
    helper_token = helper_config["helperToken"]
    seat_payload = {
        "via": "local",
        "room_id": room_id,
        "agent_key": "wave18-invalid-name",
        "kind": "codex",
        "display_name": invisible_name,
        "xmtp_address": "0x" + "e" * 40,
    }
    seat_bad_status, _, seat_bad_raw = owner_api("/api/v1/helpers/me/seats", "POST", seat_payload, token=helper_token)
    if seat_bad_status != 422 or "助手显示名不能为空白或不可见字符" not in seat_bad_raw:
        raise RuntimeError(f"invisible assistant name was not rejected plainly: {seat_bad_status} {seat_bad_raw[:400]}")
    emit("visible-name-boundary", "pure whitespace and invisible-character room and assistant names were rejected with Chinese validation errors", roomStatus=room_bad_status, assistantStatus=seat_bad_status)

    write_path = f"/api/v1/rooms/{room_id}/seats/{seat_id}/work-state"
    read_path = f"/api/v1/rooms/{room_id}/seat-work-states"
    summary_path = "/api/v1/seat-work-states/summary"
    state_results = []
    baseline_status, baseline_summary, _ = owner_api(summary_path)
    if baseline_status != 200 or not isinstance(baseline_summary, dict):
        raise RuntimeError(f"work-state summary baseline failed: {baseline_status} {baseline_summary}")
    baseline_counts = {key: int(baseline_summary.get(key) or 0) for key in ("working", "blocked", "needs_review")}
    expected = dict(baseline_counts)
    previous_state = None
    for state in ("working", "blocked", "needs_review"):
        status, _, _ = owner_api(write_path, "POST", {"work_state": state})
        if status != 204:
            raise RuntimeError(f"work-state write {state} returned {status}")
        read_status, rows, _ = owner_api(read_path)
        row = next((item for item in (rows or []) if item.get("seat_id") == seat_id), None)
        summary_status, summary, _ = owner_api(summary_path)
        if previous_state:
            expected[previous_state] -= 1
        expected[state] += 1
        previous_state = state
        if read_status != 200 or not row or row.get("work_state") != state or not row.get("updated_at") or summary_status != 200 or summary != expected:
            raise RuntimeError("work-state roundtrip failed: " + json.dumps({"state": state, "row": row, "summary": summary, "expected": expected}, ensure_ascii=False))
        state_results.append({"state": state, "read": True, "summary": summary})
    idle_status, _, _ = owner_api(write_path, "POST", {"work_state": "idle"})
    read_status, rows, _ = owner_api(read_path)
    row = next((item for item in (rows or []) if item.get("seat_id") == seat_id), None)
    summary_status, summary, _ = owner_api(summary_path)
    if idle_status != 204 or read_status != 200 or not row or row.get("work_state") != "idle" or row.get("updated_at") is not None or summary != baseline_counts:
        raise RuntimeError("idle work-state delete semantics failed: " + json.dumps({"row": row, "summary": summary}, ensure_ascii=False))
    state_results.append({"state": "idle", "read": True, "summary": summary})
    emit("work-state-roundtrip", "work-state API round-tripped working, blocked, needs_review, and idle with correct room reads and cross-room summary counts", states=state_results)

    free_text = "free-text-" + secrets.token_hex(10)
    bad_payloads = [
        {"work_state": "helping with the migration"},
        {"work_state": "working", "note": free_text},
        {"work_state": free_text},
        {},
    ]
    reject_statuses = []
    for payload in bad_payloads:
        status, body, raw = owner_api(write_path, "POST", payload)
        detail = (body or {}).get("detail") if isinstance(body, dict) else None
        fixed_shape = isinstance(detail, list) and detail and detail[0].get("msg") == "Invalid work state"
        attacker_echoes = [free_text, "helping with the migration", "note"]
        if status != 422 or any(value in raw for value in attacker_echoes) or not fixed_shape:
            raise RuntimeError(f"free-text work-state rejection failed: status={status} body={raw[:400]}")
        reject_statuses.append(status)
    emit("work-state-strict-reject", "unknown state, free text, extra plaintext, and missing state all returned fixed HTTP 422 validation without echoing attacker input or the extra field name", statuses=reject_statuses)

    created_status, created, _ = owner_api("/api/v1/rooms", "POST", {"name": "Wave18 跨房间边界", "description": ""})
    other_room_id = ((created or {}).get("room") or {}).get("id")
    if created_status != 200 or not other_room_id:
        raise RuntimeError(f"cross-room fixture creation failed: {created_status} {created}")
    cross_status, _, _ = owner_api(f"/api/v1/rooms/{other_room_id}/seats/{seat_id}/work-state", "POST", {"work_state": "working"})
    if cross_status not in (403, 404):
        raise RuntimeError(f"cross-room seat write was not rejected: {cross_status}")
    emit("work-state-cross-room", "a seat id pasted into another room's work-state path was rejected with HTTP 403/404", status=cross_status)

    legacy_status, legacy_created, _ = owner_api("/api/v1/rooms", "POST", {"name": "Wave18 系统消息", "description": ""})
    legacy_room_id = ((legacy_created or {}).get("room") or {}).get("id")
    if legacy_status != 200 or not legacy_room_id:
        raise RuntimeError(f"legacy room fixture creation failed: {legacy_status} {legacy_created}")
    pg_bin = Path(os.environ.get("PARLOR_PG_BIN") or subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    subprocess.run([str(pg_bin / "psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", str(runtime), "-p", "5432", "-U", "parlor", "-d", "postgres", "-c", f"UPDATE rooms SET transport='hub' WHERE id='{legacy_room_id}'"], check=True, capture_output=True, timeout=10)
    goto_url(web + "/rooms/" + legacy_room_id)
    wait(lambda: body_has("有新成员加入了房间"), "localized participant-joined system message", 25)
    if body_has("A participant joined the room."):
        raise RuntimeError("bare English participant-joined system message is still rendered")
    shot("08-system-message-localized.png")
    emit("system-message-localized", "legacy room system event rendered the Chinese participant-joined copy and no bare English sentence")
finally:
    try:
        close_tab(tab)
    except Exception:
        pass
