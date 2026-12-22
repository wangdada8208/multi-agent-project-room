"""Model 78 — backend A2A SSE egress boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave135a-backend-a2a-sse-egress-boundary"

CASE_ORDER = (
    "agent-url-scheme-prefix-strict",
    "agent-url-userinfo-rejected-no-reflection",
    "agent-url-port-default-and-range-closed",
    "cloud-metadata-hostname-forbidden",
    "disallowed-ip-categories-closed",
    "cloud-metadata-ip-literals-exact",
    "local-allowlist-default-disabled",
    "local-allowlist-never-metadata",
    "forbidden-internal-suffixes-closed",
    "dns-every-record-fail-closed",
    "egress-caller-host-encoding-stripped",
    "redirect-responses-not-trusted",
    "compressed-responses-not-accepted",
    "bounded-response-strips-framing-headers",
    "wakeup-queue-coalesced-maxsize-one",
    "wakeup-nonpostgres-null-subscription",
    "wakeup-bus-loop-local-full-url-key",
    "wakeup-unsubscribe-removes-room-stops-last",
    "wakeup-unsubscribe-bounded-shielded-warning",
    "sweeper-single-named-task-cancel-gather",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    "agent-url-scheme-prefix-strict": ("agent card URLs are rejected unless the original stripped text starts with exactly http:// or https://", ("guard:agent-url-scheme-prefix-strict", "boundary:closed"), ("guard-broken:agent-url-scheme-prefix-strict", "risk:agent-url-scheme-prefix-strict-boundary-broken")),
    "agent-url-userinfo-rejected-no-reflection": ("agent card URLs reject username password or netloc userinfo with a fixed error that does not reflect credentials", ("guard:agent-url-userinfo-rejected-no-reflection", "boundary:closed"), ("guard-broken:agent-url-userinfo-rejected-no-reflection", "risk:agent-url-userinfo-rejected-no-reflection-boundary-broken")),
    "agent-url-port-default-and-range-closed": ("agent card ports default by scheme and explicit ports must remain in the closed one through 65535 range", ("guard:agent-url-port-default-and-range-closed", "boundary:closed"), ("guard-broken:agent-url-port-default-and-range-closed", "risk:agent-url-port-default-and-range-closed-boundary-broken")),
    "cloud-metadata-hostname-forbidden": ("exact cloud metadata hostnames are rejected before IP literal parsing or DNS resolution", ("guard:cloud-metadata-hostname-forbidden", "boundary:closed"), ("guard-broken:cloud-metadata-hostname-forbidden", "risk:cloud-metadata-hostname-forbidden-boundary-broken")),
    "disallowed-ip-categories-closed": ("target IP validation rejects loopback private link-local multicast reserved unspecified and non-global addresses", ("guard:disallowed-ip-categories-closed", "boundary:closed"), ("guard-broken:disallowed-ip-categories-closed", "risk:disallowed-ip-categories-closed-boundary-broken")),
    "cloud-metadata-ip-literals-exact": ("the cloud metadata IPv4 IPv6 and Alibaba literal addresses are rejected by exact value", ("guard:cloud-metadata-ip-literals-exact", "boundary:closed"), ("guard-broken:cloud-metadata-ip-literals-exact", "risk:cloud-metadata-ip-literals-exact-boundary-broken")),
    "local-allowlist-default-disabled": ("the local agent SSRF allowlist is disabled unless MAPR_A2A_ALLOW_LOCALHOST is an exact truthy value", ("guard:local-allowlist-default-disabled", "boundary:closed"), ("guard-broken:local-allowlist-default-disabled", "risk:local-allowlist-default-disabled-boundary-broken")),
    "local-allowlist-never-metadata": ("local allowlist entries that name cloud metadata endpoints are skipped under every configuration", ("guard:local-allowlist-never-metadata", "boundary:closed"), ("guard-broken:local-allowlist-never-metadata", "risk:local-allowlist-never-metadata-boundary-broken")),
    "forbidden-internal-suffixes-closed": ("internal DNS suffix policy is the closed local internal lan corp home and arpa suffix list", ("guard:forbidden-internal-suffixes-closed", "boundary:closed"), ("guard-broken:forbidden-internal-suffixes-closed", "risk:forbidden-internal-suffixes-closed-boundary-broken")),
    "dns-every-record-fail-closed": ("DNS resolution rejects the host when any resolved record is disallowed instead of accepting a mixed answer set", ("guard:dns-every-record-fail-closed", "boundary:closed"), ("guard-broken:dns-every-record-fail-closed", "risk:dns-every-record-fail-closed-boundary-broken")),
    "egress-caller-host-encoding-stripped": ("caller-supplied egress headers cannot control Host or Accept-Encoding because both names are stripped case-insensitively", ("guard:egress-caller-host-encoding-stripped", "boundary:closed"), ("guard-broken:egress-caller-host-encoding-stripped", "risk:egress-caller-host-encoding-stripped-boundary-broken")),
    "redirect-responses-not-trusted": ("pinned agent HTTP responses in the three hundred range fail closed as untrusted redirects", ("guard:redirect-responses-not-trusted", "boundary:closed"), ("guard-broken:redirect-responses-not-trusted", "risk:redirect-responses-not-trusted-boundary-broken")),
    "compressed-responses-not-accepted": ("agent responses carrying any non-identity content encoding fail closed even after identity-only egress headers", ("guard:compressed-responses-not-accepted", "boundary:closed"), ("guard-broken:compressed-responses-not-accepted", "risk:compressed-responses-not-accepted-boundary-broken")),
    "bounded-response-strips-framing-headers": ("materialized agent responses enforce the one MiB ceiling and strip content length encoding and transfer framing before returning", ("guard:bounded-response-strips-framing-headers", "boundary:closed"), ("guard-broken:bounded-response-strips-framing-headers", "risk:bounded-response-strips-framing-headers-boundary-broken")),
    "wakeup-queue-coalesced-maxsize-one": ("A2A wakeup subscriptions use a maxsize-one queue and a full queue drops only duplicate coalesced wakeups", ("guard:wakeup-queue-coalesced-maxsize-one", "boundary:closed"), ("guard-broken:wakeup-queue-coalesced-maxsize-one", "risk:wakeup-queue-coalesced-maxsize-one-boundary-broken")),
    "wakeup-nonpostgres-null-subscription": ("missing rooms malformed URLs and non-PostgreSQL backends all use the NullWakeupSubscription fallback", ("guard:wakeup-nonpostgres-null-subscription", "boundary:closed"), ("guard-broken:wakeup-nonpostgres-null-subscription", "risk:wakeup-nonpostgres-null-subscription-boundary-broken")),
    "wakeup-bus-loop-local-full-url-key": ("A2A wakeup buses are loop-local weak references keyed by the full unredacted database URL", ("guard:wakeup-bus-loop-local-full-url-key", "boundary:closed"), ("guard-broken:wakeup-bus-loop-local-full-url-key", "risk:wakeup-bus-loop-local-full-url-key-boundary-broken")),
    "wakeup-unsubscribe-removes-room-stops-last": ("unsubscribe discards the exact subscription removes empty room sets and stops PostgreSQL wakeup after the last subscriber", ("guard:wakeup-unsubscribe-removes-room-stops-last", "boundary:closed"), ("guard-broken:wakeup-unsubscribe-removes-room-stops-last", "risk:wakeup-unsubscribe-removes-room-stops-last-boundary-broken")),
    "wakeup-unsubscribe-bounded-shielded-warning": ("SSE wakeup unsubscribe is shielded for at most two seconds and cleanup failure is reduced to a fixed warning", ("guard:wakeup-unsubscribe-bounded-shielded-warning", "boundary:closed"), ("guard-broken:wakeup-unsubscribe-bounded-shielded-warning", "risk:wakeup-unsubscribe-bounded-shielded-warning-boundary-broken")),
    "sweeper-single-named-task-cancel-gather": ("the SSE quota sweeper starts at most one named task and stop cancels then gathers that exact task", ("guard:sweeper-single-named-task-cancel-gather", "boundary:closed"), ("guard-broken:sweeper-single-named-task-cancel-gather", "risk:sweeper-single-named-task-cancel-gather-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model78[{s.case}, facts={s.facts}, outcome={s.outcome}]"


SPECS = declarative_specs(CASES, CASE_ORDER)


def run_checks(*, mutate: bool = False):
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=declarative_variants(CASES, CASE_ORDER),
        mutate=mutate,
        action="commit the modeled Wave 135A backend A2A SSE egress boundary",
    )
