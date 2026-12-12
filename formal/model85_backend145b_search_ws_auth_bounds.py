"""Wave 148A model85 backend search, websocket, Google, and username bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 9c2e5b1 (Wave 145B f1bc987 backend search/file/WebSocket/Google/username hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave148a-backend145b-search-ws-auth-boundary'

CASE_ORDER = (
    'search-forbidden-categories',
    'search-allowed-joiners',
    'search-blank-rejected',
    'search-dirty-422',
    'search-auth-before-xmtp',
    'search-xmtp-empty-no-hub-body',
    'search-like-escape-order',
    'search-room-filter',
    'search-single-cutoff',
    'files-one-query-access',
    'files-role-before-transport',
    'files-download-room-match',
    'ws-room-membership-required',
    'ws-agent-channel-single-owner',
    'ws-batch-default-deny',
    'ws-batch-claims-context-match',
    'ws-batch-revoked-session-filter',
    'ws-batch-permission-roles',
    'ws-frame-type-valid',
    'ws-live-identity-each-frame',
    'ws-cross-room-target-denied',
    'ws-disconnect-credential-cleanup',
    'ws-disconnect-wrong-room-scan',
    'ws-finally-disconnect',
    'google-claim-categories',
    'google-claim-no-whitespace',
    'google-sub-clean-401',
    'google-picture-forbidden-chars',
    'google-picture-scheme-length-clean',
    'google-email-verified-required',
    'google-display-name-normalized-capped',
    'username-alnum-required',
    'username-normalized-key-length-both',
    'username-register-validator',
    'username-email-optional-validator',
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
    'search-forbidden-categories': ('W148A backend boundary for the search query admits only the closed complement of control, format, surrogate, line-separator, and paragraph-separator Unicode categories: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-forbidden-categories', 'boundary:closed'), ('guard-broken:search-forbidden-categories', 'risk:boundary-broken')),
    'search-allowed-joiners': ('W148A backend boundary for only the two meaningful zero-width joiners are exempt from the forbidden search-character set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-allowed-joiners', 'boundary:closed'), ('guard-broken:search-allowed-joiners', 'risk:boundary-broken')),
    'search-blank-rejected': ('W148A backend boundary for a whitespace-only search query is rejected before it can become an unbounded LIKE scan: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-blank-rejected', 'boundary:closed'), ('guard-broken:search-blank-rejected', 'risk:boundary-broken')),
    'search-dirty-422': ('W148A backend boundary for a control-bearing search query fails closed with 422 before any message row is read: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-dirty-422', 'boundary:closed'), ('guard-broken:search-dirty-422', 'risk:boundary-broken')),
    'search-auth-before-xmtp': ('W148A backend boundary for room membership is enforced before even the empty XMTP search response is revealed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-auth-before-xmtp', 'boundary:closed'), ('guard-broken:search-auth-before-xmtp', 'risk:boundary-broken')),
    'search-xmtp-empty-no-hub-body': ('W148A backend boundary for encrypted-room search returns no Hub plaintext rows and carries the explicit body_not_on_hub reason: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-xmtp-empty-no-hub-body', 'boundary:closed'), ('guard-broken:search-xmtp-empty-no-hub-body', 'risk:boundary-broken')),
    'search-like-escape-order': ('W148A backend boundary for every LIKE metacharacter in the user query is escaped before the contains pattern is built: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-like-escape-order', 'boundary:closed'), ('guard-broken:search-like-escape-order', 'risk:boundary-broken')),
    'search-room-filter': ('W148A backend boundary for message and sender search rows are confined to the already authorized room id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-room-filter', 'boundary:closed'), ('guard-broken:search-room-filter', 'risk:boundary-broken')),
    'search-single-cutoff': ('W148A backend boundary for the page window and fallback count share one captured retention cutoff: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:search-single-cutoff', 'boundary:closed'), ('guard-broken:search-single-cutoff', 'risk:boundary-broken')),
    'files-one-query-access': ('W148A backend boundary for list/download room authorization loads the room and caller permission in the single boundary query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:files-one-query-access', 'boundary:closed'), ('guard-broken:files-one-query-access', 'risk:boundary-broken')),
    'files-role-before-transport': ('W148A backend boundary for file access applies the role/active-room denial before the XMTP zero-plaintext refusal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:files-role-before-transport', 'boundary:closed'), ('guard-broken:files-role-before-transport', 'risk:boundary-broken')),
    'files-download-room-match': ('W148A backend boundary for a file id valid in another room cannot be downloaded through the authorized room path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:files-download-room-match', 'boundary:closed'), ('guard-broken:files-download-room-match', 'risk:boundary-broken')),
    'ws-room-membership-required': ('W148A backend boundary for the initial websocket handshake requires an active room permission in the closed viewer/member/owner set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-room-membership-required', 'boundary:closed'), ('guard-broken:ws-room-membership-required', 'risk:boundary-broken')),
    'ws-agent-channel-single-owner': ('W148A backend boundary for an agent channel is accepted only when exactly one matching agent identity is the authenticated account: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-agent-channel-single-owner', 'boundary:closed'), ('guard-broken:ws-agent-channel-single-owner', 'risk:boundary-broken')),
    'ws-batch-default-deny': ('W148A backend boundary for batch outbound authorization starts every websocket at deny before any account or permission evidence is loaded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-batch-default-deny', 'boundary:closed'), ('guard-broken:ws-batch-default-deny', 'risk:boundary-broken')),
    'ws-batch-claims-context-match': ('W148A backend boundary for batch authorization drops any live token whose subject or account type no longer matches the registered socket context: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-batch-claims-context-match', 'boundary:closed'), ('guard-broken:ws-batch-claims-context-match', 'risk:boundary-broken')),
    'ws-batch-revoked-session-filter': ('W148A backend boundary for revoked human sessions are filtered out of the outbound authorization snapshot: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-batch-revoked-session-filter', 'boundary:closed'), ('guard-broken:ws-batch-revoked-session-filter', 'risk:boundary-broken')),
    'ws-batch-permission-roles': ('W148A backend boundary for outbound fanout authorizes only sockets whose fresh room permission remains in the member-visible role set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-batch-permission-roles', 'boundary:closed'), ('guard-broken:ws-batch-permission-roles', 'risk:boundary-broken')),
    'ws-frame-type-valid': ('W148A backend boundary for only non-empty string frame types may enter websocket dispatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-frame-type-valid', 'boundary:closed'), ('guard-broken:ws-frame-type-valid', 'risk:boundary-broken')),
    'ws-live-identity-each-frame': ('W148A backend boundary for every inbound frame revalidates the live token, active account, account type, and room actor state before dispatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-live-identity-each-frame', 'boundary:closed'), ('guard-broken:ws-live-identity-each-frame', 'risk:boundary-broken')),
    'ws-cross-room-target-denied': ('W148A backend boundary for a normal room socket cannot persist or fan out a message into a different target room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-cross-room-target-denied', 'boundary:closed'), ('guard-broken:ws-cross-room-target-denied', 'risk:boundary-broken')),
    'ws-disconnect-credential-cleanup': ('W148A backend boundary for disconnect removes the socket from online, authorization, credential, and identity indexes together: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-disconnect-credential-cleanup', 'boundary:closed'), ('guard-broken:ws-disconnect-credential-cleanup', 'risk:boundary-broken')),
    'ws-disconnect-wrong-room-scan': ('W148A backend boundary for a disconnect naming the wrong room still reaps the socket from the room where it was actually registered: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-disconnect-wrong-room-scan', 'boundary:closed'), ('guard-broken:ws-disconnect-wrong-room-scan', 'risk:boundary-broken')),
    'ws-finally-disconnect': ('W148A backend boundary for every websocket exit path passes through final disconnect cleanup: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:ws-finally-disconnect', 'boundary:closed'), ('guard-broken:ws-finally-disconnect', 'risk:boundary-broken')),
    'google-claim-categories': ('W148A backend boundary for Google subject and picture claims use a closed forbidden Unicode category set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-claim-categories', 'boundary:closed'), ('guard-broken:google-claim-categories', 'risk:boundary-broken')),
    'google-claim-no-whitespace': ('W148A backend boundary for Google machine claims reject both whitespace and invisible control or format characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-claim-no-whitespace', 'boundary:closed'), ('guard-broken:google-claim-no-whitespace', 'risk:boundary-broken')),
    'google-sub-clean-401': ('W148A backend boundary for a whitespace or control-bearing Google subject is refused with 401 instead of reaching account storage: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-sub-clean-401', 'boundary:closed'), ('guard-broken:google-sub-clean-401', 'risk:boundary-broken')),
    'google-picture-forbidden-chars': ('W148A backend boundary for Google picture URLs reject quote, angle-bracket, backslash, and backtick characters that could become markup or log injection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-picture-forbidden-chars', 'boundary:closed'), ('guard-broken:google-picture-forbidden-chars', 'risk:boundary-broken')),
    'google-picture-scheme-length-clean': ('W148A backend boundary for a Google picture is accepted only as a bounded clean https URL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-picture-scheme-length-clean', 'boundary:closed'), ('guard-broken:google-picture-scheme-length-clean', 'risk:boundary-broken')),
    'google-email-verified-required': ('W148A backend boundary for Google login requires the verified-email claim to be exactly true: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-email-verified-required', 'boundary:closed'), ('guard-broken:google-email-verified-required', 'risk:boundary-broken')),
    'google-display-name-normalized-capped': ('W148A backend boundary for Google display names pass through visible-name normalization and every fallback is capped at 128 characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-display-name-normalized-capped', 'boundary:closed'), ('guard-broken:google-display-name-normalized-capped', 'risk:boundary-broken')),
    'username-alnum-required': ('W148A backend boundary for a username must contain at least one letter or digit so punctuation-only equivalence classes cannot be registered: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-alnum-required', 'boundary:closed'), ('guard-broken:username-alnum-required', 'risk:boundary-broken')),
    'username-normalized-key-length-both': ('W148A backend boundary for both normalized username keys must fit the 64-character storage boundary before registration: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-normalized-key-length-both', 'boundary:closed'), ('guard-broken:username-normalized-key-length-both', 'risk:boundary-broken')),
    'username-register-validator': ('W148A backend boundary for password registration invokes the storable-username validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-register-validator', 'boundary:closed'), ('guard-broken:username-register-validator', 'risk:boundary-broken')),
    'username-email-optional-validator': ('W148A backend boundary for email registration applies the same storable-username validator whenever an optional username is supplied: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:username-email-optional-validator', 'boundary:closed'), ('guard-broken:username-email-optional-validator', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model85[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 148A model85 boundary",
    )
