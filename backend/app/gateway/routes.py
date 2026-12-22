"""Gateway module: health check endpoint."""
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import check_database_connection, check_database_readiness, get_db
from app.core.text import char_has_visible_ink
from app.config import get_settings

router = APIRouter(tags=["gateway"])
settings = get_settings()


def _url_text_has_invisible_or_whitespace_chars(value: str) -> bool:
    return any(not char_has_visible_ink(ch) for ch in value)


def _safe_public_url(raw_url: str) -> str:
    """Return public deployment metadata without credentials or query material."""
    if not isinstance(raw_url, str):
        return ""
    stripped = raw_url.strip()
    if _url_text_has_invisible_or_whitespace_chars(stripped):
        return ""
    if len(stripped) > 2048:
        return ""
    if "\\" in stripped:
        return ""
    try:
        parsed = urlsplit((raw_url or "").strip())
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} or not parsed.hostname:
            return ""
        host = parsed.hostname
        if not host or host.startswith(".") or ".." in host:
            return ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = parsed.port
        if port is not None and port == 0:
            return ""
    except (TypeError, ValueError):
        return ""
    netloc = host if port is None else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parsed.path or "", "", ""))


@router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": "Parlor",
    }


@router.get("/ready")
async def readiness(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    db_ready = await check_database_readiness(db)
    if db_ready.get("status") == "ready":
        return JSONResponse(
            status_code=200,
            content={
                "status": "ready",
                "service": "Parlor",
                "database": "connected",
                "revision": db_ready.get("revision"),
            },
        )
    return JSONResponse(
        status_code=503,
        content={
            "status": "not ready",
            "service": "Parlor",
            "database": "unavailable",
            "code": db_ready.get("code", "DATABASE_UNAVAILABLE"),
            "reason": db_ready.get("reason"),
        },
    )


@router.get("/health/details")
async def health_details() -> dict:
    db_status = await check_database_connection()
    return {
        "status": "ok",
        "service": "Parlor",
        "version": "1.0.0",
        "a2a_protocol_version": settings.a2a_protocol_version,
        "a2a_public_url": _safe_public_url(settings.a2a_public_url),
        "database": db_status,
    }
