"""Domain models for Clip Vault."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

ContentType = Literal["url", "code", "json", "email", "command", "text"]

CONTENT_TYPES: tuple[ContentType, ...] = (
    "url",
    "code",
    "json",
    "email",
    "command",
    "text",
)


@dataclass(slots=True)
class Clip:
    """Represents a stored clipboard entry or pinned snippet."""

    id: int
    content_hash: str
    content: str
    content_type: ContentType
    is_pinned: bool
    alias: str | None
    tags: list[str] = field(default_factory=list)
    copy_count: int = 1
    created_at: str = ""
    last_copied_at: str = ""

    @classmethod
    def from_row(cls, row: Any) -> Clip:
        """Construct a Clip instance from an aiosqlite.Row or mapping."""
        raw_tags = row["tags_json"] or "[]"
        try:
            parsed_tags = json.loads(raw_tags)
            tags = [str(tag) for tag in parsed_tags] if isinstance(parsed_tags, list) else []
        except json.JSONDecodeError:
            tags = []

        return cls(
            id=int(row["id"]),
            content_hash=str(row["content_hash"]),
            content=str(row["content"]),
            content_type=row["content_type"],
            is_pinned=bool(row["is_pinned"]),
            alias=row["alias"],
            tags=tags,
            copy_count=int(row["copy_count"]),
            created_at=str(row["created_at"]),
            last_copied_at=str(row["last_copied_at"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize Clip into a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "content_hash": self.content_hash,
            "content": self.content,
            "content_type": self.content_type,
            "is_pinned": self.is_pinned,
            "alias": self.alias,
            "tags": list(self.tags),
            "copy_count": self.copy_count,
            "created_at": self.created_at,
            "last_copied_at": self.last_copied_at,
        }
