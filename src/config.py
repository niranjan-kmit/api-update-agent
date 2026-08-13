from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    jwt_secret: str
    stripe_webhook_secret: str
    github_token: str
    sandbox_image: str = "api-update-agent-sandbox:latest"

settings = Settings()
