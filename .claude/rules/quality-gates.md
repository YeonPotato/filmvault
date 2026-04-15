---
description: "filmvault quality gates — Python 3.13 + Typer + subprocess architecture extensions"
last-reviewed: 2026-04-15
---

# filmvault Quality Gates

> Extends global [`~/.claude/rules/quality-gates.md`](../../CLAUDE.md). Inherits global Tier 1/2/3 unchanged (cannot be relaxed). This file adds Python- and architecture-specific gates.
>
> **Single source of truth** for Tier assignments on this project.

## Global rules that DO NOT apply here

filmvault is a Python CLI, not a TypeScript / React codebase. The following global T1 rules are inapplicable (not relaxed — simply no surface):

| Global ID | Reason |
|-----------|--------|
| G-T1-01 (`any` type / `as any`) | TypeScript-specific. Python analog is P-T1-04 below (`typing.Any`). |
| G-T1-03 (hardcoded hex / rgb / oklch) | No CSS / component files in this project. |
| G-T1-06 (`dangerouslySetInnerHTML`) | No React. |

G-T1-02 (`console.log/error/warn`) reinterprets as "no `print()` in `src/filmvault/`" — covered by P-T1-03 below.
G-T1-04 (`sql.raw()`), G-T1-05 (hardcoded secrets) apply as written.

## Project Tier 1 — Critical (commit-blocking)

Detected by [`guard-patterns.sh`](../hooks/guard-patterns.sh) (TBD — day 3) + ruff where possible.

| ID | Rule | Detection | Reason |
|----|------|-----------|--------|
| P-T1-01 | `subprocess.*` outside `src/filmvault/external.py` | grep `subprocess\.(run\|Popen\|call\|check_output)` in `src/` excluding `external.py` | Architectural invariant: `external.py` is the only module that shells out. See [architecture.md §5](../../docs/architecture.md#5-external-tool-boundary) and [DECISION D11/D12](../../docs/research.md#4-synthesized-decisions-for-filmvault). |
| P-T1-02 | Direct import of `ffmpeg`, `pyav`, `ffmpeg-python`, `av` | `^(from\|import)\s+(ffmpeg\|pyav\|av\b)` | Subprocess-only policy. Python ffmpeg bindings couple the tool to ABI versions and break the "user installs ffmpeg however they want" contract. See [architecture.md §5.4](../../docs/architecture.md#54-no-direct-python-bindings-to-ffmpeg). |
| P-T1-03 | `print(` in `src/filmvault/` (except `cli.py` version flag) | `^\s*print\(` in `src/filmvault/**/*.py` except narrow whitelist | Use `filmvault.console` helpers (`info`, `success`, `warn`, `error`). Unstructured `print()` breaks `--json` output and log redirection. |
| P-T1-04 | `typing.Any` without `# type: ignore` reason comment | grep `:\s*Any\b` and `Any\]` in `src/` | Python analog to G-T1-01. Escape hatch: an `# noqa` or inline comment explaining third-party type gap. |
| P-T1-05 | `subprocess.run(...shell=True)` anywhere | `shell\s*=\s*True` | Shell injection. Always build argv as a list. |
| P-T1-06 | `eval(`, `exec(`, `__import__(` with string arg | literal | Code injection surface. filmvault has no dynamic code execution requirement. |
| P-T1-07 | Hardcoded absolute paths in `src/` (except tests and cli defaults) | `"/Users/\|"/home/\|"C:\\\\` | Breaks cross-platform; use `pathlib.Path` + user config. |

## Project Tier 2 — High (warning)

| ID | Rule | Description |
|----|------|-------------|
| P-T2-01 | `os.path.*` usage | Use `pathlib.Path` per [CLAUDE.md](../../CLAUDE.md#coding-conventions). `os.path.join`, `os.path.exists`, etc. |
| P-T2-02 | Bare `except:` or `except Exception:` without log | ruff `B902`/`B017` catches some; review catches the rest. Must either `logger.exception(...)` or re-raise with context. |
| P-T2-03 | Missing return type annotation on public function in `src/` | ty flags some; project policy is **every** public function in `src/filmvault/` has a return annotation. |
| P-T2-04 | Raw string literal for a filesystem path | Covered by P-T2-01 but flagged separately in review when `os.path` is not involved (e.g., passing `"./foo"` to ffmpeg argv). |
| P-T2-05 | Logging secrets, full file contents, or user-home paths | Redact before logging. `ffmpeg` arg arrays may include home paths — strip before emitting to `~/.filmvault/logs/`. |
| P-T2-06 | Mutable default argument | ruff `B006`. `def foo(items: list = []):` forbidden. |
| P-T2-07 | Missing `timeout=` on `subprocess.run` | Every external call must bound its runtime. Default to `timeout=60*60*24` for encoders, shorter for probes. |

## Project Tier 3 — Medium (advisory)

| ID | Rule | Description |
|----|------|-------------|
| P-T3-01 | String enums without `Literal` | `profile: str` should be `profile: Literal["lossless", "high", "balanced", "aggressive"]`. |
| P-T3-02 | Test fixture outside `tests/conftest.py` | Prefer central fixtures for corpus, tmp path, rich console. |
| P-T3-03 | `from __future__ import annotations` missing in new module | Consistent across all `src/filmvault/*.py`. |
| P-T3-04 | Dataclass without `frozen=True, slots=True` | Immutability by default; mutate → opt-in. |
| P-T3-05 | subprocess argv as list of concatenated strings | `["ffmpeg", "-i " + path]` forbidden; use separate argv elements: `["ffmpeg", "-i", str(path)]`. |

## guard-patterns integration

Project Tier 1 patterns will be enforced by `.claude/hooks/guard-patterns.sh` when the hook is added (see [PDR.md §11 Q8](../../docs/PDR.md#11-open-questions) for manifest schema timing; guard hooks are scheduled alongside Day 3 `external.py` work).

Until the hook ships, `/ship` Critic pass is the enforcement mechanism.

## Verified-by contract

Decisions that extend or override these gates must cite a stable ID from [`docs/research.md §4`](../../docs/research.md#4-synthesized-decisions-for-filmvault) (`D##`). Example commit trailer:

```
Constraint: all ffmpeg invocations go through external.py
Verified by: D11, architecture.md §5
```
