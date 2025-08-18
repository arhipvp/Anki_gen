from typing import List, Optional
from pydantic import BaseSettings, Field, validator


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    OPENROUTER_API_KEY: str = Field(..., env="OPENROUTER_API_KEY")
    TELEGRAM_BOT_TOKEN: str = Field(..., env="TELEGRAM_BOT_TOKEN")
    LLM_MODEL: str = Field(..., env="LLM_MODEL")
    OPENROUTER_BASE_URL: str = Field(
        "https://openrouter.ai/api/v1", env="OPENROUTER_BASE_URL"
    )

    SUPPORTED_LANGUAGES: List[str] = Field(
        default_factory=lambda: ["ru", "de"], env="SUPPORTED_LANGUAGES"
    )
    ENABLE_IMAGE_GENERATION: bool = Field(
        False, env="ENABLE_IMAGE_GENERATION"
    )
    ENABLE_GRAMMAR: bool = Field(
        True, env="ENABLE_GRAMMAR"
    )

    ADMIN_IDS: List[int] = Field(default_factory=list, env="ADMIN_IDS")
    ENABLE_ADMIN_LOGS: bool = Field(False, env="ENABLE_ADMIN_LOGS")

    IMAGE_API_URL: str = Field(
        "https://api.example.com/v1/tasks", env="IMAGE_API_URL"
    )
    IMAGE_API_KEY: Optional[str] = Field(None, env="IMAGE_API_KEY")
    IMAGE_API_MODEL: str = Field(
        "black-forest-labs/FLUX.1-schnell", env="IMAGE_API_MODEL"
    )
    IMAGE_API_POLL_DELAY: int = Field(3, env="IMAGE_API_POLL_DELAY")
    IMAGE_API_MAX_POLLS: int = Field(20, env="IMAGE_API_MAX_POLLS")
    IMAGE_API_TIMEOUT: float = Field(60.0, env="IMAGE_API_TIMEOUT")

    ANKI_CONNECT_URL: str = Field(
        "http://localhost:8765", env="ANKI_CONNECT_URL"
    )
    ANKI_MODEL_NAME: str = Field("Basic", env="ANKI_MODEL_NAME")
    ANKI_BINARY: str = Field("anki", env="ANKI_BINARY")
    ANKI_DECK_NAME: str = Field("MyAnkiDeck", env="ANKI_DECK_NAME")
    ANKI_PATH: Optional[str] = Field(None, env="ANKI_PATH")
    ANKI_MEDIA_DIR: str = Field("anki_media", env="ANKI_MEDIA_DIR")

    LOG_LEVEL: str = Field("DEBUG", env="LOG_LEVEL")
    PROMPTS_FILE: str = Field("prompts.json", env="PROMPTS_FILE")
    OPENAI_REQUEST_TIMEOUT: float = Field(30.0, env="OPENAI_REQUEST_TIMEOUT")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    @validator("ADMIN_IDS", pre=True, allow_reuse=True)
    def parse_admin_ids(cls, v):
        if isinstance(v, str):
            return [int(x.strip()) for x in v.split(",") if x.strip()]
        return v

    @validator("SUPPORTED_LANGUAGES", pre=True, allow_reuse=True)
    def parse_langs(cls, v):
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v


settings = Settings()
