"""Runtime configuration resolution, production guard and guarded startup (Phase AI-11.1).

Intentionally empty: ai/config.py imports ai.runtime.environment, so importing this package must
not pull in anything that depends on ai.config. Import the submodules directly:

    ai.runtime.environment   which env file is read (pure, no ai.config dependency)
    ai.runtime.errors        configuration / guard errors
    ai.runtime.guard         production guard
    ai.runtime.startup       guarded startup: build_guarded_request_handler()
"""
