"""Properties for visible-text and account-identity boundary fixes.

Historical sources: 2cce62d (visible-name boundary), e60636f (cloud-agent
display names), fbd5142/0d8d5c9 (Unicode and punctuation identity collisions).
"""

from __future__ import annotations

import re
import unicodedata
import pytest
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.agent.identity import (
    canonical_identity,
    comparison_identity,
    expand_casefold_candidates,
)
from app.auth.routes import RegisterRequest
from app.core.text import char_has_visible_ink, has_invisible_identity_chars, normalize_visible_name
from app.helper.schemas import CreateSeatViaLocal


def _is_invisible_unicode_modifier(ch: str) -> bool:
    cp = ord(ch)
    return (
        cp == 0x034F
        or 0x17B4 <= cp <= 0x17B5
        or 0x180B <= cp <= 0x180D
        or cp == 0x180F
        or 0xFE00 <= cp <= 0xFE0F
        or 0xE0100 <= cp <= 0xE01EF
    )


def _has_visible_ink(value: str) -> bool:
    return any(
        ch.isprintable()
        and not ch.isspace()
        and ch not in {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}
        and not _is_invisible_unicode_modifier(ch)
        for ch in value
    )


@given(st.one_of(st.none(), st.text(max_size=160)))
def test_visible_name_is_single_line_idempotent_or_rejected(value):
    cleaned = normalize_visible_name(value)
    if value is None:
        assert cleaned is None
        return

    has_visible_ink = _has_visible_ink(value)
    if has_visible_ink:
        assert cleaned is not None
    else:
        assert cleaned is None
        return

    assert cleaned == cleaned.strip()
    assert "\n" not in cleaned and "\r" not in cleaned and "\t" not in cleaned
    assert all((not ch.isspace()) or ch == " " for ch in cleaned)
    assert not re.search(r" {2,}", cleaned)
    assert all(ch.isprintable() or ch in {"\u200c", "\u200d"} for ch in cleaned)
    assert len(cleaned) <= len(value)
    assert normalize_visible_name(cleaned) == cleaned


@given(st.text(max_size=100))
def test_helper_display_name_schema_accepts_only_visible_bounded_names(name):
    payload = {
        "via": "local",
        "room_id": "room-1",
        "agent_key": "codex-main",
        "kind": "codex",
        "display_name": name,
        "xmtp_address": "0x" + "a" * 40,
    }
    try:
        parsed = CreateSeatViaLocal.model_validate(payload)
    except ValidationError:
        assert (
            len(name) == 0
            or len(name) > 64
            or normalize_visible_name(name) is None
        )
    else:
        assert len(name) <= 64
        assert parsed.display_name == normalize_visible_name(name)
        assert parsed.display_name is not None


@given(
    st.text(
        alphabet=st.characters(categories=("L", "M", "Nd"), include_characters="_.-"),
        min_size=3,
        max_size=64,
    )
)
@settings(max_examples=35)
def test_register_username_never_expands_past_storage_key_limit(username):
    canonical = canonical_identity(username)
    keys = (
        unicodedata.normalize("NFKC", username.strip()).casefold(),
        comparison_identity(username),
    )
    invalid_identity = (
        has_invisible_identity_chars(username)
        or has_invisible_identity_chars(canonical)
        or not any(ch.isalnum() for ch in username)
        or not any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical)
    )
    try:
        parsed = RegisterRequest(
            username=username,
            password="secret123",
            display_name="Visible User",
        )
    except ValidationError:
        assert invalid_identity or any(len(key) > 64 for key in keys)
    else:
        assert not invalid_identity
        assert all(len(key) <= 64 for key in keys)
        assert parsed.username == username


@st.composite
def punctuation_equivalent_names(draw):
    pieces = draw(
        st.lists(
            st.text(
                alphabet=st.characters(categories=("Ll", "Lu", "Nd")),
                min_size=1,
                max_size=5,
            ),
            min_size=2,
            max_size=5,
        )
    )
    separator_count = len(pieces) - 1
    separators = ("_", "-", ".", "·", "・")
    left = draw(
        st.lists(st.sampled_from(separators), min_size=separator_count, max_size=separator_count)
    )
    right = draw(
        st.lists(st.sampled_from(separators), min_size=separator_count, max_size=separator_count)
    )

    def join(parts, seps):
        out = parts[0]
        for sep, part in zip(seps, parts[1:]):
            out += sep + part
        return out

    return join(pieces, left), join(pieces, right)


@given(punctuation_equivalent_names())
def test_comparison_identity_treats_account_punctuation_as_one_separator(pair):
    left, right = pair
    assert comparison_identity(left) == comparison_identity(right)


@given(st.text(max_size=80))
def test_comparison_identity_is_deterministic_casefolded_and_never_empty_for_text(value):
    key = comparison_identity(value)
    assert key == comparison_identity(value)
    if not value.strip():
        assert key == ""
    assert comparison_identity(key) == key


@given(
    st.text(
        alphabet=st.characters(
            categories=("Ll", "Lu", "Nd"),
            include_characters="ßẞﬁﬃσςΣKµſ",
        ),
        min_size=1,
        max_size=16,
    )
)
@settings(max_examples=40)
def test_casefold_candidate_expansion_stays_bounded_and_inside_equivalence_class(username):
    candidates = expand_casefold_candidates(username)
    assert len(candidates) <= 64
    assert username in candidates
    assert all(canonical_identity(candidate) == canonical_identity(username) for candidate in candidates)
