"""Model 62 — Wave 114B per-loop Redis rate-limit registry and bucket keys.

Grounding: ``backend/app/auth/rate_limit.py`` keeps async Redis clients and
async locks in weak registries keyed by the running event loop.  The legacy
``_redis_async_client``/``_redis_async_loop`` pair is only a compatibility
mirror for older tests and callers.  Tripping the breaker clears the whole
per-loop registry, and ``backend/app/auth/rate_limit_proxy.py`` canonicalizes
IP literals while hashing non-IP forwarded hosts into bounded bucket keys.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import ipaddress
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114b-rate-limit-loop-registry-canonical-ip-boundary"

CASES = (
    "client-alternating-loops",
    "client-repeat-same-loop",
    "client-concurrent-same-loop",
    "client-trip-after-two-loops",
    "client-failed-first-ping",
    "client-open-before-cooloff",
    "client-open-after-cooloff",
    "client-closer-error",
    "client-legacy-none-stale",
    "key-ipv6-forms",
    "key-ipv4-repeat",
    "key-hostname-long",
    "key-hostname-unicode",
    "key-deterministic-repeat",
)
CLIENT_CASES = frozenset(case for case in CASES if case.startswith("client-"))


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    registry: tuple[tuple[str, str], ...] = ()
    requests: tuple[tuple[str, str], ...] = ()
    created: tuple[str, ...] = ()
    lock_uses: tuple[tuple[str, str], ...] = ()
    breaker: str = "closed"
    legacy_client: str = ""
    legacy_loop: str = ""
    ping_count: int = 0
    key_first: str = ""
    key_second: str = ""
    host_exposed: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _canonical_bucket(host: str, mutation: str, *, second: bool = False) -> str:
    if mutation == "nondeterministic-bucket" and second:
        return "xff:" + "f" * 32
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if mutation == "raw-host-bucket":
            return host
        digest = hashlib.sha256(host.encode("utf-8", "surrogatepass")).hexdigest()[:32]
        return f"xff:{digest}"
    if mutation == "preserve-ipv6-spelling" and ":" in host:
        return host
    if mutation == "hash-ip-literals":
        digest = hashlib.sha256(host.encode("utf-8", "surrogatepass")).hexdigest()[:32]
        return f"xff:{digest}"
    return str(ip)


def _key_result(case: str, mutation: str) -> dict:
    if case == "key-ipv6-forms":
        expanded = "2001:0db8:0000:0000:0000:ff00:0042:8329"
        upper = "2001:0DB8:0000:0000:0000:FF00:0042:8329"
        first = _canonical_bucket(expanded, mutation)
        second = _canonical_bucket(upper, mutation, second=True)
    elif case == "key-ipv4-repeat":
        first = _canonical_bucket("192.0.2.44", mutation)
        second = _canonical_bucket(first, mutation, second=True)
    elif case == "key-hostname-long":
        host = "very-long-forwarded-host-name-that-must-not-be-a-key.example.internal"
        first = _canonical_bucket(host, mutation)
        second = _canonical_bucket(host, mutation, second=True)
    elif case == "key-hostname-unicode":
        host = "客户-例子.内部"
        first = _canonical_bucket(host, mutation)
        second = _canonical_bucket(host, mutation, second=True)
    else:
        host = "deterministic-client.example"
        first = _canonical_bucket(host, mutation)
        second = _canonical_bucket(host, mutation, second=True)
    return {
        "terminal": True,
        "key_first": first,
        "key_second": second,
        "host_exposed": first.startswith("very-long") or first.startswith("客户"),
        "events": ("canonicalize-client-hop",),
    }


def _client_result(case: str, mutation: str) -> dict:
    events: list[str] = []
    registry: dict[str, str] = {}
    requests: list[tuple[str, str]] = []
    created: list[str] = []
    lock_uses: list[tuple[str, str]] = []
    breaker = "open" if case in {"client-open-before-cooloff", "client-open-after-cooloff"} else "closed"
    legacy_client = ""
    legacy_loop = ""
    ping_count = 0

    def clear_registry(reason: str) -> None:
        events.append("registry-lock-acquire")
        events.append(f"clear-registry-{reason}")
        registry.clear()
        events.append("registry-lock-release")

    def remember(loop: str, client: str) -> None:
        nonlocal legacy_client, legacy_loop
        if mutation == "registry-write-outside-lock":
            events.append("mutation-registry-write-outside-lock")
        else:
            events.append("registry-lock-acquire")
        if mutation == "overwrite-first-loop-entry" and loop == "B":
            registry.pop("A", None)
            events.append("mutation-overwrite-first-loop-entry")
        registry[loop] = client
        events.append(f"registry-write-{loop}-{client}")
        if mutation != "registry-write-outside-lock":
            events.append("registry-lock-release")
        legacy_client = client
        legacy_loop = loop

    def trip(*, initiated_by: str = "", close_error: bool = False) -> None:
        nonlocal breaker, legacy_client, legacy_loop
        if close_error:
            events.append("client-close-raises")
            if mutation == "closer-error-aborts-trip":
                events.append("mutation-close-error-aborts-breaker-trip")
                return
        breaker = "open"
        events.append("breaker-trips-open")
        if mutation == "trip-keeps-other-loop-registry":
            doomed = initiated_by or next(iter(registry), "")
            registry.pop(doomed, None)
            events.append("mutation-trip-clears-only-current-loop")
        else:
            clear_registry("breaker-trip")
        if mutation == "trip-keeps-legacy":
            events.append("mutation-legacy-client-survives-trip")
        else:
            legacy_client = ""
            legacy_loop = ""
            events.append("legacy-client-and-loop-cleared")

    def get_client(loop: str, *, fail_ping: bool = False) -> str:
        nonlocal breaker, ping_count
        if breaker == "open":
            if case == "client-open-before-cooloff" and mutation != "open-breaker-still-pings":
                events.append("breaker-open-before-cooloff-denies-probe")
                requests.append((loop, "none"))
                return "none"
            if case == "client-open-after-cooloff":
                if mutation == "cooldown-stays-open":
                    events.append("mutation-cooldown-leaves-breaker-open")
                    requests.append((loop, "none"))
                    return "none"
                breaker = "half-open"
                events.append("cooldown-flips-open-to-half-open-before-probe")
        if not legacy_client:
            if mutation == "keep-stale-registry-when-legacy-none" and registry.get(loop):
                stale = registry[loop]
                events.append("mutation-stale-registry-client-used-after-legacy-reset")
                requests.append((loop, stale))
                return stale
            clear_registry("legacy-client-empty")
        if mutation == "lookup-legacy-before-registry" and legacy_client:
            events.append("mutation-legacy-client-used-before-registry")
            requests.append((loop, legacy_client))
            return legacy_client
        events.append("registry-lock-acquire")
        events.append(f"registry-read-{loop}")
        existing = registry.get(loop)
        events.append("registry-lock-release")
        if existing and mutation != "recreate-per-request":
            events.append(f"reuse-{loop}-{existing}")
            requests.append((loop, existing))
            return existing

        lock_id = "shared" if mutation == "share-one-async-lock" else loop
        lock_uses.append((loop, lock_id))
        if mutation == "create-outside-loop-lock":
            events.append("mutation-client-created-before-loop-lock")
        events.append(f"loop-lock-acquire-{lock_id}")
        if mutation == "recreate-per-request" or not created or mutation != "share-client-across-loops":
            client = f"c{len(created) + 1}"
            created.append(client)
        else:
            client = created[0]
        events.append(f"create-client-{client}")
        ping_count += 1
        events.append(f"ping-{client}")
        if fail_ping:
            events.append("ping-fails")
            events.append(f"loop-lock-release-{lock_id}")
            if mutation == "failed-ping-keeps-closed":
                events.append("mutation-failed-ping-keeps-breaker-closed")
            else:
                trip(initiated_by=loop)
            requests.append((loop, "none"))
            return "none"
        remember(loop, client)
        events.append(f"loop-lock-release-{lock_id}")
        if breaker == "half-open":
            if mutation == "successful-probe-leaves-halfopen":
                events.append("mutation-successful-probe-leaves-half-open")
            else:
                breaker = "closed"
                events.append("successful-probe-closes-breaker")
        requests.append((loop, client))
        return client

    if case == "client-alternating-loops":
        for loop in ("A", "B", "A", "B"):
            get_client(loop)
    elif case == "client-repeat-same-loop":
        get_client("A")
        get_client("A")
    elif case == "client-concurrent-same-loop":
        if mutation == "skip-per-loop-lock":
            events.append("mutation-two-creators-enter-without-loop-lock")
            created.extend(("c1", "c2"))
            ping_count += 2
            registry["A"] = "c2"
            requests.extend((("A", "c1"), ("A", "c2")))
            lock_uses.extend((("A", "none"), ("A", "none")))
        else:
            events.extend((
                "loop-lock-acquire-A",
                "first-creator-creates-c1",
                "loop-lock-release-A",
                "second-creator-waits-on-loop-lock",
                "registry-read-A",
                "reuse-A-c1",
            ))
            created.append("c1")
            ping_count = 1
            registry["A"] = "c1"
            requests.extend((("A", "c1"), ("A", "c1")))
            lock_uses.extend((("A", "A"), ("A", "A")))
            legacy_client = "c1"
            legacy_loop = "A"
    elif case == "client-trip-after-two-loops":
        get_client("A")
        get_client("B")
        trip(initiated_by="A")
    elif case == "client-failed-first-ping":
        get_client("A", fail_ping=True)
    elif case in {"client-open-before-cooloff", "client-open-after-cooloff"}:
        get_client("A")
    elif case == "client-closer-error":
        get_client("A")
        trip(initiated_by="A", close_error=True)
    elif case == "client-legacy-none-stale":
        registry["A"] = "cold"
        events.append("preexisting-stale-registry-entry")
        legacy_client = ""
        legacy_loop = ""
        get_client("A")

    return {
        "terminal": True,
        "registry": tuple(sorted(registry.items())),
        "requests": tuple(requests),
        "created": tuple(created),
        "lock_uses": tuple(lock_uses),
        "breaker": breaker,
        "legacy_client": legacy_client,
        "legacy_loop": legacy_loop,
        "ping_count": ping_count,
        "events": tuple(events),
    }


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    result = _key_result(state.case, mutation) if state.case not in CLIENT_CASES else _client_result(state.case, mutation)
    yield "evaluate the Wave114B rate-limit boundary", replace(state, **result)


def fmt(s: S) -> str:
    return f"ratelimit[{s.case}, breaker={s.breaker}, created={len(s.created)}, registry={len(s.registry)}]"


def alternating_loops_create_distinct_clients(s: S) -> bool:
    return not s.terminal or s.case != "client-alternating-loops" or (
        len(s.created) == 2 and s.requests[0][1] != s.requests[1][1]
    )


def same_loop_repeat_reuses_one_client(s: S) -> bool:
    return not s.terminal or s.case != "client-repeat-same-loop" or (
        len(s.created) == 1 and s.requests == (("A", "c1"), ("A", "c1"))
    )


def second_loop_does_not_overwrite_first_loop_entry(s: S) -> bool:
    return not s.terminal or s.case != "client-alternating-loops" or dict(s.registry).get("A") == "c1"


def registry_writes_happen_under_the_registry_lock(s: S) -> bool:
    if not s.terminal or s.case not in CLIENT_CASES:
        return True
    depth = 0
    for event in s.events:
        if event == "registry-lock-acquire":
            depth += 1
        elif event == "registry-lock-release":
            depth = max(0, depth - 1)
        elif (event.startswith("registry-write-") or event.startswith("clear-registry-")) and depth == 0:
            return False
    return True


def client_creation_and_ping_happen_inside_that_loops_async_lock(s: S) -> bool:
    if not s.terminal or s.case not in CLIENT_CASES:
        return True
    for index, event in enumerate(s.events):
        if not (event.startswith("create-client-") or event.startswith("ping-c")):
            continue
        prefix = s.events[:index]
        acquired = [item for item in prefix if item.startswith("loop-lock-acquire-")]
        released = [item for item in prefix if item.startswith("loop-lock-release-")]
        if len(acquired) <= len(released):
            return False
    return "mutation-client-created-before-loop-lock" not in s.events


def different_loops_use_different_async_locks(s: S) -> bool:
    return not s.terminal or s.case != "client-alternating-loops" or (
        ("A", "A") in s.lock_uses and ("B", "B") in s.lock_uses
    )


def registry_lookup_remains_the_client_authority(s: S) -> bool:
    return not s.terminal or "mutation-legacy-client-used-before-registry" not in s.events


def empty_legacy_client_clears_stale_registry_before_probe(s: S) -> bool:
    if not s.terminal or s.case != "client-legacy-none-stale":
        return True
    try:
        clear = s.events.index("clear-registry-legacy-client-empty")
        ping = next(index for index, event in enumerate(s.events) if event.startswith("ping-c"))
    except (ValueError, StopIteration):
        return False
    return clear < ping and dict(s.registry).get("A") != "cold" and s.created == ("c1",)


def breaker_trip_clears_every_per_loop_registry_entry(s: S) -> bool:
    return not s.terminal or s.case != "client-trip-after-two-loops" or s.registry == ()


def breaker_trip_clears_the_legacy_client_mirror(s: S) -> bool:
    return not s.terminal or s.case != "client-trip-after-two-loops" or (
        not s.legacy_client and not s.legacy_loop
    )


def failed_ping_opens_breaker_and_returns_no_client(s: S) -> bool:
    return not s.terminal or s.case != "client-failed-first-ping" or (
        s.breaker == "open" and s.requests == (("A", "none"),)
    )


def open_breaker_before_cooloff_makes_no_ping(s: S) -> bool:
    return not s.terminal or s.case != "client-open-before-cooloff" or (
        s.ping_count == 0 and s.requests == (("A", "none"),)
    )


def cooled_open_breaker_flips_half_open_before_probing(s: S) -> bool:
    if not s.terminal or s.case != "client-open-after-cooloff":
        return True
    try:
        flip = s.events.index("cooldown-flips-open-to-half-open-before-probe")
        ping = next(index for index, event in enumerate(s.events) if event.startswith("ping-c"))
    except (ValueError, StopIteration):
        return False
    return flip < ping


def successful_half_open_probe_closes_breaker(s: S) -> bool:
    return not s.terminal or s.case != "client-open-after-cooloff" or s.breaker == "closed"


def close_failure_does_not_prevent_breaker_trip(s: S) -> bool:
    return not s.terminal or s.case != "client-closer-error" or (
        "client-close-raises" in s.events and s.breaker == "open" and s.registry == ()
    )


def concurrent_same_loop_creators_serialize_to_one_client(s: S) -> bool:
    return not s.terminal or s.case != "client-concurrent-same-loop" or (
        len(s.created) == 1 and s.requests == (("A", "c1"), ("A", "c1")) and s.ping_count == 1
    )


def ipv6_literals_canonicalize_to_one_lowercase_compressed_form(s: S) -> bool:
    expected = "2001:db8::ff00:42:8329"
    return not s.terminal or s.case != "key-ipv6-forms" or (s.key_first == expected and s.key_second == expected)


def ipv4_literals_remain_canonical_dotted_decimal_and_idempotent(s: S) -> bool:
    return not s.terminal or s.case != "key-ipv4-repeat" or (
        s.key_first == "192.0.2.44" and s.key_second == "192.0.2.44"
    )


def non_ip_hosts_are_hashed_into_bounded_xff_keys(s: S) -> bool:
    return not s.terminal or s.case not in {"key-hostname-long", "key-hostname-unicode"} or (
        s.key_first.startswith("xff:") and len(s.key_first) == 36 and not s.host_exposed
    )


def bucket_key_canonicalization_is_deterministic(s: S) -> bool:
    return not s.terminal or not s.case.startswith("key-") or s.key_first == s.key_second


SPECS = (
    ("alternating loops create distinct Redis clients", alternating_loops_create_distinct_clients),
    ("repeating one loop reuses one Redis client", same_loop_repeat_reuses_one_client),
    ("a second loop never overwrites the first loop registry entry", second_loop_does_not_overwrite_first_loop_entry),
    ("registry writes happen under the registry lock", registry_writes_happen_under_the_registry_lock),
    ("client creation and ping happen inside that loop's async lock", client_creation_and_ping_happen_inside_that_loops_async_lock),
    ("different loops use different async locks", different_loops_use_different_async_locks),
    ("registry lookup remains the client authority", registry_lookup_remains_the_client_authority),
    ("an empty legacy client clears stale registry entries before probing", empty_legacy_client_clears_stale_registry_before_probe),
    ("breaker trip clears every per-loop registry entry", breaker_trip_clears_every_per_loop_registry_entry),
    ("breaker trip clears the legacy client mirror", breaker_trip_clears_the_legacy_client_mirror),
    ("a failed ping opens the breaker and returns no client", failed_ping_opens_breaker_and_returns_no_client),
    ("an open breaker before cooloff makes no ping", open_breaker_before_cooloff_makes_no_ping),
    ("a cooled open breaker flips half-open before probing", cooled_open_breaker_flips_half_open_before_probing),
    ("a successful half-open probe closes the breaker", successful_half_open_probe_closes_breaker),
    ("close failure does not prevent breaker trip", close_failure_does_not_prevent_breaker_trip),
    ("concurrent same-loop creators serialize to one client", concurrent_same_loop_creators_serialize_to_one_client),
    ("IPv6 literals canonicalize to one lowercase compressed form", ipv6_literals_canonicalize_to_one_lowercase_compressed_form),
    ("IPv4 literals remain canonical dotted decimal and idempotent", ipv4_literals_remain_canonical_dotted_decimal_and_idempotent),
    ("non-IP hosts are hashed into bounded xff keys", non_ip_hosts_are_hashed_into_bounded_xff_keys),
    ("bucket-key canonicalization is deterministic", bucket_key_canonicalization_is_deterministic),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("share-client-across-loops", "mutation sharing one Redis client across loops reuses a pool on the wrong loop", alternating_loops_create_distinct_clients),
        ("recreate-per-request", "mutation recreating a client for every request breaks per-loop reuse", same_loop_repeat_reuses_one_client),
        ("overwrite-first-loop-entry", "mutation overwriting the first loop entry invalidates that loop's client", second_loop_does_not_overwrite_first_loop_entry),
        ("registry-write-outside-lock", "mutation writing the registry outside its lock reopens a cross-thread race", registry_writes_happen_under_the_registry_lock),
        ("create-outside-loop-lock", "mutation creating a client outside the loop lock reopens duplicate connection creation", client_creation_and_ping_happen_inside_that_loops_async_lock),
        ("share-one-async-lock", "mutation sharing one async lock across loops no longer represents per-loop serialization", different_loops_use_different_async_locks),
        ("lookup-legacy-before-registry", "mutation trusting the legacy mirror bypasses the per-loop registry", registry_lookup_remains_the_client_authority),
        ("keep-stale-registry-when-legacy-none", "mutation keeping stale entries after legacy reset reuses dead clients", empty_legacy_client_clears_stale_registry_before_probe),
        ("trip-keeps-other-loop-registry", "mutation clearing only the current loop leaves broken clients registered", breaker_trip_clears_every_per_loop_registry_entry),
        ("trip-keeps-legacy", "mutation keeping the legacy mirror after trip resurrects a broken client", breaker_trip_clears_the_legacy_client_mirror),
        ("failed-ping-keeps-closed", "mutation ignoring a failed ping keeps the breaker falsely closed", failed_ping_opens_breaker_and_returns_no_client),
        ("open-breaker-still-pings", "mutation probing while open defeats breaker cooloff", open_breaker_before_cooloff_makes_no_ping),
        ("cooldown-stays-open", "mutation refusing the cooled probe keeps the limiter unavailable", cooled_open_breaker_flips_half_open_before_probing),
        ("successful-probe-leaves-halfopen", "mutation leaving a successful probe half-open does not restore service", successful_half_open_probe_closes_breaker),
        ("closer-error-aborts-trip", "mutation letting close failure abort the trip leaves the breaker closed", close_failure_does_not_prevent_breaker_trip),
        ("skip-per-loop-lock", "mutation skipping the per-loop lock duplicates client creation", concurrent_same_loop_creators_serialize_to_one_client),
        ("preserve-ipv6-spelling", "mutation preserving IPv6 spelling fragments one client into many buckets", ipv6_literals_canonicalize_to_one_lowercase_compressed_form),
        ("hash-ip-literals", "mutation hashing IP literals loses canonical IP bucket identity", ipv4_literals_remain_canonical_dotted_decimal_and_idempotent),
        ("raw-host-bucket", "mutation using raw non-IP hosts creates unbounded attacker-controlled bucket keys", non_ip_hosts_are_hashed_into_bounded_xff_keys),
        ("nondeterministic-bucket", "mutation making bucket keys nondeterministic fragments rate-limit state", bucket_key_canonicalization_is_deterministic),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
