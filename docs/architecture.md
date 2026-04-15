# filmvault — Architecture

> **Status:** draft v0.1 — 2026-04-15. Describes how filmvault is built. Paired with [PDR.md](PDR.md) (*what* and *why*) and [research.md](research.md) (*scientific basis*).
>
> Anything here that contradicts [CLAUDE.md](../CLAUDE.md) is wrong and should be fixed here. CLAUDE.md is the authoritative source for coding style.

---

## 1. System overview

```
+-------------------------------------------------------------------+
|                          filmvault CLI                            |
|                     (Typer app in cli.py)                         |
+-------------------+--------------------+--------------------------+
        |                   |                      |
        v                   v                      v
  +----------+        +-----------+          +-----------+
  |   scan   |        | organize  |          |  compress |
  +-----+----+        +-----+-----+          +-----+-----+
        |                   |                      |
        +---------+---------+---------+------------+
                  |                   |
                  v                   v
            +----------+        +----------+
            | manifest |        |  verify  |
            +-----+----+        +-----+----+
                  |                   |
                  v                   v
        +------------------+  +--------------+
        |   checksum.py    |  |  external.py |<-- ffmpeg / ffprobe / rsync /
        |   (BLAKE3)       |  |              |    robocopy / rclone / ascmhl /
        +------------------+  +--------------+    exiftool / dovi_tool
                                      |
                                      v
                             +-------------------+
                             |  console.py       |
                             |  (rich output +   |
                             |   error format)   |
                             +-------------------+
```

Key properties:

- **One-way dependency graph.** Commands (`scan`, `organize`, `compress`, `verify`) depend on the core modules (`manifest`, `checksum`, `external`, `console`). Core modules do not import from commands. `external.py` is the only module that shells out; every subprocess call in the codebase goes through it.
- **No hidden globals.** A single `rich.Console` is constructed in `console.py` and injected. Nothing else is a singleton.
- **Pure-function data layer.** `manifest.py` and `checksum.py` are pure: given (path, bytes) → result. No I/O side effects outside the function signature.
- **Command = composition.** `process` is literally `scan → organize → compress → verify`, not a reimplementation.

---

## 2. Module responsibilities

Each module has a single responsibility. Size > 300 lines is a refactor signal (G-T2-02).

| Module           | Path                                  | Responsibility                                                              |
|------------------|---------------------------------------|-----------------------------------------------------------------------------|
| `cli`            | `src/filmvault/cli.py`                | Typer app, argument parsing, exit codes. No business logic.                 |
| `scan`           | `src/filmvault/scan.py`               | Folder walk, video detection, rich reporting. No writes.                    |
| `organize`       | `src/filmvault/organize.py`           | Filename normalization, folder layout, `manifest.json` write.               |
| `compress`       | `src/filmvault/compress.py`           | Profile → ffmpeg pipeline → verify round-trip → certify in manifest.         |
| `verify`         | `src/filmvault/verify.py`             | Re-hash against manifest; validate MHL; report drift.                       |
| `checksum`       | `src/filmvault/checksum.py`           | BLAKE3 streaming hash + parallel file hash pool.                            |
| `manifest`       | `src/filmvault/manifest.py`           | `manifest.json` schema (Pydantic / dataclass + Zod-style validation), MHL XML marshaling. |
| `external`       | `src/filmvault/external.py`           | All subprocess calls. Platform detection. Binary discovery. Version checks. |
| `console`        | `src/filmvault/console.py`            | Rich Console singleton, `info`/`success`/`warn`/`error` helpers.            |
| `profiles`       | `src/filmvault/profiles.py`           | Profile definitions (`lossless`, `high`, `balanced`, `aggressive`) with per-profile ffmpeg command templates, VMAF/SSIMU2 floors, color guarantees. |
| `color`          | `src/filmvault/color.py`              | Color pipeline utilities: ffprobe extraction, HDR metadata diff, pre/post-encode color-tag assertions. |
| `quality`        | `src/filmvault/quality.py`            | VMAF / SSIMU2 / XPSNR round-trip computation via libvmaf. Returns structured result.|
| `plugins`        | `src/filmvault/plugins/__init__.py`   | (Phase 2) Plugin discovery via entry points.                                |
| `locale`         | `src/filmvault/locale/`               | Translation tables (en / ko / ja / zh). gettext-style.                      |

---

## 3. Pipeline stages (data flow)

`process` is the canonical end-to-end flow. Other commands are slices.

```
  folder
    |
    | 1. scan: walk filesystem; detect videos by extension; optional ffprobe probe
    v
  [ScanResult]  (immutable: videos tuple + sizes + codec tags)
    |
    | 2. organize: normalize filenames; create output folder tree; write initial manifest
    v
  [OrganizedProject]  (source_path -> archive_path map + manifest handle)
    |
    | 3. compress: per clip, for each profile
    |    3a. extract color metadata from source via ffprobe
    |    3b. encode with profile's ffmpeg template, injecting color flags
    |    3c. quality.roundtrip(source, encoded) -> metrics
    |    3d. if metrics < floor: retry with lower CRF (up to 2x); else certify
    |    3e. write proxy
    v
  [CompressedProject]  (per-clip certifications + proxy paths)
    |
    | 4. verify: re-hash every output; compare to manifest; validate MHL; optional ffprobe re-check
    v
  [VerifiedProject]  (pass/fail per clip + aggregate verdict)
    |
    | 5. mhl: emit ASC MHL v2 XML via ascmhl subprocess
    v
  archive folder complete
```

Each stage:

1. Consumes an immutable dataclass from the previous stage.
2. Produces a new immutable dataclass.
3. Writes incrementally to `manifest.json` (append-only), so crash recovery is possible from the last-successful-stage marker.
4. Emits structured log records to `~/.filmvault/logs/YYYY-MM-DD.jsonl`.

### 3.1 Crash recovery

`manifest.json` carries a `stage` field: `scanned`, `organized`, `compressed_partial`, `compressed`, `verified`. On re-run, filmvault reads the stage marker and resumes. There is no separate state file.

### 3.2 Parallelism model

- **scan**: single-threaded walk, O(n) file stats.
- **organize**: single-threaded (writes are ordered).
- **compress**: process pool over clips. Each ffmpeg invocation is already internally multi-threaded, so the pool size defaults to `max(1, cpu_count // 2)` to avoid thrash.
- **verify**: thread pool for I/O-bound BLAKE3 (python GIL is released during BLAKE3 compute in the `blake3` package).

No asyncio. Process + thread pools are enough and simpler to reason about.

---

## 4. Data model

### 4.1 `manifest.json` schema v1 (draft)

One manifest per archive folder. Version-tagged so v2 can coexist.

```json
{
  "schema_version": 1,
  "filmvault_version": "0.1.0",
  "created_at": "2026-04-15T10:30:00Z",
  "stage": "verified",
  "source_root": "/Users/yuna/Footage/ProjectX",
  "archive_root": "/Volumes/Vault/2026-04-15_ProjectX",
  "profile": "balanced",
  "project": "2026-04-15_ProjectX",
  "verifier": {
    "ffmpeg_version": "8.2.0",
    "ffmpeg_build_hash": "...",
    "libvmaf_version": "3.1.0",
    "vmaf_model": "vmaf_v0.6.1",
    "blake3_version": "1.0.8"
  },
  "clips": [
    {
      "id": "A001C001_210415_R0EC",
      "source_path": "A001/A001C001.MOV",
      "archive_path": "raw/A001C001.MOV",
      "proxy_path": "proxies/A001C001.mp4",
      "archive_encoded_path": "archive/A001C001.mkv",
      "source_bytes": 5368709120,
      "archive_bytes": 604831745,
      "blake3_source": "2c9a...",
      "blake3_archive": "4e1b...",
      "blake3_proxy": "9f3d...",
      "color": {
        "primaries": "bt2020",
        "transfer": "smpte2084",
        "matrix": "bt2020nc",
        "range": "tv",
        "hdr10": { "max_cll": 1000, "max_fall": 400, "mastering_display": "..." },
        "camera_log": null
      },
      "certification": {
        "vmaf": 97.3,
        "ssimu2": 87.1,
        "xpsnr": 48.2,
        "vmaf_floor": 93.0,
        "ssimu2_floor": 80.0,
        "passed": true,
        "retries": 0,
        "ffmpeg_command_hash": "..."
      },
      "verified": {
        "blake3_ok": true,
        "color_diff_ok": true,
        "ffprobe_parity_ok": true,
        "checked_at": "2026-04-15T10:45:00Z"
      }
    }
  ],
  "summary": {
    "total_clips": 247,
    "total_source_bytes": 1234567890123,
    "total_archive_bytes": 98765432101,
    "compression_ratio": 0.080,
    "all_verified": true
  }
}
```

### 4.2 ASC MHL v2 sidecar

Emitted via `ascmhl` subprocess (see §5.3). filmvault does not hand-roll the XML.

### 4.3 Archive folder layout

```
2026-04-15_ProjectX/
    README.txt            # human-readable: what this is, which tool made it, how to verify manually
    manifest.json         # filmvault schema above
    mhl/
        2026-04-15_filmvault.mhl   # ASC MHL v2 XML
    raw/                  # original files, renamed (or stream-copied if offload mode)
    proxies/              # 1080p H.265 MP4, H.265 Main 10 if source was HDR
    archive/              # AV1 + FGS MKV (absent in `offload` mode)
    logs/
        organize.jsonl
        compress.jsonl
        verify.jsonl
```

`README.txt` is generated from a template and contains:

- The filmvault version and profile used.
- The ffmpeg command that was used for each profile on each clip (redacted of absolute paths).
- Manual verification instructions: `blake3sum raw/*` and expected hashes.
- A link to the filmvault project.

This is the "self-describing" guarantee.

---

## 5. External tool boundary

`external.py` is the only module that shells out. Every external invocation:

- Uses `subprocess.run(..., check=True, timeout=...)`.
- Logs the full command (redacted of user home paths in public logs) before running.
- Translates non-zero exit codes into domain-typed exceptions (`FFmpegError`, `RsyncError`, …) carrying stderr.
- Validates the binary's version against a pinned minimum on first call of a session.

### 5.1 Binary discovery

```python
@lru_cache(maxsize=None)
def find_binary(name: str) -> Path:
    """Return the absolute path of a required external binary.
    Raises ExternalToolMissing with a user-facing hint if not found."""
```

Looks in: `which` / `where`, then well-known install locations on macOS (`/opt/homebrew/bin`, `/usr/local/bin`) and Windows (`C:\Program Files\ffmpeg\bin`).

### 5.2 Version requirements

Declared in one table:

| Tool      | Minimum version | Reason                                                                  |
|-----------|-----------------|-------------------------------------------------------------------------|
| ffmpeg    | 7.0             | stable SVT-AV1 FGS support via libsvtav1                                |
| ffprobe   | 7.0             | matches ffmpeg                                                          |
| rsync     | 3.2             | `--info=progress2`; macOS stock rsync 2.6.9 rejected                    |
| robocopy  | any Win 10+     | built-in                                                                |
| rclone    | 1.65            | `--checksum` on S3 with additional checksum                             |
| ascmhl    | 0.2             | MHL v2 XML output                                                       |
| exiftool  | 12.60           | DJI Ronin 4D timestamp fix patterns                                     |
| dovi_tool | 2.0             | Dolby Vision RPU handling (Phase 2)                                     |

Lower versions produce a friendly error at startup (not mid-encode).

### 5.3 ascmhl integration

filmvault does not implement the MHL XML writer. It invokes `ascmhl` as a subprocess. The rationale: the MHL spec is evolving; reimplementing risks subtle incompatibility with the post-production ecosystem. See [research.md §3](research.md#3-asc-mhl-specification).

If `ascmhl` is not on PATH, filmvault emits a warning and skips MHL output (the manifest.json is still authoritative for filmvault itself).

### 5.4 No direct Python bindings to ffmpeg

`pyav`, `ffmpeg-python`, and similar libraries are deliberately avoided. They couple filmvault to specific ffmpeg ABI versions and complicate the "user can install ffmpeg however they want" contract. Subprocess is boring and correct.

---

## 6. Profile system (`profiles.py`)

A profile is a value object:

```python
@dataclass(frozen=True, slots=True)
class Profile:
    name: Literal["lossless", "high", "balanced", "aggressive"]
    codec: Literal["ffv1", "libsvtav1"]
    container: Literal["mkv"]
    vmaf_floor: float | None          # None for lossless
    ssimu2_floor: float | None
    xpsnr_floor: float | None
    ffmpeg_args: tuple[str, ...]       # template with placeholders for input/output/color flags
    allow_sdr_downconvert: bool
    allow_fgs: bool
    default_retries: int               # 0, 1, or 2
    color_guarantee: Literal[
        "verbatim", "full_hdr_and_log_preserved", "hdr_preserved_sdr_downconvert_flag_required"
    ]
```

Adding a profile = editing one file, zero logic changes elsewhere. Profiles are loaded at import time and validated against a Pydantic schema in a test.

### 6.1 ffmpeg command templates

Kept as tuples of strings with explicit placeholders, not f-strings assembled at runtime. Example (conceptual):

```python
FFMPEG_ARGS_BALANCED = (
    "-i", "{input}",
    "-c:v", "libsvtav1",
    "-crf", "32",
    "-preset", "6",
    "-svtav1-params", "film-grain=8:tune=0",
    "-color_primaries", "{color_primaries}",
    "-color_trc", "{color_trc}",
    "-colorspace", "{colorspace}",
    "-color_range", "{color_range}",
    # ... mastering display / max_cll inserted conditionally
    "-c:a", "copy",
    "-map_metadata", "0",
    "-f", "matroska",
    "{output}",
)
```

Color flags are composed dynamically by `color.py` from the ffprobe-extracted source metadata. See [research.md §2](research.md#2-hdr-and-log-color-space-preservation).

---

## 7. Error handling philosophy

| Layer                     | Default behavior                                                     |
|---------------------------|----------------------------------------------------------------------|
| Read-only commands (`scan`) | Fail-open per file (log + skip); fail-closed at command level only if nothing readable |
| Write commands (`organize`) | Fail-closed on any per-file error; atomic (no partial archive folder) |
| Encode commands (`compress`) | Per-clip retry (up to 2×); on final failure, mark clip as failed in manifest, continue others; command exit code nonzero |
| Verify                      | Fail-closed on first drift detected; nonzero exit                   |

Exceptions are never caught without either:

- Logging structured with enough context to reproduce.
- Translating to a user-facing `error()` + `raise typer.Exit(code=N)`.

Bare `except:` is banned (ruff).

### 7.1 Destructive actions

The **only** code path that deletes source files is `filmvault safe-delete <project>`. It requires:

1. A complete `manifest.json` with `verified.blake3_ok = true` for every clip.
2. At least two distinct `archive_root` locations referenced in a `mirrors.json` registry populated by the user.
3. An interactive confirmation with per-file summary (or `--yes` explicitly).

`process` itself never deletes anything.

### 7.2 Exit codes

| Code | Meaning                                             |
|------|-----------------------------------------------------|
| 0    | Success                                             |
| 1    | User error (bad path, missing arg, precondition)    |
| 2    | External tool missing / wrong version               |
| 3    | Partial success (some clips failed certification)   |
| 4    | Verification drift detected                         |
| 10   | Internal error (unexpected exception, bug)          |

---

## 8. Concurrency, cancellation, and signals

- SIGINT / Ctrl-C: halt running ffmpeg child (SIGTERM, then SIGKILL after 5 s), write `stage = "compressed_partial"` to manifest, exit code 130.
- No background daemons. The CLI is foreground-only.
- Process pool uses `concurrent.futures.ProcessPoolExecutor` with a `initializer` that installs the SIGINT handler.

---

## 9. Plugin extension points (Phase 2)

Three hooks, exposed as Python entry points in `pyproject.toml`:

```toml
[project.entry-points."filmvault.plugins"]
dji_ronin4d = "filmvault_dji:ronin4d_plugin"
```

```python
class Plugin(Protocol):
    name: str
    def detects(self, scan_result: ScanResult) -> bool: ...
    def enrich_metadata(self, clip: Clip) -> Clip: ...            # add camera-specific fields
    def normalize_filename(self, clip: Clip) -> str | None: ...   # override default naming
```

Plugins cannot override core behaviour (profiles, verification). They only *enrich* and *rename*. This keeps the core predictable.

---

## 10. Cross-platform considerations

| Concern                  | Strategy                                                          |
|--------------------------|-------------------------------------------------------------------|
| Path handling            | `pathlib.Path` everywhere. Never raw string concatenation.        |
| Case-insensitive FS (APFS, NTFS) | Detected via sentinel file; filename normalization refuses collisions |
| Line endings in README.txt | Written LF; Windows users' editors show fine                    |
| Windows reserved filenames (`CON`, `PRN`, `AUX`, ...) | Filename normalizer rejects and prompts |
| Long path limit on Windows | Prefer short archive names; document `\\?\` prefix fallback     |
| File-locking differences | Windows robocopy handles open-file retry; macOS rsync does not. Both wrapped in `external.py`. |
| Timezones                | All timestamps UTC ISO-8601 in manifests; local time only in console output |

---

## 11. Observability

- `~/.filmvault/logs/YYYY-MM-DD.jsonl`: every command appends one record per significant event. Schema-versioned.
- `--json` flag on every command: emits result to stdout for scripting.
- `--verbose` flag: echoes subprocess commands (with home-path redaction) to stderr.
- No telemetry. No phone-home. Ever.

---

## 12. Test strategy

| Layer         | Framework   | Coverage expectation                                              |
|---------------|-------------|-------------------------------------------------------------------|
| Unit          | pytest      | Every pure function in `checksum`, `manifest`, `color`, `profiles` |
| Integration   | pytest      | `scan → organize → compress → verify` happy path on 3 bucket clips |
| Corpus        | pytest + CI | Run full corpus on Phase 1 exit; aggregate pass/fail              |
| Cross-platform| GH Actions matrix | macOS 14, Windows 11, Ubuntu 24.04                          |
| Performance   | pytest-benchmark | BLAKE3 throughput regression gate                            |

`tests/` mirrors `src/filmvault/` layout one-for-one.

### 12.1 Fixture strategy for ffmpeg

Corpus clips are referenced by hash in `tests/corpus/MANIFEST.md` and fetched by a conftest fixture on first use. Cached locally. CI caches the corpus dir across runs.

---

## 13. Build, packaging, distribution

- `uv` as the canonical package manager (`pyproject.toml` + `uv.lock`).
- `uv_build` as the build backend.
- Single entry point: `filmvault = "filmvault.cli:app"`.
- Distribution targets (phased):
  - v0.1 alpha: `uv pip install git+…` from source.
  - v0.5 beta: PyPI wheel.
  - v1.0: PyPI + Homebrew formula + Scoop manifest + Docker image (all system tools bundled).

---

## 14. Security considerations

filmvault processes user files; it does not accept untrusted input over the network. Still:

- Subprocess commands built as argv lists, never shell strings — no injection surface.
- No `eval`, no dynamic imports from user config.
- Plugin loading (Phase 2) requires explicit opt-in via a `--plugin-allow` flag listing plugin names; no auto-load.
- Cloud credentials: read from `rclone` config only; filmvault never stores them.

---

## 15. What this document does not cover

- Specific encoder parameter tuning rationale → [research.md](research.md).
- Per-phase day-by-day task list → [PDR.md §7](PDR.md#7-phased-roadmap).
- Coding style, naming, TypeScript-equivalent type conventions → [CLAUDE.md](../CLAUDE.md).
- User-facing copy and error messages → the in-code strings are the source of truth.
