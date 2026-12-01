"""Model 9 — client-side encrypted attachment integrity, cancellation and key boundary.

Grounding (current real code):
- ``encryptXmtpAttachment`` encrypts fixed-size chunks with AES-GCM and binds
  magic, ciphertext size bucket, chunk index and chunk count into every chunk's
  additional authenticated data; decryption derives the same AAD per expected
  position: frontend/src/lib/xmtpAttachments.ts:202-218 and 321-405.
- A whole-ciphertext SHA-256 digest is checked before chunk decryption:
  frontend/src/lib/xmtpAttachments.ts:510-533.
- Each chunk derives a distinct 96-bit IV by adding the chunk index into the
  final 32 bits of the random envelope IV before both encryption and
  decryption: frontend/src/lib/xmtpAttachments.ts:195-199, 321-356 and
  356-405.
- ``throwIfAborted`` runs before copying, before every chunk, after encryption,
  and around progress callbacks; the composer additionally invalidates stale
  generations before exposing a prepared attachment:
  frontend/src/lib/xmtpAttachments.ts:89-97, 226-249, 321-331, 437-453 and
  frontend/src/components/room/ComposerAttachmentDock.tsx:73-116.
- The serialized envelope object contains only version, size bucket, digest,
  IV and ciphertext.  Wave 41B transports the parsed key beside that closed
  envelope inside the plaintext of an XMTP end-to-end encrypted message; the
  wire/Hub view remains ciphertext: frontend/src/lib/xmtpAttachments.ts:254-318,
  frontend/src/lib/xmtp/attachmentMessages.ts:1-157, and
  frontend/src/components/room/Composer.tsx:404-470.

Finite scope: two ciphertext chunks are enough to distinguish a reordering
attack; boolean labels model bit tampering, digest freshness, cancellation,
publication and network packets.  The cryptographic checker treats AES-GCM as
an ideal authenticated primitive: a ciphertext is accepted only when its
position-bound AAD and authentication tag match.  It does not implement or
weaken real cryptography.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

# ---------------------------------------------------------------------------
# Chunk AAD and integrity checker
# ---------------------------------------------------------------------------

AadState = tuple[
    str,                  # sealed / receiving / done
    str | None,           # attack: none, reorder, bitflip, drop, stale-digest
    bool,                 # decryption completed successfully
    tuple[int, ...],      # plaintext chunk order emitted on success
    bool,                 # ciphertext was rejected before plaintext output
]

AAD_INITIAL: AadState = ("sealed", None, False, (), False)


def aad_successors(state: AadState, *, mutate: bool = False) -> Iterable[tuple[str, AadState]]:
    phase, attack, success, plaintext_order, rejected = state
    if phase == "sealed":
        attacks = (
            ("none", "receiver obtains the untouched chunked ciphertext"),
            ("reorder", "attacker swaps the two chunks and recomputes the outer digest"),
            ("bitflip", "attacker flips ciphertext bits and recomputes the outer digest"),
            ("drop", "attacker drops one chunk and recomputes the outer digest"),
            ("stale-digest", "attacker changes ciphertext but leaves the original digest"),
        )
        for value, action in attacks:
            yield action, ("receiving", value, success, plaintext_order, rejected)
        return
    if phase != "receiving":
        return

    if attack == "none":
        outcome = ("done", attack, True, (0, 1), False)
        action = "receiver authenticates both position-bound chunks and emits the original order"
    elif attack == "stale-digest":
        outcome = ("done", attack, False, (), True)
        action = "whole-ciphertext digest mismatch stops decryption before chunk processing"
    elif attack == "reorder" and mutate:
        outcome = ("done", attack, True, (1, 0), False)
        action = "mutation: position-independent AAD accepts the reordered chunks"
    else:
        # Bit tampering breaks the GCM tag even with a recomputed outer digest;
        # reordering or dropping a chunk makes the position/count-bound AAD or
        # payload layout fail.  In all cases the receiver emits no plaintext.
        outcome = ("done", attack, False, (), True)
        action = "position-bound AAD, exact layout, and GCM authentication reject the tampering"
    yield action, outcome


def successful_decryption_preserves_chunk_order(state: AadState) -> bool:
    phase, _attack, success, plaintext_order, _rejected = state
    if phase != "done" or not success:
        return True
    return plaintext_order == (0, 1)


def every_tamper_is_rejected_before_plaintext(state: AadState) -> bool:
    phase, attack, success, _plaintext_order, rejected = state
    if phase != "done" or attack in (None, "none"):
        return True
    return rejected and not success


def fmt_aad(state: AadState) -> str:
    phase, attack, success, plaintext_order, rejected = state
    return (
        f"phase={phase}, attack={attack}, success={success}, "
        f"plaintextOrder={plaintext_order}, rejectedBeforePlaintext={rejected}"
    )


# ---------------------------------------------------------------------------
# AES-GCM nonce/IV uniqueness for chunks encrypted under one attachment key
# ---------------------------------------------------------------------------

NonceState = tuple[
    int,               # chunks sealed so far
    tuple[str, ...],   # IV label per chunk position
    bool,              # IV reused across distinct attachment envelopes
]

NONCE_INITIAL: NonceState = (0, (), False)


def nonce_successors(state: NonceState, *, mutate: bool = False) -> Iterable[tuple[str, NonceState]]:
    sealed, ivs, cross_file_reuse = state
    if sealed == 0:
        if mutate:
            yield "mutation: encrypt chunk zero with one process-wide constant IV", (
                1, ("constant",), True,
            )
        else:
            yield "generate one random envelope IV and encrypt chunk zero with its index-derived IV", (
                1, ("envelope-iv+0",), False,
            )
        return
    if sealed == 1:
        label = "constant" if mutate else "envelope-iv+1"
        yield "encrypt chunk one using the IV selected for the envelope", (
            2, ivs + (label,), cross_file_reuse or mutate,
        )


def every_chunk_nonce_is_unique_under_one_key(state: NonceState) -> bool:
    sealed, ivs, cross_file_reuse = state
    if sealed < 2:
        return True
    return len(set(ivs)) == len(ivs) and not cross_file_reuse


def fmt_nonce(state: NonceState) -> str:
    return f"sealedChunks={state[0]}, ivs={state[1]}, crossFileReuse={state[2]}"


# ---------------------------------------------------------------------------
# Cancellation boundary
# ---------------------------------------------------------------------------

CancelState = tuple[
    int,   # encryption step: 0 not started, 1 metadata/first chunk, 2 second chunk, 3 final envelope
    bool,  # cancellation requested while encryption was in flight
    bool,  # ciphertext/key exposed to the composer after cancellation or completion
    bool,  # a network packet carrying attachment ciphertext was emitted
    bool,  # a stale generation completed after cancellation
]

CANCEL_INITIAL: CancelState = (0, False, False, False, False)


def cancel_successors(state: CancelState, *, mutate: bool = False) -> Iterable[tuple[str, CancelState]]:
    step, cancelled, exposed, packet, late = state
    if step == 0:
        yield "user selects a local file and encryption starts", (1, cancelled, exposed, packet, late)
        return
    if step in (1, 2) and not cancelled:
        yield "user cancels the in-flight encryption and invalidates its generation", (
            step, True, exposed, packet, late,
        )
    if step < 3:
        next_step = step + 1
        if next_step < 3:
            yield "encryption makes one bounded chunk step", (
                next_step, cancelled, exposed, packet, late,
            )
            return
        if cancelled:
            if mutate:
                yield "mutation: stale generation exposes ciphertext and key after cancellation", (
                    3, cancelled, True, packet, True,
                )
            else:
                yield "abort check and generation guard reject the stale completion without exposing it", (
                    3, cancelled, exposed, packet, late,
                )
            return
        yield "current generation completes locally and exposes a prepared encrypted attachment", (
            3, cancelled, True, packet, late,
        )
        return
    if exposed and not packet:
        if mutate:
            yield "mutation: submit publishes ciphertext and key outside the encrypted boundary", (
                step, cancelled, exposed, True, late,
            )
        else:
            yield "composer serializes the ready attachment into the XMTP end-to-end payload and sends one ciphertext packet", (
                step, cancelled, exposed, True, late,
            )


def cancellation_leaves_no_residue_and_no_packets(state: CancelState) -> bool:
    _step, cancelled, exposed, packet, _late = state
    return not cancelled or (not exposed and not packet)


def stale_generation_can_never_complete_after_cancel(state: CancelState) -> bool:
    return not state[4]


def fmt_cancel(state: CancelState) -> str:
    step, cancelled, exposed, packet, late = state
    return (
        f"encryptionStep={step}, cancellationRequested={cancelled}, exposedToComposer={exposed}, "
        f"networkPacket={packet}, staleCompletion={late}"
    )


# ---------------------------------------------------------------------------
# End-to-end key boundary
# ---------------------------------------------------------------------------

KeyState = tuple[
    str,   # idle/encrypted/serialized/boundary pipeline stage
    bool,  # key exists locally after encryption
    bool,  # key appeared in the serialized envelope object
    bool,  # plaintext appeared in the serialized envelope object
    bool,  # key left the local end-to-end plaintext boundary onto the network/Hub view
]

KEY_INITIAL: KeyState = ("idle", False, False, False, False)


def key_successors(state: KeyState, *, mutate: bool = False) -> Iterable[tuple[str, KeyState]]:
    stage, key_local, key_envelope, plaintext_envelope, key_outside = state
    if stage == "idle":
        yield "attachment encryption creates a random key that exists only in local memory", (
            "encrypted", True, key_envelope, plaintext_envelope, key_outside,
        )
        return
    if stage == "encrypted":
        if mutate:
            yield "mutation: serializer embeds key and plaintext fields in the envelope", (
                "serialized", key_local, True, True, key_outside,
            )
        else:
            yield "serializer emits only version, bucket, digest, IV and ciphertext inside the envelope object", (
                "serialized", key_local, False, False, key_outside,
            )
        return
    if stage == "serialized":
        yield "transfer packaging places the key beside the closed envelope inside the local XMTP plaintext payload", (
            "e2ee-payload", key_local, key_envelope, plaintext_envelope, key_outside,
        )
        return
    if stage == "e2ee-payload":
        if mutate and key_envelope:
            yield "mutation: network layer forwards the key-bearing payload without XMTP encryption", (
                "boundary", key_local, key_envelope, plaintext_envelope, True,
            )
        else:
            yield "XMTP encryption is the network boundary: the wire/Hub view contains ciphertext, not the key", (
                "boundary", key_local, key_envelope, plaintext_envelope, False,
            )


def attachment_key_never_leaves_e2ee_boundary(state: KeyState) -> bool:
    return not state[2] and not state[4]


def attachment_plaintext_never_enters_serialized_envelope(state: KeyState) -> bool:
    return not state[3]


def fmt_key(state: KeyState) -> str:
    return (
        f"stage={state[0]}, keyLocal={state[1]}, keyInEnvelope={state[2]}, plaintextInEnvelope={state[3]}, "
        f"keyOutsideBoundary={state[4]}"
    )


# ---------------------------------------------------------------------------
# Composer attachment send-gate recovery
# ---------------------------------------------------------------------------

SendGateState = tuple[
    str,   # idle / validating / sending / failed / done
    bool,  # composer send-in-flight gate is held
    bool,  # attachment packet was emitted
]

SEND_GATE_INITIAL: SendGateState = ("idle", False, False)


def send_gate_successors(state: SendGateState, *, mutate: bool = False) -> Iterable[tuple[str, SendGateState]]:
    phase, in_flight, packet = state
    if phase == "idle":
        yield "user submits a prepared encrypted attachment", ("validating", True, packet)
        return
    if phase == "validating":
        # The transport serializer can reject an oversized XMTP payload after
        # the composer has already set sendInFlight/current sending state.
        # Locking or remounting is not required for this smaller race: the
        # early error return itself is the modeled boundary.
        yield "attachment transport validation rejects the outbound payload", (
            "failed", in_flight, packet,
        )
        yield "attachment transport validation accepts the outbound payload", ("sending", in_flight, packet)
        return
    if phase == "sending":
        yield "XMTP send promise settles and the finally block releases the composer gate", (
            "done", False, True,
        )


def attachment_validation_failure_releases_send_gate(state: SendGateState) -> bool:
    phase, in_flight, _packet = state
    return phase != "failed" or not in_flight


def fmt_send_gate(state: SendGateState) -> str:
    return f"phase={state[0]}, sendInFlight={state[1]}, packet={state[2]}"



def run_checks(*, mutate: bool = False):
    checks = []
    for name, predicate in (
        (
            "successful chunk decryption always preserves the original chunk order and content positions",
            successful_decryption_preserves_chunk_order,
        ),
        (
            "ciphertext tampering, reordering, truncation, or stale digests are rejected before plaintext output",
            every_tamper_is_rejected_before_plaintext,
        ),
    ):
        result = bfs_check(
            model="encrypted-attachment-aad-integrity",
            invariant=name,
            initial=(AAD_INITIAL,),
            successors=lambda s: aad_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_aad, "counterexample" if mutate else "proved"))

    nonce = bfs_check(
        model="encrypted-attachment-nonce-uniqueness",
        invariant="every ciphertext chunk uses a unique AES-GCM nonce under one attachment key",
        initial=(NONCE_INITIAL,),
        successors=lambda s: nonce_successors(s, mutate=mutate),
        holds=every_chunk_nonce_is_unique_under_one_key,
    )
    checks.append((nonce, fmt_nonce, "counterexample" if mutate else "proved"))

    for name, predicate in (
        (
            "cancelling attachment encryption leaves no exposed ciphertext residue and emits no network packet",
            cancellation_leaves_no_residue_and_no_packets,
        ),
        (
            "a stale attachment generation can never complete after cancellation",
            stale_generation_can_never_complete_after_cancel,
        ),
    ):
        result = bfs_check(
            model="encrypted-attachment-cancellation",
            invariant=name,
            initial=(CANCEL_INITIAL,),
            successors=lambda s: cancel_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_cancel, "counterexample" if mutate else "proved"))

    for name, predicate in (
        (
            "the attachment decryption key never leaves the local end-to-end ciphertext boundary",
            attachment_key_never_leaves_e2ee_boundary,
        ),
        (
            "attachment plaintext never enters the serialized envelope",
            attachment_plaintext_never_enters_serialized_envelope,
        ),
    ):
        result = bfs_check(
            model="encrypted-attachment-key-boundary",
            invariant=name,
            initial=(KEY_INITIAL,),
            successors=lambda s: key_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_key, "counterexample" if mutate else "proved"))

    send_gate = bfs_check(
        model="encrypted-attachment-send-gate",
        invariant="attachment transport validation failure always releases the composer send gate",
        initial=(SEND_GATE_INITIAL,),
        successors=lambda s: send_gate_successors(s, mutate=mutate),
        holds=attachment_validation_failure_releases_send_gate,
    )
    checks.append((send_gate, fmt_send_gate, "counterexample"))
    return checks
