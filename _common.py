"""Shared output rules for every command in this kit.

- Output is capped (default 20 lines) and says how many lines were cut,
  so an agent's context window is not flooded.
- Every error prints a second line starting with "fix:" that names the next step.
"""
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

LIMIT = 20


def out(lines, limit=LIMIT):
    """Print at most `limit` lines; report how many were cut."""
    lines = [str(x) for x in lines]
    for x in lines[:limit]:
        print(x)
    if len(lines) > limit:
        print(f"... {len(lines) - limit} more lines (truncated)")


def fail(msg, fix, code=1):
    print(f"ERROR: {msg}")
    print(f"fix: {fix}")
    sys.exit(code)
