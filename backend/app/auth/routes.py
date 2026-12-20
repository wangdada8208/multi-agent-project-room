from __future__ import annotations

from datetime import datetime, timezone
import hmac
import re
import secrets
from typing import Literal, Optional
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.identity import comparison_identity, normalize_unicode_casefold
from app.agent.service import find_username_matches
from app.auth.email_otp import (
    check_email_otp_cooldown,
    email_is_configured,
    issue_email_otp,
    normalize_and_validate_email,
    revoke_email_otp,
    send_verification_email,
    verify_and_consume_email_otp,
)
from app.auth.google_oauth import verify_google_id_token
from app.config import get_settings
from app.core.database import get_db
from app.core.security import (
    bearer_scheme,
    create_access_token,
    decode_access_token,
    get_current_user,
    hash_password,
    issue_ws_ticket,
    revoke_other_sessions,
    revoke_session,
    verify_password,
)
from app.core.text import char_has_visible_ink, has_invisible_identity_chars, normalize_visible_name
from app.models.oauth_account import UserOAuthAccount
from app.models.user import User
from .rate_limit import check_rate_limit, clear_attempts

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


# users.username, users.normalized_username and users.comparison_username are all
# String(64). Casefolding can make a name LONGER than the input (`ß` -> `ss`), so a
# 64-character username can normalise to a 128-character key. The INSERT then blew
# up with a data-truncation error and the endpoint answered 500. Rejecting the
# input as a validation error keeps an unrepresentable name out of the database
# without widening any column (a schema change would need its own migration).
_NAME_KEY_MAX_LENGTH = 64
_SAFE_USERNAME_CHAR_RE = re.compile(r"[^a-z0-9_.-]+")


def _validate_storable_username(value: str) -> str:
    canonical = normalize_unicode_casefold(value)
    if has_invisible_identity_chars(value) or has_invisible_identity_chars(canonical):
        raise ValueError("username must not contain invisible characters")
    if not any(ch.isalnum() for ch in value):
        raise ValueError("username must contain at least one letter or digit")
    if not any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical):
        # Punctuation-only names ("...", "---", "___") all fold to the same
        # comparison key, so the first junk account would block the whole
        # equivalence class while identifying nobody.
        raise ValueError("username must contain at least one letter or digit")
    for key in (normalize_unicode_casefold(value), comparison_identity(value)):
        if len(key) > _NAME_KEY_MAX_LENGTH:
            raise ValueError(
                "username normalizes to a comparison key longer than "
                f"{_NAME_KEY_MAX_LENGTH} characters; please choose a shorter name"
            )
    return value


def _reject_nul_or_surrogate(value: str, *, field_name: str) -> str:
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ValueError(f"{field_name} contains invalid characters")
    return value


def _has_pending_oauth_mutation(db: AsyncSession, user_id: str, provider: str) -> bool:
    for collection in (db.new, db.dirty, db.deleted):
        for obj in collection:
            if (
                isinstance(obj, UserOAuthAccount)
                and obj.user_id == user_id
                and obj.provider == provider
            ):
                return True
    return False


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[\w.-]+$")
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=128)
    user_type: str = Field(default="human", pattern="^(human|agent)$")

    @field_validator("username")
    @classmethod
    def _reject_unstorable_normalized_length(cls, value: str) -> str:
        return _validate_storable_username(value)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        cleaned = normalize_visible_name(value)
        if cleaned is None:
            raise ValueError("显示名不能为空白或不可见字符")
        return cleaned

    @field_validator("password")
    @classmethod
    def _reject_bad_password_chars(cls, value: str) -> str:
        return _reject_nul_or_surrogate(value, field_name="password")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(max_length=128)

    @field_validator("username")
    @classmethod
    def _reject_bad_username_chars(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("username must not be blank")
        _reject_nul_or_surrogate(stripped, field_name="username")
        return stripped

    @field_validator("password")
    @classmethod
    def _reject_bad_password_chars(cls, value: str) -> str:
        return _reject_nul_or_surrogate(value, field_name="password")


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("current_password", "new_password")
    @classmethod
    def _reject_bad_password_chars(cls, value: str) -> str:
        return _reject_nul_or_surrogate(value, field_name="password")


class EmailSendCodeRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    purpose: Literal["register", "login"] = "register"


class EmailRegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    code: str = Field(min_length=6, max_length=12)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=128)
    username: Optional[str] = Field(default=None, min_length=3, max_length=64, pattern=r"^[\w.-]+$")

    @field_validator("username")
    @classmethod
    def _reject_unstorable_normalized_length(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _validate_storable_username(value)

    @field_validator("password")
    @classmethod
    def _reject_bad_password_chars(cls, value: str) -> str:
        return _reject_nul_or_surrogate(value, field_name="password")


class EmailLoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    code: str = Field(min_length=6, max_length=12)


class GoogleLoginRequest(BaseModel):
    credential: str = Field(min_length=10, max_length=8192)


def _auth_response(user: User, *, access_token: str | None = None) -> dict:
    return {
        "user": user.to_dict(include_email=True),
        "access_token": access_token or create_access_token(user.id, user.user_type),
        "token_type": "bearer",
    }


_dummy_hash: str | None = None


def _user_already_locked_in_tx(db: AsyncSession, user: User) -> bool:
    if db.get_bind().dialect.name != "postgresql":
        return False
    locked = db.info.get("mapr_user_cred_locks")
    tx = db.sync_session.get_transaction()
    return bool(locked is not None and tx is not None and locked.get(user.id) is tx)


async def _lock_user_credential_row(db: AsyncSession, user: User) -> User:
    if _user_already_locked_in_tx(db, user):
        return user
    result = await db.execute(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


def _timing_dummy_hash() -> str:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password("mapr-timing-equalizer")
    return _dummy_hash


async def _find_user_by_email(
    db: AsyncSession, normalized_email: str, *, for_update: bool = True
) -> User | None:
    if (
        not isinstance(normalized_email, str)
        or not normalized_email
        or normalized_email != normalized_email.strip()
        or any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in normalized_email)
    ):
        return None
    has_google = exists(
        select(UserOAuthAccount.id).where(
            UserOAuthAccount.user_id == User.id,
            UserOAuthAccount.provider == "google",
        )
    )
    stmt = (
        select(User).where(User.normalized_email == normalized_email).limit(1)
        .add_columns(has_google.label("has_google_binding"))
    )
    postgresql = db.get_bind().dialect.name == "postgresql"
    if for_update and postgresql:
        stmt = stmt.with_for_update(of=User).execution_options(populate_existing=True)
    row = (await db.execute(stmt)).first()
    if row is None:
        return None
    user, has_google_binding = row
    if for_update and postgresql:
        tx = db.sync_session.get_transaction()
        if tx is not None:
            db.info.setdefault("mapr_user_cred_locks", {})[user.id] = tx
            db.info.setdefault("mapr_user_google_bindings", {})[user.id] = (
                bool(has_google_binding),
                tx,
            )
    return user


async def _find_oauth_account(
    db: AsyncSession, *, provider: str, provider_subject: str
) -> UserOAuthAccount | None:
    if (
        not isinstance(provider, str) or not provider.strip()
        or not isinstance(provider_subject, str) or not provider_subject.strip()
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in provider + provider_subject)
    ):
        return None
    result = await db.execute(
        select(UserOAuthAccount, User)
        .outerjoin(User, User.id == UserOAuthAccount.user_id)
        .where(
            UserOAuthAccount.provider == provider,
            UserOAuthAccount.provider_subject == provider_subject,
        )
        .limit(1)
        .execution_options(populate_existing=True)
    )
    row = result.first()
    if row is None:
        return None
    oauth_link, _linked_user = row
    if _linked_user is not None:
        # Keep a strong ref while oauth_link is live so Session.identity_map's
        # weakref does not drop the joined User before the caller's db.get().
        oauth_link._linked_user = _linked_user
    return oauth_link


async def _has_provider_binding(db: AsyncSession, *, user_id: str, provider: str) -> bool:
    if (
        not isinstance(user_id, str) or not user_id
        or not isinstance(provider, str) or not provider
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in user_id + provider)
    ):
        return False
    if provider == "google" and db.get_bind().dialect.name == "postgresql":
        bindings = db.info.get("mapr_user_google_bindings")
        cached = bindings.pop(user_id, None) if bindings is not None else None
        tx = db.sync_session.get_transaction()
        if (
            cached is not None
            and cached[1] is tx
            and tx is not None
            and not _has_pending_oauth_mutation(db, user_id, provider)
        ):
            return cached[0]
    result = await db.execute(
        select(UserOAuthAccount.id)
        .where(
            UserOAuthAccount.user_id == user_id,
            UserOAuthAccount.provider == provider,
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _allocate_unique_username(db: AsyncSession, seed: str) -> str:
    ascii_seed = unicodedata.normalize("NFKC", seed).strip().lower()
    cleaned = _SAFE_USERNAME_CHAR_RE.sub("_", ascii_seed).strip("._-")
    if not cleaned:
        cleaned = "user"
    if len(cleaned) < 3:
        cleaned = f"user_{cleaned}"
    base = cleaned[:48].rstrip("._-") or "user"
    if len(base) < 3:
        base = "user"

    if not await find_username_matches(db, base):
        return base
    for _ in range(16):
        candidate = f"{base}_{secrets.token_hex(3)}"
        if not await find_username_matches(db, candidate):
            return candidate
    return f"user_{secrets.token_hex(6)}"


@router.get("/providers")
async def auth_providers() -> dict:
    settings = get_settings()
    google_client_id = (settings.google_client_id or "").strip()
    return {
        "email_enabled": email_is_configured(settings),
        "google_enabled": bool(google_client_id),
        "google_client_id": google_client_id,
    }


@router.post("/register")
async def register(request: Request, payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> dict:
    canonical_username = normalize_unicode_casefold(payload.username)
    # Reserve the attempt up front: every registration try counts, successful or
    # not, and the reservation happens in the same atomic step as the threshold
    # check so concurrent requests cannot slip past the limit together.
    await check_rate_limit(request, "register", identifier=canonical_username)

    if payload.user_type == "agent":
        secret = get_settings().agent_enrollment_secret.get_secret_value()
        key = request.headers.get("X-Agent-Enrollment-Key", "")
        if not secret or not hmac.compare_digest(key.encode("utf-8"), secret.encode("utf-8")):
            raise HTTPException(status_code=403, detail="Agent enrollment requires administrator authorization")

    # Canonicalize all new accounts so human and agent names share the existing
    # DB unique constraint even across processes; no process-local lock is used.
    username = canonical_username
    if await find_username_matches(db, username):
        raise HTTPException(status_code=409, detail="Username already exists")

    user = User(
        username=username,
        # Written explicitly rather than relying on the model validator: the
        # value is *stored*, never applied back to `username`. The UNIQUE index
        # on this column is what closes the check-then-insert race between two
        # concurrent registrations (audit H3).
        comparison_username=comparison_identity(username),
        display_name=payload.display_name,
        user_type=payload.user_type,
        password_hash=hash_password(payload.password),
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists") from None

    # The registration attempt was already reserved above; a success does not
    # erase it, so bulk account creation stays rate limited.
    return _auth_response(user)


@router.post("/email/send-code")
async def send_email_code(
    request: Request, payload: EmailSendCodeRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    cleaned_email, normalized_email = normalize_and_validate_email(payload.email)
    settings = get_settings()
    await check_rate_limit(request, f"email_send_{payload.purpose}", identifier=normalized_email)

    if not email_is_configured(settings):
        raise HTTPException(status_code=503, detail="邮件服务尚未配置")

    existing = await _find_user_by_email(db, normalized_email, for_update=False)
    if payload.purpose == "register":
        if existing is not None:
            raise HTTPException(status_code=409, detail="该邮箱已注册，请直接登录")
        code = await issue_email_otp(normalized_email, "register", settings)
        try:
            await send_verification_email(cleaned_email, code, "register", settings)
        except Exception:
            await revoke_email_otp(normalized_email, "register", settings)
            raise
    else:
        if (
            existing is not None
            and existing.user_type == "human"
            and getattr(existing, "is_active", True)
        ):
            code = await issue_email_otp(normalized_email, "login", settings)
            try:
                await send_verification_email(cleaned_email, code, "login", settings)
            except Exception:
                await revoke_email_otp(normalized_email, "login", settings)
                raise
        else:
            # Reserve cooldown even when the address is unknown/non-human to avoid user enumeration.
            await check_email_otp_cooldown(normalized_email, "login", settings, reserve=True)

    return {
        "sent": True,
        "expires_in": int(settings.email_otp_ttl_seconds),
        "cooldown_seconds": int(settings.email_otp_cooldown_seconds),
    }


@router.post("/email/register")
async def register_with_email(
    request: Request, payload: EmailRegisterRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    cleaned_email, normalized_email = normalize_and_validate_email(payload.email)
    settings = get_settings()
    await check_rate_limit(request, "email_register", identifier=normalized_email)

    await verify_and_consume_email_otp(normalized_email, payload.code, "register", settings)

    if await _find_user_by_email(db, normalized_email) is not None:
        raise HTTPException(status_code=409, detail="该邮箱已注册，请直接登录")

    if payload.username:
        username = normalize_unicode_casefold(payload.username)
        if await find_username_matches(db, username):
            raise HTTPException(status_code=409, detail="Username already exists")
    else:
        username = await _allocate_unique_username(db, cleaned_email.split("@", 1)[0])

    now = datetime.now(timezone.utc)
    display_name = normalize_visible_name(payload.display_name) or cleaned_email.split("@", 1)[0][:128]
    user = User(
        username=username,
        comparison_username=comparison_identity(username),
        display_name=display_name,
        user_type="human",
        email=cleaned_email,
        normalized_email=normalized_email,
        email_verified_at=now,
        password_hash=hash_password(payload.password),
        last_seen_at=now,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="邮箱或用户名已被占用") from None
    return _auth_response(user)


@router.post("/email/login")
async def login_with_email_code(
    request: Request, payload: EmailLoginRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    _, normalized_email = normalize_and_validate_email(payload.email)
    settings = get_settings()
    reservation = await check_rate_limit(request, "email_login", identifier=normalized_email)

    await verify_and_consume_email_otp(normalized_email, payload.code, "login", settings)

    user = await _find_user_by_email(db, normalized_email)
    if user is None or user.user_type != "human":
        raise HTTPException(status_code=401, detail="邮箱未注册或验证码无效")
    if not getattr(user, "is_active", True):
        raise HTTPException(status_code=401, detail="Inactive account")

    if reservation is not None:
        await reservation.release()
    await clear_attempts(request, "email_login", identifier=normalized_email)

    now = datetime.now(timezone.utc)
    user.last_seen_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    await db.commit()
    return _auth_response(user)


async def _find_and_lock_username_user(db: AsyncSession, username: str) -> User | None:
    lock_on_lookup = db.get_bind().dialect.name == "postgresql"
    prev = db.info.get("mapr_lock_username_matches")
    if lock_on_lookup:
        db.info["mapr_lock_username_matches"] = True
    try:
        matches = await find_username_matches(db, username)
    finally:
        if lock_on_lookup:
            if prev is None:
                db.info.pop("mapr_lock_username_matches", None)
            else:
                db.info["mapr_lock_username_matches"] = prev
    user = matches[0] if len(matches) == 1 else None
    return user


@router.post("/login")
async def login(request: Request, payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    raw_identifier = payload.username.strip()
    if "@" in raw_identifier:
        rate_identifier = unicodedata.normalize("NFKC", raw_identifier).lower()
        reservation = await check_rate_limit(request, "login", identifier=rate_identifier)
        matched = await _find_user_by_email(db, rate_identifier)
        user = matched if (matched is not None and matched.user_type == "human") else None
    else:
        rate_identifier = normalize_unicode_casefold(payload.username)
        # Reserving the attempt here makes the check atomic with the count, so a
        # burst of concurrent guesses can no longer race past the threshold.
        reservation = await check_rate_limit(request, "login", identifier=rate_identifier)
        user = await _find_and_lock_username_user(db, payload.username)

    if user is not None:
        user = await _lock_user_credential_row(db, user)

    # Verify against a constant hash even when the user is unknown or passwordless
    # (e.g. Google-only) so response timing never leaks account existence.
    has_usable_hash = user is not None and bool(user.password_hash)
    password_hash = user.password_hash if has_usable_hash else _timing_dummy_hash()
    if not verify_password(payload.password, password_hash) or not has_usable_hash or user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if not getattr(user, "is_active", True):
        raise HTTPException(status_code=401, detail="Inactive account")

    # A successful login undoes only its own reservation and the account's
    # failure record.  The IP-level record is deliberately left alone: an
    # attacker holding any valid account must not be able to erase the attack
    # trail by logging in.
    if reservation is not None:
        await reservation.release()
    await clear_attempts(request, "login", identifier=rate_identifier)
    access_token = create_access_token(user.id, user.user_type)
    user.last_seen_at = datetime.now(timezone.utc)
    await db.commit()
    return _auth_response(user, access_token=access_token)


@router.post("/google")
async def login_with_google(
    request: Request, payload: GoogleLoginRequest, db: AsyncSession = Depends(get_db)
) -> dict:
    settings = get_settings()
    reservation = await check_rate_limit(request, "google_login")
    if not (settings.google_client_id or "").strip():
        raise HTTPException(status_code=503, detail="Google 登录尚未配置")

    identity = await verify_google_id_token(payload.credential, settings)
    now = datetime.now(timezone.utc)

    oauth_link = await _find_oauth_account(
        db, provider="google", provider_subject=identity.sub
    )
    if oauth_link is not None:
        user = await db.get(User, oauth_link.user_id)
        if user is None or user.user_type != "human":
            raise HTTPException(status_code=401, detail="关联账号不存在或类型受限")
        if not getattr(user, "is_active", True):
            raise HTTPException(status_code=401, detail="Inactive account")
        if oauth_link.provider_email != identity.email:
            oauth_link.provider_email = identity.email
        if not user.avatar_url and identity.picture:
            user.avatar_url = identity.picture
        user.last_seen_at = now
        await db.commit()
        if reservation is not None:
            await reservation.release()
        return _auth_response(user)

    existing_user = await _find_user_by_email(db, identity.normalized_email)
    if existing_user is not None:
        if existing_user.user_type != "human":
            raise HTTPException(status_code=409, detail="该邮箱关联的账号类型不支持 Google 登录")
        if not getattr(existing_user, "is_active", True):
            raise HTTPException(status_code=401, detail="Inactive account")
        if existing_user.email_verified_at is None:
            raise HTTPException(
                status_code=409,
                detail="该本地账号邮箱尚未验证，为防止账号被接管已拒绝自动绑定",
            )
        if await _has_provider_binding(db, user_id=existing_user.id, provider="google"):
            raise HTTPException(status_code=409, detail="该账号已绑定其他 Google 账户")

        db.add(
            UserOAuthAccount(
                user_id=existing_user.id,
                provider="google",
                provider_subject=identity.sub,
                provider_email=identity.email,
            )
        )
        if not existing_user.avatar_url and identity.picture:
            existing_user.avatar_url = identity.picture
        existing_user.last_seen_at = now
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(status_code=409, detail="Google 账号绑定冲突，请重试") from None
        if reservation is not None:
            await reservation.release()
        return _auth_response(existing_user)

    username = await _allocate_unique_username(db, identity.email.split("@", 1)[0])
    user = User(
        username=username,
        comparison_username=comparison_identity(username),
        display_name=identity.name,
        user_type="human",
        email=identity.email,
        normalized_email=identity.normalized_email,
        email_verified_at=now,
        avatar_url=identity.picture,
        password_hash=None,
        last_seen_at=now,
    )
    db.add(user)
    try:
        await db.flush()
        db.add(
            UserOAuthAccount(
                user_id=user.id,
                provider="google",
                provider_subject=identity.sub,
                provider_email=identity.email,
            )
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        winner_link = await _find_oauth_account(
            db, provider="google", provider_subject=identity.sub
        )
        winner_user = await db.get(User, winner_link.user_id) if winner_link is not None else None
        if winner_user is not None and winner_user.user_type == "human":
            if not getattr(winner_user, "is_active", True):
                raise HTTPException(status_code=401, detail="Inactive account") from None
            if not winner_user.avatar_url and identity.picture:
                winner_user.avatar_url = identity.picture
            winner_user.last_seen_at = now
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                raise HTTPException(status_code=409, detail="Google 账号绑定冲突，请重试") from None
            await db.refresh(winner_user)
            if reservation is not None:
                await reservation.release()
            return _auth_response(winner_user)
        raise HTTPException(status_code=409, detail="账号创建并发冲突，请重试") from None
    if reservation is not None:
        await reservation.release()
    return _auth_response(user)


def _bearer_payload(credentials: HTTPAuthorizationCredentials | None) -> dict:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=401, detail="Invalid token")
    return payload


def _has_valid_human_sid(payload: dict) -> bool:
    sid = payload.get("sid")
    return isinstance(sid, str) and bool(sid.strip()) and not any(
        ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in sid
    )


@router.post("/change-password")
async def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Change a human password and revoke every other browser session."""
    token_payload = _bearer_payload(credentials)
    sid = token_payload.get("sid")
    if current_user.user_type != "human" or token_payload.get("typ") != "human" or not sid:
        raise HTTPException(status_code=400, detail="只有用户登录会话才能修改密码")
    if not _has_valid_human_sid(token_payload):
        raise HTTPException(status_code=400, detail="只有用户登录会话才能修改密码")
    reservation = await check_rate_limit(request, "password_change", identifier=current_user.id)
    current_user = await _lock_user_credential_row(db, current_user)
    if not current_user.is_active:
        raise HTTPException(status_code=401, detail="Inactive account")
    if not current_user.password_hash or not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="当前密码不正确")
    if not revoke_other_sessions(current_user.id, str(sid)):
        raise HTTPException(status_code=503, detail="会话吊销服务暂时不可用")

    current_user.password_hash = hash_password(payload.new_password)
    await db.commit()

    if not revoke_other_sessions(current_user.id, str(sid)):
        raise HTTPException(status_code=503, detail="会话吊销服务暂时不可用")
    if reservation is not None:
        await reservation.release()
    await clear_attempts(request, "password_change", identifier=current_user.id)
    return {"changed": True, "revoked_other_sessions": True}


def _assert_human_sid(payload: dict, *, status_code: int, detail: str) -> None:
    if not _has_valid_human_sid(payload): raise HTTPException(status_code, detail)


@router.post("/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Revoke exactly the browser session carried by this bearer token."""
    payload = _bearer_payload(credentials)
    sid = payload.get("sid")
    if current_user.user_type != "human" or payload.get("typ") != "human" or not sid:
        raise HTTPException(status_code=400, detail="Session revocation is only available for human sessions")
    _assert_human_sid(payload, status_code=400, detail="Session revocation is only available for human sessions")
    if not revoke_session(str(sid), int(payload.get("exp", 0))):
        raise HTTPException(status_code=503, detail="Session revocation store unavailable")
    return {"revoked": True}


@router.post("/revoke-other-sessions")
async def revoke_other_browser_sessions(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Revoke every human session except the one carrying this request."""
    payload = _bearer_payload(credentials)
    sid = payload.get("sid")
    if current_user.user_type != "human" or payload.get("typ") != "human" or not sid:
        raise HTTPException(status_code=400, detail="Session revocation is only available for human sessions")
    _assert_human_sid(payload, status_code=400, detail="Session revocation is only available for human sessions")
    if not revoke_other_sessions(current_user.id, str(sid)):
        raise HTTPException(status_code=503, detail="Session revocation store unavailable")
    return {"revoked": True}


@router.post("/ws-ticket")
async def create_ws_ticket(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Exchange a human session for a bounded, single-use WebSocket ticket."""
    payload = _bearer_payload(credentials)
    sid = payload.get("sid")
    if current_user.user_type != "human" or payload.get("typ") != "human" or not sid:
        raise HTTPException(status_code=403, detail="WebSocket tickets are only available for human sessions")
    _assert_human_sid(payload, status_code=403, detail="Invalid session")
    ticket = issue_ws_ticket(
        current_user.id,
        current_user.user_type,
        str(sid),
        session_issued_at=payload.get("iat"),
        session_expires_at=payload.get("exp"),
    )
    if ticket is None:
        raise HTTPException(status_code=503, detail="WebSocket ticket store unavailable")
    return {
        "ticket": ticket,
        "token_type": "websocket_ticket",
        "expires_in": int(get_settings().auth_ws_ticket_ttl_seconds),
    }


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)) -> dict:
    return {"user": current_user.to_dict(include_email=True)}
