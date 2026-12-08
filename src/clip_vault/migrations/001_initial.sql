-- Clip Vault initial schema: clips table, FTS5 full-text index, and sync triggers.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS clips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_hash TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    content_type TEXT NOT NULL CHECK (content_type IN ('url', 'code', 'json', 'email', 'command', 'text')),
    is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
    alias TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    copy_count INTEGER NOT NULL DEFAULT 1 CHECK (copy_count >= 1),
    created_at TEXT NOT NULL,
    last_copied_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_clips_pinned_last_copied
    ON clips (is_pinned DESC, last_copied_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_clips_content_type
    ON clips (content_type);

CREATE INDEX IF NOT EXISTS idx_clips_alias
    ON clips (alias);

CREATE VIRTUAL TABLE IF NOT EXISTS clips_fts USING fts5(
    content,
    alias,
    tags_json,
    content='clips',
    content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS clips_ai AFTER INSERT ON clips BEGIN
    INSERT INTO clips_fts(rowid, content, alias, tags_json)
    VALUES (new.id, new.content, COALESCE(new.alias, ''), new.tags_json);
END;

CREATE TRIGGER IF NOT EXISTS clips_ad AFTER DELETE ON clips BEGIN
    INSERT INTO clips_fts(clips_fts, rowid, content, alias, tags_json)
    VALUES ('delete', old.id, old.content, COALESCE(old.alias, ''), old.tags_json);
END;

CREATE TRIGGER IF NOT EXISTS clips_au AFTER UPDATE ON clips BEGIN
    INSERT INTO clips_fts(clips_fts, rowid, content, alias, tags_json)
    VALUES ('delete', old.id, old.content, COALESCE(old.alias, ''), old.tags_json);
    INSERT INTO clips_fts(rowid, content, alias, tags_json)
    VALUES (new.id, new.content, COALESCE(new.alias, ''), new.tags_json);
END;
