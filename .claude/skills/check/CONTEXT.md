---
description: "filmvault /check — uv + ruff + ty + pytest pipeline (replaces JS tsc+lint+test+build)"
last-reviewed: 2026-04-15
---

# /check — filmvault override

Project uses Python 3.13 + uv. The global `/check` default (tsc + lint + test + build) does not apply.

## Commands (run in sequence, stop on first failure)

```bash
uv run ruff check              # lint
uv run ruff format --check     # format drift
uv run ty check                # types (Astral ty, replaces mypy)
uv run pytest                  # tests
```

All four must pass for the check to be green.

## Windows fallback

`uv` is not always on `PATH` in Git Bash on Windows. If `uv` is missing, use the project venv directly:

```bash
./.venv/Scripts/ruff.exe check
./.venv/Scripts/ruff.exe format --check
./.venv/Scripts/ty.exe check
./.venv/Scripts/pytest.exe
```

Do **not** globally install these tools — the venv is the authoritative environment. If the venv is missing, run `uv sync` first.

## What is NOT in /check

- **Build** — `uv build` is part of `/ship`, not `/check`. It produces a wheel; lint-time it is wasted work.
- **Integration tests against real ffmpeg** — gated behind `pytest -m integration` and runs in CI only. `/check` runs the fast unit suite.
- **Corpus tests** — `pytest -m corpus` runs the full video corpus through the pipeline. Runs on Phase 1 exit and in nightly CI, not per-commit.

## Chaining

After a green `/check`, the natural next skills are:

- Code change ready to commit → `/ship`
- Investigating a test failure → `/investigate`
- Adding a new feature → `/implement`

## Failure reporting

Report each failed stage with the exact command, first ~20 lines of output, and the file:line when ruff/ty/pytest give one. Do not truncate the error summary.
