from pathlib import Path

from pydantic import Field, HttpUrl, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[3]
REPOSITORY_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DEVINAH_",
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr = SecretStr("postgresql://devinah:devinah_local@127.0.0.1:5432/devinah")
    ollama_base_url: HttpUrl = HttpUrl("http://127.0.0.1:11434")
    ollama_model: str = Field(default="qwen3:4b", min_length=1)
    dependency_timeout_seconds: float = Field(default=3, gt=0, le=30)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Existing PDFs and uploads for the library owner.
    library_dir: Path = REPOSITORY_ROOT / "data" / "knowledge_base"
    library_owner: str = Field(default="monika", pattern=r"^[A-Za-z0-9_.\-]{3,40}$")
    owner_password_hash: SecretStr | None = None
    # Accounts, sessions, encrypted keys, and parse caches. Ignored by git.
    state_dir: Path = REPOSITORY_ROOT / "data" / ".devinah"
    # Parse the library in a background thread when the API starts.
    index_on_startup: bool = True
    index_workers: int = Field(default=4, ge=1, le=16)
    allow_registration: bool = True  # Enables public waitlist submissions.
    session_days: int = Field(default=14, ge=1, le=90)
    llm_timeout_seconds: float = Field(default=180, gt=0, le=900)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            parsed = PostgresDsn(value.get_secret_value())
            if parsed.scheme not in {"postgres", "postgresql"}:
                raise ValueError
        except ValueError:
            raise ValueError("Use a postgres:// or postgresql:// database URL") from None
        return value
