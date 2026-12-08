"""Configuration loading for Clip Vault."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_DB_PATH = Path.home() / ".clip_vault" / "clips.db"
DEFAULT_POLL_INTERVAL = 0.5
DEFAULT_MAX_HISTORY_ITEMS = 500
DEFAULT_SKIP_SENSITIVE_PATTERNS = True
DEFAULT_HOTKEY = "<ctrl>+<alt>+v"
DEFAULT_WEB_HOST = "127.0.0.1"
DEFAULT_WEB_PORT = 8765


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True, slots=True)
class Settings:
    """Application runtime configuration."""

    db_path: Path = DEFAULT_DB_PATH
    poll_interval: float = DEFAULT_POLL_INTERVAL
    max_history_items: int = DEFAULT_MAX_HISTORY_ITEMS
    skip_sensitive_patterns: bool = DEFAULT_SKIP_SENSITIVE_PATTERNS
    hotkey: str = DEFAULT_HOTKEY
    web_host: str = DEFAULT_WEB_HOST
    web_port: int = DEFAULT_WEB_PORT

    @classmethod
    def from_env(cls, *, load_env_file: bool = True) -> Settings:
        """Build settings from environment variables and optional `.env` file."""
        if load_env_file:
            load_dotenv(override=False)

        raw_db = os.getenv("CLIP_VAULT_DB_PATH")
        db_path = Path(raw_db).expanduser() if raw_db else DEFAULT_DB_PATH

        max_items_raw = os.getenv("CLIP_VAULT_MAX_HISTORY_ITEMS") or os.getenv("MAX_HISTORY_ITEMS")
        skip_sensitive_raw = os.getenv("CLIP_VAULT_SKIP_SENSITIVE_PATTERNS") or os.getenv(
            "SKIP_SENSITIVE_PATTERNS"
        )

        return cls(
            db_path=db_path,
            poll_interval=max(
                0.05, _parse_float(os.getenv("CLIP_VAULT_POLL_INTERVAL"), DEFAULT_POLL_INTERVAL)
            ),
            max_history_items=max(1, _parse_int(max_items_raw, DEFAULT_MAX_HISTORY_ITEMS)),
            skip_sensitive_patterns=_parse_bool(
                skip_sensitive_raw, DEFAULT_SKIP_SENSITIVE_PATTERNS
            ),
            hotkey=os.getenv("CLIP_VAULT_HOTKEY", DEFAULT_HOTKEY),
            web_host=os.getenv("CLIP_VAULT_WEB_HOST", DEFAULT_WEB_HOST),
            web_port=_parse_int(os.getenv("CLIP_VAULT_WEB_PORT"), DEFAULT_WEB_PORT),
        )
