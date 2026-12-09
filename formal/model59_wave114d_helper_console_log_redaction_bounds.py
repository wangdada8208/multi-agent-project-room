"""Model 59 — Wave 114D helper console request and log-redaction boundaries.

Grounding: ``workers/xmtp-member/src/ownerConsole.ts`` rejects write methods
carrying any non-empty Transfer-Encoding before routing/body parsing, then
enforces numeric bounded Content-Length and sends Connection: close.
``workers/xmtp-member/src/up.ts`` logs only scrubbed, control-stripped error
text; restore continues after one bad seat and leaves paused seats stopped.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114d-helper-console-transfer-encoding-log-redaction-bounds"
CONSOLE = ("post-te", "post-te-gzip", "valid-post", "oversize-post", "bad-length-post")
LOG = ("exact-secret", "home-control", "bearer-token", "multi-seat", "paused-seat")
CASES = CONSOLE + LOG

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    close: bool = False
    routed: bool = False
    body_parsed: bool = False
    handler_runs: int = 0
    log_text: str = ""
    attempts: tuple[str, ...] = ()
    started_paused: bool = False
    events: tuple[str, ...] = ()

INITIAL = tuple(S(c) for c in CASES)


def _console(s: S, mutation: str) -> S:
    ev: list[str] = ["preflight"]
    status, close, routed, parsed, runs = 0, False, False, False, 0
    has_te = s.case in {"post-te", "post-te-gzip"}
    if has_te and mutation != "route-te":
        if mutation == "parse-body-first": ev.extend(("mutation-parse-body",)); parsed = True
        status, close = 400, mutation != "keep-open"
        ev.append("reject-transfer-encoding")
    elif s.case in {"oversize-post", "bad-length-post"} and mutation == "ignore-length":
        status, close, routed, parsed, runs = 204, True, True, True, 1
        ev.extend(("mutation-ignore-length", "parse-json-body", "write-route"))
    elif s.case == "oversize-post":
        status, close = 413, True; ev.append("reject-oversize-before-body")
    elif s.case == "bad-length-post":
        status, close = 400, True; ev.append("reject-invalid-content-length")
    elif s.case == "valid-post":
        if mutation == "block-valid-post": status, close = 400, True; ev.append("mutation-block-valid-post")
        else:
            status, close, routed, parsed, runs = 204, True, True, True, 1
            ev.extend(("parse-json-body", "write-route"))
    elif has_te:
        routed, parsed, runs, status, close = True, True, 1, 204, True
        ev.extend(("mutation-routed-transfer-encoding", "parse-json-body", "write-route"))
    return replace(s, terminal=True, status=status, close=close, routed=routed, body_parsed=parsed,
                   handler_runs=runs, events=tuple(ev))


def _log(s: S, mutation: str) -> S:
    attempts: tuple[str, ...] = ()
    text = ""
    started_paused = False
    if s.case == "exact-secret":
        secret = "secret-seat-token" if mutation == "leak-secret" else "[redacted]"
        text = f"未能恢复本机 XMTP 成员 seat-1 ({secret})"
    elif s.case == "home-control":
        home = "/home/alice" if mutation == "leak-home-control" else "~"
        ctl = "\n" if mutation == "leak-home-control" else " "
        text = f"未能恢复本机 XMTP 成员 seat-1 ({home}/state{ctl}x)"
    elif s.case == "bearer-token":
        token = "Bearer abcdef123456" if mutation == "miss-bearer" else "Bearer [redacted]"
        text = f"未能恢复本机 XMTP 成员 seat-1 ({token})"
    elif s.case == "multi-seat":
        attempts = ("seat-1",) if mutation == "stop-after-first" else ("seat-1", "seat-2")
    elif s.case == "paused-seat":
        attempts = ("seat-paused",)
        started_paused = mutation == "start-paused"
    return replace(s, terminal=True, log_text=text, attempts=attempts, started_paused=started_paused,
                   events=("logged",) if text else tuple(f"attempt-{x}" for x in attempts))


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal: return
    if s.case in CONSOLE:
        yield "preflight and route one helper console request", _console(s, mutation)
    else:
        yield "sanitize restore failures and continue seat supervision", _log(s, mutation)


def fmt(s: S) -> str:
    return f"helper-runtime[{s.case}, status={s.status}, close={s.close}, routed={s.routed}, log={s.log_text!r}]"


def te_write_rejected(s: S) -> bool:
    return not s.terminal or s.case not in {"post-te", "post-te-gzip"} or (s.status == 400 and not s.routed)

def rejection_closes_connection(s: S) -> bool:
    return not s.terminal or s.case not in {"post-te", "post-te-gzip", "oversize-post", "bad-length-post"} or (s.close and s.status in {400, 413})

def rejection_before_body_and_handler(s: S) -> bool:
    return not s.terminal or s.case not in {"post-te", "post-te-gzip"} or (not s.body_parsed and s.handler_runs == 0)

def valid_write_reaches_handler_once(s: S) -> bool:
    return not s.terminal or s.case != "valid-post" or (s.status == 204 and s.routed and s.body_parsed and s.handler_runs == 1)

def length_boundary_fails_closed(s: S) -> bool:
    return not s.terminal or s.case not in {"oversize-post", "bad-length-post"} or (s.status in {400, 413} and not s.routed and not s.body_parsed)

def exact_secrets_never_logged(s: S) -> bool:
    return not s.terminal or s.case != "exact-secret" or "secret-seat-token" not in s.log_text

def home_and_controls_never_logged(s: S) -> bool:
    return not s.terminal or s.case != "home-control" or ("/home/alice" not in s.log_text and not any(ord(c) < 32 and c not in " " for c in s.log_text))

def bearer_shapes_redacted(s: S) -> bool:
    return not s.terminal or s.case != "bearer-token" or "abcdef123456" not in s.log_text

def one_restore_failure_does_not_stop_others(s: S) -> bool:
    return not s.terminal or s.case != "multi-seat" or s.attempts == ("seat-1", "seat-2")

def paused_seats_left_stopped(s: S) -> bool:
    return not s.terminal or s.case != "paused-seat" or (s.attempts == ("seat-paused",) and not s.started_paused)

SPECS = (
    ("nonempty Transfer-Encoding write requests are rejected", te_write_rejected),
    ("console write rejections close the connection", rejection_closes_connection),
    ("Transfer-Encoding rejection happens before body parsing and route handling", rejection_before_body_and_handler),
    ("a valid bounded JSON write reaches the write handler exactly once", valid_write_reaches_handler_once),
    ("oversize or malformed Content-Length requests fail closed before parsing", length_boundary_fails_closed),
    ("exact seat secrets never reach restore failure logs", exact_secrets_never_logged),
    ("home paths and control characters never reach restore failure logs", home_and_controls_never_logged),
    ("Bearer token shapes are redacted from restore failure logs", bearer_shapes_redacted),
    ("one seat restore failure does not stop later seat restore attempts", one_restore_failure_does_not_stop_others),
    ("paused seats are left stopped during supervisor restore", paused_seats_left_stopped),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("route-te", "mutation routing Transfer-Encoding writes exposes chunked request smuggling", te_write_rejected),
        ("keep-open", "mutation keeping rejected connections open permits pipelined ambiguity", rejection_closes_connection),
        ("parse-body-first", "mutation parsing before Transfer-Encoding rejection accepts ambiguous framing", rejection_before_body_and_handler),
        ("block-valid-post", "mutation rejecting valid writes breaks the local console write boundary", valid_write_reaches_handler_once),
        ("ignore-length", "mutation ignoring length limits accepts oversized or malformed writes", length_boundary_fails_closed),
        ("leak-secret", "mutation skipping exact secret scrubbing writes credentials to local logs", exact_secrets_never_logged),
        ("leak-home-control", "mutation leaking home paths or controls exposes private paths and log injection", home_and_controls_never_logged),
        ("miss-bearer", "mutation missing bearer-shaped secrets leaks authorization material", bearer_shapes_redacted),
        ("stop-after-first", "mutation aborting restore after one failure drops unrelated healthy seats", one_restore_failure_does_not_stop_others),
        ("start-paused", "mutation starting paused seats violates the operator-controlled stop boundary", paused_seats_left_stopped),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
