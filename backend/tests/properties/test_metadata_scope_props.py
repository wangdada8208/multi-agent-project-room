"""Properties for invite-scope and room-settings metadata validation.

Historical sources: c574de6 (m1/WP9 safe metadata), 65649b7 (storage boundary),
and 2cce62d (plain-language fixed validation responses).
"""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from hypothesis import assume, given, settings, strategies as st

from app.api.invites import scope_is_forbidden, validate_scope_list, _scopes_within
from app.api.rooms import validate_room_settings_payload
from app.api.templates import _validate_house_rules

_VALID_SCOPE = st.from_regex(r"[a-z][a-z0-9_.]{0,24}", fullmatch=True)
_FORBIDDEN_SCOPE = st.one_of(
    st.just("data.export_all"),
    st.builds(
        lambda prefix, suffix: prefix + suffix,
        st.sampled_from(("payment.", "banking.", "credentials.", "password.", "card.", "wallet.")),
        st.text(alphabet="abcxyz0123456789_.", min_size=1, max_size=12),
    ),
)


def _normalized_valid_entries(raw_scopes):
    out = []
    for raw in raw_scopes:
        normalized = (raw or "").strip().lower()
        if normalized not in out:
            out.append(normalized)
    return out


@given(st.lists(_VALID_SCOPE, max_size=32))
def test_valid_scope_lists_normalize_dedupe_and_preserve_first_order(scopes):
    cleaned = validate_scope_list(scopes)
    assert cleaned == _normalized_valid_entries(scopes)
    assert len(cleaned) == len(set(cleaned))
    assert all(not scope_is_forbidden(scope) for scope in cleaned)


@given(st.lists(_VALID_SCOPE, max_size=16), _FORBIDDEN_SCOPE, st.integers(min_value=0, max_value=16))
def test_any_forbidden_invite_scope_makes_the_whole_list_unacceptable(scopes, forbidden, index):
    assume(index <= len(scopes))
    scopes = list(scopes)
    scopes.insert(index, forbidden)
    with pytest.raises(HTTPException) as caught:
        validate_scope_list(scopes)
    assert caught.value.status_code == 422


@given(st.lists(_VALID_SCOPE, max_size=16), st.lists(_VALID_SCOPE, max_size=16))
def test_approved_scopes_are_accepted_exactly_when_subset_of_proposed(proposed, approved):
    proposed_normalized = _normalized_valid_entries(proposed)
    approved_normalized = _normalized_valid_entries(approved)
    is_subset = set(approved_normalized) <= set(proposed_normalized)
    try:
        _scopes_within(approved, proposed)
    except HTTPException as exc:
        assert not is_subset
        assert exc.status_code == 422
    else:
        assert is_subset


_SAFE_KEY = st.text(alphabet="abcdefghij0123456789_-", min_size=1, max_size=12).filter(
    lambda key: "scope" not in key.lower()
)
_JSON_SCALAR = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1000, max_value=1000),
    st.floats(min_value=-1000, max_value=1000, allow_nan=False, allow_infinity=False),
    st.text(alphabet="abcXYZ 0123456789_-", max_size=24),
)
_JSON_VALUE = st.recursive(
    _JSON_SCALAR,
    lambda children: st.one_of(
        st.lists(children, max_size=4),
        st.dictionaries(_SAFE_KEY, children, max_size=4),
    ),
    max_leaves=24,
)


def _contains_forbidden_token(value) -> bool:
    if isinstance(value, str):
        return scope_is_forbidden(value)
    if isinstance(value, dict):
        return any(
            (isinstance(key, str) and scope_is_forbidden(key)) or _contains_forbidden_token(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_forbidden_token(item) for item in value)
    return False


@given(st.dictionaries(_SAFE_KEY, _JSON_VALUE, max_size=5))
@settings(max_examples=35)
def test_benign_json_metadata_round_trips_without_schema_widening(settings_payload):
    assume(not _contains_forbidden_token(settings_payload))
    accepted = validate_room_settings_payload(settings_payload)
    assert accepted is settings_payload
    json.dumps(accepted, ensure_ascii=False)


@given(_FORBIDDEN_SCOPE, st.integers(min_value=0, max_value=8), st.booleans())
def test_forbidden_scope_is_rejected_at_any_nesting_depth(forbidden, depth, use_list):
    value = forbidden
    for _ in range(depth):
        value = [value] if use_list else {"nested": value}
    with pytest.raises(HTTPException) as caught:
        validate_room_settings_payload({"metadata": value})
    assert caught.value.status_code == 422


@given(st.one_of(st.just("*"), _VALID_SCOPE), st.text(alphabet="abcdefghijklmnopqrstuvwxyz", max_size=12))
def test_house_rule_decisions_can_never_auto_grant_authority(scope, decision):
    payload = {"scopes": {scope: decision}, "notes": []}
    try:
        cleaned = _validate_house_rules(payload)
    except HTTPException as exc:
        assert decision not in {"ask", "cannot"}
        assert exc.status_code == 422
    else:
        assert decision in {"ask", "cannot"}
        assert cleaned["scopes"] == {scope.strip().lower(): decision}
        assert decision != "allow"


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=16))
def test_house_rules_reject_extra_keys_instead_of_ignoring_them(extra_key):
    assume(extra_key not in {"scopes", "notes"})
    with pytest.raises(HTTPException) as caught:
        _validate_house_rules({"scopes": {}, "notes": [], extra_key: "unexpected"})
    assert caught.value.status_code == 422
