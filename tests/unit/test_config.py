import os

def test_settings_loads_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./test.db")
    monkeypatch.setenv("JWT_SECRET", "test-secret")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "stripe-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "gh-token")

    from src.config import Settings
    settings = Settings()

    assert settings.database_url == "sqlite:///./test.db"
    assert settings.jwt_secret == "test-secret"
    assert settings.stripe_webhook_secret == "stripe-secret"
    assert settings.github_token == "gh-token"
    assert settings.sandbox_image == "api-update-agent-sandbox:latest"
