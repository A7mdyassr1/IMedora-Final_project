"""
The ONE place that decides which concrete DataProvider an agent/tool
gets. Everything else in the AI layer calls `get_data_provider()` and
never constructs MockDataProvider or BackendDataProvider directly - so
switching the whole system over once the backend exists is a one-line
change to AISettings.data_provider (or the DATA_PROVIDER env var),
not a code change scattered across every agent.
"""
from ai.config import get_settings
from ai.services.data.base import DataProvider
from ai.services.data.mock_provider import MockDataProvider


def get_data_provider() -> DataProvider:
    settings = get_settings()
    from ai.runtime.guard import check_factory_settings
    check_factory_settings(settings, "DATA_PROVIDER")  # AI-11.1: production refuses mocks and stale or forged settings
    if settings.data_provider == "mock":
        return MockDataProvider()
    if settings.data_provider == "backend":
        from ai.services.data.backend_provider import BackendDataProvider
        return BackendDataProvider(
            settings.backend_api_base_url, timeout_seconds=settings.backend_api_timeout_seconds,
            max_response_bytes=settings.backend_api_max_response_bytes, max_pages=settings.backend_api_max_pages,
            max_calls=settings.backend_api_max_calls, retries=settings.backend_api_retries,
        )
    raise ValueError(f"Unknown data_provider setting: {settings.data_provider!r}")
