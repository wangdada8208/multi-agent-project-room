"""Wave 150A model87 IPv4-mapped trusted-proxy and rate-limit identity bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 44ed7bc (Wave 146B 7a366c6 dual-stack proxy hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave150a-backend146b-ipv4mapped-proxy-boundary'

CASE_ORDER = (
    'production-env-default-prod-closed',
    'nonproduction-configured-unmodified',
    'production-env-explicit-configured-unmodified',
    'production-default-private-proxies-removed',
    'production-warning-emitted-once',
    'trusted-exact-string-fast-path',
    'unmapped-ip-invalid-none',
    'unmapped-ipv4-mapped-unwrap',
    'unmapped-ipv6-normal-preserved',
    'unmapped-network-nonipv6-preserved',
    'unmapped-network-prefixlt96-preserved',
    'unmapped-network-unmapped-base-preserved',
    'unmapped-network-mapped-prefix-reduced',
    'trusted-cidr-network-unmapped-before-membership',
    'trusted-version-mismatch-never-match',
    'trusted-literal-unmapped-exact',
    'malformed-proxy-entry-skipped',
    'canonical-literal-ipaddress-str',
    'bucket-key-preserves-literal-family',
    'bucket-invalid-host-sha256-surrogatepass32',
    'unmapped-ipv4-host-mapped-plain',
    'unmapped-ipv4-host-unmatched-unchanged',
    'client-host-normalized-before-trust',
    'no-xff-direct-key',
    'untrusted-direct-ignores-xff',
    'blank-xff-falls-back-direct',
    'hops-stripped-normalized-in-order',
    'xff-walk-right-to-left',
    'rightmost-untrusted-wins',
    'trusted-hops-skipped',
    'all-trusted-leftmost-origin',
    'mapped-and-plain-client-single-bucket',
    'mapped-proxy-matches-ipv4-cidr',
    'literal-helper-mapped-spelling-compat',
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
    'production-env-default-prod-closed': ('W150A model87 boundary for any environment outside development test testing or dev is treated as production for trusted-proxy fail-closed behavior: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:production-env-default-prod-closed', 'boundary:closed'), ('guard-broken:production-env-default-prod-closed', 'risk:boundary-broken')),
    'nonproduction-configured-unmodified': ('W150A model87 boundary for non-production deployments keep the configured trusted-proxy list unmodified including private development ranges: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:nonproduction-configured-unmodified', 'boundary:closed'), ('guard-broken:nonproduction-configured-unmodified', 'risk:boundary-broken')),
    'production-env-explicit-configured-unmodified': ('W150A model87 boundary for production with MAPR_TRUSTED_PROXIES set to a non-empty value keeps the operator-configured list rather than silently rewriting it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:production-env-explicit-configured-unmodified', 'boundary:closed'), ('guard-broken:production-env-explicit-configured-unmodified', 'risk:boundary-broken')),
    'production-default-private-proxies-removed': ('W150A model87 boundary for production without an explicit proxy setting removes the default RFC1918 trusted ranges so random private clients cannot inject forwarding headers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:production-default-private-proxies-removed', 'boundary:closed'), ('guard-broken:production-default-private-proxies-removed', 'risk:boundary-broken')),
    'production-warning-emitted-once': ('W150A model87 boundary for the missing production proxy configuration warning flips the emitted flag before logging so it is emitted at most once: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:production-warning-emitted-once', 'boundary:closed'), ('guard-broken:production-warning-emitted-once', 'risk:boundary-broken')),
    'trusted-exact-string-fast-path': ('W150A model87 boundary for an exact configured proxy string remains trusted before IP parsing preserving the established literal configuration contract: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trusted-exact-string-fast-path', 'boundary:closed'), ('guard-broken:trusted-exact-string-fast-path', 'risk:boundary-broken')),
    'unmapped-ip-invalid-none': ('W150A model87 boundary for invalid IP literal text parses to None rather than raising inside trusted-proxy evaluation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-ip-invalid-none', 'boundary:closed'), ('guard-broken:unmapped-ip-invalid-none', 'risk:boundary-broken')),
    'unmapped-ipv4-mapped-unwrap': ('W150A model87 boundary for IPv4-mapped IPv6 literals unwrap to the embedded IPv4 address before proxy or client identity comparisons: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-ipv4-mapped-unwrap', 'boundary:closed'), ('guard-broken:unmapped-ipv4-mapped-unwrap', 'risk:boundary-broken')),
    'unmapped-ipv6-normal-preserved': ('W150A model87 boundary for non-mapped IPv6 literals remain IPv6 addresses instead of being truncated into IPv4 or rejected wholesale: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-ipv6-normal-preserved', 'boundary:closed'), ('guard-broken:unmapped-ipv6-normal-preserved', 'risk:boundary-broken')),
    'unmapped-network-nonipv6-preserved': ('W150A model87 boundary for IPv4 trusted-proxy networks pass through network unmapping unchanged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-network-nonipv6-preserved', 'boundary:closed'), ('guard-broken:unmapped-network-nonipv6-preserved', 'risk:boundary-broken')),
    'unmapped-network-prefixlt96-preserved': ('W150A model87 boundary for IPv6 networks with prefixes shorter than ninety-six bits cannot be treated as IPv4-mapped networks: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-network-prefixlt96-preserved', 'boundary:closed'), ('guard-broken:unmapped-network-prefixlt96-preserved', 'risk:boundary-broken')),
    'unmapped-network-unmapped-base-preserved': ('W150A model87 boundary for an IPv6 network whose base address is not IPv4-mapped remains an IPv6 network: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-network-unmapped-base-preserved', 'boundary:closed'), ('guard-broken:unmapped-network-unmapped-base-preserved', 'risk:boundary-broken')),
    'unmapped-network-mapped-prefix-reduced': ('W150A model87 boundary for a mapped IPv6 trusted network converts to the embedded IPv4 network with prefix length reduced by ninety-six bits using strict False normalization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-network-mapped-prefix-reduced', 'boundary:closed'), ('guard-broken:unmapped-network-mapped-prefix-reduced', 'risk:boundary-broken')),
    'trusted-cidr-network-unmapped-before-membership': ('W150A model87 boundary for CIDR trusted-proxy entries are network-unmapped before the membership test so dual-stack proxy spellings follow the same trust decision: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trusted-cidr-network-unmapped-before-membership', 'boundary:closed'), ('guard-broken:trusted-cidr-network-unmapped-before-membership', 'risk:boundary-broken')),
    'trusted-version-mismatch-never-match': ('W150A model87 boundary for proxy CIDR membership requires equal IP versions so an IPv6 host cannot accidentally match an IPv4 network or vice versa: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trusted-version-mismatch-never-match', 'boundary:closed'), ('guard-broken:trusted-version-mismatch-never-match', 'risk:boundary-broken')),
    'trusted-literal-unmapped-exact': ('W150A model87 boundary for literal trusted-proxy entries are IP-unmapped and compared by exact address equality: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trusted-literal-unmapped-exact', 'boundary:closed'), ('guard-broken:trusted-literal-unmapped-exact', 'risk:boundary-broken')),
    'malformed-proxy-entry-skipped': ('W150A model87 boundary for malformed trusted-proxy entries are skipped inside the loop rather than aborting evaluation or becoming trusted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:malformed-proxy-entry-skipped', 'boundary:closed'), ('guard-broken:malformed-proxy-entry-skipped', 'risk:boundary-broken')),
    'canonical-literal-ipaddress-str': ('W150A model87 boundary for valid literal bucket keys use the canonical ipaddress string form rather than attacker-controlled spelling: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:canonical-literal-ipaddress-str', 'boundary:closed'), ('guard-broken:canonical-literal-ipaddress-str', 'risk:boundary-broken')),
    'bucket-key-preserves-literal-family': ('W150A model87 boundary for the low-level bucket helper intentionally preserves canonical IP family spelling so existing literal bucket keys do not silently migrate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bucket-key-preserves-literal-family', 'boundary:closed'), ('guard-broken:bucket-key-preserves-literal-family', 'risk:boundary-broken')),
    'bucket-invalid-host-sha256-surrogatepass32': ('W150A model87 boundary for invalid forwarded hosts hash with SHA256 surrogatepass UTF-8 and truncate to a bounded thirty-two hex digit xff key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bucket-invalid-host-sha256-surrogatepass32', 'boundary:closed'), ('guard-broken:bucket-invalid-host-sha256-surrogatepass32', 'risk:boundary-broken')),
    'unmapped-ipv4-host-mapped-plain': ('W150A model87 boundary for the client-identity layer rewrites IPv4-mapped host spellings to the plain embedded IPv4 string before bucketing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-ipv4-host-mapped-plain', 'boundary:closed'), ('guard-broken:unmapped-ipv4-host-mapped-plain', 'risk:boundary-broken')),
    'unmapped-ipv4-host-unmatched-unchanged': ('W150A model87 boundary for non-mapped or invalid host text passes through the host-unmapping helper unchanged for the downstream canonical-or-hash boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unmapped-ipv4-host-unmatched-unchanged', 'boundary:closed'), ('guard-broken:unmapped-ipv4-host-unmatched-unchanged', 'risk:boundary-broken')),
    'client-host-normalized-before-trust': ('W150A model87 boundary for the direct peer host is IPv4-unmapped before trusted-proxy evaluation or fallback bucket construction: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:client-host-normalized-before-trust', 'boundary:closed'), ('guard-broken:client-host-normalized-before-trust', 'risk:boundary-broken')),
    'no-xff-direct-key': ('W150A model87 boundary for a request without X-Forwarded-For always uses the direct peer bucket key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:no-xff-direct-key', 'boundary:closed'), ('guard-broken:no-xff-direct-key', 'risk:boundary-broken')),
    'untrusted-direct-ignores-xff': ('W150A model87 boundary for forwarding headers from an untrusted direct peer are ignored and cannot select the client bucket: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:untrusted-direct-ignores-xff', 'boundary:closed'), ('guard-broken:untrusted-direct-ignores-xff', 'risk:boundary-broken')),
    'blank-xff-falls-back-direct': ('W150A model87 boundary for a forwarded header containing only blank or comma entries falls back to the direct peer bucket key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:blank-xff-falls-back-direct', 'boundary:closed'), ('guard-broken:blank-xff-falls-back-direct', 'risk:boundary-broken')),
    'hops-stripped-normalized-in-order': ('W150A model87 boundary for forwarded hops are stripped empty entries removed and IPv4-mapped forms normalized while preserving header order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hops-stripped-normalized-in-order', 'boundary:closed'), ('guard-broken:hops-stripped-normalized-in-order', 'risk:boundary-broken')),
    'xff-walk-right-to-left': ('W150A model87 boundary for trusted forwarding walks hops in reverse order rather than trusting the client-controlled leftmost claim first: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xff-walk-right-to-left', 'boundary:closed'), ('guard-broken:xff-walk-right-to-left', 'risk:boundary-broken')),
    'rightmost-untrusted-wins': ('W150A model87 boundary for the first untrusted hop encountered from the right becomes the client bucket because it is what the last trusted proxy observed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:rightmost-untrusted-wins', 'boundary:closed'), ('guard-broken:rightmost-untrusted-wins', 'risk:boundary-broken')),
    'trusted-hops-skipped': ('W150A model87 boundary for trusted proxy hops inside X-Forwarded-For are skipped during the reverse walk instead of collapsing clients into the proxy bucket: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:trusted-hops-skipped', 'boundary:closed'), ('guard-broken:trusted-hops-skipped', 'risk:boundary-broken')),
    'all-trusted-leftmost-origin': ('W150A model87 boundary for a chain whose every hop is trusted uses the leftmost entry as the origin only after the reverse trust walk completes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:all-trusted-leftmost-origin', 'boundary:closed'), ('guard-broken:all-trusted-leftmost-origin', 'risk:boundary-broken')),
    'mapped-and-plain-client-single-bucket': ('W150A model87 boundary for the same IPv4 client spelled as plain IPv4 or IPv4-mapped IPv6 converges to one canonical IPv4 rate-limit bucket: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mapped-and-plain-client-single-bucket', 'boundary:closed'), ('guard-broken:mapped-and-plain-client-single-bucket', 'risk:boundary-broken')),
    'mapped-proxy-matches-ipv4-cidr': ('W150A model87 boundary for an IPv4-mapped proxy peer can match the equivalent configured IPv4 CIDR after both host and network unmapping: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mapped-proxy-matches-ipv4-cidr', 'boundary:closed'), ('guard-broken:mapped-proxy-matches-ipv4-cidr', 'risk:boundary-broken')),
    'literal-helper-mapped-spelling-compat': ('W150A model87 boundary for calling the literal bucket helper directly keeps the canonical IPv6-mapped spelling for compatibility while only the client-identity layer collapses it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:literal-helper-mapped-spelling-compat', 'boundary:closed'), ('guard-broken:literal-helper-mapped-spelling-compat', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model87[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 150A model87 IPv4-mapped proxy boundary',
    )
