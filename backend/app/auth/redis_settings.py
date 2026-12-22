"""Redis database selection and test cleanup policy for authentication."""

import os
import sys
from urllib.parse import urlsplit, urlunsplit

from app.config import Settings, get_settings


def is_test_environment() -> bool:
    if os.environ.get("MAPR_TESTING") or os.environ.get("MAPR_TEST_REDIS_URL") or os.environ.get("MAPR_TEST_DATABASE_URL"):
        return True
    if os.environ.get("PYTEST_CURRENT_TEST") is not None:
        return True
    return "pytest" in sys.modules


def effective_redis_url(settings: Settings | None = None) -> str:
    test_url = os.environ.get("MAPR_TEST_REDIS_URL")
    if test_url:
        if (
            test_url != test_url.strip()
            or any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in test_url)
            or urlsplit(test_url).scheme not in {"redis", "rediss", "unix"}
        ):
            raise ValueError("MAPR_TEST_REDIS_URL must be a valid redis/rediss/unix URL")
        return test_url

    base_url = (get_settings() if settings is None else settings).redis_url
    if not is_test_environment() or os.environ.get("MAPR_REDIS_URL"):
        return base_url

    test_db = os.environ.get("MAPR_TEST_REDIS_DB", "15")
    if not (test_db.isascii() and test_db.isdigit()) or not 0 <= int(test_db) <= 15:
        raise ValueError("MAPR_TEST_REDIS_DB must be an integer between 0 and 15")
    test_db = str(int(test_db))
    parsed = urlsplit(base_url)
    return urlunsplit((parsed.scheme, parsed.netloc, f"/{test_db}", parsed.query, parsed.fragment))


def requires_shared_redis(settings: Settings | None = None) -> bool:
    """True when authentication admission must use the shared Redis or fail closed.

    Development/test environments intentionally retain the bounded in-process
    fallback. Outside those environments a configured Redis URL is the shared
    distributed reservation store; uncertainty there must never become private
    per-process admission.
    """
    cfg = get_settings() if settings is None else settings
    env = (cfg.environment or "").strip().lower()
    non_distributed = {"development", "dev", "test", "testing", "local"}
    return env not in non_distributed and bool((cfg.redis_url or "").strip())
