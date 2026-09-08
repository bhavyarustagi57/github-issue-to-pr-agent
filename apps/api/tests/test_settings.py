import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import AppEnvironment, LogLevel, Settings


def test_settings_are_typed_and_normalize_log_level() -> None:
    settings = Settings.model_validate({"app_env": "test", "log_level": "warning"})

    assert settings.app_env is AppEnvironment.TEST
    assert settings.log_level is LogLevel.WARNING
    assert settings.database_url is None


def test_database_url_rejects_non_postgresql_schemes() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"database_url": "sqlite:///unsafe.db"})


def test_database_url_requires_the_selected_asyncpg_driver() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        Settings.model_validate({"database_url": "postgresql://localhost/example"})


def test_database_operation_requires_explicit_url() -> None:
    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        Settings().require_database_url()


def test_production_startup_requires_database_url() -> None:
    with pytest.raises(ValidationError, match="APP_ENV=production"):
        Settings(app_env=AppEnvironment.PRODUCTION)


def test_production_startup_requires_redis_url() -> None:
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings.model_validate(
            {
                "app_env": AppEnvironment.PRODUCTION,
                "database_url": "postgresql+asyncpg://example.invalid/application",
            }
        )


def test_synthetic_pipeline_is_rejected_in_production() -> None:
    with pytest.raises(ValidationError, match="ENABLE_SYNTHETIC_PIPELINE"):
        Settings.model_validate(
            {
                "app_env": AppEnvironment.PRODUCTION,
                "database_url": "postgresql+asyncpg://example.invalid/application",
                "redis_url": "redis://example.invalid:6379/0",
                "enable_synthetic_pipeline": True,
            }
        )


def test_request_id_header_is_stable() -> None:
    with pytest.raises(ValidationError):
        Settings(request_id_header="X-Correlation-ID")


def test_web_origin_is_typed_and_normalized_for_cors() -> None:
    settings = Settings.model_validate({"web_origin": "http://localhost:3000"})

    assert settings.allowed_web_origins() == ["http://localhost:3000"]


def test_web_origin_rejects_non_http_urls() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"web_origin": "file:///tmp/frontend"})


def test_production_requires_complete_github_authentication_configuration() -> None:
    with pytest.raises(ValidationError, match="GitHub authentication configuration"):
        Settings.model_validate(
            {
                "app_env": AppEnvironment.PRODUCTION,
                "database_url": "postgresql+asyncpg://example.invalid/application",
                "redis_url": "redis://example.invalid:6379/0",
            }
        )


def test_complete_github_configuration_is_typed_and_server_only() -> None:
    settings = Settings.model_validate(
        {
            "app_env": AppEnvironment.TEST,
            "database_url": "postgresql+asyncpg://example.invalid/application",
            "web_origin": "http://localhost:3000",
            "api_origin": "http://127.0.0.1:8000",
            "app_session_secret": "a" * 32,
            "github_client_id": "client-id",
            "github_client_secret": "client-secret",
            "github_token_encryption_key": Fernet.generate_key().decode("ascii"),
            "github_callback_url": "http://127.0.0.1:8000/api/v1/github/callback",
        }
    )

    assert settings.github_is_configured() is True
    assert settings.github_client_secret is not None
    assert "client-secret" not in str(settings.github_client_secret)


def test_github_token_encryption_key_must_be_a_real_fernet_key() -> None:
    with pytest.raises(ValidationError, match="valid Fernet key"):
        Settings.model_validate({"github_token_encryption_key": "x" * 44})


def test_openai_configuration_is_optional_server_only_and_redacted() -> None:
    unconfigured = Settings.model_validate({"app_env": "test"})
    configured = Settings.model_validate(
        {
            "app_env": "test",
            "openai_api_key": "sk-test-secret-marker",
            "openai_model": "gpt-5.4-mini",
        }
    )

    assert unconfigured.openai_is_configured() is False
    assert configured.openai_is_configured() is True
    assert configured.openai_api_key is not None
    assert "sk-test-secret-marker" not in str(configured.openai_api_key)
    assert "sk-test-secret-marker" not in configured.model_dump_json()


def test_blank_optional_openai_placeholders_remain_non_blocking() -> None:
    settings = Settings.model_validate(
        {"app_env": "test", "openai_api_key": "", "openai_model": ""}
    )

    assert settings.openai_api_key is None
    assert settings.openai_model == "gpt-5.4-mini"


def test_sandbox_control_configuration_is_paired_server_only_and_default_denied() -> None:
    with pytest.raises(ValidationError, match="must be configured together"):
        Settings.model_validate({"app_env": "test", "sandbox_control_url": "http://127.0.0.1:8081"})
    settings = Settings.model_validate(
        {
            "app_env": "test",
            "sandbox_control_url": "http://127.0.0.1:8081",
            "sandbox_control_token": "sandbox-control-secret-token-1234",
        }
    )
    assert settings.sandbox_execution_is_configured() is True
    assert settings.sandbox_allow_dependency_install is False
    assert "sandbox-control-secret-token-1234" not in settings.model_dump_json()


def test_blank_optional_sandbox_placeholders_remain_non_blocking() -> None:
    settings = Settings.model_validate(
        {"app_env": "test", "sandbox_control_url": "", "sandbox_control_token": ""}
    )

    assert settings.sandbox_control_url is None
    assert settings.sandbox_control_token is None
    assert settings.sandbox_execution_is_configured() is False


def test_all_blank_optional_server_placeholders_normalize_consistently() -> None:
    settings = Settings.model_validate(
        {
            "app_env": "test",
            "database_url": "",
            "redis_url": "",
            "web_origin": "",
            "api_origin": "",
            "app_session_secret": "",
            "github_client_id": "",
            "github_client_secret": "",
            "github_token_encryption_key": "",
            "github_callback_url": "",
            "openai_input_usd_per_million_tokens": "",
            "openai_cached_input_usd_per_million_tokens": "",
            "openai_cache_write_usd_per_million_tokens": "",
            "openai_output_usd_per_million_tokens": "",
        }
    )

    assert settings.database_url is None
    assert settings.redis_url is None
    assert settings.web_origin is None
    assert settings.api_origin is None
    assert settings.app_session_secret is None
    assert settings.github_client_id is None
    assert settings.github_client_secret is None
    assert settings.github_token_encryption_key is None
    assert settings.github_callback_url is None
    assert settings.openai_input_usd_per_million_tokens is None
    assert settings.openai_cached_input_usd_per_million_tokens is None
    assert settings.openai_cache_write_usd_per_million_tokens is None
    assert settings.openai_output_usd_per_million_tokens is None


def test_production_sandbox_control_transport_requires_https() -> None:
    with pytest.raises(ValidationError, match="must use HTTPS"):
        Settings.model_validate(
            {
                "app_env": "production",
                "sandbox_control_url": "http://sandbox.internal:8081",
                "sandbox_control_token": "sandbox-control-secret-token-1234",
            }
        )


def test_production_accepts_web_origin_oauth_bridge_callback() -> None:
    settings = Settings.model_validate(
        {
            "app_env": AppEnvironment.PRODUCTION,
            "database_url": "postgresql+asyncpg://example.invalid/application",
            "redis_url": "redis://example.invalid:6379/0",
            "web_origin": "https://app.example.test",
            "api_origin": "https://api.example.test",
            "app_session_secret": "a" * 32,
            "github_client_id": "client-id",
            "github_client_secret": "client-secret",
            "github_token_encryption_key": Fernet.generate_key().decode("ascii"),
            "github_callback_url": "https://app.example.test/oauth/github/callback",
        }
    )

    assert str(settings.github_callback_url).rstrip("/") == (
        "https://app.example.test/oauth/github/callback"
    )


def test_production_rejects_unrelated_github_callback() -> None:
    with pytest.raises(ValidationError, match="GITHUB_CALLBACK_URL"):
        Settings.model_validate(
            {
                "app_env": AppEnvironment.PRODUCTION,
                "database_url": "postgresql+asyncpg://example.invalid/application",
                "redis_url": "redis://example.invalid:6379/0",
                "web_origin": "https://app.example.test",
                "api_origin": "https://api.example.test",
                "app_session_secret": "a" * 32,
                "github_client_id": "client-id",
                "github_client_secret": "client-secret",
                "github_token_encryption_key": Fernet.generate_key().decode("ascii"),
                "github_callback_url": "https://evil.example.test/oauth/github/callback",
            }
        )
