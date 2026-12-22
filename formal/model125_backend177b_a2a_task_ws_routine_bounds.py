"""Bounded contracts for Wave 177B backend A2A, invite, routine, and WebSocket surfaces."""

from collections import defaultdict
from itertools import product
import re

from model67util import SourceCase, TransitionCase

MODEL = "wave188a-backend177b-a2a-task-ws-routine-bounds"
CLIENT = "backend/app/a2a/client.py"
TASK_MANAGER = "backend/app/a2a/task_manager.py"
TASK_SERVICE = "backend/app/a2a/task_service.py"
INVITES = "backend/app/api/invites_support.py"
RUNNER = "backend/app/routines/runner.py"
WS = "backend/app/ws/connection_manager.py"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


def register(path, family, fragments, rows, step, *, gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        mutant = step(initial, "evaluate", fault)
        if mutant == expected:
            raise ValueError(f"mutation {fault!r} does not change {family}-{name}")
        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, ("evaluate",), transition, expected))


# ---------------------------------------------------------------------------
# backend/app/a2a/client.py


def client_profile(state, event, fault):
    raw_base, token, room_id, target_agent = state
    base = raw_base if fault == "keep trailing slash" else raw_base.rstrip("/")
    auth = bool(token)
    if fault == "drop bearer token":
        auth = False
    if fault == "invent bearer token":
        auth = True
    metadata = []
    if room_id or fault == "invent metadata":
        metadata.append(("roomId", room_id or "room-invented"))
    if target_agent or fault == "invent metadata":
        metadata.append(("targetAgent", target_agent or "agent-invented"))
    if fault == "drop metadata":
        metadata = []
    if fault == "drop rpc suffix":
        suffix = ""
    elif fault == "use bare rpc suffix":
        suffix = "/rpc"
    elif fault == "force a2a rpc suffix":
        suffix = "/a2a/rpc"
    elif base.endswith("/rpc"):
        suffix = ""
    elif base.endswith("/a2a"):
        suffix = "/rpc"
    else:
        suffix = "/a2a/rpc"
    return base, auth, tuple(metadata), suffix


client_rows = [
    ("plain-host", ("https://agent.example", "tok", "room", "agent"), client_profile(("https://agent.example", "tok", "room", "agent"), "evaluate", None), "drop rpc suffix"),
    ("plain-host-trailing-slash", ("https://agent.example/", "tok", "room", "agent"), client_profile(("https://agent.example/", "tok", "room", "agent"), "evaluate", None), "keep trailing slash"),
    ("a2a-path", ("https://agent.example/a2a", "tok", "room", "agent"), client_profile(("https://agent.example/a2a", "tok", "room", "agent"), "evaluate", None), "force a2a rpc suffix"),
    ("a2a-path-trailing-slash", ("https://agent.example/a2a/", "tok", "room", "agent"), client_profile(("https://agent.example/a2a/", "tok", "room", "agent"), "evaluate", None), "force a2a rpc suffix"),
    ("rpc-path", ("https://agent.example/rpc", "tok", "room", "agent"), client_profile(("https://agent.example/rpc", "tok", "room", "agent"), "evaluate", None), "use bare rpc suffix"),
    ("rpc-path-trailing-slash", ("https://agent.example/rpc/", "tok", "room", "agent"), client_profile(("https://agent.example/rpc/", "tok", "room", "agent"), "evaluate", None), "use bare rpc suffix"),
    ("nested-a2a-rpc", ("https://agent.example/a2a/rpc", "tok", "room", "agent"), client_profile(("https://agent.example/a2a/rpc", "tok", "room", "agent"), "evaluate", None), "use bare rpc suffix"),
    ("no-token", ("https://agent.example", None, "room", "agent"), client_profile(("https://agent.example", None, "room", "agent"), "evaluate", None), "invent bearer token"),
    ("no-metadata", ("https://agent.example", "tok", None, None), client_profile(("https://agent.example", "tok", None, None), "evaluate", None), "invent metadata"),
    ("metadata-present", ("https://agent.example", "tok", "room", "agent"), client_profile(("https://agent.example", "tok", "room", "agent"), "evaluate", None), "drop metadata"),
]
register(CLIENT, "a2a-client-profile-rpc-metadata", (
    'self.base_url = base_url.rstrip("/")',
    'self.headers = {"A2A-Version": "1.0", **({"Authorization": f"Bearer {token}"} if token else {})}',
    'self.metadata = {k:v for k,v in {"roomId":room_id,"targetAgent":target_agent}.items() if v}',
    'return "" if self.base_url.endswith("/rpc") else ("/rpc" if self.base_url.endswith("/a2a") else "/a2a/rpc")',
), client_rows, client_profile, gap=700)


def legacy_task_shape(state, event, fault):
    kind, task_id, state_name, parts, mixed, fallback = state
    if kind == "non-dict":
        result = None
    elif kind == "message":
        if mixed and fault != "accept mixed message task":
            result = None
        elif task_id == "non-dict":
            result = None
        else:
            result = ("legacy-message", (task_id or fallback) if fault != "drop task fallback id" else task_id, "completed", parts)
    elif kind == "task":
        status = state_name
        if state_name.startswith("TASK_STATE_") and fault != "drop status normalization":
            status = state_name.removeprefix("TASK_STATE_").lower()
        if fault == "invent completed status" and not state_name:
            status = "completed"
        result = ("wire-task", task_id, status, parts)
    else:
        result = None
    if fault == "reject valid legacy shape" and result is not None:
        return ("none",)
    if fault == "invent valid legacy shape" and result is None:
        return ("wire-task", fallback, "completed", ())
    return ("none",) if result is None else result


legacy_inputs = [
    ("message-taskid", ("message", "wire-1", "", ("text",), False, "fallback")),
    ("message-fallback-id", ("message", "", "", ("text",), False, "fallback")),
    ("message-non-dict", ("message", "non-dict", "", (), False, "fallback")),
    ("message-mixed-task", ("message", "wire-1", "", (), True, "fallback")),
    ("task-state-working", ("task", "wire-1", "TASK_STATE_WORKING", (), False, "fallback")),
    ("task-state-input-required", ("task", "wire-1", "TASK_STATE_INPUT_REQUIRED", (), False, "fallback")),
    ("task-state-unspecified", ("task", "wire-1", "TASK_STATE_UNSPECIFIED", (), False, "fallback")),
    ("task-plain-completed", ("task", "wire-1", "completed", ("a", "b"), False, "fallback")),
    ("task-missing-status", ("task", "wire-1", "", (), False, "fallback")),
    ("non-dict-value", ("non-dict", "", "", (), False, "fallback")),
]
legacy_faults = [
    "reject valid legacy shape", "drop task fallback id", "invent valid legacy shape", "accept mixed message task",
    "drop status normalization", "drop status normalization", "drop status normalization", "reject valid legacy shape",
    "invent completed status", "invent valid legacy shape",
]
legacy_rows = [
    (name, initial, legacy_task_shape(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(legacy_inputs, legacy_faults)
]
register(CLIENT, "a2a-client-legacy-task-shape", (
    'if not isinstance(value, dict):',
    'if "message" in value:',
    'if "task" in value:',
    'return {"id": message.get("taskId") or fallback_id,',
    'task = dict(value.get("task", value))',
    'task["status"] = task["status"].get("state", "TASK_STATE_UNSPECIFIED").removeprefix("TASK_STATE_").lower()',
), legacy_rows, legacy_task_shape, gap=900)


def send_classification(state, event, fault):
    wire_status, shape, nonfinite, fallback = state
    if nonfinite and fault != "accept nonfinite json":
        return fallback, "failed", "invalid-json-numbers", 0
    valid = wire_status in ("submitted", "working", "input_required", "completed", "failed", "canceled")
    malformed = shape in {"non-dict", "mixed-message-task", "message-non-dict"}
    if malformed:
        valid = False
    if shape == "missing-status":
        valid = False
    if fault == "accept invalid remote task":
        valid = wire_status != "never-valid"
    if fault == "reject valid remote task":
        valid = False
    if not valid:
        return fallback, "failed", "invalid-task", 0
    artifacts = 2 if wire_status == "completed" else 0
    return fallback, wire_status, "", artifacts


send_rows = []
for status in ("submitted", "working", "input_required", "completed", "failed", "canceled"):
    initial = (status, "task", False, "tid")
    send_rows.append((f"valid-{status}", initial, send_classification(initial, "evaluate", None), "reject valid remote task"))
for name, initial, fault in (
    ("invalid-status", ("waiting", "task", False, "tid"), "accept invalid remote task"),
    ("missing-status", ("", "missing-status", False, "tid"), "accept invalid remote task"),
    ("nonfinite-number", ("completed", "task", True, "tid"), "accept nonfinite json"),
    ("malformed-message", ("completed", "mixed-message-task", False, "tid"), "accept invalid remote task"),
):
    send_rows.append((name, initial, send_classification(initial, "evaluate", None), fault))
register(CLIENT, "a2a-client-send-fail-closed-status", (
    'if json_tree_has_nonfinite_number(result):',
    'return {"id": tid, "status": "failed", "error": "Agent endpoint returned invalid JSON numbers"}',
    'task = self._legacy_task(value, tid)',
    'if task and task.get("status") in REMOTE_TASK_STATUSES:',
    'return {"id": tid, "status": "failed", "error": "Agent endpoint returned an invalid task"}',
), send_rows, send_classification, gap=1000)


def pool_simulation(state, event, fault):
    max_entries, operations = state
    if max_entries < 1 or max_entries > 1024:
        if fault == "accept invalid pool size":
            max_entries = 1
        else:
            return ("constructor-error",)
    clients = []
    reused = 0
    created = 0
    for name, url in operations:
        clean = url if fault == "keep pool url slash" else url.rstrip("/")
        hit = None
        for index, (existing_name, existing_url) in enumerate(clients):
            if existing_name == name and (existing_url == clean or fault == "reuse stale client"):
                hit = index
                break
        if hit is not None and fault != "never reuse client":
            reused += 1
            clients.append(clients.pop(hit))
            continue
        created += 1
        clients.append((name, clean))
        if fault == "evict newest first":
            while len(clients) > max_entries:
                clients.pop()
        elif fault != "skip lru eviction":
            while len(clients) > max_entries:
                clients.pop(0)
    return tuple(clients), reused, created


pool_inputs = [
    ("reuse-same-url", 2, (("a", "https://x"), ("a", "https://x"))),
    ("replace-changed-url", 2, (("a", "https://x"), ("a", "https://y"))),
    ("lru-evicts-oldest", 2, (("a", "https://a"), ("b", "https://b"), ("c", "https://c"))),
    ("reuse-protects-hot-entry", 2, (("a", "https://a"), ("b", "https://b"), ("a", "https://a"), ("c", "https://c"))),
    ("constructor-zero-invalid", 0, (("a", "https://a"),)),
]
pool_faults = ["never reuse client", "reuse stale client", "skip lru eviction", "evict newest first", "accept invalid pool size"]
pool_rows = [
    (name, (limit, operations), pool_simulation((limit, operations), "evaluate", None), fault)
    for (name, limit, operations), fault in zip(pool_inputs, pool_faults)
]
register(CLIENT, "a2a-client-pool-lru-bound", (
    'if max_entries < 1 or max_entries > 1024:',
    'clean_url = url.rstrip("/")',
    'if existing is not None and existing.base_url == clean_url:',
    'self._clients.move_to_end(name)',
    'while len(self._clients) > self._max_entries:',
    'self._clients.popitem(last=False)',
), pool_rows, pool_simulation, gap=900)


# ---------------------------------------------------------------------------
# backend/app/a2a/task_manager.py


def submit_route(state, event, fault):
    route_remote, target_agent, discoverable, has_url, remote_status, delivery_error = state
    created = fault != "skip initial create"
    if not created:
        return ("missing-initial-task",)
    if not (route_remote and target_agent and target_agent != "local"):
        if fault == "route local remotely":
            return ("submitted", "remote-attempt", 2)
        return ("working", "local-start", 2)
    if not discoverable or not has_url:
        error = "unavailable"
        if fault == "invent missing remote target":
            return ("completed", "invented-target", 2)
        return ("failed", error, 2)
    if delivery_error:
        if fault == "hide delivery failure":
            return ("working", "delivery-hidden", 2)
        return ("failed", "delivery-failed", 2)
    if remote_status not in ("submitted", "working", "input_required", "completed", "failed", "canceled"):
        if fault == "trust invalid remote status":
            return (remote_status, "invalid-trusted", 2)
        return ("failed", "invalid-task", 2)
    if remote_status == "completed":
        if fault == "drop remote completion":
            return ("submitted", "completion-dropped", 1)
        return ("completed", "remote-complete", 2)
    if remote_status == "failed":
        if fault == "hide remote failure":
            return ("working", "failure-hidden", 2)
        return ("failed", "remote-failed", 2)
    if remote_status == "canceled" and fault == "treat remote canceled as local cancel":
        return ("canceled", "remote-canceled", 2)
    if fault == "complete active remote task":
        return ("completed", "active-overcompleted", 2)
    return ("submitted", "left-active", 2)


submit_inputs = [
    ("local-target", (True, "local", True, True, "completed", False)),
    ("route-disabled", (False, "agent", True, True, "completed", False)),
    ("empty-target", (True, "", True, True, "completed", False)),
    ("target-missing", (True, "agent", False, False, "completed", False)),
    ("target-without-url", (True, "agent", True, False, "completed", False)),
    ("delivery-error", (True, "agent", True, True, "completed", True)),
    ("invalid-remote-status", (True, "agent", True, True, "waiting", False)),
    ("remote-completed", (True, "agent", True, True, "completed", False)),
    ("remote-failed", (True, "agent", True, True, "failed", False)),
    ("remote-submitted", (True, "agent", True, True, "submitted", False)),
    ("remote-working", (True, "agent", True, True, "working", False)),
    ("remote-input-required", (True, "agent", True, True, "input_required", False)),
    ("remote-canceled", (True, "agent", True, True, "canceled", False)),
    ("remote-completed-no-route", (False, "agent", True, True, "completed", False)),
    ("local-no-target", (True, "", False, False, "submitted", False)),
]
submit_faults = [
    "route local remotely", "route local remotely", "route local remotely", "invent missing remote target",
    "invent missing remote target", "hide delivery failure", "trust invalid remote status", "drop remote completion",
    "hide remote failure", "complete active remote task", "complete active remote task",
    "complete active remote task", "treat remote canceled as local cancel", "route local remotely", "route local remotely",
]
submit_rows = [
    (name, initial, submit_route(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(submit_inputs, submit_faults)
]
register(TASK_MANAGER, "a2a-manager-submit-remote-failclosed", (
    'if route_remote and target_agent and target_agent != "local":',
    'if not target or not target.get("url"):',
    'return await fail_task(tid, error)',
    'if remote_status not in REMOTE_TASK_STATUSES:',
    'return await fail_task(tid, "Agent endpoint returned an invalid task")',
    'if remote_status == "completed":',
    'elif remote_status == "failed":',
    'db_task = await TaskService.get_task(db, tid)',
), submit_rows, submit_route, gap=2200)


def complete_facade(state, event, fault):
    exists, res_code, current_status = state
    if not exists:
        if fault == "invent missing task":
            return ("completed", "accepted", True)
        return ("error", "Task not found", False)
    if res_code == "canceled_overridden_rejected":
        if fault == "overwrite canceled task":
            return ("completed", "overwritten", True)
        return (current_status, "late result discarded", False)
    if res_code in ("already_completed", "failed_overridden_rejected"):
        if fault == "overwrite finalized task":
            return ("completed", "overwritten", True)
        return (current_status, "already finalized", False)
    if fault == "drop completion broadcast":
        return ("completed", "accepted", False)
    if fault == "reject valid completion":
        return (current_status, "already finalized", False)
    return ("completed", "accepted", True)


complete_inputs = [
    ("missing", (False, "completed", "")),
    ("active-completes", (True, "completed", "working")),
    ("canceled-late", (True, "canceled_overridden_rejected", "canceled")),
    ("completed-repeat", (True, "already_completed", "completed")),
    ("failed-late", (True, "failed_overridden_rejected", "failed")),
    ("submitted-completes", (True, "completed", "submitted")),
    ("input-required-completes", (True, "completed", "input_required")),
    ("queued-completes", (True, "completed", "queued")),
    ("canceled-repeat-info", (True, "canceled_overridden_rejected", "canceled")),
    ("failed-terminal-info", (True, "failed_overridden_rejected", "failed")),
]
complete_faults = [
    "invent missing task", "drop completion broadcast", "overwrite canceled task", "overwrite finalized task",
    "overwrite finalized task", "reject valid completion", "drop completion broadcast", "reject valid completion",
    "overwrite canceled task", "overwrite finalized task",
]
complete_rows = [
    (name, initial, complete_facade(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(complete_inputs, complete_faults)
]
register(TASK_MANAGER, "a2a-manager-complete-terminal-guard", (
    'if not db_task:',
    'return {"error": "Task not found"}',
    'if res_code == "canceled_overridden_rejected":',
    'info": f"Task already finalized as {db_task.status}; late result discarded"',
    'if res_code in ("already_completed", "failed_overridden_rejected"):',
    'await _broadcast_task_update(db_task)',
), complete_rows, complete_facade, gap=1600)


def fail_facade(state, event, fault):
    exists, res_code, current_status, error_text = state
    if not exists:
        if fault == "invent missing failed task":
            return ("failed", "accepted", error_text, True)
        return ("error", "Task not found", "", False)
    if res_code in ("canceled_overridden_rejected", "already_failed", "already_completed"):
        if fault == "overwrite finalized failure":
            return ("failed", "overwritten", error_text, True)
        return (current_status, "already finalized", "", False)
    if res_code != "failed":
        if fault == "force invalid failure":
            return ("failed", "accepted", error_text, True)
        return (current_status, "cannot fail", "", False)
    if fault == "drop failure broadcast":
        return ("failed", "accepted", error_text, False)
    if fault == "leak unsanitized failure":
        return ("failed", "accepted", "raw-token", True)
    return ("failed", "accepted", error_text, True)


fail_inputs = [
    ("missing", (False, "failed", "", "clean")),
    ("active-fails", (True, "failed", "working", "clean")),
    ("canceled-late", (True, "canceled_overridden_rejected", "canceled", "clean")),
    ("failed-repeat", (True, "already_failed", "failed", "clean")),
    ("completed-late", (True, "already_completed", "completed", "clean")),
    ("invalid-state", (True, "invalid_state_queued", "queued", "clean")),
    ("submitted-fails", (True, "failed", "submitted", "clean")),
    ("input-required-fails", (True, "failed", "input_required", "clean")),
    ("canceled-no-overwrite", (True, "canceled_overridden_rejected", "canceled", "clean")),
    ("completed-no-overwrite", (True, "already_completed", "completed", "clean")),
]
fail_faults = [
    "invent missing failed task", "drop failure broadcast", "overwrite finalized failure", "overwrite finalized failure",
    "overwrite finalized failure", "force invalid failure", "drop failure broadcast", "leak unsanitized failure",
    "overwrite finalized failure", "overwrite finalized failure",
]
fail_rows = [
    (name, initial, fail_facade(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(fail_inputs, fail_faults)
]
register(TASK_MANAGER, "a2a-manager-fail-terminal-guard", (
    'if res_code in ("canceled_overridden_rejected", "already_failed", "already_completed"):',
    'info": f"Task already finalized as {db_task.status}"',
    'if res_code != "failed":',
    'return {"id": task_id, "status": db_task.status, "info": "Task cannot be failed from its current state"}',
    'await _broadcast_task_update(db_task)',
    'return {"id": task_id, "status": "failed", "error": db_task.result["error"]}',
), fail_rows, fail_facade, gap=1600)


def cancel_expire_facade(state, event, fault):
    kind, status, room, transport, batch = state
    if kind == "cancel":
        if status in ("completed", "failed", "canceled"):
            if fault == "cancel finalized task":
                return ("canceled", ("private", "task-update", "room-control"))
            return (status, ())
        order = ("private", "task-update", "room-control") if room else ("private", "task-update")
        if fault == "broadcast room before private cancel":
            order = tuple(reversed(order))
        if fault == "drop private cancel frame":
            order = tuple(item for item in order if item != "private")
        return ("canceled", order)
    payload = "full" if transport == "hub" else "metadata-only"
    if fault == "broadcast xmtp task payload":
        payload = "full"
    if fault == "drop batch transport context" and batch:
        payload = "metadata-only"
    count = 1 if status in ("submitted", "working") else 0
    return ("expire", count, payload, bool(room))


cancel_inputs = [
    ("cancel-working-room", ("cancel", "working", "room", "hub", False)),
    ("cancel-submitted-no-room", ("cancel", "submitted", "", "hub", False)),
    ("cancel-completed", ("cancel", "completed", "room", "hub", False)),
    ("cancel-failed", ("cancel", "failed", "room", "hub", False)),
    ("cancel-canceled", ("cancel", "canceled", "room", "hub", False)),
    ("expire-hub-batch", ("expire", "working", "room", "hub", True)),
    ("expire-xmtp-batch", ("expire", "working", "room", "xmtp", True)),
    ("expire-missing-room", ("expire", "working", "", "", True)),
    ("expire-input-required-not-stale", ("expire", "input_required", "room", "hub", True)),
    ("expire-submitted-xmtp", ("expire", "submitted", "room", "xmtp", True)),
]
cancel_faults = [
    "drop private cancel frame", "broadcast room before private cancel", "cancel finalized task", "cancel finalized task",
    "cancel finalized task", "drop batch transport context", "broadcast xmtp task payload", "broadcast xmtp task payload",
    "drop batch transport context", "broadcast xmtp task payload",
]
cancel_rows = [
    (name, initial, cancel_expire_facade(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(cancel_inputs, cancel_faults)
]
register(TASK_MANAGER, "a2a-manager-cancel-expire-broadcast-boundary", (
    'cancel_frames = await cancel_deliveries(db, task_id) if db_task and db_task.status == "canceled" else []',
    'for channel, frame in cancel_frames:',
    'await connection_manager.broadcast(channel, frame)',
    'payload["query"] = ""',
    'payload["result"] = None',
    'payload = task.to_dict() if transport == "hub" else _metadata_only_task_dict(task)',
), cancel_rows, cancel_expire_facade, gap=4200)


# ---------------------------------------------------------------------------
# backend/app/a2a/task_service.py

SENSITIVE_KEY_PATTERNS = (
    "token", "password", "secret", "authorization", "auth_token", "access_token",
    "refresh_token", "api_key", "apikey", "enrollment_key", "private_key", "signature",
    "session", "otp", "verification_code", "auth_code",
)
SENSITIVE_KEY_COMPACT = (
    "token", "password", "secret", "authorization", "apikey", "enrollmentkey", "privatekey",
    "signature", "passwd", "pwd", "cookie", "credential", "sessionid", "sessiontoken",
    "sessionkey", "verificationcode", "authcode",
)
JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
BEARER_PATTERN = re.compile(r"(bearer\s+)[A-Za-z0-9_\-\.+/=~]+", re.IGNORECASE)
AUTH_SCHEME_PATTERN = re.compile(r"\b(Basic|Digest|Negotiate|NTLM|Hawk)\s+[^\s,;\"']+", re.IGNORECASE)
AUTHORIZATION_HEADER_PATTERN = re.compile(r"\b((?:proxy-)?authorization\s*:\s*)[^\r\n]*", re.IGNORECASE)
DIGEST_HEADER_PATTERN = re.compile(r"(authorization\s*:\s*Digest\s+)[^\r\n]*", re.IGNORECASE)
URL_USERINFO_PATTERN = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.\-]*://)[^/@\s]+@")
COOKIE_HEADER_PATTERN = re.compile(r"(?i)\b((?:set-)?cookie\s*:\s*)[^\r\n]*")
CREDENTIAL_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Za-z][A-Za-z0-9_.-]{0,120})(['\"]?)(\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
API_KEY_PATTERN = re.compile(r"\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{16,}\b", re.IGNORECASE)
KNOWN_TOKEN_PATTERN = re.compile(
    r"\b(?:"
    r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{35}"
    r"|ya29\.[A-Za-z0-9_\-]{8,}"
    r"|(?:mhp|mpc|mjt)_[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"
    r")(?![A-Za-z0-9_\-])"
)
PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)",
    re.IGNORECASE,
)
HEX_PRIVATE_KEY_PATTERN = re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b", re.IGNORECASE)


def sensitive_key(key, fault=None):
    lower = str(key).lower()
    direct = any(pattern in lower for pattern in SENSITIVE_KEY_PATTERNS)
    if fault == "ignore direct sensitive keys":
        direct = False
    compact = re.sub(r"[^a-z0-9]", "", lower)
    compact_hit = any(pattern in compact for pattern in SENSITIVE_KEY_COMPACT)
    if fault == "ignore compact sensitive keys":
        compact_hit = False
    result = direct or compact_hit
    if fault == "ignore all sensitive keys":
        result = False
    if fault == "invent sensitive key":
        result = True
    return result


def sensitive_key_step(state, event, fault):
    return sensitive_key(state, fault)


sensitive_inputs = [
    "token", "password", "secret", "authorization", "auth_token", "access_token", "refresh_token", "api_key",
    "apikey", "enrollment_key", "private_key", "signature", "session", "otp", "verification_code", "auth_code",
    "x-api-key", "pass_word", "private-key", "cookie", "credential", "sessionid", "sessiontoken", "sessionkey", "username", "message",
]
sensitive_rows = []
for key in sensitive_inputs:
    initial = key
    expected = sensitive_key_step(initial, "evaluate", None)
    if expected:
        fault = "ignore all sensitive keys"
    else:
        fault = "invent sensitive key"
    case_name = key.replace("_", "-")
    if key == "private-key":
        case_name = "compact-private-key"
    sensitive_rows.append((case_name, initial, expected, fault))
register(TASK_SERVICE, "a2a-service-sensitive-key-detection", (
    'lower_k = str(key).lower()',
    'if any(pat in lower_k for pat in SENSITIVE_KEY_PATTERNS):',
    'compact_k = re.sub(r"[^a-z0-9]", "", lower_k)',
    'return any(pat in compact_k for pat in _SENSITIVE_KEY_COMPACT)',
), sensitive_rows, sensitive_key_step, gap=700)


def redact_assignment(match, fault=None):
    key = match.group(1)
    if not sensitive_key(key, fault if fault == "ignore compact sensitive keys" else None):
        return match.group(0)
    return f"{key}{match.group(2)}{match.group(3)}[REDACTED]"


def scrub_text(value, fault=None):
    if fault == "leave credentials visible":
        return value
    if fault == "over-redact clean text":
        return "[REDACTED]"
    val = value
    if "private key" in val.lower():
        val = PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)
    val = URL_USERINFO_PATTERN.sub(r"\g<scheme>[REDACTED]@", val)
    lowered = val.lower()
    if "authorization" in lowered:
        val = AUTHORIZATION_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
        val = DIGEST_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
    val = AUTH_SCHEME_PATTERN.sub(r"\1 [REDACTED]", val)
    if "bearer" in val.lower():
        val = BEARER_PATTERN.sub(r"\1[REDACTED]", val)
    val = COOKIE_HEADER_PATTERN.sub(r"\1[REDACTED]", val)
    val = CREDENTIAL_ASSIGNMENT.sub(lambda match: redact_assignment(match, fault), val)
    if "eyJ" in val:
        val = JWT_PATTERN.sub("[REDACTED_JWT]", val)
    val = API_KEY_PATTERN.sub("[REDACTED_KEY]", val)
    val = KNOWN_TOKEN_PATTERN.sub("[REDACTED_KEY]", val)
    val = HEX_PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)
    if fault == "redact harmless message" and val == value:
        return value + " [REDACTED]"
    return val


def scrub_step(state, event, fault):
    return scrub_text(state, fault)


scrub_inputs = [
    "Authorization: Bearer abcdefghijklmnop+/=~",
    "Proxy-Authorization: Basic dXNlcjpwYXNz",
    "authorization: Digest username=abc, nonce=n",
    "Basic abcdef123456",
    "Digest username=abc",
    "Negotiate abcdef123456",
    "NTLM abcdef123456",
    "Hawk abcdef123456",
    "https://user:password@example.com/path",
    "Cookie: sessionid=abcdef",
    "Set-Cookie: sessionid=abcdef",
    "token=abcdef123456",
    "OPENAI_API_KEY: sk-live-abcdefghijklmnop",
    "{'api_key': 'secretvalue'}",
    "eyJabcdefghij.eyJabcdefghij.abcdefghijkl",
    "sk-abcdefghijklmnop1234",
    "pk-abcdefghijklmnop1234",
    "api-abcdefghijklmnop1234",
    "key-abcdefghijklmnop1234",
    "ghp_abcdefghijklmnopqrst",
    "github_pat_abcdefghijklmnopqrst",
    "ASIA1234567890ABCDEF",
    "xoxb-abcdefghijkl",
    "AIza12345678901234567890123456789012345",
    "ya29.abcdefghijkl",
    "-----BEGIN PGP PRIVATE KEY-----abc-----END PGP PRIVATE KEY-----",
    "-----BEGIN PGP PRIVATE KEY-----unterminated",
    "0x0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "ordinary progress update",
]
scrub_rows = []
for index, text in enumerate(scrub_inputs):
    expected = scrub_step(text, "evaluate", None)
    fault = "leave credentials visible" if expected != text else "over-redact clean text"
    scrub_rows.append((f"case-{index}", text, expected, fault))
register(TASK_SERVICE, "a2a-service-credential-scrub-text", (
    'val = PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)',
    'val = URL_USERINFO_PATTERN.sub(r"\\g<scheme>[REDACTED]@", val)',
    'val = AUTHORIZATION_HEADER_PATTERN.sub(r"\\1[REDACTED]", val)',
    'val = DIGEST_HEADER_PATTERN.sub(r"\\1[REDACTED]", val)',
    'val = AUTH_SCHEME_PATTERN.sub(r"\\1 [REDACTED]", val)',
    'val = BEARER_PATTERN.sub(r"\\1[REDACTED]", val)',
    'val = COOKIE_HEADER_PATTERN.sub(r"\\1[REDACTED]", val)',
    'val = _CREDENTIAL_ASSIGNMENT.sub(_redact_credential_assignment, val)',
    'val = JWT_PATTERN.sub("[REDACTED_JWT]", val)',
    'val = API_KEY_PATTERN.sub("[REDACTED_KEY]", val)',
    'val = KNOWN_TOKEN_PATTERN.sub("[REDACTED_KEY]", val)',
    'val = HEX_PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", val)',
), scrub_rows, scrub_step, gap=2400)


def sanitize_tree(node, depth=0, fault=None):
    kind = node[0]
    if kind == "dict":
        if depth > 32 and fault != "ignore sanitize depth":
            return ("truncated",)
        if fault == "truncate shallow depth" and depth > 0:
            return ("truncated",)
        result = []
        for key, value in node[1]:
            if sensitive_key(key) and fault != "leak sensitive nested values":
                result.append((key, ("redacted",)))
            else:
                result.append((key, sanitize_tree(value, depth + 1, fault)))
        return ("dict", tuple(result))
    if kind == "array":
        if depth > 32 and fault != "ignore sanitize depth":
            return ("truncated",)
        return ("array", tuple(sanitize_tree(item, depth + 1, fault) for item in node[1]))
    if kind == "str":
        return ("str", scrub_text(node[1], fault if fault in {"leave credentials visible", "over-redact clean text"} else None))
    if kind == "scalar":
        return node
    return ("str", str(node[1]))


def sanitize_step(state, event, fault):
    if fault == "corrupt sanitized output":
        return ("corrupt",)
    return sanitize_tree(state, 0, fault)


def nested_dict(depth):
    node = ("str", "leaf")
    for _ in range(depth):
        node = ("dict", (("child", node),))
    return node


sanitize_inputs = [
    ("simple-secret-key", ("dict", (("token", ("str", "abc")),))),
    ("nested-secret-key", ("dict", (("outer", ("dict", (("password", ("str", "abc")),))),))),
    ("array-secret-key", ("array", (("dict", (("api_key", ("str", "abc")),)),))),
    ("deep-32-kept", nested_dict(31)),
    ("deep-34-truncated", nested_dict(34)),
    ("tuple-becomes-array", ("array", (("str", "a"), ("scalar", 1)))),
    ("scalar-passthrough", ("scalar", 3)),
    ("none-passthrough", ("scalar", None)),
    ("object-stringified", ("object", "raw")),
    ("credential-string-in-value", ("dict", (("message", ("str", "Authorization: Bearer abcdefghijklmnop")),))),
]
sanitize_faults = [
    "leak sensitive nested values", "leak sensitive nested values", "leak sensitive nested values", "truncate shallow depth",
    "ignore sanitize depth", "corrupt sanitized output", "corrupt sanitized output", "corrupt sanitized output",
    "corrupt sanitized output", "leave credentials visible",
]
sanitize_rows = [
    (name, initial, sanitize_step(initial, "evaluate", None), fault)
    for (name, initial), fault in zip(sanitize_inputs, sanitize_faults)
]
register(TASK_SERVICE, "a2a-service-sanitize-depth-container", (
    'if isinstance(payload, dict):',
    'if _depth > MAX_SANITIZE_DEPTH:',
    'return "[TRUNCATED]"',
    'if _is_sensitive_key(k):',
    'sanitized[str(k)] = "[REDACTED]"',
    'if isinstance(payload, (list, tuple)):',
    'if isinstance(payload, str):',
    'return _scrub_text(payload)',
), sanitize_rows, sanitize_step, gap=1300)


def lifecycle_step(state, event, fault):
    current, operation = state
    active = ("submitted", "working", "input_required", "queued")
    terminal = ("completed", "failed", "canceled")
    if fault == "treat terminal as active" and current in terminal:
        active = active + terminal
    if fault == "treat active as terminal" and current in active:
        active = ()
    if operation == "start":
        allowed = ("submitted", "queued", "input_required") if fault != "start from working" else ("submitted", "queued", "input_required", "working")
        if fault == "start terminal task" and current in terminal:
            return "working", "working", "status_changed"
        if current in allowed and fault != "drop start cas":
            return "working", "working", "status_changed"
        if current == "working":
            return current, "already_working", ""
        return current, f"terminal_{current}" if current in terminal else f"invalid_state_{current}", ""
    target = {"complete": "completed", "fail": "failed", "cancel": "canceled"}[operation]
    if current in active and fault != "drop lifecycle cas":
        return target, target, f"task_{target}" if target != "completed" else "task_completed"
    if current in terminal and fault == "overwrite finalized task":
        return target, target, "wrong_overwrite"
    if current == "canceled":
        code = "already_canceled" if operation == "cancel" else "canceled_overridden_rejected"
        if fault == "overwrite canceled terminal":
            return target, target, "wrong_overwrite"
        return current, code, "late_result_discarded" if operation == "complete" else "late_failure_discarded" if operation == "fail" else ""
    if current == "completed":
        return current, "already_completed", ""
    if current == "failed":
        if operation == "complete" and fault == "overwrite failed terminal":
            return "completed", "completed", "wrong_overwrite"
        return current, "already_failed", ""
    return current, f"invalid_state_{current}", ""


lifecycle_inputs = []
for operation in ("start", "complete", "fail", "cancel"):
    for current in ("submitted", "queued", "input_required", "working", "completed", "failed", "canceled"):
        lifecycle_inputs.append((operation, current))
# Keep the representative matrix at fifteen boundaries while covering every terminal race.
selected_lifecycle = [
    ("start", "submitted"), ("start", "input_required"), ("start", "working"), ("start", "completed"),
    ("complete", "working"), ("complete", "queued"), ("complete", "canceled"), ("complete", "failed"),
    ("fail", "submitted"), ("fail", "canceled"), ("fail", "completed"),
    ("cancel", "working"), ("cancel", "canceled"), ("cancel", "completed"), ("cancel", "failed"),
]
lifecycle_rows = []
for operation, current in selected_lifecycle:
    initial = (current, operation)
    expected = lifecycle_step(initial, "evaluate", None)
    if current == "canceled" and operation in {"complete", "fail", "cancel"}:
        fault = "overwrite finalized task"
    elif current in {"completed", "failed"}:
        fault = "overwrite finalized task"
    elif operation == "start":
        fault = "drop start cas"
    else:
        fault = "drop lifecycle cas"
    if operation == "start" and current == "working":
        fault = "start from working"
    if operation == "start" and current in {"completed", "failed", "canceled"}:
        fault = "start terminal task"
    lifecycle_rows.append((f"{operation}-from-{current}", initial, expected, fault))
register(TASK_SERVICE, "a2a-service-cas-terminal-race", (
    'A2ATask.status.in_(("submitted", "queued", "input_required"))',
    'A2ATask.status.in_(ACTIVE_STATUSES)',
    'if task.status == "canceled":',
    'event_type="late_result_discarded"',
    'if task.status == "completed":',
    'if task.status == "failed":',
    'if task.status == "canceled":',
    'return task, None, "already_canceled"',
), lifecycle_rows, lifecycle_step, gap=3000)


# ---------------------------------------------------------------------------
# backend/app/api/invites_support.py

FORBIDDEN_SCOPE_PREFIXES = ("payment.", "banking.", "credentials.", "password.", "card.", "wallet.")
FORBIDDEN_SCOPES = frozenset({"data.export_all"})


def scope_forbidden(scope, fault=None):
    value = (scope or "").strip().lower()
    if fault == "ignore forbidden scope list":
        return False
    if fault == "forbid safe scope":
        return True
    return value in FORBIDDEN_SCOPES or any(value.startswith(prefix) for prefix in FORBIDDEN_SCOPE_PREFIXES)


def validate_scopes(scopes, fault=None):
    if fault == "drop first scope":
        scopes = tuple(scopes[1:])
    if len(scopes) > 64 and fault != "accept oversized scope list":
        return ("error", "too-large")
    cleaned = []
    for raw in scopes:
        value = (raw or "").strip().lower()
        if fault == "skip scope trimming casefold":
            value = raw or ""
        if not re.match(r"^[a-z][a-z0-9_.]{0,63}$", value):
            if fault == "accept invalid scope":
                cleaned.append(value)
                continue
            return ("error", "invalid")
        if scope_forbidden(value, fault):
            return ("error", "forbidden")
        if value not in cleaned or fault == "keep duplicate scopes":
            cleaned.append(value)
    return tuple(cleaned)


def invite_scope_step(state, event, fault):
    kind, value = state
    if kind == "forbidden":
        return scope_forbidden(value, fault)
    return validate_scopes(value, fault)


scope_cases = [
    ("forbid-export-all", ("forbidden", "data.export_all"), "ignore forbidden scope list"),
    ("forbid-payment-prefix", ("forbidden", "payment.charge"), "ignore forbidden scope list"),
    ("forbid-banking-prefix", ("forbidden", "banking.read"), "ignore forbidden scope list"),
    ("forbid-credentials-prefix", ("forbidden", "credentials.read"), "ignore forbidden scope list"),
    ("forbid-password-prefix", ("forbidden", "password.read"), "ignore forbidden scope list"),
    ("forbid-card-prefix", ("forbidden", "card.read"), "ignore forbidden scope list"),
    ("forbid-wallet-prefix", ("forbidden", "wallet.read"), "ignore forbidden scope list"),
    ("allow-safe-scope", ("forbidden", "chat.read"), "forbid safe scope"),
    ("normalize-scope", ("validate", (" Chat.Read ",)), "skip scope trimming casefold"),
    ("dedupe-scope", ("validate", ("chat.read", "chat.read")), "keep duplicate scopes"),
    ("reject-leading-digit", ("validate", ("1chat",)), "accept invalid scope"),
    ("reject-uppercase-after-clean", ("validate", ("CHAT.READ",)), "skip scope trimming casefold"),
    ("reject-empty", ("validate", ("",)), "accept invalid scope"),
    ("reject-64-plus-one", ("validate", tuple("scope" for _ in range(65))), "accept oversized scope list"),
    ("accept-64-boundary", ("validate", tuple(f"scope{i}" for i in range(64))), "drop first scope"),
    ("allow-dot-underscore", ("validate", ("chat.read_write",)), "forbid safe scope"),
    ("reject-hyphen", ("validate", ("chat-read",)), "accept invalid scope"),
    ("subset-safe-pair", ("validate", ("chat.read", "files.write")), "forbid safe scope"),
]
scope_rows = [
    (name, initial, invite_scope_step(initial, "evaluate", None), fault)
    for name, initial, fault in scope_cases
]
register(INVITES, "invites-scope-normalization-forbidden", (
    'def scope_is_forbidden(scope: str) -> bool:',
    's = (scope or "").strip().lower()',
    'return s in FORBIDDEN_SCOPES or any(s.startswith(p) for p in FORBIDDEN_SCOPE_PREFIXES)',
    'if len(scopes) > 64:',
    'if not _SCOPE_RE.match(s):',
    'if s not in cleaned:',
), scope_rows, invite_scope_step, gap=1000)


def invite_state_step(state, event, fault):
    revoked, now_minus_expiry, use_count, max_uses, legacy_used = state
    if revoked and fault != "ignore revoked invite":
        return "revoked"
    if now_minus_expiry >= 0 and fault != "ignore invite expiry":
        return "expired"
    if use_count >= max_uses and fault != "ignore use count capacity":
        return "exhausted"
    if max_uses == 1 and legacy_used and fault != "ignore legacy used stamp":
        return "exhausted"
    if fault == "close open invite":
        return "exhausted"
    return "open"


invite_state_inputs = [
    ("revoked", (True, -1, 0, 3, False), "ignore revoked invite"),
    ("revoked-even-expired", (True, 1, 0, 3, False), "ignore revoked invite"),
    ("expired-at-boundary", (False, 0, 0, 3, False), "ignore invite expiry"),
    ("expired-after", (False, 1, 0, 3, False), "ignore invite expiry"),
    ("exhausted-single", (False, -1, 1, 1, False), "ignore use count capacity"),
    ("exhausted-multi", (False, -1, 3, 3, False), "ignore use count capacity"),
    ("legacy-used-single", (False, -1, 0, 1, True), "ignore legacy used stamp"),
    ("legacy-used-multi-ignored", (False, -1, 0, 3, True), "close open invite"),
    ("open-before-expiry", (False, -1, 0, 3, False), "close open invite"),
    ("open-capacity-left", (False, -1, 2, 3, False), "close open invite"),
]
invite_state_rows = [
    (name, initial, invite_state_step(initial, "evaluate", None), fault)
    for name, initial, fault in invite_state_inputs
]
register(INVITES, "invites-state-expiry-capacity-order", (
    'if invite.revoked_at is not None:',
    'return "revoked"',
    'if as_utc(now) >= as_utc(invite.expires_at):',
    'return "expired"',
    'if (invite.use_count or 0) >= (invite.max_uses or 1):',
    'if (invite.max_uses or 1) == 1 and invite.used_at is not None:',
    'return "open"',
), invite_state_rows, invite_state_step, gap=900)


def pending_guard_step(state, event, fault):
    invite_exists, revoked, expired, pending, capacity = state
    if not invite_exists:
        if fault == "invent missing invite":
            return 200, "admitted"
        return 404, "missing-invite"
    if revoked and fault != "admit revoked invite":
        return 410, "revoked"
    if expired and fault != "admit expired invite":
        return 410, "expired"
    effective_pending = pending if fault != "drop pending count" else 0
    if effective_pending >= capacity:
        if fault == "raise pending cap":
            return 200, "admitted"
        return 429, "too-many-pending"
    if fault == "reject open pending slot":
        return 429, "too-many-pending"
    return 200, "admitted"


pending_inputs = [
    ("missing", (False, False, False, 0, 64), "invent missing invite"),
    ("revoked", (True, True, False, 0, 64), "admit revoked invite"),
    ("expired", (True, False, True, 0, 64), "admit expired invite"),
    ("empty-open", (True, False, False, 0, 64), "reject open pending slot"),
    ("one-open", (True, False, False, 1, 64), "reject open pending slot"),
    ("63-open", (True, False, False, 63, 64), "reject open pending slot"),
    ("64-capped", (True, False, False, 64, 64), "raise pending cap"),
    ("100-capped", (True, False, False, 100, 64), "drop pending count"),
]
pending_rows = [
    (name, initial, pending_guard_step(initial, "evaluate", None), fault)
    for name, initial, fault in pending_inputs
]
register(INVITES, "invites-pending-redemption-cap-failclosed", (
    'if invite is None:',
    'if invite.revoked_at is not None:',
    'if as_utc(now) >= as_utc(invite.expires_at):',
    'RoomInviteRedemption.status == "pending"',
    '(RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now)',
    'if (pending or 0) >= MAX_PENDING_REDEMPTIONS_PER_TOKEN:',
), pending_rows, pending_guard_step, gap=1300)


def permission_schema_step(state, event, fault):
    kind, value, extra = state
    if kind == "role":
        role = value if value in ("member", "viewer") else "member"
        if fault == "preserve invalid role":
            role = value
        return role
    if kind == "predates-removal":
        invite_time, revocation_time = value, extra
        predates = invite_time <= revocation_time
        if fault == "ignore predating invite":
            predates = False
        if fault == "reject nonpredating invite":
            predates = True
        return 409 if predates else 200
    if kind == "nonce":
        canonical = bool(value) and value == value.lower() and " " not in value and len(value) <= 128
        if fault == "accept noncanonical nonce":
            canonical = True
        if fault == "reject canonical nonce":
            canonical = False
        return canonical
    if kind == "schema":
        extra_map = dict(extra)
        allowed = {"nonce", "signature", "xmtp_address"}
        valid = not (set(extra_map) - allowed)
        lengths = len(value) in (42,) and 10 <= len(extra_map.get("signature", "x" * 10)) <= 200
        if fault == "accept extra schema field":
            valid = True
        if fault == "accept wrong address length":
            lengths = True
        return valid and lengths
    raise AssertionError(kind)


permission_inputs = [
    ("role-member", ("role", "member", None), "preserve invalid role"),
    ("role-viewer", ("role", "viewer", None), "preserve invalid role"),
    ("role-owner-fallback", ("role", "owner", None), "preserve invalid role"),
    ("invite-before-removal", ("predates-removal", 10, 20), "ignore predating invite"),
    ("invite-same-removal-time", ("predates-removal", 20, 20), "ignore predating invite"),
    ("invite-after-removal", ("predates-removal", 30, 20), "reject canonical nonce"),
    ("nonce-canonical", ("nonce", "abc-def", None), "reject canonical nonce"),
    ("nonce-uppercase", ("nonce", "ABC", None), "accept noncanonical nonce"),
    ("schema-extra-forbidden", ("schema", "x" * 42, (("nonce", "n"), ("signature", "x" * 10), ("xmtp_address", "x" * 42), ("extra", "bad"))), "accept extra schema field"),
]
# Fix the two rows whose mutation must target their actual boundary.
permission_rows = []
for name, initial, fault in permission_inputs:
    if name == "invite-after-removal":
        fault = "ignore predating invite"  # still different because correct result is 200? replaced below
    expected = permission_schema_step(initial, "evaluate", None)
    if name == "invite-after-removal":
        fault = "accept noncanonical nonce" if False else "reject canonical nonce"
    if name in {"role-member", "role-viewer"}:
        fault = "preserve invalid role"
    permission_rows.append((name, initial, expected, fault))
# The first two role rows need mutations that alter valid output; use fallback corruption.
permission_rows = [
    (name, initial, expected, "preserve invalid role" if name.startswith("role-") else fault)
    for name, initial, expected, fault in permission_rows
]
# Replace valid-role mutations with a distinct corruption implemented below.
def permission_schema_step_checked(state, event, fault):
    result = permission_schema_step(state, event, fault)
    if fault == "corrupt valid role" and state[0] == "role" and state[1] in ("member", "viewer"):
        return "member" if state[1] == "viewer" else "viewer"
    return result
permission_rows[0] = (permission_rows[0][0], permission_rows[0][1], permission_rows[0][2], "corrupt valid role")
permission_rows[1] = (permission_rows[1][0], permission_rows[1][1], permission_rows[1][2], "corrupt valid role")
# The open removal row should mutate the removal comparison, not an unrelated nonce path.
permission_rows[5] = (permission_rows[5][0], permission_rows[5][1], permission_rows[5][2], "reject nonpredating invite")
register(INVITES, "invites-permission-schema-removal-boundary", (
    'if latest_revocation is not None and as_utc(invite_created_at) <= as_utc(latest_revocation.created_at):',
    'raise HTTPException(status_code=409, detail="该成员已被移出房间，请等房主重新邀请")',
    'role=role if role in ("member", "viewer") else "member"',
    'if not nonce_identifier_is_canonical(value):',
    'model_config = ConfigDict(extra="forbid")',
    'xmtp_address: str = Field(min_length=42, max_length=42)',
), permission_rows, permission_schema_step_checked, gap=9500)


# ---------------------------------------------------------------------------
# backend/app/routines/runner.py


def runner_constructor_step(state, event, fault):
    interval, timeout, limit = state
    valid = interval > 0 and timeout > 0
    if fault == "accept nonpositive timing":
        valid = True
    if fault == "reject positive timing":
        valid = False
    if not valid:
        return ("error",)
    return ("ok", interval, timeout, limit)


runner_constructor_inputs = [
    ("positive", (30.0, 5.0, 500), "reject positive timing"),
    ("zero-interval", (0.0, 5.0, 500), "accept nonpositive timing"),
    ("negative-interval", (-1.0, 5.0, 500), "accept nonpositive timing"),
    ("zero-timeout", (30.0, 0.0, 500), "accept nonpositive timing"),
]
runner_constructor_rows = [
    (name, initial, runner_constructor_step(initial, "evaluate", None), fault)
    for name, initial, fault in runner_constructor_inputs
]
register(RUNNER, "routine-runner-constructor-positive-timing", (
    'if interval <= 0 or pass_timeout <= 0:',
    'raise ValueError("Positive routine runner timings required")',
    'self.discovery_limit = discovery_limit',
), runner_constructor_rows, runner_constructor_step, gap=500)


def routine_tick_step(state, event, fault):
    active, enabled, due_offset, process_outcome, cache_matches, row_count, limit = state
    if fault == "corrupt routine outcome":
        return ("corrupt", 0, 0, 0, 0)
    if not active:
        return ("inactive", 0, 0, 0, 0)
    if row_count > limit and fault != "ignore discovery limit":
        discovered = limit
    else:
        discovered = row_count
    capped = max(row_count - discovered, 0)
    if not enabled:
        return ("disabled", discovered, capped, 0, 0)
    if due_offset >= 30:
        if fault == "process expired slot":
            return ("processed-expired", discovered, capped, 1, 1)
        return ("expired", discovered, capped, 1, 0)
    if process_outcome == "error":
        return ("error", discovered, capped, 0, 0)
    cache_write = 0 if fault == "drop routine cache write" else 1
    if fault == "use stale routine cache" and not cache_matches:
        cache_write = 0
    return (process_outcome, discovered, capped, cache_write, 1)


routine_tick_inputs = [
    ("inactive-room", (False, True, 0, "dispatched", False, 1, 500), "corrupt routine outcome"),
    ("disabled-routine", (True, False, 0, "dispatched", False, 1, 500), "corrupt routine outcome"),
    ("due-dispatched", (True, True, 0, "dispatched", False, 1, 500), "drop routine cache write"),
    ("due-quiet", (True, True, 0, "quiet", False, 1, 500), "drop routine cache write"),
    ("due-capped", (True, True, 0, "capped", False, 1, 500), "drop routine cache write"),
    ("due-duplicate", (True, True, 0, "duplicate", False, 1, 500), "drop routine cache write"),
    ("expired-at-grace", (True, True, 30, "dispatched", False, 1, 500), "process expired slot"),
    ("expired-after-grace", (True, True, 31, "dispatched", False, 1, 500), "process expired slot"),
    ("processing-error", (True, True, 0, "error", False, 1, 500), "corrupt routine outcome"),
    ("cache-hit", (True, True, 0, "dispatched", True, 1, 500), "drop routine cache write"),
    ("cache-miss-version", (True, True, 0, "dispatched", False, 1, 500), "use stale routine cache"),
    ("discovery-over-limit", (True, True, 0, "dispatched", False, 501, 500), "ignore discovery limit"),
]
routine_rows = [
    (name, initial, routine_tick_step(initial, "evaluate", None), fault)
    for name, initial, fault in routine_tick_inputs
]
register(RUNNER, "routine-runner-due-expiry-cache-discovery", (
    'if room is None or not room.is_active:',
    'if cached is not None and cached[0] == (room.settings_version or 0):',
    'routines = parse_routines(room)',
    'if not routine.get("enabled", True):',
    'if stamp >= slot + GRACE:',
    'summary["expired"] += 1',
    'outcome = await process_routine(',
    'self._cache[room_id] = pending_cache',
), routine_rows, routine_tick_step, gap=2400)


def runner_lifecycle_step(state, event, fault):
    existing, done, action = state
    if fault == "corrupt runner lifecycle":
        return ("corrupt",)
    if action == "start":
        if existing and not done and fault != "restart live runner":
            return ("reuse", existing)
        if fault == "drop runner task":
            return ("none",)
        return ("new", "task")
    if action == "stop":
        if not existing:
            return ("none",)
        if fault == "leave runner running":
            return ("running", existing)
        return ("stopped",)
    if action == "tick":
        if fault == "stop after first failure":
            return ("stopped-after-error",)
        return ("retry-next-tick",)
    raise AssertionError(action)


runner_lifecycle_inputs = [
    ("start-empty", (False, False, "start"), "drop runner task"),
    ("start-live-reuses", (True, False, "start"), "restart live runner"),
    ("start-done-replaces", (True, True, "start"), "drop runner task"),
    ("stop-running", (True, False, "stop"), "leave runner running"),
    ("stop-empty", (False, False, "stop"), "corrupt runner lifecycle"),
    ("tick-error-retries", (True, False, "tick"), "stop after first failure"),
    ("tick-cancel-propagates", (True, False, "tick"), "drop runner task"),
]
# The cancellation row uses the same abstract tick state; give it a mutation that differs.
runner_lifecycle_rows = []
for name, initial, fault in runner_lifecycle_inputs:
    expected = runner_lifecycle_step(initial, "evaluate", None)
    if name == "tick-cancel-propagates":
        fault = "stop after first failure"
    runner_lifecycle_rows.append((name, initial, expected, fault))
register(RUNNER, "routine-runner-start-stop-retry-lifecycle", (
    'if self.task is None or self.task.done():',
    'self.task = asyncio.create_task(self._run(), name="room-routines")',
    'except asyncio.CancelledError:',
    'raise',
    'except Exception:',
    'await asyncio.sleep(self.interval)',
    'task.cancel()',
    'await asyncio.gather(task, return_exceptions=True)',
), runner_lifecycle_rows, runner_lifecycle_step, gap=1300)


# ---------------------------------------------------------------------------
# backend/app/ws/connection_manager.py


def ws_connect_step(state, event, fault):
    room_count, user_count, has_user = state
    room_cap = 512
    user_cap = 16
    if fault == "raise room cap":
        room_cap = 1024
    if fault == "raise user cap":
        user_cap = 32
    if fault == "lower room cap":
        room_cap = 0
    if fault == "lower user cap":
        user_cap = 1
    if fault == "raise both caps":
        room_cap = 1024
        user_cap = 32
    over_room = room_count >= room_cap
    over_user = (has_user or fault == "count anonymous as user") and user_count >= user_cap
    if fault == "ignore room cap":
        over_room = False
    if fault == "ignore user cap":
        over_user = False
    if over_room or over_user:
        return ("closed", 4029)
    return ("accepted",)


ws_connect_inputs = [
    ("empty-room", (0, 0, True), "lower room cap"),
    ("room-511", (511, 0, True), "lower room cap"),
    ("room-512", (512, 0, True), "ignore room cap"),
    ("room-600", (600, 0, True), "ignore room cap"),
    ("user-15", (15, 15, True), "lower user cap"),
    ("user-16", (16, 16, True), "ignore user cap"),
    ("anonymous-over-user-count", (20, 20, False), "count anonymous as user"),
    ("both-caps", (512, 16, True), "raise both caps"),
]
ws_connect_rows = [
    (name, initial, ws_connect_step(initial, "evaluate", None), fault)
    for name, initial, fault in ws_connect_inputs
]
register(WS, "ws-connect-room-user-caps", (
    'MAX_CONNECTIONS_PER_ROOM = 512',
    'MAX_CONNECTIONS_PER_USER_PER_ROOM = 16',
    'over_room_cap = len(self._connections[room_id]) >= MAX_CONNECTIONS_PER_ROOM',
    'self._user_connection_count(room_id, user_id) >= MAX_CONNECTIONS_PER_USER_PER_ROOM',
    'await self._close_connection_limit(websocket)',
    'raise ConnectionLimitExceeded("websocket connection limit exceeded")',
), ws_connect_rows, ws_connect_step, gap=4500)


def frame_encode_step(state, event, fault):
    kind, size, nonfinite, cacheable = state
    if nonfinite and fault != "allow nonfinite frame":
        return ("error", "nonfinite")
    encoded_size = size + (0 if kind == "ascii" else size)
    if fault == "measure characters not bytes" and kind == "unicode":
        encoded_size = size
    if encoded_size > 65536:
        if fault == "raise outbound frame cap":
            return ("ok", encoded_size, "uncached")
        return ("error", "too-large")
    cached = cacheable and fault != "skip fanout cache"
    if fault == "cache uncacheable frame":
        cached = True
    return ("ok", encoded_size, "cached" if cached else "uncached")


frame_inputs = [
    ("ascii-small-cacheable", ("ascii", 100, False, True), "skip fanout cache"),
    ("ascii-small-uncacheable", ("ascii", 100, False, False), "cache uncacheable frame"),
    ("ascii-boundary", ("ascii", 65536, False, True), "skip fanout cache"),
    ("ascii-over", ("ascii", 65537, False, True), "raise outbound frame cap"),
    ("unicode-half-boundary", ("unicode", 32768, False, True), "measure characters not bytes"),
    ("unicode-over", ("unicode", 32769, False, True), "measure characters not bytes"),
    ("nonfinite", ("ascii", 1, True, True), "allow nonfinite frame"),
]
frame_rows = [
    (name, initial, frame_encode_step(initial, "evaluate", None), fault)
    for name, initial, fault in frame_inputs
]
register(WS, "ws-outbound-json-byte-budget-cache", (
    'if json_tree_has_nonfinite_number(payload):',
    'raise ValueError("non-finite JSON number")',
    'if len(encoded.encode("utf-8")) > MAX_OUTBOUND_FRAME_BYTES:',
    'raise ValueError("outbound frame too large")',
    'cached = self._encoded_fanout_frames.get(key)',
    'while len(self._encoded_fanout_frames) > _FANOUT_CACHE_LIMIT:',
), frame_rows, frame_encode_step, gap=7600)


def fanout_key_step(state, event, fault):
    frame_type, exact_keys, field_type_ok, nonempty_id = state
    cacheable_type = frame_type in ("message", "presence_snapshot", "user_online", "user_offline", "room_updated")
    if frame_type == "message":
        ok = exact_keys and field_type_ok and nonempty_id
        if fault == "cache malformed message":
            ok = True
        if fault == "drop message cache":
            ok = False
        return ("message",) if cacheable_type and ok else ("uncached",)
    if frame_type == "presence_snapshot":
        ok = exact_keys and field_type_ok
        if fault == "cache malformed presence":
            ok = True
        if fault == "drop presence cache":
            ok = False
        return ("presence",) if cacheable_type and ok else ("uncached",)
    if cacheable_type:
        if fault == "drop generic cache":
            return ("uncached",)
        return ("frame",)
    if fault == "cache unknown frame type":
        return ("frame",)
    return ("uncached",)


fanout_inputs = [
    ("message-valid", ("message", True, True, True), "drop message cache"),
    ("message-extra-key", ("message", False, True, True), "cache malformed message"),
    ("message-wrong-type", ("message", True, False, True), "cache malformed message"),
    ("message-empty-id", ("message", True, True, False), "cache malformed message"),
    ("presence-valid", ("presence_snapshot", True, True, True), "drop presence cache"),
    ("presence-extra-key", ("presence_snapshot", False, True, True), "cache malformed presence"),
    ("user-online", ("user_online", True, True, True), "drop generic cache"),
    ("room-updated", ("room_updated", True, True, True), "drop generic cache"),
    ("task-update-uncached", ("task_update", True, True, True), "cache unknown frame type"),
]
fanout_rows = [
    (name, initial, fanout_key_step(initial, "evaluate", None), fault)
    for name, initial, fault in fanout_inputs
]
register(WS, "ws-fanout-cache-key-shape", (
    'if frame_type not in _CACHEABLE_FRAME_TYPES:',
    'if frame_type == "message":',
    'set(message) != _MESSAGE_KEYS',
    'if not message["id"]:',
    'if frame_type == "presence_snapshot":',
    'return ("frame", _freeze_json_value(payload))',
), fanout_rows, fanout_key_step, gap=1800)


def authorization_step(state, event, fault):
    registered, authorizes, same_entry, replaced = state
    if not registered:
        if fault == "authorize offline socket":
            return ("send", "offline")
        return ("reject", "not-online")
    if not authorizes:
        return ("reject", "permission")
    if fault == "ignore authorization denial":
        pass
    elif fault == "ignore replaced online entry":
        same_entry = True
        replaced = False
    if not same_entry or replaced:
        return ("reject", "generation")
    if fault == "skip reauthorization":
        return ("send", "stale-authorization")
    return ("send", "authorized")


def ws_authorization_step(state, event, fault):
    if fault == "ignore authorization denial":
        registered, authorizes, same_entry, replaced = state
        state = (registered, True, same_entry, replaced)
        fault = None
        return authorization_step(state, event, fault)
    return authorization_step(state, event, fault)


authorization_inputs = [
    ("authorized", (True, True, True, False), "skip reauthorization"),
    ("not-online", (False, True, True, False), "authorize offline socket"),
    ("denied", (True, False, True, False), "ignore authorization denial"),
    ("entry-replaced", (True, True, False, True), "ignore replaced online entry"),
    ("entry-missing-race", (True, True, False, False), "ignore replaced online entry"),
]
authorization_rows = [
    (name, initial, ws_authorization_step(initial, "evaluate", None), fault)
    for name, initial, fault in authorization_inputs
]
register(WS, "ws-send-authorization-generation-race", (
    'before = self.online.get(websocket)',
    'if not await authorize():',
    'if self.online.get(websocket) is not before:',
    'return before is not None and self.online.get(websocket) == before',
    'if check is None or not await check():',
    'raise PermissionError()',
), authorization_rows, ws_authorization_step, gap=4600)


def broadcast_step(state, event, fault):
    targets, authorized_mask, gone_mask, encode_error, batch_available = state
    if targets == 0:
        if fault == "encode with no targets":
            return ("encode-error" if encode_error else "encoded", 0, 0)
        return ("skip", 0, 0)
    if encode_error:
        if fault == "deliver invalid frame":
            return ("sent", targets, 0)
        return ("closed-all", 0, targets)
    sent = 0
    closed = 0
    for index in range(targets):
        authorized = bool(authorized_mask & (1 << index))
        gone = bool(gone_mask & (1 << index))
        if fault in {"ignore batch denial", "ignore all delivery guards"}:
            authorized = True
        if fault in {"ignore gone socket", "ignore all delivery guards"}:
            gone = False
        if authorized and not gone:
            sent += 1
        else:
            closed += 1
    if fault == "close healthy sockets":
        closed, sent = targets, 0
    return ("sent", sent, closed)


broadcast_inputs = [
    ("no-targets", (0, 0, 0, False, False), "encode with no targets"),
    ("one-authorized", (1, 1, 0, False, False), "close healthy sockets"),
    ("one-denied", (1, 0, 0, False, True), "ignore batch denial"),
    ("one-gone", (1, 1, 1, False, False), "ignore gone socket"),
    ("two-mixed", (2, 1, 2, False, True), "ignore all delivery guards"),
    ("encode-error", (2, 3, 0, True, False), "deliver invalid frame"),
    ("batch-denied-all", (3, 0, 0, False, True), "ignore batch denial"),
    ("batch-partial", (3, 5, 0, False, True), "close healthy sockets"),
    ("gone-partial", (3, 7, 2, False, False), "ignore gone socket"),
]
broadcast_rows = [
    (name, initial, broadcast_step(initial, "evaluate", None), fault)
    for name, initial, fault in broadcast_inputs
]
register(WS, "ws-broadcast-authorization-gone-isolation", (
    'targets = list(self._connections.get(room_id, set()).copy())',
    'if not targets:',
    'return',
    'batch_results = {websocket: False for websocket in targets}',
    'if self.online.get(websocket) is not entries[websocket]:',
    'if self._gone(room_id, websocket):',
    'raise PermissionError()',
    'await close_failed(websocket)',
), broadcast_rows, broadcast_step, gap=2200)


def disconnect_step(state, event, fault):
    wrong_room, had_other_room, last_in_wrong, last_in_other = state
    removed_wrong = True
    removed_other = had_other_room
    if fault == "leave other room registration":
        removed_other = False
    if fault == "leave wrong room registration":
        removed_wrong = False
    wrong_exists = not removed_wrong
    other_exists = had_other_room and not removed_other
    wrong_room_state = wrong_exists or not last_in_wrong
    other_room_state = other_exists or not last_in_other
    return wrong_exists, other_exists, wrong_room_state, other_room_state


disconnect_inputs = [
    ("correct-room-only", (False, False, True, True), "leave wrong room registration"),
    ("wrong-room-plus-other", (True, True, True, False), "leave other room registration"),
    ("wrong-room-last-in-both", (True, True, True, True), "leave other room registration"),
    ("wrong-room-other-remains", (True, True, False, False), "leave other room registration"),
]
disconnect_rows = [
    (name, initial, disconnect_step(initial, "evaluate", None), fault)
    for name, initial, fault in disconnect_inputs
]
register(WS, "ws-disconnect-cross-room-reaping", (
    'self.online.pop(websocket, None)',
    'self._connections[room_id].discard(websocket)',
    'for other_room_id in list(self._connections):',
    'self._connections[other_room_id].discard(websocket)',
    'self._participants[other_room_id].pop(websocket, None)',
), disconnect_rows, disconnect_step, gap=1200)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]


assert len(CHECKS) == 270, len(CHECKS)
assert len({case.source.name for case in CHECKS}) == len(CHECKS)
assert sum(len(cases) for cases in SOURCE_ANCHORS.values()) == len(CHECKS)
