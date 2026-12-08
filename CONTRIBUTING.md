# Contributing to Clip Vault

Thank you for your interest in contributing to **Clip Vault**!

## Development Setup

1. Clone the repository and enter the directory:
   ```bash
   git clone https://github.com/Ruzen05/clipboard-history-manager.git
   cd clipboard-history-manager
   ```

2. Install dependencies (including dev tools) with [uv](https://docs.astral.sh/uv/):
   ```bash
   uv sync --python 3.12
   ```

   If you also want to test global hotkey support locally (requires a GUI session):
   ```bash
   uv sync --extra hotkey
   ```

## Code Quality & Testing

Before opening a pull request, verify linting, formatting, and the full test suite:

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest -v
```

### Headless Testing Guidelines

- All tests must run cleanly in headless CI environments (no X11/Wayland display).
- Use `InMemoryClipboardBackend` for clipboard polling and API copy tests instead of touching the host OS clipboard.
- Never assume `pynput` or a display server is available during automated tests.

## Pull Request Process

1. Create a feature branch from `main`.
2. Add or update tests covering your changes.
3. Keep commits clear and focused (e.g., `feat: ...`, `fix: ...`, `docs: ...`).
4. Ensure all CI checks pass on Python 3.11 and 3.12.
