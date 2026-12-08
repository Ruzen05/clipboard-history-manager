"""Global hotkey management with lazy pynput import and headless fallback."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import Any


class HotkeyUnavailableError(RuntimeError):
    """Raised when global hotkeys cannot be registered (missing pynput or GUI display)."""


class HotkeyManager:
    """Registers a global hotkey via pynput when a GUI display and package are available."""

    DEFAULT_HOTKEY = "<ctrl>+<alt>+v"

    def __init__(
        self,
        hotkey: str = DEFAULT_HOTKEY,
        callback: Callable[[], None] | None = None,
    ) -> None:
        self.hotkey = hotkey
        self.callback = callback or (lambda: None)
        self._listener: Any | None = None

    @property
    def is_running(self) -> bool:
        """Return True when the underlying global hotkey listener is active."""
        return self._listener is not None

    def _ensure_display_available(self) -> None:
        if sys.platform.startswith("linux") and not (
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        ):
            raise HotkeyUnavailableError(
                "No X11/Wayland display detected (DISPLAY and WAYLAND_DISPLAY are unset). "
                "Global hotkeys are disabled in headless environments."
            )

    def start(self) -> None:
        """Lazy-import pynput and start listening for the configured global hotkey."""
        if self._listener is not None:
            return

        self._ensure_display_available()

        try:
            from pynput.keyboard import GlobalHotKeys
        except ImportError as exc:
            raise HotkeyUnavailableError(
                "Optional dependency 'pynput' is not installed. "
                "Install with: uv sync --extra hotkey"
            ) from exc
        except Exception as exc:
            raise HotkeyUnavailableError(
                f"Failed to initialize pynput hotkey backend: {exc}"
            ) from exc

        try:
            listener = GlobalHotKeys({self.hotkey: self.callback})
            listener.start()
        except Exception as exc:
            raise HotkeyUnavailableError(
                f"Could not register global hotkey '{self.hotkey}': {exc}"
            ) from exc

        self._listener = listener

    def stop(self) -> None:
        """Stop the global hotkey listener if running."""
        if self._listener is not None:
            try:
                self._listener.stop()
            finally:
                self._listener = None

    def __enter__(self) -> HotkeyManager:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()
