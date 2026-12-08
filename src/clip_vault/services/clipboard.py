"""Clipboard backend abstraction, content classification, redaction, and polling watcher."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import pyperclip

from clip_vault.db import hash_content
from clip_vault.models import Clip, ContentType

if TYPE_CHECKING:
    from clip_vault.db import Database


class ClipboardError(RuntimeError):
    """Base error raised for clipboard access failures."""


class ClipboardUnavailableError(ClipboardError):
    """Raised when the system clipboard cannot be accessed (e.g. headless environment)."""


@runtime_checkable
class ClipboardBackend(Protocol):
    """Protocol for pluggable clipboard read/write backends."""

    def read(self) -> str:
        """Return current text content from the clipboard."""
        ...

    def write(self, text: str) -> None:
        """Write text content into the clipboard."""
        ...


class SystemClipboardBackend:
    """System clipboard backend powered by pyperclip."""

    def read(self) -> str:
        """Read text from the OS clipboard, raising ClipboardUnavailableError on failure."""
        try:
            value = pyperclip.paste()
            return value if isinstance(value, str) else ""
        except pyperclip.PyperclipException as exc:
            raise ClipboardUnavailableError(
                "System clipboard is unavailable (headless environment or missing "
                "xclip/xsel/wl-clipboard). Use InMemoryClipboardBackend for headless runs."
            ) from exc

    def write(self, text: str) -> None:
        """Write text to the OS clipboard, raising ClipboardUnavailableError on failure."""
        try:
            pyperclip.copy(text)
        except pyperclip.PyperclipException as exc:
            raise ClipboardUnavailableError(
                "System clipboard is unavailable (headless environment or missing "
                "xclip/xsel/wl-clipboard)."
            ) from exc


class InMemoryClipboardBackend:
    """In-memory clipboard backend for deterministic headless tests."""

    def __init__(self, initial: str = "") -> None:
        self._content = initial

    def read(self) -> str:
        """Return current in-memory clipboard content."""
        return self._content

    def write(self, text: str) -> None:
        """Set in-memory clipboard content."""
        self._content = text


_URL_RE = re.compile(r"^(?:https?|ftp|wss?)://[^\s]+$", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_COMMAND_PREFIXES = (
    "$ ",
    "git ",
    "uv ",
    "pip ",
    "pip3 ",
    "python ",
    "python3 ",
    "pytest",
    "ruff ",
    "docker ",
    "docker-compose ",
    "kubectl ",
    "helm ",
    "terraform ",
    "npm ",
    "npx ",
    "yarn ",
    "pnpm ",
    "cargo ",
    "go ",
    "make",
    "curl ",
    "wget ",
    "ssh ",
    "scp ",
    "rsync ",
    "ls",
    "cd ",
    "cat ",
    "grep ",
    "rg ",
    "find ",
    "chmod ",
    "chown ",
    "sudo ",
    "systemctl ",
    "export ",
    "echo ",
    "powershell ",
    "pwsh ",
    "clip-mgr ",
)
_CODE_PATTERNS = (
    re.compile(r"^\s*(?:async\s+)?def\s+\w+\s*\(", re.MULTILINE),
    re.compile(r"^\s*class\s+\w+\s*[:(]", re.MULTILINE),
    re.compile(r"^\s*(?:from\s+\S+\s+import\s+|import\s+[\w.]+)", re.MULTILINE),
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+\w+\s*\(", re.MULTILINE),
    re.compile(r"^\s*(?:const|let|var)\s+\w+\s*=", re.MULTILINE),
    re.compile(r"=>\s*\{"),
    re.compile(r"^\s*(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE)\b", re.I | re.M),
    re.compile(r"^#!/usr/bin/(?:env\s+)?\w+", re.MULTILINE),
    re.compile(r"^\s*fn\s+\w+\s*\(", re.MULTILINE),
    re.compile(r"^\s*func\s+\w+\s*\(", re.MULTILINE),
)

SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "Private key block",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ),
    (
        "JWT token",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        "Credential assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api_key|apikey|access_token|auth_token|private_key)"
            r"\s*[:=]\s*['\"]?[^\s'\"]{8,}"
        ),
    ),
    (
        "Connection string credentials",
        re.compile(r"\b(?:postgres|postgresql|mysql|mongodb|redis)://[^:\s]+:[^@\s]+@"),
    ),
)


def detect_content_type(text: str) -> ContentType:
    """Classify clipboard text into one of the supported content types."""
    stripped = text.strip()
    if not stripped:
        return "text"

    # 1. JSON object or array
    if (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, (dict, list)):
                return "json"
        except (json.JSONDecodeError, ValueError):
            pass

    is_single_line = "\n" not in stripped and "\r" not in stripped

    # 2. URL
    if is_single_line and _URL_RE.match(stripped):
        return "url"

    # 3. Email
    if is_single_line and _EMAIL_RE.match(stripped):
        return "email"

    # 4. Shell command
    lowered = stripped.lower()
    if any(lowered.startswith(prefix) for prefix in _COMMAND_PREFIXES) and (
        is_single_line or "\\\n" in stripped
    ):
        return "command"

    # 5. Source code / SQL / scripts
    if any(pattern.search(stripped) for pattern in _CODE_PATTERNS):
        return "code"

    if "\n" in stripped and (
        ("{" in stripped and "}" in stripped and ";" in stripped)
        or (stripped.count("    ") >= 2 and ":" in stripped)
    ):
        return "code"

    return "text"


def is_sensitive_content(text: str) -> bool:
    """Return True if text matches known secret, token, key, or credential patterns."""
    return any(pattern.search(text) for _, pattern in SENSITIVE_PATTERNS)


def redact_sensitive_preview(text: str) -> str:
    """Return a redacted preview string masking any matched secret patterns."""
    masked = text
    for label, pattern in SENSITIVE_PATTERNS:
        masked = pattern.sub(f"[REDACTED:{label}]", masked)
    return masked


class ClipboardWatcher:
    """Polls a ClipboardBackend, deduplicates consecutive copies, and persists clips."""

    def __init__(
        self,
        db: Database,
        backend: ClipboardBackend,
        *,
        poll_interval: float = 0.5,
        max_history_items: int = 500,
        skip_sensitive: bool = True,
        on_capture: Callable[[Clip, bool], None] | None = None,
        on_skip_sensitive: Callable[[str], None] | None = None,
    ) -> None:
        self.db = db
        self.backend = backend
        self.poll_interval = poll_interval
        self.max_history_items = max_history_items
        self.skip_sensitive = skip_sensitive
        self.on_capture = on_capture
        self.on_skip_sensitive = on_skip_sensitive
        self._last_seen_hash: str | None = None

    async def poll_once(self) -> Clip | None:
        """Read clipboard once, skip empty/duplicate/sensitive content, and store clip."""
        raw = self.backend.read()
        if not raw or not raw.strip():
            return None

        digest = hash_content(raw)
        if digest == self._last_seen_hash:
            return None
        self._last_seen_hash = digest

        if self.skip_sensitive and is_sensitive_content(raw):
            if self.on_skip_sensitive is not None:
                self.on_skip_sensitive(redact_sensitive_preview(raw))
            return None

        clip, created = await self.db.add_clip(
            raw,
            max_history_items=self.max_history_items,
        )
        if self.on_capture is not None:
            self.on_capture(clip, created)
        return clip

    async def run(self, stop_event: asyncio.Event | None = None) -> None:
        """Continuously poll the clipboard until `stop_event` is set or cancelled."""
        while stop_event is None or not stop_event.is_set():
            await self.poll_once()
            if stop_event is not None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=self.poll_interval)
                except TimeoutError:
                    continue
            else:
                await asyncio.sleep(self.poll_interval)
