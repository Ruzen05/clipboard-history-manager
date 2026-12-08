"""FastAPI web application and dark-mode UI for Clip Vault."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from clip_vault.config import Settings
from clip_vault.db import Database
from clip_vault.models import ContentType
from clip_vault.services.clipboard import (
    ClipboardBackend,
    ClipboardUnavailableError,
    SystemClipboardBackend,
)


class ClipCreateRequest(BaseModel):
    """Payload for adding a clip or snippet via the REST API."""

    content: str = Field(min_length=1)
    is_pinned: bool = False
    alias: str | None = None
    tags: list[str] = Field(default_factory=list)
    content_type: ContentType | None = None


class PinRequest(BaseModel):
    """Optional payload for pinning/unpinning or updating a clip alias."""

    pinned: bool = True
    alias: str | None = None


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Clip Vault — Clipboard History &amp; Pinned Snippets</title>
  <style>
    :root {
      --bg: #0d1117;
      --surface: #161b22;
      --surface-elevated: #1c222b;
      --border: #30363d;
      --text: #e6edf3;
      --muted: #8b949e;
      --accent: #58a6ff;
      --accent-soft: rgba(88, 166, 255, 0.14);
      --pin: #f2cc60;
      --pin-soft: rgba(242, 204, 96, 0.14);
      --danger: #f85149;
      --success: #3fb950;
      --radius: 10px;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .container {
      max-width: 1080px;
      margin: 0 auto;
      padding: 28px 20px 56px;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 22px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--border);
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand h1 {
      margin: 0;
      font-size: 1.45rem;
      letter-spacing: -0.02em;
    }
    .stats {
      display: flex;
      gap: 10px;
      font-size: 0.85rem;
      color: var(--muted);
    }
    .stat-pill {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 4px 12px;
    }
    .panel {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 16px;
      margin-bottom: 18px;
    }
    .controls {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 12px;
      align-items: center;
    }
    input[type="text"], textarea {
      width: 100%;
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 0.95rem;
      outline: none;
    }
    input[type="text"]:focus, textarea:focus {
      border-color: var(--accent);
    }
    .filters {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 12px;
    }
    .btn {
      background: var(--surface-elevated);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 13px;
      font-size: 0.85rem;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .btn:hover { border-color: var(--accent); }
    .btn.active {
      background: var(--accent-soft);
      border-color: var(--accent);
      color: var(--accent);
    }
    .btn-primary {
      background: #1f6feb;
      border-color: #388bfd;
      color: #ffffff;
      font-weight: 600;
    }
    .btn-primary:hover { background: #388bfd; }
    .btn-danger:hover {
      border-color: var(--danger);
      color: var(--danger);
    }
    .add-grid {
      display: grid;
      grid-template-columns: 1fr 220px auto;
      gap: 10px;
      margin-top: 10px;
      align-items: center;
    }
    .section-title {
      font-size: 0.95rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin: 22px 0 10px;
    }
    .clip-list {
      display: grid;
      gap: 10px;
    }
    .clip-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 14px 16px;
      display: grid;
      gap: 10px;
    }
    .clip-card.pinned {
      border-color: rgba(242, 204, 96, 0.45);
      background: linear-gradient(180deg, rgba(242, 204, 96, 0.05), var(--surface));
    }
    .clip-meta {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      font-size: 0.82rem;
      color: var(--muted);
    }
    .badges {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .badge {
      font-family: var(--mono);
      font-size: 0.74rem;
      padding: 2px 8px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--accent);
    }
    .badge-pin {
      color: var(--pin);
      background: var(--pin-soft);
      border-color: rgba(242, 204, 96, 0.4);
    }
    .badge-alias {
      color: var(--success);
      border-color: rgba(63, 185, 80, 0.4);
    }
    pre.clip-content {
      margin: 0;
      padding: 10px 12px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      font-family: var(--mono);
      font-size: 0.86rem;
      white-space: pre-wrap;
      word-break: break-word;
      max-height: 220px;
      overflow-y: auto;
    }
    .clip-actions {
      display: flex;
      gap: 8px;
      justify-content: flex-end;
    }
    .empty {
      color: var(--muted);
      text-align: center;
      padding: 28px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: var(--radius);
    }
    .pin-toggle {
      font-size: 0.88rem;
      color: var(--muted);
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .toast {
      position: fixed;
      bottom: 20px;
      right: 20px;
      background: var(--surface-elevated);
      border: 1px solid var(--accent);
      color: var(--text);
      padding: 10px 16px;
      border-radius: 8px;
      font-size: 0.88rem;
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.2s;
    }
    .toast.show { opacity: 1; }
    @media (max-width: 700px) {
      .controls, .add-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="brand">
        <h1>Clip Vault</h1>
      </div>
      <div class="stats" id="stats">
        <span class="stat-pill" id="stat-total">Total: 0</span>
        <span class="stat-pill" id="stat-pinned">Pinned: 0</span>
      </div>
    </header>

    <section class="panel">
      <div class="controls">
        <input
          id="search-input"
          type="text"
          placeholder="Search clipboard history with SQLite FTS5..."
        />
        <button class="btn" id="refresh-btn" type="button">Refresh</button>
      </div>
      <div class="filters" id="filter-bar">
        <button class="btn active" data-filter="all" type="button">All</button>
        <button class="btn" data-filter="pinned" type="button">Pinned Only</button>
        <button class="btn" data-type="url" type="button">URL</button>
        <button class="btn" data-type="code" type="button">Code</button>
        <button class="btn" data-type="command" type="button">Command</button>
        <button class="btn" data-type="json" type="button">JSON</button>
        <button class="btn" data-type="email" type="button">Email</button>
        <button class="btn" data-type="text" type="button">Text</button>
      </div>
    </section>

    <section class="panel">
      <form id="add-form">
        <textarea
          id="new-content"
          rows="2"
          placeholder="Save a new snippet or command..."
        ></textarea>
        <div class="add-grid">
          <input id="new-alias" type="text" placeholder="Optional alias (e.g. deploy-prod)" />
          <label class="pin-toggle">
            <input id="new-pin" type="checkbox" checked /> Pin snippet
          </label>
          <button class="btn btn-primary" type="submit">Save Snippet</button>
        </div>
      </form>
    </section>

    <div id="pinned-section">
      <div class="section-title">Pinned Snippets</div>
      <div class="clip-list" id="pinned-list"></div>
    </div>

    <div id="history-section">
      <div class="section-title">Recent Clipboard History</div>
      <div class="clip-list" id="history-list"></div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const state = { q: "", pinnedOnly: false, contentType: "" };

    function showToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.classList.add("show");
      setTimeout(() => el.classList.remove("show"), 2000);
    }

    function escapeHtml(text) {
      const div = document.createElement("div");
      div.textContent = text;
      return div.innerHTML;
    }

    function renderCard(clip) {
      const card = document.createElement("article");
      card.className = "clip-card" + (clip.is_pinned ? " pinned" : "");

      const aliasBadge = clip.alias
        ? `<span class="badge badge-alias">${escapeHtml(clip.alias)}</span>`
        : "";
      const pinBadge = clip.is_pinned
        ? `<span class="badge badge-pin">PINNED</span>`
        : "";

      const ts = escapeHtml(clip.last_copied_at.slice(0, 19).replace("T", " "));
      card.innerHTML = `
        <div class="clip-meta">
          <div class="badges">
            <span class="badge">#${clip.id}</span>
            <span class="badge">${escapeHtml(clip.content_type)}</span>
            ${pinBadge}
            ${aliasBadge}
          </div>
          <span>Copied ${clip.copy_count}x &middot; ${ts}</span>
        </div>
        <pre class="clip-content">${escapeHtml(clip.content)}</pre>
        <div class="clip-actions">
          <button class="btn" data-action="copy" data-id="${clip.id}" type="button">Copy</button>
          <button
            class="btn"
            data-action="pin"
            data-id="${clip.id}"
            data-pinned="${clip.is_pinned}"
            type="button"
          >
            ${clip.is_pinned ? "Unpin" : "Pin"}
          </button>
          <button
            class="btn btn-danger"
            data-action="delete"
            data-id="${clip.id}"
            type="button"
          >Delete</button>
        </div>
      `;
      return card;
    }

    async function loadHealth() {
      const res = await fetch("/health");
      if (!res.ok) return;
      const data = await res.json();
      document.getElementById("stat-total").textContent = `Total: ${data.clips.total}`;
      document.getElementById("stat-pinned").textContent = `Pinned: ${data.clips.pinned}`;
    }

    async function loadClips() {
      const params = new URLSearchParams();
      if (state.q.trim()) params.set("q", state.q.trim());
      if (state.pinnedOnly) params.set("pinned", "true");
      if (state.contentType) params.set("content_type", state.contentType);

      const res = await fetch("/api/clips?" + params.toString());
      const data = await res.json();
      const items = data.items || [];

      const pinned = items.filter((c) => c.is_pinned);
      const history = items.filter((c) => !c.is_pinned);

      const pinnedList = document.getElementById("pinned-list");
      const historyList = document.getElementById("history-list");
      pinnedList.innerHTML = "";
      historyList.innerHTML = "";

      if (pinned.length === 0) {
        pinnedList.innerHTML =
          '<div class="empty">No pinned snippets match the current filter.</div>';
      } else {
        pinned.forEach((clip) => pinnedList.appendChild(renderCard(clip)));
      }

      if (state.pinnedOnly) {
        document.getElementById("history-section").style.display = "none";
      } else {
        document.getElementById("history-section").style.display = "block";
        if (history.length === 0) {
          historyList.innerHTML =
            '<div class="empty">No clipboard history items match the current filter.</div>';
        } else {
          history.forEach((clip) => historyList.appendChild(renderCard(clip)));
        }
      }

      await loadHealth();
    }

    document.getElementById("search-input").addEventListener("input", (e) => {
      state.q = e.target.value;
      loadClips();
    });

    document.getElementById("refresh-btn").addEventListener("click", loadClips);

    document.getElementById("filter-bar").addEventListener("click", (e) => {
      const btn = e.target.closest("button");
      if (!btn) return;
      document.querySelectorAll("#filter-bar .btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");

      if (btn.dataset.filter === "pinned") {
        state.pinnedOnly = true;
        state.contentType = "";
      } else if (btn.dataset.type) {
        state.pinnedOnly = false;
        state.contentType = btn.dataset.type;
      } else {
        state.pinnedOnly = false;
        state.contentType = "";
      }
      loadClips();
    });

    document.getElementById("add-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const contentEl = document.getElementById("new-content");
      const aliasEl = document.getElementById("new-alias");
      const pinEl = document.getElementById("new-pin");
      const content = contentEl.value;
      if (!content.trim()) return;

      await fetch("/api/clips", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content,
          alias: aliasEl.value.trim() || null,
          is_pinned: pinEl.checked,
        }),
      });
      contentEl.value = "";
      aliasEl.value = "";
      showToast("Snippet saved");
      loadClips();
    });

    document.addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-action]");
      if (!btn) return;
      const id = btn.dataset.id;
      const action = btn.dataset.action;

      if (action === "copy") {
        const res = await fetch(`/api/clips/${id}/copy`, { method: "POST" });
        const data = await res.json();
        if (navigator.clipboard && data.clip) {
          navigator.clipboard.writeText(data.clip.content).catch(() => {});
        }
        showToast(`Copied #${id}`);
      } else if (action === "pin") {
        const currentlyPinned = btn.dataset.pinned === "true";
        await fetch(`/api/clips/${id}/pin`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pinned: !currentlyPinned }),
        });
        showToast(currentlyPinned ? `Unpinned #${id}` : `Pinned #${id}`);
      } else if (action === "delete") {
        await fetch(`/api/clips/${id}`, { method: "DELETE" });
        showToast(`Deleted #${id}`);
      }
      loadClips();
    });

    loadClips();
  </script>
</body>
</html>
"""


def create_app(
    settings: Settings | None = None,
    clipboard_backend: ClipboardBackend | None = None,
) -> FastAPI:
    """Create and configure the Clip Vault FastAPI application."""
    backend: ClipboardBackend = clipboard_backend or SystemClipboardBackend()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        resolved = settings or Settings.from_env()
        db = Database(resolved.db_path)
        await db.connect()
        fastapi_app.state.settings = resolved
        fastapi_app.state.db = db
        fastapi_app.state.clipboard = backend
        try:
            yield
        finally:
            await db.close()

    fastapi_app = FastAPI(
        title="Clip Vault",
        version="0.1.0",
        description="Clipboard History Manager & Pinned Snippets API",
        lifespan=lifespan,
    )

    @fastapi_app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse(content=_HTML_TEMPLATE)

    @fastapi_app.get("/health")
    async def health(request: Request) -> dict[str, Any]:
        db: Database = request.app.state.db
        counts = await db.count_clips()
        return {"status": "ok", "clips": counts}

    @fastapi_app.get("/api/clips")
    async def list_or_search_clips(
        request: Request,
        q: Annotated[str | None, Query()] = None,
        pinned: Annotated[bool, Query()] = False,
        content_type: Annotated[ContentType | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if q and q.strip():
            clips = await db.search_clips(
                q,
                pinned_only=pinned,
                content_type=content_type,
                limit=limit,
            )
        else:
            clips = await db.list_clips(
                pinned_only=pinned,
                content_type=content_type,
                limit=limit,
            )
        return {
            "items": [clip.to_dict() for clip in clips],
            "total": len(clips),
        }

    @fastapi_app.post("/api/clips", status_code=status.HTTP_201_CREATED)
    async def create_clip(request: Request, payload: ClipCreateRequest) -> dict[str, Any]:
        db: Database = request.app.state.db
        app_settings: Settings = request.app.state.settings
        clip, created = await db.add_clip(
            payload.content,
            content_type=payload.content_type,
            is_pinned=payload.is_pinned,
            alias=payload.alias,
            tags=payload.tags,
            max_history_items=app_settings.max_history_items,
        )
        return {"clip": clip.to_dict(), "created": created}

    @fastapi_app.post("/api/clips/{clip_id}/pin")
    async def pin_clip(
        request: Request,
        clip_id: int,
        payload: Annotated[PinRequest | None, Body()] = None,
    ) -> dict[str, Any]:
        db: Database = request.app.state.db
        if payload is None or payload.pinned:
            clip = await db.pin_clip(clip_id, alias=payload.alias if payload else None)
        else:
            clip = await db.unpin_clip(clip_id)

        if clip is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Clip #{clip_id} not found.",
            )
        return {"clip": clip.to_dict()}

    @fastapi_app.post("/api/clips/{clip_id}/copy")
    async def copy_clip(request: Request, clip_id: int) -> dict[str, Any]:
        db: Database = request.app.state.db
        clip_backend: ClipboardBackend = request.app.state.clipboard

        clip = await db.record_copy(clip_id)
        if clip is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Clip #{clip_id} not found.",
            )

        copied_to_system = False
        try:
            clip_backend.write(clip.content)
            copied_to_system = True
        except ClipboardUnavailableError:
            copied_to_system = False

        return {"clip": clip.to_dict(), "copied_to_system": copied_to_system}

    @fastapi_app.delete("/api/clips/{clip_id}")
    async def delete_clip(request: Request, clip_id: int) -> dict[str, Any]:
        db: Database = request.app.state.db
        deleted = await db.delete_clip(clip_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Clip #{clip_id} not found.",
            )
        return {"deleted": True, "id": clip_id}

    return fastapi_app


app = create_app()
