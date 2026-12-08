"""Tests for ClipboardWatcher, InMemoryClipboardBackend, redaction, and HotkeyManager."""

from __future__ import annotations

import builtins
import sys
from pathlib import Path
from typing import Any

import pytest

from clip_vault.db import Database
from clip_vault.services.clipboard import (
    ClipboardWatcher,
    InMemoryClipboardBackend,
    is_sensitive_content,
    redact_sensitive_preview,
)
from clip_vault.services.hotkey import HotkeyManager, HotkeyUnavailableError


async def test_watcher_poll_capture_and_consecutive_dedup(tmp_path: Path) -> None:
    backend = InMemoryClipboardBackend()
    async with Database(tmp_path / "watch.db") as db:
        watcher = ClipboardWatcher(db, backend, max_history_items=50, skip_sensitive=True)

        # Empty clipboard produces nothing
        assert await watcher.poll_once() is None

        # First copy is captured
        backend.write("echo hello clip vault")
        first = await watcher.poll_once()
        assert first is not None
        assert first.content == "echo hello clip vault"
        assert first.content_type == "command"
        assert first.copy_count == 1

        # Unchanged clipboard on subsequent polls is deduplicated without hitting DB
        assert await watcher.poll_once() is None
        stored = await db.get_clip(first.id)
        assert stored is not None
        assert stored.copy_count == 1

        # Copy something else, then copy original again -> copy_count bumps to 2
        backend.write("https://example.org/docs")
        second = await watcher.poll_once()
        assert second is not None
        assert second.content_type == "url"

        backend.write("echo hello clip vault")
        re_copied = await watcher.poll_once()
        assert re_copied is not None
        assert re_copied.id == first.id
        assert re_copied.copy_count == 2


@pytest.mark.parametrize(
    "secret_sample",
    [
        "sk-proj-1234567890abcdefghijklmnop",
        "AKIAIOSFODNN7EXAMPLE",
        "ghp_1234567890abcdefghijklmnopqrstuv",
        "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA...\n-----END OPENSSH PRIVATE KEY-----",
        "postgresql://admin:supersecretpass@db.internal:5432/prod",
        "API_KEY=super_secret_token_value_999",
    ],
)
def test_sensitive_pattern_detection_and_redaction(secret_sample: str) -> None:
    assert is_sensitive_content(secret_sample) is True
    redacted = redact_sensitive_preview(secret_sample)
    assert "[REDACTED:" in redacted


async def test_watcher_skips_sensitive_when_enabled(tmp_path: Path) -> None:
    backend = InMemoryClipboardBackend()
    skipped_previews: list[str] = []

    async with Database(tmp_path / "sensitive.db") as db:
        watcher = ClipboardWatcher(
            db,
            backend,
            skip_sensitive=True,
            on_skip_sensitive=skipped_previews.append,
        )
        backend.write("ghp_1234567890abcdefghijklmnopqrstuv")
        assert await watcher.poll_once() is None
        assert len(skipped_previews) == 1
        assert "[REDACTED:" in skipped_previews[0]
        assert await db.list_clips() == []

        # Explicitly disabling skip_sensitive allows capture
        watcher_permissive = ClipboardWatcher(db, backend, skip_sensitive=False)
        captured = await watcher_permissive.poll_once()
        assert captured is not None


async def test_watcher_enforces_max_history_preserving_pinned(tmp_path: Path) -> None:
    backend = InMemoryClipboardBackend()
    async with Database(tmp_path / "watch_prune.db") as db:
        pinned, _ = await db.add_clip("keep me pinned", is_pinned=True)
        watcher = ClipboardWatcher(db, backend, max_history_items=3)

        for i in range(5):
            backend.write(f"clipboard item #{i}")
            await watcher.poll_once()

        clips = await db.list_clips(limit=20)
        assert len(clips) == 3
        assert any(c.id == pinned.id for c in clips)


def test_hotkey_manager_graceful_fallback_on_headless_linux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    manager = HotkeyManager()
    with pytest.raises(HotkeyUnavailableError, match="DISPLAY"):
        manager.start()
    assert manager.is_running is False


def test_hotkey_manager_graceful_fallback_when_pynput_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    real_import = builtins.__import__

    def _fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("pynput"):
            raise ImportError("No module named 'pynput'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fake_import)

    manager = HotkeyManager()
    with pytest.raises(HotkeyUnavailableError, match="pynput"):
        manager.start()
    assert manager.is_running is False
