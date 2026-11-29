"""Properties for EIP-191 signed nonce binding, expiry and replay safety.

Historical source: m1/WP6 nonce hardening in c574de6: domain-separated text is
rebuilt server-side and nonce consumption is an atomic rowcount-checked update.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from properties.db_utils import reset_database
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings, strategies as st

from app.core.eip191 import (
    ACTION_INVITE_REDEEM,
    build_nonce_message,
    issue_nonce,
    normalize_address,
    recover_signer,
    require_signed_nonce,
)
from app.models.xmtp_auth_nonce import XmtpAuthNonce


@given(st.text(alphabet="0123456789abcdefABCDEFxX", min_size=0, max_size=50))
@settings(max_examples=45)
def test_address_normalization_accepts_exactly_40_hex_digits_after_0x(value):
    valid = len(value) == 42 and value.startswith(("0x", "0X")) and all(
        char in "0123456789abcdefABCDEF" for char in value[2:]
    )
    try:
        normalized = normalize_address(value)
    except HTTPException as exc:
        assert not valid or not value.startswith("0x")
        assert exc.status_code == 422
    else:
        assert valid and value.startswith("0x")
        assert normalized == value.lower()


@given(
    mutation=st.sampled_from(("none", "action", "resource", "address", "nonce", "signature")),
)
@settings(
    max_examples=12,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@pytest.mark.asyncio
async def test_tampered_signed_challenge_never_consumes_nonce(db, mutation):
    await reset_database(db)
    wallet = Account.create()
    resource = f"resource-{wallet.address[-8:]}"
    nonce, message, _ = await issue_nonce(
        db,
        action=ACTION_INVITE_REDEEM,
        resource=resource,
        address=wallet.address,
    )
    await db.commit()
    signature = "0x" + wallet.sign_message(encode_defunct(text=message)).signature.hex().removeprefix("0x")

    action = ACTION_INVITE_REDEEM
    challenged_resource = resource
    address = wallet.address
    challenged_nonce = nonce
    challenged_signature = signature
    if mutation == "action":
        action = "bind-address"
    elif mutation == "resource":
        challenged_resource = resource + "-other"
    elif mutation == "address":
        address = Account.create().address
    elif mutation == "nonce":
        challenged_nonce = nonce + "x"
    elif mutation == "signature":
        replacement = "0" if challenged_signature[-1] != "0" else "1"
        challenged_signature = challenged_signature[:-1] + replacement

    try:
        await require_signed_nonce(
            db,
            action=action,
            resource=challenged_resource,
            address=address,
            nonce=challenged_nonce,
            signature=challenged_signature,
        )
    except HTTPException as exc:
        assert mutation != "none"
        assert exc.status_code == 422
        await db.rollback()
        row = await db.get(XmtpAuthNonce, nonce)
        assert row.consumed_at is None
    else:
        assert mutation == "none"
        row = await db.get(XmtpAuthNonce, nonce)
        assert row.consumed_at is not None

        with pytest.raises(HTTPException) as replay:
            await require_signed_nonce(
                db,
                action=ACTION_INVITE_REDEEM,
                resource=resource,
                address=wallet.address,
                nonce=nonce,
                signature=signature,
            )
        assert replay.value.status_code == 409


@given(delta_seconds=st.one_of(st.integers(min_value=-120, max_value=0), st.integers(min_value=31, max_value=150)))
@settings(
    max_examples=10,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@pytest.mark.asyncio
async def test_expiry_boundary_is_enforced_even_with_a_valid_signature(db, delta_seconds):
    await reset_database(db)
    wallet = Account.create()
    resource = f"expiry-{wallet.address[-8:]}"
    nonce, _, _ = await issue_nonce(
        db,
        action=ACTION_INVITE_REDEEM,
        resource=resource,
        address=wallet.address,
    )
    row = await db.get(XmtpAuthNonce, nonce)
    row.expires_at = datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)
    await db.commit()
    message = build_nonce_message(row.action, row.resource, row.address, row.nonce, row.expires_at)
    signature = "0x" + wallet.sign_message(encode_defunct(text=message)).signature.hex().removeprefix("0x")

    if delta_seconds <= 0:
        with pytest.raises(HTTPException) as caught:
            await require_signed_nonce(
                db,
                action=row.action,
                resource=row.resource,
                address=row.address,
                nonce=nonce,
                signature=signature,
            )
        assert caught.value.status_code == 410
        await db.rollback()
        await db.refresh(row)
        assert row.consumed_at is None
    else:
        await require_signed_nonce(
            db,
            action=row.action,
            resource=row.resource,
            address=row.address,
            nonce=nonce,
            signature=signature,
        )
        await db.refresh(row)
        assert row.consumed_at is not None


@given(st.binary(min_size=65, max_size=65))
@settings(max_examples=20)
def test_arbitrary_65_byte_signatures_never_crash_recovery(signature_bytes):
    signature = "0x" + signature_bytes.hex()
    try:
        recovered = recover_signer("MAPR-XP1\ntest", signature)
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        assert recovered.startswith("0x") and len(recovered) == 42
