"""Deterministic Wave 98B WebSocket ticket session-expiry properties."""
from __future__ import annotations

import math

from hypothesis import assume, given, strategies as st

from app.core.security import ws_ticket_session_expired


_finite_numbers = st.one_of(
    st.integers(min_value=-10**12, max_value=10**12),
    st.floats(
        min_value=-10**12,
        max_value=10**12,
        allow_nan=False,
        allow_infinity=False,
    ),
)


@given(session_exp=_finite_numbers, now=_finite_numbers)
def test_ws_ticket_session_expiry_matches_exact_time_boundary(session_exp, now):
    payload = {"session_exp": session_exp}
    assert ws_ticket_session_expired(payload, now=now) == (float(session_exp) <= float(now))


@given(
    malformed=st.one_of(
        st.none(),
        st.booleans(),
        st.text(),
        st.floats(allow_nan=True, allow_infinity=True),
        st.sampled_from(([], {}, object())),
    ),
    now=_finite_numbers,
)
def test_ws_ticket_malformed_session_expiry_fails_closed(malformed, now):
    assume(not (type(malformed) in (int, float) and math.isfinite(malformed)))
    assert ws_ticket_session_expired({"session_exp": malformed}, now=now) is True


@given(now=_finite_numbers)
def test_ws_ticket_missing_session_expiry_fails_closed(now):
    assert ws_ticket_session_expired({}, now=now) is True
