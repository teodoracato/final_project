from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    log_level: str = "INFO"
    sql_echo: bool = False
    # Where uploaded files are kept: "local" (folder upload_dir) or "s3" (bucket s3_bucket).
    storage_backend: Literal["local", "s3"] = "local"
    upload_dir: str = "uploads"
    s3_bucket: str | None = None
    aws_region: str = "eu-central-1"
    # Largest accepted upload in bytes (default 512 MiB). Bigger uploads get a 413.
    max_upload_bytes: int = 512 * 1024 * 1024
    # Variant rows per INSERT statement when a VCF file is stored.
    variant_batch_size: int = Field(default=1000, ge=1)

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Build the settings once, on first use instead of at import time."""
    return Settings()
