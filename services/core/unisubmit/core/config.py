"""Settings for the web app, the worker and the CLI, read from the environment.

Every variable carries the `UNISUBMIT_` prefix, e.g. `UNISUBMIT_SECRET_KEY`.
"""

from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import (
    AliasChoices,
    Field,
    PostgresDsn,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PREFIX = "UNISUBMIT_"
MIN_SECRET_LENGTH = 32
# Values that have shipped in this repository's examples. A secret anyone can
# read is no secret (DEF-027).
PUBLISHED_PLACEHOLDERS = {
    "change-this-secret-in-production",
    "replace-with-a-long-random-secret",
}
# The worker waits this much longer than the AI service's own budget, for the
# upload, the PDF reading and the text parser that run outside it.
AI_RESPONSE_MARGIN_S = 300


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, env_file=".env", extra="ignore")

    # Required, no default: signs session cookies (DEF-027).
    secret_key: SecretStr
    # Required, no default: shared with the AI service (DEF-029).
    ai_service_token: SecretStr
    database_url: PostgresDsn
    # Uploads and reports. Relative paths resolve against the working directory.
    storage_dir: Path = Path("storage")
    ai_service_url: str = "http://127.0.0.1:8001"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:32b"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = "unisubmit@example.edu"
    smtp_use_tls: bool = True
    # Production serves HTTPS only: send the session cookie over HTTPS only (P4.3).
    session_https_only: bool = False
    # One JSON object per log line, for a log collector; readable lines otherwise (P4.7).
    log_json: bool = False
    # Uploads larger than this are rejected while they are received (P3.8).
    max_upload_mb: int = 50
    # Uploads in any 24 hours; a cap reached refuses the upload with a message (P3.11).
    daily_uploads_per_student: int = 10
    daily_uploads_per_university: int = 300
    # A job that keeps failing for a transient reason stops after this many attempts.
    max_job_attempts: int = 3
    # How long the AI service's model may read a guideline; pages it has not
    # reached get only the text parser's rules. Set it from the measured seconds
    # per page of the model on this hardware.
    guideline_parse_budget_s: int = 1500
    # The whole multi-batch semantic validation of one thesis. Its variable keeps
    # the name it had before it became a setting.
    rag_validate_timeout_s: float = Field(
        default=1800,
        validation_alias=AliasChoices("RAG_VALIDATE_TIMEOUT", "UNISUBMIT_RAG_VALIDATE_TIMEOUT_S"),
    )
    # A job running longer than this belongs to a worker that died, and is requeued.
    # It must exceed the longest AI call, or a slow job is run twice (DEF-034).
    job_timeout_s: int = 2100

    @field_validator("secret_key", "ai_service_token")
    @classmethod
    def _random_and_long(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if secret in PUBLISHED_PLACEHOLDERS or len(secret) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"must be a random value of at least {MIN_SECRET_LENGTH} characters; "
                "generate one with: openssl rand -hex 32"
            )
        return value

    @model_validator(mode="after")
    def _job_outlasts_its_ai_call(self) -> Self:
        longest = max(
            self.guideline_parse_budget_s + AI_RESPONSE_MARGIN_S, self.rag_validate_timeout_s
        )
        if self.job_timeout_s <= longest:
            raise ValueError(
                f"UNISUBMIT_JOB_TIMEOUT_S ({self.job_timeout_s}) must exceed the longest AI "
                f"call ({longest:.0f} s): guideline parsing's budget plus "
                f"{AI_RESPONSE_MARGIN_S} s, or RAG_VALIDATE_TIMEOUT"
            )
        return self

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, value: PostgresDsn) -> PostgresDsn:
        """`postgresql://` would select psycopg2, which is not installed."""
        if value.scheme in {"postgres", "postgresql"}:
            return PostgresDsn(str(value).replace(f"{value.scheme}://", "postgresql+psycopg://", 1))
        return value


@lru_cache
def get_settings() -> Settings:
    """The process-wide settings; exits with every problem listed if any is invalid."""
    try:
        return Settings()  # required values come from the environment
    except ValidationError as exc:
        problems = "\n".join(
            f"  {ENV_PREFIX}{'_'.join(map(str, error['loc'])).upper()}: {error['msg']}"
            for error in exc.errors()
        )
        raise SystemExit(
            f"UniSubmit cannot start; set these in .env or the environment:\n{problems}"
        ) from None
