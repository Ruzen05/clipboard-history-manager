"""Background and OS integration services for Clip Vault."""

from clip_vault.services.clipboard import (
    ClipboardBackend,
    ClipboardError,
    ClipboardUnavailableError,
    ClipboardWatcher,
    InMemoryClipboardBackend,
    SystemClipboardBackend,
    detect_content_type,
    is_sensitive_content,
    redact_sensitive_preview,
)
from clip_vault.services.hotkey import HotkeyManager, HotkeyUnavailableError

__all__ = [
    "ClipboardBackend",
    "ClipboardError",
    "ClipboardUnavailableError",
    "ClipboardWatcher",
    "HotkeyManager",
    "HotkeyUnavailableError",
    "InMemoryClipboardBackend",
    "SystemClipboardBackend",
    "detect_content_type",
    "is_sensitive_content",
    "redact_sensitive_preview",
]
