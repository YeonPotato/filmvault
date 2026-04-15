"""Tests for filmvault.scan."""

from __future__ import annotations

from pathlib import Path

import pytest

from filmvault import scan as scan_module
from filmvault.scan import (
    VIDEO_EXTENSIONS,
    ScanResult,
    VideoFile,
    format_bytes,
    scan_folder,
)


def test_scan_folder_detects_videos_by_extension(tmp_path: Path) -> None:
    (tmp_path / "clip.mp4").write_bytes(b"\x00" * 1024)
    (tmp_path / "TAKE.MOV").write_bytes(b"\x00" * 2048)
    (tmp_path / "notes.txt").write_text("not a video")
    (tmp_path / "cover.jpg").write_bytes(b"\x00" * 16)

    result = scan_folder(tmp_path)

    assert result.count == 2
    assert result.total_bytes == 1024 + 2048
    extensions = {v.extension for v in result.videos}
    assert extensions == {".mp4", ".mov"}


def test_scan_folder_is_recursive(tmp_path: Path) -> None:
    nested = tmp_path / "day1" / "cam_a"
    nested.mkdir(parents=True)
    (nested / "A001.mov").write_bytes(b"\x00" * 512)
    (tmp_path / "top.mp4").write_bytes(b"\x00" * 128)

    result = scan_folder(tmp_path)

    assert result.count == 2
    assert result.total_bytes == 512 + 128


def test_scan_folder_returns_empty_for_folder_without_videos(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hi")

    result = scan_folder(tmp_path)

    assert isinstance(result, ScanResult)
    assert result.count == 0
    assert result.total_bytes == 0
    assert result.videos == ()


def test_scan_folder_raises_for_missing_path(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):
        scan_folder(missing)


def test_scan_folder_raises_for_non_directory(tmp_path: Path) -> None:
    file_path = tmp_path / "a.mp4"
    file_path.write_bytes(b"")
    with pytest.raises(NotADirectoryError):
        scan_folder(file_path)


def test_counts_by_extension_aggregates_correctly(tmp_path: Path) -> None:
    (tmp_path / "a.mp4").write_bytes(b"\x00" * 100)
    (tmp_path / "b.mp4").write_bytes(b"\x00" * 200)
    (tmp_path / "c.mov").write_bytes(b"\x00" * 50)

    by_ext = scan_folder(tmp_path).counts_by_extension()

    assert by_ext[".mp4"] == (2, 300)
    assert by_ext[".mov"] == (1, 50)
    # sorted by extension
    assert list(by_ext) == sorted(by_ext)


def test_format_bytes_binary_units() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(1023) == "1023 B"
    assert format_bytes(1024) == "1.00 KiB"
    assert format_bytes(1536) == "1.50 KiB"
    assert format_bytes(1024 * 1024) == "1.00 MiB"
    assert format_bytes(1024**3) == "1.00 GiB"


def test_format_bytes_rejects_negative() -> None:
    with pytest.raises(ValueError):
        format_bytes(-1)


def test_video_extensions_all_lowercase_and_dotted() -> None:
    for ext in VIDEO_EXTENSIONS:
        assert ext == ext.lower(), ext
        assert ext.startswith("."), ext


def test_scan_folder_skips_unstattable_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OSError on stat (e.g., broken symlink, permission denied) must be skipped,
    not crash the whole scan. Covers the fail-open contract in architecture.md §7."""
    good = tmp_path / "good.mp4"
    good.write_bytes(b"\x00" * 128)
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"\x00" * 256)

    real_stat = Path.stat

    def fake_stat(self: Path, *, follow_symlinks: bool = True) -> object:
        if self.name == "bad.mp4":
            raise PermissionError(13, "Permission denied")
        return real_stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", fake_stat, raising=True)

    result = scan_folder(tmp_path)

    assert {v.path.name for v in result.videos} == {"good.mp4"}
    assert result.count == 1
    assert isinstance(scan_module.scan_folder(tmp_path).videos[0], VideoFile)
