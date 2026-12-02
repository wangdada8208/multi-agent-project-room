"""Model 14: helper discovery cache, single-flight probes, and HTTP guards.

Grounded at 39dc89b in createHelperServer, guardHelperRequest, classify,
classifySeatWrite, sanitizeAssistantDiscoveryReport, and isLoopbackHostname.
Header classes are the outcomes of the production parsers, not raw strings.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

TTL_SECONDS = 3
MAX_WAITERS = 2
Request = Literal["ordinary", "fresh=1", "refresh=1"]
Report = Literal["allowlisted", "raw with private fields", "probe error"]
Disposition = Literal["cache", "start", "join"]
DiscoveryMutation = Literal[
    "none", "cache-error", "skip-sanitizer", "skip-fresh", "skip-refresh",
    "serve-expired", "skip-dedup",
]
GuardMutation = Literal["none", "skip-host", "skip-origin"]


@dataclass(frozen=True)
class CacheRead:
    request: Request
    disposition: Disposition
    ttl: int
    had_probe: bool


@dataclass(frozen=True)
class Discovery:
    ttl: int = 0
    cached: Report | None = None
    # Each entry is the number of requests awaiting the same probe promise.
    flights: tuple[int, ...] = ()
    last_read: CacheRead | None = None


REQUESTS: tuple[Request, ...] = ("ordinary", "fresh=1", "refresh=1")


def discover_steps(
    state: Discovery, mutation: DiscoveryMutation,
) -> Iterable[tuple[str, Discovery]]:
    if state.ttl:
        yield "Advance clock by 1 second", replace(state, ttl=state.ttl - 1, last_read=None)

    for request in REQUESTS:
        fresh = request != "ordinary"
        had_probe = bool(state.flights)
        if (request, mutation) in (("fresh=1", "skip-fresh"), ("refresh=1", "skip-refresh")):
            fresh = False
        if not fresh and state.cached is not None and (state.ttl > 0 or mutation == "serve-expired"):
            yield f"GET /api/discover ({request}): serve cache", replace(
                state, last_read=CacheRead(request, "cache", state.ttl, had_probe),
            )
        elif sum(state.flights) < MAX_WAITERS:
            if had_probe and mutation != "skip-dedup":
                flights = (*state.flights[:-1], state.flights[-1] + 1)
                disposition: Disposition = "join"
            else:
                flights = (*state.flights, 1)
                disposition = "start"
            yield f"GET /api/discover ({request}): {disposition} probe", replace(
                state, flights=flights, last_read=CacheRead(request, disposition, state.ttl, had_probe),
            )

    for index, waiters in enumerate(state.flights):
        remaining = state.flights[:index] + state.flights[index + 1:]
        report: Report = "raw with private fields" if mutation == "skip-sanitizer" else "allowlisted"
        yield f"Probe resolves with raw report; {waiters} awaiter(s) receive {report}", Discovery(
            ttl=TTL_SECONDS, cached=report, flights=remaining,
        )
        failed = replace(state, flights=remaining, last_read=None)
        if mutation == "cache-error":
            failed = replace(failed, ttl=TTL_SECONDS, cached="probe error")
        yield f"Probe rejects; {waiters} awaiter(s) receive 500 discover_failed", failed


def reads_follow_cache_policy(state: Discovery) -> bool:
    read = state.last_read
    if read is None:
        return True
    if read.request == "ordinary" and read.ttl > 0:
        return read.disposition == "cache"
    # A forced refresh can join whichever probe is already pending.
    return read.disposition == ("join" if read.had_probe else "start")


Route = Literal[
    "GET /api/discover", "GET /api/seats", "POST /api/seats via ticket", "POST /api/seats via local",
    "OPTIONS /api/discover", "OPTIONS /api/seats",
]
Host = Literal["loopback", "outside allowlist", "absent"]
Origin = Literal["absent", "loopback", "configured Hub", "outside allowlist"]
ROUTES: tuple[Route, ...] = (
    "GET /api/discover", "GET /api/seats", "POST /api/seats via ticket", "POST /api/seats via local",
    "OPTIONS /api/discover", "OPTIONS /api/seats",
)
HOSTS: tuple[Host, ...] = ("loopback", "outside allowlist", "absent")
ORIGINS: tuple[Origin, ...] = ("absent", "loopback", "configured Hub", "outside allowlist")


@dataclass(frozen=True)
class GuardDecision:
    route: Route
    host: Host
    origin: Origin
    owner_header: bool
    admitted: bool


def guard_steps(
    state: GuardDecision | None, mutation: GuardMutation,
) -> Iterable[tuple[str, GuardDecision]]:
    if state is not None:
        return
    for route, host, origin, owner_header in product(ROUTES, HOSTS, ORIGINS, (False, True)):
        admitted = host == "loopback" or mutation == "skip-host"
        if route == "POST /api/seats via local":
            admitted = admitted and owner_header and origin in ("absent", "loopback")
        else:
            admitted = admitted and (origin != "outside allowlist" or mutation == "skip-origin")
        decision = GuardDecision(route, host, origin, owner_header, admitted)
        outcome = "admitted by guard" if admitted else "403"
        yield f"{route}, Host={host}, Origin={origin}, owner header={owner_header}: {outcome}", decision


def forbidden_headers_rejected(state: GuardDecision | None) -> bool:
    return (
        state is None
        or not state.admitted
        or (state.host == "loopback" and state.origin != "outside allowlist")
    )


def format_discovery(state: Discovery) -> str:
    read = ""
    if state.last_read is not None:
        read = f", {state.last_read.request} -> {state.last_read.disposition}"
    return f"cache={state.cached}, ttl={state.ttl}s, probe waiters={state.flights}{read}"


def run_checks(*, mutate: bool = False):
    rules = (
        ("rejected probes never enter the cache", lambda state: state.cached != "probe error", ("cache-error",)),
        ("cache holds only allowlisted reports", lambda state: state.cached in (None, "allowlisted"), ("skip-sanitizer",)),
        ("ordinary hot reads use cache; refreshes and misses use the probe", reads_follow_cache_policy,
         ("skip-fresh", "skip-refresh", "serve-expired")),
        ("all concurrent misses share one probe", lambda state: len(state.flights) <= 1, ("skip-dedup",)),
    )
    checks = []
    for invariant, holds, mutations in rules:
        for mutation in mutations if mutate else ("none",):
            result = bfs_check(
                model="helper-discover-cache" if mutation == "none" else f"helper-discover-cache/{mutation}",
                invariant=invariant,
                initial=(Discovery(),),
                successors=lambda state: discover_steps(state, mutation),
                holds=holds,
            )
            checks.append((result, format_discovery, "counterexample" if mutate else "proved"))

    for guard_mutation in ("skip-origin", "skip-host") if mutate else ("none",):
        result = bfs_check(
            model="helper-discover-seat-guard" if guard_mutation == "none" else f"helper-discover-seat-guard/{guard_mutation}",
            invariant="non-allowlisted Host or Origin never passes the guard",
            initial=(None,),
            successors=lambda state: guard_steps(state, guard_mutation),
            holds=forbidden_headers_rejected,
        )
        checks.append((result, str, "counterexample" if mutate else "proved"))
    return checks
