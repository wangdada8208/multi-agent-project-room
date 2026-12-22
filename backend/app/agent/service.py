"""Agent registry service."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.identity import (
    canonical_identity,
    comparison_identity,
    expand_casefold_candidates,
)

from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.text import (
    has_invisible_metadata_chars,
    has_visible_text,
    metadata_text_is_clean,
)
from app.models.agent_card import AgentCardRecord
from app.models.user import User
from app.a2a.url_policy import validate_agent_card_url
from app.permissions.service import _is_storable_id

logger = logging.getLogger(__name__)

# Punctuation that comparison_identity folds to a single separator, and the
# characters a pre-filter variant may use in its place.
_SEPARATOR_CHARS = ("_", "-", ".", "·", "・")


def _enum_punctuation_variants(name: str) -> set[str]:
    """Enumerate spellings that differ only by which separators are used.

    Every separator position is rewritten to the **same** character, so this
    yields at most one candidate per separator character
    (`a_b-c` -> `a-b-c`, `a.b.c`, `a_b_c`, ...). It deliberately does NOT
    enumerate mixed arrangements such as `a_b-c`: that set grows
    exponentially with the number of separators.

    This is therefore a compatibility fallback, not the primary pre-filter.
    Mixed arrangements are covered exactly by the indexed equality test on
    `User.comparison_username` inside `find_username_matches`; this helper only
    adds candidates for historical rows whose `comparison_username` is still
    the empty string (an un-backfilled database). The authoritative comparison
    remains `comparison_identity` in Python.
    """
    folded = name.casefold()
    if not any(ch in _SEPARATOR_CHARS for ch in folded):
        return set()
    return {folded.translate({ord(ch): repl for ch in _SEPARATOR_CHARS}) for repl in _SEPARATOR_CHARS}


async def find_username_matches(db: AsyncSession, username: str) -> list[User]:
    """Find all existing user records matching the given username under Unicode casefold.

    Three index-backed predicates are OR-ed together (no expression, no
    `func.lower`/`translate`, so every branch stays index-usable and the query
    never degrades into a full table scan):

    1. `User.comparison_username == comparison_identity(username)` -- an exact
       equality on the unique-indexed comparison key. This covers **every**
       case and punctuation arrangement, including mixed ones such as the old
       account `a_b-c` being queried as `a-b_c`, which the uniform-substitution
       enumerator below cannot produce.
    2. `User.normalized_username == canonical_identity(username)` -- the login
       key, kept for compatibility.
    3. `User.username IN expand_casefold_candidates(...)` plus the uniform
       punctuation variants -- a fallback for historical rows whose
       `comparison_username` is still `""` (a database that was not migrated or
       not back-filled).

    Never returns a row whose `comparison_identity` differs from the input: the
    final verdict is always made in Python, so the SQL pre-filter can only ever
    be too narrow, never too loose.
    """
    key = comparison_identity(username)
    if not key:
        return []

    candidates = expand_casefold_candidates(username)
    if not candidates:
        return []

    stripped = username.strip()
    if not stripped:
        return []

    # 兼容兜底：为 comparison_username 仍为空串的历史行准备候选（它们在
    # 迁移/回填之前写入）。候选在 Python 侧枚举，查询仍走索引。
    prefilter: set[str] = set(candidates)
    for variant in _enum_punctuation_variants(stripped):
        prefilter.add(variant)
        prefilter.update(expand_casefold_candidates(variant))

    # 精确判据放第一位：comparison_username 带唯一索引
    # (ux_users_comparison_username)，等值查询即可覆盖全部标点/大小写排列
    # （含 _enum_punctuation_variants 生成不出来的混合排列 a_b-c vs a-b_c）。
    # 这里刻意不写 func.lower / translate 之类的表达式，否则索引失效。
    stmt = select(User).where(
        or_(
            User.comparison_username == key,
            User.normalized_username == canonical_identity(username),
            User.username.in_(prefilter),
        )
    )
    lock_for_update = (
        bool(db.info.get("mapr_lock_username_matches"))
        and db.get_bind().dialect.name == "postgresql"
    )
    if lock_for_update:
        # Canonical ascending ID ordering prevents lock-order deadlocks if
        # multiple legacy rows ever collide on the same comparison key.
        stmt = (
            stmt.order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    result = await db.execute(stmt)
    matched = [
        user
        for user in result.scalars().all()
        if comparison_identity(user.username) == key
    ]
    if lock_for_update and len(matched) == 1:
        tx = db.sync_session.get_transaction()
        if tx is not None:
            db.info.setdefault("mapr_user_cred_locks", {})[matched[0].id] = tx
    return matched


async def authorize_agent_registration(db: AsyncSession, user: User, name: str) -> str:
    """Require a real, unambiguous agent account; display names confer no rights."""
    if user is None:
        stored_user = None
    elif db.get_bind().dialect.name == "postgresql":
        stored_user = (await db.execute(
            select(User)
            .where(User.id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )).scalars().first()
    else:
        stored_user = await db.get(User, user.id, populate_existing=True)
    if stored_user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    if stored_user.user_type != "agent":
        raise HTTPException(status_code=403, detail="Agent account required")
    if not stored_user.is_active:
        raise HTTPException(status_code=403, detail="Agent account required")
    canonical = canonical_identity(stored_user.username)
    # The claimed name must be the account itself under the same comparison
    # identity used for registration, so `race_x-bot` cannot impersonate the
    # account registered as `race_x_bot`.
    if not isinstance(name, str) or comparison_identity(name) != comparison_identity(stored_user.username):
        raise HTTPException(status_code=403, detail="Agent name must match authenticated username")
    matches = await find_username_matches(db, stored_user.username)
    if len(matches) != 1 or matches[0].id != stored_user.id:
        raise HTTPException(status_code=403, detail="Ambiguous agent identity")
    return canonical


def validate_registration_url(name: str, url: str) -> None:
    """Allow only the caller's local marker or a policy-verified HTTP(S) URL."""
    if (
        not isinstance(url, str)
        or not url
        or url != url.strip()
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in url)
    ):
        raise HTTPException(status_code=400, detail="Invalid or disallowed agent URL")
    if len(url) > 2048 or "\\" in url or any(0x80 <= ord(ch) <= 0x9F for ch in url):
        raise HTTPException(status_code=400, detail="Invalid or disallowed agent URL")
    if url == f"local://{name}":
        if not _metadata_text_is_exact(name) or any(ch in name for ch in "/?#\\@"):
            raise HTTPException(status_code=400, detail="Invalid or disallowed agent URL")
        return
    try:
        validate_agent_card_url(url)
    except ValueError:
        # Never reflect URLs, credentials, queries, or policy exception text.
        raise HTTPException(status_code=400, detail="Invalid or disallowed agent URL") from None


def _agent_to_dict(record: AgentCardRecord) -> dict:
    skills = record.skills or []
    capabilities = record.capabilities or []
    if not capabilities and skills:
        capabilities = [
            skill.get("id") or skill.get("name")
            for skill in skills
            if isinstance(skill, dict) and (skill.get("id") or skill.get("name"))
        ]

    return {
        "id": record.id,
        "name": record.agent_name,
        "url": record.agent_card_url,
        "status": "online" if record.is_active else "offline",
        "capabilities": capabilities,
        "skills": skills,
        "last_seen_at": record.last_seen_at.isoformat() if record.last_seen_at else None,
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }


def agent_card_account_is_live():
    """Match unlinked external cards or cards backed by a live agent account."""
    linked_account_is_live = select(User.id).where(
        User.id == AgentCardRecord.agent_user_id,
        User.user_type == "agent",
        User.is_active.is_(True),
    ).exists()
    return or_(AgentCardRecord.agent_user_id.is_(None), linked_account_is_live)


def _metadata_text_is_exact(value: object) -> bool:
    return (
        isinstance(value, str)
        and value == value.strip()
        and has_visible_text(value)
        and metadata_text_is_clean(value)
        and not has_invisible_metadata_chars(value)
    )


def _json_tree_has_unclean_metadata_text(value: object) -> bool:
    if isinstance(value, str):
        return not _metadata_text_is_exact(value)
    if isinstance(value, dict):
        return any(
            not _metadata_text_is_exact(key) or _json_tree_has_unclean_metadata_text(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_json_tree_has_unclean_metadata_text(item) for item in value)
    return False


def _require_bounded_list(value: object, label: str) -> None:
    if not isinstance(value, list) or len(value) > 64:
        raise ValueError(f"{label} must be a list of at most 64 entries")


def validate_capability_entries(value: list[str]) -> list[str]:
    _require_bounded_list(value, "capabilities")
    for capability in value:
        if not isinstance(capability, str) or len(capability) > 128 or not _metadata_text_is_exact(capability):
            raise ValueError("capabilities entries must be exact visible metadata")
    return value


def validate_skill_entries(value: list[dict]) -> list[dict]:
    _require_bounded_list(value, "skills")
    for skill in value:
        if json_tree_has_nonfinite_number(skill):
            raise ValueError("skills entries must contain only finite JSON numbers")
        try:
            encoded = json.dumps(skill, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            encoded_bytes = encoded.encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            raise ValueError("skills entries must be JSON-serializable") from None
        if len(encoded_bytes) > 1024:
            raise ValueError("skills entries must serialize to at most 1024 bytes")
        if not isinstance(skill, dict) or _json_tree_has_unclean_metadata_text(json.loads(encoded)):
            raise ValueError("skills entries must contain exact visible metadata text")
    return value


async def register_agent(
    db: AsyncSession,
    name: str,
    url: str,
    capabilities: list[str] | None = None,
    skills: list[dict] | None = None,
    agent_user_id: str | None = None,
    preauthorized: bool = False,
) -> dict:
    """Create or update an agent registration by name."""
    if agent_user_id is not None and not preauthorized:
        # authorize_agent_registration re-reads and locks the row with populate_existing=True.
        await authorize_agent_registration(db, SimpleNamespace(id=agent_user_id), name)
    capabilities = validate_capability_entries(capabilities) if capabilities is not None else None
    skills = validate_skill_entries(skills) if skills is not None else None
    result = await db.execute(
        select(AgentCardRecord).where(AgentCardRecord.agent_name == name)
    )
    record = result.scalars().first()
    now = datetime.now(timezone.utc)

    if record is None:
        record = AgentCardRecord(
            agent_user_id=agent_user_id,
            agent_name=name,
            agent_card_url=url,
            capabilities=capabilities or [],
            skills=skills or [],
            is_active=True,
            last_seen_at=now,
        )
        db.add(record)
    else:
        if agent_user_id is not None:
            from sqlalchemy import update
            linked = await db.execute(update(AgentCardRecord).where(
                AgentCardRecord.id == record.id,
                (AgentCardRecord.agent_user_id.is_(None)) | (AgentCardRecord.agent_user_id == agent_user_id),
            ).values(agent_user_id=agent_user_id).execution_options(synchronize_session=False))
            if linked.rowcount != 1:
                await db.rollback()
                raise HTTPException(status_code=403, detail="Agent registry identity conflict")
        record.agent_card_url = url
        record.capabilities = capabilities or record.capabilities or []
        record.skills = skills or record.skills or []
        record.is_active = True
        record.last_seen_at = now

    await db.commit()
    logger.info("agent registered name=%s id=%s", name, record.id)
    return _agent_to_dict(record)


async def list_agents(
    db: AsyncSession,
    *,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict]:
    """List the newest visible card per case-insensitive agent name.

    The dedupe happens inside one ranked SQL statement instead of reading the
    full historical registry into Python. Ordering inside each name partition
    is the previous public ordering, so the surviving row is unchanged.
    """
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    if offset > 2**63 - 1:
        raise ValueError("offset must be a non-negative integer")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be a positive integer")
    if limit is not None and limit > 10000:
        raise ValueError("limit must be a positive integer")
    ordering = (
        AgentCardRecord.is_active.desc(),
        AgentCardRecord.last_seen_at.desc().nullslast(),
        AgentCardRecord.created_at.desc(),
        AgentCardRecord.id,
    )
    ranked = select(AgentCardRecord.id.label("id"), func.row_number().over(
        partition_by=func.lower(AgentCardRecord.agent_name), order_by=ordering).label("dedupe_rank"),
    ).where(agent_card_account_is_live()).subquery()
    stmt = (
        select(AgentCardRecord)
        .where(AgentCardRecord.id.in_(select(ranked.c.id).where(ranked.c.dedupe_rank == 1)))
        .order_by(*ordering)
        .offset(offset)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    return [_agent_to_dict(record) for record in result.scalars().all()]


async def get_agent(db: AsyncSession, agent_id: str) -> dict | None:
    if not _is_storable_id(agent_id):
        return None
    if len(agent_id) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in agent_id):
        return None
    record = (await db.execute(select(AgentCardRecord).where(
        AgentCardRecord.id == agent_id,
        agent_card_account_is_live(),
    ))).scalar_one_or_none()
    return _agent_to_dict(record) if record else None
