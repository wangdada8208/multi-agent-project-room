from datetime import datetime, timedelta, timezone
from typing import overload


@overload
def as_utc(value: datetime) -> datetime: ...


@overload
def as_utc(value: None) -> None: ...


def as_utc(value: datetime | None) -> datetime | None:
    """Convert a timestamp to UTC, treating naive database values as UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


CLIENT_TIMESTAMP_FUTURE_SKEW = timedelta(minutes=5)
_MAX_SAFE_REFERENCE = datetime.max.replace(tzinfo=timezone.utc) - CLIENT_TIMESTAMP_FUTURE_SKEW


def validate_client_timestamp(
    value: datetime,
    *,
    field: str = "timestamp",
    now: datetime | None = None,
) -> datetime:
    """Validate a client-supplied aware timestamp before it reaches SQL."""
    _check_ts_args(value, field, now)
    if not isinstance(value, datetime):
        raise ValueError(f"{field} must be a datetime")
    try:
        value.utcoffset()
    except (OverflowError, ValueError):
        raise ValueError(f"{field} is outside the supported datetime range") from None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    try:
        utc_value = value.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise ValueError(f"{field} is outside the supported datetime range") from None
    now = as_utc(now) if now else None
    reference = now or datetime.now(timezone.utc)
    if reference > _MAX_SAFE_REFERENCE:
        return value
    if utc_value > reference + CLIENT_TIMESTAMP_FUTURE_SKEW:
        raise ValueError(f"{field} is too far in the future")
    return value


def _check_ts_args(value: object, field: str, now: datetime | None) -> None:
    if now is not None and not isinstance(now, datetime):
        raise ValueError("now must be a datetime")
    try:
        if now is not None:
            now_offset = now.utcoffset()
            if now_offset is not None and not isinstance(now_offset, timedelta):
                raise ValueError("now is outside the supported datetime range")
            as_utc(now)
    except (OverflowError, ValueError, TypeError):
        raise ValueError("now is outside the supported datetime range") from None
    if isinstance(value, datetime) and value.tzinfo is not None:
        try:
            offset = value.utcoffset()
        except (OverflowError, ValueError, TypeError):
            raise ValueError(f"{field} must include a timezone") from None
        if offset is not None and not isinstance(offset, timedelta):
            raise ValueError(f"{field} must include a timezone")
