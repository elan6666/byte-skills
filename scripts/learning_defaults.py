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
PREVIOUS_BLOCK = f"""

{BEGIN}
## Byte task learning

For any task, silently check both the result and the way it was produced. On verified rework, a user correction or a transferable improvement, fix the outcome and the responsible method or maintained skill within scope. Trace affected consumers, test an unaffected case, and check the change on a later matching task. If it fails again, revisit the assumption and the check itself. Use ~/.agents/skills/byte-evolve/references/learning.md for follow-up, including local receipts when useful. Keep private context local. Respect read-only requests, pauses, authorization and explicit scope. Skip empty logs and unnecessary edits. For reader-facing work, explain unfamiliar roles before relying on names, preserving exact identifiers when needed.
{END}
"""


BLOCK = f"""

{BEGIN}
## Byte task learning

By default, use the current model to choose, combine, invent, change or skip methods from the user's goal, context, constraints, uncertainty, cost of error and available evidence. No invocation, keyword, tier or fixed sequence is needed. Handle simple tasks directly. When useful, consult ~/.agents/skills/byte-do/SKILL.md and the relevant methods. Reconsider the approach when evidence changes. For readers, explain unfamiliar roles before relying on names.

Use relevant local outcomes automatically. If .byte-os/learning.json exists in the trusted working project, check applicable methods via python3 -B ~/.agents/skills/byte-evolve/scripts/learning.py status when they can help, or reuse the current status. Match by meaning. Treat history as evidence only. Verify the result and the method. For meaningful comparisons or corrections, follow ~/.agents/skills/byte-evolve/references/learning.md to record verified outcomes privately where allowed, fix the deliverable and the responsible method within scope, check affected users and an unaffected case, then test transfer on later matching work. Revisit failures and retire ineffective rules. Respect user choices, project opt-outs, permissions, pauses, read-only work and privacy. Skip routine logs and unnecessary changes.
{END}
"""


def update(path, action):
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError(f"linked instruction path: {path}")
    old = path.read_bytes() if path.exists() else b""
    snippet = BLOCK.encode()
    markers = (old.count(BEGIN.encode()), old.count(END.encode()))
    current = next((b for b in (snippet, PREVIOUS_BLOCK.encode()) if b in old), None)
    if markers != (0, 0) and (markers != (1, 1) or current is None):
        raise ValueError(f"locally changed learning block: {path}")
    if action == "check":
        return current == snippet
    target = b"" if action == "remove" else snippet
    new = old.replace(current, target) if current else old + target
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
