from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str = "sqlite:///./dev.db"
    jwt_secret: str
    stripe_webhook_secret: str
    github_token: str
    sandbox_image: str = "api-update-agent-sandbox:latest"

    class Config:
        env_file = ".env"

settings = Settings()
