# filmvault

> Scan a folder, organize videos into a structured archive, and compress them with verified integrity.

A command-line tool that takes any folder of video files, detects them, reorganizes them into a consistent layout, and produces verified compressed copies suitable for long-term archival.

**Status:** Alpha. Under active development. API and file layout may change.

[한국어 문서](README.ko.md)

## Why

Filmmakers accumulate terabytes of raw footage across disparate folders and drives. Commercial DIT tools are expensive, closed, and camera-specific. filmvault aims to be:

- **Camera-agnostic.** Works on any folder of video files. ffprobe decides what is a video.
- **Verifiable.** Every copy is BLAKE3-hashed and recorded as an ASC Media Hash List (MHL).
- **Compression-aware.** Uses AV1 with Film Grain Synthesis for archive, H.265 for proxies, following current best practice.
- **Local-first.** Works offline by default. Cloud is an opt-in destination.
- **Minimal.** One binary dependency (Python) plus system tools (ffmpeg, rsync/robocopy, rclone).

## Installation

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
# From source (alpha)
git clone https://github.com/YeonPotato/filmvault.git
cd filmvault
uv sync

# Run
uv run filmvault --help
```

System tools that must be available on `PATH`:

- `ffmpeg` / `ffprobe`
- `rsync` (macOS/Linux) or `robocopy` (Windows)
- `rclone` (optional, for cloud upload)
- `exiftool` (optional, for camera-specific metadata)

## Usage

### Quick start

```bash
# Inspect a folder without changing anything
filmvault scan /path/to/videos

# Reorganize into a structured archive layout
filmvault organize /path/to/videos --output /path/to/archive

# Compress into archive-grade AV1 with Film Grain Synthesis
filmvault compress /path/to/archive --profile balanced

# Do everything in one pass
filmvault process /path/to/videos --output /path/to/archive
```

### Output layout

After `organize`, a project folder looks like:

```
2026-04-15_ProjectName/
    raw/              # original files, renamed to a consistent pattern
    proxies/          # 1080p H.265 review copies
    archive/          # AV1 + Film Grain Synthesis
    manifest.json     # BLAKE3 checksums + metadata
    MHL/              # ASC Media Hash List XML
```

### Compression profiles

| Profile      | Codec         | Target VMAF | Typical size ratio |
|--------------|---------------|-------------|--------------------|
| `lossless`   | FFV1 / MKV    | lossless    | ~50% of source     |
| `high`       | AV1 + FGS     | ≥ 96        | ~15% of source     |
| `balanced`   | AV1 + FGS     | ≥ 93        | ~8% of source      |
| `aggressive` | AV1 + FGS     | ≥ 88        | ~5% of source      |

## Design principles

1. A folder is the unit of work. No auto-mount magic; you say what to process.
2. Destructive operations require confirmation and are always reversible where possible.
3. Error messages state the cause and the next action.
4. Self-describing archives: every archive folder contains enough metadata to be understood without the tool.
5. No vendor lock-in. Standards only: ASC MHL, MKV, AV1, FFV1.

## Roadmap

- [ ] `scan` — detect and report video files in a folder
- [ ] `organize` — normalize filenames and folder layout
- [ ] `compress` — generate proxies and archive copies
- [ ] `verify` — re-check BLAKE3 hashes
- [ ] `upload` — push to cloud via rclone (Phase 2)
- [ ] Camera-specific plugins (DJI, Blackmagic, RED, Sony)
- [ ] Per-scene CRF via `ab-av1`

## Documentation

- [docs/PDR.md](docs/PDR.md) — product definition: users, scope, success criteria, profile contracts, phased roadmap
- [docs/architecture.md](docs/architecture.md) — module boundaries, pipeline stages, data model, plugin hooks
- [docs/research.md](docs/research.md) — scientific basis for codec / color / integrity decisions, with citations
- [CLAUDE.md](CLAUDE.md) — coding conventions and design principles (authoritative for contributors)

## Contributing

This is an early-stage project. Issues, ideas, and pull requests are welcome once the initial MVP lands. Before proposing changes, read [docs/PDR.md §3 (non-goals)](docs/PDR.md#3-non-goals-what-filmvault-explicitly-is-not) — it saves a lot of discussion.

## License

[MIT](LICENSE)
