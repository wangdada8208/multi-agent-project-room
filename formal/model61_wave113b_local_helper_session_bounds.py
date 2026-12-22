"""Model 61 — Wave 113B local helper session minting boundary.

Grounding: ``backend/app/helper/service_pairing.py::issue_local_helper_session``
first pins the helper device to the current owner and the seat to that device,
then requires the owner's current room role to be at least ``member`` and
rejects a paused seat with 409 before minting.  The proof is a 30 second
HMAC binding of device, instance, seat and expiry; the route marks it
``Cache-Control: no-store``.  ``LocalHelperSessionRequest`` strictly bounds the
instance and seat-id wire shape.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave113b-local-helper-session-member-role-paused-seat-minting-boundary"
ROLES = {"viewer": 0, "member": 1, "owner": 2}


@dataclass(frozen=True)
class Facts:
    device: str
    seat: str
    role: str
    room_active: bool
    paused: bool
    instance: str
    seat_id: str


VALID_INSTANCE = "i" * 43
VALID_SEAT = "seat-1"
CASES: dict[str, Facts] = {
    "member-active": Facts("owned-active", "bound-active", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "owner-active": Facts("owned-active", "bound-active", "owner", True, False, VALID_INSTANCE, VALID_SEAT),
    "viewer-role": Facts("owned-active", "bound-active", "viewer", True, False, VALID_INSTANCE, VALID_SEAT),
    "no-permission": Facts("owned-active", "bound-active", "none", True, False, VALID_INSTANCE, VALID_SEAT),
    "inactive-room": Facts("owned-active", "bound-active", "member", False, False, VALID_INSTANCE, VALID_SEAT),
    "paused-seat": Facts("owned-active", "bound-active", "member", True, True, VALID_INSTANCE, VALID_SEAT),
    "removed-seat": Facts("owned-active", "removed", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "wrong-helper-seat": Facts("owned-active", "wrong-helper", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "missing-seat": Facts("owned-active", "missing", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "missing-device": Facts("missing", "bound-active", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "wrong-owner-device": Facts("wrong-owner", "bound-active", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "revoked-device": Facts("revoked", "bound-active", "member", True, False, VALID_INSTANCE, VALID_SEAT),
    "short-instance": Facts("owned-active", "bound-active", "member", True, False, "i" * 42, VALID_SEAT),
    "long-instance": Facts("owned-active", "bound-active", "member", True, False, "i" * 44, VALID_SEAT),
    "bad-instance-char": Facts("owned-active", "bound-active", "member", True, False, ("i" * 42) + "/", VALID_SEAT),
    "padded-instance": Facts("owned-active", "bound-active", "member", True, False, " " + VALID_INSTANCE, VALID_SEAT),
    "bad-seat-id": Facts("owned-active", "bound-active", "member", True, False, VALID_INSTANCE, "/seat"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    proof_minted: bool = False
    proof_count: int = 0
    expiry_delta: int = 0
    signature_scheme: str = ""
    message_binds: tuple[str, ...] = ()
    proof_contains_token_hash: bool = False
    no_store: bool = False
    device_lookups: int = 0
    seat_lookups: int = 0
    role_checked: bool = False
    paused_checked: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _valid_instance(value: str, mutation: str) -> bool:
    if mutation == "trim-instance-schema":
        value = value.strip()
    return len(value) == 43 and all(ch.isalnum() or ch in "_-" for ch in value)


def _valid_seat_id(value: str) -> bool:
    return 1 <= len(value) <= 64 and value[0].isalnum() and all(ch.isalnum() or ch in "_-" for ch in value)


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    facts = CASES[state.case]
    events: list[str] = []
    status = 0
    proof = False
    proof_count = 0
    expiry_delta = 0
    signature_scheme = ""
    binds: tuple[str, ...] = ()
    leaks_hash = False
    no_store = False
    device_lookups = 0
    seat_lookups = 0
    role_checked = False
    paused_checked = False

    instance_valid = _valid_instance(facts.instance, mutation)
    seat_valid = _valid_seat_id(facts.seat_id)
    events.append("validate-local-session-wire-schema")
    if mutation == "accept-invalid-wire-schema":
        instance_valid = seat_valid = True
        events.append("mutation-invalid-wire-shape-accepted")
    if not instance_valid or not seat_valid:
        yield "reject malformed local-session wire input before service lookup", replace(
            state, terminal=True, status=422, events=tuple(events + ["reject-invalid-wire-schema"]),
        )
        return

    device_lookups = 1
    events.append("load-helper-device")
    device_bad = facts.device in {"missing", "wrong-owner", "revoked"}
    if mutation == "accept-bad-device":
        device_bad = False
        events.append("mutation-bad-device-accepted")
    if device_bad:
        status = 404
        events.append("reject-missing-wrong-owner-or-revoked-device")
        if mutation == "mint-on-error":
            proof = True
            proof_count = 1
            events.append("mutation-proof-minted-on-error")
        yield "finish local session at the device ownership boundary", replace(
            state, terminal=True, status=status, proof_minted=proof, proof_count=proof_count,
            device_lookups=device_lookups, seat_lookups=seat_lookups, events=tuple(events),
        )
        return

    seat_lookups = 1
    events.append("load-agent-seat")
    seat_bad = facts.seat in {"missing", "wrong-helper", "removed"}
    if mutation == "accept-wrong-or-removed-seat":
        seat_bad = False
        events.append("mutation-wrong-or-removed-seat-accepted")
    if seat_bad:
        status = 404
        events.append("reject-unbound-or-removed-seat")
        yield "finish local session at the seat binding boundary", replace(
            state, terminal=True, status=status, device_lookups=device_lookups,
            seat_lookups=seat_lookups, events=tuple(events),
        )
        return

    def check_role() -> bool:
        nonlocal role_checked
        role_checked = mutation != "skip-current-role-check"
        if role_checked:
            events.append("require-current-member-role-and-active-room")
        if mutation == "skip-current-role-check":
            return True
        if mutation == "allow-viewer-role" and facts.role == "viewer":
            return True
        return facts.role in ROLES and ROLES[facts.role] >= ROLES["member"] and facts.room_active

    def check_paused() -> bool:
        nonlocal paused_checked
        paused_checked = mutation != "skip-paused-seat-check"
        if paused_checked:
            events.append("reject-paused-seat-before-mint")
        return not facts.paused or not paused_checked or mutation == "allow-paused-seat"

    if mutation == "paused-check-before-role":
        events.append("mutation-paused-check-before-role")
        paused_ok = check_paused()
        role_ok = check_role()
    else:
        role_ok = check_role()
        paused_ok = check_paused() if role_ok else True

    if not role_ok:
        status = 403
        events.append("deny-insufficient-current-room-role")
        if mutation == "mint-on-error":
            proof = True
            proof_count = 1
            events.append("mutation-proof-minted-on-error")
        yield "finish local session at the current room role boundary", replace(
            state, terminal=True, status=status, proof_minted=proof, proof_count=proof_count,
            device_lookups=device_lookups, seat_lookups=seat_lookups,
            role_checked=role_checked, paused_checked=paused_checked, events=tuple(events),
        )
        return
    if not paused_ok:
        status = 500 if mutation == "paused-conflict-becomes-500" else 409
        events.append("deny-paused-seat-conflict")
        yield "finish local session at the paused seat boundary", replace(
            state, terminal=True, status=status, proof_minted=False, proof_count=0,
            device_lookups=device_lookups, seat_lookups=seat_lookups,
            role_checked=role_checked, paused_checked=paused_checked, events=tuple(events),
        )
        return

    expiry_delta = 300 if mutation == "extend-proof-expiry" else 30
    signature_scheme = "concat-sha256" if mutation == "replace-hmac-with-plain-sha256" else "hmac-sha256-device-token-hash"
    binds = ("device", "instance", "seat", "expiry")
    if mutation == "omit-seat-from-proof-message":
        binds = ("device", "instance", "expiry")
        events.append("mutation-seat-not-bound-in-proof")
    if mutation == "leak-token-hash-in-proof":
        leaks_hash = True
        events.append("mutation-token-hash-included-in-proof")
    proof = True
    proof_count = 2 if mutation == "double-mint-proof" else 1
    events.append("mint-local-helper-session-proof")
    no_store = mutation != "omit-no-store"
    events.append("cache-control-no-store" if no_store else "mutation-no-store-omitted")
    status = 200
    yield "finish local helper session minting", replace(
        state, terminal=True, status=status, proof_minted=proof, proof_count=proof_count,
        expiry_delta=expiry_delta, signature_scheme=signature_scheme, message_binds=binds,
        proof_contains_token_hash=leaks_hash, no_store=no_store,
        device_lookups=device_lookups, seat_lookups=seat_lookups,
        role_checked=role_checked, paused_checked=paused_checked, events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"local-session[{s.case}, status={s.status}, proofs={s.proof_count}, expiry={s.expiry_delta}]"


def member_active_seat_mints_exactly_one_proof(s: S) -> bool:
    return not s.terminal or s.case != "member-active" or (
        s.status == 200 and s.proof_minted and s.proof_count == 1
    )


def owner_role_satisfies_member_minimum(s: S) -> bool:
    return not s.terminal or s.case != "owner-active" or s.status == 200


def viewer_cannot_mint_local_control(s: S) -> bool:
    return not s.terminal or s.case != "viewer-role" or (
        s.status == 403 and not s.proof_minted and s.proof_count == 0
    )


def missing_room_permission_cannot_mint(s: S) -> bool:
    return not s.terminal or s.case != "no-permission" or (s.status == 403 and not s.proof_minted)


def inactive_room_cannot_mint(s: S) -> bool:
    return not s.terminal or s.case != "inactive-room" or (s.status == 403 and not s.proof_minted)


def paused_seat_conflicts_without_a_proof(s: S) -> bool:
    return not s.terminal or s.case != "paused-seat" or (
        s.status == 409 and not s.proof_minted and s.proof_count == 0
    )


def removed_seat_is_not_found_and_never_mints(s: S) -> bool:
    return not s.terminal or s.case != "removed-seat" or (s.status == 404 and not s.proof_minted)


def seat_must_belong_to_the_same_helper_device(s: S) -> bool:
    return not s.terminal or s.case != "wrong-helper-seat" or (s.status == 404 and not s.proof_minted)


def missing_or_foreign_or_revoked_device_never_mints(s: S) -> bool:
    return not s.terminal or s.case not in {"missing-device", "wrong-owner-device", "revoked-device"} or (
        s.status == 404 and not s.proof_minted and s.seat_lookups == 0
    )


def malformed_wire_shapes_reject_before_service_lookups(s: S) -> bool:
    return not s.terminal or s.case not in {"short-instance", "long-instance", "bad-instance-char", "padded-instance", "bad-seat-id"} or (
        s.status == 422 and s.device_lookups == 0 and s.seat_lookups == 0 and not s.proof_minted
    )


def role_check_precedes_paused_check_and_minting(s: S) -> bool:
    if not s.terminal or s.case not in {"member-active", "viewer-role", "paused-seat"}:
        return True
    if not s.role_checked:
        return False
    role_at = s.events.index("require-current-member-role-and-active-room")
    if "reject-paused-seat-before-mint" in s.events and role_at > s.events.index("reject-paused-seat-before-mint"):
        return False
    if "mint-local-helper-session-proof" in s.events and role_at > s.events.index("mint-local-helper-session-proof"):
        return False
    return True


def proof_expiry_is_exactly_thirty_seconds(s: S) -> bool:
    return not s.terminal or s.case != "member-active" or s.expiry_delta == 30


def proof_message_binds_device_instance_seat_and_expiry(s: S) -> bool:
    return not s.terminal or s.case != "member-active" or s.message_binds == ("device", "instance", "seat", "expiry")


def proof_uses_hmac_and_never_echoes_stored_token_hash(s: S) -> bool:
    return not s.terminal or s.case != "member-active" or (
        s.signature_scheme == "hmac-sha256-device-token-hash" and not s.proof_contains_token_hash
    )


def proof_response_is_no_store(s: S) -> bool:
    return not s.terminal or s.case != "member-active" or s.no_store


SPECS = (
    ("an active member seat mints exactly one proof", member_active_seat_mints_exactly_one_proof),
    ("owner satisfies the member minimum role", owner_role_satisfies_member_minimum),
    ("viewer cannot mint local control", viewer_cannot_mint_local_control),
    ("missing room permission cannot mint", missing_room_permission_cannot_mint),
    ("an inactive room cannot mint", inactive_room_cannot_mint),
    ("a paused seat conflicts without a proof", paused_seat_conflicts_without_a_proof),
    ("a removed seat is not found and never mints", removed_seat_is_not_found_and_never_mints),
    ("the seat must belong to the same helper device", seat_must_belong_to_the_same_helper_device),
    ("a missing foreign or revoked device never mints", missing_or_foreign_or_revoked_device_never_mints),
    ("malformed wire shapes reject before service lookups", malformed_wire_shapes_reject_before_service_lookups),
    ("the current role check precedes paused handling and minting", role_check_precedes_paused_check_and_minting),
    ("proof expiry is exactly thirty seconds", proof_expiry_is_exactly_thirty_seconds),
    ("the proof message binds device instance seat and expiry", proof_message_binds_device_instance_seat_and_expiry),
    ("the proof uses HMAC and never echoes the stored token hash", proof_uses_hmac_and_never_echoes_stored_token_hash),
    ("the proof response is no-store", proof_response_is_no_store),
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
        ("double-mint-proof", "mutation minting two proofs breaks single-use session issuance accounting", member_active_seat_mints_exactly_one_proof),
        ("allow-viewer-role", "mutation allowing viewers crosses the room-write boundary", viewer_cannot_mint_local_control),
        ("skip-current-role-check", "mutation skipping the current role check admits members removed from the room", missing_room_permission_cannot_mint),
        ("skip-current-role-check", "mutation skipping the room activity check revives control in a closed room", inactive_room_cannot_mint),
        ("allow-paused-seat", "mutation allowing a paused seat restarts owner-stopped local control", paused_seat_conflicts_without_a_proof),
        ("skip-paused-seat-check", "mutation removing the paused check restarts owner-stopped local control", paused_seat_conflicts_without_a_proof),
        ("accept-wrong-or-removed-seat", "mutation accepting a removed seat resurrects a retired identity", removed_seat_is_not_found_and_never_mints),
        ("accept-wrong-or-removed-seat", "mutation accepting a cross-helper seat crosses device authority", seat_must_belong_to_the_same_helper_device),
        ("accept-bad-device", "mutation accepting a foreign or revoked device mints authority across owners", missing_or_foreign_or_revoked_device_never_mints),
        ("accept-invalid-wire-schema", "mutation accepting malformed wire shapes reaches service lookup with untrusted input", malformed_wire_shapes_reject_before_service_lookups),
        ("trim-instance-schema", "mutation trimming instance whitespace changes the exact wire identity", malformed_wire_shapes_reject_before_service_lookups),
        ("paused-check-before-role", "mutation checking pause before role leaks seat state across the authorization boundary", role_check_precedes_paused_check_and_minting),
        ("extend-proof-expiry", "mutation extending proof lifetime weakens local-session turnover", proof_expiry_is_exactly_thirty_seconds),
        ("omit-seat-from-proof-message", "mutation omitting the seat from the HMAC makes proof portable across seats", proof_message_binds_device_instance_seat_and_expiry),
        ("replace-hmac-with-plain-sha256", "mutation replacing HMAC with plain hashing forfeits keyed authentication", proof_uses_hmac_and_never_echoes_stored_token_hash),
        ("leak-token-hash-in-proof", "mutation echoing the stored token hash expands verifier material exposure", proof_uses_hmac_and_never_echoes_stored_token_hash),
        ("omit-no-store", "mutation omitting no-store lets local control proofs linger in caches", proof_response_is_no_store),
        ("mint-on-error", "mutation minting on an authorization error violates fail-closed issuance", viewer_cannot_mint_local_control),
        ("paused-conflict-becomes-500", "mutation converting paused-seat conflict to 500 hides a deterministic client boundary", paused_seat_conflicts_without_a_proof),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
