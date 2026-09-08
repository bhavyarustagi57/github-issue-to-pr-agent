import base64
import binascii
from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import (
    AnyHttpUrl,
    BeforeValidator,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ENV_FILE = Path(__file__).resolve().parents[4] / ".env"


class AppEnvironment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


def _uppercase(value: object) -> object:
    return value.upper() if isinstance(value, str) else value


def _empty_to_none(value: object) -> object:
    return None if value == "" else value


NormalizedLogLevel = Annotated[LogLevel, BeforeValidator(_uppercase)]
OptionalSecret = Annotated[SecretStr | None, BeforeValidator(_empty_to_none)]
OptionalHttpUrl = Annotated[AnyHttpUrl | None, BeforeValidator(_empty_to_none)]
OptionalPostgresDsn = Annotated[PostgresDsn | None, BeforeValidator(_empty_to_none)]
OptionalRedisDsn = Annotated[RedisDsn | None, BeforeValidator(_empty_to_none)]
OptionalString = Annotated[str | None, BeforeValidator(_empty_to_none)]
OptionalDecimal = Annotated[Decimal | None, BeforeValidator(_empty_to_none)]


class Settings(BaseSettings):
    """Environment-backed configuration required by the current API foundation."""

    model_config = SettingsConfigDict(
        case_sensitive=False,
        env_file=REPOSITORY_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    app_env: AppEnvironment = AppEnvironment.LOCAL
    app_name: str = Field(default="GitHub Issue to PR Agent API", min_length=1, max_length=100)
    log_level: NormalizedLogLevel = LogLevel.INFO
    database_url: OptionalPostgresDsn = None
    database_connect_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    redis_url: OptionalRedisDsn = None
    redis_connect_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    redis_namespace: str = Field(default="issue_to_pr", pattern=r"^[a-z][a-z0-9_]{2,31}$")
    event_payload_max_bytes: int = Field(default=16_384, ge=1_024, le=65_536)
    event_keepalive_seconds: float = Field(default=15.0, ge=1.0, le=60.0)
    enable_synthetic_pipeline: bool = False
    request_id_header: str = "X-Request-ID"
    web_origin: OptionalHttpUrl = None
    api_origin: OptionalHttpUrl = None
    app_session_secret: OptionalSecret = Field(default=None, min_length=32)
    session_lifetime_seconds: int = Field(default=86_400, ge=300, le=2_592_000)
    github_oauth_transaction_seconds: int = Field(default=600, ge=60, le=900)
    github_client_id: OptionalString = Field(default=None, min_length=1, max_length=255)
    github_client_secret: OptionalSecret = Field(default=None, min_length=1)
    github_token_encryption_key: OptionalSecret = Field(default=None, min_length=44, max_length=44)
    github_callback_url: OptionalHttpUrl = None
    github_authorize_url: AnyHttpUrl = AnyHttpUrl("https://github.com/login/oauth/authorize")
    github_token_url: AnyHttpUrl = AnyHttpUrl("https://github.com/login/oauth/access_token")
    github_api_base_url: AnyHttpUrl = AnyHttpUrl("https://api.github.com")
    github_api_version: str = Field(default="2022-11-28", pattern=r"^\d{4}-\d{2}-\d{2}$")
    github_timeout_seconds: float = Field(default=10.0, gt=0, le=30)
    github_max_pages: int = Field(default=10, ge=1, le=50)
    github_repository_page_size_max: int = Field(default=100, ge=1, le=100)
    analysis_lease_seconds: int = Field(default=180, ge=30, le=900)
    analysis_timeout_seconds: int = Field(default=150, ge=10, le=600)
    analysis_max_attempts: int = Field(default=3, ge=1, le=3)
    orchestration_lease_seconds: int = Field(default=120, ge=30, le=600)
    orchestration_stage_timeout_seconds: int = Field(default=90, ge=5, le=120)
    orchestration_max_attempts: int = Field(default=3, ge=1, le=5)
    sandbox_control_url: OptionalHttpUrl = None
    sandbox_control_token: OptionalSecret = Field(default=None, min_length=32)
    sandbox_allow_dependency_install: bool = False
    max_repair_attempts: int = Field(default=3, ge=1, le=3)
    planner_max_rounds: int = Field(default=8, ge=1, le=12)
    planner_max_tool_calls: int = Field(default=24, ge=1, le=64)
    planner_max_files_read: int = Field(default=12, ge=1, le=50)
    planner_max_total_read_characters: int = Field(default=262_144, ge=1_024, le=1_048_576)
    planner_max_proposal_characters: int = Field(default=524_288, ge=1_024, le=2_097_152)
    openai_api_key: OptionalSecret = Field(default=None, min_length=1)
    openai_model: str = Field(
        default="gpt-5.4-mini",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    )
    openai_max_input_characters: int = Field(default=524_288, ge=1_024, le=2_097_152)
    openai_max_output_tokens: int = Field(default=4_096, ge=128, le=16_384)
    openai_request_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)
    openai_sdk_max_retries: int = Field(default=0, ge=0, le=0)
    openai_max_function_calls: int = Field(default=8, ge=1, le=16)
    openai_input_usd_per_million_tokens: OptionalDecimal = Field(default=None, ge=0)
    openai_cached_input_usd_per_million_tokens: OptionalDecimal = Field(default=None, ge=0)
    openai_cache_write_usd_per_million_tokens: OptionalDecimal = Field(default=None, ge=0)
    openai_output_usd_per_million_tokens: OptionalDecimal = Field(default=None, ge=0)

    @field_validator("request_id_header")
    @classmethod
    def require_contract_header(cls, value: str) -> str:
        if value.casefold() != "x-request-id":
            raise ValueError("REQUEST_ID_HEADER must remain X-Request-ID")
        return "X-Request-ID"

    @field_validator("openai_model", mode="before")
    @classmethod
    def default_empty_openai_model(cls, value: object) -> object:
        return "gpt-5.4-mini" if value == "" else value

    @field_validator("web_origin", "api_origin")
    @classmethod
    def require_exact_origin(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is not None and (
            value.path not in (None, "", "/")
            or value.query is not None
            or value.fragment is not None
        ):
            raise ValueError("origin settings must not include a path, query, or fragment")
        return value

    @field_validator(
        "web_origin",
        "api_origin",
        "github_callback_url",
        "github_authorize_url",
        "github_token_url",
        "github_api_base_url",
        "sandbox_control_url",
    )
    @classmethod
    def reject_url_credentials(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is not None and (
            value.username is not None or value.password is not None or value.fragment is not None
        ):
            raise ValueError("HTTP configuration URLs must not contain credentials or fragments")
        return value

    @field_validator("database_url")
    @classmethod
    def require_asyncpg_scheme(cls, value: PostgresDsn | None) -> PostgresDsn | None:
        if value is not None and value.scheme != "postgresql+asyncpg":
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg scheme")
        return value

    @field_validator("github_token_encryption_key")
    @classmethod
    def require_fernet_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        try:
            decoded = base64.b64decode(
                value.get_secret_value().encode("ascii"), altchars=b"-_", validate=True
            )
        except (UnicodeEncodeError, binascii.Error) as exc:
            raise ValueError("GITHUB_TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc
        if len(decoded) != 32:
            raise ValueError("GITHUB_TOKEN_ENCRYPTION_KEY must be a valid Fernet key")
        return value

    @model_validator(mode="after")
    def require_production_dependencies_and_guards(self) -> "Settings":
        base_prices = (
            self.openai_input_usd_per_million_tokens,
            self.openai_output_usd_per_million_tokens,
        )
        if any(price is not None for price in base_prices) and not all(
            price is not None for price in base_prices
        ):
            raise ValueError(
                "OPENAI_INPUT_USD_PER_MILLION_TOKENS and "
                "OPENAI_OUTPUT_USD_PER_MILLION_TOKENS must be configured together"
            )
        if (self.sandbox_control_url is None) != (self.sandbox_control_token is None):
            raise ValueError(
                "SANDBOX_CONTROL_URL and SANDBOX_CONTROL_TOKEN must be configured together"
            )
        if self.sandbox_control_url is not None and self.event_payload_max_bytes < 8_192:
            raise ValueError("Sandbox execution requires EVENT_PAYLOAD_MAX_BYTES >= 8192")
        if (
            self.app_env is AppEnvironment.PRODUCTION
            and self.sandbox_control_url is not None
            and self.sandbox_control_url.scheme != "https"
        ):
            raise ValueError("SANDBOX_CONTROL_URL must use HTTPS in production")
        if self.app_env is AppEnvironment.PRODUCTION:
            for url in (self.web_origin, self.api_origin, self.github_callback_url):
                if url is not None and url.scheme != "https":
                    raise ValueError("Production browser and callback URLs require HTTPS")
            if self.database_url is None:
                raise ValueError("DATABASE_URL is required when APP_ENV=production")
            if self.redis_url is None:
                raise ValueError("REDIS_URL is required when APP_ENV=production")
            if self.enable_synthetic_pipeline:
                raise ValueError("ENABLE_SYNTHETIC_PIPELINE cannot be enabled in production")
            github_required = {
                "WEB_ORIGIN": self.web_origin,
                "API_ORIGIN": self.api_origin,
                "APP_SESSION_SECRET": self.app_session_secret,
                "GITHUB_CLIENT_ID": self.github_client_id,
                "GITHUB_CLIENT_SECRET": self.github_client_secret,
                "GITHUB_TOKEN_ENCRYPTION_KEY": self.github_token_encryption_key,
                "GITHUB_CALLBACK_URL": self.github_callback_url,
            }
            missing = [name for name, value in github_required.items() if value is None]
            if missing:
                raise ValueError(
                    "GitHub authentication configuration is required in production: "
                    + ", ".join(missing)
                )
            canonical_urls = {
                "GITHUB_AUTHORIZE_URL": (self.github_authorize_url, "https://github.com"),
                "GITHUB_TOKEN_URL": (self.github_token_url, "https://github.com"),
                "GITHUB_API_BASE_URL": (self.github_api_base_url, "https://api.github.com"),
            }
            for name, (url, host_origin) in canonical_urls.items():
                rendered = str(url).rstrip("/")
                if not rendered.startswith(host_origin + "/") and rendered != host_origin:
                    raise ValueError(f"{name} must use the canonical GitHub HTTPS host")
            assert self.web_origin is not None
            assert self.api_origin is not None
            assert self.github_callback_url is not None
            allowed_callbacks = {
                str(self.api_origin).rstrip("/") + "/api/v1/github/callback",
                str(self.web_origin).rstrip("/") + "/oauth/github/callback",
            }
            if str(self.github_callback_url).rstrip("/") not in allowed_callbacks:
                raise ValueError(
                    "GITHUB_CALLBACK_URL must be either the API_ORIGIN "
                    "/api/v1/github/callback path or the WEB_ORIGIN "
                    "/oauth/github/callback path"
                )
        return self

    def require_database_url(self) -> str:
        if self.database_url is None:
            raise RuntimeError("DATABASE_URL is required for database operations")
        return str(self.database_url)

    def require_redis_url(self) -> str:
        if self.redis_url is None:
            raise RuntimeError("REDIS_URL is required for queue and event operations")
        return str(self.redis_url)

    def allowed_web_origins(self) -> list[str]:
        """Return exact browser origins without URL-path trailing slashes."""
        return [] if self.web_origin is None else [str(self.web_origin).rstrip("/")]

    def github_is_configured(self) -> bool:
        return all(
            value is not None
            for value in (
                self.database_url,
                self.web_origin,
                self.app_session_secret,
                self.github_client_id,
                self.github_client_secret,
                self.github_token_encryption_key,
                self.github_callback_url,
            )
        )

    def openai_is_configured(self) -> bool:
        return self.openai_api_key is not None

    def sandbox_execution_is_configured(self) -> bool:
        return self.sandbox_control_url is not None and self.sandbox_control_token is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
