"""Model 77 — Wave 129D assistant discovery and seat-supervisor boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave134a-assistant-discovery-supervisor-boundary"

CASE_ORDER = (
    "search-dirs-require-absolute",
    "windows-dir-key-normalized",
    "expanded-path-relative-filtered",
    "discovery-injected-dirs-deduped",
    "discovery-probe-process-group-kill",
    "discovery-version-output-cap-kills",
    "claude-desktop-cli-binary-separated",
    "devin-login-markers-platform-split",
    "home-path-platform-gate",
    "login-marker-platform-and-path-gate",
    "codex-sandbox-missing-unknown",
    "magpie-managed-cli-promoted-no-duplicate",
    "process-group-alive-negative-pid",
    "terminate-tree-group-before-child",
    "discard-cancelled-child-bounded-cleanup",
    "spawn-detached-ipc-private-env",
    "seat-restart-backoff-exponential-capped",
    "process-alive-eperm-treated-alive",
    "stop-process-group-term-kill-reap",
    "reap-group-waits-then-kills",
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
    "search-dirs-require-absolute": ("assistant discovery drops empty duplicate and non-absolute search directories before probing", ("guard:search-dirs-require-absolute", "boundary:closed"), ("guard-broken:search-dirs-require-absolute", "risk:search-dirs-require-absolute-boundary-broken")),
    "windows-dir-key-normalized": ("Windows assistant search directory keys normalize separators case and trailing slashes", ("guard:windows-dir-key-normalized", "boundary:closed"), ("guard-broken:windows-dir-key-normalized", "risk:windows-dir-key-normalized-boundary-broken")),
    "expanded-path-relative-filtered": ("expanded helper PATH construction accepts only absolute directories", ("guard:expanded-path-relative-filtered", "boundary:closed"), ("guard-broken:expanded-path-relative-filtered", "risk:expanded-path-relative-filtered-boundary-broken")),
    "discovery-injected-dirs-deduped": ("even caller-injected discovery search directories pass through the absolute-path dedupe boundary", ("guard:discovery-injected-dirs-deduped", "boundary:closed"), ("guard-broken:discovery-injected-dirs-deduped", "risk:discovery-injected-dirs-deduped-boundary-broken")),
    "discovery-probe-process-group-kill": ("assistant version probes terminate the child process group with SIGTERM then bounded SIGKILL", ("guard:discovery-probe-process-group-kill", "boundary:closed"), ("guard-broken:discovery-probe-process-group-kill", "risk:discovery-probe-process-group-kill-boundary-broken")),
    "discovery-version-output-cap-kills": ("oversized assistant version output terminates the probe instead of growing memory without bound", ("guard:discovery-version-output-cap-kills", "boundary:closed"), ("guard-broken:discovery-version-output-cap-kills", "risk:discovery-version-output-cap-kills-boundary-broken")),
    "claude-desktop-cli-binary-separated": ("Claude Desktop detection uses its own binary and no Claude CLI credential marker", ("guard:claude-desktop-cli-binary-separated", "boundary:closed"), ("guard-broken:claude-desktop-cli-binary-separated", "risk:claude-desktop-cli-binary-separated-boundary-broken")),
    "devin-login-markers-platform-split": ("Devin credential markers are split between POSIX data home and Windows roaming AppData", ("guard:devin-login-markers-platform-split", "boundary:closed"), ("guard-broken:devin-login-markers-platform-split", "risk:devin-login-markers-platform-split-boundary-broken")),
    "home-path-platform-gate": ("home-relative probe paths are gated to the platform that can validly contain them", ("guard:home-path-platform-gate", "boundary:closed"), ("guard-broken:home-path-platform-gate", "risk:home-path-platform-gate-boundary-broken")),
    "login-marker-platform-and-path-gate": ("CLI agent login markers must pass both explicit platform and home-path platform gates", ("guard:login-marker-platform-and-path-gate", "boundary:closed"), ("guard-broken:login-marker-platform-and-path-gate", "risk:login-marker-platform-and-path-gate-boundary-broken")),
    "codex-sandbox-missing-unknown": ("Codex readiness becomes unknown when its platform filesystem sandbox is unavailable", ("guard:codex-sandbox-missing-unknown", "boundary:closed"), ("guard-broken:codex-sandbox-missing-unknown", "risk:codex-sandbox-missing-unknown-boundary-broken")),
    "magpie-managed-cli-promoted-no-duplicate": ("Magpie-managed CLI agents are promoted without emitting duplicate gateway seats", ("guard:magpie-managed-cli-promoted-no-duplicate", "boundary:closed"), ("guard-broken:magpie-managed-cli-promoted-no-duplicate", "risk:magpie-managed-cli-promoted-no-duplicate-boundary-broken")),
    "process-group-alive-negative-pid": ("process-group liveness uses a positive child pid to probe the negative process-group id", ("guard:process-group-alive-negative-pid", "boundary:closed"), ("guard-broken:process-group-alive-negative-pid", "risk:process-group-alive-negative-pid-boundary-broken")),
    "terminate-tree-group-before-child": ("member tree termination signals the negative process group before falling back to the direct child", ("guard:terminate-tree-group-before-child", "boundary:closed"), ("guard-broken:terminate-tree-group-before-child", "risk:terminate-tree-group-before-child-boundary-broken")),
    "discard-cancelled-child-bounded-cleanup": ("discarded cancelled children receive SIGTERM bounded SIGKILL pipe destruction and exit cleanup", ("guard:discard-cancelled-child-bounded-cleanup", "boundary:closed"), ("guard-broken:discard-cancelled-child-bounded-cleanup", "risk:discard-cancelled-child-bounded-cleanup-boundary-broken")),
    "spawn-detached-ipc-private-env": ("member seats spawn with constructed environment seat cwd IPC pipes and a non-Windows detached process group", ("guard:spawn-detached-ipc-private-env", "boundary:closed"), ("guard-broken:spawn-detached-ipc-private-env", "risk:spawn-detached-ipc-private-env-boundary-broken")),
    "seat-restart-backoff-exponential-capped": ("the default seat crash restart delay doubles from two seconds and is capped at one minute before scheduling", ("guard:seat-restart-backoff-exponential-capped", "boundary:closed"), ("guard-broken:seat-restart-backoff-exponential-capped", "risk:seat-restart-backoff-exponential-capped-boundary-broken")),
    "process-alive-eperm-treated-alive": ("process liveness rejects nonpositive ids treats EPERM as alive and uses signal-zero probing", ("guard:process-alive-eperm-treated-alive", "boundary:closed"), ("guard-broken:process-alive-eperm-treated-alive", "risk:process-alive-eperm-treated-alive-boundary-broken")),
    "stop-process-group-term-kill-reap": ("seat stop uses group SIGTERM bounded SIGKILL escalation reaping and pipe destruction", ("guard:stop-process-group-term-kill-reap", "boundary:closed"), ("guard-broken:stop-process-group-term-kill-reap", "risk:stop-process-group-term-kill-reap-boundary-broken")),
    "reap-group-waits-then-kills": ("process-group reaping waits only until its deadline before final SIGKILL escalation", ("guard:reap-group-waits-then-kills", "boundary:closed"), ("guard-broken:reap-group-waits-then-kills", "risk:reap-group-waits-then-kills-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model77[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 134A assistant discovery and seat-supervisor boundary",
    )
