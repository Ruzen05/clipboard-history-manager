# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-08

### Added
- Async SQLite storage (`WAL`, `foreign_keys=ON`, `schema_migrations`, serialized write lock) with `FTS5` full-text search kept in sync via triggers.
- Automatic content-type classification (`url`, `code`, `json`, `email`, `command`, `text`).
- Pluggable `ClipboardBackend` protocol with `SystemClipboardBackend` and `InMemoryClipboardBackend`.
- `ClipboardWatcher` polling service with consecutive deduplication, sensitive-pattern redaction filter, and `MAX_HISTORY_ITEMS` pruning that never deletes pinned snippets.
- `HotkeyManager` with lazy `pynput` import and graceful `HotkeyUnavailableError` fallback on headless environments.
- Typer + Rich CLI (`watch`, `add`, `search`, `list`, `pin`, `unpin`, `copy`, `delete`, `serve`) and `python -m clip_vault`.
- FastAPI dark-mode Clipboard History & Pinned Snippets web UI and REST API (`/`, `/api/clips`, `/health`).
- GitHub Actions CI workflow (Python 3.11 and 3.12) and Dockerfile.
