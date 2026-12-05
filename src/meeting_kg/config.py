from functools import lru_cache
from pydantic import SecretStr
from pydantic_settings import BaseSettings , SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env" ,extra="ignore")
    NEON_DATABASE_URL:SecretStr
    NEO4J_URL:str
    NEO4J_USERNAME: str
    NEO4J_PASSWORD:SecretStr

@lru_cache
def get_Settings()-> Settings:
    # Values come from .env / environment at runtime; Pylance can't see that.
    return Settings()  # pyright: ignore[reportCallIssue]
