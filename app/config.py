"""Application configuration, read from environment variables.

No credentials are hardcoded here: Docker Compose injects them from the
``.env`` file, which is excluded from version control.
"""
import os


def _env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    # Database connection (the host "db" is the Compose service name).
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = _env_int("DB_PORT", 3306)
    DB_NAME = os.getenv("DB_NAME", "")
    DB_USER = os.getenv("DB_USER", "")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_CONNECT_TIMEOUT = _env_int("DB_CONNECT_TIMEOUT", 5)

    # Debug mode is OFF unless explicitly enabled. Never enable it on a
    # network-reachable server: the debugger allows arbitrary code execution.
    DEBUG = _env_bool("FLASK_DEBUG", False)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

    # Reject request bodies larger than 64 KB.
    MAX_CONTENT_LENGTH = 64 * 1024
