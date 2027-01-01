#!/usr/bin/env python3
"""Opt-in local instructions for personal harnesses, with byte-preserving removal."""
import argparse
import os
from pathlib import Path
import stat
import tempfile

PATHS = {"codex": ".codex/AGENTS.md", "antigravity": ".gemini/config/GEMINI.md", "claude": ".claude/CLAUDE.md"}
BEGIN = "<!-- byte-task-learning:start -->"
END = "<!-- byte-task-learning:end -->"
BLOCK = f"""

{BEGIN}
## Byte task learning

For any task, silently check both the result and the way it was produced. On verified rework, a user correction or a transferable improvement, fix the outcome and the responsible method or maintained skill within scope. Trace affected consumers, test an unaffected case, and check the change on a later matching task. If it fails again, revisit the assumption and the check itself. Use ~/.agents/skills/byte-evolve/references/learning.md for follow-up, including local receipts when useful. Keep private context local. Respect read-only requests, pauses, authorization and explicit scope. Skip empty logs and unnecessary edits. For reader-facing work, explain unfamiliar roles before relying on names, preserving exact identifiers when needed.
{END}
"""


def update(path, action):
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError(f"linked instruction path: {path}")
    old = path.read_bytes() if path.exists() else b""
    snippet = BLOCK.encode()
    if (BEGIN.encode() in old or END.encode() in old) and (
            old.count(snippet) != 1 or old.count(BEGIN.encode()) != 1 or old.count(END.encode()) != 1):
        raise ValueError(f"locally changed learning block: {path}")
    if action == "check":
        return snippet in old
    new = old.replace(snippet, b"") if action == "remove" else old if snippet in old else old + snippet
    if old != new:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(new)
                if path.exists():
                    os.fchmod(f.fileno(), stat.S_IMODE(path.stat().st_mode))
            if (path.read_bytes() if path.exists() else b"") != old:
                raise ValueError(f"concurrent edit: {path}")
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("install", "check", "remove"))
    p.add_argument("clients", nargs="+", choices=PATHS)
    args = p.parse_args()
    ok = True
    for client in args.clients:
        success = update(Path.home().resolve() / PATHS[client], args.action)
        print(client, args.action, "ok" if success else "absent")
        ok &= success
    raise SystemExit(0 if ok else 1)
