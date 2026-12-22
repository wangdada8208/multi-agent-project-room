"""Model 60 — Wave 112B ListTasks page-token and scan bounds.

Grounding: ``backend/app/a2a/http_protocol.py`` converts ``pageToken`` with
``int(params.page_token or '0')`` and rejects negative values and values above
``2**63 - 1`` before any OFFSET executes.  Page size is bounded at 100.  The
pagination loop scans SQL rows in batches of 64 up to 4096 rows, filters with
``check_task``, fills pages from the visible stream, and points the next token
at the first extra visible row rather than past visible rows.  SQL rows and
permission checks are represented as visibility labels.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-listtasks-int64-token-permission-filtered-scan-boundary"
MAX_OFFSET = 2**63 - 1
SCAN_BATCH = 64
SCAN_LIMIT = 4096
MAX_PAGE_SIZE = 100


def rows(spec: str) -> tuple[tuple[str, bool], ...]:
    if spec == "hidden-gap":
        return (
            ("r0", False), ("r1", False), ("v2", True), ("v3", True), ("v4", True),
        )
    if spec == "exact-page":
        return (("v0", True), ("v1", True))
    if spec == "scan-limit":
        return tuple((f"h{i}", False) for i in range(SCAN_LIMIT)) + (("tail", True),)
    return ()


# case -> (token text, page size, row scenario)
CASES = {
    "token-absent": ("", 1, "empty"),
    "token-zero": ("0", 1, "empty"),
    "token-one": ("1", 1, "empty"),
    "token-plus-one": ("+1", 1, "empty"),
    "token-padded-one": (" 1", 1, "empty"),
    "token-leading-zero": ("0001", 1, "empty"),
    "token-max-int64": (str(MAX_OFFSET), 1, "empty"),
    "token-negative": ("-1", 1, "empty"),
    "token-negative-large": (str(-(2**63)), 1, "empty"),
    "token-over-int64": (str(MAX_OFFSET + 1), 1, "empty"),
    "token-huge": (str(2**80), 1, "empty"),
    "token-text": ("abc", 1, "empty"),
    "token-decimal": ("1.5", 1, "empty"),
    "page-size-negative": ("0", -1, "empty"),
    "page-size-over100": ("0", MAX_PAGE_SIZE + 1, "empty"),
    "scan-hidden-gap": ("0", 2, "hidden-gap"),
    "scan-exact-page": ("0", 2, "exact-page"),
    "scan-limit-hidden": ("0", 2, "scan-limit"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    rejected: bool = False
    offset: int = -1
    page_size: int = 0
    sql_executed: bool = False
    offset_sql_executed: bool = False
    scan_batches: int = 0
    rows_scanned: int = 0
    emitted: tuple[str, ...] = ()
    hidden_emitted: bool = False
    next_token: str = ""
    scan_limit_hit: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _parse_token(text: str, mutation: str) -> tuple[bool, int]:
    try:
        if mutation == "truncate-decimal":
            value = int(float(text or "0"))
        else:
            value = int(text or "0")
    except (ValueError, TypeError):
        return False, -1
    if mutation == "clamp-negative" and value < 0:
        value = 0
    if mutation == "round-negative" and value != 0:
        value = -value
    if mutation == "accept-overmax":
        return value >= 0, value
    if mutation == "reject-max-boundary" and value == MAX_OFFSET:
        return False, -1
    if value < 0 or value > MAX_OFFSET:
        return False, -1
    return True, value


def _scan(case: str, offset: int, size: int, mutation: str) -> tuple[int, int, tuple[str, ...], bool, str, bool, list[str]]:
    data = rows(CASES[case][2])
    cursor = offset
    scanned = 0
    batches = 0
    emitted: list[str] = []
    hidden_emitted = False
    next_token = ""
    events: list[str] = []
    limit = SCAN_LIMIT * SCAN_LIMIT if mutation == "unbounded-scan" else SCAN_LIMIT
    while scanned < limit and next_token == "":
        batch = data[cursor:cursor + SCAN_BATCH]
        if not batch:
            break
        batches += 1
        events.append(f"scan-batch-{batches}-max64")
        for row_id, visible in batch:
            start = cursor
            cursor += 1
            scanned += 1
            if mutation == "raw-window":
                visible = True
            if not visible:
                continue
            if len(emitted) == size:
                next_token = str(start + (1 if mutation == "next-token-skips" else 0))
                events.append("next-token-at-first-extra-visible-row")
                break
            emitted.append(row_id)
            hidden_emitted = hidden_emitted or row_id.startswith(("h", "r"))
        if len(batch) < SCAN_BATCH:
            break
    scan_limit_hit = scanned >= SCAN_LIMIT and mutation != "unbounded-scan"
    if next_token == "" and scan_limit_hit:
        probe = data[cursor:cursor + 1]
        if probe and mutation != "no-next-token":
            next_token = str(cursor)
            events.append("scan-limit-probe-one-row")
    if mutation == "no-next-token":
        next_token = ""
    return batches, scanned, tuple(emitted), hidden_emitted, next_token, scan_limit_hit, events


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    token, page_size, _scenario = CASES[state.case]
    events: list[str] = ["read-listtasks-params"]
    sql_executed = False
    if mutation == "sql-before-validation":
        sql_executed = True
        events.append("offset-sql-before-validation")

    valid, offset = _parse_token(token, mutation)
    events.append("validate-page-token-before-sql")
    if not valid:
        events.append("reject-invalid-page-token")
        yield "reject the page token before SQL pagination", replace(
            state,
            terminal=True,
            rejected=True,
            sql_executed=sql_executed,
            offset_sql_executed=sql_executed,
            events=tuple(events),
        )
        return

    valid_size = 0 <= page_size <= MAX_PAGE_SIZE
    if mutation == "ignore-page-size":
        valid_size = True
    if not valid_size:
        events.append("reject-invalid-page-size")
        yield "reject the page size before SQL pagination", replace(
            state,
            terminal=True,
            rejected=True,
            offset=offset,
            page_size=page_size,
            sql_executed=sql_executed,
            offset_sql_executed=sql_executed,
            events=tuple(events),
        )
        return

    size = page_size or 50
    events.append("execute-first-bounded-offset-batch")
    scan_batches, scanned, emitted, hidden_emitted, next_token, scan_limit_hit, scan_events = _scan(
        state.case, offset, size, mutation
    )
    events.extend(scan_events)
    yield "scan the permission-filtered task stream in bounded batches", replace(
        state,
        terminal=True,
        accepted=True,
        offset=offset,
        page_size=page_size,
        sql_executed=True,
        offset_sql_executed=True,
        scan_batches=scan_batches,
        rows_scanned=scanned,
        emitted=emitted,
        hidden_emitted=hidden_emitted,
        next_token=next_token,
        scan_limit_hit=scan_limit_hit,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"listtasks[{s.case}, offset={s.offset}, rejected={s.rejected}, emitted={s.emitted}, next={s.next_token or '-'}]"


def negative_tokens_reject_before_sql(s: S) -> bool:
    if not s.terminal or s.case not in {"token-negative", "token-negative-large"}:
        return True
    return s.rejected and not s.offset_sql_executed


def over_int64_tokens_reject_before_sql(s: S) -> bool:
    if not s.terminal or s.case not in {"token-over-int64", "token-huge"}:
        return True
    return s.rejected and not s.offset_sql_executed


def max_int64_token_is_inclusive_and_exact(s: S) -> bool:
    if not s.terminal or s.case != "token-max-int64":
        return True
    return s.accepted and s.offset == MAX_OFFSET


def absent_zero_and_canonical_integer_forms_keep_exact_offsets(s: S) -> bool:
    if not s.terminal:
        return True
    expected = {
        "token-absent": 0,
        "token-zero": 0,
        "token-one": 1,
        "token-plus-one": 1,
        "token-padded-one": 1,
        "token-leading-zero": 1,
    }
    if s.case not in expected:
        return True
    return s.accepted and s.offset == expected[s.case]


def malformed_tokens_reject_without_decimal_truncation(s: S) -> bool:
    if not s.terminal or s.case not in {"token-text", "token-decimal"}:
        return True
    return s.rejected and s.offset != 1 and not s.offset_sql_executed


def page_size_bounds_reject_before_sql(s: S) -> bool:
    if not s.terminal or s.case not in {"page-size-negative", "page-size-over100"}:
        return True
    return s.rejected and not s.offset_sql_executed


def rejected_input_never_executes_offset_sql(s: S) -> bool:
    if not s.terminal or not s.rejected:
        return True
    return not s.offset_sql_executed and "offset-sql-before-validation" not in s.events


def permission_filtered_scan_fills_pages_across_hidden_rows(s: S) -> bool:
    if not s.terminal or s.case != "scan-hidden-gap":
        return True
    return s.accepted and s.emitted == ("v2", "v3") and not s.hidden_emitted


def next_token_points_at_first_extra_visible_row(s: S) -> bool:
    if not s.terminal or s.case != "scan-hidden-gap":
        return True
    return s.next_token == "4"


def exact_pages_do_not_invent_a_next_token(s: S) -> bool:
    if not s.terminal or s.case != "scan-exact-page":
        return True
    return s.emitted == ("v0", "v1") and s.next_token == ""


def scan_batches_and_scan_limit_are_bounded(s: S) -> bool:
    if not s.terminal or s.case != "scan-limit-hidden":
        return True
    return s.scan_batches == SCAN_LIMIT // SCAN_BATCH and s.rows_scanned == SCAN_LIMIT and s.next_token == str(SCAN_LIMIT)


SPECS = (
    ("negative page tokens reject before SQL", negative_tokens_reject_before_sql),
    ("over-int64 page tokens reject before SQL", over_int64_tokens_reject_before_sql),
    ("the max int64 page token is inclusive and exact", max_int64_token_is_inclusive_and_exact),
    ("absent zero and canonical integer forms keep exact offsets", absent_zero_and_canonical_integer_forms_keep_exact_offsets),
    ("malformed tokens reject without decimal truncation", malformed_tokens_reject_without_decimal_truncation),
    ("page size bounds reject before SQL", page_size_bounds_reject_before_sql),
    ("rejected input never executes OFFSET SQL", rejected_input_never_executes_offset_sql),
    ("permission-filtered scanning fills pages across hidden rows", permission_filtered_scan_fills_pages_across_hidden_rows),
    ("next token points at the first extra visible row", next_token_points_at_first_extra_visible_row),
    ("exact pages do not invent a next token", exact_pages_do_not_invent_a_next_token),
    ("scan batches and the scan limit are bounded", scan_batches_and_scan_limit_are_bounded),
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
        ("clamp-negative", "mutation clamping negative tokens hides invalid client input", negative_tokens_reject_before_sql),
        ("accept-overmax", "mutation accepting over-int64 offsets reaches SQL bigint overflow", over_int64_tokens_reject_before_sql),
        ("reject-max-boundary", "mutation rejecting the exact int64 maximum breaks valid pagination", max_int64_token_is_inclusive_and_exact),
        ("round-negative", "mutation rewriting negative offsets corrupts the requested page", absent_zero_and_canonical_integer_forms_keep_exact_offsets),
        ("truncate-decimal", "mutation truncating decimal tokens silently accepts malformed input", malformed_tokens_reject_without_decimal_truncation),
        ("ignore-page-size", "mutation ignoring page size admits unbounded pages", page_size_bounds_reject_before_sql),
        ("sql-before-validation", "mutation executing OFFSET before validation reverses the boundary", rejected_input_never_executes_offset_sql),
        ("raw-window", "mutation returning the raw SQL window leaks hidden rows and skips visible ones", permission_filtered_scan_fills_pages_across_hidden_rows),
        ("next-token-skips", "mutation advancing next token past the extra row skips a visible task", next_token_points_at_first_extra_visible_row),
        ("no-next-token", "mutation omitting the scan-limit probe truncates the visible stream", scan_batches_and_scan_limit_are_bounded),
        ("unbounded-scan", "mutation removing the scan limit allows unbounded reconciliation work", scan_batches_and_scan_limit_are_bounded),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
