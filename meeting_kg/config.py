from functools import lru_cache
from pydantic import SecretStr
from pydantic_settings import BaseSettings , SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env" ,extra="ignore")
    NEON_DATABASE_URL:SecretStr
    NEO4J_URL:str
    NEO4J_USERNAME: str
    NEO4J_PASSWORD:SecretStr
    # LLM, reached only through LiteLLM. With LLM_API_BASE unset, LiteLLM calls the
    # provider directly; set it to the LiteLLM gateway URL to go through the gateway.
    LLM_MODEL: str = "gemini/gemini-flash-latest"
    LLM_API_BASE: str | None = None
    LLM_API_KEY: SecretStr | None = None
    # Stardog, used only by the API (api/tools/stardog_tools.py). Optional so the
    # pipeline runs without it; connection() raises if endpoint or database is unset.
    STARDOG_ENDPOINT: str | None = None
    STARDOG_DATABASE: str | None = None
    STARDOG_USERNAME: str | None = None
    STARDOG_PASSWORD: SecretStr | None = None

@lru_cache
def get_Settings()-> Settings:
    # Values come from .env / environment at runtime; Pylance can't see that.
    return Settings()  # pyright: ignore[reportCallIssue]
