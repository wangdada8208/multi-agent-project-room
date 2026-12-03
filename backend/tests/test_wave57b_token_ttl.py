from app.config import Settings
from app.core import security


def test_human_token_default_and_environment_override(monkeypatch):
    monkeypatch.delenv("MAPR_AUTH_TOKEN_TTL_MINUTES", raising=False)
    monkeypatch.delenv("MAPR_AGENT_TOKEN_TTL_MINUTES", raising=False)
    monkeypatch.setattr(security, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(security.time, "time", lambda: 1_800_000_000)

    def ttl(user_type):
        token = security.create_access_token("user", user_type)
        return security.decode_access_token(token, validate_session=False)["exp"] - 1_800_000_000

    assert ttl("human") == 24 * 60 * 60
    assert ttl("agent") == 7 * 24 * 60 * 60
    monkeypatch.setenv("MAPR_AUTH_TOKEN_TTL_MINUTES", "120")
    assert ttl("human") == 120 * 60
    assert ttl("agent") == 120 * 60
