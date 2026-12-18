from pydantic import Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    github_token: SecretStr | None = None
    github_api_version: str = "2026-03-10"
    max_response_bytes: PositiveInt = 8_000_000
    max_total_patch_chars: PositiveInt = 300_000
    max_description_chars: PositiveInt = 12_000
    max_checks: PositiveInt = 100
    llm_api_key: SecretStr | None = None
    llm_provider: str = "groq"
    llm_model: str | None = None
    frontend_origin: str = "http://localhost:5173"
    max_files: PositiveInt = 100
    max_patch_chars: PositiveInt = 50_000
    max_claims: PositiveInt = Field(default=12, le=12)
    analysis_timeout_seconds: PositiveInt = 180
    max_concurrent_analyses: PositiveInt = 1
