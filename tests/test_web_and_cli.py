"""Tests for the FastAPI web UI/API and Typer CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from clip_vault.cli import app as cli_app
from clip_vault.config import Settings
from clip_vault.services.clipboard import InMemoryClipboardBackend
from clip_vault.web import create_app


def test_web_ui_and_api_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "web.db"
    backend = InMemoryClipboardBackend()
    fastapi_app = create_app(
        settings=Settings(db_path=db_path, max_history_items=100),
        clipboard_backend=backend,
    )

    with TestClient(fastapi_app) as client:
        # Dark-mode UI root
        home = client.get("/")
        assert home.status_code == 200
        assert "Clip Vault" in home.text
        assert "Pinned Snippets" in home.text

        # Health endpoint
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # Create clips
        r1 = client.post(
            "/api/clips",
            json={
                "content": "uv run pytest -v",
                "is_pinned": False,
                "tags": ["test"],
            },
        )
        assert r1.status_code == 201
        clip1 = r1.json()["clip"]
        assert clip1["content_type"] == "command"

        r2 = client.post(
            "/api/clips",
            json={
                "content": "https://github.com/Ruzen05",
                "is_pinned": True,
                "alias": "gh-profile",
            },
        )
        assert r2.status_code == 201
        clip2 = r2.json()["clip"]
        assert clip2["is_pinned"] is True
        assert clip2["content_type"] == "url"

        # List all & pinned filter
        all_resp = client.get("/api/clips")
        assert all_resp.status_code == 200
        assert all_resp.json()["total"] == 2

        pinned_resp = client.get("/api/clips", params={"pinned": "true"})
        assert pinned_resp.status_code == 200
        assert [c["id"] for c in pinned_resp.json()["items"]] == [clip2["id"]]

        # FTS5 query search
        search_resp = client.get("/api/clips", params={"q": "pytest"})
        assert search_resp.status_code == 200
        assert [c["id"] for c in search_resp.json()["items"]] == [clip1["id"]]

        # Pin clip 1
        pin_resp = client.post(
            f"/api/clips/{clip1['id']}/pin",
            json={"pinned": True, "alias": "run-tests"},
        )
        assert pin_resp.status_code == 200
        assert pin_resp.json()["clip"]["is_pinned"] is True
        assert pin_resp.json()["clip"]["alias"] == "run-tests"

        # Copy clip 1 to InMemoryClipboardBackend
        copy_resp = client.post(f"/api/clips/{clip1['id']}/copy")
        assert copy_resp.status_code == 200
        assert copy_resp.json()["copied_to_system"] is True
        assert copy_resp.json()["clip"]["copy_count"] == 2
        assert backend.read() == "uv run pytest -v"

        # Delete clip 1
        del_resp = client.delete(f"/api/clips/{clip1['id']}")
        assert del_resp.status_code == 200
        assert del_resp.json() == {"deleted": True, "id": clip1["id"]}

        # Missing ID returns 404
        assert client.delete(f"/api/clips/{clip1['id']}").status_code == 404
        assert client.post("/api/clips/99999/pin").status_code == 404
        assert client.post("/api/clips/99999/copy").status_code == 404


def test_cli_commands_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("CLIP_VAULT_DB_PATH", str(db_path))
    monkeypatch.setenv("COLUMNS", "140")
    runner = CliRunner()

    # Help output
    help_res = runner.invoke(cli_app, ["--help"])
    assert help_res.exit_code == 0
    assert "watch" in help_res.stdout
    assert "serve" in help_res.stdout

    # Add unpinned and pinned clips
    add1 = runner.invoke(cli_app, ["add", "docker compose up -d", "--tags", "docker,local"])
    assert add1.exit_code == 0
    assert "Added clip #1" in add1.stdout

    add2 = runner.invoke(
        cli_app,
        ["add", "https://sqlite.org/fts5.html", "--pin", "--alias", "fts5-docs"],
    )
    assert add2.exit_code == 0
    assert "Added clip #2" in add2.stdout
    assert "pinned" in add2.stdout

    # List & list --pinned
    list_all = runner.invoke(cli_app, ["list"])
    assert list_all.exit_code == 0
    assert "docker compose up -d" in list_all.stdout
    assert "fts5-docs" in list_all.stdout

    list_pinned = runner.invoke(cli_app, ["list", "--pinned"])
    assert list_pinned.exit_code == 0
    assert "fts5-docs" in list_pinned.stdout
    assert "docker compose up -d" not in list_pinned.stdout

    # Search
    search_res = runner.invoke(cli_app, ["search", "docker"])
    assert search_res.exit_code == 0
    assert "docker compose up -d" in search_res.stdout

    # Pin & unpin
    pin_res = runner.invoke(cli_app, ["pin", "1", "--alias", "compose-up"])
    assert pin_res.exit_code == 0
    assert "Pinned clip #1" in pin_res.stdout

    unpin_res = runner.invoke(cli_app, ["unpin", "1"])
    assert unpin_res.exit_code == 0
    assert "Unpinned clip #1" in unpin_res.stdout

    # Delete & missing ID error handling
    del_res = runner.invoke(cli_app, ["delete", "1"])
    assert del_res.exit_code == 0
    assert "Deleted clip #1" in del_res.stdout

    missing_res = runner.invoke(cli_app, ["delete", "999"])
    assert missing_res.exit_code == 1
    assert "not found" in missing_res.stdout
