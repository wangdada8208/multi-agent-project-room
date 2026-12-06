from functools import lru_cache
from typing import Any
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings

AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES = 60 * 24 * 7

INSECURE_SECRET_BLACKLIST = {
    "dev-change-me",
    "change-me-before-production",
    "change-me",
    "changeme",
    "replace-me",
    "replace-with-openssl-rand-hex-32-in-production",
    "your-secret-key",
    "placeholder",
    "secret",
    "admin",
    "password",
    "default",
    "example",
}


class Settings(BaseSettings):
    app_name: str = "Parlor"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173", "https://hub.wangdada8208.xyz"]
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/agent_room"
    repository_root: str = "/data/repos"
    redis_url: str = "redis://localhost:6379/0"
    a2a_public_url: str = "http://localhost:8000"
    a2a_protocol_version: str = "1.0.0"
    a2a_task_timeout_seconds: int = 300
    message_retention_days: int = 15
    file_orphan_grace_seconds: int = 3600
    room_soft_delete_retention_days: int = 30
    analytics_retention_days: int = 90
    auth_secret_key: str = "dev-change-me"
    agent_enrollment_secret: SecretStr = SecretStr("")
    auth_token_ttl_minutes: int = 60 * 24
    agent_token_ttl_minutes: int | None = None
    agent_token_ttl_max_minutes: int = AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES
    remote_mcp_enabled: bool = True
    remote_mcp_token_default_ttl_days: int = 7
    remote_mcp_token_max_ttl_days: int = 30
    remote_mcp_body_max_bytes: int = 64 * 1024
    remote_mcp_usage_write_throttle_seconds: int = 60
    auth_ws_ticket_ttl_seconds: int = 45
    auth_ws_allow_legacy_bearer: bool = False
    environment: str = "development"
    trusted_proxies: list[str] = ["127.0.0.1", "::1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]

    # Email OTP registration & login
    email_provider: str = ""
    email_from_address: str = "noreply@wangdada8208.xyz"
    email_from_name: str = "Parlor"
    email_worker_url: str = ""
    email_worker_secret: SecretStr = SecretStr("")
    email_api_url: str = "https://api.resend.com/emails"
    email_api_key: SecretStr = SecretStr("")
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_ssl: bool = True
    email_otp_ttl_seconds: int = 600
    email_otp_cooldown_seconds: int = 60

    # Google OAuth (GIS id_token verification)
    google_client_id: str = ""
    google_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    oauth_http_proxy: str = ""

    model_config = {"env_file": ".env", "env_prefix": "MAPR_"}

    @field_validator("trusted_proxies", mode="before")
    @classmethod
    def parse_trusted_proxies(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return []
            if v.startswith("[") and v.endswith("]"):
                import json
                try:
                    parsed = json.loads(v)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()]
                except Exception:
                    pass
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @field_validator("auth_ws_ticket_ttl_seconds")
    @classmethod
    def validate_ws_ticket_ttl(cls, value: int) -> int:
        if not 1 <= value <= 60:
            raise ValueError("MAPR_AUTH_WS_TICKET_TTL_SECONDS must be between 1 and 60 seconds")
        return value

    @field_validator("agent_token_ttl_minutes")
    @classmethod
    def validate_agent_token_ttl(cls, value: int | None) -> int | None:
        if value is None:
            return None
        if not 1 <= value <= AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES:
            raise ValueError(
                "MAPR_AGENT_TOKEN_TTL_MINUTES must be between 1 minute and 7 days"
            )
        return value

    @field_validator("agent_token_ttl_max_minutes")
    @classmethod
    def validate_agent_token_ttl_max(cls, value: int) -> int:
        if not 1 <= value <= AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES:
            raise ValueError(
                "MAPR_AGENT_TOKEN_TTL_MAX_MINUTES must be between 1 minute and 7 days"
            )
        return value

    @field_validator("remote_mcp_token_default_ttl_days", "remote_mcp_token_max_ttl_days")
    @classmethod
    def validate_remote_mcp_ttl_days(cls, value: int) -> int:
        if not 1 <= value <= 30:
            raise ValueError("remote MCP token TTL settings must be between 1 and 30 days")
        return value

    @field_validator("remote_mcp_body_max_bytes")
    @classmethod
    def validate_remote_mcp_body_max_bytes(cls, value: int) -> int:
        if not 1024 <= value <= 256 * 1024:
            raise ValueError("MAPR_REMOTE_MCP_BODY_MAX_BYTES must be between 1 KiB and 256 KiB")
        return value

    @field_validator("remote_mcp_usage_write_throttle_seconds")
    @classmethod
    def validate_remote_mcp_usage_write_throttle_seconds(cls, value: int) -> int:
        if not 0 <= value <= 3600:
            raise ValueError("MAPR_REMOTE_MCP_USAGE_WRITE_THROTTLE_SECONDS must be between 0 and 3600")
        return value

    @model_validator(mode="after")
    def validate_agent_token_ttl_relation(self) -> "Settings":
        if (
            self.agent_token_ttl_minutes is not None
            and self.agent_token_ttl_minutes > self.agent_token_ttl_max_minutes
        ):
            raise ValueError(
                "MAPR_AGENT_TOKEN_TTL_MINUTES cannot exceed MAPR_AGENT_TOKEN_TTL_MAX_MINUTES"
            )
        if self.remote_mcp_token_default_ttl_days > self.remote_mcp_token_max_ttl_days:
            raise ValueError(
                "MAPR_REMOTE_MCP_TOKEN_DEFAULT_TTL_DAYS cannot exceed MAPR_REMOTE_MCP_TOKEN_MAX_TTL_DAYS"
            )
        return self

    @field_validator("file_orphan_grace_seconds")
    @classmethod
    def validate_file_orphan_grace_seconds(cls, value: int) -> int:
        if value < 0:
            raise ValueError("MAPR_FILE_ORPHAN_GRACE_SECONDS must be non-negative")
        return value

    @field_validator("room_soft_delete_retention_days", "analytics_retention_days")
    @classmethod
    def validate_retention_days(cls, value: int) -> int:
        if value < 1:
            raise ValueError("retention day settings must be at least 1 day")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        env = (self.environment or "").strip().lower()
        if env not in ("development", "test", "testing", "dev"):
            key = self.auth_secret_key or ""
            stripped = key.strip()
            if not stripped or key != stripped:
                raise ValueError(
                    "MAPR_AUTH_SECRET_KEY must not contain leading or trailing whitespace and cannot be empty"
                )
            if len(stripped) < 32:
                raise ValueError(
                    "MAPR_AUTH_SECRET_KEY must be configured with >=32 chars in non-development environments"
                )
            if stripped.lower() in INSECURE_SECRET_BLACKLIST:
                raise ValueError(
                    f"MAPR_AUTH_SECRET_KEY cannot use known insecure placeholder '{stripped}'"
                )
            if len(set(stripped)) < 4:
                raise ValueError(
                    "MAPR_AUTH_SECRET_KEY has insufficient character entropy (must contain at least 4 unique characters)"
                )
            if (self.email_provider or "").strip().lower() == "console":
                raise ValueError(
                    "MAPR_EMAIL_PROVIDER='console' cannot be used in non-development environments"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
