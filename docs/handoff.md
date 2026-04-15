# Handoff — 2026-04-15 (Session 2 — day-2 scan + canonical spec + .claude harness)

## Session 2 — what shipped

- **Commits**: `f3898a7` (feat: scan command), `84c6d29` (docs: PDR/arch/research/decisions), `c1d9175` (chore: .claude harness) — all pushed
- **Gates**: ruff check / format / ty / pytest (10 passed) / guard-patterns — all PASS
- **Critic**: 10 findings → 6 fixed (2 AUTO-FIX + 4 ASK judged correct), 1 dismissed (render_scan_report placement — intentional per architecture.md §2), 3 deferred (symlink test, magic-number already addressed, pre-existing `profile: str` stubs)
- **Decisions promoted**: A01–A20 now live in [docs/DECISIONS.md](DECISIONS.md). A04, A05, A07 flagged **Provisional** pending R1/R2/R4
- **Infra added**: `.claude/rules/quality-gates.md` (Python T1×7, T2×7, T3×5), `.claude/skills/check/CONTEXT.md` + `.claude/skills/ship/CONTEXT.md` (override JS defaults for `uv`), `.claude/hooks/guard-patterns.sh` (enforces P-T1-01..07), `.claude/settings.local.json` (gitignored)

## What to do next session

- [ ] **Day 3: `external.py` + ffprobe-based scan upgrade** — M — the subprocess boundary for every external tool (ffmpeg, ffprobe, rsync, robocopy, rclone, ascmhl, exiftool). Version pinning table lives at [architecture.md §5.2](architecture.md#52-version-requirements). First commit should add `ffprobe --version` detection + `scan --probe` flag that upgrades extension-based detection to ffprobe-verified. Use `Verified by: A01, A11, A12` trailer.
- [ ] **Before day 3 code**: decide R16 (manifest BLAKE3 interop default — `xxh128` canonical vs `blake3` canonical with xxh128 sidecar). Blocks `manifest.py` schema.
- [ ] Optional: file upstream PR against `ascmitc/mhl` to add BLAKE3 hash function — see A11 rationale.

## Cautions (session-specific, ephemeral)

- `is_file()` internally calls `stat()` on Python pathlib — any `OSError` guard must wrap both calls, not just `stat()`. This was caught by the Critic test I added; documenting so the pattern propagates to `verify.py` and `organize.py` when they land.
- `ty` is stricter than mypy on monkeypatch signatures — when mocking `Path.stat`, match the exact `follow_symlinks: bool = True` kwarg signature, not `*args, **kwargs`.
- Windows Git sends `LF will be replaced by CRLF` warnings on every `.py` / `.md` write. Harmless but noisy; the `.gitattributes` file (not yet added) would silence it.

## Next session start prompt

```
Continue filmvault day 3: implement src/filmvault/external.py (subprocess boundary for ffmpeg/ffprobe/rsync/rclone/ascmhl/exiftool), then upgrade `scan` to optionally verify detections via ffprobe (`--probe` flag).

Start by reading docs/handoff.md for prior session context, then docs/architecture.md §5 (external tool boundary contract) and docs/DECISIONS.md A01/A11/A12/A13.

Before writing external.py code, resolve open question R16 (manifest hash default: xxh128 canonical vs blake3 canonical with xxh128 sidecar) — this blocks manifest.py schema and downstream MHL interop. Ask me which way to go.

Then implement external.py with: find_binary() with lru_cache + well-known location fallback; version-check table from architecture.md §5.2; FFmpegError / FFprobeError / RsyncError domain types carrying stderr; subprocess.run with explicit timeout and argv list (never shell=True).

End with /ship including Verified by: A01, A11, A12, A13 trailer.

Working directory: c:\programming\project\filmvault. Test with `bash .claude/hooks/guard-patterns.sh` + `./.venv/Scripts/pytest.exe -q` before commit.
```

---

## Session 1 pointer

- `aa2ba8b` — chore: scaffold filmvault project (Typer CLI, Rich console, test harness, lint+type gates, README.md + README.ko.md)
