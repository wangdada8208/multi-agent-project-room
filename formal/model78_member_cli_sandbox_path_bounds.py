"""Model 78 — member CLI sandbox and path boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave135a-member-cli-sandbox-path-boundary"

CASE_ORDER = (
    "win32-binary-dir-absolute",
    "win32-path-entries-trimmed-absolute-only",
    "posix-path-entries-absolute-deduped",
    "minimal-env-passthrough-closed",
    "posix-system-paths-closed",
    "claude-child-env-keyset-closed",
    "codex-child-env-keyset-closed",
    "gemini-child-env-keyset-closed",
    "read-loop-max-plus-one-failclosed",
    "output-file-nofollow-regular-single-link",
    "claude-argv-safe-automation-shape",
    "codex-argv-readonly-ephemeral-stdin",
    "script-targets-shebang-16k-absolute-exec",
    "toolchain-depth3-excludes-system-home-root",
    "pathinside-relativity-closed",
    "arg0-scan-bounded",
    "arg0-target-root-or-vendor-only",
    "home-mask-literal-and-realpath",
    "bwrap-fixed-namespace-order",
    "bwrap-home-mask-before-ro-openings",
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
    "win32-binary-dir-absolute": ("Windows child PATH includes the executable directory only when the executable path is absolute", ("guard:win32-binary-dir-absolute", "boundary:closed"), ("guard-broken:win32-binary-dir-absolute", "risk:win32-binary-dir-absolute-boundary-broken")),
    "win32-path-entries-trimmed-absolute-only": ("Windows parent PATH entries are split trimmed and accepted only as absolute paths", ("guard:win32-path-entries-trimmed-absolute-only", "boundary:closed"), ("guard-broken:win32-path-entries-trimmed-absolute-only", "risk:win32-path-entries-trimmed-absolute-only-boundary-broken")),
    "posix-path-entries-absolute-deduped": ("POSIX child PATH construction drops empty relative and duplicate directories", ("guard:posix-path-entries-absolute-deduped", "boundary:closed"), ("guard-broken:posix-path-entries-absolute-deduped", "risk:posix-path-entries-absolute-deduped-boundary-broken")),
    "minimal-env-passthrough-closed": ("minimal child environments pass through only the fixed non-secret baseline variable set", ("guard:minimal-env-passthrough-closed", "boundary:closed"), ("guard-broken:minimal-env-passthrough-closed", "risk:minimal-env-passthrough-closed-boundary-broken")),
    "posix-system-paths-closed": ("POSIX child PATH always ends with the fixed system executable directory fallback list", ("guard:posix-system-paths-closed", "boundary:closed"), ("guard-broken:posix-system-paths-closed", "risk:posix-system-paths-closed-boundary-broken")),
    "claude-child-env-keyset-closed": ("Claude child processes receive only PATH locale terminal and Anthropic credential variables", ("guard:claude-child-env-keyset-closed", "boundary:closed"), ("guard-broken:claude-child-env-keyset-closed", "risk:claude-child-env-keyset-closed-boundary-broken")),
    "codex-child-env-keyset-closed": ("Codex child processes receive only PATH locale terminal OpenAI and CODEX_HOME variables", ("guard:codex-child-env-keyset-closed", "boundary:closed"), ("guard-broken:codex-child-env-keyset-closed", "risk:codex-child-env-keyset-closed-boundary-broken")),
    "gemini-child-env-keyset-closed": ("Gemini child processes receive only PATH locale terminal and GEMINI_API_KEY variables", ("guard:gemini-child-env-keyset-closed", "boundary:closed"), ("guard-broken:gemini-child-env-keyset-closed", "risk:gemini-child-env-keyset-closed-boundary-broken")),
    "read-loop-max-plus-one-failclosed": ("bounded UTF-8 reads allocate one sentinel byte and fail closed as soon as the limit is exceeded", ("guard:read-loop-max-plus-one-failclosed", "boundary:closed"), ("guard-broken:read-loop-max-plus-one-failclosed", "risk:read-loop-max-plus-one-failclosed-boundary-broken")),
    "output-file-nofollow-regular-single-link": ("Codex output files are opened no-follow and must be regular single-link files before reading", ("guard:output-file-nofollow-regular-single-link", "boundary:closed"), ("guard-broken:output-file-nofollow-regular-single-link", "risk:output-file-nofollow-regular-single-link-boundary-broken")),
    "claude-argv-safe-automation-shape": ("Claude noninteractive argv disables tools uses strict MCP config project settings and no session persistence", ("guard:claude-argv-safe-automation-shape", "boundary:closed"), ("guard-broken:claude-argv-safe-automation-shape", "risk:claude-argv-safe-automation-shape-boundary-broken")),
    "codex-argv-readonly-ephemeral-stdin": ("Codex argv uses exec read-only sandbox ephemeral mode sandbox cwd output file and stdin prompt marker", ("guard:codex-argv-readonly-ephemeral-stdin", "boundary:closed"), ("guard-broken:codex-argv-readonly-ephemeral-stdin", "risk:codex-argv-readonly-ephemeral-stdin-boundary-broken")),
    "script-targets-shebang-16k-absolute-exec": ("wrapper script exec discovery reads at most sixteen kibibytes requires a shebang and extracts only absolute exec targets", ("guard:script-targets-shebang-16k-absolute-exec", "boundary:closed"), ("guard-broken:script-targets-shebang-16k-absolute-exec", "risk:script-targets-shebang-16k-absolute-exec-boundary-broken")),
    "toolchain-depth3-excludes-system-home-root": ("toolchain mount discovery follows at most three wrapper levels and excludes root system and home-covering directories", ("guard:toolchain-depth3-excludes-system-home-root", "boundary:closed"), ("guard-broken:toolchain-depth3-excludes-system-home-root", "risk:toolchain-depth3-excludes-system-home-root-boundary-broken")),
    "pathinside-relativity-closed": ("path containment accepts the root itself or descendants while rejecting parent escapes and absolute relatives", ("guard:pathinside-relativity-closed", "boundary:closed"), ("guard-broken:pathinside-relativity-closed", "risk:pathinside-relativity-closed-boundary-broken")),
    "arg0-scan-bounded": ("Codex arg0 helper scanning is bounded to eight directories per root and thirty-two files per directory", ("guard:arg0-scan-bounded", "boundary:closed"), ("guard-broken:arg0-scan-bounded", "risk:arg0-scan-bounded-boundary-broken")),
    "arg0-target-root-or-vendor-only": ("arg0 helper symlink targets are exposed only when inside an allowed install root or the closed Codex vendor directory shape", ("guard:arg0-target-root-or-vendor-only", "boundary:closed"), ("guard-broken:arg0-target-root-or-vendor-only", "risk:arg0-target-root-or-vendor-only-boundary-broken")),
    "home-mask-literal-and-realpath": ("nonstandard home masking covers both the normalized literal path and its resolved realpath", ("guard:home-mask-literal-and-realpath", "boundary:closed"), ("guard-broken:home-mask-literal-and-realpath", "risk:home-mask-literal-and-realpath-boundary-broken")),
    "bwrap-fixed-namespace-order": ("bubblewrap argv begins with unshare-all shared network die-with-parent then read-only root proc dev and tmpfs masks in fixed order", ("guard:bwrap-fixed-namespace-order", "boundary:closed"), ("guard-broken:bwrap-fixed-namespace-order", "risk:bwrap-fixed-namespace-order-boundary-broken")),
    "bwrap-home-mask-before-ro-openings": ("every nonstandard home tmpfs mask is installed before any read-only opening is appended", ("guard:bwrap-home-mask-before-ro-openings", "boundary:closed"), ("guard-broken:bwrap-home-mask-before-ro-openings", "risk:bwrap-home-mask-before-ro-openings-boundary-broken")),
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
        action="commit the modeled Wave 135A member CLI sandbox and path boundary",
    )
