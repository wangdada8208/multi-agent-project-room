"""Model 60 — Wave 112B A2A client idempotency-key boundary.

Grounding: ``backend/app/a2a/http_protocol.py`` treats the presence of either
``client_message_id`` or ``clientMessageId`` as a strict opt-in: the raw value
must already be a nonempty string.  It is not coerced, stripped, truncated, or
silently replaced by ``messageId``.  Only when neither client key is present
does the legacy standard message id fallback apply.  Accepted keys must match
``^[A-Za-z0-9_.:-]{1,128}$`` and validation precedes task storage.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-a2a-client-idempotency-key-exact-string-boundary"
MAX_KEY = 128

# Values are (present, kind, text).  Kind distinguishes exact strings from
# ints, floats, bools, lists, dicts, and None without putting unhashable values
# in the state.
ABSENT = (False, "none", "")
def V(kind: str, text: str = "") -> tuple[bool, str, str]:
    return (True, kind, text)

# case -> (snake client_message_id, camel clientMessageId, standard message id)
CASES = {
    "camel-valid-simple": (ABSENT, V("str", "client-1"), ABSENT),
    "snake-valid-simple": (V("str", "client-1"), ABSENT, ABSENT),
    "camel-valid-max128": (ABSENT, V("str", "a" * MAX_KEY), ABSENT),
    "camel-valid-punctuation": (ABSENT, V("str", "A.b_c:d-1"), ABSENT),
    "camel-empty": (ABSENT, V("str", ""), ABSENT),
    "camel-none": (ABSENT, V("none", ""), ABSENT),
    "camel-int-zero": (ABSENT, V("int", "0"), ABSENT),
    "camel-int": (ABSENT, V("int", "123"), ABSENT),
    "camel-float": (ABSENT, V("float", "1.5"), ABSENT),
    "camel-bool": (ABSENT, V("bool", "True"), ABSENT),
    "camel-list": (ABSENT, V("list", "[]"), ABSENT),
    "camel-dict": (ABSENT, V("dict", "{}"), ABSENT),
    "camel-whitespace-only": (ABSENT, V("str", "   "), ABSENT),
    "camel-padded-valid-inside": (ABSENT, V("str", "  client-1  "), ABSENT),
    "camel-overlong129": (ABSENT, V("str", "a" * (MAX_KEY + 1)), ABSENT),
    "camel-slash": (ABSENT, V("str", "a/b"), ABSENT),
    "both-snake-invalid-camel-valid": (V("int", "123"), V("str", "camel-ok"), ABSENT),
    "both-snake-valid-camel-invalid": (V("str", "snake-ok"), V("int", "123"), ABSENT),
    "invalid-client-plus-valid-messageid": (ABSENT, V("int", "123"), V("str", "standard-1")),
    "absent-client-valid-messageid": (ABSENT, ABSENT, V("str", "  standard-1  ")),
    "absent-client-empty-messageid": (ABSENT, ABSENT, V("str", "")),
    "absent-client-int-messageid": (ABSENT, ABSENT, V("int", "123")),
    "valid-client-plus-different-messageid": (ABSENT, V("str", "client-wins"), V("str", "standard-loses")),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    rejected: bool = False
    status: int = 0
    key_kind: str = ""
    key: str = ""
    fallback_used: bool = False
    task_inserted: bool = False
    sql_touched: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _regex_ok(text: str) -> bool:
    return 1 <= len(text) <= MAX_KEY and all(ch.isascii() and (ch.isalnum() or ch in "_.:-") for ch in text)


def _display(kind: str, text: str) -> str:
    if kind == "str":
        return text
    return text


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    snake, camel, std = CASES[state.case]
    events: list[str] = ["parse-message-metadata"]
    sql_touched = False
    if mutation == "sql-before-validation":
        sql_touched = True
        events.append("task-sql-before-validation")

    if mutation == "camel-overrides-snake" and camel[0]:
        selected = camel
        events.append("mutation-camel-precedence")
    elif snake[0]:
        selected = snake
        events.append("select-snake-client-message-id")
    elif camel[0]:
        selected = camel
        events.append("select-camel-client-message-id")
    else:
        selected = ABSENT
        events.append("no-client-idempotency-key-present")

    present, kind, text = selected
    invalid = False
    key = ""
    key_kind = ""
    if present:
        key_kind = kind
        if mutation == "coerce-nonstring" and kind != "str":
            kind = "str"
            text = _display(key_kind, text).strip()
            events.append("mutation-coerce-nonstring-key")
        if mutation == "strip-key" and kind == "str":
            text = text.strip()
            events.append("mutation-strip-client-key")
        if mutation == "truncate-key" and kind == "str":
            text = text[:MAX_KEY]
            events.append("mutation-truncate-client-key")
        if mutation == "drop-client-key":
            present = False
            events.append("mutation-drop-client-key")
        if present:
            if kind != "str" or not text:
                invalid = True
                events.append("client-key-not-exact-nonempty-string")
            elif mutation == "reject-max-boundary" and len(text) == MAX_KEY:
                invalid = True
                events.append("mutation-reject-max-boundary")
            elif mutation == "regex-omitted" or _regex_ok(text):
                key = text
                events.append("client-key-accepted-verbatim")
            else:
                invalid = True
                events.append("client-key-regex-rejected")
            if invalid and mutation == "empty-fallback" and not text:
                invalid = False
                present = False
                events.append("mutation-empty-key-falls-back")

    fallback_used = False
    if invalid and mutation == "fallback-overrides-invalid":
        invalid = False
        key = ""
        events.append("mutation-valid-messageid-overrides-invalid-client-key")
    if invalid:
        events.append("reject-400-invalid-idempotency-key")
        yield "validate the client idempotency key before task storage", replace(
            state,
            terminal=True,
            rejected=True,
            status=400,
            key_kind=key_kind,
            sql_touched=sql_touched,
            events=tuple(events),
        )
        return

    if not key and std[0]:
        skind, stext = std[1], std[2]
        # The legacy fallback deliberately keeps old behavior: it stringifies and
        # strips the standard message id.  That leniency never applies when a
        # client key was present.
        candidate = str(stext).strip()
        if candidate:
            key = candidate
            fallback_used = True
            key_kind = "fallback-message-id"
            events.append("legacy-messageid-fallback-strip")

    if key and mutation != "regex-omitted" and not _regex_ok(key):
        events.append("reject-400-invalid-idempotency-key")
        yield "validate the derived idempotency key before task storage", replace(
            state,
            terminal=True,
            rejected=True,
            status=400,
            key=key,
            key_kind=key_kind,
            fallback_used=fallback_used,
            sql_touched=sql_touched,
            events=tuple(events),
        )
        return

    sql_touched = True
    events.extend(("idempotency-key-validated-before-sql", "lookup-duplicate-and-insert-task"))
    yield "store the task with the validated key or with no key", replace(
        state,
        terminal=True,
        accepted=True,
        status=200,
        key=key,
        key_kind=key_kind,
        fallback_used=fallback_used,
        task_inserted=True,
        sql_touched=sql_touched,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"idem[{s.case}, status={s.status}, key={s.key!r}, fallback={s.fallback_used}, inserted={s.task_inserted}]"


def present_nonstring_or_empty_keys_reject(s: S) -> bool:
    if not s.terminal or s.case not in {
        "camel-empty", "camel-none", "camel-int-zero", "camel-int", "camel-float", "camel-bool", "camel-list", "camel-dict"
    }:
        return True
    return s.rejected and s.status == 400 and not s.task_inserted


def present_keys_are_never_type_coerced(s: S) -> bool:
    if not s.terminal or s.case not in {"camel-int-zero", "camel-int", "camel-float", "camel-bool", "camel-list", "camel-dict"}:
        return True
    return s.key_kind not in {"str", "fallback-message-id"} and s.rejected


def present_keys_are_never_trimmed_into_validity(s: S) -> bool:
    if not s.terminal or s.case not in {"camel-whitespace-only", "camel-padded-valid-inside"}:
        return True
    return s.rejected and not s.task_inserted


def overlong_keys_are_rejected_not_truncated(s: S) -> bool:
    if not s.terminal or s.case != "camel-overlong129":
        return True
    return s.rejected and len(s.key) != MAX_KEY and not s.task_inserted


def key_alphabet_is_closed_and_bounded(s: S) -> bool:
    if not s.terminal or s.case != "camel-slash":
        return True
    return s.rejected and s.status == 400


def exact_boundary_and_punctuation_keys_round_trip(s: S) -> bool:
    if not s.terminal:
        return True
    if s.case == "camel-valid-max128":
        return s.accepted and s.key == "a" * MAX_KEY and len(s.key) == MAX_KEY
    if s.case == "camel-valid-punctuation":
        return s.accepted and s.key == "A.b_c:d-1"
    if s.case in {"camel-valid-simple", "snake-valid-simple"}:
        return s.accepted and s.key == "client-1"
    return True


def snake_key_has_deterministic_precedence_over_camel(s: S) -> bool:
    if not s.terminal:
        return True
    if s.case == "both-snake-invalid-camel-valid":
        return s.rejected and not s.task_inserted
    if s.case == "both-snake-valid-camel-invalid":
        return s.accepted and s.key == "snake-ok"
    return True


def invalid_present_key_never_falls_back_to_messageid(s: S) -> bool:
    if not s.terminal or s.case != "invalid-client-plus-valid-messageid":
        return True
    return s.rejected and not s.fallback_used and not s.task_inserted


def absent_key_uses_legacy_stripped_messageid_fallback(s: S) -> bool:
    if not s.terminal or s.case not in {"absent-client-valid-messageid", "absent-client-int-messageid"}:
        return True
    return s.accepted and s.fallback_used and s.key == "standard-1" if s.case == "absent-client-valid-messageid" else s.accepted and s.fallback_used and s.key == "123"


def empty_legacy_messageid_means_no_idempotency_key(s: S) -> bool:
    if not s.terminal or s.case != "absent-client-empty-messageid":
        return True
    return s.accepted and not s.fallback_used and s.key == "" and s.task_inserted


def validation_precedes_task_sql_and_insertion(s: S) -> bool:
    if not s.terminal:
        return True
    if "task-sql-before-validation" in s.events:
        return False
    if s.rejected:
        return not s.task_inserted
    return "idempotency-key-validated-before-sql" in s.events


def valid_client_key_wins_over_standard_messageid(s: S) -> bool:
    if not s.terminal or s.case != "valid-client-plus-different-messageid":
        return True
    return s.accepted and s.key == "client-wins" and not s.fallback_used


SPECS = (
    ("present nonstring or empty client keys reject before insertion", present_nonstring_or_empty_keys_reject),
    ("present client keys are never type coerced", present_keys_are_never_type_coerced),
    ("present client keys are never trimmed into validity", present_keys_are_never_trimmed_into_validity),
    ("overlong client keys are rejected not truncated", overlong_keys_are_rejected_not_truncated),
    ("the client key alphabet is closed and bounded", key_alphabet_is_closed_and_bounded),
    ("exact boundary and punctuation keys round trip unchanged", exact_boundary_and_punctuation_keys_round_trip),
    ("snake client key has deterministic precedence over camel key", snake_key_has_deterministic_precedence_over_camel),
    ("an invalid present client key never falls back to messageId", invalid_present_key_never_falls_back_to_messageid),
    ("an absent client key uses only the legacy stripped messageId fallback", absent_key_uses_legacy_stripped_messageid_fallback),
    ("an empty legacy messageId means no idempotency key", empty_legacy_messageid_means_no_idempotency_key),
    ("idempotency validation precedes task SQL and insertion", validation_precedes_task_sql_and_insertion),
    ("a valid client key wins over the standard messageId", valid_client_key_wins_over_standard_messageid),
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
        ("coerce-nonstring", "mutation coercing nonstring client keys weakens the exact type gate", present_nonstring_or_empty_keys_reject),
        ("coerce-nonstring", "mutation coercing key types hides the original schema violation", present_keys_are_never_type_coerced),
        ("strip-key", "mutation stripping client keys silently changes the idempotency identity", present_keys_are_never_trimmed_into_validity),
        ("truncate-key", "mutation truncating overlong keys collides distinct idempotency identities", overlong_keys_are_rejected_not_truncated),
        ("regex-omitted", "mutation omitting the closed alphabet admits unsafe key text", key_alphabet_is_closed_and_bounded),
        ("reject-max-boundary", "mutation rejecting the exact 128 byte boundary breaks valid clients", exact_boundary_and_punctuation_keys_round_trip),
        ("camel-overrides-snake", "mutation reversing key precedence makes the wire contract nondeterministic", snake_key_has_deterministic_precedence_over_camel),
        ("fallback-overrides-invalid", "mutation falling back after an invalid client key bypasses fail closed validation", invalid_present_key_never_falls_back_to_messageid),
        ("drop-client-key", "mutation dropping the client key lets messageId replace the explicit identity", valid_client_key_wins_over_standard_messageid),
        ("sql-before-validation", "mutation touching task SQL before validation reverses the boundary", validation_precedes_task_sql_and_insertion),
        ("empty-fallback", "mutation treating an empty client key as absent reopens silent fallback", present_nonstring_or_empty_keys_reject),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
