"""frontend encrypted local prefs and secure local text bounds (Wave 142A model83).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main d1a7548 (Wave 134D member helper hardening, Wave 121C and
Wave 140A-140Z frozen frontend primitives). Mutations remove exactly the
guarded facts; every mutation must therefore produce a shortest non-empty
counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave142a-frontend-localprefs-security-boundary'

CASE_ORDER = (
    'prefs-key-prefix-v1',
    'prefs-forbidden-content-keys',
    'prefs-storage-key-lowercase-identity',
    'prefs-draft-scope-suffix',
    'prefs-clean-id-length-bound',
    'prefs-forbidden-key-record-rejected',
    'prefs-at-safe-nonnegative',
    'prefs-parse-nonarray-empty',
    'prefs-records-slice-max',
    'prefs-put-requires-material',
    'prefs-get-requires-material',
    'securetext-hex-shape',
    'securetext-invalid-record-throws',
    'securetext-open-requires-material',
    'securetext-hkdf-room-salt',
    'securetext-stale-generation-removed',
    'securetext-decrypt-recovered',
    'securetext-conflict-multiple-recovered',
    'securetext-close-zeroes-key',
    'securetext-generation-safe-default',
    'securetext-idb-open-fails-closed',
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
    'prefs-key-prefix-v1': ('W142A prefs boundary for local prefs storage key prefix is versioned v1: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-key-prefix-v1', 'boundary:closed'), ('guard-broken:prefs-key-prefix-v1', 'risk:boundary-broken')),
    'prefs-forbidden-content-keys': ('W142A prefs boundary for local prefs forbid content bearing record keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-forbidden-content-keys', 'boundary:closed'), ('guard-broken:prefs-forbidden-content-keys', 'risk:boundary-broken')),
    'prefs-storage-key-lowercase-identity': ('W142A prefs boundary for local prefs storage key lowercases the identity address: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-storage-key-lowercase-identity', 'boundary:closed'), ('guard-broken:prefs-storage-key-lowercase-identity', 'risk:boundary-broken')),
    'prefs-draft-scope-suffix': ('W142A prefs boundary for local prefs draft scope appends the localprefs suffix for isolation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-draft-scope-suffix', 'boundary:closed'), ('guard-broken:prefs-draft-scope-suffix', 'risk:boundary-broken')),
    'prefs-clean-id-length-bound': ('W142A prefs boundary for local pref ids are trimmed and bounded to one hundred sixty chars: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-clean-id-length-bound', 'boundary:closed'), ('guard-broken:prefs-clean-id-length-bound', 'risk:boundary-broken')),
    'prefs-forbidden-key-record-rejected': ('W142A prefs boundary for local pref records with a forbidden key are rejected whole: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-forbidden-key-record-rejected', 'boundary:closed'), ('guard-broken:prefs-forbidden-key-record-rejected', 'risk:boundary-broken')),
    'prefs-at-safe-nonnegative': ('W142A prefs boundary for local pref at timestamp must be a safe non-negative integer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-at-safe-nonnegative', 'boundary:closed'), ('guard-broken:prefs-at-safe-nonnegative', 'risk:boundary-broken')),
    'prefs-parse-nonarray-empty': ('W142A prefs boundary for local prefs parsing returns empty for non-array payloads: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-parse-nonarray-empty', 'boundary:closed'), ('guard-broken:prefs-parse-nonarray-empty', 'risk:boundary-broken')),
    'prefs-records-slice-max': ('W142A prefs boundary for local prefs records are sliced to the two hundred record cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-records-slice-max', 'boundary:closed'), ('guard-broken:prefs-records-slice-max', 'risk:boundary-broken')),
    'prefs-put-requires-material': ('W142A prefs boundary for local prefs put returns without writing when material is missing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-put-requires-material', 'boundary:closed'), ('guard-broken:prefs-put-requires-material', 'risk:boundary-broken')),
    'prefs-get-requires-material': ('W142A prefs boundary for local prefs get returns empty without material: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:prefs-get-requires-material', 'boundary:closed'), ('guard-broken:prefs-get-requires-material', 'risk:boundary-broken')),
    'securetext-hex-shape': ('W142A securetext boundary for secure text hex values require the 0x prefix and even hex digits: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-hex-shape', 'boundary:closed'), ('guard-broken:securetext-hex-shape', 'risk:boundary-broken')),
    'securetext-invalid-record-throws': ('W142A securetext boundary for invalid secure text records throw instead of yielding plaintext: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-invalid-record-throws', 'boundary:closed'), ('guard-broken:securetext-invalid-record-throws', 'risk:boundary-broken')),
    'securetext-open-requires-material': ('W142A securetext boundary for opening secure text returns null without material or storage: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-open-requires-material', 'boundary:closed'), ('guard-broken:securetext-open-requires-material', 'risk:boundary-broken')),
    'securetext-hkdf-room-salt': ('W142A securetext boundary for secure text key derivation salts with the room scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-hkdf-room-salt', 'boundary:closed'), ('guard-broken:securetext-hkdf-room-salt', 'risk:boundary-broken')),
    'securetext-stale-generation-removed': ('W142A securetext boundary for stale generation secure records are removed unread: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-stale-generation-removed', 'boundary:closed'), ('guard-broken:securetext-stale-generation-removed', 'risk:boundary-broken')),
    'securetext-decrypt-recovered': ('W142A securetext boundary for secure text candidates decrypt into the recovered set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-decrypt-recovered', 'boundary:closed'), ('guard-broken:securetext-decrypt-recovered', 'risk:boundary-broken')),
    'securetext-conflict-multiple-recovered': ('W142A securetext boundary for secure text is conflicted when more than one version recovers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-conflict-multiple-recovered', 'boundary:closed'), ('guard-broken:securetext-conflict-multiple-recovered', 'risk:boundary-broken')),
    'securetext-close-zeroes-key': ('W142A securetext boundary for closing a secure text handle zeroes its key bytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-close-zeroes-key', 'boundary:closed'), ('guard-broken:securetext-close-zeroes-key', 'risk:boundary-broken')),
    'securetext-generation-safe-default': ('W142A securetext boundary for stored generation defaults to zero unless a safe non-negative integer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-generation-safe-default', 'boundary:closed'), ('guard-broken:securetext-generation-safe-default', 'risk:boundary-broken')),
    'securetext-idb-open-fails-closed': ('W142A securetext boundary for device database open errors resolve to null: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-idb-open-fails-closed', 'boundary:closed'), ('guard-broken:securetext-idb-open-fails-closed', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model83[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 142A model83 boundary",
    )
