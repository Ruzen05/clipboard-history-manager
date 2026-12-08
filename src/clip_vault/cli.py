"""Typer + Rich command-line interface for Clip Vault."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from clip_vault.config import Settings
from clip_vault.db import Database
from clip_vault.models import Clip, ContentType
from clip_vault.services.clipboard import (
    ClipboardUnavailableError,
    ClipboardWatcher,
    SystemClipboardBackend,
)
from clip_vault.services.hotkey import HotkeyManager, HotkeyUnavailableError
from clip_vault.web import create_app

app = typer.Typer(
    name="clip-mgr",
    help="Clip Vault: clipboard history manager with SQLite FTS5, pinned snippets, and web UI.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)

console = Console()
_db_override: Path | None = None


def _get_settings() -> Settings:
    settings = Settings.from_env()
    if _db_override is not None:
        return replace(settings, db_path=_db_override)
    return settings


def _preview(text: str, max_len: int = 72) -> str:
    single_line = " ".join(text.splitlines()).strip()
    if len(single_line) <= max_len:
        return single_line
    return f"{single_line[: max_len - 3]}..."


def _render_clips_table(clips: list[Clip], title: str) -> None:
    if not clips:
        console.print(f"[dim]{title}: no matching clips found.[/dim]")
        return

    table = Table(title=title, show_lines=False, header_style="bold cyan")
    table.add_column("ID", justify="right", style="bold")
    table.add_column("Type", style="magenta")
    table.add_column("Pin", justify="center")
    table.add_column("Alias", style="green")
    table.add_column("Copies", justify="right")
    table.add_column("Preview")
    table.add_column("Last Copied", style="dim")

    for clip in clips:
        table.add_row(
            str(clip.id),
            clip.content_type,
            "[yellow]PIN[/yellow]" if clip.is_pinned else "-",
            clip.alias or "-",
            str(clip.copy_count),
            _preview(clip.content),
            clip.last_copied_at[:19].replace("T", " "),
        )

    console.print(table)


@app.callback()
def main(
    db: Annotated[
        Path | None,
        typer.Option("--db", help="Override SQLite database path (or set CLIP_VAULT_DB_PATH)."),
    ] = None,
) -> None:
    """Configure global CLI options."""
    global _db_override
    _db_override = db


@app.command()
def watch(
    poll: Annotated[
        float | None,
        typer.Option("--poll", min=0.05, help="Clipboard polling interval in seconds."),
    ] = None,
    hotkey: Annotated[
        str | None,
        typer.Option("--hotkey", help="Global hotkey combination (e.g. '<ctrl>+<alt>+v')."),
    ] = None,
    no_hotkey: Annotated[
        bool,
        typer.Option("--no-hotkey", help="Disable global hotkey listener."),
    ] = False,
    no_skip_sensitive: Annotated[
        bool,
        typer.Option("--no-skip-sensitive", help="Capture clips matching secret/token patterns."),
    ] = False,
) -> None:
    """Start the clipboard watcher daemon and optional global hotkey listener."""
    settings = _get_settings()
    poll_interval = poll if poll is not None else settings.poll_interval
    hotkey_combo = hotkey if hotkey is not None else settings.hotkey
    skip_sensitive = False if no_skip_sensitive else settings.skip_sensitive_patterns

    async def _run_watch() -> None:
        hotkey_mgr: HotkeyManager | None = None
        if not no_hotkey:

            def _on_hotkey() -> None:
                console.print(f"[cyan]Hotkey triggered:[/cyan] {hotkey_combo}")

            hotkey_mgr = HotkeyManager(hotkey=hotkey_combo, callback=_on_hotkey)
            try:
                hotkey_mgr.start()
                console.print(f"[green]Hotkey registered:[/green] {hotkey_combo}")
            except HotkeyUnavailableError as exc:
                console.print(f"[yellow]Hotkey unavailable:[/yellow] {exc}")
                hotkey_mgr = None

        backend = SystemClipboardBackend()
        try:
            async with Database(settings.db_path) as db:
                watcher = ClipboardWatcher(
                    db,
                    backend,
                    poll_interval=poll_interval,
                    max_history_items=settings.max_history_items,
                    skip_sensitive=skip_sensitive,
                    on_capture=lambda clip, created: console.print(
                        f"[green]{'Captured' if created else 'Bumped'}[/green] "
                        f"#{clip.id} [{clip.content_type}] {_preview(clip.content)}"
                    ),
                    on_skip_sensitive=lambda preview: console.print(
                        f"[yellow]Skipped sensitive clipboard item:[/yellow] {_preview(preview)}"
                    ),
                )
                console.print(
                    f"[bold]Watching clipboard[/bold] (poll={poll_interval}s, "
                    f"db={settings.db_path}). Press Ctrl+C to stop."
                )
                await watcher.run()
        except ClipboardUnavailableError as exc:
            console.print(f"[red]Clipboard error:[/red] {exc}")
            raise typer.Exit(code=1) from exc
        finally:
            if hotkey_mgr is not None:
                hotkey_mgr.stop()

    try:
        asyncio.run(_run_watch())
    except KeyboardInterrupt:
        console.print("\n[dim]Clipboard watcher stopped.[/dim]")


@app.command()
def add(
    text: Annotated[str, typer.Argument(help="Text content to save to clipboard history.")],
    pin: Annotated[bool, typer.Option("--pin", help="Pin this snippet so it is never pruned.")] = (
        False
    ),
    alias: Annotated[
        str | None,
        typer.Option("--alias", help="Optional memorable alias for quick recall."),
    ] = None,
    tags: Annotated[
        str | None,
        typer.Option("--tags", help="Comma-separated tags (e.g. 'git,deploy')."),
    ] = None,
) -> None:
    """Manually add a clip or pinned snippet."""
    settings = _get_settings()
    parsed_tags = [t.strip() for t in tags.split(",") if t.strip()] if tags else []

    async def _run() -> tuple[Clip, bool]:
        async with Database(settings.db_path) as db:
            return await db.add_clip(
                text,
                is_pinned=pin,
                alias=alias,
                tags=parsed_tags,
                max_history_items=settings.max_history_items,
            )

    clip, created = asyncio.run(_run())
    action = "Added" if created else "Updated"
    pin_label = " [yellow](pinned)[/yellow]" if clip.is_pinned else ""
    alias_label = f" alias={clip.alias!r}" if clip.alias else ""
    console.print(
        f"[green]{action}[/green] clip #{clip.id} [{clip.content_type}]{pin_label}{alias_label}"
    )


@app.command()
def search(
    query: Annotated[str, typer.Argument(help="Full-text search query (FTS5).")],
    pinned: Annotated[
        bool, typer.Option("--pinned", help="Restrict results to pinned snippets.")
    ] = False,
    limit: Annotated[int, typer.Option("--limit", min=1, max=500, help="Max results.")] = 20,
) -> None:
    """Search clipboard history using SQLite FTS5."""
    settings = _get_settings()

    async def _run() -> list[Clip]:
        async with Database(settings.db_path) as db:
            return await db.search_clips(query, pinned_only=pinned, limit=limit)

    clips = asyncio.run(_run())
    _render_clips_table(clips, f"Search results for {query!r}")


@app.command("list")
def list_clips(
    pinned: Annotated[bool, typer.Option("--pinned", help="Show only pinned snippets.")] = False,
    content_type: Annotated[
        ContentType | None,
        typer.Option(
            "--type", help="Filter by content type (url, code, json, email, command, text)."
        ),
    ] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=500, help="Max items.")] = 20,
) -> None:
    """List recent clipboard entries and pinned snippets."""
    settings = _get_settings()

    async def _run() -> list[Clip]:
        async with Database(settings.db_path) as db:
            return await db.list_clips(
                pinned_only=pinned,
                content_type=content_type,
                limit=limit,
            )

    clips = asyncio.run(_run())
    title = "Pinned Snippets" if pinned else "Clipboard History"
    _render_clips_table(clips, title)


@app.command()
def pin(
    clip_id: Annotated[int, typer.Argument(help="ID of the clip to pin.")],
    alias: Annotated[str | None, typer.Option("--alias", help="Optional snippet alias.")] = None,
) -> None:
    """Pin a clip so it is protected from history pruning."""
    settings = _get_settings()

    async def _run() -> Clip | None:
        async with Database(settings.db_path) as db:
            return await db.pin_clip(clip_id, alias=alias)

    clip = asyncio.run(_run())
    if clip is None:
        console.print(f"[red]Clip #{clip_id} not found.[/red]")
        raise typer.Exit(code=1)

    alias_info = f" with alias {clip.alias!r}" if clip.alias else ""
    console.print(f"[green]Pinned[/green] clip #{clip.id}{alias_info}.")


@app.command()
def unpin(
    clip_id: Annotated[int, typer.Argument(help="ID of the clip to unpin.")],
) -> None:
    """Unpin a previously pinned clip."""
    settings = _get_settings()

    async def _run() -> Clip | None:
        async with Database(settings.db_path) as db:
            return await db.unpin_clip(clip_id)

    clip = asyncio.run(_run())
    if clip is None:
        console.print(f"[red]Clip #{clip_id} not found.[/red]")
        raise typer.Exit(code=1)

    console.print(f"[green]Unpinned[/green] clip #{clip.id}.")


@app.command()
def copy(
    clip_id: Annotated[int, typer.Argument(help="ID of the clip to copy to clipboard.")],
) -> None:
    """Copy a stored clip back to the system clipboard."""
    settings = _get_settings()
    backend = SystemClipboardBackend()

    async def _run() -> Clip | None:
        async with Database(settings.db_path) as db:
            clip = await db.get_clip(clip_id)
            if clip is None:
                return None
            backend.write(clip.content)
            return await db.record_copy(clip_id)

    try:
        clip = asyncio.run(_run())
    except ClipboardUnavailableError as exc:
        console.print(f"[red]Clipboard unavailable:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if clip is None:
        console.print(f"[red]Clip #{clip_id} not found.[/red]")
        raise typer.Exit(code=1)

    console.print(f"[green]Copied[/green] clip #{clip.id} to system clipboard.")


@app.command()
def delete(
    clip_id: Annotated[int, typer.Argument(help="ID of the clip to delete.")],
) -> None:
    """Delete a clip from history."""
    settings = _get_settings()

    async def _run() -> bool:
        async with Database(settings.db_path) as db:
            return await db.delete_clip(clip_id)

    deleted = asyncio.run(_run())
    if not deleted:
        console.print(f"[red]Clip #{clip_id} not found.[/red]")
        raise typer.Exit(code=1)

    console.print(f"[green]Deleted[/green] clip #{clip_id}.")


@app.command()
def serve(
    host: Annotated[str | None, typer.Option("--host", help="Bind host address.")] = None,
    port: Annotated[int | None, typer.Option("--port", min=1, max=65535, help="Bind port.")] = (
        None
    ),
) -> None:
    """Launch the FastAPI dark-mode web UI and REST API."""
    settings = _get_settings()
    bind_host = host or settings.web_host
    bind_port = port or settings.web_port
    console.print(
        f"[bold cyan]Starting Clip Vault web UI[/bold cyan] on http://{bind_host}:{bind_port}"
    )
    uvicorn.run(create_app(settings=settings), host=bind_host, port=bind_port)
