"""
Factory tests - confirms the mock/backend switch actually works.

Run with:
    python -m pytest ai/tests/test_factory.py -v
"""
import pytest

from ai.config import get_settings
from ai.services.data.factory import get_data_provider
from ai.services.data.mock_provider import MockDataProvider


def test_default_settings_give_a_mock_provider():
    get_settings.cache_clear()
    provider = get_data_provider()
    assert isinstance(provider, MockDataProvider)


def test_backend_setting_needs_a_backend_url(monkeypatch):
    from ai.services.data.backend_provider import BackendProviderConfigError
    monkeypatch.setenv("DATA_PROVIDER", "backend")
    monkeypatch.delenv("BACKEND_API_BASE_URL", raising=False)
    get_settings.cache_clear()
    with pytest.raises(BackendProviderConfigError, match="BACKEND_API_BASE_URL is required"):
        get_data_provider()
    monkeypatch.delenv("DATA_PROVIDER", raising=False)
    get_settings.cache_clear()


def test_backend_setting_builds_the_backend_provider(monkeypatch):
    from ai.services.data.backend_provider import BackendDataProvider
    monkeypatch.setenv("DATA_PROVIDER", "backend")
    monkeypatch.setenv("BACKEND_API_BASE_URL", "http://backend:8000")
    get_settings.cache_clear()
    provider = get_data_provider()
    try:
        assert type(provider) is BackendDataProvider
    finally:
        provider.close()
        monkeypatch.delenv("DATA_PROVIDER", raising=False)
        get_settings.cache_clear()
