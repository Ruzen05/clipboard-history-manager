"""Async SQLite repository with FTS5 full-text search and serialized writes."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from clip_vault.models import CONTENT_TYPES, Clip, ContentType

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_TOKEN_RE = re.compile(r"[0-9A-Za-z_]+")


def hash_content(content: str) -> str:
    """Compute a deterministic SHA-256 hex digest for clipboard content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _build_fts_query(raw_query: str) -> str | None:
    """Convert user search text into a safe FTS5 MATCH expression."""
    tokens = _TOKEN_RE.findall(raw_query)
    if not tokens:
        return None
    return " ".join(f'"{token}"*' for token in tokens)


class Database:
    """Async SQLite database wrapper for Clip Vault."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path) if str(db_path) != ":memory:" else Path(":memory:")
        self._raw_path = str(db_path)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    @property
    def connection(self) -> aiosqlite.Connection:
        """Return active SQLite connection or raise if not connected."""
        if self._conn is None:
            raise RuntimeError("Database is not connected. Call await db.connect() first.")
        return self._conn

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.close()

    async def connect(self) -> None:
        """Open connection, configure pragmas, and apply pending SQL migrations."""
        if self._conn is not None:
            return

        if self._raw_path != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = await aiosqlite.connect(self._raw_path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.execute("PRAGMA foreign_keys = ON;")
        await conn.execute("PRAGMA busy_timeout = 5000;")
        self._conn = conn
        await self._apply_migrations()

    async def close(self) -> None:
        """Close the active SQLite connection."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def _apply_migrations(self) -> None:
        async with self._write_lock:
            conn = self.connection
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );
                """
            )
            await conn.commit()

            cursor = await conn.execute("SELECT version FROM schema_migrations;")
            applied = {row["version"] for row in await cursor.fetchall()}

            migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
            for path in migration_files:
                version = path.stem
                if version in applied:
                    continue
                sql = path.read_text(encoding="utf-8")
                await conn.executescript(sql)
                await conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?);",
                    (version,),
                )
                await conn.commit()

    async def add_clip(
        self,
        content: str,
        *,
        content_type: ContentType | None = None,
        is_pinned: bool = False,
        alias: str | None = None,
        tags: list[str] | None = None,
        max_history_items: int | None = None,
    ) -> tuple[Clip, bool]:
        """Insert a new clip or bump an existing clip matching content_hash.

        Returns `(clip, created)` where `created` is True when a new row was inserted.
        """
        if not content:
            raise ValueError("Clip content cannot be empty.")

        if content_type is None:
            from clip_vault.services.clipboard import detect_content_type

            resolved_type = detect_content_type(content)
        else:
            if content_type not in CONTENT_TYPES:
                raise ValueError(f"Unsupported content_type: {content_type!r}")
            resolved_type = content_type

        digest = hash_content(content)
        now = _utc_now_iso()
        normalized_alias = alias.strip() if alias and alias.strip() else None
        normalized_tags = [t.strip() for t in (tags or []) if t.strip()]

        async with self._write_lock:
            conn = self.connection
            cursor = await conn.execute(
                "SELECT * FROM clips WHERE content_hash = ?;",
                (digest,),
            )
            existing = await cursor.fetchone()

            if existing is not None:
                new_pinned = 1 if (is_pinned or bool(existing["is_pinned"])) else 0
                new_alias = normalized_alias if normalized_alias is not None else existing["alias"]
                if tags is not None:
                    merged_tags = sorted(
                        set(json.loads(existing["tags_json"] or "[]")) | set(normalized_tags)
                    )
                    tags_json = json.dumps(merged_tags)
                else:
                    tags_json = existing["tags_json"]

                await conn.execute(
                    """
                    UPDATE clips
                    SET copy_count = copy_count + 1,
                        last_copied_at = ?,
                        is_pinned = ?,
                        alias = ?,
                        tags_json = ?
                    WHERE id = ?;
                    """,
                    (now, new_pinned, new_alias, tags_json, existing["id"]),
                )
                await conn.commit()
                updated = await self._fetch_by_id(int(existing["id"]))
                assert updated is not None
                return updated, False

            tags_json = json.dumps(normalized_tags)
            cursor = await conn.execute(
                """
                INSERT INTO clips (
                    content_hash,
                    content,
                    content_type,
                    is_pinned,
                    alias,
                    tags_json,
                    copy_count,
                    created_at,
                    last_copied_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?);
                """,
                (
                    digest,
                    content,
                    resolved_type,
                    1 if is_pinned else 0,
                    normalized_alias,
                    tags_json,
                    now,
                    now,
                ),
            )
            clip_id = cursor.lastrowid
            assert clip_id is not None

            if max_history_items is not None:
                await self._prune_unpinned_locked(max_history_items)

            await conn.commit()
            created_clip = await self._fetch_by_id(int(clip_id))
            assert created_clip is not None
            return created_clip, True

    async def _fetch_by_id(self, clip_id: int) -> Clip | None:
        cursor = await self.connection.execute(
            "SELECT * FROM clips WHERE id = ?;",
            (clip_id,),
        )
        row = await cursor.fetchone()
        return Clip.from_row(row) if row is not None else None

    async def get_clip(self, clip_id: int) -> Clip | None:
        """Fetch a single clip by its primary key ID."""
        return await self._fetch_by_id(clip_id)

    async def get_by_hash(self, content_hash: str) -> Clip | None:
        """Fetch a single clip by its SHA-256 content hash."""
        cursor = await self.connection.execute(
            "SELECT * FROM clips WHERE content_hash = ?;",
            (content_hash,),
        )
        row = await cursor.fetchone()
        return Clip.from_row(row) if row is not None else None

    async def list_clips(
        self,
        *,
        pinned_only: bool = False,
        content_type: ContentType | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Clip]:
        """List clips ordered with pinned items first, then most recently copied."""
        clauses: list[str] = []
        params: list[object] = []

        if pinned_only:
            clauses.append("is_pinned = 1")
        if content_type is not None:
            clauses.append("content_type = ?")
            params.append(content_type)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM clips
            {where_sql}
            ORDER BY is_pinned DESC, last_copied_at DESC, id DESC
            LIMIT ? OFFSET ?;
        """
        params.extend([limit, offset])
        cursor = await self.connection.execute(sql, tuple(params))
        rows = await cursor.fetchall()
        return [Clip.from_row(row) for row in rows]

    async def search_clips(
        self,
        query: str,
        *,
        pinned_only: bool = False,
        content_type: ContentType | None = None,
        limit: int = 50,
    ) -> list[Clip]:
        """Search clips using the SQLite FTS5 index (with safe LIKE fallback)."""
        cleaned = query.strip()
        if not cleaned:
            return await self.list_clips(
                pinned_only=pinned_only,
                content_type=content_type,
                limit=limit,
            )

        fts_expr = _build_fts_query(cleaned)
        extra_clauses: list[str] = []
        params: list[object] = []

        if pinned_only:
            extra_clauses.append("c.is_pinned = 1")
        if content_type is not None:
            extra_clauses.append("c.content_type = ?")
            params.append(content_type)

        if fts_expr is not None:
            where_parts = ["clips_fts MATCH ?", *extra_clauses]
            sql = f"""
                SELECT c.*
                FROM clips_fts
                JOIN clips c ON c.id = clips_fts.rowid
                WHERE {" AND ".join(where_parts)}
                ORDER BY c.is_pinned DESC, bm25(clips_fts) ASC, c.last_copied_at DESC, c.id DESC
                LIMIT ?;
            """
            cursor = await self.connection.execute(sql, (fts_expr, *params, limit))
        else:
            like_pattern = f"%{cleaned}%"
            where_parts = [
                "(c.content LIKE ? OR COALESCE(c.alias, '') LIKE ? OR c.tags_json LIKE ?)",
                *extra_clauses,
            ]
            sql = f"""
                SELECT c.*
                FROM clips c
                WHERE {" AND ".join(where_parts)}
                ORDER BY c.is_pinned DESC, c.last_copied_at DESC, c.id DESC
                LIMIT ?;
            """
            cursor = await self.connection.execute(
                sql,
                (like_pattern, like_pattern, like_pattern, *params, limit),
            )

        rows = await cursor.fetchall()
        return [Clip.from_row(row) for row in rows]

    async def pin_clip(self, clip_id: int, *, alias: str | None = None) -> Clip | None:
        """Mark a clip as pinned and optionally assign or update its alias."""
        async with self._write_lock:
            existing = await self._fetch_by_id(clip_id)
            if existing is None:
                return None

            resolved_alias = (
                alias.strip() if alias is not None and alias.strip() else existing.alias
            )
            await self.connection.execute(
                "UPDATE clips SET is_pinned = 1, alias = ? WHERE id = ?;",
                (resolved_alias, clip_id),
            )
            await self.connection.commit()
            return await self._fetch_by_id(clip_id)

    async def unpin_clip(self, clip_id: int) -> Clip | None:
        """Unpin a clip by ID."""
        async with self._write_lock:
            existing = await self._fetch_by_id(clip_id)
            if existing is None:
                return None

            await self.connection.execute(
                "UPDATE clips SET is_pinned = 0 WHERE id = ?;",
                (clip_id,),
            )
            await self.connection.commit()
            return await self._fetch_by_id(clip_id)

    async def record_copy(self, clip_id: int) -> Clip | None:
        """Increment copy_count and refresh last_copied_at for a clip."""
        now = _utc_now_iso()
        async with self._write_lock:
            existing = await self._fetch_by_id(clip_id)
            if existing is None:
                return None

            await self.connection.execute(
                """
                UPDATE clips
                SET copy_count = copy_count + 1,
                    last_copied_at = ?
                WHERE id = ?;
                """,
                (now, clip_id),
            )
            await self.connection.commit()
            return await self._fetch_by_id(clip_id)

    async def delete_clip(self, clip_id: int) -> bool:
        """Delete a clip by ID. Returns True if a row was removed."""
        async with self._write_lock:
            cursor = await self.connection.execute(
                "DELETE FROM clips WHERE id = ?;",
                (clip_id,),
            )
            await self.connection.commit()
            return cursor.rowcount > 0

    async def prune_unpinned(self, max_items: int) -> int:
        """Prune oldest unpinned clips when total clips exceed `max_items`.

        Pinned snippets (`is_pinned = 1`) are NEVER deleted.
        """
        async with self._write_lock:
            deleted = await self._prune_unpinned_locked(max_items)
            await self.connection.commit()
            return deleted

    async def _prune_unpinned_locked(self, max_items: int) -> int:
        if max_items < 0:
            raise ValueError("max_items must be non-negative.")

        cursor = await self.connection.execute("SELECT COUNT(*) AS total FROM clips;")
        row = await cursor.fetchone()
        total = int(row["total"]) if row is not None else 0
        excess = total - max_items
        if excess <= 0:
            return 0

        del_cursor = await self.connection.execute(
            """
            DELETE FROM clips
            WHERE id IN (
                SELECT id FROM clips
                WHERE is_pinned = 0
                ORDER BY last_copied_at ASC, id ASC
                LIMIT ?
            );
            """,
            (excess,),
        )
        return del_cursor.rowcount

    async def count_clips(self) -> dict[str, int]:
        """Return total, pinned, and unpinned clip counts."""
        cursor = await self.connection.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN is_pinned = 1 THEN 1 ELSE 0 END), 0) AS pinned
            FROM clips;
            """
        )
        row = await cursor.fetchone()
        total = int(row["total"]) if row is not None else 0
        pinned = int(row["pinned"]) if row is not None else 0
        return {"total": total, "pinned": pinned, "unpinned": total - pinned}
