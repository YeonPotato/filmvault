"""Folder scanning: detect video files without modifying anything.

Day-2 scope: extension-based detection only. ffprobe-based verification is
planned for a later iteration and will live in `filmvault.external`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.table import Table

from filmvault.console import warn

_KIBIBYTE = 1024

# Keep this list conservative: containers commonly used in post-production,
# plus a few broadcast/consumer formats. Stills (CR2/ARW/DNG) intentionally
# excluded -- filmvault is a video archive tool.
VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp4",
        ".mov",
        ".mkv",
        ".avi",
        ".m4v",
        ".mxf",
        ".mts",
        ".m2ts",
        ".braw",
        ".r3d",
        ".webm",
        ".mpg",
        ".mpeg",
        ".vob",
        ".3gp",
        ".flv",
        ".ts",
        ".wmv",
        ".ogv",
        ".f4v",
    }
)


@dataclass(frozen=True, slots=True)
class VideoFile:
    """A single video file discovered during a scan."""

    path: Path
    size: int
    extension: str


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Aggregate result of scanning a folder."""

    folder: Path
    videos: tuple[VideoFile, ...]

    @property
    def count(self) -> int:
        return len(self.videos)

    @property
    def total_bytes(self) -> int:
        return sum(v.size for v in self.videos)

    def counts_by_extension(self) -> dict[str, tuple[int, int]]:
        """Return {extension: (file_count, total_bytes)}, sorted by extension."""
        agg: dict[str, tuple[int, int]] = {}
        for video in self.videos:
            count, size = agg.get(video.extension, (0, 0))
            agg[video.extension] = (count + 1, size + video.size)
        return dict(sorted(agg.items()))


def _is_video_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS


def _iter_videos(folder: Path) -> Iterator[VideoFile]:
    for path in folder.rglob("*"):
        try:
            if not _is_video_file(path):
                continue
            size = path.stat().st_size
        except OSError as exc:
            # Read-only scan fails open per architecture.md §7: log + skip,
            # do not abort the whole run on one unreadable entry.
            # is_file() also calls stat() internally, so both checks share this guard.
            warn(f"Skipped {path}: {exc.strerror or exc}")
            continue
        yield VideoFile(path=path, size=size, extension=path.suffix.lower())


def scan_folder(folder: Path) -> ScanResult:
    """Walk `folder` recursively and return every video file found."""
    if not folder.exists():
        raise FileNotFoundError(f"Folder does not exist: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder}")
    videos = tuple(_iter_videos(folder))
    return ScanResult(folder=folder, videos=videos)


def format_bytes(size: int) -> str:
    """Format a byte count as a short human-readable string (binary units)."""
    if size < 0:
        raise ValueError(f"size must be non-negative, got {size}")
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
    value = float(size)
    for unit in units:
        if value < _KIBIBYTE or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.2f} {unit}"
        value /= _KIBIBYTE
    return f"{size} B"  # unreachable; kept for type exhaustiveness


def render_scan_report(result: ScanResult, console: Console) -> None:
    """Print a Rich table summarising a ScanResult."""
    if result.count == 0:
        console.print(f"[yellow]No video files found in[/yellow] {result.folder}")
        console.print("   [dim]Next:[/dim] point filmvault at a folder that contains videos.")
        return

    table = Table(title=f"Scan: {result.folder}", show_footer=True)
    table.add_column("Extension", footer="[bold]Total[/bold]")
    table.add_column("Files", justify="right", footer=f"[bold]{result.count}[/bold]")
    table.add_column(
        "Size",
        justify="right",
        footer=f"[bold]{format_bytes(result.total_bytes)}[/bold]",
    )
    for ext, (count, size) in result.counts_by_extension().items():
        table.add_row(ext, str(count), format_bytes(size))
    console.print(table)
