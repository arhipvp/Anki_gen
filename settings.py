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
    IMAGE_GEN_PROVIDER: str = Field("genapi", env="IMAGE_GEN_PROVIDER")

    ADMIN_IDS: List[int] = Field(default_factory=list, env="ADMIN_IDS")
    ENABLE_ADMIN_LOGS: bool = Field(False, env="ENABLE_ADMIN_LOGS")

    GENAPI_URL: str = Field(
        "https://gen-api.ru/model/sdxl-lightning/api", env="GENAPI_URL"
    )
    GENAPI_API_KEY: Optional[str] = Field(None, env="GENAPI_API_KEY")
    GENAPI_MODEL: str = Field("medium", env="GENAPI_MODEL")
    GENAPI_IS_SYNC: bool = Field(False, env="GENAPI_IS_SYNC")
    GENAPI_IMAGE_SIZE: str = Field("square_hd", env="GENAPI_IMAGE_SIZE")
    GENAPI_GUIDANCE_SCALE: float = Field(5.0, env="GENAPI_GUIDANCE_SCALE")
    GENAPI_NUM_IMAGES: int = Field(1, env="GENAPI_NUM_IMAGES")
    GENAPI_NEGATIVE_PROMPT: str = Field(
        "blur, unfocused, cartoon", env="GENAPI_NEGATIVE_PROMPT"
    )
    GENAPI_TRANSLATE_INPUT: bool = Field(False, env="GENAPI_TRANSLATE_INPUT")
    GENAPI_PROMPT_EXPANSION: bool = Field(False, env="GENAPI_PROMPT_EXPANSION")
    GENAPI_NUM_INFERENCE_STEPS: int = Field(
        28, env="GENAPI_NUM_INFERENCE_STEPS"
    )
    GENAPI_ENABLE_SAFETY_CHECKER: bool = Field(
        False, env="GENAPI_ENABLE_SAFETY_CHECKER"
    )
    GENAPI_STATUS_URL: str = Field(
        "https://api.gen-api.ru/api/v1/request/get/", env="GENAPI_STATUS_URL"
    )
    GENAPI_POLL_DELAY: int = Field(3, env="GENAPI_POLL_DELAY")
    GENAPI_MAX_POLLS: int = Field(20, env="GENAPI_MAX_POLLS")
    GENAPI_TIMEOUT: float = Field(60.0, env="GENAPI_TIMEOUT")

    MIDAS_URL: str = Field(
        "https://gen-api.ru/model/midas/api", env="MIDAS_URL"
    )
    MIDAS_API_KEY: Optional[str] = Field(None, env="MIDAS_API_KEY")
    MIDAS_TIMEOUT: float = Field(60.0, env="MIDAS_TIMEOUT")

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
