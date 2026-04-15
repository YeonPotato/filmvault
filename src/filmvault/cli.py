"""filmvault CLI entry point.

Commands:
    scan      - detect videos in a folder, no writes
    organize  - normalize filenames and layout into a project archive
    compress  - generate proxies and archive copies
    verify    - re-check BLAKE3 hashes
    process   - scan + organize + compress in one pass
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from filmvault import __version__
from filmvault.console import console, error, info
from filmvault.scan import render_scan_report, scan_folder

app = typer.Typer(
    name="filmvault",
    help=(
        "Scan a folder, organize videos into a structured archive, "
        "and compress them with verified integrity."
    ),
    no_args_is_help=True,
    rich_markup_mode="rich",
)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"filmvault {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
        ),
    ] = False,
) -> None:
    """filmvault top-level callback (flags only)."""


@app.command()
def scan(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, dir_okay=True, resolve_path=True)
    ],
) -> None:
    """Detect video files in a folder and print a summary. No writes."""
    info(f"Scanning {folder}")
    try:
        result = scan_folder(folder)
    except (FileNotFoundError, NotADirectoryError) as exc:
        error(str(exc), hint="Pass a path to an existing directory.")
        raise typer.Exit(code=1) from exc
    render_scan_report(result, console)
    # Empty folder is a valid result, not an error (architecture.md §7.2).


@app.command()
def organize(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, dir_okay=True, resolve_path=True)
    ],
    output: Annotated[Path, typer.Option("--output", "-o", help="Destination archive root.")],
    project: Annotated[
        str | None, typer.Option("--project", "-p", help="Project name (defaults to today's date).")
    ] = None,
) -> None:
    """Normalize filenames and move videos into a structured project layout."""
    info(f"organize: {folder} -> {output} (project={project or 'auto'})")
    error("organize is not implemented yet.", hint="Implement after `scan` works end to end.")
    raise typer.Exit(code=1)


@app.command()
def compress(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, dir_okay=True, resolve_path=True)
    ],
    profile: Annotated[
        str,
        typer.Option(
            "--profile", help="Compression profile: lossless, high, balanced, aggressive."
        ),
    ] = "balanced",
) -> None:
    """Generate proxies and archive copies for every video in the folder."""
    info(f"compress: {folder} (profile={profile})")
    error(
        "compress is not implemented yet.",
        hint="Depends on `organize`; implement after organize works.",
    )
    raise typer.Exit(code=1)


@app.command()
def verify(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, dir_okay=True, resolve_path=True)
    ],
) -> None:
    """Recompute BLAKE3 hashes and compare against the stored manifest."""
    info(f"verify: {folder}")
    error(
        "verify is not implemented yet.", hint="Needs manifest.json writer from `organize` first."
    )
    raise typer.Exit(code=1)


@app.command()
def process(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, dir_okay=True, resolve_path=True)
    ],
    output: Annotated[Path, typer.Option("--output", "-o", help="Destination archive root.")],
    profile: Annotated[str, typer.Option("--profile", help="Compression profile.")] = "balanced",
) -> None:
    """Run scan, organize, and compress in a single pass."""
    info(f"process: {folder} -> {output} (profile={profile})")
    error(
        "process is not implemented yet.",
        hint="Composes scan + organize + compress once those are in.",
    )
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
