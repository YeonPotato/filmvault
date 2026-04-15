---
description: "filmvault /ship — Python uv build + guard-patterns + Critic pass"
last-reviewed: 2026-04-15
---

# /ship — filmvault override

Python project. JS-specific steps (npm build, tsc) are replaced; every other `/ship` phase from the global SKILL.md applies unchanged.

## Build verification

Global `/ship` assumes `npm run build`. For filmvault:

```bash
uv build        # produces sdist + wheel in dist/
```

Success criterion: both `dist/filmvault-X.Y.Z-py3-none-any.whl` and `dist/filmvault-X.Y.Z.tar.gz` present, no errors. Build is not a commit gate — it verifies packaging integrity.

## Pre-commit Critic gate

Before the commit, run the project Critic sweep:

1. `uv run ruff check` — lint (Tier 2+)
2. `uv run ruff format --check` — format drift
3. `uv run ty check` — types
4. `uv run pytest` — unit tests
5. `bash .claude/hooks/guard-patterns.sh` — Tier 1 pattern scan (see [quality-gates.md](../../rules/quality-gates.md))
6. **Critic pass** — Critic reviews against [quality-gates.md](../../rules/quality-gates.md), not the global TS-centric one

Any failure blocks the commit. Fix and re-run; do NOT pass `--no-verify` / `--no-gpg-sign` unless the user explicitly asks.

## Corpus / integration tests — NOT in /ship

Corpus tests (`pytest -m corpus`) and integration tests (`pytest -m integration`) run in CI nightly and on Phase-exit events. They are **not** gated at commit time — a corpus test failure reflects encoder-side drift, not a bug in the commit.

## Commit trailer conventions (extensions)

Global trailers (`Constraint:`, `Rejected:`, `Confidence:`) apply. filmvault adds:

- `Verified by: A##[, A##...]` — stable decision IDs from [`docs/DECISIONS.md`](../../../docs/DECISIONS.md). Use when a commit implements or depends on a registered decision.
- `Revisit: R##` — when a commit touches a provisional decision (A04, A05, A07), reference the open research question.

Example:

```
feat: add external.py subprocess boundary

Implements ffmpeg / ffprobe / rsync / ascmhl wrappers with version checks.
All subprocess calls in filmvault now go through this module per A01.

Verified by: A01, A11, A12, A13
Constraint: no direct Python bindings (pyav, ffmpeg-python); subprocess-only
Rejected: ffmpeg-python — couples filmvault to ffmpeg ABI versions
Confidence: 95% (architecture.md §5 already specifies this contract)
```

## Push authorization

Standard — pre-authorized for feature branches per global [`git-workflow.md`](../../../../../.claude/rules/git-workflow.md). Never force-push to `main`.

## Phase gates (v1.0 exit)

Before tagging v1.0 (not every `/ship`), also verify:

- [ ] All four compression profiles produce output meeting VMAF NEG / SSIMULACRA2 floors on the corpus (A03, A06).
- [ ] HDR10 / HLG / log metadata round-trip verified on corpus (A08, A09, A19).
- [ ] Cross-platform CI matrix green (macOS 14+, Windows 11, Ubuntu 24.04).
- [ ] `docs/PDR.md §6` acceptance checklist all ticked.

Day-to-day `/ship` does NOT run these — they are v1.0 release gates.

## Chaining

After green `/ship`:

- Commits in session → `/relay` before ending
- Release tag → separate manual process (not automated in v1)
