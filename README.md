# Clip Vault (`clip-mgr`)

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A production-grade, local-first clipboard history manager and pinned snippet vault powered by **async SQLite (`WAL` + `FTS5`)**, **Typer + Rich CLI**, and a **dark-mode FastAPI web UI**.

---

## Architecture

```mermaid
flowchart LR
    W["Clipboard Watcher + Hotkey"] --> C["Content Classifier & Secret Filter"]
    C --> D["SQLite FTS5 + Pinned Snippets"]
    D --> UI["CLI (clip-mgr) & Web UI (FastAPI)"]
```

### Key Capabilities

- **Async SQLite Storage (`WAL` + `FTS5`)**: Serialized write lock, `foreign_keys=ON`, versioned SQL migrations (`schema_migrations`), and automatic `FTS5` virtual table synchronization via SQLite triggers (`clips_ai`, `clips_ad`, `clips_au`).
- **Smart Content Classification**: Automatically tags clips as `url`, `code`, `json`, `email`, `command`, or `text`.
- **Sensitive Pattern Protection**: Optionally skips API keys, AWS keys, GitHub PATs, JWTs, private key blocks, and database credentials (`CLIP_VAULT_SKIP_SENSITIVE_PATTERNS=true`).
- **Pinned Snippets Never Pruned**: `MAX_HISTORY_ITEMS` automatically prunes the oldest unpinned entries while guaranteeing pinned snippets are **never** deleted.
- **Pluggable Clipboard Backends**: `SystemClipboardBackend` (via `pyperclip`) for desktop usage and `InMemoryClipboardBackend` for deterministic headless CI tests.
- **Graceful Hotkey Fallback**: `HotkeyManager` lazy-imports `pynput.keyboard.GlobalHotKeys` (`<ctrl>+<alt>+v`) and raises `HotkeyUnavailableError` cleanly when `pynput` or a GUI display is absent.
- **Dark-Mode Web UI + REST API**: Instant FTS5 search, type filters, snippet pinning, one-click copy, and health telemetry.

---

## Installation

### Core Installation (CLI + Web UI + Watcher)

```bash
uv sync --python 3.12
```

### Optional Global Hotkey Support

Global hotkeys require `pynput` and an active desktop session (Windows, macOS, or Linux X11):

```bash
uv sync --extra hotkey
```

> **Linux Notes**:
> - For system clipboard access on Linux, install `xclip`, `xsel`, or `wl-clipboard`.
> - In headless environments (such as SSH sessions or CI containers without `DISPLAY` / `WAYLAND_DISPLAY`), `HotkeyManager` gracefully disables global hotkeys without crashing `clip-mgr watch`.

---

## Configuration

Copy `.env.example` to `.env` or export environment variables directly:

| Variable | Default | Description |
| --- | --- | --- |
| `CLIP_VAULT_DB_PATH` | `~/.clip_vault/clips.db` | SQLite database file path |
| `CLIP_VAULT_POLL_INTERVAL` | `0.5` | Clipboard polling interval (seconds) |
| `CLIP_VAULT_MAX_HISTORY_ITEMS` | `500` | Max retained clips (pinned clips excluded from pruning) |
| `CLIP_VAULT_SKIP_SENSITIVE_PATTERNS` | `true` | Skip secrets, tokens, and private keys |
| `CLIP_VAULT_HOTKEY` | `<ctrl>+<alt>+v` | Global hotkey combination |
| `CLIP_VAULT_WEB_HOST` | `127.0.0.1` | FastAPI bind host |
| `CLIP_VAULT_WEB_PORT` | `8765` | FastAPI bind port |

---

## CLI Usage

Invoke via `clip-mgr` or `python -m clip_vault`:

```bash
# Start clipboard watcher + optional global hotkey
uv run clip-mgr watch --poll 0.5 --hotkey "<ctrl>+<alt>+v"

# Save a snippet manually (optionally pin + alias + tags)
uv run clip-mgr add "kubectl get pods -A" --pin --alias k8s-pods --tags "k8s,ops"

# Full-text search using SQLite FTS5
uv run clip-mgr search "kubectl"

# List recent history or only pinned snippets
uv run clip-mgr list
uv run clip-mgr list --pinned

# Pin / unpin an existing clip
uv run clip-mgr pin 1 --alias deploy-cmd
uv run clip-mgr unpin 1

# Copy a clip back to the system clipboard
uv run clip-mgr copy 2

# Delete a clip
uv run clip-mgr delete 1

# Launch the dark-mode FastAPI web UI
uv run clip-mgr serve --host 127.0.0.1 --port 8765
```

---

## Web UI & REST API

Start the server with `uv run clip-mgr serve` and open `http://127.0.0.1:8765`.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Dark-mode Clipboard History & Pinned Snippets UI |
| `GET` | `/api/clips?q=...&pinned=...&content_type=...` | List or FTS5-search clips |
| `POST` | `/api/clips` | Create or save a new clip/snippet |
| `POST` | `/api/clips/{id}/pin` | Pin/unpin a clip and optionally set an alias |
| `POST` | `/api/clips/{id}/copy` | Increment `copy_count` and write to clipboard |
| `DELETE` | `/api/clips/{id}` | Delete a clip by ID |
| `GET` | `/health` | Health status and clip counts |

---

## Docker

Build and run the headless web UI & API container with persistent SQLite storage:

```bash
docker build -t clip-vault .
docker run --rm -p 8765:8765 -v clip_vault_data:/data clip-vault
```

---

## Development & CI

```bash
uv sync --python 3.12
uv run ruff format --check .
uv run ruff check .
uv run pytest -v
```

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff lint, Ruff format checks, the full headless `pytest` suite, and `clip-mgr --help` across Python `3.11` and `3.12`.

---

## License

MIT License — Copyright (c) 2026 [Ruzen05](LICENSE).
