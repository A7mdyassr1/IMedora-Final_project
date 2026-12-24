"""Runtime configuration errors (Phase AI-11.1).

Messages name settings (environment variable names), codes and file locations only -
never a setting's value, so they are safe to log and to show to an operator.
"""
from typing import Iterable


class RuntimeConfigurationError(Exception):
    """The AI runtime cannot start with the current configuration."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ConfigurationError(RuntimeConfigurationError):
    """The configuration itself is invalid (unknown environment, unusable env file...)."""


class StartupError(RuntimeConfigurationError):
    """A configured component could not be created."""


class ProductionGuardError(RuntimeConfigurationError):
    """AI_ENVIRONMENT=production and the configuration would run on a mock or development-only component."""

    def __init__(self, violations: Iterable["GuardViolation"]):  # noqa: F821 - defined in ai.runtime.guard
        self.violations = tuple(violations)
        details = "; ".join(f"[{v.code}] {v.message}" for v in self.violations)
        super().__init__("PRODUCTION_GUARD_FAILED", f"Production guard refused to start the AI service: {details}")

    @property
    def codes(self) -> tuple:
        return tuple(v.code for v in self.violations)
