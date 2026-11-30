from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROSETTA_",
        env_file=".env",
        extra="ignore",
    )

    model: str = Field(
        default="anthropic:claude-sonnet-5-5",
        description="Chat model in '<provider>:<model>' form, as accepted by init_chat_model.",
    )
    temperature: float | None = Field(
        default=None,
        description="Left to the provider when unset; some models only accept their default.",
    )
    max_refinements: int = Field(default=3, ge=0)
    workspace: Path = Path("workspace")


@lru_cache
def get_settings() -> Settings:
    return Settings()
