#!/usr/bin/env bash
# filmvault Tier-1 pattern guard.
# Enforces project T1 rules from .claude/rules/quality-gates.md.
# Exit code 0 = clean. Exit code 1 = T1 violation (commit blocked by /ship).
#
# Usage:
#   bash .claude/hooks/guard-patterns.sh              # scan staged + working tree (src/ + tests/)
#   bash .claude/hooks/guard-patterns.sh --staged     # scan only staged files
#   bash .claude/hooks/guard-patterns.sh <file>...    # scan specific files
#
# Cross-platform: uses grep with basic regex. Works in Git Bash on Windows, bash on macOS/Linux.

set -u
set -o pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

violations=0
report() {
    # report <rule-id> <description> <file>:<line> <matched line>
    printf '  [P-%s] %s\n    %s\n    > %s\n' "$1" "$2" "$3" "$4" >&2
    violations=$((violations + 1))
}

# Resolve file list
files=()
if [ $# -eq 0 ]; then
    # default: every tracked .py under src/ and tests/
    while IFS= read -r f; do files+=("$f"); done < <(
        git ls-files 'src/**/*.py' 'tests/**/*.py' 2>/dev/null || true
    )
elif [ "${1:-}" = "--staged" ]; then
    while IFS= read -r f; do files+=("$f"); done < <(
        git diff --cached --name-only --diff-filter=ACMR | grep -E '\.py$' | grep -E '^(src|tests)/' || true
    )
else
    files=("$@")
fi

if [ ${#files[@]} -eq 0 ]; then
    echo "guard-patterns: no .py files to scan" >&2
    exit 0
fi

echo "guard-patterns: scanning ${#files[@]} file(s)..." >&2

for file in "${files[@]}"; do
    [ -f "$file" ] || continue

    # Skip comments and strings is non-trivial in shell; we rely on rule specificity + the fact
    # that these patterns are rare in docstrings. False positives get an inline `# guard: allow` escape.

    # P-T1-01: subprocess.* outside src/filmvault/external.py
    if ! [[ "$file" =~ src/filmvault/external\.py$ ]] && ! [[ "$file" =~ ^tests/ ]]; then
        while IFS=: read -r lineno line; do
            [ -n "$lineno" ] || continue
            [[ "$line" == *"# guard: allow"* ]] && continue
            report "T1-01" "subprocess.* outside external.py — all shell-outs must go through filmvault.external" \
                "$file:$lineno" "$line"
        done < <(grep -nE 'subprocess\.(run|Popen|call|check_output|check_call)\(' "$file" 2>/dev/null || true)
    fi

    # P-T1-02: direct ffmpeg / pyav / av binding import
    while IFS=: read -r lineno line; do
        [ -n "$lineno" ] || continue
        [[ "$line" == *"# guard: allow"* ]] && continue
        report "T1-02" "direct ffmpeg/pyav/av import — subprocess-only policy (A01, arch §5.4)" \
            "$file:$lineno" "$line"
    done < <(grep -nE '^(from|import)[[:space:]]+(ffmpeg|pyav|av)([[:space:]]|\.|$)' "$file" 2>/dev/null || true)

    # P-T1-03: print() in src/filmvault/ (allow in tests, allow cli.py version callback)
    if [[ "$file" =~ ^src/filmvault/ ]] && ! [[ "$file" =~ cli\.py$ ]]; then
        while IFS=: read -r lineno line; do
            [ -n "$lineno" ] || continue
            [[ "$line" == *"# guard: allow"* ]] && continue
            report "T1-03" "print() in library code — use filmvault.console helpers" \
                "$file:$lineno" "$line"
        done < <(grep -nE '^\s*print\(' "$file" 2>/dev/null || true)
    fi

    # P-T1-04: typing.Any without an escape-hatch comment on the same line
    while IFS=: read -r lineno line; do
        [ -n "$lineno" ] || continue
        [[ "$line" == *"# guard: allow"* ]] && continue
        [[ "$line" == *"# type: ignore"* ]] && continue
        [[ "$line" == *"# noqa"* ]] && continue
        # allow the import line itself
        [[ "$line" =~ ^(from|import)[[:space:]] ]] && continue
        report "T1-04" "typing.Any without reason comment — prefer specific types or add '# guard: allow: <reason>'" \
            "$file:$lineno" "$line"
    done < <(grep -nE '(:\s*Any\b|Any\]|->\s*Any\b)' "$file" 2>/dev/null || true)

    # P-T1-05: subprocess with shell=True (also caught by T1-01 for non-external.py, but enforced everywhere)
    while IFS=: read -r lineno line; do
        [ -n "$lineno" ] || continue
        [[ "$line" == *"# guard: allow"* ]] && continue
        report "T1-05" "shell=True — injection risk, build argv as a list" \
            "$file:$lineno" "$line"
    done < <(grep -nE 'shell\s*=\s*True' "$file" 2>/dev/null || true)

    # P-T1-06: eval / exec / __import__ with string arg
    while IFS=: read -r lineno line; do
        [ -n "$lineno" ] || continue
        [[ "$line" == *"# guard: allow"* ]] && continue
        report "T1-06" "eval/exec/__import__ — code injection surface, no dynamic execution needed" \
            "$file:$lineno" "$line"
    done < <(grep -nE '\b(eval|exec|__import__)\s*\(' "$file" 2>/dev/null || true)

    # P-T1-07: hardcoded absolute paths in src/ (allow tests)
    if [[ "$file" =~ ^src/filmvault/ ]]; then
        while IFS=: read -r lineno line; do
            [ -n "$lineno" ] || continue
            [[ "$line" == *"# guard: allow"* ]] && continue
            report "T1-07" "hardcoded absolute path — use pathlib.Path + user config" \
                "$file:$lineno" "$line"
        done < <(grep -nE '"(/Users/|/home/|/opt/|C:\\\\|C:/)' "$file" 2>/dev/null || true)
    fi
done

if [ $violations -eq 0 ]; then
    echo "guard-patterns: OK" >&2
    exit 0
fi

echo "" >&2
echo "guard-patterns: $violations violation(s) found" >&2
echo "  See .claude/rules/quality-gates.md for rule definitions and escape-hatch syntax." >&2
exit 1
