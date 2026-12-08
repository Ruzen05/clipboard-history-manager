"""Tests for async SQLite storage, FTS5 search, classification, and pruning."""

from __future__ import annotations

from pathlib import Path

import pytest

from clip_vault.db import Database
from clip_vault.services.clipboard import detect_content_type


@pytest.mark.parametrize(
    ("sample", "expected"),
    [
        ("https://docs.python.org/3/library/sqlite3.html", "url"),
        ("alice.dev@example.com", "email"),
        ('{"service": "clip_vault", "ok": true}', "json"),
        ("git commit -m 'feat: add fts5'", "command"),
        ("def greet(name: str) -> str:\n    return f'Hello, {name}'", "code"),
        ("Remember to buy coffee beans tomorrow morning.", "text"),
    ],
)
def test_detect_content_type(sample: str, expected: str) -> None:
    assert detect_content_type(sample) == expected


async def test_migrations_and_sqlite_pragmas(tmp_path: Path) -> None:
    db_file = tmp_path / "vault.db"
    async with Database(db_file) as db:
        cursor = await db.connection.execute("PRAGMA journal_mode;")
        journal_row = await cursor.fetchone()
        assert journal_row is not None
        assert str(journal_row[0]).lower() == "wal"

        cursor = await db.connection.execute("PRAGMA foreign_keys;")
        fk_row = await cursor.fetchone()
        assert fk_row is not None
        assert int(fk_row[0]) == 1

        cursor = await db.connection.execute("SELECT version FROM schema_migrations;")
        versions = [row["version"] for row in await cursor.fetchall()]
        assert "001_initial" in versions


async def test_fts5_search_and_trigger_sync(tmp_path: Path) -> None:
    async with Database(tmp_path / "fts.db") as db:
        c1, _ = await db.add_clip(
            "kubectl rollout restart deployment/api-gateway",
            alias="restart-gw",
            tags=["k8s", "ops"],
        )
        c2, _ = await db.add_clip(
            "https://fastapi.tiangolo.com/advanced/async-sql/",
            tags=["docs"],
        )

        # Match by content token
        by_content = await db.search_clips("rollout")
        assert [c.id for c in by_content] == [c1.id]

        # Match by alias
        by_alias = await db.search_clips("restart")
        assert [c.id for c in by_alias] == [c1.id]

        # Match URL with punctuation safely
        by_url = await db.search_clips("https://fastapi.tiangolo.com")
        assert [c.id for c in by_url] == [c2.id]

        # Pin updates alias via trigger (clips_au)
        await db.pin_clip(c2.id, alias="fastapi-async")
        by_new_alias = await db.search_clips("fastapi-async")
        assert [c.id for c in by_new_alias] == [c2.id]

        # Delete removes from FTS index via trigger (clips_ad)
        assert await db.delete_clip(c1.id) is True
        assert await db.search_clips("rollout") == []


async def test_deduplication_bumps_copy_count(tmp_path: Path) -> None:
    async with Database(tmp_path / "dedup.db") as db:
        first, created1 = await db.add_clip("uv run pytest -v")
        second, created2 = await db.add_clip("uv run pytest -v")

        assert created1 is True
        assert created2 is False
        assert first.id == second.id
        assert second.copy_count == 2


async def test_max_history_pruning_never_deletes_pinned(tmp_path: Path) -> None:
    async with Database(tmp_path / "prune.db") as db:
        pinned_a, _ = await db.add_clip("pinned snippet alpha", is_pinned=True, alias="alpha")
        pinned_b, _ = await db.add_clip("pinned snippet beta", is_pinned=True, alias="beta")

        unpinned_ids: list[int] = []
        for idx in range(5):
            clip, _ = await db.add_clip(f"ephemeral entry {idx}", max_history_items=4)
            unpinned_ids.append(clip.id)

        remaining = await db.list_clips(limit=50)
        remaining_ids = {c.id for c in remaining}

        # Both pinned snippets must remain untouched
        assert pinned_a.id in remaining_ids
        assert pinned_b.id in remaining_ids
        # Total kept respects max_history_items=4 (2 pinned + 2 newest unpinned)
        assert len(remaining) == 4
        assert unpinned_ids[-1] in remaining_ids
        assert unpinned_ids[-2] in remaining_ids
        assert unpinned_ids[0] not in remaining_ids

        # Even if pinned count alone exceeds max_history_items, pinned clips are NEVER pruned
        pinned_c, _ = await db.add_clip(
            "pinned snippet gamma",
            is_pinned=True,
            max_history_items=2,
        )
        pinned_remaining = await db.list_clips(pinned_only=True, limit=50)
        assert {c.id for c in pinned_remaining} == {pinned_a.id, pinned_b.id, pinned_c.id}
