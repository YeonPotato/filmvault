# filmvault — AI Collaboration Rules

This file is loaded at the start of every Claude Code session. It is the single source of truth for coding conventions, design principles, and user-facing language rules. Keep it short enough that Claude actually reads it.

## Project purpose

A CLI that takes any folder of video files and produces a structured, verified, compressed archive. Camera-agnostic. Filmmaker-friendly. Open source (MIT).

## Stack (pinned to latest compatible as of 2026-04)

- Python 3.13 (runtime target)
- uv 0.11+ (packaging, venv, Python version management)
- typer 0.24+ (CLI framework, type-hint driven)
- rich 15+ (terminal UI, progress, tables, colour)
- blake3 1.0+ (checksums)
- pytest 9+ (tests)
- ruff 0.15+ (lint + format)
- ty 0.0.30+ (Astral type checker, replaces mypy)

External process tools (called via `subprocess`, not imported):

- `ffmpeg` / `ffprobe` — codec detection, proxy, archive encoding
- `rsync` (POSIX) or `robocopy` (Windows) — verified copy
- `rclone` — cloud upload (Phase 2)
- `ascmhl` — MHL generation
- `exiftool` — metadata, Ronin 4D timestamp fix

## Commands (user-facing)

All commands take a folder path. The tool never auto-scans mounts.

- `filmvault scan <folder>` — detect videos, print summary, no writes
- `filmvault organize <folder> --output <dest>` — normalize filenames into project layout
- `filmvault compress <folder> --profile <name>` — generate proxies and archive copies
- `filmvault verify <folder>` — re-check BLAKE3 hashes
- `filmvault process <folder> --output <dest>` — scan + organize + compress in one pass

## Design principles (never violate)

1. **A folder is the unit of work.** No auto-mount detection, no magic.
2. **Verify before delete.** Never remove a source file unless two verified copies exist.
3. **Error messages state cause and next action.** Two lines minimum. Red for fatal, yellow for warning.
4. **One question at a time.** Interactive prompts ask one thing; do not batch.
5. **Destructive actions announce reversibility.** Say whether an undo is possible before asking.
6. **Self-describing output.** Every output folder contains a `manifest.json` and an MHL XML that make it understandable without the tool.
7. **No vendor lock-in.** Only standard codecs and containers: MKV, MP4, AV1, FFV1, H.265.

## Coding conventions

- Type hints on every function signature.
- Docstrings describe business intent; comments describe surprising technical choices.
- `subprocess.run(..., check=True)` with explicit error handling and a rich message on failure.
- No `print()` in library code — use a single `rich.Console` instance passed in.
- Pathlib everywhere; no raw string paths.
- Small modules: one responsibility per file.
- Tests sit next to the code they test in `tests/` mirroring `src/filmvault/` layout.

## Language

- User-facing messages: English by default. Localisation files (`ko`, `ja`, `zh`) live under `src/filmvault/locale/`.
- Internal code, logs, commit messages: English.
- README exists in two parallel files: `README.md` (English, canonical) and `README.ko.md` (Korean).

## Quality gate (run before every commit)

```bash
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
```

All four must pass.

## File structure

```
filmvault/
    pyproject.toml
    uv.lock
    README.md               # English, canonical
    README.ko.md            # Korean mirror
    LICENSE                 # MIT
    CLAUDE.md               # this file
    .gitignore
    src/
        filmvault/
            __init__.py
            cli.py          # typer app + command entry points
            scan.py         # folder inspection
            organize.py     # filename + layout normalization
            compress.py     # proxy + archive encoding
            verify.py       # BLAKE3 re-check
            checksum.py     # BLAKE3 utilities
            external.py     # subprocess wrappers for ffmpeg, rsync, etc.
            console.py      # shared rich.Console + printing helpers
            manifest.py     # manifest.json read/write
    tests/
        test_scan.py
        test_organize.py
        ...
```

## When adding a new CLI command

1. Add a function in the appropriate module (`scan.py`, `organize.py`, etc.).
2. Register it in `cli.py` with `@app.command()`.
3. Write at least one happy-path test and one failure-path test.
4. Update `README.md` and `README.ko.md` usage section.
5. Run the quality gate. All four checks must pass.

## When touching external tools

Always call them through `filmvault.external`, never inline. That module centralises:

- Platform detection (POSIX vs Windows)
- Binary discovery and version checks
- Error translation from non-zero exit codes to friendly messages

## Out of scope (for now)

- GUI. CLI only.
- Cloud upload implementation. The `upload` command and `rclone` wiring come in Phase 2.
- Camera-specific plugins. The core treats every folder as generic. Plugins arrive after the MVP is stable.
- Windows-specific code paths beyond what `pathlib` and `robocopy` cover out of the box.
