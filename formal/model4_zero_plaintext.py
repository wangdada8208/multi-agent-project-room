"""Model 4 — E2EE zero-plaintext dataflow boundary.

Grounding (real code, commit 2d1bef3):
- Chat bodies are refused before persistence for XMTP rooms:
  backend/app/chat/service.py:74-89; websocket persistence reports
  body_not_on_hub at backend/app/chat/ws_handler.py:597-615.
- File and knowledge-document bodies are rejected for XMTP rooms:
  backend/app/files/routes.py:33-34 and backend/app/knowledge/routes.py:33-34.
- A2A plaintext submission rejects XMTP rooms:
  backend/app/a2a/http_protocol.py:217-248.
- Approval free text rejects XMTP rooms:
  backend/app/approval/routes.py:39-75 and 99-123.
- Activity input schemas are strict allowlists and forbid payload/content-like
  keys: backend/app/activity/schemas.py:1-14, 24-64, 67-130.  XMTP reads omit
  approval titles, task queries/results, and event payloads:
  backend/app/activity/service.py:500-520 and 604-650.
- Checklist writes are AES-GCM ciphertext only, scoped by room+identity and
  serialized per key: frontend/src/lib/encryptedRoomChecklist.ts:115-145;
  reads decrypt only in memory at 147-181.
- Helper work-state POST serializes exactly one field, ``work_state``:
  workers/xmtp-member/src/helper/workStateReporter.ts:105-123; the Hub schema
  also forbids extras at backend/app/helper/work_state.py:36-42.
- Room ``settings`` is a closed safe-metadata schema
  (backend/app/api/rooms.py:28-49).  Validation rejects unsupported keys,
  plaintext-carrying key names at any nesting depth, unsafe value shapes,
  excessive size/depth and forbidden scope tokens (206-224) before storage.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

# Bits are successful plaintext writes or unsafe retained forms.  Safe
# ciphertext/metadata writes are represented separately so the proof is not
# "nothing ever writes"; it is "writes that occur carry only safe labels".
DataState = tuple[
    bool,  # chat plaintext in Hub
    bool,  # task plaintext in Hub
    bool,  # file/document plaintext in Hub
    bool,  # approval plaintext in Hub
    bool,  # activity plaintext in Hub
    bool,  # settings plaintext covert channel in Hub
    bool,  # browser checklist plaintext at rest
    bool,  # browser checklist ciphertext at rest
    bool,  # helper plaintext in Hub
    bool,  # helper safe enum in Hub
]

INITIAL: DataState = (False,) * 10


def successors(state: DataState, *, mutate: bool = False, include_settings: bool = True) -> Iterable[tuple[str, DataState]]:
    chat, task, filedoc, approval, activity, settings_plain, checklist_plain, checklist_cipher, helper_plain, helper_safe = state

    # Designated body-carrying surfaces.  In the real XMTP implementation each
    # is rejected before storage.  Mutation removes the chat transport guard;
    # the checker must then catch a plaintext write.
    if mutate and not chat:
        yield "mutation: chat transport guard removed; plaintext message lands in Hub messages", (
            True, task, filedoc, approval, activity, settings_plain, checklist_plain, checklist_cipher, helper_plain, helper_safe,
        )
    else:
        yield "plaintext chat body submitted to XMTP room is rejected before persistence", state
    yield "file/document body submitted to XMTP room is rejected with body_not_on_hub", state
    yield "A2A plaintext task submitted to XMTP room is rejected before task storage", state
    yield "approval free text submitted to XMTP room is rejected before approval storage", state
    yield "activity event carrying payload/content/params keys is rejected by extra=forbid", state

    # The local checklist write is a real write, but the at-rest label is
    # ciphertext.  Key material is an input to derivation and is not written.
    if not checklist_cipher:
        yield "checklist save writes AES-GCM ciphertext to browser storage only", (
            chat, task, filedoc, approval, activity, settings_plain, checklist_plain, True, helper_plain, helper_safe,
        )
    yield "checklist save attempted while locked writes nothing", state

    # Helper reporter body type has exactly one enum field.  It is stored as
    # ephemeral safe metadata, never as plaintext content.  The mutation
    # removes that one-field/schema boundary so the browser+helper proof is
    # also non-vacuous rather than true by omission.
    if mutate and not helper_plain:
        yield "mutation: helper schema guard removed; plaintext key material is accepted in Hub", (
            chat, task, filedoc, approval, activity, settings_plain, checklist_plain, checklist_cipher, True, helper_safe,
        )
    elif not helper_safe:
        yield "helper reports only the work_state enum", (
            chat, task, filedoc, approval, activity, settings_plain, checklist_plain, checklist_cipher, helper_plain, True,
        )

    if include_settings and not settings_plain:
        if mutate:
            yield "mutation: settings schema guard removed; {'content': plaintext} is accepted and Hub stores it", (
                chat, task, filedoc, approval, activity, True, checklist_plain, checklist_cipher, helper_plain, helper_safe,
            )
        else:
            yield "owner writes {'content': plaintext} inside settings dict; schema validation rejects it before storage", state


def no_plaintext_in_designated_hub_body_surfaces(state: DataState) -> bool:
    chat, task, filedoc, approval, activity, _settings, _cp, _cc, helper_plain, _hs = state
    return not (chat or task or filedoc or approval or activity or helper_plain)


def no_plaintext_covert_channel_in_hub(state: DataState) -> bool:
    return not state[5]


def browser_and_helper_writes_stay_safe(state: DataState) -> bool:
    _chat, _task, _fd, _ap, _act, _settings, checklist_plain, _cipher, helper_plain, _helper_safe = state
    return not checklist_plain and not helper_plain


def fmt(state: DataState) -> str:
    names = (
        "chatPlain", "taskPlain", "fileDocPlain", "approvalPlain", "activityPlain",
        "settingsPlain", "checklistPlain", "checklistCipher", "helperPlain", "helperSafeEnum",
    )
    return "{" + ", ".join(f"{name}={value}" for name, value in zip(names, state)) + "}"


def run_checks(*, mutate: bool = False):
    checks = []
    designated = bfs_check(
        model="zero-plaintext-dataflow",
        invariant="designated XMTP body surfaces never store plaintext in Hub",
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutate=mutate, include_settings=False),
        holds=no_plaintext_in_designated_hub_body_surfaces,
    )
    checks.append((designated, fmt, "counterexample" if mutate else "proved"))

    settings = bfs_check(
        model="zero-plaintext-dataflow",
        invariant="no Hub-writable room metadata field can carry plaintext as a covert channel",
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutate=mutate, include_settings=True),
        holds=no_plaintext_covert_channel_in_hub,
    )
    checks.append((settings, fmt, "counterexample" if mutate else "proved"))

    local = bfs_check(
        model="zero-plaintext-dataflow",
        invariant="checklist browser storage and helper reports contain no plaintext or key material",
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutate=mutate, include_settings=False),
        holds=browser_and_helper_writes_stay_safe,
    )
    checks.append((local, fmt, "counterexample" if mutate else "proved"))
    return checks
