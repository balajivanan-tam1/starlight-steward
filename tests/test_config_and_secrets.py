"""Tests for starlight_steward.config.settings and starlight_steward.config.secrets."""

from __future__ import annotations

import io
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from starlight_steward.config.secrets import (
    InvalidSecretNameError,
    SecretBackendUnavailableError,
    SecretManagerClient,
    SecretNotFoundError,
    build_secret_client,
    describe_credential_posture,
    validate_secret_name,
)
from starlight_steward.config.settings import (
    EnvironmentName,
    SecretBackend,
    Settings,
    reset_settings_cache,
)
from starlight_steward.logging import configure_logging

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class _FakePayload:
    data: bytes


@dataclass
class _FakeAccessResponse:
    payload: _FakePayload


class _FakeSecretManagerClient:
    def __init__(self, secrets: dict[str, bytes]) -> None:
        self._secrets = secrets
        self.calls: list[str] = []

    def access_secret_version(self, *, request: dict[str, str]) -> _FakeAccessResponse:
        resource_name = request["name"]
        self.calls.append(resource_name)
        if resource_name not in self._secrets:

            class NotFound(Exception):
                pass

            raise NotFound(f"Missing {resource_name}")
        return _FakeAccessResponse(payload=_FakePayload(data=self._secrets[resource_name]))


@pytest.mark.unit
def test_settings_defaults_safe_repr_and_no_secret_in_traceback() -> None:
    reset_settings_cache()
    raw_secret = "synthetic-super-secret-key-999"
    settings = Settings(
        _env_file=None,
        GOOGLE_API_KEY=raw_secret,
    )
    summary = settings.redacted_summary()
    assert summary["observatory_name"] == "The Grand Cloudspire Observatory"
    assert summary["google_api_key_configured"] is True
    assert summary["google_api_key"] == "[REDACTED]"
    assert summary["fast_model"] == "gemini-3.8-flash"
    assert summary["execution_model"] == "gemini-4-hydrogen"
    assert summary["reasoning_model"] == "gemini-4-carbon"
    assert summary["session_db_url"] == "sqlite+aiosqlite:///./data/observatory_sessions.db"
    assert summary["google_cloud_location"] == "us-central1"
    assert settings.secret_backend == SecretBackend.ENV

    # Safe __repr__ and __str__ must never expose raw secret values
    assert raw_secret not in repr(settings)
    assert raw_secret not in str(settings)
    assert "[REDACTED]" in repr(settings)

    # Even if settings is interpolated into an exception traceback, secret stays redacted
    try:
        raise RuntimeError(f"Simulated failure with {settings!r}")
    except RuntimeError:
        tb_text = traceback.format_exc()
    assert raw_secret not in tb_text


@pytest.mark.unit
def test_settings_feature_flag_prerequisites() -> None:
    with pytest.raises(ValidationError, match="ENABLE_CLOUD_SECRET_MANAGER"):
        Settings(
            _env_file=None,
            ENABLE_CLOUD_SECRET_MANAGER=True,
        )

    with pytest.raises(ValidationError, match="USE_VERTEX_MEMORY_BANK"):
        Settings(
            _env_file=None,
            USE_VERTEX_MEMORY_BANK=True,
            GOOGLE_CLOUD_PROJECT="cloudspire-sandbox",
        )


@pytest.mark.unit
def test_env_example_and_gitignore_hygiene() -> None:
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    expected_env_lines = [
        "GOOGLE_API_KEY=your-key-here",
        "GOOGLE_CLOUD_PROJECT=",
        "GOOGLE_CLOUD_LOCATION=us-central1",
        "ENABLE_CLOUD_SECRET_MANAGER=false",
        "ENABLE_CLOUD_DLP=false",
        "ENABLE_CLOUD_TRACE=false",
        "ENABLE_MODEL_ARMOR=false",
        "USE_VERTEX_MEMORY_BANK=false",
        "VERTEX_AGENT_ENGINE_ID=",
        "VERTEX_SEARCH_DATASTORE_ID=",
        "FAST_MODEL=gemini-3.8-flash",
        "EXECUTION_MODEL=gemini-4-hydrogen",
        "REASONING_MODEL=gemini-4-carbon",
        "SESSION_DB_URL=sqlite+aiosqlite:///./data/observatory_sessions.db",
    ]
    for expected in expected_env_lines:
        assert expected in env_example

    example_settings = Settings(_env_file=REPO_ROOT / ".env.example")
    assert example_settings.redacted_summary()["google_api_key_configured"] is False
    assert example_settings.resolve_google_api_key() is None

    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        ".venv/",
        "data/",
        ".pytest_cache/",
        ".coverage",
        "terraform/.terraform/",
        "terraform/*.tfstate*",
        "terraform/*.tfvars",
        "__pycache__/",
        "*.pyc",
    ):
        assert pattern in gitignore


@pytest.mark.unit
def test_validate_secret_name_rejects_path_traversal() -> None:
    assert validate_secret_name("GOOGLE_API_KEY") == "GOOGLE_API_KEY"
    assert validate_secret_name("observatory-token-1") == "observatory-token-1"

    for bad_name in ("", "../etc/passwd", "1starts_with_digit", "has space", "a"):
        with pytest.raises(InvalidSecretNameError):
            validate_secret_name(bad_name)


@pytest.mark.unit
def test_secret_manager_client_local_env_and_placeholder_rejection() -> None:
    client = SecretManagerClient(
        enable_cloud_secret_manager=False,
        environ={
            "GOOGLE_API_KEY": "synthetic-key-value",
            "PLACEHOLDER_KEY": "your-key-here",
            "TEMPLATE_KEY": "REPLACE_WITH_LOCAL_KEY",
            "EMPTY_KEY": "   ",
        },
    )
    resolved = client.get_secret("google-api-key")
    assert isinstance(resolved, SecretStr)
    assert resolved.get_secret_value() == "synthetic-key-value"
    assert "synthetic-key-value" not in repr(client)
    assert "synthetic-key-value" not in str(client)

    with pytest.raises(SecretNotFoundError, match="placeholder"):
        client.get_secret("PLACEHOLDER_KEY")

    with pytest.raises(SecretNotFoundError, match="placeholder"):
        client.get_secret("TEMPLATE_KEY")

    with pytest.raises(SecretNotFoundError):
        client.get_secret("EMPTY_KEY")

    with pytest.raises(SecretNotFoundError):
        client.get_secret("UNKNOWN_SECRET")


@pytest.mark.unit
def test_secret_manager_client_gcp_resolution_ttl_cache_and_zero_leak() -> None:
    stream = io.StringIO()
    configure_logging(log_level="DEBUG", stream=stream, force=True)

    now = [100.0]
    raw_gcp_secret = "gcp-synthetic-secret-xyz"
    fake_gcp = _FakeSecretManagerClient(
        {
            "projects/cloudspire-sandbox/secrets/GOOGLE_API_KEY/versions/latest": raw_gcp_secret.encode()
        }
    )
    client = SecretManagerClient(
        project_id="cloudspire-sandbox",
        enable_cloud_secret_manager=True,
        ttl_seconds=60,
        environ={},
        gcp_client=fake_gcp,
        clock=lambda: now[0],
    )

    secret1, meta1 = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert secret1.get_secret_value() == raw_gcp_secret
    assert meta1.backend == "gcp_secret_manager"
    assert meta1.cached is False
    assert fake_gcp.calls == [
        "projects/cloudspire-sandbox/secrets/GOOGLE_API_KEY/versions/latest"
    ]

    # Second read within TTL must hit cache without calling GCP again
    secret2, meta2 = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert secret2.get_secret_value() == raw_gcp_secret
    assert meta2.cached is True
    assert len(fake_gcp.calls) == 1

    # Advance clock past TTL -> refreshes from GCP
    now[0] = 200.0
    _, meta3 = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert meta3.cached is False
    assert len(fake_gcp.calls) == 2

    # Invalidate & clear cache
    assert client.cached_secret_names == ("GOOGLE_API_KEY",)
    client.invalidate("GOOGLE_API_KEY")
    assert len(client.cached_secret_names) == 0
    client.clear_cache()

    # Secret must never appear in repr or JSON logs
    assert raw_gcp_secret not in repr(client)
    assert raw_gcp_secret not in stream.getvalue()


@pytest.mark.unit
def test_secret_manager_client_graceful_fallback_to_env_when_gcp_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_import = __import__

    def _blocked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "google.cloud":
            raise ImportError("simulated missing optional gcp extra")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _blocked_import)

    # With allow_env_fallback=True (default), falls back gracefully to env
    fallback_client = SecretManagerClient(
        project_id="cloudspire-sandbox",
        enable_cloud_secret_manager=True,
        allow_env_fallback=True,
        environ={"GOOGLE_API_KEY": "local-fallback-secret"},
    )
    resolved, meta = fallback_client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert resolved.get_secret_value() == "local-fallback-secret"
    assert meta.backend == "env"

    # With allow_env_fallback=False, surfaces SecretBackendUnavailableError
    strict_client = SecretManagerClient(
        project_id="cloudspire-sandbox",
        enable_cloud_secret_manager=True,
        allow_env_fallback=False,
        environ={"GOOGLE_API_KEY": "local-fallback-secret"},
    )
    with pytest.raises(SecretBackendUnavailableError, match="uv sync --extra gcp"):
        strict_client.get_secret("GOOGLE_API_KEY")


@pytest.mark.unit
def test_settings_resolve_google_api_key_and_credential_posture() -> None:
    fake_gcp = _FakeSecretManagerClient(
        {
            "projects/cloudspire-observatory-sandbox/secrets/GOOGLE_API_KEY/versions/latest": b"gcp-key-live"
        }
    )
    gcp_settings = Settings(
        _env_file=None,
        STARLIGHT_ENV=EnvironmentName.LOCAL,
        GOOGLE_CLOUD_PROJECT="cloudspire-observatory-sandbox",
        ENABLE_CLOUD_SECRET_MANAGER=True,
    )
    client = gcp_settings.build_secret_client(gcp_client=fake_gcp)
    resolved_key = gcp_settings.resolve_google_api_key(client)
    assert resolved_key is not None
    assert resolved_key.get_secret_value() == "gcp-key-live"

    vertex_settings = Settings(
        _env_file=None,
        STARLIGHT_ENV=EnvironmentName.LOCAL,
        GOOGLE_GENAI_USE_VERTEXAI=True,
        GOOGLE_CLOUD_PROJECT="cloudspire-observatory-sandbox",
    )
    vertex_client = build_secret_client(vertex_settings, environ={})
    posture = describe_credential_posture(vertex_settings, vertex_client)
    assert posture["auth_mode"] == "vertex_ai"
    assert posture["vertex_project_ready"] is True
    assert posture["credentials_ready_for_live_llm"] is True
