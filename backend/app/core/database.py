"""SQLAlchemy async engine, session factory, and base model.

Usage:
    from app.core.database import async_session

    async with async_session() as session:
        result = await session.execute(select(User))
"""

import asyncio
import inspect
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings  # type: ignore[import-unconf]

settings = get_settings()
logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_size=5,
    max_overflow=10,
)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def init_db():
    """Create all tables. Called from FastAPI lifespan startup."""
    # Import all models so Base.metadata is populated
    import app.models.agent_task_delivery  # noqa: F401
    import app.models.agent_binding  # noqa: F401
    import app.models.user  # noqa: F401
    import app.models.room  # noqa: F401
    import app.models.agent_card  # noqa: F401
    import app.chat.models  # noqa: F401
    import app.a2a.models  # noqa: F401
    import app.approval.models  # noqa: F401
    import app.agent.models  # noqa: F401
    import app.knowledge.models  # noqa: F401
    import app.files.models  # noqa: F401
    import app.models.room_template  # noqa: F401
    import app.models.room_presence  # noqa: F401
    import app.models.room_permission  # noqa: F401
    import app.models.analytics  # noqa: F401
    import app.models.room_share  # noqa: F401
    import app.helper.models  # noqa: F401
    import app.models.oauth_account  # noqa: F401
    import app.models.room_invite  # noqa: F401
    import app.models.room_invite_redemption  # noqa: F401
    import app.models.xmtp_auth_nonce  # noqa: F401

    env = (settings.environment or "").strip().lower()
    if env in ("development", "test", "testing", "dev") or engine.dialect.name == "sqlite":
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            if conn.dialect.name == "sqlite":
                from app.a2a.sse_global_quota import LEASE_METADATA
                await conn.run_sync(LEASE_METADATA.create_all)
    else:
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))


async def get_db() -> AsyncSession:  # type: ignore[misc]
    """FastAPI dependency: yield an async session."""
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


async def check_database_connection() -> dict:
    """Health-check endpoint: verify DB is reachable."""
    try:
        async with async_session() as session:
            await session.execute(
                __import__("sqlalchemy").text("SELECT 1")
            )
            return {"status": "connected", "reason": None}
    except Exception:
        return {"status": "error", "reason": "Database unavailable"}


EXPECTED_ALEMBIC_HEAD = "o50c20261202"
CRITICAL_TABLES = ("users",)
READINESS_QUERY_TIMEOUT_SECONDS = 2.0


async def check_database_readiness(session: AsyncSession | None = None) -> dict:
    """Readiness probe: verify DB connectivity, alembic migration head, and critical schema tables."""
    async def _check(sess: AsyncSession) -> dict:
        import asyncio
        from sqlalchemy import text

        critical_probes = ", ".join(
            f"(SELECT 1 FROM {table} LIMIT 1)" for table in CRITICAL_TABLES
        )
        combined_probe = "SELECT (SELECT version_num FROM alembic_version LIMIT 1)"
        if critical_probes:
            combined_probe += ", " + critical_probes

        loop = asyncio.get_running_loop()
        started_at = loop.time()

        def remaining_timeout() -> float:
            remaining = READINESS_QUERY_TIMEOUT_SECONDS - (loop.time() - started_at)
            if remaining <= 0:
                raise asyncio.TimeoutError()
            return remaining

        async def bounded_execute(statement):
            return await asyncio.wait_for(
                sess.execute(statement),
                timeout=remaining_timeout(),
            )

        async def bounded_rollback() -> None:
            await asyncio.wait_for(
                sess.rollback(),
                timeout=remaining_timeout(),
            )

        get_bind = getattr(sess, "get_bind", None)
        bind = None
        if callable(get_bind) and not inspect.iscoroutinefunction(get_bind):
            try:
                bind = get_bind()
            except Exception:
                bind = None
        dialect_name = getattr(getattr(bind, "dialect", None), "name", engine.dialect.name)

        def is_missing_alembic_table(error: Exception) -> bool:
            orig_error = getattr(error, "orig", None)
            sqlstate = getattr(orig_error, "sqlstate", None) or getattr(
                orig_error, "pgcode", None
            )
            if sqlstate == "42P01":
                return True
            if dialect_name != "sqlite":
                return False
            message = str(orig_error or error).lower()
            return "no such table" in message and "alembic_version" in message

        current_rev = None
        schema_probed = False
        try:
            probe_result = await bounded_execute(text(combined_probe))
            probe_row = probe_result.first()
            current_rev = probe_row[0] if probe_row else None
            schema_probed = True
        except Exception as probe_error:
            if isinstance(probe_error, asyncio.TimeoutError):
                raise
            await bounded_rollback()
            try:
                rev_result = await bounded_execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                )
                rev_row = rev_result.first()
                current_rev = rev_row[0] if rev_row else None
            except Exception as revision_error:
                if isinstance(revision_error, asyncio.TimeoutError):
                    raise
                # A failed statement leaves a real PostgreSQL transaction in the
                # aborted state: every later statement on this session keeps failing
                # with "current transaction is aborted, commands ignored until end
                # of transaction block" until it is rolled back. Without this
                # rollback the probe returned a misleading DATABASE_UNAVAILABLE
                # instead of the intended "Alembic version table not found", and the
                # critical-table check below could never run on the dev/test path.
                # SQLite does not abort the transaction on a failed statement, which
                # is why the default create_all() test path hid this for so long.
                await bounded_rollback()
                if not is_missing_alembic_table(revision_error):
                    raise
                env = (settings.environment or "").strip().lower()
                if dialect_name == "sqlite" or env in ("development", "test", "testing", "dev"):
                    current_rev = EXPECTED_ALEMBIC_HEAD
                else:
                    return {"status": "not_ready", "reason": "Alembic version table not found"}

        if current_rev != EXPECTED_ALEMBIC_HEAD:
            return {
                "status": "not_ready",
                "reason": f"Alembic migration revision mismatch: current={current_rev}, expected={EXPECTED_ALEMBIC_HEAD}",
            }

        if not schema_probed:
            for table in CRITICAL_TABLES:
                await bounded_execute(text(f"SELECT 1 FROM {table} LIMIT 1"))

        return {"status": "ready", "revision": current_rev, "reason": None}

    try:
        if session is not None:
            return await _check(session)
        async with async_session() as sess:
            return await _check(sess)
    except Exception as e:
        from app.core.observability import scrub_text

        # Sanitize exception for internal logging
        diag_msg = scrub_text(f"{type(e).__name__}: {e}")
        logger.warning("Database readiness probe failed: %s", diag_msg)

        # Map to safe, stable error code and description
        if isinstance(e, asyncio.TimeoutError):
            code = "DATABASE_TIMEOUT"
            desc = "Database query timed out"
        elif "OperationalError" in type(e).__name__:
            code = "DATABASE_CONNECTION_ERROR"
            desc = "Database connection failed"
        elif "ProgrammingError" in type(e).__name__:
            code = "DATABASE_QUERY_ERROR"
            desc = "Database query failed"
        else:
            code = "DATABASE_UNAVAILABLE"
            desc = "Database service unavailable"

        return {
            "status": "not_ready",
            "code": code,
            "reason": f"Database readiness check failed: {desc}",
            "diagnostic": diag_msg,
        }
