"""IMedora AI HTTP service (Phase AI-11.2): the network entry point the backend calls.

    ai.service.app        FastAPI application (`create_app()`, module-level `app` for uvicorn)
    ai.service.settings   AI_HTTP_* settings
    python -m ai.service  run with uvicorn (single worker - see ai/runtime/trust.py on replay limits)

Kept import-free so importing the package never starts anything.
"""
