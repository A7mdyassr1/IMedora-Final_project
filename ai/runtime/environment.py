"""Configuration resolution (Phase AI-11.1) - the single place that decides which env file is read.

Pure and read-only: depends only on the standard library, python-dotenv and ai.runtime.errors
(never on ai.config, which imports THIS module). It never changes settings, class configuration
or the process environment.

    AI_ENVIRONMENT   development (default when unset) | test | production
                     Read from the process environment only - never from a .env file,
                     because it decides which file is read.
    AI_ENV_FILE      optional ABSOLUTE path of the env file to use, in any environment.

    Selected env file:
        AI_ENV_FILE set           -> that file (must exist)
        development               -> ai/.env next to this package, if it exists
        test / production         -> none (process environment and defaults only)

The working directory never selects a file. Process environment variables always take
precedence over the file (pydantic-settings). Any other `.env` that defines AI settings
(the working directory's `.env`, or `ai/.env` when it is not selected) is reported as
ignored (`scan_ignored`): a warning in development/test, a refusal in production.

ai/config.py applies the decision (`resolve_settings_source`, `load_settings`, `get_settings`).
"""
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, Mapping, Optional, Tuple

from ai.runtime.errors import ConfigurationError

ENVIRONMENT_VARIABLE = "AI_ENVIRONMENT"
ENV_FILE_VARIABLE = "AI_ENV_FILE"
ENV_FILE_NAME = ".env"
PACKAGE_DIR = Path(__file__).resolve().parent.parent  # the ai/ package directory
UNREADABLE = "<unreadable>"


class RuntimeEnvironment(str, Enum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


@dataclass(frozen=True)
class IgnoredEnvFile:
    """An env file that defines AI settings but is NOT used. Holds key names only, never values."""
    path: Path
    keys: Tuple[str, ...]


@dataclass(frozen=True)
class EnvFileResolution:
    environment: RuntimeEnvironment
    env_file: Optional[Path]          # None: process environment and defaults only
    source: str                       # "AI_ENV_FILE" | "package" | "none"
    ignored: Tuple[IgnoredEnvFile, ...] = ()


def resolve_environment(environ: Optional[Mapping[str, str]] = None) -> RuntimeEnvironment:
    """AI_ENVIRONMENT, case-insensitive. Unset/empty means development; anything unknown is an error
    (a typo such as "prod" must not silently become development)."""
    raw = (os.environ if environ is None else environ).get(ENVIRONMENT_VARIABLE)
    value = (raw or "").strip().lower()
    if not value:
        return RuntimeEnvironment.DEVELOPMENT
    try:
        return RuntimeEnvironment(value)
    except ValueError:
        raise ConfigurationError(
            "INVALID_ENVIRONMENT",
            f"{ENVIRONMENT_VARIABLE} has an unsupported value: use development, test or production "
            "(unset means development).",
        ) from None


def ai_keys_in_file(path: Path, setting_names: Iterable[str]) -> Tuple[str, ...]:
    """Names of the given settings an env file defines. Values are parsed by python-dotenv but never returned."""
    from dotenv import dotenv_values
    try:
        keys = dotenv_values(path, encoding="utf-8").keys()
    except (OSError, UnicodeDecodeError):
        return (UNREADABLE,)
    names = {n.upper() for n in setting_names}
    return tuple(sorted({k.upper() for k in keys if k and k.upper() in names}))


def resolve_env_file(
    environment: Optional[RuntimeEnvironment] = None, environ: Optional[Mapping[str, str]] = None,
    cwd: Optional[Path] = None, package_dir: Optional[Path] = None, scan_ignored: bool = True,
    setting_names: Iterable[str] = (),
) -> EnvFileResolution:
    environ = os.environ if environ is None else environ
    environment = environment or resolve_environment(environ)
    cwd = Path.cwd() if cwd is None else Path(cwd)
    package_dir = PACKAGE_DIR if package_dir is None else Path(package_dir)

    explicit = (environ.get(ENV_FILE_VARIABLE) or "").strip()
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            raise ConfigurationError(
                "ENV_FILE_NOT_ABSOLUTE",
                f"{ENV_FILE_VARIABLE} must be an absolute path (a relative path would depend on the working directory).",
            )
        if not path.is_file():
            raise ConfigurationError("ENV_FILE_NOT_FOUND", f"{ENV_FILE_VARIABLE} is set but no file exists at that path.")
        selected, source = path.resolve(), "AI_ENV_FILE"
    elif environment is RuntimeEnvironment.DEVELOPMENT and (package_dir / ENV_FILE_NAME).is_file():
        selected, source = (package_dir / ENV_FILE_NAME).resolve(), "package"
    else:
        selected, source = None, "none"

    ignored, seen = [], {selected}
    for candidate in ((cwd / ENV_FILE_NAME, package_dir / ENV_FILE_NAME) if scan_ignored else ()):
        if not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        keys = ai_keys_in_file(resolved, setting_names)
        if keys:
            ignored.append(IgnoredEnvFile(resolved, keys))
    return EnvFileResolution(environment, selected, source, tuple(ignored))
